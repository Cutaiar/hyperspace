"""An effect's strip set out in sections by what a change can do to the
picture: what `ui_fx.strip` draws under the common rows for an effect whose Python
half sets sections out (`fx.sections`, read in `surface.effects.effect`).

- **A section** is a header — a chevron that folds it, its title and its risk
  as an icon and a word (`RISKS`: never a colour alone) — over its rows, a
  form of the kit's fields (`ui_fields.form`), a continuous param a knob. What is folded is the panel's
  own, by effect file, never saved.
- **A row** is the params it names side by side, each drawn as its kind asks; a
  row of an effect's pad's keys is the pad.
- **A safe range** (`span_bar`) is drawn under each knob the half gives one
  for: how far the param can go down and up from where it is with the picture kept.
  It is a scale of distance from the value, a decade a step and the value in the
  middle, so a range of 1e-9 and one of 1 both read: bright as far as is safe, hatched past it,
  with a post at a wall. Its ends are said under it, a triangle by one that is
  under `FINE_PX` of the knob's throw: too near to stop at by a drag.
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
WALL, END = "wall", "end"   # what stops a range (`fx.reading`); anything else is a drift
BAR_H = 8.0                 # px: a safe range's bar
BAR_NEAR = 1e-14            # the distance at the bar's middle; its ends are the param's whole range
STACK_W = 240.0             # px: a strip narrower than this has no room for words beside two knobs, or a range beside a drive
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
        rows = [[k for k in row if panel._view_of(f"{pre}.{k}") is not None] for row in s["rows"]]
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


def _body(panel, pre: str, spec: dict, rows: list[list[str]], words: dict, rects: dict,
          veil) -> None:
    """A section's `rows` as one form."""
    k = ui_kit.begin(panel)
    T = ui_kit.mod("tokens")
    pads = {tuple(p["keys"]): p["label"] for p in spec["pads"]}
    spans, idle = spec["reading"]["spans"], set(spec["reading"]["idle"])
    ranged = set(spec["reading"]["terms"])
    picks = spec["reading"]["picks"]
    over: set[str] = set()              # the keys whose words are over and under their knobs
    if imgui.get_content_region_avail().x < STACK_W:        # a term over its drive
        rows = [part for row in rows for part in
                ([[key] for key in row] if ranged.intersection(row) else [row])]
    form = []
    upright = imgui.get_content_region_avail().x < STACK_W
    for row in rows:
        if len(row) == 1 and row[0] in picks:
            pid = f"{pre}.{row[0]}"
            got = picks[row[0]]
            form.append([(row[0], lambda w, pid=pid, got=got: ui_fields.labelled_h(panel, pid)
                          + T.SPACE[2] + shelf_h(panel, pid, got, w))])
            continue
        if tuple(row) in pads:
            form.append([ui_fields.pad_cell([f"{pre}.{key}" for key in row], pads[tuple(row)])])
            continue
        if upright and len(row) > 1:
            over.update(row)
        tall = max(_height(panel, f"{pre}.{key}", key in ranged, key in over) for key in row)
        form.append([(key, tall) for key in row])

    def cell(key: str, rect) -> None:
        x, y, w, h = rect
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


def span_bar(panel, k, pid: str, span, rect) -> None:
    """Param `pid`'s safe range `span` ([down, up, what stops it down, … up]; None: not
    worked out, or none) in `rect`."""
    x, y, w, _ = rect
    p = panel._view(pid)
    dl = k.dl
    top, mid = y + POST_OUT, x + w / 2
    lo, hi = imgui.ImVec2(x, top), imgui.ImVec2(x + w, top + BAR_H)
    dl.add_rect_filled(lo, hi, ui.u32(ui.PAD_BG))
    room = float(p.hi) - float(p.lo)
    if span is not None:
        ink = ui.u32(ui.FAINT)
        for side, far, why in ((-1, span[0], span[2]), (1, span[1], span[3])):
            edge = mid + side * w / 2 * (1.0 if why == END else span_at(far, room))
            a, b = sorted((mid, edge))
            dl.add_rect_filled(imgui.ImVec2(a, top), imgui.ImVec2(b, top + BAR_H), ui.u32(ui.SOFT))
            a, b = sorted((edge, mid + side * w / 2))
            if b - a > 1.0:
                _hatch(dl, a, b, top, ink)
            if why == WALL:
                dl.add_line(imgui.ImVec2(edge, y), imgui.ImVec2(edge, top + BAR_H + POST_OUT),
                            ui.u32(ui.CAUTION), MARK_W)
    dl.add_rect(lo, hi, ui.u32(ui.LINE))
    dl.add_line(imgui.ImVec2(mid, y), imgui.ImVec2(mid, top + BAR_H + POST_OUT), ui.u32(ui.RED), MARK_W)
    if span is None:
        return
    ty = top + BAR_H + POST_OUT
    fine = [why != END and far < FINE_PX * room / ui.KNOB_THROW
            for far, why in ((span[0], span[2]), (span[1], span[3]))]
    down, up = f"−{said(span[0])}", f"+{said(span[1])}"
    down_w, up_w = ui._micro_width(down), ui._micro_width(up)
    step, c = ui_kit.mod("tokens").SPACE[1], ui.CAUTION
    ui_fields.text(dl, x, ty, ui.FONT_MICRO, down, "micro", ui.FONT_MICRO, ui.DIM)
    ui_fields.text(dl, x + w - up_w, ty, ui.FONT_MICRO, up, "micro", ui.FONT_MICRO, ui.DIM)
    if down_w + up_w + sum(fine) * (step + ui.FONT_MICRO) + step > w:       # no room for one each
        fine_at = ((any(fine) and down_w + up_w + ui.FONT_MICRO + step < w,
                    x + (w + down_w - up_w - ui.FONT_MICRO) / 2),)
    else:
        fine_at = ((fine[0], x + down_w + step), (fine[1], x + w - up_w - step - ui.FONT_MICRO))
    for shown, ix in fine_at:
        if shown:
            ui_kit.mod("draw").icon(dl, "triangle_alert", ix, ty, ui.FONT_MICRO, (c.x, c.y, c.z, c.w))
    if imgui.is_window_hovered() and not imgui.is_any_item_active() and imgui.is_mouse_hovering_rect(lo, imgui.ImVec2(x + w, y + span_h())):
        ends = [f"{said(far)} {SPAN_WORDS.get(why, SPAN_DRIFT)}"
                for far, why in ((span[0], span[2]), (span[1], span[3]))]
        ui.tooltip(SPAN_TIP.format(down=ends[0], up=ends[1]) + (SPAN_FINE if any(fine) else ""))


def _hatch(dl, x0: float, x1: float, top: float, col: int) -> None:
    """Diagonal strokes over the bar from `x0` to `x1`."""
    dl.push_clip_rect(imgui.ImVec2(x0, top), imgui.ImVec2(x1, top + BAR_H), True)
    x = math.floor(x0 / HATCH) * HATCH - BAR_H
    while x < x1:
        dl.add_line(imgui.ImVec2(x, top + BAR_H), imgui.ImVec2(x + BAR_H, top), col, 1.0)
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
