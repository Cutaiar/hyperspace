"""A file dragged from another app (`drag_source.py`) onto the panel and onto
output 1's window."""

from __future__ import annotations

import os
import select
import subprocess
import sys
from pathlib import Path

from common import MEDIA
from kit import Ui

from macos import os_input
from macos.common_os import capture, front, guard, origin
from macos.os_input import Input

SOURCE = Path(__file__).with_name("drag_source.py")


def script(d, panel, h):
    ui = Ui(d, panel, h)
    g = guard()
    mouse = Input(g)
    yield from ui.fresh()
    engine_pid = int(os.environ["HYPERSPACE_SUITE_ENGINE_PID"])

    def filled(name):
        return any(str(sid).endswith(name) for c in ui.engine.channels().values() for sid in c["bin"])

    def drag(name, target_pid, label):
        yield from front(ui)
        mine = [w for w in os_input.Mac.windows() if w["pid"] == target_pid and w["layer"] == 0]
        ui.check(f"{label} has a window on screen", bool(mine), "none: run with the windows shown")
        x, y, w, hh = mine[0]["rect"]
        # beside the target where there is room, else over its far corner
        src = (x - 200.0, y + 40.0) if x >= 220 else (x + w + 40.0, y + 40.0)
        source = subprocess.Popen([sys.executable, str(SOURCE), str(MEDIA / name), str(src[0]), str(src[1])],
                                  stdout=subprocess.PIPE, text=True)
        try:
            ui.check("the drag source opens", bool(select.select([source.stdout], [], [], 10)[0]), "no window")
            g.roots.add(source.pid)
            os_input.activate(source.pid)
            yield from d.wait(40)
            start = (src[0] + 80.0, src[1] + 110.0)
            # a point of the target the source does not cover
            spot = next(((x + w * fx, y + hh * fy) for fx in (0.5, 0.75, 0.25) for fy in (0.6, 0.8, 0.4)
                         if os_input.covering(os_input.Mac.windows(), (x + w * fx, y + hh * fy)) == target_pid),
                        None)
            ui.check(f"{label} has a clear point to drop on", spot is not None, mine)
            yield from mouse.drag(start, spot)
            yield from ui.until(f"a file dropped on {label} fills a cell", lambda: filled(name),
                                ui.engine.channels, seconds=10)
        finally:
            g.roots.discard(source.pid)
            source.kill()
            source.wait()

    def onto_panel():
        yield from drag("red.png", os.getpid(), "the panel")
        capture(ui, "dropped")

    def onto_output():
        yield from drag("blue.png", engine_pid, "output 1")

    assert origin() is not None
    for name, gen in (("drop on the panel", onto_panel), ("drop on output 1", onto_output)):
        yield from ui.step(name, gen())
    ui.done()
