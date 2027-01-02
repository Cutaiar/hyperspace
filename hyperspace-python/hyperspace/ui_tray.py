"""The tray: the controllers, over the page's bottom right corner, and a small
picture of each to drag its controls from.

The arrow at the ribbon's right end opens it on a card per connected
controller; a click on a card, or on the controller's chip in the ribbon, opens
that controller's picture (`VIEWS`): the APC40 and a gamepad as their own
diagrams draw them, the DDJ-FLX4 under its printed names (`ui_desk`, `ui_pad`), a hands tracker as its axes. A desk
nothing here has the layout of shows a line of words: its chip still learns.

Every control is a cell of the ribbon's (`ui_ribbon.Held`): dragged onto a
param, or clicked and then the param clicked. A knob, a fader or a button lands
by the ``bind`` verb, the row its learn would have made; an axis of a pad or a
hand by ``drive``. While something is held the tray is an outline no click
stops at, so the params under it can be reached.

A controller dropped on a param opens its picture here (`learning`): the next
gesture is what the param takes, and so is a click on a control. The tray shuts
once the learn is over.

What is open is the panel's own, in no file."""

from __future__ import annotations

import math
from collections.abc import Callable, Iterator
from typing import Any

from imgui_bundle import imgui

from . import apc40spec, ddjflx4, ui, ui_client, ui_desk, ui_kit, ui_pad, ui_players, ui_ribbon
from .pads.layout import LAYOUT_H, LAYOUT_W, layout_for
from .surface import Command
from .ui_diagram import GLYPH_PX

EDGE = 12.0                 # from the page's right edge, and above the ribbon
PAD = 12.0
ROUND = 14.0
CARD_W, CARD_H, CARD_GAP, COLUMNS = 104.0, 72.0, 8.0, 3
VIEW_W, VIEW_H = 560.0, 356.0
FLX_W, FLX_H = 900.0, 520.0     # the FLX4's picture: twice as wide as it is tall, and much written on
HEAD_H = 34.0               # an open controller's line: back, its name, the learn
GROW_S = 0.07               # the time constant of the tray's growth into its size
FROM = 0.6                  # the share of its size it opens at
FAINT = 0.10                # its ground while something is held
NOTHING = "No controllers connected"
NO_PICTURE = "Drag the name onto a param, then move a control."
MOVE = "Move or click a control for {label}"
FEATURES = ("x", "y", "z", "roll", "pitch", "yaw", "grab", "pinch")     # a hand's rows, in order


def _state(panel) -> dict[str, Any]:
    return panel.__dict__.setdefault("_tray", {
        "open": False,
        "role": None,       # the controller whose picture is up; None: the cards
        "learn": None,      # the param its next gesture goes to: (id, whether the Learn is seen armed)
        "plain": False,     # the open controller has no picture
        "size": None})      # the size drawn, on its way to the one it is to have


def is_open(panel, role: str | None = None) -> bool:
    """Is the tray open; with `role`, on that controller?"""
    st = _state(panel)
    return st["open"] and (role is None or st["role"] == role)


def show(panel, role: str | None = None) -> None:
    """The tray opens, on `role`'s picture or on the cards."""
    st = _state(panel)
    if not st["open"]:
        st["size"] = None
    st.update(open=True, role=role, learn=None, plain=False)


def shut(panel) -> None:
    _state(panel).update(open=False, role=None, learn=None)


def toggle(panel, role: str | None = None) -> None:
    """The arrow (no `role`) and a controller's chip: open, or shut where it is open on that."""
    if is_open(panel) if role is None else is_open(panel, role):
        shut(panel)
    else:
        show(panel, role)


def learning(panel, role: str, pid: str) -> None:
    """`role`'s picture, while a learn on `pid` waits for it."""
    show(panel, role)
    _state(panel)["learn"] = (pid, False)


def _follow_learn(panel, client) -> None:
    """Shut the tray a learn opened once that learn is over."""
    st = _state(panel)
    if st["learn"] is None:
        return
    pid, seen = st["learn"]
    now = client.armed() == pid
    if now:
        st["learn"] = (pid, True)
    elif seen:
        shut(panel)


# ---- the window ----

