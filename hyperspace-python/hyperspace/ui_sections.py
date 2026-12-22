"""An effect's strip set out in sections by what a change can do to the
picture: what `ui_fx.strip` draws under the common rows for an effect whose Python
half sets sections out (`fx.sections`, read in `surface.effects.effect`).

- **A section** is a header — a chevron that folds it, its title and its risk
  as an icon and a word (`RISKS`: never a colour alone) — over its rows, a
  form of the kit's fields (`ui_fields.form`), a continuous param a knob. What is folded is the panel's
  own, by effect file, never saved.
- **A row** is its cells side by side: a param drawn as its kind asks, or a pair as one XY
  square with a knob an axis (`ui_fields.pad`), which is the param's own control.
- **A safe range** is drawn under each knob the half gives one for (`span_bar`), and along
  the edges of a square, x's under it and y's beside it (`square`), its words below: how far the param can go down and up from where it is with the picture kept.
  It is a scale of distance from the value, a decade a step and the value in the
  middle, so a range of 1e-9 and one of 1 both read: bright as far as is safe, hatched past it,
  with a post at a wall. Its ends are said under it, a triangle by one that is
  under `FINE_PX` of the knob's throw: too near to stop at by a drag. Each is one axis moved
  alone: the two of a square are never drawn as an area.
- **A picker with pictures** (`shelf`) is its select, then a tile a choice: those in the
  set the picture is of now, under its name, and the rest behind a chip.
- **An idle param** — one the picture does not read as things stand — is
  dimmed, and stays live.

Functions over the Panel, like `ui_fx`: what is drawn is the client's read of
the effect, and every write is a control's own."""

from __future__ import annotations

import math

from imgui_bundle import imgui

from . import ui, ui_client, ui_fields, ui_kit
from .paramspec import Kind
from .surface.pictures import PICK

# a section's risk → its icon (Lucide's), its word
RISKS = {
    "safe": ("check", "safe"),
    "drift": ("waves", "can drift"),
    "live": ("activity", "by depth"),
    "cut": ("triangle_alert", "always cuts"),
    "cost": ("gauge", "speed only"),
}
FOLDS = "_fx_folds"         # the panel's attribute: (effect file, title) → folded
HEAD_ICON = 14.0            # px: a header's chevron
EDGE_W = 16.0               # px beside a square that a range along its edge takes: the bar, its posts, a gap
WALL, END = "wall", "end"   # what stops a range (`fx.reading`); anything else is a drift
BAR_H = 8.0                 # px: a safe range's bar
BAR_NEAR = 1e-14            # the distance at the bar's middle; its ends are the param's whole range
STACK_W = 240.0             # px: a strip narrower than this has no room for two squares, or words beside two knobs
HATCH = 5.0                 # px between two strokes of the hatching
POST_OUT = 2.0              # px a wall's post stands out of the bar
FINE_PX = 3.0               # px of a knob's throw: a range under this is too fine for a drag
MARK_W = 2.0                # px: the value's own mark, and a post
SPAN_TIP = ("Safe range: {down} down, {up} up.\nThe bar is distance from the value, a tenth as far "
            "each step in. Bright keeps the picture, hatched does not.")
SPAN_WORDS = {WALL: "to a wall", END: "to the end of the knob"}
SPAN_DRIFT = "before the view leaves its detail"
SPAN_FINE = "\nThe triangle: too fine for a drag of this knob. Use the drive, or type a value."


TILE_W = 80.0               # px: a tile is at least this wide; as many as fit share the row
TILE_ASPECT = 16.0 / 9.0    # a tile's picture (`pickpics.CELL_W` × `CELL_H`)
WHITE = imgui.ImVec4(1.0, 1.0, 1.0, 1.0)        # a picture drawn as it is
REST = "_fx_rest"           # the panel's attribute: the params whose other choices are shown
REST_WORDS = "{n} in other sets"


