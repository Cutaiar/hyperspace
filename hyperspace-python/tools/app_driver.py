#!/usr/bin/env python3
"""Run an engine and a panel process with a scripted mouse and keyboard, and
capture their windows — for a demo video or a look at a change working end to
end.

    uv run python tools/app_driver.py tools/drive_instances.py --out /tmp/run

The engine is `hyperspace --engine --no-panel` (`tools/driven_engine.py`) with
a runtime folder of its own; the panel is `hyperspace.panelmain`'s, run in this
process and driven from inside its frame (`tools/panel_harness.py`).

A script is a Python file with ``script(d, panel, h)``: a generator that yields
once a panel frame. `d` is `tests/ui_driver.Driver`, finding controls by param
id (``yield from d.click("instances.1.fit")``), `panel` the panel, `h` the
`Rig`: what `panel_harness.Harness` does, and

- ``h.set(pid, value)``, ``h.add(kind, of)``, ``h.wire(src, dst)``,
  ``h.unwire(src, dst)``, ``h.load(name)`` and ``h.send(*commands)``: the
  control API's commands, through the panel's client;
- ``h.engine(name, *args)``: the script's ``name(e, *args)`` run in the
  engine's process (`driven_engine.Engine`), where a stand-in device is set up
  and engine state is read or written each frame; what it returns (picklable)
  comes back;
- ``h.start(name, *args)``: the same, not waited for.

Each but ``start`` is a generator: ``got = yield from h.engine("measure", pid)``. A script's
top level is run in both processes. When the script ends, both close.

The frames land in ``OUT/<window>/NNNNN.png``: the panel's (``controls``)
every ``--every`` panel frames, the engine's output windows every ``--every``
engine frames, each numbered by its own process's frames. ``OUT/frames.json``
lists them with the panel's mouse per frame, for a cursor overlay (imgui draws
none of its own); ``OUT/report.json`` is the harness's.

A known start: a fresh home (``--home`` to keep one) with an empty library
(``<home>/library``, its ``library.path``), which opens the default patch
— a tesseract turning in the scene, no node placed on the canvas — a meta
controller with no devices of its own, the dream off, the mouse parked. The
devices are whatever the buses report: none in a cloud session, whatever is
plugged in on the Mac. A script loads or builds what it shows. The panel opens
where a fresh home opens it (GRAPH, the pane on the selection): a script shows
the view it wants first — a node's panel with
``panel.select_graph_node("render:shape.1")``, a section with
``panel.go_page(PAGE_KEYS.index("seq"))``, a frame or two before it looks for a
control, or a click on its chip (``pane.<key>``, or ``pane.sections`` and then
the menu's row).

Off the Mac, run it under the virtual display (the cloud session's
DISPLAY=:99, or ``xvfb-run -a``). The software rasteriser draws what the
Mac draws, slower: the frame rates here say nothing about the show Mac. Off
macOS there is no Syphon, so the panel process draws a checkerboard stand-in
where it shows the engine's pictures (backdrop, thumbnails, inset): the
engine's window frames are the real ones.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from multiprocessing.connection import Client
from pathlib import Path
from typing import Any, cast

import glfw
import numpy as np
from OpenGL import GL
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))      # ui_driver lives beside the tests that use it
sys.path.insert(0, str(ROOT / "tools"))

import driven_engine
import panel_harness

from hyperspace import machinestore
from hyperspace.library import LOADABLE
from hyperspace.surface import Command

LIBRARY = "library"    # the driven app's library, `<home>/library`
# the `dream` namespace of the fresh home's machine.json
DREAM = {"enabled": False}
UP_S = 120.0           # an engine's start, as slow as software GL makes it
QUIT_S = 30.0          # its quit
SETTLE = 30            # panel frames before the script's first step


class Rig(panel_harness.Harness):
    """The harness of a driven run: the panel's, with the engine it started."""

    def __init__(self, host: Any, out: Path, *, conn: Any, proc: subprocess.Popen, home: Path, every: int):
        super().__init__(host, out)
        self.conn, self.proc, self.home, self.every = conn, proc, home, every
        # as the engine resolves it: a relative path is relative to the home
        self.library = home / Path(machinestore.read(home, machinestore.LIBRARY)["path"]).expanduser()
        self.n = 0                  # panel frames run
        self.recording = False
        self.shots: list[dict] = []
        self._asks = 0
        self._done: dict[int, Any] = {}
        self._names: dict[int, str] = {}
        self.reloader: Any = None   # the panel process's hot reloader, from its first frame
        take = host.reload

        def reload(reloader: Any) -> None:
            self.reloader = reloader
            take(reloader)
        host.reload = reload

    def record(self, on: bool) -> None:
        if on != self.recording:
            self.recording = on
            with contextlib.suppress(OSError):
                self.conn.send(("record", on))

    def tick(self) -> None:
        super().tick()
        self.n += 1
        if self.proc.poll() is not None:
            self.host.quitting = True

    def grab(self, window: Any) -> None:
        super().grab(window)
        if not self.recording or self.n % self.every or self.d is None:
            return
        w, h = glfw.get_framebuffer_size(window)
        if w <= 0 or h <= 0:
            return
        GL.glReadBuffer(GL.GL_BACK)
        GL.glPixelStorei(GL.GL_PACK_ALIGNMENT, 1)
        raw = GL.glReadPixels(0, 0, w, h, GL.GL_RGB, GL.GL_UNSIGNED_BYTE)
        px = np.frombuffer(cast(bytes, raw), dtype=np.uint8).reshape(h, w, 3)[::-1]
        path = self.out / "controls" / f"{self.n:05d}.png"
        path.parent.mkdir(exist_ok=True)
        Image.fromarray(px).save(path, compress_level=1)
        self.shots.append({"frame": self.n, "window": "controls", "png": str(path.relative_to(self.out)),
                           "mouse": list(self.d.mouse)})

    # ---- the engine's side ----

    def start(self, name: str, *args: Any) -> int:
        """The script's ``name(e, *args)`` called in the engine's process and not
        waited for: a task that runs beside the script. A failure ends the run."""
        self._asks += 1
        self.conn.send(("call", self._asks, name, args))
        self._names[self._asks] = name
        return self._asks

    def hear(self) -> None:
        """The engine's answers read; a failed call raised."""
        while self.conn.poll(0):
            got = self.conn.recv()
            if got[0] == "done":
                ident, ok, value = got[1:]
                if not ok:
                    raise RuntimeError(f"{self._names.get(ident)} failed in the engine:\n{value}")
                self._done[ident] = value

    def engine(self, name: str, *args: Any) -> Iterator[None]:
        """The script's ``name(e, *args)`` in the engine's process; its return."""
        ident = self.start(name, *args)
        while True:
            self.hear()
            if ident in self._done:
                return self._done.pop(ident)
            if self.proc.poll() is not None:
                raise RuntimeError(f"the engine ended ({self.proc.returncode}) during {name}")
            yield

    def send(self, *commands: Command, label: str = "") -> Iterator[None]:
        """`commands` as one batch through the panel's client; its reply.
        Raises when the engine refuses it."""
        client = self.host.panel.client
        box: list[Any] = []
        if not client.send(*commands, label=label, heard=box.append):
            raise RuntimeError(f"{commands[0].verb} {commands[0].id}: {client.said}")
        while not box:
            yield
        reply = box[0]
        if not reply.ok:
            words = reply.refusal.words if reply.refusal is not None else "refused"
            raise RuntimeError(f"{commands[0].verb} {commands[0].id}: {words}")
        yield
        return reply

    def set(self, pid: str, value: Any) -> Iterator[None]:
        """Param `pid` set: a toggle by a bool, an enum by its choice's name, else its value."""
        arg = "on" if isinstance(value, bool) else "choice" if isinstance(value, str) else "value"
        yield from self.send(Command("set", pid, {arg: value}))

    def add(self, kind: str, of: str | None = None) -> Iterator[None]:
        """A node of `kind` added to GRAPH; its name (``instances.1``)."""
        reply = yield from self.send(Command("add_node", kind, {} if of is None else {"of": of}))
        return reply.results[0]["nodes"][-1].removeprefix("render:")

    def wire(self, src: str, dst: str) -> Iterator[None]:
        yield from self.send(Command("wire", dst, {"from": src}))

    def unwire(self, src: str, dst: str) -> Iterator[None]:
        yield from self.send(Command("unwire", dst, {"from": src}))

    def load(self, name: str) -> Iterator[None]:
        """The library's loadable patch `name` loaded on air."""
        yield from self.send(Command("load", LOADABLE, {"name": name, "air": True}))