def _target(held: ui_ribbon.Held | None, plain: bool, count: int,
            flx: bool = False) -> tuple[float, float]:
    if held is not None and plain:          # a line of words, no picture
        return (max(imgui.calc_text_size(NO_PICTURE).x + 2 * PAD, VIEW_W / 2),
                HEAD_H + imgui.get_text_line_height() + 2 * PAD)
    if held is not None:
        return (FLX_W, FLX_H) if flx else (VIEW_W, VIEW_H)
    n = max(1, min(count, COLUMNS))
    rows = max(1, math.ceil(count / COLUMNS))
    w = n * CARD_W + (n - 1) * CARD_GAP
    if not count:
        w = imgui.calc_text_size(NOTHING).x
        return w + 2 * PAD, imgui.get_text_line_height() + 2 * PAD
    return w + 2 * PAD, rows * CARD_H + (rows - 1) * CARD_GAP + 2 * PAD


def _grown(st: dict, to: tuple[float, float]) -> tuple[float, float]:
    """The size to draw this frame, nearer `to` than the last."""
    w, h = st["size"] or (to[0] * FROM, to[1] * FROM)
    k = 1.0 - math.exp(-imgui.get_io().delta_time / GROW_S)
    w, h = w + (to[0] - w) * k, h + (to[1] - h) * k
    st["size"] = to if abs(to[0] - w) + abs(to[1] - h) < 1.0 else (w, h)
    return st["size"]


def draw(panel) -> None:
    """The tray, over the page, its corner at the ribbon's right end."""
    st, client = _state(panel), ui_client.of(panel)
    row = ui_ribbon.row(panel)
    if not st["open"] or client is None or row is None:
        return
    _follow_learn(panel, client)
    listed = ui_ribbon.controllers(panel)
    held = next((h for h in listed if h.role == st["role"]), None)
    if held is None:
        st["role"] = st["learn"] = None         # unplugged: the cards
    if not st["open"]:
        return
    x, y, w = row
    flx = held is not None and held.kind == "midi" and _is_flx4(client, held)
    to = _target(held, st["plain"], len(listed), flx)
    tw, th = _grown(st, (min(to[0], w - 2 * EDGE), min(to[1], y - 2 * EDGE)))
    busy = ui_ribbon.holding(panel)
    imgui.set_next_window_pos(imgui.ImVec2(x + w - EDGE - tw, y - EDGE - th), imgui.Cond_.always)
    imgui.set_next_window_size(imgui.ImVec2(tw, th), imgui.Cond_.always)
    imgui.set_next_window_bg_alpha(FAINT if busy else 0.98)
    flags = (imgui.WindowFlags_.no_decoration | imgui.WindowFlags_.no_move
             | imgui.WindowFlags_.no_saved_settings | imgui.WindowFlags_.no_nav
             | imgui.WindowFlags_.no_scroll_with_mouse | imgui.WindowFlags_.no_focus_on_appearing)
    if busy:
        flags |= imgui.WindowFlags_.no_inputs
    imgui.push_style_var(imgui.StyleVar_.window_rounding, ROUND)
    imgui.push_style_var(imgui.StyleVar_.window_border_size, 1.0)
    imgui.push_style_var(imgui.StyleVar_.window_padding, imgui.ImVec2(PAD, PAD))
    imgui.begin("##tray", None, flags)
    imgui.pop_style_var(3)
    try:
        if busy:
            _keep(panel)
        elif held is not None:
            _controller(panel, client, held)
        else:
            _cards(panel, listed)
    finally:
        imgui.end()


def _keep(panel) -> None:
    """The button the drag began on, still there while the rest is not drawn:
    a drag whose item is gone lets the next one under the pointer take the mouse."""
    now = ui_ribbon.pressed(panel)
    if now is not None:
        imgui.invisible_button(f"##ribbon.{now.key}", imgui.ImVec2(1.0, 1.0))


