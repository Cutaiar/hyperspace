"""An ENUM as a radio group: every choice in view, the one it holds filled.

A choice reads as a picture where every choice of the param has one
(`GLYPHS`), and `ui_fields.radio` then names the chosen one beside the label;
otherwise each reads as its name. Cells are equal, wrap onto as many rows as the width
needs, and a click picks. While a desk encoder is partway to the next choice
(`Param.lean`) a bar under the chosen cell grows toward that side.
"""

from __future__ import annotations

import math
import random
from itertools import pairwise

from imgui_bundle import imgui

from . import ui

CELL_H = 26.0
ICON_CELL_W = 40.0      # px: the narrowest a cell holding a picture is
PAD_X = 8.0             # px either side of a cell's words
GAP = 3.0
BAR_H = 2.0


def _wave(fn, steps: int = 24) -> list[tuple[float, float]]:
    return [(i / steps, fn(i / steps)) for i in range(steps + 1)]


_NOISE = random.Random(3)

# a choice's picture, as a line through (x, y) in the unit square, y up
GLYPHS: dict[str, list[tuple[float, float]]] = {
    "sine": _wave(lambda x: 0.5 + 0.5 * math.sin(2 * math.pi * x)),
    "triangle": [(0, 0.5), (0.25, 1), (0.75, 0), (1, 0.5)],
    "square": [(0, 0), (0, 1), (0.5, 1), (0.5, 0), (1, 0), (1, 1)],
    "saw": [(0, 0), (0.5, 1), (0.5, 0), (1, 1), (1, 0)],
    "noise": [(i / 8, _NOISE.random()) for i in range(9)],
}


def pictured(names) -> bool:
    return bool(names) and all(n in GLYPHS for n in names)


def _columns(names, w: float) -> int:
    if pictured(names):
        cell = ICON_CELL_W
    else:
        imgui.push_font(ui._FONTS["micro"], ui.FONT_MICRO)
        cell = max((imgui.calc_text_size(n).x for n in names), default=0.0) + 2 * PAD_X
        imgui.pop_font()
    return max(1, min(len(names), int((w + GAP) // (cell + GAP))))


def height(names, w: float) -> float:
    """The room `draw` takes for `names` in a rectangle `w` wide."""
    rows = math.ceil(len(names) / _columns(names, w))
    return rows * (CELL_H + GAP) + BAR_H


def draw(panel, k, pid: str, rect, faded: bool = False) -> bool:
    """Enum `pid`'s choices in `rect` (`cells`); True when a click picked
    another."""
    p = panel._view(pid)
    got = cells(panel, k, pid, rect, p.names, int(p.base or 0), faded)
    if got is None:
        return False
    panel._choose(p, got)
    return True


def cells(panel, k, pid: str, rect, names, cur: int, faded: bool = False) -> int | None:
    """`names` as cells in `rect`, `cur` filled, for param `pid`; the index a
    click picked, else None: nothing is written here. `faded`: a click takes
    nothing. Each cell opens the param's menu, and the whole group is its
    ``##<pid>`` item, submitted last so a cell takes the mouse first."""
    x, y, w, h = rect
    p = panel._view(pid)
    icons = pictured(names)
    dl = k.dl
    cols = _columns(names, w)
    cw = (w - GAP * (cols - 1)) / cols
    picked = None
    for i, name in enumerate(names):
        cx, cy = x + (i % cols) * (cw + GAP), y + (i // cols) * (CELL_H + GAP)
        imgui.set_cursor_screen_pos(imgui.ImVec2(cx, cy))
        hit = imgui.invisible_button(f"##{pid}.{i}", imgui.ImVec2(cw, CELL_H))
        hot, on = imgui.is_item_hovered(), i == cur
        a, b = imgui.ImVec2(cx, cy), imgui.ImVec2(cx + cw, cy + CELL_H)
        dl.add_rect_filled(a, b, ui.u32(ui.RED if on else ui.CARD), ui.ROUND / 2)
        dl.add_rect(a, b, ui.u32(ui.RED if on else ui.TEXT if hot else ui.LINE), ui.ROUND / 2)
        ink = ui.TEXT if on or hot else ui.DIM
        if icons:
            gw, gh = min(cw - 2 * PAD_X, 24.0), CELL_H - 14.0
            ox, oy = cx + (cw - gw) / 2, cy + (CELL_H + gh) / 2
            line = [imgui.ImVec2(ox + px * gw, oy - py * gh) for px, py in GLYPHS[name]]
            for p0, p1 in pairwise(line):
                dl.add_line(p0, p1, ui.u32(ink), 1.5)
            if hot:
                ui.tooltip(name)
        else:
            imgui.push_font(ui._FONTS["micro"], ui.FONT_MICRO)
            size = imgui.calc_text_size(name)
            imgui.pop_font()
            dl.add_text(ui._FONTS["micro"], ui.FONT_MICRO,
                        imgui.ImVec2(cx + (cw - size.x) / 2, cy + (CELL_H - size.y) / 2), ui.u32(ink), name)
        if on and p.lean:
            reach = abs(p.lean) * cw / 2
            left = cx + cw / 2 - (reach if p.lean < 0 else 0.0)
            dl.add_rect_filled(imgui.ImVec2(left, cy + CELL_H + 1),
                               imgui.ImVec2(left + reach, cy + CELL_H + 1 + BAR_H), ui.u32(ui.TEXT))
        panel._ctx_label(p)
        if hit and not on and not faded:
            picked = i
    imgui.set_cursor_screen_pos(imgui.ImVec2(x, y))
    imgui.invisible_button(f"##{pid}", imgui.ImVec2(w, h - BAR_H))
    panel._tip(p)
    panel._ctx(p)
    panel._learn_frame(p)
    panel._mod_dot(p)
    return picked
