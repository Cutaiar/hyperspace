"""The engine process of `tools/app_driver.py`: the app, run with no panel of
its own, answering the driving process over a local socket.

    python tools/driven_engine.py --script FILE --out DIR -- --engine --no-panel

After each frame it takes what the driver sent: a call of one of the script's
functions, ``fn(e, *args)`` with `e` the `Engine` (its `host`, the app's
`app.Host`; its frame number `n`; a `state` that lasts the run; the `out`
folder). A function that returns a generator is stepped once a frame until it
ends, and answers with what it returned. While recording is on, every
``--every``-th frame of each window the engine swaps (output 1's render
window and any further outputs') lands in ``DIR/<window>/NNNNN.png``, listed
in ``DIR/engine_frames.json``. The driver gone, the app quits.

It listens at the address, and with the key, `app_driver` puts in the
environment, and starts the app once the driver has connected."""

from __future__ import annotations

import argparse
import ctypes
import importlib.util
import inspect
import json
import os
import sys
import traceback
from multiprocessing.connection import Listener
from pathlib import Path
from types import SimpleNamespace
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))      # ui_driver and support live beside the tests

ADDRESS_ENV, KEY_ENV = "HYPERSPACE_DRIVE_ADDRESS", "HYPERSPACE_DRIVE_KEY"


def load(path: Path) -> Any:
    """The module in the file `path`."""
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def window_name(title: str) -> str:
    """The folder a window's frames go in: its title's last part."""
    name = title.split("—")[-1].strip()
    name = "".join(c if c.isalnum() else "-" for c in name.lower()) or "window"
    return "output-controls" if name == "controls" else name     # the panel's own folder


class Engine:
    def __init__(self, script: Any, conn: Any, out: Path, every: int):
        self.script, self.conn, self.out, self.every = script, conn, out, every
        self.host: Any = None
        self.n = 0                              # frames run
        self.state = SimpleNamespace()          # the script's, between its calls
        self.recording = False
        self.shots: list[dict] = []
        self._tasks: list[tuple[int, Any]] = []

    def _answer(self, ident: int, ok: bool, value: Any) -> None:
        self.conn.send(("done", ident, ok, value))

    def _call(self, ident: int, name: str, args: tuple) -> None:
        try:
            got = getattr(self.script, name)(self, *args)
            if inspect.isgenerator(got):
                self._tasks.append((ident, got))
            else:
                self._answer(ident, True, got)
        except BaseException:  # noqa: BLE001 — a script's SystemExit is its failure too
            self._answer(ident, False, traceback.format_exc())

    def step(self, host: Any) -> None:
        """After one frame: the driver's asks, then each running call's next step."""
        first, self.host = self.host is None, host
        self.n += 1
        try:
            if first:
                self.conn.send(("ready",))
            while self.conn.poll(0):
                kind, *rest = self.conn.recv()
                if kind == "record":
                    self.recording = rest[0]
                else:
                    self._call(*rest)
            for task in list(self._tasks):
                ident, gen = task
                try:
                    next(gen)
                except StopIteration as done:
                    self._tasks.remove(task)
                    self._answer(ident, True, done.value)
                except BaseException:  # noqa: BLE001
                    self._tasks.remove(task)
                    self._answer(ident, False, traceback.format_exc())
        except (EOFError, OSError):             # the driver is gone
            host.quit()

    def capture(self, window: Any) -> None:
        """Before a swap: the back buffer, on a frame the recording takes."""
        import glfw
        import numpy as np
        from OpenGL import GL
        from PIL import Image

        if not self.recording or self.n % self.every:
            return
        name = window_name(glfw.get_window_title(window) or "window")
        w, h = glfw.get_framebuffer_size(window)
        if w <= 0 or h <= 0:
            return
        GL.glReadBuffer(GL.GL_BACK)
        GL.glPixelStorei(GL.GL_PACK_ALIGNMENT, 1)
        raw = GL.glReadPixels(0, 0, w, h, GL.GL_RGB, GL.GL_UNSIGNED_BYTE)
        px = np.frombuffer(ctypes.string_at(raw, len(raw)), dtype=np.uint8).reshape(h, w, 3)[::-1]
        path = self.out / name / f"{self.n:05d}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(px).save(path, compress_level=1)
        self.shots.append({"frame": self.n, "window": name, "png": str(path.relative_to(self.out)),
                           "mouse": [-1.0, -1.0]})


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--script", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--every", type=int, default=2)
    argv = sys.argv[1:]
    cut = argv.index("--") if "--" in argv else len(argv)
    a, app_args = ap.parse_args(argv[:cut]), argv[cut + 1:]

    import glfw

    from hyperspace import app

    with Listener(os.environ[ADDRESS_ENV], authkey=bytes.fromhex(os.environ[KEY_ENV])) as listener:
        conn = listener.accept()
    engine = Engine(load(a.script), conn, a.out, max(1, a.every))
    frame, swap = app.frame, glfw.swap_buffers

    def stepped(host: Any, now: float, dt: float, fps: float) -> bool:
        ok = frame(host, now, dt, fps)
        engine.step(host)
        return ok

    def captured(window: Any) -> None:
        engine.capture(window)
        swap(window)

    app.frame, glfw.swap_buffers = stepped, captured
    try:
        app.main(app_args)
    finally:
        (a.out / "engine_frames.json").write_text(json.dumps(engine.shots))


if __name__ == "__main__":
    main()
