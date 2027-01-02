"""An effect's strip set out in sections by what a change can do to the
picture: what `ui_fx.strip` draws under the common rows for an effect whose Python
half sets sections out (`fx.sections`, read in `surface.effects.effect`).

- **A section** is a header — a chevron that folds it, its title and its risk
  as an icon and a word (`RISKS`: never a colour alone) — over its rows, a
  form of the kit's fields (`ui_fields.form`), a continuous param a knob. What is folded is the panel's
  own, by effect file, never saved.
- **A row** is its cells side by side: a param drawn as its kind asks, or a pair as one XY
  square with a knob an axis (`ui_fields.pad`), which is the param's own control.
- **A safe range** is a region of its knob's own ring (`region`, `ui_fields.Region`): solid where
  the picture is kept, dashed where it is not, a tick at a wall, the exact distances in the
  hover. The ring is the knob's travel, so the region stays put and the pointer moves
  through it; one too small to show there is a triangle, never a sliver. Each is one param
  moved alone: the two of a square are never drawn as an area.
- **A picker with pictures** (`shelf`) is its select, then a tile a choice: those in the
  set the picture is of now, under its name, and the rest behind a chip.
- **An idle param** — one the picture does not read as things stand — is
  dimmed, and stays live.

Functions over the Panel, like `ui_fx`: what is drawn is the client's read of
the effect, and every write is a control's own."""

from __future__ import annotations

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
STACK_W = 240.0             # px: a strip narrower than this has no room for two squares, or words beside two knobs
MARK_W = 2.0                # px: the ring round a tile that is lit
SPAN_TIP = "Keeps the picture: {down} down, {up} up, this one moved alone."
SPAN_WORDS = {WALL: "to a wall", END: "to the end of the knob"}
SPAN_DRIFT = "before the view leaves its detail"
SPAN_FINE = "\nThe triangle: too little to show on the ring or to turn to. Use the drive, or type a value."


TILE_W = 80.0               # px: a tile is at least this wide; as many as fit share the row
TILE_ASPECT = 16.0 / 9.0    # a tile's picture (`pickpics.CELL_W` × `CELL_H`)
WHITE = imgui.ImVec4(1.0, 1.0, 1.0, 1.0)        # a picture drawn as it is
TEXT_HINT = "a few words"   # in an empty text field
REST = "_fx_rest"           # the panel's attribute: the params whose other choices are shown
REST_WORDS = "{n} in other sets"


def draw(panel, pre: str, spec: dict, words: dict, veil) -> dict:
    """The sections of effect `spec` (`surface.effects.effect`), node `pre`, under the
    cursor; `words`: the label of a param by key, `veil(lo, hi)` dims what is drawn
    in a rect. Its controls' item rects, by param id."""
    rects: dict = {}
    folds = panel.__dict__.setdefault(FOLDS, {})
    # the effect's own words: under what they are about, a "live" section, else under the first
    speaks = next((s for s in spec["sections"] if s["risk"] == "live"), spec["sections"][0])
    for s in spec["sections"]:
        rows = [[c for c in row if all(panel._view_of(f"{pre}.{k}") is not None for k in _keys(c))]
                for row in s["rows"]]
        rows = [row for row in rows if row]
        if not rows:
            continue
        key = (spec["file"], s["title"])
        shut = folds.get(key, s["folded"])
        if head(pre, s, shut):
            folds[key] = shut = not shut
        if shut:
            continue
        if s is speaks and spec["reading"]["says"]:
            imgui.push_style_color(imgui.Col_.text, ui.FAINT)
            imgui.text_wrapped(spec["reading"]["says"])
            imgui.pop_style_color()
        _body(panel, pre, spec, rows, words, rects, veil)
    return rects


def head(pre: str, s: dict, shut: bool) -> bool:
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
    regions = {f"{pre}.{key}": region(panel, f"{pre}.{key}", span)
               for key, span in spec["reading"]["spans"].items()}
    idle = set(spec["reading"]["idle"])
    picks = spec["reading"]["picks"]
    squares: dict[str, dict] = {}       # a square's cell, by its key in the form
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
            cells = []
            for c in row:
                squares["/".join(c["keys"])] = c
                cells.append(("/".join(c["keys"]), lambda w: ui_fields.pad_h(w, 2)))
            form.append(cells)
            continue
        if upright and len(row) > 1:
            over.update(row)
        tall = max(_height(panel, f"{pre}.{key}", key in over) for key in row)
        form.append([(key, tall) for key in row])

    def cell(key: str, rect) -> None:
        x, y, w, h = rect
        if key in squares:
            c = squares[key]
            rects.update(ui_fields.pad(panel, k, [f"{pre}.{x}" for x in c["keys"]], c["label"], rect,
                                       regions=regions))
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
                ui_fields.knob_field(panel, k, pid, rect, word, regions.get(pid))
        elif kind is Kind.TRIGGER:
            ui_fields.button(panel, k, pid, rect, word)
        elif kind is Kind.TEXT:
            ui_fields.text_row(panel, k, pid, rect, word, TEXT_HINT)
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
        if key in idle:
            veil(imgui.ImVec2(x, y), imgui.ImVec2(x + w, y + h))

    with ui_kit.mod("uictx").chrome(k):
        ui_fields.form(panel, k, form, cell, gap_y=T.SPACE[2])


def is_switch(panel, pid: str) -> bool:
    p = panel._view(pid)
    return p.kind is Kind.TOGGLE or (p.kind is Kind.ENUM and list(p.names) == ["off", "on"])


def _height(panel, pid: str, over: bool) -> float:
    kind = panel._view(pid).kind
    if kind is Kind.CONTINUOUS:
        return ui_fields.knob_upright_h() if over else ui_fields.knob_field_h()
    if kind is Kind.TEXT:
        return ui_fields.text_row_h()
    return ui.FIELD_ROW_H if is_switch(panel, pid) or kind is Kind.TRIGGER else ui_fields.labelled_h(panel, pid)


# ---------------------------------------------------------------- a safe range

def said(far: float) -> str:
    """A distance in two figures, "0.064", "2.5e-8"."""
    return "0" if far <= 0.0 else f"{far:.2g}".replace("e-0", "e-")


def region(panel, pid: str, span) -> ui_fields.Region | None:
    """Param `pid`'s safe range `span` ([its low end, its high, what stops it at each]) as a part of its
    knob's throw; None for none."""
    if span is None:
        return None
    p = panel._view(pid)
    lo, hi, why_lo, why_hi = span
    base = float(p.base)
    ends = [f"{said(far)} {SPAN_WORDS.get(why, SPAN_DRIFT)}" for far, why in ((base - lo, why_lo), (hi - base, why_hi))]
    a, b = p._norm_of(lo), p._norm_of(hi)
    return ui_fields.Region(a, b, why_lo == WALL, why_hi == WALL, SPAN_TIP.format(down=ends[0], up=ends[1])
                            + (SPAN_FINE if b - a < ui_fields.REGION_MIN else ""))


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