def draw(panel, pre: str, spec: dict, words: dict, veil) -> dict:
    """The sections of effect `spec` (`surface.effects.effect`), node `pre`, under the
    cursor; `words`: the label of a param by key, `veil(lo, hi)` dims what is drawn
    in a rect. Its controls' item rects, by param id."""
    rects: dict = {}
    folds = panel.__dict__.setdefault(FOLDS, {})
    for s in spec["sections"]:
        rows = [[c for c in row if all(panel._view_of(f"{pre}.{k}") is not None for k in _keys(c))]
                for row in s["rows"]]
        rows = [row for row in rows if row]
        if not rows:
            continue
        key = (spec["file"], s["title"])
        shut = folds.get(key, s["folded"])
        if _head(pre, s, shut):
            folds[key] = shut = not shut
        if shut:
            continue
        if s["risk"] == "live" and spec["reading"]["says"]:
            imgui.push_style_color(imgui.Col_.text, ui.FAINT)
            imgui.text_wrapped(spec["reading"]["says"])
            imgui.pop_style_color()
        _body(panel, pre, spec, rows, words, rects, veil)
    return rects


def _head(pre: str, s: dict, shut: bool) -> bool:
    """Section `s`'s header, the whole line its fold; True when clicked."""
    T = ui_kit.mod("tokens")
    imgui.dummy(imgui.ImVec2(0.0, T.SPACE[1]))
    p, w = imgui.get_cursor_screen_pos(), imgui.get_content_region_avail().x
    h = imgui.get_text_line_height() + 2 * T.SPACE[0.5]
    dl = imgui.get_window_draw_list()
    imgui.set_next_item_allow_overlap()
    hit = imgui.invisible_button(f"##section.{pre}.{s['title'].lower()}", imgui.ImVec2(w, h))
    hot = imgui.is_item_hovered()
    if hot and s["note"]:
        ui.tooltip(s["note"])
    ink = ui.TEXT if hot else ui.DIM
    ui_kit.mod("draw").icon(dl, "chevron_right" if shut else "chevron_down", p.x,
                            p.y + (h - HEAD_ICON) / 2, HEAD_ICON, (ink.x, ink.y, ink.z, ink.w))
    tw = ui_fields.text(dl, p.x + HEAD_ICON + T.SPACE[1], p.y, h, s["title"], "ui", ui.FONT_BASE, ui.TEXT)
    icon, word = RISKS.get(s["risk"], ("", ""))
    x = p.x + HEAD_ICON + T.SPACE[1] + tw + T.SPACE[2]
    right = p.x + w
    if word:
        tag_w = ui.tag_w(word)
        right -= tag_w
        imgui.set_cursor_screen_pos(imgui.ImVec2(right, p.y + T.SPACE[0.5]))
        amber = ui.CAUTION if s["risk"] == "cut" else None
        ui.tag(icon, word, s["note"], None if amber is None else (amber.x, amber.y, amber.z))
        right -= T.SPACE[2]
    y = round(p.y + h / 2) + 0.5
    if right > x:
        dl.add_line(imgui.ImVec2(x, y), imgui.ImVec2(right, y), ui.u32(ui.LINE), 1.0)
    ui_kit.end_block((p.x, p.y, w, h))
    return hit


def _keys(cell) -> list[str]:
    """The param keys of a row's cell: a square's two, or its one."""
    return cell["keys"] if isinstance(cell, dict) else [cell]