def prepare(home: Path) -> None:
    """A driven home: an empty library of its own and the dream off, unless it
    names a library already."""
    home.mkdir(parents=True, exist_ok=True)
    if machinestore.read(home, machinestore.LIBRARY).get("path"):
        return
    # the library is a folder of its own beside the machine's files: with no
    # library path there is no library, and the home is never one
    lib = home / LIBRARY
    lib.mkdir(exist_ok=True)
    machinestore.write(home, machinestore.LIBRARY, {"path": str(lib)})
    machinestore.write(home, "dream", DREAM)


def run(path: Path, out: Path, *, every: int = 2, home: Path | None = None,
        script: Callable[..., Any] | None = None) -> int:
    """The script in the file `path` (its `script`, or `script` when given)
    against an engine and a panel process of its own; 0 once it ran to its end."""
    out = out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    home = (home or Path(tempfile.mkdtemp(prefix="hyperspace-drive-"))).resolve()
    prepare(home)
    folder = Path(tempfile.mkdtemp(prefix="hs-"))      # short: its sockets' paths have a limit
    key, address = os.urandom(16), str(folder / "drive.sock")
    before = {k: os.environ.get(k) for k in ("HYPERSPACE_HOME", "HYPERSPACE_ENGINE")}
    os.environ.update(HYPERSPACE_HOME=str(home), HYPERSPACE_ENGINE=str(folder))
    env = dict(os.environ, PYTHONUNBUFFERED="1",
               **{driven_engine.ADDRESS_ENV: address, driven_engine.KEY_ENV: key.hex()})
    proc = subprocess.Popen(
        [sys.executable, str(ROOT / "tools" / "driven_engine.py"), "--script", str(path.resolve()),
         "--out", str(out), "--every", str(every), "--", "--engine", "--no-panel"],
        env=env, stdin=subprocess.DEVNULL)
    rig: list[Rig] = []
    try:
        conn = _connect(address, key, proc)
        if not conn.poll(UP_S):
            raise SystemExit("the engine never ran a frame")
        conn.recv()                                     # ready
        body = script or driven_engine.load(path).script

        def stepped(d: Any, panel: Any, h: Rig) -> Iterator[None]:
            h.record(True)
            try:
                for _ in body(d, panel, h):
                    h.hear()                            # a task beside the script that failed
                    yield
                yield from d.park()
            finally:
                h.record(False)

        def rigged(host: Any, where: Path) -> Rig:
            rig.append(Rig(host, where, conn=conn, proc=proc, home=home, every=every))
            return rig[0]

        code = panel_harness.run(stepped, out, folder, settle=SETTLE, harness=rigged)
    finally:
        _stop(proc)
        for k, v in before.items():
            os.environ.pop(k, None) if v is None else os.environ.update({k: v})
    shots = rig[0].shots if rig else []
    with contextlib.suppress(OSError, ValueError):
        shots = sorted(shots + json.loads((out / "engine_frames.json").read_text()),
                       key=lambda s: (s["window"], s["frame"]))
    (out / "frames.json").write_text(json.dumps(shots, indent=0))
    (out / "engine_frames.json").unlink(missing_ok=True)
    print(f"{len(shots)} frames in {out}; home {home}")
    if proc.returncode != 0:
        print(f"the engine exited {proc.returncode}", file=sys.stderr)
        return 1
    return code


def _connect(address: str, key: bytes, proc: subprocess.Popen) -> Any:
    """The connection to the engine process, or SystemExit if it ends first."""
    end = time.monotonic() + UP_S
    while proc.poll() is None and time.monotonic() < end:
        try:
            return Client(address, authkey=key)
        except (FileNotFoundError, ConnectionRefusedError):
            time.sleep(0.1)
    raise SystemExit(f"the engine did not start (exit {proc.poll()})")


def _stop(proc: subprocess.Popen) -> None:
    if proc.poll() is None:
        proc.send_signal(signal.SIGINT)
    try:
        proc.wait(QUIT_S)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("script", type=Path, help="a file defining script(d, panel, h)")
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--every", type=int, default=2, help="capture every Nth frame (default 2)")
    ap.add_argument("--home", type=Path, help="a home to use (default: a fresh temp folder)")
    a = ap.parse_args()
    return run(a.script, a.out, every=a.every, home=a.home)


if __name__ == "__main__":
    sys.exit(main())
