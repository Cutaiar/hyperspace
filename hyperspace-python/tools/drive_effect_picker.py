"""tools/app_driver.py script: GRAPH's effect picker in the real
app — opened as the right-click picker's **effects…** opens it, the tiles
filling in as the renderer makes their previews, a search, a hovered tile
playing its loop, a click adding the effect unwired, and that node's
thumbnail: the test card through it, though it reaches nothing.

    uv run python tools/app_driver.py tools/drive_effect_picker.py --out /tmp/picker

The frames worth a look are named in ``<out>/marks.json`` (written when
``EFFECT_PICKER_MARKS`` names a file; the panel's frame numbers).
"""

import json
import os

from imgui_bundle import imgui

from hyperspace import ui_effect_picker as fxpick
from hyperspace import ui_graph

MARKS: dict[str, int] = {}


def _mark(h, name: str) -> None:
    MARKS[name] = h.n
    path = os.environ.get("EFFECT_PICKER_MARKS")
    if path:
        with open(path, "w") as f:
            json.dump(MARKS, f)


def script(d, panel, h):
    st = ui_graph._state(panel)
    yield from d.park()
    yield from d.wait(30)
    at = ui_graph.in_view(panel)
    fxpick.open_picker(st, "add", (at[0] + 600.0, at[1] + 360.0))   # (the menu row's action)
    yield from d.wait(50)                # the previews: 3 passes a frame, stills first
    _mark(h, "open")
    yield from d.wait(4)
    for ch in "wave":
        yield from d.type(ch)
    yield from d.wait(6)
    _mark(h, "searched")
    yield from d.wait(2)
    for _ in "wave":
        yield from d.key(imgui.Key.backspace)
    yield from d.wait(6)
    yield from d.move(fxpick.TILE.format("kaleido"), frames=1)      # onto Kaleidoscope's tile
    yield from d.wait(30)                # its loop made (24 cells) and playing
    _mark(h, "hovered")
    yield from d.wait(1)
    _mark(h, "hovered.2")
    yield from d.wait(3)
    _mark(h, "hovered.3")
    yield from d.press(True)
    yield from d.press(False)
    yield from d.park()
    yield from d.wait(40)
    _mark(h, "added")
    yield from d.wait(4)
    # the effects that read an aux (Blend, Displace): their tips say so, and
    # their previews have a known disc wired in
    fxpick.open_picker(st, "add", (at[0] + 600.0, at[1] + 520.0))
    yield from d.wait(6)
    for ch in "aux":
        yield from d.type(ch)
    yield from d.wait(4)
    yield from d.move(fxpick.TILE.format("displace"), frames=1)
    yield from d.wait(30)
    _mark(h, "aux")
    yield from d.wait(4)
