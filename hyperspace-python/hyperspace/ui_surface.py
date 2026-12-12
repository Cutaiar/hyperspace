"""A display's surface, edited from its row in the output section: its slices and its
masks, on canvases in the shape of the display's window, the same handles drawn on the
projector while the editor is open.

What a surface is, and the file it goes to, is `surfaces.py` and `surfacelist.py`. The page
reaches them through the panel's client alone (`surface.projection`): it reads a display's
row, its window's size and flips and whether the editor is open there (`projection`), and
writes with two verbs. ``surface_editor`` opens and closes the editor, one display at a time,
and says what the projector shows for it: the test card, solo, the selected slice and the
handles. ``surface`` chooses a surface: a tick, a key, a click and a let-go are each one step
on the meta controller's undo stack (⌘Z over this section takes it back). A drag's frames are
drafts (``held``), one batch a frame under one gesture (`PanelClient.drag`), shown on the
projector as it goes and on the canvas at once; its let-go chooses, so a drag is one step.
What is selected, the mode and the drag under way are the panel's own (`Editor`), never the
engine's: the projector reads only the handles the editor sends. A row that changes other
than by the editor's own choice (an undo, the other Mac's) drops the selection, which names
handles by place.

- **slices**: the list, in draw order (a later slice on top): select, tick on or off, move
  up or down; **add**, **duplicate**, **delete**, a name and a feather for the selected one,
  and **split** the picture in N across or down (the slices replaced by N side by side).
  Two canvases: the **wall** (the window, each slice's `dst` quad) and the **source** (the
  picture, each slice's `src` quad); a click selects the slice under it in either. A
  corner is dragged; ← → ↑ ↓ move the selected one a pixel of the projector, ⇧ ten. On the
  wall, corners of other slices within `WELD_PX` move with it (welded), and a corner
  dragged near another slice's snaps onto it; ⌥ held as it is taken moves it alone, and as
  it is dragged, snaps to nothing. **solo** shows the selected slice alone with the test
  card. **reset** puts the slice's `dst` back on its `src`.
- **warp**: the selected slice bent by a grid of control points over its pin. **warp**
  gives it a cols × rows grid (3 × 3 to begin with) that bends nothing; a new cols or rows
  resamples the curve, so the shape stays; **spline** (through every point) or **linear**;
  **clear warp** gives back the pin. On the wall a click takes a control point, ⇧-click
  adds or drops one, and a drag from empty wall selects the points in its box; a click on
  a grid line takes its whole row or column. A drag moves the selected points together;
  ⌘-drag spreads or squeezes them about their centre; ← → ↑ ↓ move them a pixel of the
  projector, ⇧ ten. The test card's lines follow the warp's grid.
- **masks**: **new mask** starts one; each click on the wall adds a point, and a click on
  its first point (or Enter) closes it. A mask's point is dragged or nudged the same way;
  ⌥-click on a mask's edge adds a point there, ⌫ removes the selected point (a mask left
  under three points goes). Each mask has its feather, invert and remove. Masks are the
  display's, over every slice.

Each canvas leaves `MARGIN` clear past its edge, and a wall handle goes no further, so one
dragged off the window can always be picked again; a source handle stays on the picture.
The editor closes when it is not drawn (`SurfaceList.look`): leaving the section takes the
test card off the projector.

While a handle is selected, or a mask is being drawn, the keys are the editor's: the loop's
↑ / ↓ and key rows don't hear them (`imgui.set_next_frame_want_capture_keyboard`, which the
host reads as typing). Esc lets go.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from itertools import pairwise
from typing import Any

import numpy as np
from imgui_bundle import imgui

from . import surfaces, ui, ui_client
from .outputs import MARK_CORNER, MARK_POINT, MARK_SELECTED, MAX_MARKS
from .surface import Command
from .surfaces import Mask, Slice, Surface

DEFAULT_SIZE = (1920, 1080)          # a display with no window open here
CANVAS_MAX_H = 360.0                 # px of the panel, the wall
SOURCE_MAX_H = 220.0                 # px of the panel, the source
NUDGE, NUDGE_BIG = 1.0, 10.0         # px of the projector
WELD_PX = 4.0                        # px of the projector: `dst` corners this near move as one
SPLIT_MAX = 8
SPLIT_W = 60.0                       # px of the panel, the split count's slider
# the canvas's clear room past the window's edge on every side, a fraction of the window:
# a handle is dragged or nudged no further, so it can always be picked again
MARGIN = 0.12

TIP_OPEN = ("Slices and masks for this display: which part of the picture lands where on "
            "the surfaces the projector shows it on, and where light is let through. Kept "
            "for this display on both Macs, and never in a loadable patch.")
TIP_ON = "Off shows the picture as it is, and forgets nothing."
TIP_CARD = "The projector shows a test grid in place of the picture, through the slices and masks."
TIP_HANDLES = "The handles drawn on the projector too, while this is open."
TIP_SLICES = ("Each slice takes its part of the picture (the source) onto its own quad of "
              "the wall. A later slice in the list is drawn on top.")
TIP_MASKS = ("Light passes inside a mask; an inverted mask blacks out inside it. With no "
             "plain mask everything passes. Alt-click an edge to add a point; Backspace "
             "removes the selected one.")
TIP_WALL = ("Drag a corner to where it should land. Arrow keys move the selected corner a "
            "pixel of the projector, shift ten. Corners of slices that meet move together; "
            "hold Alt as you take one to pull it apart.")
TIP_SOURCE = "Drag a corner to choose the part of the picture this slice shows."
TIP_SLICE_ON = "Off: this slice is not drawn, and is kept."
TIP_SOLO = "The projector shows only the selected slice, with the test grid, to place one face at a time."
TIP_RESET = "The slice's quad on the wall put back where its part of the picture is."
TIP_SPLIT = "Replaces the slices with the whole picture cut in this many, side by side or stacked."
TIP_SLICE_FEATHER = "The width of the slice's soft edge, inside it, in pixels of the projector."
TIP_FEATHER = "The width of the mask's soft edge, in pixels of the projector."
TIP_WARP = ("Bend the selected slice onto a curved surface, or straighten a lens's bend, "
            "with a grid of points over its corner pin.")
TIP_WARP_WALL = ("Click a point to take it, shift-click to add or drop one, drag across "
                 "the wall to take the points in a box; click a grid line for its row or "
                 "column. Drag to move them, Cmd-drag to spread or squeeze them; arrow "
                 "keys move them a pixel of the projector, shift ten.")
TIP_CELLS = "The grid's columns and rows: a new size keeps the shape."
TIP_SPLINE = "A smooth curve through every point."
TIP_LINEAR = "Straight between the points: a faceted shape."
TIP_UNWARP = "Takes the grid away: the slice is its corner pin again."
# a drag's undo step, by what it moves
_DRAGGED = {"dst": "move a corner on the wall", "src": "move a corner of the source",
            "point": "move a mask point"}
_WARPED = {"move": "move warp points", "spread": "spread warp points", "box": "warp points"}
LINE_STEPS = 8                       # a grid line drawn on the wall in this many pieces per cell


@dataclass
class Editor:
    """The editor on display `tag`, as the panel keeps it: what it shows and what is selected,
    the drag under way, and what it has sent the engine (`projection`).

    `picked` is the selected handle: ("dst", slice, corner) on the wall, ("src", slice,
    corner) on the source, ("point", mask, i); `welded` the (slice, corner)s a `dst` drag
    moves; `points` the selected slice's selected control points (warp); `gesture` the warp
    canvas's drag under way: ("move" | "spread", the surface as it began, where it began) or
    ("box", where it began, the points selected before it); `resizing` the surface a cols
    or rows slider's drag began from; `grab` the picked handle less the cursor, as it was
    taken; `adding` a new mask's points so far. `draft` is what a drag under way shows,
    chosen when it ends."""

    tag: str
    testcard: bool = False
    handles: bool = True            # the handles on the projector too
    mode: str = "slices"            # "slices", "warp" or "masks": what the canvases edit
    slice: int = 0                  # the selected slice
    solo: bool = False              # the projector shows the selected slice alone, the test card
    split: int = 2                  # how many slices the split helpers make
    picked: tuple = ()
    welded: tuple[tuple[int, int], ...] = ()
    points: tuple[int, ...] = ()
    gesture: tuple = ()
    resizing: Surface | None = None
    cells: tuple[int, int] = (3, 3)  # the size a new warp gets
    grab: tuple[float, float] = (0.0, 0.0)
    adding: tuple[tuple[float, float], ...] | None = None
    draft: Surface | None = None
    size: tuple[int, int] = DEFAULT_SIZE      # the window's, in px
    flips: tuple[bool, bool] = (False, False)
    stored: Surface = surfaces.NONE  # the display's surface as last read
    seen: Surface | None = None      # …as the frame before read it, to tell a new row
    chosen: list = field(default_factory=list)  # surfaces sent to be chosen, not yet read back
    sends: list = field(default_factory=list)   # (surface, label) to choose, this frame
    drag: tuple = ()                 # (gesture key, its draft, label), this frame
    shown: dict = field(default_factory=dict)   # what the projector was last told


# the rows as last parsed, by display: (the row as read, its surface)
_PARSED: dict[str, tuple[Any, Surface]] = {}


def _read(panel, tag: str) -> dict[str, Any] | None:
    client = ui_client.of(panel)
    return client.projection(tag) if client is not None else None


def surface_of(got: dict[str, Any]) -> Surface:
    """The surface a `projection` read holds, parsed once per row."""
    row = got["row"]
    if row is None:
        return surfaces.NONE
    have = _PARSED.get(got["tag"])
    if have is not None and have[0] is row:
        return have[1]
    s = surfaces.read(row)[0]
    _PARSED[got["tag"]] = (row, s)
    return s


def editor(panel, tag: str) -> Editor:
    """The panel's editor on `tag`: a fresh one where it held another display's."""
    got = panel.__dict__.get("surface_editor")
    if got is None or got.tag != tag:
        got = panel.__dict__["surface_editor"] = Editor(tag)
    return got


def opened_on(panel, tag: str) -> bool:
    got = _read(panel, tag)
    return bool(got and got["open"])


def toggle(panel, tag: str) -> None:
    """Open the editor on `tag`, afresh, or close it there."""
    client = ui_client.of(panel)
    if client is None:
        return
    opening = not opened_on(panel, tag)
    if opening:
        panel.__dict__["surface_editor"] = Editor(tag)
    client.send(Command("surface_editor", tag, {"open": opening}),
                label=f"surface editor {'open' if opening else 'closed'} on {tag}")


def chip(panel, tag: str, k: int) -> None:
    """The row's way in: **surface** with what it does beside it."""
    got = _read(panel, tag)
    if got is None:
        return
    words = surface_of(got).words()
    label = f"surface{' · ' + words if words else ''}##display.{k}.surface"
    if ui.chip(label, lit=got["open"]):
        toggle(panel, tag)
    if imgui.is_item_hovered():
        ui.tooltip(TIP_OPEN)