def _body(panel, pre: str, spec: dict, rows: list[list], words: dict, rects: dict,
          veil) -> None:
    """A section's `rows` as one form."""
    k = ui_kit.begin(panel)
    T = ui_kit.mod("tokens")
    spans, idle = spec["reading"]["spans"], set(spec["reading"]["idle"])
    ranged = set(spec["reading"]["terms"])
    picks = spec["reading"]["picks"]
    squares: dict[str, tuple] = {}      # a square's cell key → (the cell, the room its ranges take)
    over: set[str] = set()              # the keys whose words are over and under their knobs
    if imgui.get_content_region_avail().x < STACK_W:        # a square over the next
        rows = [part for row in rows for part in
                ([[c] for c in row] if any(isinstance(c, dict) for c in row) else [row])]
    form = []
    upright = imgui.get_content_region_avail().x < STACK_W
    for row in rows:
        if len(row) == 1 and isinstance(row[0], str) and row[0] in picks:
            pid = f"{pre}.{row[0]}"
            got = picks[row[0]]
            form.append([(row[0], lambda w, pid=pid, got=got: ui_fields.labelled_h(panel, pid)
                          + T.SPACE[2] + shelf_h(panel, pid, got, w))])
            continue
        if any(isinstance(c, dict) for c in row):
            # squares side by side keep the same room for ranges, so their knobs line up
            has = any(ranged.intersection(_keys(c)) for c in row)
            left, under = (EDGE_W, EDGE_W + 2 * ui.FONT_MICRO + T.SPACE[0.5]) if has else (0.0, 0.0)
            cells = []
            for c in row:
                squares["/".join(c["keys"])] = (c, left, under)
                cells.append(("/".join(c["keys"]), lambda w, a=left, b=under: ui_fields.pad_h(w, 2, a, b)))
            form.append(cells)
            continue
        if upright and len(row) > 1:
            over.update(row)
        tall = max(_height(panel, f"{pre}.{key}", key in ranged, key in over) for key in row)
        form.append([(key, tall) for key in row])

    def cell(key: str, rect) -> None:
        x, y, w, h = rect
        if key in squares:
            c, left, under = squares[key]
            rects.update(square(panel, k, pre, c, spans, ranged, rect, left, under))
            if idle.issuperset(c["keys"]):
                veil(imgui.ImVec2(x, y), imgui.ImVec2(x + w, y + h))
            return
        pid = f"{pre}.{key}"
        kind = panel._view(pid).kind
        word = words.get(key)
        if kind is Kind.CONTINUOUS:
            if key in over:
                ui_fields.knob_upright(panel, k, pid, (x, y, w, h), word)
            else:
                ui_fields.knob_field(panel, k, pid, (x, y, w, ui_fields.knob_field_h()), word)
        elif kind is Kind.TRIGGER:
            ui_fields.button(panel, k, pid, rect, word)
        elif is_switch(panel, pid):
            ui_fields.switch(panel, k, pid, rect, word)
        else:
            ui_fields.labelled(panel, k, pid, rect, word)
            if key in picks:
                rects[pid] = (imgui.get_item_rect_min(), imgui.get_item_rect_max())
                top = ui_fields.labelled_h(panel, pid) + T.SPACE[2]
                shelf(panel, k, pid, picks[key], (x, y + top, w, h - top))
                return
        rects[pid] = (imgui.get_item_rect_min(), imgui.get_item_rect_max())
        if key in ranged:
            span_bar(panel, k, pid, spans.get(key),
                     (x, y + ui_fields.knob_field_h() + T.SPACE[0.5], w, span_h()))
        if key in idle:
            veil(imgui.ImVec2(x, y), imgui.ImVec2(x + w, y + h))

    with ui_kit.mod("uictx").chrome(k):
        ui_fields.form(panel, k, form, cell, gap_y=T.SPACE[2])


def is_switch(panel, pid: str) -> bool:
    p = panel._view(pid)
    return p.kind is Kind.TOGGLE or (p.kind is Kind.ENUM and list(p.names) == ["off", "on"])


def _height(panel, pid: str, ranged: bool, over: bool) -> float:
    if panel._view(pid).kind is Kind.CONTINUOUS:
        if over:
            return ui_fields.knob_upright_h()
        return ui_fields.knob_field_h() + (ui_kit.mod("tokens").SPACE[0.5] + span_h() if ranged else 0.0)
    return ui.FIELD_ROW_H if is_switch(panel, pid) or panel._view(pid).kind is Kind.TRIGGER \
        else ui_fields.labelled_h(panel, pid)


# ---------------------------------------------------------------- a safe range

def span_h() -> float:
    """A safe range's height: its bar, and its ends' words."""
    return BAR_H + 2 * POST_OUT + ui.FONT_MICRO


def span_at(far: float, room: float) -> float:
    """Where a distance `far` from the value is on its half of the bar, 0 at the middle … 1
    at `room`, the param's whole range: a decade is the same length anywhere."""
    if far <= BAR_NEAR or room <= BAR_NEAR:
        return 0.0
    return min(math.log(far / BAR_NEAR) / math.log(room / BAR_NEAR), 1.0)


def said(far: float) -> str:
    """A distance as the bar's words say it: two figures, "0.064", "2.5e-8"."""
    return "0" if far <= 0.0 else f"{far:.2g}".replace("e-0", "e-")


def _fine(span, room: float) -> list[bool]:
    """Whether each way of `span` is too near to stop at by a drag of its knob."""
    return [why != END and far < FINE_PX * room / ui.KNOB_THROW
            for far, why in ((span[0], span[2]), (span[1], span[3]))]


