"""A display's surface, edited from its row in the output section: its slices and its
masks, on canvases in the shape of the display's window, the same handles drawn on the
projector while the editor is open.

What a surface is, and the file it goes to, is `surfaces.py` and `surfacelist.py`. The editor
is open on one display at a time (`SurfaceList.editing`, a `surfacelist.Editing`, which holds
its state). A drag shows on the projector as it goes (`Editing.draft`) and is chosen when it
ends; a tick, a slider's let-go and a key are chosen at once.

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

from dataclasses import replace

from imgui_bundle import imgui

from . import surfaces, ui
from .outputs import MARK_CORNER, MARK_POINT, MARK_SELECTED
from .surfacelist import Editing
from .surfaces import Mask, Slice, Surface

DEFAULT_SIZE = (1920, 1080)          # a display with no window open here
CANVAS_MAX_H = 360.0                 # px of the panel, the wall
SOURCE_MAX_H = 220.0                 # px of the panel, the source
NUDGE, NUDGE_BIG = 1.0, 10.0         # px of the projector
WELD_PX = 4.0                        # px of the projector: `dst` corners this near move as one
SPLIT_MAX = 8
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


def opened_on(run, tag: str) -> bool:
    e = getattr(run.surfaces, "editing", None) if run.surfaces is not None else None
    return e is not None and e.tag == tag


def toggle(run, tag: str) -> None:
    """Open the editor on `tag`, or close it there."""
    store = run.surfaces
    store.editing = None if opened_on(run, tag) else Editing(tag)


def chip(run, tag: str, k: int) -> None:
    """The row's way in: **surface** with what it does beside it."""
    store = run.surfaces
    if store is None:
        return
    words = store.get(tag).words()
    label = f"surface{' · ' + words if words else ''}##display.{k}.surface"
    if ui.chip(label, lit=opened_on(run, tag)):
        toggle(run, tag)
    if imgui.is_item_hovered():
        ui.tooltip(TIP_OPEN)


def window_size(run, tag: str) -> tuple[int, int]:
    """The framebuffer of the window open on `tag` here, else a common projector's."""
    open_on = run.window_on(tag)
    if open_on is not None:
        sl, also = open_on
        size = also.size if also is not None else sl.size
        if size[0] > 0 and size[1] > 0:
            return int(size[0]), int(size[1])
    return DEFAULT_SIZE


def _sel(s: Surface, e: Editing) -> int:
    """The selected slice, kept inside the list."""
    e.slice = min(max(e.slice, 0), len(s.slices) - 1)
    return e.slice


def marks(s: Surface, e: Editing) -> tuple[tuple[float, float, int], ...]:
    """The handles the projector shows for `e`: the selected slice's corners (others
    small; none but its own while solo), or the masks' points."""
    if not e.handles:
        return ()
    out: list[tuple[float, float, int]] = []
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
    return tuple(out)


# ---------------------------------------------------------------- choosing

def _choose(run, tag: str, s: Surface) -> None:
    run.surfaces.set(tag, s)
    run.surfaces.editing.draft = None


def _handles(s: Surface, e: Editing, which: str) -> list[tuple[tuple, surfaces.Point]]:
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


def _moved(s: Surface, e: Editing, p: surfaces.Point) -> Surface | None:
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


def _weld(s: Surface, e: Editing, size: tuple[int, int], alone: bool) -> None:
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


def _canvas(run, tag: str, s: Surface, e: Editing, k: int, size: tuple[int, int],
            which: str = "dst") -> None:
    """The wall (`which` "dst": the window, each slice's quad on it, the masks) or the
    source ("src": the picture, each slice's part of it)."""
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
    flip_x, flip_y = _flips(run, tag)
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
                _close_new(run, tag, s, e)
            elif len(e.adding) < surfaces.MAX_POINTS:
                e.adding = (*e.adding, here)
            return
        picked = next((what for what, p in _handles(s, e, which) if near(p)), ())
        if not picked and not slicing and io.key_alt:
            for m_i, m in enumerate(s.masks):
                edge = _near_edge(m, here, (w, h))
                if edge is not None and len(m.points) < surfaces.MAX_POINTS:
                    pts = (*m.points[:edge], here, *m.points[edge:])
                    _choose(run, tag, surfaces.with_mask(s, m_i, replace(m, points=pts)))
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
            e.draft = moved
    elif e.draft is not None and not imgui.is_mouse_down(imgui.MouseButton_.left):
        _choose(run, tag, e.draft)


def _flips(run, tag: str) -> tuple[bool, bool]:
    """The display's flips, so the canvas is the way the picture is on the wall."""
    open_on = run.window_on(tag)
    if open_on is None:
        return False, False
    sl, also = open_on
    if also is not None:
        return bool(also.flip_x), bool(also.flip_y)
    return bool(sl.switches.flip_x), bool(sl.switches.flip_y)