def _cards(panel, listed: list[ui_ribbon.Held]) -> None:
    if not listed:
        imgui.text_disabled(NOTHING)
        return
    o = imgui.get_cursor_pos()
    for i, held in enumerate(listed):
        imgui.set_cursor_pos(imgui.ImVec2(o.x + (i % COLUMNS) * (CARD_W + CARD_GAP),
                                          o.y + (i // COLUMNS) * (CARD_H + CARD_GAP)))
        card = ui_ribbon.Held(f"tray.{held.role}", held.words, ui_ribbon.RED, role=held.role, kind=held.kind)
        lo, hi, lit = ui_ribbon.button(panel, card, (CARD_W, CARD_H),
                                       tap=lambda role=held.role: show(panel, role))
        dl = imgui.get_window_draw_list()
        dl.add_rect_filled(lo, hi, ui_ribbon.rgba((1.0, 1.0, 1.0), 0.07), 10.0)
        g = 24.0
        if ui_kit.ready():
            ui_kit.mod("draw").icon(dl, ui_ribbon.ICONS[held.kind], (lo.x + hi.x - g) / 2, lo.y + 12.0,
                                    g, (1.0, 1.0, 1.0, 0.9))
        words = ui.fit_text(held.words, CARD_W - 12.0)
        dl.add_text(imgui.ImVec2((lo.x + hi.x - imgui.calc_text_size(words).x) / 2,
                                 hi.y - imgui.get_text_line_height() - 8.0), ui.u32(ui.TEXT), words)
        if lit:
            dl.add_rect(lo, hi, ui_ribbon.rgba(ui_ribbon.RED), 10.0, 1.5)


def _controller(panel, client, held: ui_ribbon.Held) -> None:
    st = _state(panel)
    if ui.chip("‹##tray.back"):
        show(panel)
    imgui.same_line()
    whole = ui_ribbon.Held(f"tray.whole.{held.role}", held.words, ui_ribbon.RED, role=held.role, kind=held.kind)
    size = (imgui.calc_text_size(held.words).x + 20.0, imgui.get_frame_height())
    lo, hi, lit = ui_ribbon.button(panel, whole, size)
    dl = imgui.get_window_draw_list()
    dl.add_rect_filled(lo, hi, ui_ribbon.rgba((1.0, 1.0, 1.0), 0.07), ui_ribbon.ROUND)
    if lit:
        dl.add_rect(lo, hi, ui_ribbon.rgba(ui_ribbon.RED), ui_ribbon.ROUND, 1.5)
    dl.add_text(imgui.ImVec2(lo.x + 10.0, (lo.y + hi.y - imgui.get_text_line_height()) / 2),
                ui.u32(ui.TEXT), held.words)
    if st["learn"] is not None:
        v = panel._view_of(st["learn"][0])
        imgui.same_line(0.0, 14.0)
        imgui.align_text_to_frame_padding()
        imgui.text_colored(ui.RED, ui.fit_text(
            MOVE.format(label=(v.label if v is not None else "") or st["learn"][0]),
            imgui.get_content_region_avail().x))
    imgui.set_cursor_pos(imgui.ImVec2(PAD, PAD + HEAD_H))
    o, room = imgui.get_cursor_screen_pos(), imgui.get_content_region_avail()
    drawn = VIEWS[held.kind](panel, client, held)
    st["plain"] = drawn is None
    if drawn is None:
        imgui.text_wrapped(NO_PICTURE)
        return
    if room.x < 40.0 or room.y < 40.0:          # still growing
        imgui.dummy(imgui.ImVec2(0.0, 0.0))     # (imgui wants an item where the cursor was put)
        return
    grid, controls = drawn
    imgui.push_font(ui._FONTS["ui"], GLYPH_PX)
    try:
        for c, box, paint in controls:
            _control(panel, client, c, (
                o.x + box[0] * room.x / grid[0] + 1, o.y + box[1] * room.y / grid[1] + 1,
                o.x + (box[0] + box[2]) * room.x / grid[0] - 1,
                o.y + (box[1] + box[3]) * room.y / grid[1] - 1), paint)
    finally:
        imgui.pop_font()


def _control(panel, client, held: ui_ribbon.Held, at: tuple[float, float, float, float],
             paint: Callable[..., None]) -> None:
    """One control of a picture: drawn, and the ribbon's to drag."""
    x0, y0, x1, y1 = at
    dl = imgui.get_window_draw_list()
    paint(dl, *at)
    imgui.set_cursor_screen_pos(imgui.ImVec2(x0, y0))
    st = _state(panel)
    _, _, lit = ui_ribbon.button(panel, held, (max(x1 - x0, 1.0), max(y1 - y0, 1.0)),
                                 may=lambda: _may(panel, client, held))
    if lit:
        dl.add_rect(imgui.ImVec2(x0 - 1, y0 - 1), imgui.ImVec2(x1 + 1, y1 + 1),
                    ui.u32(ui.TEXT if st["learn"] is None else ui.RED), 4.0, 1.5)


def _may(panel, client, held: ui_ribbon.Held) -> bool:
    """Is a press on `held` the start of a drag? Not on a control that can go
    on nothing now, which says why, nor while a learn waits for it: that takes it."""
    if held.kind == "midi":
        got = client.desk_control(dict(held.args)["source"], clicked=True)
        why = got.get("why") if got is not None else None
        if why is not None:
            client.warn(why)
            return False
    st = _state(panel)
    if st["learn"] is None:
        return True
    pid = st["learn"][0]
    v = panel._view_of(pid)
    label = (v.label if v is not None else "") or pid
    if v is None or not ui_ribbon.takes(panel, v, held):
        client.warn(f"{held.words} cannot go on {label}")
        return False
    if held.verb == "drive":            # `bind` lets the learn go itself
        client.send(Command("disarm"), label="disarm")
    ui_ribbon.land(client, held, pid, label)
    return False


# ---- the pictures: (the grid's size, each control as (Held, its box in the grid, its painter)) ----

type Control = tuple[ui_ribbon.Held, tuple[float, float, float, float], Callable[..., None]]
type Picture = tuple[tuple[float, float], Iterator[Control]]


def _one(role: str, name: str, source: str, kind: str, tip: str) -> ui_ribbon.Held:
    """The control `source` in hand: `kind` its device's where it is a row's,
    "" where it is a route's continuous source."""
    return ui_ribbon.Held(f"tray.{role}.{source}", name, ui_ribbon.RED, (("source", source),), kind=kind,
                verb="bind" if kind else "drive", tip=tip)


def _tip(name: str, says: str) -> str:
    return f"{name}\n{says}" if says else name


def _midi(panel, client, held: ui_ribbon.Held) -> Picture | None:
    """A desk's picture: the one its profile has a layout for."""
    return (_flx4 if _is_flx4(client, held) else _apc40)(panel, client, held)


def _apc40(panel, client, held: ui_ribbon.Held) -> Picture | None:
    d = client.desk()
    if d is None or not d.get("table") or d.get("role") != held.role or not _is_apc40(client, held):
        return None
    shown = ui_desk.lit_cached(panel)
    live = ui_desk._live(panel, d, shown)

    def controls() -> Iterator[Control]:
        for c in apc40spec.LAYOUT:
            b, lv = shown.get(c.glyph), live.get(c.glyph)
            says = lv["says"] if lv is not None and not lv["empty"] else ""

            def paint(dl, *at, c=c, b=b, lv=lv) -> None:
                ui_desk._draw(dl, d, c, b, lv, *at)
            yield (_one(held.role, c.glyph, c.source, "midi", _tip(c.name, says)),
                   (c.x, c.y, c.w, c.h), paint)
    return (apc40spec.LAYOUT_W, apc40spec.LAYOUT_H), controls()


def _device(client, role: str) -> dict[str, Any]:
    return (((client.players() or {}).get("devices") or {}).get(role)) or {}


def _is_apc40(client, held: ui_ribbon.Held) -> bool:
    d = _device(client, held.role)
    return bool(d) and ui_players._glyph_key(d)[0] == "apc40"


def _is_flx4(client, held: ui_ribbon.Held) -> bool:
    return (_device(client, held.role).get("entry") or {}).get("profile") == "ddj-flx4"


def _flx4(panel, client, held: ui_ribbon.Held) -> Picture | None:
    """The DDJ-FLX4 under the names printed on it, each control with what it
    drives and, on those node mode fills, its place in the order."""
    rows = client.desk_device(held.role)
    if rows is None:
        return None
    q = _device(client, held.role).get("qualifier") or ""

    def controls() -> Iterator[Control]:
        for c in ddjflx4.LAYOUT:
            lv = rows.get(c.source)
            says = lv["says"] if lv is not None and not lv["empty"] else ""
            rank = ddjflx4.rank(c.source)
            kind, _, address = c.source.partition(":")
            source = f"{kind}@{q}:{address}" if q else c.source
            tip = _tip(c.name, says)
            if rank is not None:
                tip += f"\nnode mode fills it {rank} of {len(ddjflx4.FREEDOMS)}"

            def paint(dl, *at, c=c, lv=lv, says=says, rank=rank) -> None:
                _flx4_cell(dl, c, lv, says, rank, *at)
            yield (_one(held.role, c.glyph, source, "midi", tip), (c.x, c.y, c.w, c.h), paint)
    return (ddjflx4.LAYOUT_W, ddjflx4.LAYOUT_H), controls()


def _flx4_cell(dl, c: ddjflx4.Control, lv: dict | None, says: str, rank: int | None,
               x0: float, y0: float, x1: float, y1: float) -> None:
    """The printed name, what the control drives under it, a fader's or knob's
    value as a bar at the foot, and node mode's place in the top corner."""
    lo, hi = imgui.ImVec2(x0, y0), imgui.ImVec2(x1, y1)
    node = lv.get("node") if lv is not None else None
    dl.add_rect_filled(lo, hi, ui_ribbon.rgba((1.0, 1.0, 1.0), 0.14 if says else 0.05), 4.0)
    if node is not None:
        dl.add_rect(lo, hi, ui.u32(ui_desk._node_ink(node)), 4.0, 1.5)
    line = imgui.get_text_line_height()
    y = y0 + 2
    for words in _wrapped(c.label, x1 - x0 - 6, 2):
        dl.add_text(imgui.ImVec2(x0 + 3, y), ui.u32(ui.TEXT if says else ui.DIM), words)
        y += line
    if says and y + line <= y1 - 3:
        dl.add_text(imgui.ImVec2(x0 + 3, y), ui.u32(ui.RED), ui.fit_text(says, x1 - x0 - 6))
    if lv is not None and lv.get("norm") is not None and c.kind in ("knob", "fader"):
        dl.add_rect_filled(imgui.ImVec2(x0 + 3, y1 - 4), imgui.ImVec2(x0 + 3 + (x1 - x0 - 6) * lv["norm"], y1 - 2),
                           ui.u32(ui.TEXT))
    if rank is not None:
        words = str(rank)
        dl.add_text(imgui.ImVec2(x1 - 3 - imgui.calc_text_size(words).x, y1 - line - 5), ui.u32(ui.DIM), words)


def _wrapped(text: str, width: float, most: int) -> list[str]:
    """`text` broken at its spaces into at most `most` lines `width` wide, the
    last one cut short where the rest does not fit."""
    words, lines = text.split(" "), []
    while words and len(lines) < most - 1:
        n = 1
        while n < len(words) and imgui.calc_text_size(" ".join(words[:n + 1])).x <= width:
            n += 1
        lines.append(ui.fit_text(" ".join(words[:n]), width))
        words = words[n:]
    if words:
        lines.append(ui.fit_text(" ".join(words), width))
    return lines


def _gamepad(panel, client, held: ui_ribbon.Held) -> Picture | None:
    """The pad's face. What its controls do and where they are now is read of
    one pad (`PanelClient.pad`): another is drawn at rest and unlabelled."""
    d = _device(client, held.role)
    q = f"@{d['qualifier']}" if d.get("qualifier") else ""       # (`pad@p2:S`, a second pad's)
    read = client.pad()
    here = read is not None and read["role"] == held.role
    model = ui_pad.models.MODELS.get((d.get("model") or {}).get("id") or "")
    rows = ui_pad.mapped(panel) if here else {}
    pad = ui_pad._live(panel) if here else None

    def controls() -> Iterator[Control]:
        for c in layout_for(model):
            b = rows.get(c.source)
            says = ui_pad.says(panel, c, b) if here else ""
            head, _, address = c.source.partition(":")
            row = head in ("pad", "hat")

            def paint(dl, *at, c=c, b=b, says=says) -> None:
                ui_pad._draw(panel, dl, pad, c, b, says, *at, dial=here)
            yield (_one(held.role, c.glyph, f"{head}{q}:{address}",
                        "gamepad" if row else "", _tip(c.name, says)),
                   (c.x, c.y, c.w, c.h), paint)
    return (LAYOUT_W, LAYOUT_H), controls()


def _hands(panel, client, held: ui_ribbon.Held) -> Picture | None:
    read = client.hands()
    if read is None:
        return None
    levels = ui_ribbon._levels(client, "hand")
    at = {(a["side"], a["feature"]): i for i, a in enumerate(read["axes"])}
    rows = [f for f in FEATURES if ("left", f) in at or ("right", f) in at]
    if not rows:
        return None

    def controls() -> Iterator[Control]:
        for col, side in enumerate(("left", "right")):
            for row, f in enumerate(rows):
                i = at.get((side, f))
                if i is None:
                    continue
                words = f"{side} {f}"

                def paint(dl, x0, y0, x1, y1, i=i, words=words) -> None:
                    lo, hi = imgui.ImVec2(x0, y0), imgui.ImVec2(x1, y1)
                    v = min(max(levels[i], 0.0), 1.0) if i < len(levels) else 0.0
                    dl.add_rect_filled(lo, hi, ui_ribbon.rgba((1.0, 1.0, 1.0), 0.07), 4.0)
                    if v > 0.005:
                        dl.add_rect_filled(lo, imgui.ImVec2(x0 + (x1 - x0) * v, y1),
                                           ui_ribbon.rgba(ui_ribbon.RED, 0.45), 4.0)
                    dl.add_text(imgui.ImVec2(x0 + 8.0, (y0 + y1 - imgui.get_text_line_height()) / 2),
                                ui.u32(ui.TEXT), words)
                yield (_one(held.role, words, f"hand:{read['axes'][i]['name']}", "", ""),
                       (col + 0.01, row + 0.06, 0.98, 0.88), paint)
    return (2.0, float(len(rows))), controls()


VIEWS: dict[str, Callable[[Any, Any, ui_ribbon.Held], Picture | None]] = {
    "midi": _midi, "gamepad": _gamepad, "hands": _hands}