def _room(p) -> float:
    return float(p.hi) - float(p.lo)


def bar(dl, x: float, y: float, length: float, span, room: float, upright: bool = False) -> None:
    """A safe range `span` ([down, up, what stops it down, … up]; None: not worked out, or none) of
    a param `room` wide, `length` px along from (x, y): across, or `upright`, up the way up."""
    def at(along: float, across: float) -> imgui.ImVec2:
        return imgui.ImVec2(x + across, y + length - along) if upright else imgui.ImVec2(x + along, y + across)

    def box(a: float, b: float, col) -> None:
        p, q = at(a, 0.0), at(b, BAR_H)
        dl.add_rect_filled(imgui.ImVec2(min(p.x, q.x), min(p.y, q.y)), imgui.ImVec2(max(p.x, q.x), max(p.y, q.y)),
                           ui.u32(col))

    def post(a: float, col) -> None:
        dl.add_line(at(a, -POST_OUT), at(a, BAR_H + POST_OUT), ui.u32(col), MARK_W)
    mid = length / 2
    box(0.0, length, ui.PAD_BG)
    if span is not None:
        for side, far, why in ((-1, span[0], span[2]), (1, span[1], span[3])):
            edge = mid + side * mid * (1.0 if why == END else span_at(far, room))
            box(min(mid, edge), max(mid, edge), ui.SOFT)
            a, b = sorted((edge, mid + side * mid))
            if b - a > 1.0:
                _hatch(dl, at(a, 0.0), at(b, BAR_H))
            if why == WALL:
                post(edge, ui.CAUTION)
    p, q = at(0.0, 0.0), at(length, BAR_H)
    dl.add_rect(imgui.ImVec2(min(p.x, q.x), min(p.y, q.y)), imgui.ImVec2(max(p.x, q.x), max(p.y, q.y)),
                ui.u32(ui.LINE))
    post(mid, ui.RED)


def ends(dl, x: float, y: float, w: float, span, room: float) -> None:
    """`span`'s two distances in words along a line `w` wide, a triangle by one too fine to drag;
    one between them where there is no room for each."""
    fine = _fine(span, room)
    down, up = f"−{said(span[0])}", f"+{said(span[1])}"
    down_w, up_w = ui._micro_width(down), ui._micro_width(up)
    step, c = ui_kit.mod("tokens").SPACE[1], ui.CAUTION
    ui_fields.text(dl, x, y, ui.FONT_MICRO, down, "micro", ui.FONT_MICRO, ui.DIM)
    ui_fields.text(dl, x + w - up_w, y, ui.FONT_MICRO, up, "micro", ui.FONT_MICRO, ui.DIM)
    if down_w + up_w + sum(fine) * (step + ui.FONT_MICRO) + step > w:       # no room for one each
        fine_at = ((any(fine) and down_w + up_w + ui.FONT_MICRO < w,
                    x + (w + down_w - up_w - ui.FONT_MICRO) / 2),)
    else:
        fine_at = ((fine[0], x + down_w + step), (fine[1], x + w - up_w - step - ui.FONT_MICRO))
    for shown, ix in fine_at:
        if shown:
            ui_kit.mod("draw").icon(dl, "triangle_alert", ix, y, ui.FONT_MICRO, (c.x, c.y, c.z, c.w))


def _span_tip(span, room: float, lo: imgui.ImVec2, hi: imgui.ImVec2, name: str = "") -> None:
    """The range's hover, over the rect."""
    if imgui.is_window_hovered() and not imgui.is_any_item_active() and imgui.is_mouse_hovering_rect(lo, hi):
        said_ends = [f"{said(far)} {SPAN_WORDS.get(why, SPAN_DRIFT)}"
                     for far, why in ((span[0], span[2]), (span[1], span[3]))]
        ui.tooltip(name + SPAN_TIP.format(down=said_ends[0], up=said_ends[1])
                   + (SPAN_FINE if any(_fine(span, room)) else ""))


def span_bar(panel, k, pid: str, span, rect) -> None:
    """Param `pid`'s safe range `span` (`bar`) in `rect`, its ends in words under it."""
    x, y, w, _ = rect
    room = _room(panel._view(pid))
    bar(k.dl, x, y + POST_OUT, w, span, room)
    if span is not None:
        ends(k.dl, x, y + BAR_H + 2 * POST_OUT, w, span, room)
        _span_tip(span, room, imgui.ImVec2(x, y), imgui.ImVec2(x + w, y + span_h()))


