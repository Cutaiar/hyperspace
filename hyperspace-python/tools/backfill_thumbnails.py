#!/usr/bin/env python3
"""Make the thumbnail of every loadable patch in the library that has none.

    uv run python tools/backfill_thumbnails.py
    uv run python tools/backfill_thumbnails.py --folder Party --redo

Quit Hyperspace first: this starts an engine of its own on this machine's home
and library (``$HYPERSPACE_HOME``, else ``~/Hyperspace``; ``--home`` names
another), as ``hyperspace --laptop --engine --no-panel``: one plain render
window on the primary screen, no panel, no display row read or written. Where
an engine already runs, it is refused. The tool is the engine's client in the
``panel`` role; it goes through the patches by itself and stops the engine.

Each patch lacking ``<slug>.png`` is loaded on air, drawn for ``--warm``
seconds (media opens, a feedback look fills), and its thumbnail is asked for
with the ``retake`` verb: the same snapshot, the same size, the same atomic
write as a save's. Nothing is saved: no patch file is written, and the tool
checks that itself, comparing every ``.json`` under the library's ``loadable/``
before and after; a difference is a failure (exit 1).

``--redo`` retakes the thumbnails that are there too; ``--folder`` keeps to
one library folder. A patch that will not load, or wires nothing into
output 1, is listed and left without a thumbnail.

Off the Mac, run it under the virtual display (``xvfb-run -a``).
"""

from __future__ import annotations

import argparse
import hashlib
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hyperspace import daemon
from hyperspace.library import LOADABLE, thumb_path
from hyperspace.surface import Batch, Command
from hyperspace.surface.refusal import Refusal

WARM_S = 2.0        # seconds a patch is drawn before its picture is taken
PATIENCE_S = 20.0   # seconds a picture may take to reach the disk
POLL_S = 0.1
UP_S = 120.0        # an engine's start, as slow as software GL makes it
QUIT_S = 30.0


class Engine:
    """The engine this tool starts, and its session with it: `read` a surface
    read, `send` a command, `wait` while it draws."""

    def __init__(self) -> None:
        self.proc = subprocess.Popen(
            [sys.executable, "-c", "from hyperspace.cli import run; run()",
             "--laptop", "--engine", "--no-panel"], cwd=str(ROOT), stdin=subprocess.DEVNULL)
        try:
            self._connect()
        except BaseException:
            self.close()
            raise

    def _connect(self) -> None:
        from hyperspace.surface.wire.remote import Connection, RemoteDevice, RemoteSurface

        end = time.monotonic() + UP_S
        while (daemon.owner() or {}).get("pid") != self.proc.pid:
            if self.proc.poll() is not None or time.monotonic() > end:
                raise SystemExit("the engine did not start: quit Hyperspace first")
            time.sleep(POLL_S)
        self.conn = Connection.connect(daemon.folder(), name="backfill")
        self.api, self.device = RemoteSurface(self.conn), RemoteDevice(self.conn)
        self.me = self.api.hello("backfill")

    def read(self, name: str, *args: Any, **kwargs: Any) -> Any:
        got = self.api.read_now(name, self.me, *args, **kwargs)
        if isinstance(got, Refusal):
            raise RuntimeError(f"{name}: {got.words}")  # noqa: TRY004 — a refusal, not a type
        return got

    def send(self, command: Command) -> str:
        """`command` landed; "" or why the engine refused it."""
        box: list[Any] = []
        busy = self.device.send(self.me, Batch(self.me.id, (command,)), box.append)
        if busy is not None:
            return busy.words
        end = time.monotonic() + UP_S
        while not box:
            if self.proc.poll() is not None or time.monotonic() > end:
                raise RuntimeError(f"the engine stopped answering at {command.verb}")
            self.conn.pump(POLL_S)
        reply = box[0]
        return "" if reply.ok else reply.refusal.words if reply.refusal is not None else "refused"

    def wait(self, seconds: float) -> None:
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0:
            self.conn.pump(left)

    def close(self) -> None:
        conn = getattr(self, "conn", None)
        if conn is not None:
            conn.close()
        if self.proc.poll() is None:
            self.proc.send_signal(signal.SIGINT)
        try:
            self.proc.wait(QUIT_S)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()


