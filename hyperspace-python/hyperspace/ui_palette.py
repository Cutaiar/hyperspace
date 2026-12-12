"""The Palette effect's colour views: its params drawn as colour wheels,
dots, a gradient with stops, grading wheels and a swatch book instead of
sliders.

Each view is a skin over the same params (`palette.glsl`): every handle
writes a param's base, in its own units, as its slider would, so ids,
routing, Learn and modulation are the params' own. It reads and writes
through the control API (`ui_client`): a base from the panel's mirror, a
write as this frame's command of the view's drag, so a drag is one undo step. A handle
that sets one param is that param's control (its tooltip, menu and Learn
frame); one that sets two or more (a dot's hue and saturation, a swatch)
has its own id. Which view each mode shows is a panel setting
(`ui.palette_compress_view`, `ui.palette_gradient_view`), not saved with a
patch; "sliders" hands the rows back to `ui_fx.strip`."""

from __future__ import annotations

import colorsys
import itertools
import math

from imgui_bundle import imgui

from . import pinch, ui, ui_client, ui_fields
from .surface import Command

COMPRESS_VIEWS = ("wheel", "sliders")
GRADIENT_VIEWS = ("dots", "bar", "wheels", "sliders")
COMPRESS_KEY, GRADIENT_KEY = "palette_compress_view", "palette_gradient_view"
COMPRESS_PID, GRADIENT_PID = "ui.palette_compress_view", "ui.palette_gradient_view"
VIEW_TIP = ("How the Palette strip shows its colours. wheel: the slice drawn on a colour "
            "wheel. dots: each gradient colour a dot on a wheel. bar: the gradient with its "
            "stops and a picker. wheels: one grading wheel per colour, shadows to "
            "highlights. sliders: every param as a slider.")

WHEEL_MAX = 220.0       # px: a big wheel's side at its widest
RIM_PAD = 14.0          # px: from the square's edge to the colour disk
RIM_GAP = 7.0           # px: from the disk to the rim the hue ends ride
RIM_W = 3.0             # px: the rim's line
DOT_R = 7.0             # px: a handle's radius
DOT_HIT = 2 * DOT_R + 4.0
DISK_SEG = 6.0          # degrees per segment of a drawn colour disk
DIM_V = 0.32            # the brightness of the wheel outside the slice
BAR_H = 14.0            # px: the brightness bar and a swatch's stripe
RAMP_H = 22.0           # px: the gradient bar
STRIP_W = 18.0          # px: the bar view's hue strip
SV_MAX = 180.0          # px: the bar view's saturation/brightness square at its widest
GRADE_MIN = 92.0        # px: a grading wheel at its smallest
GRADE_MAX = 150.0       # px: and at its largest
GRADE_V = 0.72          # the brightness a grading wheel's disk is drawn at
RING_SWEEP = 270.0      # degrees: a grading wheel's brightness ring, from its bottom left
RING_START = 225.0
SWATCH_W, SWATCH_H = 58.0, 18.0
GAP = 8.0
# two fingers on a trackpad: GLFW gives its scroll as a tenth of its pixels,
# so a handle moved 10 px a unit follows the fingers (`ui_graph.PAN_PX`)
SCROLL_PX = 10.0
GESTURE_GAP = 0.25      # s: a pause in the scroll this long ends a gesture

BANDS = {2: ("shadows", "highlights"), 3: ("shadows", "mids", "highlights"),
         4: ("shadows", "low mids", "high mids", "highlights")}

# (name, four (hue °, sat, val)) from dark to light — a gradient's anchors 1..4
SWATCHES = (
    ("sodium", ((20, .95, .08), (28, .9, .45), (38, .75, .85), (48, .35, 1.0))),
    ("deep sea", ((230, .9, .1), (210, .85, .4), (185, .7, .7), (160, .3, .95))),
    ("sunset", ((270, .7, .2), (330, .75, .6), (20, .85, .9), (45, .5, 1.0))),
    ("neon", ((280, 1.0, .25), (310, 1.0, .8), (190, 1.0, .9), (120, .6, 1.0))),
    ("ember", ((0, 1.0, .05), (10, 1.0, .5), (30, 1.0, .9), (50, .4, 1.0))),
    ("forest", ((150, .8, .1), (130, .6, .35), (90, .5, .65), (60, .25, .95))),
    ("ice", ((220, .6, .15), (205, .4, .5), (195, .2, .85), (190, 0.0, 1.0))),
    ("duotone", ((250, .9, .25), (260, .6, .45), (40, .6, .85), (45, .3, 1.0))),
    ("mono", ((0, 0.0, 0.0), (0, 0.0, .33), (0, 0.0, .66), (0, 0.0, 1.0))),
)

# compress mode's quick slices: name -> (hue from, to, turn, sat from, to, val from, to)
SLICES = (
    ("reset", (0.0, 360.0, 0.0, 0.0, 1.0, 0.0, 1.0)),
    ("warm", (330.0, 60.0, 0.0, 0.3, 1.0, 0.0, 1.0)),
    ("cool", (170.0, 250.0, 0.0, 0.3, 1.0, 0.0, 1.0)),
    ("one hue", (200.0, 200.0, 0.0, 0.6, 0.9, 0.0, 1.0)),
    ("grey", (0.0, 360.0, 0.0, 0.0, 0.0, 0.0, 1.0)),
)
SLICE_KEYS = ("hue_from", "hue_to", "hue_turn", "sat_from", "sat_to", "val_from", "val_to")