def square(panel, k, pre: str, cell: dict, spans: dict, ranged: set, rect, left: float, under: float) -> dict:
    """Pair `cell` as one XY square in `rect`, with a knob an axis; where the pair has ranges, y's bar
    up its left edge and x's along its foot, in the `left` and `under` px kept clear for them,
    and each one's ends in words under those. Its knobs' item rects, by param id."""
    pids = [f"{pre}.{key}" for key in cell["keys"]]
    has = ranged.intersection(cell["keys"])

    def edges(x: float, y: float, side: float) -> None:
        if not has:
            return
        gap = EDGE_W - BAR_H - POST_OUT
        line = y + side + EDGE_W
        lx = x - left
        for i, (axis, key, pid) in enumerate(zip("xy", cell["keys"], pids, strict=True)):
            span, room = spans.get(key), _room(panel._view(pid))
            if axis == "x":
                lo = imgui.ImVec2(x, y + side + gap)
                bar(k.dl, lo.x, lo.y, side, span, room)
                hi = imgui.ImVec2(x + side, lo.y + BAR_H)
            else:
                lo = imgui.ImVec2(lx + POST_OUT, y)
                bar(k.dl, lo.x, lo.y, side, span, room, upright=True)
                hi = imgui.ImVec2(lo.x + BAR_H, y + side)
            if span is not None:
                ty = line + i * ui.FONT_MICRO
                ui_fields.text(k.dl, lx, ty, ui.FONT_MICRO, axis, "micro", ui.FONT_MICRO, ui.DIM)
                ends(k.dl, x, ty, side, span, room)
                _span_tip(span, room, lo, hi, f"{axis}, moved alone. ")
                _span_tip(span, room, imgui.ImVec2(lx, ty), imgui.ImVec2(x + side, ty + ui.FONT_MICRO),
                          f"{axis}, moved alone. ")
    return ui_fields.pad(panel, k, pids, cell["label"], rect, left=left, under=under, edges=edges)


def _hatch(dl, p: imgui.ImVec2, q: imgui.ImVec2) -> None:
    """Diagonal strokes over the box between corners `p` and `q`."""
    x0, x1, y0, y1 = min(p.x, q.x), max(p.x, q.x), min(p.y, q.y), max(p.y, q.y)
    h, col = y1 - y0, ui.u32(ui.FAINT)
    dl.push_clip_rect(imgui.ImVec2(x0, y0), imgui.ImVec2(x1, y1), True)
    x = math.floor((x0 - h) / HATCH) * HATCH
    while x < x1:
        dl.add_line(imgui.ImVec2(x, y1), imgui.ImVec2(x + h, y0), col, 1.0)
        x += HATCH
    dl.pop_clip_rect()


# ---------------------------------------------------------------- a picker's pictures