def _sel(s: Surface, e: Editor) -> int:
    """The selected slice, kept inside the list."""
    e.slice = min(max(e.slice, 0), len(s.slices) - 1)
    return e.slice


def marks(s: Surface, e: Editor) -> tuple[tuple[float, float, int], ...]:
    """The handles the projector shows for `e`: the selected slice's corners (others
    small; none but its own while solo), or the masks' points."""
    if not e.handles:
        return ()
    out: list[tuple[float, float, int]] = []
    if e.mode == "warp":
        pts = surfaces.control_points(s.slices[_sel(s, e)])
        chosen = set(e.points)
        sel = [(p[0], p[1], MARK_SELECTED) for i, p in enumerate(pts) if i in chosen]
        rest = [(p[0], p[1], MARK_POINT) for i, p in enumerate(pts) if i not in chosen]
        return tuple((sel + rest)[:MAX_MARKS])           # DEBT: surface-warp-marks-cap
    if e.mode == "slices":
        sel = _sel(s, e)
        held = set(e.welded) if e.picked[:1] == ("dst",) else set()
        for i, sl in enumerate(s.slices):
            if e.solo and i != sel:
                continue
            for c, p in enumerate(sl.dst):
                kind = (MARK_SELECTED if (i, c) in held or e.picked == ("dst", i, c)
                        else MARK_CORNER if i == sel else MARK_POINT)
                out.append((p[0], p[1], kind))
    else:
        for m_i, m in enumerate(s.masks):
            for i, p in enumerate(m.points):
                out.append((p[0], p[1], MARK_SELECTED if e.picked == ("point", m_i, i)
                            else MARK_POINT))
        for p in e.adding or ():
            out.append((p[0], p[1], MARK_SELECTED))
    return tuple(out[:MAX_MARKS])


# ---------------------------------------------------------------- choosing

def _now(e: Editor) -> Surface:
    """The surface as the editor draws it: a drag's draft, else the last it chose that has
    not landed yet, else the display's as read."""
    if e.draft is not None:
        return e.draft
    return e.chosen[-1] if e.chosen else e.stored