def declare(panel, r) -> None:
    """The two view settings, panel-only."""
    for pid, key, label, views in ((COMPRESS_PID, COMPRESS_KEY, "Palette compress view",
                                    COMPRESS_VIEWS),
                                   (GRADIENT_PID, GRADIENT_KEY, "Palette gradient view",
                                    GRADIENT_VIEWS)):
        r.enum(pid, label, lambda key=key: panel.__dict__.get(key, 0),
               lambda i, key=key: panel.__dict__.__setitem__(key, int(i)), list(views),
               group="ui", persist=False, modulatable=False, tip=VIEW_TIP)


def view(panel, mode: int) -> str:
    views = GRADIENT_VIEWS if mode else COMPRESS_VIEWS
    i = int(panel.__dict__.get(GRADIENT_KEY if mode else COMPRESS_KEY, 0))
    return views[min(max(i, 0), len(views) - 1)]


def body(panel, sel: str, mode: int) -> dict | None:
    """Palette `sel`'s colour rows in the view picked for `mode`, after its
    view switch: the rects of the params drawn, by id — or None for
    "sliders", whose rows `ui_fx.strip` draws."""
    _switch(panel, mode)
    v = view(panel, mode)
    if v == "sliders":
        return None
    rects: dict = {}
    if not mode:
        _wheel(panel, sel, rects)
        _scroll_elsewhere(panel)
        return rects
    n = _anchors(panel, sel, rects)
    {"dots": _dots, "bar": _bar, "wheels": _grading}[v](panel, sel, n, rects)
    _swatches(panel, sel)
    _scroll_elsewhere(panel)
    return rects


# ---- shared ----


def _pid(sel: str, key: str) -> str:
    return f"{sel}.{key}"


def _param(panel, sel: str, key: str):
    """The palette's param `key` as a control reads it, twice: the one drawn and
    the one whose modulation a ghost shows (a view reads the param an alias
    stands for)."""
    v = _client(panel).view(_pid(sel, key))
    if v is None:
        raise KeyError(_pid(sel, key))
    return v, v


def _client(panel) -> ui_client.PanelClient:
    got = ui_client.of(panel)
    if got is None:
        raise RuntimeError("the palette's views read and write through the panel's client")
    return got


def _write(panel, sel: str, values: dict) -> None:
    """`values`, each in its param's own units, written to their bases
    (`set` by value: clamped or wrapped, snapped to a taper's detent, an
    integer rounded), those that differ from the base: this frame's write of
    the view's drag, one undo step however long it is held, a scroll's gaps
    shorter than `GESTURE_GAP` included."""
    client = _client(panel)
    moved = [Command("set", _pid(sel, k), {"value": float(v)}) for k, v in values.items()
             if client.base(_pid(sel, k)) != float(v)]
    if moved:
        client.drag(f"palette.{sel}", *moved, label=f"{sel} colours", linger=GESTURE_GAP)


def _base(panel, sel: str, key: str) -> float:
    got = _client(panel).base(_pid(sel, key))
    return float(got) if got is not None else 0.0


def _col(h: float, s: float, v: float, a: float = 1.0) -> int:
    r, g, b = colorsys.hsv_to_rgb((h / 360.0) % 1.0, min(max(s, 0.0), 1.0),
                                  min(max(v, 0.0), 1.0))
    return imgui.get_color_u32(imgui.ImVec4(r, g, b, a))


def _polar(cx: float, cy: float, deg: float, r: float) -> imgui.ImVec2:
    t = math.radians(deg)
    return imgui.ImVec2(cx + math.cos(t) * r, cy - math.sin(t) * r)


def _angle(cx: float, cy: float, m) -> float:
    return math.degrees(math.atan2(cy - m.y, m.x - cx)) % 360.0


def _gesture(panel) -> dict:
    """The two-finger gesture under way: the area it began over (None: not
    a view's — the pane's scroll), when it last moved, and the handle it
    moves, picked on its first frame."""
    return panel.__dict__.setdefault("_palette_scroll", {"key": None, "t": -1e9, "target": None})


def _scroll(panel, key: str, x: float, y: float, w: float, h: float):
    """Two fingers on the trackpad over area `key` at (x, y, w, h): the
    screen pixels (dx, dy) a handle moves this frame to follow them, or
    None when the scroll is not this area's. A gesture keeps the area it
    began over until the fingers pause `GESTURE_GAP`, so the pane's scroll
    carrying an area under the cursor goes on scrolling the pane. While the
    cursor rests over an area the area owns imgui's wheel, so the pane under
    it stands still; a scroll taken is taken from imgui too. imgui latches
    its wheel to the window it scrolled for longer than `GESTURE_GAP`: once
    the pane's gesture is over by this measure, the latch is let go."""
    io = imgui.get_io()
    g = _gesture(panel)
    now = imgui.get_time()
    m = io.mouse_pos
    over = (x <= m.x < x + w and y <= m.y < y + h and imgui.is_window_hovered()
            and not ui_fields._dim(panel))
    if not over or (now - g["t"] < GESTURE_GAP and g["key"] != key):
        return None
    owner = imgui.get_id(f"##palette.scroll.{key}")
    held_by = imgui.internal.get_key_owner(imgui.Key.mouse_wheel_y)
    mine = held_by == owner
    ctx = imgui.get_current_context()
    if not mine and ctx.wheeling_window is not None and held_by == ctx.wheeling_window.id_:
        ctx.wheeling_window_release_timer = 0.0
    for k in (imgui.Key.mouse_wheel_x, imgui.Key.mouse_wheel_y):
        imgui.internal.set_key_owner(k, owner)
    wx, wy = io.mouse_wheel_h, io.mouse_wheel
    if not mine or not (wx or wy):
        return None
    if g["key"] != key or now - g["t"] >= GESTURE_GAP:
        g["target"] = None
    g["key"], g["t"] = key, now
    io.mouse_wheel = io.mouse_wheel_h = 0.0
    k = SCROLL_PX if pinch.natural() else -SCROLL_PX    # the fingers' way, either setting
    return wx * k, wy * k