def _tiles(w: float) -> tuple[int, float, float]:
    """How many tiles a row `w` wide takes, a tile's width and its height with its name."""
    gap = ui_kit.mod("tokens").SPACE[2]
    n = max(2, int((w + gap) // (TILE_W + gap)))
    tw = (w - gap * (n - 1)) / n
    return n, tw, tw / TILE_ASPECT + ui_fields.head_h()


def _grid_h(count: int, w: float) -> float:
    n, _tw, th = _tiles(w)
    lines = -(-count // n)
    return lines * th + max(lines - 1, 0) * ui_kit.mod("tokens").SPACE[1]


def _rest_shown(panel, pid: str) -> bool:
    return pid in panel.__dict__.setdefault(REST, set())


def shelf_h(panel, pid: str, got: dict, w: float) -> float:
    """The height of `shelf` for picker `pid`, `w` wide."""
    T = ui_kit.mod("tokens")
    line = ui_fields.head_h()
    out = line + T.SPACE[1] + (_grid_h(len(got["in"]), w) if got["in"] else line)
    if got["rest"]:
        out += T.SPACE[2] + ui.FIELD_ROW_H
        if _rest_shown(panel, pid):
            out += T.SPACE[2] + _grid_h(len(got["rest"]), w)
    return out


def shelf(panel, k, pid: str, got: dict, rect) -> None:
    """Picker `pid`'s choices as pictures in `rect`: `got` (`fx.reading`'s ``picks``) says
    which are in the set the picture is of now, and the rest. A click on a tile picks it as
    the select does."""
    T = ui_kit.mod("tokens")
    x, y, w, _ = rect
    line = ui_fields.head_h()
    ui_fields.text(k.dl, x, y, line, ui.fit_micro(got["here"], w), "micro", ui.FONT_MICRO, ui.TEXT)
    y += line + T.SPACE[1]
    shown = list(got["in"])
    if got["in"]:
        y = _grid(panel, k, pid, got, got["in"], x, y, w)
    else:
        ui_fields.text(k.dl, x, y, line, ui.fit_micro(got["none"], w), "micro", ui.FONT_MICRO, ui.FAINT)
        y += line
    if got["rest"]:
        y += T.SPACE[2]
        rest = _rest_shown(panel, pid)
        words = REST_WORDS.format(n=len(got["rest"]))
        icon = "chevron_down" if rest else "chevron_right"
        st = ui_kit.mod("comp_button").ui_button(k, f"rest.{pid}", x, y, w, ui.FIELD_ROW_H, words,
                                                 variant="ghost", size=ui_fields.BUTTON_SIZE)
        c = ui.DIM
        ui_kit.mod("draw").icon(k.dl, icon, x + T.SPACE[1], y + (ui.FIELD_ROW_H - HEAD_ICON) / 2,
                                HEAD_ICON, (c.x, c.y, c.z, c.w))
        if st.clicked:
            panel.__dict__[REST] ^= {pid}
        y += ui.FIELD_ROW_H
        if rest:
            shown += got["rest"]
            _grid(panel, k, pid, got, got["rest"], x, y + T.SPACE[2], w)
    c = ui_client.of(panel)
    if c is not None:
        c.ask_pictures(PICK, [f"{got['pictures']}:{i}" for i in shown])


def _grid(panel, k, pid: str, got: dict, choices: list[int], x: float, y: float, w: float) -> float:
    """Tiles for `choices` from (x, y), and the y under them."""
    T = ui_kit.mod("tokens")
    n, tw, th = _tiles(w)
    for j, i in enumerate(choices):
        _tile(panel, k, pid, f"{got['pictures']}:{i}", i, x + (j % n) * (tw + T.SPACE[2]),
              y + (j // n) * (th + T.SPACE[1]), tw, th)
    return y + _grid_h(len(choices), w)


def _tile(panel, k, pid: str, picture: str, i: int, x: float, y: float, w: float, h: float) -> None:
    """Choice `i` of picker `pid`: its picture over its name, the whole a button; the one
    the picker reads now ringed, its name lit."""
    p, c = panel._view(pid), ui_client.of(panel)
    name = p.names[i] if i < len(p.names) else ""
    imgui.set_cursor_screen_pos(imgui.ImVec2(x, y))
    hit = imgui.invisible_button(f"##tile.{pid}.{i}", imgui.ImVec2(w, h))
    hot, now = imgui.is_item_hovered(), int(p.base or 0) == i
    if hot:
        ui.tooltip(name)
    panel._ctx_label(p)                 # a right-click opens the picker's menu
    a, b = imgui.ImVec2(x, y), imgui.ImVec2(x + w, y + w / TILE_ASPECT)
    k.dl.add_rect_filled(a, b, ui.u32(ui.CARD), ui.ROUND / 2)
    got = c.picture(PICK, picture) if c is not None else None
    if got is not None:
        k.dl.add_image_rounded(imgui.ImTextureRef(got["glo"]), a, b, imgui.ImVec2(*got["uv0"]),
                               imgui.ImVec2(*got["uv1"]), ui.u32(WHITE), ui.ROUND / 2)
    k.dl.add_rect(a, b, ui.u32(ui.RED if now else ui.TEXT if hot else ui.LINE), ui.ROUND / 2,
                  MARK_W if now or hot else 1.0)
    ui_fields.text(k.dl, x, y + w / TILE_ASPECT, ui_fields.head_h(), ui.fit_micro(name, w), "micro",
                   ui.FONT_MICRO, ui.TEXT if now or hot else ui.DIM)
    if hit and not now and not ui_fields._dim(panel):
        panel._choose(p, i)