def digests(library: Path) -> dict[str, str]:
    """Every ``.json`` under the folder `library`, by its path there: its
    bytes' hash."""
    out = {}
    for p in sorted(library.rglob("*.json")):
        try:
            out[p.relative_to(library).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
        except OSError:
            out[p.relative_to(library).as_posix()] = "unreadable"
    return out


def paths(engine: Any, base: Path) -> dict[str, Path]:
    """Each listed loadable patch's file, by its name: what the engine calls
    every ``.json`` under `base`."""
    out: dict[str, Path] = {}
    for p in sorted(base.rglob("*.json")):
        name = engine.read("files", LOADABLE, at=str(p)).get("at")
        if name is not None:
            out.setdefault(name, p)
    return out


def wanted(files: dict[str, Path], names: list[str], folder: str | None,
           redo: bool) -> list[tuple[str, Path]]:
    """The patches to take, as (listed name, file): those under `folder` when
    one is named, those with no thumbnail unless `redo`."""
    out = []
    for name in names:
        if folder is not None and not name.startswith(folder.strip("/") + "/"):
            continue
        path = files.get(name)
        if path is not None and (redo or not thumb_path(path).is_file()):
            out.append((name, path))
    return out


def _stamp(path: Path) -> int:
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return 0


def script(engine: Any, report: dict, folder: str | None, redo: bool, warm: float) -> None:
    """Each wanted patch loaded, drawn, its thumbnail asked for and waited for.
    Fills `report` (`run`)."""
    listed = engine.read("files", LOADABLE)
    base = Path(listed["home"])
    report["library"] = str(base.parent)
    before = digests(base)
    pending = wanted(paths(engine, base), listed["items"], folder, redo)
    report["pending"] = len(pending)
    for k, (name, path) in enumerate(pending, 1):
        why = engine.send(Command("load", LOADABLE, {"name": name, "air": True}))
        if why:
            report["failed"].append((name, f"did not load: {why}"))
            continue
        engine.wait(warm)
        png = thumb_path(path)
        was = _stamp(png)
        why = engine.send(Command("retake", LOADABLE))
        for _ in range(0 if why else int(PATIENCE_S / POLL_S)):
            engine.wait(POLL_S)
            if _stamp(png) != was:
                break
        if _stamp(png) != was:
            report["made"].append(name)
            print(f"[{k}/{len(pending)}] {name}", flush=True)
        else:
            report["failed"].append((name, why or "no picture: nothing reaches output 1, or it did not draw"))
    after = digests(base)
    report["changed"] = sorted(k for k in before.keys() | after.keys()
                               if before.get(k) != after.get(k))


def run(home: Path | None = None, folder: str | None = None, redo: bool = False,
        warm: float = WARM_S) -> dict:
    """Start an engine (on `home` when one is named) and take the thumbnails.
    Returns the report: ``library``, ``pending``, ``made``, ``failed`` (name and
    why) and ``changed`` (the patch files that differ afterwards: none, or
    the run failed)."""
    if home is not None:
        os.environ["HYPERSPACE_HOME"] = str(home)
    # the engine runs from another folder: a relative path means the caller's
    for name in ("HYPERSPACE_HOME", daemon.ENV):
        if os.environ.get(name):
            os.environ[name] = str(Path(os.environ[name]).expanduser().resolve())
    report: dict = {"library": "", "pending": 0, "made": [], "failed": [], "changed": []}
    engine = Engine()
    try:
        script(engine, report, folder, redo, warm)
    finally:
        engine.close()
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--home", type=Path,
                    help="the machine's home (default: $HYPERSPACE_HOME, else ~/Hyperspace)")
    ap.add_argument("--folder", help="only the patches in this library folder")
    ap.add_argument("--redo", action="store_true", help="retake the thumbnails already there")
    ap.add_argument("--warm", type=float, default=WARM_S,
                    help=f"seconds a patch is drawn before its picture is taken (default {WARM_S})")
    a = ap.parse_args()
    report = run(a.home, folder=a.folder, redo=a.redo, warm=max(0.1, a.warm))
    print(f"{len(report['made'])} of {report['pending']} thumbnails made in {report['library']}")
    for name, why in report["failed"]:
        print(f"  {name}: {why}")
    if report["changed"]:
        print("patch files differ after the run:", ", ".join(report["changed"]), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