def _scroll_elsewhere(panel) -> None:
    """A scroll no view took this frame is the pane's: its gesture is not
    an area's."""
    io = imgui.get_io()
    if io.mouse_wheel or io.mouse_wheel_h:
        g = _gesture(panel)
        g["key"], g["t"], g["target"] = None, imgui.get_time(), None


def _target(panel, pick):
    """The handle the gesture moves: `pick()` on its first frame, then kept."""
    g = _gesture(panel)
    if g["target"] is None:
        g["target"] = pick()
    return g["target"]


def _along(d) -> float:
    """A scroll on a one-way control: right or up is more."""
    dx, dy = d
    return dx if abs(dx) >= abs(dy) else -dy


def _moved(at: imgui.ImVec2, d) -> imgui.ImVec2:
    return imgui.ImVec2(at.x + d[0], at.y + d[1])


def _pick_end(wide: bool, d: float) -> str:
    """Of two hue ends on one spot, the one a move of `d` degrees (counter-
    clockwise positive) takes: a whole wheel opens from where the move
    leaves, a single hue widens the way it goes."""
    if wide:
        return "hue_from" if d > 0 else "hue_to"
    return "hue_to" if d > 0 else "hue_from"


def _item(panel, item_id: str, x: float, y: float, w: float, h: float,
          a=None, rects: dict | None = None) -> tuple[bool, bool]:
    """An invisible hit at (x, y) — param `a`'s own control when given (its
    tooltip, menu and Learn frame) — and whether it is (held, hovered)."""
    imgui.set_cursor_screen_pos(imgui.ImVec2(x, y))
    imgui.invisible_button(item_id, imgui.ImVec2(max(w, 1.0), max(h, 1.0)))
    held = imgui.is_item_active() and not ui_fields._dim(panel)
    hovered = imgui.is_item_hovered()
    if a is not None:
        panel._tip(a)
        panel._ctx(a)
        panel._learn_frame(a)
        if rects is not None:
            rects[a.id] = (imgui.get_item_rect_min(), imgui.get_item_rect_max())
    return held, hovered


def _dot_item(panel, sel: str, key: str, at: imgui.ImVec2, rects: dict) -> bool:
    a, _ = _param(panel, sel, key)
    held, _ = _item(panel, f"##{a.id}", at.x - DOT_HIT / 2, at.y - DOT_HIT / 2,
                    DOT_HIT, DOT_HIT, a, rects)
    return held


def _end(x: float, y: float, w: float, h: float) -> None:
    imgui.set_cursor_screen_pos(imgui.ImVec2(x, y))
    imgui.internal.item_size(imgui.ImVec2(w, h))


def _disk(dl, cx: float, cy: float, R: float, r0: float, r1: float, a0: float, a1: float,
          v: float, smax: float = 1.0) -> None:
    """A ring sector of the hue/saturation disk at brightness `v`: hue round
    it, saturation out from the centre (R), from radius r0 to r1 and hue a0
    to a1 degrees. Saturation is linear in RGB at a fixed hue and brightness,
    so the vertex colours give it exactly."""
    n = max(1, math.ceil(abs(a1 - a0) / DISK_SEG))
    uv = imgui.get_font_tex_uv_white_pixel()
    dl.prim_reserve(6 * n, 6 * n)
    for i in range(n):
        h0, h1 = a0 + (a1 - a0) * i / n, a0 + (a1 - a0) * (i + 1) / n
        quad = [(h0, r0), (h0, r1), (h1, r1), (h0, r0), (h1, r1), (h1, r0)]
        for h, r in quad:
            dl.prim_vtx(_polar(cx, cy, h, r), uv, _col(h, smax * r / R if R else 0.0, v))


def _ramp(dl, x: float, y: float, w: float, h: float, cols: list) -> None:
    """Colours `cols` spread evenly over a bar, mixed in RGB between them as
    palette.glsl's gradient mixes its anchors."""
    seg = w / max(len(cols) - 1, 1)
    for i in range(len(cols) - 1):
        a, b = cols[i], cols[i + 1]
        dl.add_rect_filled_multi_color(imgui.ImVec2(x + i * seg, y),
                                       imgui.ImVec2(x + (i + 1) * seg, y + h), a, b, b, a)


def _handle(dl, at: imgui.ImVec2, fill: int, hot: bool, r: float = DOT_R) -> None:
    dl.add_circle_filled(at, r, fill)
    dl.add_circle(at, r + 1.0, ui.u32(ui.RED if hot else ui.TEXT), 0, 2.0 if hot else 1.5)


def _ghost(panel, dl, at: imgui.ImVec2) -> None:
    dl.add_circle(at, DOT_R * 0.6, ui.u32(ui.GHOST), 0, 1.0)
    panel.ghosts = getattr(panel, "ghosts", 0) + 1


def _hint(text: str) -> None:
    imgui.push_style_color(imgui.Col_.text, ui.FAINT)
    imgui.text_wrapped(text)
    imgui.pop_style_color()


def _chips(labels, lit=None) -> int | None:
    """A wrapping row of chips; the index clicked, if one was."""
    got = None
    room = imgui.get_content_region_avail().x
    used = 0.0
    sp = imgui.get_style().item_spacing.x
    for i, label in enumerate(labels):
        w = ui.chip_w(label)
        if i and used + sp + w <= room:
            imgui.same_line()
            used += sp + w
        else:
            used = w
        hit = ui.lit_chip(label, lit == i) if lit is not None else ui.chip(label)
        if hit:
            got = i
    return got


def _switch(panel, mode: int) -> None:
    views = GRADIENT_VIEWS if mode else COMPRESS_VIEWS
    pid = GRADIENT_PID if mode else COMPRESS_PID
    imgui.push_id(pid)
    got = _chips(views, views.index(view(panel, mode)))
    imgui.pop_id()
    if got is not None and _client(panel).entry(pid) is not None:
        _client(panel).send(Command("set", pid, {"choice": views[got]}), label="palette view")


