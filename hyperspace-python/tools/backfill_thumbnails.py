#!/usr/bin/env python3
"""Make the thumbnail of every loadable patch in the library that has none.

    uv run python tools/backfill_thumbnails.py
    uv run python tools/backfill_thumbnails.py --folder Party --redo

Quit Hyperspace first: this is the app itself, on this machine's home and
library (``$HYPERSPACE_HOME``, else ``~/Hyperspace``; ``--home`` names
another), started as ``hyperspace --laptop`` starts it: one plain render
window and the controls on the primary screen, no display row read or
written. It then goes through the patches by itself and closes.

Each patch lacking ``<slug>.png`` is loaded on the panel's deck, drawn for
``--frames`` frames (media opens, a feedback look fills), and its thumbnail
is asked for the way a save asks (`Library.want_thumb`): the same snapshot,
the same size, the same atomic write. Nothing is saved: no patch file is
written, and the tool checks that itself, comparing every ``.json`` under
the library's ``loadable/`` before and after; a difference is a failure
(exit 1).

``--redo`` retakes the thumbnails that are there too; ``--folder`` keeps to
one library folder. A patch that will not load, or wires nothing into
output 1, is listed and left without a thumbnail.

Off the Mac, run it under the virtual display (``xvfb-run -a``).
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

SETTLE = 20      # frames before the first load: the app's own start is over
WARM = 45        # frames a patch is drawn before its picture is taken
PATIENCE = 240   # frames a picture may take to reach the disk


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


def wanted(lib, names: list[str], folder: str | None, redo: bool) -> list[tuple[str, Path]]:
    """The patches to take, as (listed name, file): those under `folder` when
    one is named, those with no thumbnail unless `redo`."""
    from hyperspace.library import LOADABLE, thumb_path

    out = []
    for name in names:
        if folder is not None and not name.startswith(folder.strip("/") + "/"):
            continue
        path = lib.path_of(LOADABLE, name)
        if path is not None and (redo or not thumb_path(path).is_file()):
            out.append((name, path))
    return out


def _stamp(path: Path) -> int:
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return 0


def script(panel, report: dict, folder: str | None, redo: bool, warm: int):
    """One step a frame: each wanted patch loaded, drawn, its thumbnail asked
    for and waited for. Fills `report` (`run`)."""
    from hyperspace.library import LOADABLE, LibraryError, thumb_path

    lib = panel.library
    base = Path(lib.home) / LOADABLE
    report["library"] = str(lib.home)
    before = digests(base)
    pending = wanted(lib, lib.list(LOADABLE), folder, redo)
    report["pending"] = len(pending)
    for k, (name, path) in enumerate(pending, 1):
        try:
            lib.load(LOADABLE, name)
        except (LibraryError, OSError, ValueError) as e:
            report["failed"].append((name, f"did not load: {e}"))
            continue
        for _ in range(warm):
            yield
        png = thumb_path(path)
        was = _stamp(png)
        lib.want_thumb(path)
        for _ in range(PATIENCE):
            yield
            if _stamp(png) != was:
                break
        if _stamp(png) != was:
            report["made"].append(name)
            print(f"[{k}/{len(pending)}] {name}", flush=True)
        else:
            report["failed"].append((name, "no picture: nothing reaches output 1, or it did not draw"))
    after = digests(base)
    report["changed"] = sorted(k for k in before.keys() | after.keys()
                               if before.get(k) != after.get(k))


def run(home: Path | None = None, folder: str | None = None, redo: bool = False,
        warm: int = WARM) -> dict:
    """Run the app (on `home` when one is named) and take the thumbnails.
    Returns the report: ``library``, ``pending``, ``made``, ``failed`` (name and
    why) and ``changed`` (the patch files that differ afterwards: none, or
    the run failed)."""
    if home is not None:
        os.environ["HYPERSPACE_HOME"] = str(home)
    os.environ.setdefault("HYPERSPACE_FRAMES", "10000000")

    import glfw

    from hyperspace import app, ui

    report: dict = {"library": "", "pending": 0, "made": [], "failed": [], "changed": []}
    st = {"n": 0, "action": None, "done": False}
    draw = ui.Panel.draw    # DEBT: tools-drive-in-process-panel

    def step(panel):
        st["n"] += 1
        if st["done"] or st["n"] < SETTLE:
            return
        if st["action"] is None:
            st["action"] = script(panel, report, folder, redo, warm)
        try:
            next(st["action"])
        except StopIteration:
            st["done"] = True
            glfw.set_window_should_close(glfw.get_current_context(), True)

    def stepped(self, dt, fps):
        try:
            draw(self, dt, fps)
        finally:
            step(self)

    ui.Panel.draw = stepped
    argv, sys.argv = sys.argv, [sys.argv[0], "--laptop", "--panel", "here"]    # app.main parses its own flags
    try:
        app.main()
    finally:
        ui.Panel.draw = draw
        sys.argv = argv
    return report


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--home", type=Path,
                    help="the machine's home (default: $HYPERSPACE_HOME, else ~/Hyperspace)")
    ap.add_argument("--folder", help="only the patches in this library folder")
    ap.add_argument("--redo", action="store_true", help="retake the thumbnails already there")
    ap.add_argument("--frames", type=int, default=WARM,
                    help=f"frames a patch is drawn before its picture is taken (default {WARM})")
    a = ap.parse_args()
    report = run(a.home, folder=a.folder, redo=a.redo, warm=max(1, a.frames))
    print(f"{len(report['made'])} of {report['pending']} thumbnails made in {report['library']}")
    for name, why in report["failed"]:
        print(f"  {name}: {why}")
    if report["changed"]:
        print("patch files differ after the run:", ", ".join(report["changed"]), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