def _close_new(run, tag: str, s: Surface, e: Editing) -> None:
    pts = e.adding or ()
    e.adding = None
    if len(pts) >= 3 and len(s.masks) < surfaces.MAX_MASKS:
        _choose(run, tag, surfaces.with_mask(s, len(s.masks), Mask(tuple(pts))))
        e.picked = ("point", len(s.masks), 0)


def _keys(run, tag: str, s: Surface, e: Editing, size: tuple[int, int]) -> None:
    """The arrows, Enter and Backspace, while the panel has no text field typing."""
    io = imgui.get_io()
    if io.want_text_input:
        return
    if e.adding is not None:
        if imgui.is_key_pressed(imgui.Key.enter):
            _close_new(run, tag, s, e)
        elif imgui.is_key_pressed(imgui.Key.escape):
            e.adding = None
        return
    if not e.picked:
        return
    if imgui.is_key_pressed(imgui.Key.escape):
        e.picked, e.welded = (), ()
        return
    step = NUDGE_BIG if io.key_shift else NUDGE
    for key, (dx, dy) in ((imgui.Key.left_arrow, (-1, 0)), (imgui.Key.right_arrow, (1, 0)),
                          (imgui.Key.up_arrow, (0, -1)), (imgui.Key.down_arrow, (0, 1))):
        if imgui.is_key_pressed(key):
            p = dict(_handles(s, e, e.picked[0])).get(e.picked)
            if p is not None:
                _weld(s, e, size, io.key_alt)
                moved = _moved(s, e, (p[0] + dx * step / size[0], p[1] + dy * step / size[1]))
                if moved is not None:
                    _choose(run, tag, moved)
            return
    if e.picked[0] == "point" and imgui.is_key_pressed(imgui.Key.backspace):
        _, m_i, i = e.picked
        m = s.masks[m_i]
        pts = m.points[:i] + m.points[i + 1:]
        _choose(run, tag, surfaces.with_mask(s, m_i, replace(m, points=pts) if len(pts) >= 3 else None))
        e.picked = ()


# ---------------------------------------------------------------- the pane

def body(run, tag: str, k: int) -> None:
    """The editor for the display `tag`, under its row."""
    store = run.surfaces
    e = store.editing
    e.drawn = True
    s = e.draft if e.draft is not None else store.get(tag)
    size = window_size(run, tag)
    hit, on = ui.checkbox(f"on##surface.{k}.on", s.on)
    if imgui.is_item_hovered():
        ui.tooltip(TIP_ON)
    if hit:
        _choose(run, tag, replace(s, on=on))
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
    mode = ui.chip_group([f"slices##surface.{k}.slices", f"masks##surface.{k}.masks"],
                         lit=[e.mode == "slices", e.mode == "masks"], tips=[TIP_SLICES, TIP_MASKS])
    if mode is not None:
        e.mode, e.picked, e.welded, e.adding = ("slices", "masks")[mode], (), (), None
    if e.mode == "slices":
        _slice_rows(run, tag, s, e, k)
        s = e.draft if e.draft is not None else store.get(tag)
        imgui.text_disabled("wall")
        _canvas(run, tag, s, e, k, size, "dst")
        s = e.draft if e.draft is not None else store.get(tag)
        imgui.text_disabled("source")
        _canvas(run, tag, s, e, k, size, "src")
    else:
        if e.adding is None and len(s.masks) < surfaces.MAX_MASKS:
            ui.beside(ui.chip_w("new mask"))
            if ui.chip(f"new mask##surface.{k}.new"):
                e.adding, e.picked = (), ()
        elif e.adding is not None:
            imgui.text_disabled("click to add points; the first point or Enter closes it")
        _canvas(run, tag, s, e, k, size, "dst")
    s = e.draft if e.draft is not None else store.get(tag)
    _keys(run, tag, s, e, size)
    s = e.draft if e.draft is not None else store.get(tag)
    if e.mode == "masks":
        _mask_rows(run, tag, s, e, k)
    e.marks = marks(s, e)
    if e.picked or e.adding is not None:
        # the keys are the editor's while a handle is held, not the loop's (↑ / ↓, the rows)
        imgui.set_next_frame_want_capture_keyboard(True)
    imgui.text_disabled(f"{size[0]} × {size[1]} px")