def _anchor_cols(panel, sel: str, n: int) -> list:
    return [_col(*(_base(panel, sel, f"a{i + 1}_{c}") for c in ("hue", "sat", "val")))
            for i in range(n)]


def _anchors(panel, sel: str, rects: dict) -> int:
    pid = _pid(sel, "anchors")
    panel._row(pid, label="colours")
    rects[pid] = (imgui.get_item_rect_min(), imgui.get_item_rect_max())
    return min(max(round(_base(panel, sel, "anchors")), 2), 4)


# ---- compress: the slice on a colour wheel ----


def _wheel(panel, sel: str, rects: dict) -> None:
    from . import ui_fx
    dl = imgui.get_window_draw_list()
    o = imgui.get_cursor_screen_pos()
    w = imgui.get_content_region_avail().x
    side = min(w, WHEEL_MAX)
    cx, cy = o.x + w / 2, o.y + side / 2
    R = side / 2 - RIM_PAD
    rim = R + RIM_GAP
    P = {k: _param(panel, sel, k) for k in SLICE_KEYS}

    def ends(val):
        hf, ht, turn = val("hue_from"), val("hue_to"), val("hue_turn")
        arc = ui_fx.slice_arc(hf, ht)
        return hf + turn, hf + turn + arc, val("sat_from"), val("sat_to")

    a0, a1, sf, st = ends(lambda k: _base(panel, sel, k))
    mid = (a0 + a1) / 2
    turn = _base(panel, sel, "hue_turn")
    at = {"hue_from": _polar(cx, cy, a0, rim), "hue_to": _polar(cx, cy, a1, rim),
          "sat_to": _polar(cx, cy, mid, st * R), "sat_from": _polar(cx, cy, mid, sf * R)}
    m = imgui.get_mouse_pos()

    def wide():
        return ui_fx.slice_arc(_base(panel, sel, "hue_from"), _base(panel, sel, "hue_to")) > 180.0

    held = {k: _dot_item(panel, sel, k, at[k], rects) for k in at}
    # the two hue ends on one spot (a whole wheel, or one hue): the hit is
    # hue_from's, and the way the drag goes says which end it moves
    ends_st = ui_fields._held(panel, f"palette.ends.{sel}", held["hue_from"],
                              lambda: (_angle(cx, cy, m),))
    if ends_st is not None:
        if "same" not in ends_st:
            ends_st["same"] = math.dist(at["hue_from"], at["hue_to"]) < DOT_R
        key = "hue_from"
        if ends_st["same"]:
            d = (_angle(cx, cy, m) - ends_st["t"][0] + 180.0) % 360.0 - 180.0
            if "key" not in ends_st and abs(d) >= 1.0:
                ends_st["key"] = _pick_end(wide(), d)
            key = ends_st.get("key")
        if key is not None:
            _write(panel, sel, {key: (_angle(cx, cy, m) - turn) % 360.0})
    if held["hue_to"]:
        _write(panel, sel, {"hue_to": (_angle(cx, cy, m) - turn) % 360.0})
    for k in ("sat_from", "sat_to"):
        if held[k]:
            _write(panel, sel, {k: min(math.hypot(m.x - cx, m.y - cy) / R, 1.0)})
    # anywhere else on the wheel is hue_turn's: drag round to turn the slice
    t_held, _ = _item(panel, f"##{P['hue_turn'][0].id}", cx - side / 2, o.y, side, side,
                      P["hue_turn"][0], rects)
    st_turn = ui_fields._held(panel, f"palette.turn.{sel}", t_held, lambda: (_angle(cx, cy, m),))
    if st_turn is not None:
        now = _angle(cx, cy, m)
        d = (now - st_turn["t"][0] + 180.0) % 360.0 - 180.0
        st_turn["t"][0] = now
        if d:
            _write(panel, sel, {"hue_turn": (turn + d) % 360.0})
    d = _scroll(panel, f"wheel.{sel}", cx - side / 2, o.y, side, side)
    if d is not None:
        _wheel_scroll(panel, sel, d, at, (cx, cy, R, mid, turn), m, wide)
    # drawn with what was just written
    a0, a1, sf, st = ends(lambda k: _base(panel, sel, k))
    lo, hi = min(sf, st) * R, max(sf, st) * R
    _disk(dl, cx, cy, R, 0.0, R, 0.0, 360.0, DIM_V)
    if a1 - a0 > 0.5:
        _disk(dl, cx, cy, R, lo, max(hi, lo + 1.0), a0, a1, 1.0)
        dl.path_clear()
        dl.path_arc_to(imgui.ImVec2(cx, cy), max(hi, lo + 1.0), -math.radians(a0),
                       -math.radians(a1), 0)
        dl.path_arc_to(imgui.ImVec2(cx, cy), lo, -math.radians(a1), -math.radians(a0), 0)
        dl.path_stroke(ui.u32(ui.TEXT), 1.0, imgui.ImDrawFlags_.closed)
    else:
        dl.add_line(_polar(cx, cy, a0, lo), _polar(cx, cy, a0, max(hi, lo + 1.0)),
                    ui.u32(ui.TEXT), 2.0)
    dl.add_circle(imgui.ImVec2(cx, cy), rim, ui.u32(ui.LINE), 0, RIM_W)
    n = max(1, math.ceil((a1 - a0) / DISK_SEG))
    for i in range(n):
        h0, h1 = a0 + (a1 - a0) * i / n, a0 + (a1 - a0) * (i + 1) / n
        dl.add_line(_polar(cx, cy, h0, rim), _polar(cx, cy, h1, rim),
                    _col((h0 + h1) / 2, 1.0, 1.0), RIM_W)
    mid = (a0 + a1) / 2
    now = {"hue_from": (a0, rim, 1.0), "hue_to": (a1, rim, 1.0),
           "sat_to": (mid, st * R, st), "sat_from": (mid, sf * R, sf)}
    for k, (h, r, s) in now.items():
        _handle(dl, _polar(cx, cy, h, r), _col(h, s, 1.0), held[k])
    if any(P[k][1].modulated for k in at) or P["hue_turn"][1].modulated:
        e0, e1, esf, est = ends(lambda k: float(P[k][1].value))
        em = (e0 + e1) / 2
        for h, r in ((e0, rim), (e1, rim), (em, est * R), (em, esf * R)):
            _ghost(panel, dl, _polar(cx, cy, h, r))
    _end(o.x, o.y, w, side)
    _bright_bar(panel, sel, P, rects)
    got = _chips([name for name, _ in SLICES])
    if got is not None:
        _write(panel, sel, dict(zip(SLICE_KEYS, SLICES[got][1])))
    _hint("Drag a rim dot for the hue ends, an inner dot for saturation, anywhere else on "
          "the wheel to turn the slice. The bar sets the brightness range. Two fingers on "
          "the trackpad move the dot under the cursor.")