def _choose(e: Editor, s: Surface, label: str) -> None:
    """`s` chosen: one step, sent when the frame's editor is drawn (`_send`)."""
    e.sends.append((s, label))
    e.chosen.append(s)
    e.draft = None


def _hold(e: Editor, key: str, s: Surface, label: str) -> None:
    """`s` shown while drag `key` holds it: a draft, the frame's write of the gesture."""
    e.draft = s
    e.drag = (key, s, label)


def _let_go(e: Editor, label: str) -> None:
    """The drag's draft chosen."""
    if e.draft is not None:
        _choose(e, e.draft, label)


def _follow(e: Editor, stored: Surface) -> None:
    """The display's surface as read this frame. A row the editor chose is read back, and
    what it chose before it has landed or been refused; any other new row (an undo, the
    other Mac's) drops the selection, which names handles by place."""
    if stored is not e.seen and stored != e.seen:
        mine = next((i for i, s in enumerate(e.chosen) if s == stored), None)
        if mine is not None:
            del e.chosen[:mine + 1]
        elif e.seen is not None:
            e.picked, e.welded, e.adding, e.draft = (), (), None, None
            e.points, e.gesture, e.resizing = (), (), None
            e.chosen.clear()
    e.seen = e.stored = stored


def _refused(e: Editor, chosen: Surface | None = None):
    """What a reply to the editor's write does: a choice refused is no longer awaited, and
    what the projector shows is sent again whole, since that write may have carried it."""
    def heard(reply) -> None:
        if reply.ok and not any(r.get("superseded") for r in reply.results):
            return
        e.shown.clear()
        if chosen is not None and not reply.ok:
            e.chosen[:] = [s for s in e.chosen if s is not chosen]
    return heard


def _send(panel, e: Editor, *, handles: bool = True) -> None:
    """The frame's writes: the choices, each a batch and a step; the drag's draft; and what
    the projector shows (no handles but with `handles`), where it changed, in the same batch
    as one of those. So a frame of a drag is one batch."""
    client = ui_client.of(panel)
    s = _now(e)
    want = {"testcard": e.testcard, "solo": e.solo, "slice": _sel(s, e),
            "marks": [list(m) for m in marks(s, e)] if handles else []}
    show = {k: v for k, v in want.items() if e.shown.get(k) != v}
    sends, drag = e.sends, e.drag
    e.sends, e.drag = [], ()
    if client is None:
        return
    e.shown.update(show)
    view = [Command("surface_editor", e.tag, show)] if show else []
    if drag:
        # whole, as a newer frame of the drag takes the place of this one while it waits
        key, draft, label = drag
        client.drag(key, Command("surface", e.tag, {"surface": surfaces.row_of(draft, 0.0),
                                                     "held": True}),
                    Command("surface_editor", e.tag, want), label=label, heard=_refused(e))
        view = []
    for chosen, label in sends:
        client.send(Command("surface", e.tag, {"surface": surfaces.row_of(chosen, 0.0)}), *view,
                    label=label, heard=_refused(e, chosen))
        view = []
    if view:
        client.send(*view, label="surface editor", heard=_refused(e))


def _handles(s: Surface, e: Editor, which: str) -> list[tuple[tuple, surfaces.Point]]:
    """(what it is, where) of each handle the canvas `which` ("dst" the wall, "src" the
    source) can pick, the selected slice's first."""
    if e.mode == "slices":
        sel = _sel(s, e)
        order = [sel] + [i for i in range(len(s.slices)) if i != sel]
        return [((which, i, c), p) for i in order
                for c, p in enumerate(getattr(s.slices[i], which))]
    return [(("point", m_i, i), p) for m_i, m in enumerate(s.masks) for i, p in enumerate(m.points)]


def _clamped(p: surfaces.Point, which: str) -> surfaces.Point:
    lo, hi = (-MARGIN, 1.0 + MARGIN) if which != "src" else (0.0, 1.0)
    return min(max(p[0], lo), hi), min(max(p[1], lo), hi)


def _moved(s: Surface, e: Editor, p: surfaces.Point) -> Surface | None:
    """`s` with the picked handle (and every corner welded to it) at `p`, or None where that
    would leave no quad."""
    picked = e.picked
    p = _clamped(p, picked[0])
    if picked[0] in ("dst", "src"):
        group = e.welded if picked[0] == "dst" and e.welded else (picked[1:],)
        return surfaces.moved_corners(s, group, p, picked[0])
    _, m_i, i = picked
    m = s.masks[m_i]
    pts = list(m.points)
    pts[i] = p
    return surfaces.with_mask(s, m_i, replace(m, points=tuple(pts)))


def _weld(s: Surface, e: Editor, size: tuple[int, int], alone: bool) -> None:
    """The corners the picked `dst` corner moves with: those within `WELD_PX`, none with ⌥."""
    if e.picked[:1] == ("dst",):
        at = (e.picked[1], e.picked[2])
        e.welded = (at,) if alone else surfaces.welded(s.slices, at, size, WELD_PX)
    else:
        e.welded = ()


def _near_edge(m: Mask, p: surfaces.Point, size: tuple[float, float]) -> int | None:
    """The edge of `m` (its end point's index) within reach of `p` on the canvas."""
    best, at = ui.HANDLE_PICK, None
    for i in range(len(m.points)):
        a, b = m.points[i - 1], m.points[i]
        ax, ay, bx, by = a[0] * size[0], a[1] * size[1], b[0] * size[0], b[1] * size[1]
        px, py = p[0] * size[0], p[1] * size[1]
        ex, ey = bx - ax, by - ay
        t = max(0.0, min(1.0, ((px - ax) * ex + (py - ay) * ey) / max(ex * ex + ey * ey, 1e-9)))
        d = ((ax + t * ex - px) ** 2 + (ay + t * ey - py) ** 2) ** 0.5
        if d < best:
            best, at = d, i
    return at


# ---------------------------------------------------------------- the canvases