def _slice_rows(run, tag: str, s: Surface, e: Editing, k: int) -> None:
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
            _choose(run, tag, surfaces.with_slice(s, i, replace(sl, on=on)))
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
                _reorder(run, tag, s, e, i, i - 1)
            imgui.same_line()
            if ui.arrow_button(f"##surface.{k}.slice.{i}.down", imgui.Dir.down) and i < len(s.slices) - 1:
                _reorder(run, tag, s, e, i, i + 1)
    s = e.draft if e.draft is not None else run.surfaces.get(tag)
    sel = _sel(s, e)
    full = len(s.slices) >= surfaces.MAX_SLICES
    if not full and ui.chip(f"add##surface.{k}.add"):
        _choose(run, tag, surfaces.with_slices(s, (*s.slices, Slice(name=f"slice {len(s.slices) + 1}"))))
        e.slice, e.picked = len(s.slices), ()
        return
    if not full:
        ui.beside(ui.chip_w("duplicate"))
        if ui.chip(f"duplicate##surface.{k}.duplicate"):
            out = list(s.slices)
            out.insert(sel + 1, s.slices[sel])
            _choose(run, tag, surfaces.with_slices(s, out))
            e.slice, e.picked = sel + 1, ()
            return
    if many:
        if not full:
            ui.beside(ui.chip_w("delete"))
        if ui.chip(f"delete##surface.{k}.delete"):
            _choose(run, tag, surfaces.with_slices(s, s.slices[:sel] + s.slices[sel + 1:]))
            e.slice, e.picked, e.welded = max(sel - 1, 0), (), ()
            return
    ui.beside(ui.chip_w("reset"))
    if ui.chip(f"reset##surface.{k}.reset"):
        _choose(run, tag, surfaces.with_slice(s, sel, replace(s.slices[sel], dst=s.slices[sel].src)))
        e.picked = ()
    if imgui.is_item_hovered():
        ui.tooltip(TIP_RESET)
    sl = s.slices[sel]
    imgui.set_next_item_width(-1)
    hit, name = ui.input_text_with_hint(f"##surface.{k}.name", f"slice {sel + 1}", sl.name)
    if hit:
        _choose(run, tag, surfaces.with_slice(s, sel, replace(sl, name=name[:surfaces.MAX_NAME])))
        s = run.surfaces.get(tag)
        sl = s.slices[sel]
    imgui.set_next_item_width(-1)
    hit, f = imgui.slider_float(f"##surface.{k}.feather", sl.feather, 0.0, surfaces.MAX_FEATHER,
                                "feather %.0f px")
    if imgui.is_item_hovered():
        ui.tooltip(TIP_SLICE_FEATHER)
    if hit:
        e.draft = surfaces.with_slice(s, sel, replace(sl, feather=surfaces.clamp_feather(f)))
    if imgui.is_item_deactivated_after_edit() and e.draft is not None:
        _choose(run, tag, e.draft)
    hit, solo = ui.checkbox(f"solo##surface.{k}.solo", e.solo)
    if imgui.is_item_hovered():
        ui.tooltip(TIP_SOLO)
    if hit:
        e.solo = solo
    ui.beside(ui.chip_w("split", "across", "down") + 60.0)
    imgui.align_text_to_frame_padding()
    imgui.text_disabled("split in")
    if imgui.is_item_hovered():
        ui.tooltip(TIP_SPLIT)
    imgui.same_line()
    imgui.set_next_item_width(60.0)
    hit, n = imgui.slider_int(f"##surface.{k}.split", e.split, 2, SPLIT_MAX)
    if hit:
        e.split = int(n)
    for across, words in ((True, "across"), (False, "down")):
        ui.beside(ui.chip_w(words))
        if ui.chip(f"{words}##surface.{k}.split.{words}"):
            _choose(run, tag, surfaces.with_slices(s, surfaces.split(e.split, across)))
            e.slice, e.picked, e.welded = 0, (), ()
            return


def _reorder(run, tag: str, s: Surface, e: Editing, i: int, j: int) -> None:
    """Slice `i` to place `j` in the draw order, the selection following it."""
    out = list(s.slices)
    out.insert(j, out.pop(i))
    _choose(run, tag, surfaces.with_slices(s, out))
    if e.slice == i:
        e.slice = j
    elif e.slice == j:
        e.slice = i
    e.picked, e.welded = (), ()


def _mask_rows(run, tag: str, s: Surface, e: Editing, k: int) -> None:
    for m_i, m in enumerate(s.masks):
        imgui.align_text_to_frame_padding()
        imgui.text(f"mask {m_i + 1}")
        imgui.same_line()
        hit, inv = ui.checkbox(f"invert##surface.{k}.mask.{m_i}.invert", m.invert)
        if hit:
            _choose(run, tag, surfaces.with_mask(s, m_i, replace(m, invert=inv)))
        ui.beside(ui.chip_w("remove"))
        if ui.chip(f"remove##surface.{k}.mask.{m_i}.remove"):
            _choose(run, tag, surfaces.with_mask(s, m_i, None))
            e.picked = ()
            return
        imgui.set_next_item_width(-1)
        hit, f = imgui.slider_float(f"##surface.{k}.mask.{m_i}.feather", m.feather, 0.0,
                                    surfaces.MAX_FEATHER, "feather %.0f px")
        if imgui.is_item_hovered():
            ui.tooltip(TIP_FEATHER)
        if hit:
            e.draft = surfaces.with_mask(s, m_i, replace(m, feather=surfaces.clamp_feather(f)))
        if imgui.is_item_deactivated_after_edit() and e.draft is not None:
            _choose(run, tag, e.draft)