def _wheel_scroll(panel, sel: str, d, at: dict, geo, m, wide) -> None:
    """Two fingers over the compress wheel move the handle nearest the
    cursor as a drag would — a hue end round the rim, a saturation dot
    along its line — or, away from every handle, turn the slice."""
    cx, cy, R, mid, turn = geo

    def pick():
        near = min(at, key=lambda k: math.dist(at[k], m))
        if math.dist(at[near], m) > DOT_HIT:
            return "hue_turn"
        if near.startswith("hue") and math.dist(at["hue_from"], at["hue_to"]) < DOT_R:
            return "hue_ends"           # the gesture's first move picks which
        return near

    key = _target(panel, pick)
    if key == "hue_ends":
        to = _angle(cx, cy, _moved(at["hue_from"], d))
        step = (to - _angle(cx, cy, at["hue_from"]) + 180.0) % 360.0 - 180.0
        if not step:
            return
        key = _gesture(panel)["target"] = _pick_end(wide(), step)
    if key in ("hue_from", "hue_to"):
        _write(panel, sel, {key: (_angle(cx, cy, _moved(at[key], d)) - turn) % 360.0})
    elif key in ("sat_from", "sat_to"):
        t = math.radians(mid)
        out = d[0] * math.cos(t) - d[1] * math.sin(t)
        _write(panel, sel, {key: min(max(_base(panel, sel, key) + out / R, 0.0), 1.0)})
    else:
        r = math.hypot(m.x - cx, m.y - cy)
        q = m if r >= R / 3 else _polar(cx, cy, _angle(cx, cy, m) if r else 90.0, R / 3)
        step = (_angle(cx, cy, _moved(q, d)) - _angle(cx, cy, q) + 180.0) % 360.0 - 180.0
        if step:
            _write(panel, sel, {"hue_turn": (turn + step) % 360.0})


def _bright_bar(panel, sel: str, P: dict, rects: dict) -> None:
    dl = imgui.get_window_draw_list()
    o = imgui.get_cursor_screen_pos()
    w = imgui.get_content_region_avail().x
    h = DOT_HIT
    ui_fields.text(dl, o.x, o.y, h, "bright", "micro", ui.FONT_MICRO, ui.DIM)
    bx, bw = o.x + ui.LABEL_W, max(w - ui.LABEL_W - DOT_R, 1.0)
    by = o.y + (h - BAR_H) / 2
    m = imgui.get_mouse_pos()
    held = {}
    for k in ("val_to", "val_from"):
        x = bx + bw * _base(panel, sel, k)
        held[k] = _dot_item(panel, sel, k, imgui.ImVec2(x, o.y + h / 2), rects)
        if held[k]:
            _write(panel, sel, {k: min(max((m.x - bx) / bw, 0.0), 1.0)})
    d = _scroll(panel, f"bright.{sel}", bx - DOT_R, o.y, bw + 2 * DOT_R, h)
    if d is not None:
        k = _target(panel, lambda: min(("val_to", "val_from"), key=lambda k: abs(
            bx + bw * _base(panel, sel, k) - m.x)))
        _write(panel, sel, {k: min(max(_base(panel, sel, k) + _along(d) / bw, 0.0), 1.0)})
    vf, vt = _base(panel, sel, "val_from"), _base(panel, sel, "val_to")
    black, white = _col(0, 0, 0), _col(0, 0, 1)
    dl.add_rect_filled_multi_color(imgui.ImVec2(bx, by), imgui.ImVec2(bx + bw, by + BAR_H),
                                   black, white, white, black)
    lo, hi = min(vf, vt), max(vf, vt)
    veil = ui.u32(ui.PALETTE_VEIL)
    dl.add_rect_filled(imgui.ImVec2(bx, by), imgui.ImVec2(bx + bw * lo, by + BAR_H), veil)
    dl.add_rect_filled(imgui.ImVec2(bx + bw * hi, by), imgui.ImVec2(bx + bw, by + BAR_H), veil)
    dl.add_rect(imgui.ImVec2(bx, by), imgui.ImVec2(bx + bw, by + BAR_H), ui.u32(ui.LINE))
    for k, v in (("val_from", vf), ("val_to", vt)):
        _handle(dl, imgui.ImVec2(bx + bw * v, o.y + h / 2), _col(0, 0, v), held[k])
        if P[k][1].modulated:
            _ghost(panel, dl, imgui.ImVec2(bx + bw * float(P[k][1].value), o.y + h / 2))
    _end(o.x, o.y, w, h)