def window_rect(canvas: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
    """Where the window's outline sits in the canvas's rect (x0, y0, x1, y1): `MARGIN` of it
    clear on every side, room for a handle past the window's edge."""
    x0, y0, x1, y1 = canvas
    k = 1.0 + 2.0 * MARGIN
    w, h = (x1 - x0) / k, (y1 - y0) / k
    return x0 + MARGIN * w, y0 + MARGIN * h, x0 + MARGIN * w + w, y0 + MARGIN * h + h


def _canvas(s: Surface, e: Editor, k: int, which: str = "dst") -> None:
    """The wall (`which` "dst": the window, each slice's quad on it, the masks) or the
    source ("src": the picture, each slice's part of it)."""
    size = e.size
    k_all = 1.0 + 2.0 * MARGIN
    w = imgui.get_content_region_avail().x / k_all
    h = min(w * size[1] / size[0], (CANVAS_MAX_H if which == "dst" else SOURCE_MAX_H) / k_all)
    w = h * size[0] / size[1]
    top = imgui.get_cursor_screen_pos()
    c0 = imgui.ImVec2(top.x + MARGIN * w, top.y + MARGIN * h)
    dl = imgui.get_window_draw_list()

    def at(p) -> imgui.ImVec2:
        return imgui.ImVec2(c0.x + p[0] * w, c0.y + p[1] * h)

    name = "canvas" if which == "dst" else "source"
    imgui.invisible_button(f"##surface.{k}.{name}", imgui.ImVec2(w * k_all, h * k_all))
    hovered, active = imgui.is_item_hovered(), imgui.is_item_active()
    if hovered and not active and not e.picked:
        ui.tooltip(TIP_WALL if which == "dst" else TIP_SOURCE)
    io = imgui.get_io()
    mouse = imgui.get_mouse_pos()
    here = ((mouse.x - c0.x) / w, (mouse.y - c0.y) / h)
    flip_x, flip_y = e.flips
    if flip_x:
        here = (1.0 - here[0], here[1])
    if flip_y:
        here = (here[0], 1.0 - here[1])

    def shown(p) -> imgui.ImVec2:            # a window point as the canvas draws it
        return at((1.0 - p[0] if flip_x else p[0], 1.0 - p[1] if flip_y else p[1]))

    col = imgui.get_color_u32
    slicing = e.mode == "slices"
    sel = _sel(s, e)
    dl.add_rect_filled(c0, imgui.ImVec2(c0.x + w, c0.y + h), col(ui.PAD_BG))
    dl.add_rect(c0, imgui.ImVec2(c0.x + w, c0.y + h), col(ui.LINE))
    for i, sl in enumerate(s.slices):
        quad = [shown(p) for p in getattr(sl, which)]
        lit = slicing and i == sel
        tone = ui.TEXT if lit else ui.DIM if slicing and sl.on else ui.FAINT
        for c in range(4):
            dl.add_line(quad[c], quad[(c + 1) % 4], col(tone), 1.5 if lit else 1.0)
        if slicing and len(s.slices) > 1:
            words = sl.name or str(i + 1)
            mid = imgui.ImVec2(sum(q.x for q in quad) / 4, sum(q.y for q in quad) / 4)
            half = imgui.calc_text_size(words)
            dl.add_text(imgui.ImVec2(mid.x - half.x / 2, mid.y - half.y / 2), col(tone), words)
    if which == "dst":
        for m in s.masks:
            pts = [shown(p) for p in m.points]
            for i in range(len(pts)):
                dl.add_line(pts[i - 1], pts[i], col(ui.RED if m.invert else ui.DIM if slicing
                                                   else ui.TEXT), 1.5)
    if e.adding:
        pts = [shown(p) for p in e.adding]
        for i in range(1, len(pts)):
            dl.add_line(pts[i - 1], pts[i], col(ui.RED), 1.5)
        if hovered:
            dl.add_line(pts[-1], mouse, col(ui.FAINT), 1.0)
    held = set(e.welded) if e.picked[:1] == (which,) else set()
    for what, p in reversed(_handles(s, e, which)):
        if slicing and what[1] != sel:
            dl.add_circle_filled(shown(p), ui.HANDLE_R * 0.6, col(ui.FAINT))
            continue
        on = what == e.picked or (slicing and (what[1], what[2]) in held)
        dl.add_circle_filled(shown(p), ui.HANDLE_R, col(ui.RED if on else ui.TEXT))
    for p in e.adding or ():
        dl.add_circle_filled(shown(p), ui.HANDLE_R, col(ui.RED))

    def near(p) -> bool:
        q = shown(p)
        return ((q.x - mouse.x) ** 2 + (q.y - mouse.y) ** 2) ** 0.5 <= ui.HANDLE_PICK

    if hovered and imgui.is_mouse_clicked(imgui.MouseButton_.left):
        if e.adding is not None:
            if len(e.adding) >= 3 and near(e.adding[0]):
                _close_new(s, e)
            elif len(e.adding) < surfaces.MAX_POINTS:
                e.adding = (*e.adding, here)
            return
        picked = next((what for what, p in _handles(s, e, which) if near(p)), ())
        if not picked and not slicing and io.key_alt:
            for m_i, m in enumerate(s.masks):
                edge = _near_edge(m, here, (w, h))
                if edge is not None and len(m.points) < surfaces.MAX_POINTS:
                    pts = (*m.points[:edge], here, *m.points[edge:])
                    _choose(e, surfaces.with_mask(s, m_i, replace(m, points=pts)), "add a mask point")
                    picked = ("point", m_i, edge)
                    break
        if slicing:
            if picked:
                e.slice = picked[1]
            else:
                under = [i for i, sl in enumerate(s.slices) if surfaces.inside(getattr(sl, which), here)]
                if under:
                    e.slice = under[-1]
        e.picked = picked
        _weld(s, e, size, io.key_alt)
        p = dict(_handles(s, e, which)).get(picked) if picked else None
        e.grab = (p[0] - here[0], p[1] - here[1]) if p is not None else (0.0, 0.0)
    if active and e.picked[:1] in ((which,), ("point",)) and imgui.is_mouse_dragging(
            imgui.MouseButton_.left):
        to = (here[0] + e.grab[0], here[1] + e.grab[1])
        moved = None
        if which == "dst" and slicing and not io.key_alt:
            reach = ui.HANDLE_PICK * size[0] / w        # the pick's reach, in px of the window
            base = e.draft if e.draft is not None else s
            snap = surfaces.snapped(base.slices, e.welded, to, size, reach)
            if snap != to:
                moved = _moved(s, e, snap)              # None where the snap folds a slice
        if moved is None:
            moved = _moved(s, e, to)
        if moved is not None:
            _hold(e, f"surface.{e.tag}.{which}", moved, _DRAGGED[e.picked[0]])
    elif e.draft is not None and not imgui.is_mouse_down(imgui.MouseButton_.left):
        _let_go(e, _DRAGGED[e.picked[0]] if e.picked else "drag on the wall")


def _close_new(s: Surface, e: Editor) -> None:
    pts = e.adding or ()
    e.adding = None
    if len(pts) >= 3 and len(s.masks) < surfaces.MAX_MASKS:
        _choose(e, surfaces.with_mask(s, len(s.masks), Mask(tuple(pts))), "new mask")
        e.picked = ("point", len(s.masks), 0)


def _keys(s: Surface, e: Editor) -> None:
    """The arrows, Enter and Backspace, while the panel has no text field typing."""
    io = imgui.get_io()
    if io.want_text_input:
        return
    if e.adding is not None:
        if imgui.is_key_pressed(imgui.Key.enter):
            _close_new(s, e)
        elif imgui.is_key_pressed(imgui.Key.escape):
            e.adding = None
        return
    if e.mode == "warp":
        _warp_keys(s, e)
        return
    if not e.picked:
        return
    if imgui.is_key_pressed(imgui.Key.escape):
        e.picked, e.welded = (), ()
        return
    step = NUDGE_BIG if io.key_shift else NUDGE
    size = e.size
    for key, (dx, dy) in ((imgui.Key.left_arrow, (-1, 0)), (imgui.Key.right_arrow, (1, 0)),
                          (imgui.Key.up_arrow, (0, -1)), (imgui.Key.down_arrow, (0, 1))):
        if imgui.is_key_pressed(key):
            p = dict(_handles(s, e, e.picked[0])).get(e.picked)
            if p is not None:
                _weld(s, e, size, io.key_alt)
                moved = _moved(s, e, (p[0] + dx * step / size[0], p[1] + dy * step / size[1]))
                if moved is not None:
                    _choose(e, moved, "nudge " + _DRAGGED[e.picked[0]].removeprefix("move "))
            return
    if e.picked[0] == "point" and imgui.is_key_pressed(imgui.Key.backspace):
        _, m_i, i = e.picked
        m = s.masks[m_i]
        pts = m.points[:i] + m.points[i + 1:]
        _choose(e, surfaces.with_mask(s, m_i, replace(m, points=pts) if len(pts) >= 3 else None),
                "remove a mask point")
        e.picked = ()


# ---------------------------------------------------------------- the pane

def body(panel, tag: str, k: int) -> None:
    """The editor for the display `tag`, under its row, drawn on `panel`: its sliders are
    the panel's raw sliders (`Panel._raw_slider`)."""
    got = _read(panel, tag)
    if got is None or not got["open"]:
        return
    e = editor(panel, tag)
    _follow(e, surface_of(got))
    e.size = (int(got["size"][0]), int(got["size"][1])) if got["size"] else DEFAULT_SIZE
    e.flips = (bool(got["flips"][0]), bool(got["flips"][1]))
    s = _now(e)
    size = e.size
    if got["refusal"]:
        # nothing could keep an edit: the words, and no control that looks as if it took
        e.draft, e.picked, e.points, e.adding, e.gesture = None, (), (), None, ()
        e.sends, e.drag = [], ()
        imgui.text_wrapped(got["refusal"])
        _send(panel, e, handles=False)
        return
    hit, on = ui.checkbox(f"on##surface.{k}.on", s.on)
    if imgui.is_item_hovered():
        ui.tooltip(TIP_ON)
    if hit:
        _choose(e, replace(s, on=on), f"surface {'on' if on else 'off'}")
    ui.beside(ui.check_w("test card"))
    hit, card = ui.checkbox(f"test card##surface.{k}.card", e.testcard)
    if imgui.is_item_hovered():
        ui.tooltip(TIP_CARD)
    if hit:
        e.testcard = card
    ui.beside(ui.check_w("handles"))
    hit, handles = ui.checkbox(f"handles##surface.{k}.handles", e.handles)
    if imgui.is_item_hovered():
        ui.tooltip(TIP_HANDLES)
    if hit:
        e.handles = handles
    modes = ("slices", "warp", "masks")
    mode = ui.chip_group([f"{m}##surface.{k}.{m}" for m in modes],
                         lit=[e.mode == m for m in modes], tips=[TIP_SLICES, TIP_WARP, TIP_MASKS])
    if mode is not None:
        e.mode, e.picked, e.welded, e.adding = modes[mode], (), (), None
        e.points, e.gesture = (), ()
    if e.mode == "slices":
        _slice_rows(panel, _now(e), e, k)
        imgui.text_disabled("wall")
        _canvas(_now(e), e, k, "dst")
        imgui.text_disabled("source")
        _canvas(_now(e), e, k, "src")
    elif e.mode == "warp":
        _warp_rows(panel, _now(e), e, k)
        _warp_canvas(_now(e), e, k)
    else:
        if e.adding is None and len(s.masks) < surfaces.MAX_MASKS:
            ui.beside(ui.chip_w("new mask"))
            if ui.chip(f"new mask##surface.{k}.new"):
                e.adding, e.picked = (), ()
        elif e.adding is not None:
            imgui.text_disabled("click to add points; the first point or Enter closes it")
        _canvas(_now(e), e, k, "dst")
    _keys(_now(e), e)
    if e.mode == "masks":
        _mask_rows(panel, _now(e), e, k)
    if e.picked or e.points or e.adding is not None:
        # the keys are the editor's while a handle is held, not the loop's (↑ / ↓, the rows)
        imgui.set_next_frame_want_capture_keyboard(True)
    imgui.text_disabled(f"{size[0]} × {size[1]} px")
    _send(panel, e)


def _slice_rows(panel, s: Surface, e: Editor, k: int) -> None:
    """The slice list, in draw order, and the selected slice's name, feather, solo and
    reset; add, duplicate, delete and split."""
    sel = _sel(s, e)
    fh = imgui.get_frame_height()
    gap = imgui.get_style().item_spacing.x
    many = len(s.slices) > 1
    for i, sl in enumerate(s.slices):
        hit, on = ui.checkbox(f"##surface.{k}.slice.{i}.on", sl.on)
        if imgui.is_item_hovered():
            ui.tooltip(TIP_SLICE_ON)
        if hit:
            _choose(e, surfaces.with_slice(s, i, replace(sl, on=on)),
                    f"{sl.name or f'slice {i + 1}'} {'on' if on else 'off'}")
        imgui.same_line()
        room = imgui.get_content_region_avail().x - (2 * (fh + gap) if many else 0.0)
        why = surfaces.quad_refusal(sl.src) or surfaces.quad_refusal(sl.dst)
        words = (sl.name or f"slice {i + 1}") + (f" · not drawn: {why}" if why else "")
        clicked, _ = imgui.selectable(f"{words}##surface.{k}.slice.{i}", i == sel, 0,
                                      imgui.ImVec2(max(room, 1.0), fh))
        if clicked and i != sel:
            e.slice, e.picked, e.welded = i, (), ()
        if many:
            imgui.same_line()
            if ui.arrow_button(f"##surface.{k}.slice.{i}.up", imgui.Dir.up) and i > 0:
                _reorder(s, e, i, i - 1)
            imgui.same_line()
            if ui.arrow_button(f"##surface.{k}.slice.{i}.down", imgui.Dir.down) and i < len(s.slices) - 1:
                _reorder(s, e, i, i + 1)
    s = _now(e)
    sel = _sel(s, e)
    full = len(s.slices) >= surfaces.MAX_SLICES
    if not full and ui.chip(f"add##surface.{k}.add"):
        _choose(e, surfaces.with_slices(s, (*s.slices, Slice(name=f"slice {len(s.slices) + 1}"))),
                "add a slice")
        e.slice, e.picked = len(s.slices), ()
        return
    if not full:
        ui.beside(ui.chip_w("duplicate"))
        if ui.chip(f"duplicate##surface.{k}.duplicate"):
            out = list(s.slices)
            out.insert(sel + 1, s.slices[sel])
            _choose(e, surfaces.with_slices(s, out), "duplicate a slice")
            e.slice, e.picked = sel + 1, ()
            return
    if many:
        if not full:
            ui.beside(ui.chip_w("delete"))
        if ui.chip(f"delete##surface.{k}.delete"):
            _choose(e, surfaces.with_slices(s, s.slices[:sel] + s.slices[sel + 1:]), "delete a slice")
            e.slice, e.picked, e.welded = max(sel - 1, 0), (), ()
            return
    ui.beside(ui.chip_w("reset"))
    if ui.chip(f"reset##surface.{k}.reset"):
        _choose(e, surfaces.with_slice(s, sel, replace(s.slices[sel], dst=s.slices[sel].src)),
                "reset a slice")
        e.picked = ()
    if imgui.is_item_hovered():
        ui.tooltip(TIP_RESET)
    sl = s.slices[sel]
    imgui.set_next_item_width(-1)
    hit, name = ui.input_text_with_hint(f"##surface.{k}.name", f"slice {sel + 1}", sl.name)
    if hit:
        _choose(e, surfaces.with_slice(s, sel, replace(sl, name=name[:surfaces.MAX_NAME])),
                "name a slice")
        s = _now(e)
        sl = s.slices[sel]
    hit, f = panel._raw_slider(f"surface.{k}.feather", sl.feather, 0.0, surfaces.MAX_FEATHER,
                               "feather %.0f px", TIP_SLICE_FEATHER)
    if hit:
        _hold(e, f"surface.{e.tag}.feather", surfaces.with_slice(
            s, sel, replace(sl, feather=surfaces.clamp_feather(f))), "slice feather")
    if imgui.is_item_deactivated_after_edit():
        _let_go(e, "slice feather")
    hit, solo = ui.checkbox(f"solo##surface.{k}.solo", e.solo)
    if imgui.is_item_hovered():
        ui.tooltip(TIP_SOLO)
    if hit:
        e.solo = solo
    ui.beside(ui.chip_w("split", "across", "down") + SPLIT_W)
    imgui.align_text_to_frame_padding()
    imgui.text_disabled("split in")
    if imgui.is_item_hovered():
        ui.tooltip(TIP_SPLIT)
    imgui.same_line()
    hit, n = panel._raw_slider(f"surface.{k}.split", e.split, 2, SPLIT_MAX, "%d", TIP_SPLIT,
                               SPLIT_W)
    if hit:
        e.split = _whole(n, 2, SPLIT_MAX)
    for across, words in ((True, "across"), (False, "down")):
        ui.beside(ui.chip_w(words))
        if ui.chip(f"{words}##surface.{k}.split.{words}"):
            _choose(e, surfaces.with_slices(s, surfaces.split(e.split, across)), f"split {words}")
            e.slice, e.picked, e.welded = 0, (), ()
            return


def _whole(v: float, lo: int, hi: int) -> int:
    """A count slider's value as the count: the nearest whole number in `lo`..`hi`, `lo` for
    no number. The slider is a raw (float) one, so a ⇧ fine drag moves the count a tenth as
    fast."""
    return min(max(round(v), lo), hi) if math.isfinite(v) else lo


def _reorder(s: Surface, e: Editor, i: int, j: int) -> None:
    """Slice `i` to place `j` in the draw order, the selection following it."""
    out = list(s.slices)
    out.insert(j, out.pop(i))
    _choose(e, surfaces.with_slices(s, out), "reorder the slices")
    if e.slice == i:
        e.slice = j
    elif e.slice == j:
        e.slice = i
    e.picked, e.welded = (), ()


def _mask_rows(panel, s: Surface, e: Editor, k: int) -> None:
    for m_i, m in enumerate(s.masks):
        imgui.align_text_to_frame_padding()
        imgui.text(f"mask {m_i + 1}")
        imgui.same_line()
        hit, inv = ui.checkbox(f"invert##surface.{k}.mask.{m_i}.invert", m.invert)
        if hit:
            _choose(e, surfaces.with_mask(s, m_i, replace(m, invert=inv)),
                    f"mask {m_i + 1} {'inverted' if inv else 'plain'}")
        ui.beside(ui.chip_w("remove"))
        if ui.chip(f"remove##surface.{k}.mask.{m_i}.remove"):
            _choose(e, surfaces.with_mask(s, m_i, None), f"remove mask {m_i + 1}")
            e.picked = ()
            return
        hit, f = panel._raw_slider(f"surface.{k}.mask.{m_i}.feather", m.feather, 0.0,
                                   surfaces.MAX_FEATHER, "feather %.0f px", TIP_FEATHER)
        if hit:
            _hold(e, f"surface.{e.tag}.mask.{m_i}.feather", surfaces.with_mask(
                s, m_i, replace(m, feather=surfaces.clamp_feather(f))), "mask feather")
        if imgui.is_item_deactivated_after_edit():
            _let_go(e, "mask feather")


# ---------------------------------------------------------------- the warp

def _warp_rows(panel, s: Surface, e: Editor, k: int) -> None:
    """The selected slice's warp: **warp** with a size, or its cols, rows, curve and
    **clear warp**."""
    sel = _sel(s, e)
    sl = s.slices[sel]
    imgui.text_disabled(ui.fit_text(sl.name or f"slice {sel + 1}", imgui.get_content_region_avail().x))
    g = sl.grid
    cols, rows = (g.cols, g.rows) if g is not None else e.cells
    gap = imgui.get_style().item_spacing.x
    half = max((imgui.get_content_region_avail().x - gap) / 2.0, 1.0)
    for axis, n in (("cols", cols), ("rows", rows)):
        if axis == "rows":
            imgui.same_line()
        hit, v = panel._raw_slider(f"surface.{k}.{axis}", n, 1, surfaces.MAX_CELLS, f"{axis} %d",
                                   TIP_CELLS, half)
        if imgui.is_item_activated() and g is not None:
            e.resizing = s
        v = _whole(v, 1, surfaces.MAX_CELLS)
        if hit and v != n:
            size = (v, rows) if axis == "cols" else (cols, v)
            if g is None:
                e.cells = size
            else:
                base = e.resizing if e.resizing is not None else s
                b = base.slices[sel]
                _hold(e, f"surface.{e.tag}.{axis}", surfaces.with_slice(
                    base, sel, surfaces.warped(b, *size, b.grid.curve if b.grid else g.curve)),
                    f"warp {axis}")
                e.points = ()
        if imgui.is_item_deactivated():
            _let_go(e, f"warp {axis}")
            e.resizing = None
    if g is None:
        ui.beside(ui.chip_w("warp"))
        if ui.chip(f"warp##surface.{k}.grid"):
            _choose(e, surfaces.with_slice(s, sel, surfaces.warped(sl, *e.cells)), "warp a slice")
            e.points = ()
        if imgui.is_item_hovered():
            ui.tooltip(TIP_WARP)
        return
    for curve, tip in (("spline", TIP_SPLINE), ("linear", TIP_LINEAR)):
        ui.beside(ui.chip_w(curve))
        if ui.chip(f"{curve}##surface.{k}.{curve}", lit=g.curve == curve) and g.curve != curve:
            _choose(e, surfaces.with_slice(s, sel, surfaces.warped(sl, g.cols, g.rows, curve)),
                    f"{curve} warp")
        if imgui.is_item_hovered():
            ui.tooltip(tip)
    ui.beside(ui.chip_w("clear warp"))
    if ui.chip(f"clear warp##surface.{k}.unwarp"):
        _choose(e, surfaces.with_slice(s, sel, replace(sl, grid=None)), "clear warp")
        e.points, e.gesture = (), ()
    if imgui.is_item_hovered():
        ui.tooltip(TIP_UNWARP)


def _grid_lines(sl: Slice) -> tuple[list[list[surfaces.Point]], list[list[surfaces.Point]]]:
    """(each row's line, each column's line) of `sl`'s grid on the window, as points."""
    g = sl.grid
    if g is None:
        return [], []
    along_u = np.linspace(0.0, 1.0, g.cols * LINE_STEPS + 1)
    along_v = np.linspace(0.0, 1.0, g.rows * LINE_STEPS + 1)
    rows = surfaces.lattice(sl, along_u, np.linspace(0.0, 1.0, g.rows + 1))
    cols = surfaces.lattice(sl, np.linspace(0.0, 1.0, g.cols + 1), along_v)
    return ([[(float(x), float(y)) for x, y in line] for line in rows],
            [[(float(x), float(y)) for x, y in cols[:, i]] for i in range(g.cols + 1)])


def _off_line(line, q, at) -> float:
    """How far the canvas point `q` is from the polyline `line` (window points, drawn by
    `at`), in panel px."""
    best = float("inf")
    pts = [at(p) for p in line]
    for a, b in pairwise(pts):
        ex, ey = b.x - a.x, b.y - a.y
        t = max(0.0, min(1.0, ((q.x - a.x) * ex + (q.y - a.y) * ey) / max(ex * ex + ey * ey, 1e-9)))
        best = min(best, ((a.x + t * ex - q.x) ** 2 + (a.y + t * ey - q.y) ** 2) ** 0.5)
    return best


def _spread(points: dict[int, surfaces.Point], k: float) -> dict[int, surfaces.Point]:
    """`points` moved `k` times as far from their centre."""
    cx = sum(p[0] for p in points.values()) / len(points)
    cy = sum(p[1] for p in points.values()) / len(points)
    return {i: (cx + (p[0] - cx) * k, cy + (p[1] - cy) * k) for i, p in points.items()}


def _reach(sl: Slice, at) -> list[float]:
    """How near, in panel px, a click takes each control point of `sl`: `ui.HANDLE_PICK`,
    or less where its neighbours are nearer than that, so a click takes the point under it
    and the space between points stays for a line or a box; never less than the handle as
    drawn."""
    g = sl.grid
    if g is None:
        return []
    pts = [at(p) for p in surfaces.control_points(sl)]
    out = []
    for row in range(g.rows + 1):
        for col in range(g.cols + 1):
            a = pts[g.index(col, row)]
            step = float("inf")
            for c, r in ((col - 1, row), (col + 1, row), (col, row - 1), (col, row + 1)):
                if 0 <= c <= g.cols and 0 <= r <= g.rows:
                    b = pts[g.index(c, r)]
                    step = min(step, ((a.x - b.x) ** 2 + (a.y - b.y) ** 2) ** 0.5)
            out.append(max(min(ui.HANDLE_PICK, 0.4 * step), ui.HANDLE_R * 0.7))
    return out


def _held(p: surfaces.Point) -> surfaces.Point:
    return _clamped(p, "dst")


def _warp_canvas(s: Surface, e: Editor, k: int) -> None:
    """The wall with the selected slice's grid on it: its lines, its control points, the
    selection and the box being dragged."""
    size = e.size
    k_all = 1.0 + 2.0 * MARGIN
    w = imgui.get_content_region_avail().x / k_all
    h = min(w * size[1] / size[0], CANVAS_MAX_H / k_all)
    w = h * size[0] / size[1]
    top = imgui.get_cursor_screen_pos()
    c0 = imgui.ImVec2(top.x + MARGIN * w, top.y + MARGIN * h)
    dl = imgui.get_window_draw_list()
    flip_x, flip_y = e.flips

    def at(p) -> imgui.ImVec2:               # a window point as the canvas draws it
        x, y = (1.0 - p[0] if flip_x else p[0]), (1.0 - p[1] if flip_y else p[1])
        return imgui.ImVec2(c0.x + x * w, c0.y + y * h)

    imgui.invisible_button(f"##surface.{k}.canvas", imgui.ImVec2(w * k_all, h * k_all))
    hovered, active = imgui.is_item_hovered(), imgui.is_item_active()
    if hovered and not active and not e.points:
        ui.tooltip(TIP_WARP_WALL)
    io = imgui.get_io()
    mouse = imgui.get_mouse_pos()
    here = ((mouse.x - c0.x) / w, (mouse.y - c0.y) / h)
    if flip_x:
        here = (1.0 - here[0], here[1])
    if flip_y:
        here = (here[0], 1.0 - here[1])
    col = imgui.get_color_u32
    sel = _sel(s, e)
    sl = s.slices[sel]
    dl.add_rect_filled(c0, imgui.ImVec2(c0.x + w, c0.y + h), col(ui.PAD_BG))
    dl.add_rect(c0, imgui.ImVec2(c0.x + w, c0.y + h), col(ui.LINE))
    for i, other in enumerate(s.slices):
        if i != sel:
            quad = [at(p) for p in other.dst]
            for c in range(4):
                dl.add_line(quad[c], quad[(c + 1) % 4], col(ui.FAINT), 1.0)
    rows, cols = _grid_lines(sl)
    for line in rows + cols:
        pts = [at(p) for p in line]
        for a, b in pairwise(pts):
            dl.add_line(a, b, col(ui.DIM), 1.0)
    if sl.grid is None:
        quad = [at(p) for p in sl.dst]
        for c in range(4):
            dl.add_line(quad[c], quad[(c + 1) % 4], col(ui.TEXT), 1.5)
    pts = surfaces.control_points(sl)
    chosen = set(e.points)
    for i, p in enumerate(pts):
        dl.add_circle_filled(at(p), ui.HANDLE_R * (1.0 if i in chosen else 0.7),
                             col(ui.RED if i in chosen else ui.TEXT))
    if e.gesture[:1] == ("box",):
        a = at(e.gesture[1])
        dl.add_rect(imgui.ImVec2(min(a.x, mouse.x), min(a.y, mouse.y)),
                    imgui.ImVec2(max(a.x, mouse.x), max(a.y, mouse.y)), col(ui.RED))

    if hovered and imgui.is_mouse_clicked(imgui.MouseButton_.left):
        reach = _reach(sl, at)
        gaps_px = [((at(p).x - mouse.x) ** 2 + (at(p).y - mouse.y) ** 2) ** 0.5 for p in pts]
        near = sorted((d, i) for i, d in enumerate(gaps_px) if d <= reach[i])
        near = [i for _, i in near]
        line = None
        g = sl.grid
        if not near and g is not None:
            gaps = [(_off_line(ln, mouse, at), ("row", j)) for j, ln in enumerate(rows)]
            gaps += [(_off_line(ln, mouse, at), ("col", i)) for i, ln in enumerate(cols)]
            gap, line = min(gaps)
            if gap > min(reach) * 0.5:
                line = None
            elif line[0] == "row":
                line = tuple(g.index(i, line[1]) for i in range(g.cols + 1))
            else:
                line = tuple(g.index(line[1], j) for j in range(g.rows + 1))
        if near:
            i = near[0]
            if io.key_shift:
                e.points = tuple(sorted(chosen ^ {i}))
            elif i not in chosen:
                e.points = (i,)
        elif line is not None:
            e.points = tuple(sorted(chosen | set(line))) if io.key_shift else line
        else:
            under = [i for i, other in enumerate(s.slices) if surfaces.inside(other.dst, here)]
            xs, ys = [p[0] for p in pts or sl.dst], [p[1] for p in pts or sl.dst]
            on_mine = min(xs) <= here[0] <= max(xs) and min(ys) <= here[1] <= max(ys)
            if under and under[-1] != sel and not on_mine:
                e.slice, e.points = under[-1], ()
                return
            e.gesture = ("box", here, e.points if io.key_shift else ())
            return
        if e.points and (near or line is not None):
            spread = (io.key_ctrl or io.key_super) and len(e.points) > 1
            e.gesture = ("spread" if spread else "move", s, here)
    if e.gesture and active and imgui.is_mouse_dragging(imgui.MouseButton_.left, 0.0):
        if e.gesture[0] == "box":
            a = e.gesture[1]
            x0, x1 = sorted((a[0], here[0]))
            y0, y1 = sorted((a[1], here[1]))
            inside = {i for i, p in enumerate(pts) if x0 <= p[0] <= x1 and y0 <= p[1] <= y1}
            e.points = tuple(sorted(set(e.gesture[2]) | inside))
        else:
            base, start = e.gesture[1], e.gesture[2]
            b = base.slices[sel]
            was = surfaces.control_points(b)
            mine = {i: was[i] for i in e.points if i < len(was)}
            if e.gesture[0] == "move":
                dx, dy = here[0] - start[0], here[1] - start[1]
                to = {i: (p[0] + dx, p[1] + dy) for i, p in mine.items()}
            else:
                cx = sum(p[0] for p in mine.values()) / len(mine)
                cy = sum(p[1] for p in mine.values()) / len(mine)
                far = ((start[0] - cx) * size[0]) ** 2 + ((start[1] - cy) * size[1]) ** 2
                now = ((here[0] - cx) * size[0]) ** 2 + ((here[1] - cy) * size[1]) ** 2
                to = _spread(mine, (now / far) ** 0.5 if far > 1.0 else 1.0)
            _hold(e, f"surface.{e.tag}.warp", surfaces.with_slice(base, sel, surfaces.with_points(
                b, {i: _held(p) for i, p in to.items()})), _WARPED[e.gesture[0]])
    if e.gesture and not imgui.is_mouse_down(imgui.MouseButton_.left):
        _let_go(e, _WARPED.get(e.gesture[0], "warp points"))
        e.gesture = ()


def _warp_keys(s: Surface, e: Editor) -> None:
    """The arrows move the selected control points; Esc lets them go."""
    if not e.points:
        return
    if imgui.is_key_pressed(imgui.Key.escape):
        e.points = ()
        return
    io = imgui.get_io()
    step = NUDGE_BIG if io.key_shift else NUDGE
    size = e.size
    for key, (dx, dy) in ((imgui.Key.left_arrow, (-1, 0)), (imgui.Key.right_arrow, (1, 0)),
                          (imgui.Key.up_arrow, (0, -1)), (imgui.Key.down_arrow, (0, 1))):
        if imgui.is_key_pressed(key):
            sel = _sel(s, e)
            sl = s.slices[sel]
            pts = surfaces.control_points(sl)
            to = {i: _held((pts[i][0] + dx * step / size[0], pts[i][1] + dy * step / size[1]))
                  for i in e.points if i < len(pts)}
            _choose(e, surfaces.with_slice(s, sel, surfaces.with_points(sl, to)), "nudge warp points")
            return