# ---- gradient: dots on a wheel ----


def _dots(panel, sel: str, n: int, rects: dict) -> None:
    dl = imgui.get_window_draw_list()
    o = imgui.get_cursor_screen_pos()
    w = imgui.get_content_region_avail().x
    side = min(w, WHEEL_MAX)
    cx, cy = o.x + w / 2, o.y + side / 2
    R = side / 2 - RIM_PAD
    m = imgui.get_mouse_pos()

    def spot(i):
        h, s = _base(panel, sel, f"a{i + 1}_hue"), _base(panel, sel, f"a{i + 1}_sat")
        return _polar(cx, cy, h, s * R)

    held = [False] * n
    for i in reversed(range(n)):         # the last dot is drawn on top: it takes the click
        at = spot(i)
        held[i], hov = _item(panel, f"##palette.dot.{sel}.{i + 1}", at.x - DOT_HIT / 2,
                             at.y - DOT_HIT / 2, DOT_HIT, DOT_HIT)
        if hov:
            ui.tooltip(f"colour {i + 1}: drag for its hue (round) and saturation (out)\n"
                       "its brightness is the row under the wheel")
        if held[i]:
            _write(panel, sel, {f"a{i + 1}_hue": _angle(cx, cy, m),
                                f"a{i + 1}_sat": min(math.hypot(m.x - cx, m.y - cy) / R, 1.0)})
    d = _scroll(panel, f"dots.{sel}", cx - side / 2, o.y, side, side)
    if d is not None:            # two fingers move the dot nearest the cursor, the top one of a pile
        i = _target(panel, lambda: min(reversed(range(n)), key=lambda i: math.dist(spot(i), m)))
        to = _moved(spot(i), d)
        _write(panel, sel, {f"a{i + 1}_hue": _angle(cx, cy, to),
                            f"a{i + 1}_sat": min(math.hypot(to.x - cx, to.y - cy) / R, 1.0)})
    _disk(dl, cx, cy, R, 0.0, R, 0.0, 360.0, 1.0)
    dl.add_circle(imgui.ImVec2(cx, cy), R, ui.u32(ui.LINE), 0, 1.0)
    pts = [spot(i) for i in range(n)]
    for a, b in itertools.pairwise(pts):
        dl.add_line(a, b, ui.u32(ui.TEXT), 1.0)
    cols = _anchor_cols(panel, sel, n)
    for i, at in enumerate(pts):
        _handle(dl, at, cols[i], held[i], DOT_R + 1.0)
        ui_fields.text(dl, at.x - 3.5, at.y - DOT_R, 2 * DOT_R, str(i + 1), "micro",
                       ui.FONT_MICRO, ui.TEXT if _base(panel, sel, f"a{i + 1}_val") < 0.6
                       else ui.PALETTE_INK)
    _end(o.x, o.y, w, side)
    _ramp_row(panel, sel, n)
    for i in range(n):
        pid = _pid(sel, f"a{i + 1}_val")
        panel._row(pid, label=f"{i + 1} bright")
        rects[pid] = (imgui.get_item_rect_min(), imgui.get_item_rect_max())
    _hint("Each dot is one colour of the gradient, 1 for the darkest parts of the "
          "picture. Drag it round for hue and out for saturation, or move it with two "
          "fingers on the trackpad.")


def _ramp_row(panel, sel: str, n: int) -> tuple[float, float, float]:
    dl = imgui.get_window_draw_list()
    o = imgui.get_cursor_screen_pos()
    w = imgui.get_content_region_avail().x
    _ramp(dl, o.x, o.y, w, RAMP_H, _anchor_cols(panel, sel, n))
    dl.add_rect(o, imgui.ImVec2(o.x + w, o.y + RAMP_H), ui.u32(ui.LINE))
    _end(o.x, o.y, w, RAMP_H)
    return o.x, o.y, w


# ---- gradient: the bar with its stops ----


def _bar(panel, sel: str, n: int, rects: dict) -> None:
    dl = imgui.get_window_draw_list()
    picked = panel.__dict__.setdefault("_palette_stop", {})
    cur = min(picked.get(sel, 0), n - 1)
    x, _y, w = _ramp_row(panel, sel, n)
    o = imgui.get_cursor_screen_pos()
    for i in range(n):
        sx = x + w * i / (n - 1)
        sx = min(max(sx, x + DOT_R), x + w - DOT_R)
        _, hov = _item(panel, f"##palette.stop.{sel}.{i + 1}", sx - DOT_HIT / 2, o.y,
                       DOT_HIT, DOT_HIT)
        if imgui.is_item_clicked():
            cur = picked[sel] = i
        if hov:
            ui.tooltip(f"colour {i + 1}: click to edit it below")
    cols = _anchor_cols(panel, sel, n)
    for i in range(n):
        sx = min(max(x + w * i / (n - 1), x + DOT_R), x + w - DOT_R)
        at = imgui.ImVec2(sx, o.y + DOT_HIT / 2)
        dl.add_triangle_filled(imgui.ImVec2(sx, o.y), imgui.ImVec2(sx - 4, o.y + 4),
                               imgui.ImVec2(sx + 4, o.y + 4), ui.u32(ui.TEXT))
        _handle(dl, at, cols[i], i == cur)
    _end(o.x, o.y, w, DOT_HIT)
    pre = f"a{cur + 1}_"
    o = imgui.get_cursor_screen_pos()
    side = min(w - STRIP_W - GAP, SV_MAX)
    m = imgui.get_mouse_pos()
    h, s, v = (_base(panel, sel, pre + c) for c in ("hue", "sat", "val"))
    sv_held, hov = _item(panel, f"##palette.sv.{sel}", o.x, o.y, side, side)
    if hov:
        ui.tooltip(f"colour {cur + 1}: across for saturation, up for brightness")
    if sv_held:
        _write(panel, sel, {pre + "sat": min(max((m.x - o.x) / side, 0.0), 1.0),
                            pre + "val": min(max(1.0 - (m.y - o.y) / side, 0.0), 1.0)})
    hx = o.x + side + GAP
    hue_a, _ = _param(panel, sel, pre + "hue")
    h_held, _ = _item(panel, f"##{hue_a.id}", hx, o.y, STRIP_W, side, hue_a, rects)
    if h_held:
        _write(panel, sel, {pre + "hue": min(max((m.y - o.y) / side, 0.0), 1.0) * 360.0})
    d = _scroll(panel, f"sv.{sel}", o.x, o.y, side, side)
    if d is not None:
        _write(panel, sel, {pre + "sat": min(max(s + d[0] / side, 0.0), 1.0),
                            pre + "val": min(max(v - d[1] / side, 0.0), 1.0)})
    d = _scroll(panel, f"hue.{sel}", hx, o.y, STRIP_W, side)
    if d is not None:            # down the strip (or right) is on round the hues
        down = d[1] if abs(d[1]) >= abs(d[0]) else d[0]
        _write(panel, sel, {pre + "hue": (h + down / side * 360.0) % 360.0})
    h, s, v = (_base(panel, sel, pre + c) for c in ("hue", "sat", "val"))
    # saturation across, then brightness down over it: each layer is linear
    # on one axis, so the rect's two triangles draw it exactly
    white, pure = _col(0, 0, 1), _col(h, 1, 1)
    clear, black = _col(0, 0, 0, 0.0), _col(0, 0, 0)
    far = imgui.ImVec2(o.x + side, o.y + side)
    dl.add_rect_filled_multi_color(o, far, white, pure, pure, white)
    dl.add_rect_filled_multi_color(o, far, clear, clear, black, black)
    dl.add_rect(o, imgui.ImVec2(o.x + side, o.y + side), ui.u32(ui.LINE))
    _handle(dl, imgui.ImVec2(o.x + s * side, o.y + (1 - v) * side), _col(h, s, v), sv_held)
    sat_p, val_p = _param(panel, sel, pre + "sat")[1], _param(panel, sel, pre + "val")[1]
    if sat_p.modulated or val_p.modulated:
        _ghost(panel, dl, imgui.ImVec2(o.x + float(sat_p.value) * side,
                                       o.y + (1 - float(val_p.value)) * side))
    for k in range(6):
        y0, y1 = o.y + side * k / 6, o.y + side * (k + 1) / 6
        a, b = _col(60 * k, 1, 1), _col(60 * (k + 1), 1, 1)
        dl.add_rect_filled_multi_color(imgui.ImVec2(hx, y0), imgui.ImVec2(hx + STRIP_W, y1),
                                       a, a, b, b)
    hue_p = _param(panel, sel, pre + "hue")[1]
    if hue_p.modulated:
        gy = o.y + side * (float(hue_p.value) % 360.0) / 360.0
        dl.add_rect(imgui.ImVec2(hx - 1, gy - 2), imgui.ImVec2(hx + STRIP_W + 1, gy + 2),
                    ui.u32(ui.GHOST), 2.0, 1.0)
        panel.ghosts = getattr(panel, "ghosts", 0) + 1
    hy = o.y + side * (h % 360.0) / 360.0
    dl.add_rect(imgui.ImVec2(hx - 2, hy - 3), imgui.ImVec2(hx + STRIP_W + 2, hy + 3),
                ui.u32(ui.RED if h_held else ui.TEXT), 2.0, 2.0)
    _end(o.x, o.y, w, side)
    if _chips(["reverse"]) is not None:
        vals = [[_base(panel, sel, f"a{i + 1}_{c}") for c in ("hue", "sat", "val")]
                for i in range(n)]
        _write(panel, sel, {f"a{i + 1}_{c}": vals[n - 1 - i][j] for i in range(n)
                            for j, c in enumerate(("hue", "sat", "val"))})
    _hint(f"Colour {cur + 1}: hue {h:.0f}°, sat {s:.2f}, bright {v:.2f}. The stops sit "
          "evenly along the bar: the darkest parts of the picture take the left one.")


# ---- gradient: grading wheels ----


def _grading(panel, sel: str, n: int, rects: dict) -> None:
    dl = imgui.get_window_draw_list()
    o = imgui.get_cursor_screen_pos()
    w = imgui.get_content_region_avail().x
    cols = min(max(int((w + GAP) // (GRADE_MIN + GAP)), 1), n)
    ws = min(GRADE_MAX, (w - GAP * (cols - 1)) / cols)
    label_h = ui_fields.head_h()
    rows = math.ceil(n / cols)
    m = imgui.get_mouse_pos()
    names = BANDS[n]
    for i in range(n):
        r, c = divmod(i, cols)
        in_row = min(cols, n - r * cols)
        left = o.x + (w - (in_row * ws + (in_row - 1) * GAP)) / 2
        x, y = left + c * (ws + GAP), o.y + r * (ws + label_h + GAP)
        cx, cy = x + ws / 2, y + ws / 2
        R = ws / 2 - RIM_PAD
        ring = R + RIM_GAP
        pre = f"a{i + 1}_"
        val_a, val_p = _param(panel, sel, pre + "val")
        held, hov = _item(panel, f"##{val_a.id}", x, y, ws, ws, val_a, rects)
        st = ui_fields._held(panel, f"palette.grade.{sel}.{i}", held, lambda: (0.0,))
        if hov and imgui.is_mouse_double_clicked(0):
            _write(panel, sel, {pre + "sat": 0.0})
            if st is not None:
                st["reset"] = True          # the rest of this press leaves the puck at the centre
        if st is not None and not st.get("reset"):
            if "ring" not in st:
                st["ring"] = math.hypot(m.x - cx, m.y - cy) > R
            if st["ring"]:
                t = (RING_START - _angle(cx, cy, m)) % 360.0
                if t > RING_SWEEP:
                    t = RING_SWEEP if t < (360.0 + RING_SWEEP) / 2 else 0.0
                _write(panel, sel, {pre + "val": t / RING_SWEEP})
            else:
                _write(panel, sel, {pre + "hue": _angle(cx, cy, m),
                                    pre + "sat": min(math.hypot(m.x - cx, m.y - cy) / R, 1.0)})
        d = _scroll(panel, f"grade.{sel}.{i}", x, y, ws, ws)
        if d is not None:        # two fingers: the puck, or the ring when begun outside the disk
            part = _target(panel, lambda cx=cx, cy=cy, R=R: "ring"
                           if math.hypot(m.x - cx, m.y - cy) > R else "puck")
            if part == "ring":
                v = _base(panel, sel, pre + "val")
                arc = ring * math.radians(RING_SWEEP)
                _write(panel, sel, {pre + "val": min(max(v + _along(d) / arc, 0.0), 1.0)})
            else:
                h, s = _base(panel, sel, pre + "hue"), _base(panel, sel, pre + "sat")
                to = _moved(_polar(cx, cy, h, s * R), d)
                _write(panel, sel, {pre + "hue": _angle(cx, cy, to),
                                    pre + "sat": min(math.hypot(to.x - cx, to.y - cy) / R, 1.0)})
        h, s, v = (_base(panel, sel, pre + k) for k in ("hue", "sat", "val"))
        _disk(dl, cx, cy, R, 0.0, R, 0.0, 360.0, GRADE_V)
        dl.add_circle(imgui.ImVec2(cx, cy), R, ui.u32(ui.LINE), 0, 1.0)
        dl.add_line(imgui.ImVec2(cx - 5, cy), imgui.ImVec2(cx + 5, cy), ui.u32(ui.LINE), 1.0)
        dl.add_line(imgui.ImVec2(cx, cy - 5), imgui.ImVec2(cx, cy + 5), ui.u32(ui.LINE), 1.0)
        c0 = imgui.ImVec2(cx, cy)
        dl.path_clear()
        dl.path_arc_to(c0, ring, -math.radians(RING_START),
                       -math.radians(RING_START - RING_SWEEP), 0)
        dl.path_stroke(ui.u32(ui.LINE), RIM_W)
        if v > 0.0:
            dl.path_clear()
            dl.path_arc_to(c0, ring, -math.radians(RING_START),
                           -math.radians(RING_START - RING_SWEEP * v), 0)
            dl.path_stroke(ui.u32(ui.RED if held and st and st.get("ring") else ui.TEXT),
                           RIM_W)
        if val_p.modulated:
            _ghost(panel, dl, _polar(cx, cy, RING_START - RING_SWEEP * float(val_p.value), ring))
        _handle(dl, _polar(cx, cy, h, s * R), _col(h, s, v),
                bool(held and st and not st.get("ring")), DOT_R - 1.0)
        word = f"{names[i]} {v:.2f}"
        word = ui.fit_micro(word, ws)
        ui_fields.text(dl, x, y + ws, label_h, word, "micro", ui.FONT_MICRO, ui.DIM)
    _end(o.x, o.y, w, rows * (ws + label_h) + (rows - 1) * GAP)
    _ramp_row(panel, sel, n)
    _hint("Push a wheel's puck from the centre to tint that part of the picture; the ring "
          "sets its brightness. Double-click a wheel to take its tint out. Two fingers on "
          "the trackpad push the puck, or turn the ring from outside the disk.")


# ---- gradient: the swatch book ----


def _swatches(panel, sel: str) -> None:
    dl = imgui.get_window_draw_list()
    saved = panel.__dict__.setdefault("_palette_saved", [])
    book = list(SWATCHES) + [(f"saved {i + 1}", s) for i, s in enumerate(saved)]
    imgui.push_style_color(imgui.Col_.text, ui.FAINT)
    imgui.text("swatches")
    imgui.pop_style_color()
    room = imgui.get_content_region_avail().x
    sp = imgui.get_style().item_spacing.x
    used = 0.0
    for j, (name, stops) in enumerate(book):
        if j and used + sp + SWATCH_W <= room:
            imgui.same_line()
            used += sp + SWATCH_W
        else:
            used = SWATCH_W
        p = imgui.get_cursor_screen_pos()
        imgui.invisible_button(f"##palette.swatch.{sel}.{j}", imgui.ImVec2(SWATCH_W, SWATCH_H))
        hov = imgui.is_item_hovered()
        if hov:
            ui.tooltip(f"{name}\nclick to load its {len(stops)} colours")
        if imgui.is_item_clicked() and not ui_fields._dim(panel):
            vals = {"anchors": float(len(stops))}
            for i, (h, s, v) in enumerate(stops):
                vals.update({f"a{i + 1}_hue": h, f"a{i + 1}_sat": s, f"a{i + 1}_val": v})
            _write(panel, sel, vals)
        _ramp(dl, p.x, p.y, SWATCH_W, SWATCH_H, [_col(*s) for s in stops])
        dl.add_rect(p, imgui.ImVec2(p.x + SWATCH_W, p.y + SWATCH_H),
                    ui.u32(ui.TEXT if hov else ui.LINE), 3.0)
    if _chips(["save these"]) is not None:
        n = min(max(round(_base(panel, sel, "anchors")), 2), 4)
        saved.append(tuple(tuple(_base(panel, sel, f"a{i + 1}_{c}") for c in ("hue", "sat", "val"))
                           for i in range(n)))
