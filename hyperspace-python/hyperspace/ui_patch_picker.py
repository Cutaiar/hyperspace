"""The patch picker: GRAPH's **spawn** as a dialog of pictures, in place of
the nested spawn ▸ submenu.

The canvas menu's **spawn…** opens this dialog over the canvas: a search
box, a row of chips for the groups patches fall in, and a layout switch. Each patch is
drawn as its own wiring: its nodes where it lays them out, a box each,
tinted by what the node is (an effect by its file), its wires between them,
a dot at the left edge for each picture it takes in and at the right for
each it gives out, all on a ground of the patch's own hue. The picture is
what is read first.

**Groups are by what a patch takes in and gives out** (`group_of`): its
ports' types as nouns, "picture → picture" for an effect, "— → control" for
a patch that only makes control signals, "control → picture" for one a
signal drives. The dialog lists a group under its own heading, the chip
row filters to one, and the groups run in a fixed order (`group_rank`):
what splices onto a cable first.

Two layouts, one state (`s["layout"]`):

- **gallery**: 16:9 tiles, the name over the foot of the picture on a
  shade. The tile under the pointer is ringed and shows its boundary as
  chips along its top.
- **list**: a row a patch, its diagram at the left, its name large, its
  boundary as coloured chips (in, out, wants), and a reveal arrow that
  opens its note in place.

A note is never drawn unasked: it is the hover's tooltip, and in the list
behind the row's reveal arrow. The foot says only the hovered patch's name
and group. A click spawns the patch exactly as the menu's row
did (`ui_graph` hands the action in: the point the menu opened, in hand
when that was the add menu's). Enter takes the first tile the search
leaves; Esc or a click outside closes it.

Opened from a picture cable's **insert ▸ patches…** it lists only the patches
that splice (one picture in, one out) and a click puts the patch on that cable.

It is an ImGui popup, so the canvas under it is swallowed by GRAPH's own
guard (`ui_graph._menu_up`).

View state only: what is open, the search, the group and the layout live in
the page's state (`st[KEY]`), never in a file, never an undo step.
"""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable

from imgui_bundle import imgui

from . import ui, ui_client, ui_patch_browser
from .dkit.tokens import DARK, RADII, SPACE, rgba

KEY = "graph.patch_picker"         # the popup's id, and the page state's key
SEARCH = "spawn.search"            # the search box's id (after ##)
TILE = "spawn.pick.{}"             # a tile's id, by the patch's slug
GROUP = "spawn.group.{}"           # a group chip's id
LAYOUT = "spawn.layout.{}"         # a layout chip's id
MENU_LABEL = "spawn…"              # the menu row that opens it
INSERT_LABEL = "patches…"          # a cable's insert ▸ row that opens it on that cable
SEARCH_HINT = "search patches"
ALL = "all"
LAYOUTS = ("gallery", "list")
FOOT_SPLICE = "Hover a patch to read it · click to put it on the cable · Esc closes"
FOOT_IDLE = "Hover a patch to read it · click to spawn · Enter takes the first · Esc closes"
NO_MATCH = "No patch matches"

TILE_W = 232.0                     # a gallery tile: the picture, 16:9
TILE_H = TILE_W * 9 / 16
ROW_PIC_W = 128.0                  # a list row's picture
ROW_H = ROW_PIC_W * 9 / 16 + 2 * SPACE[2]
REVEAL_W = 28.0                    # a list row's reveal arrow's hit width
GAP = SPACE[3]
PAD = SPACE[5]
EDGE = SPACE[10]
SEARCH_H = SPACE[10]
FOOT_H = SPACE[12]
MIN_H = 6 * SPACE[10]
MAX_COLS = 5
ROW_W = 420.0                      # a list row's width: the list runs in as many columns as fit
ROW_COLS = 3
TITLE_PX = 18.0                    # a name's face
BODY_PX = 15.0                     # a note's and the foot's
CHIP_PX = 13.0                     # the boundary chips
ROUND = RADII["lg"]
OUTLINE, OUTLINE_LIT = 1.0, 2.5
SHADE = 0.78                       # the name's shade, at its darkest

GROUND = rgba("popover", theme=DARK)
CARD = rgba("muted", theme=DARK)
BORDER = rgba("border", theme=DARK)
LIT = rgba("primary", theme=DARK)

# the boundary's chips, by what they are: (fill, text)
IN_CHIP = ((0.16, 0.42, 0.36, 0.95), (0.80, 1.00, 0.93, 1.0))
OUT_CHIP = ((0.20, 0.34, 0.60, 0.95), (0.85, 0.92, 1.00, 1.0))
WANT_CHIP = ((0.46, 0.34, 0.12, 0.95), (1.00, 0.92, 0.75, 1.0))


# ---------------------------------------------------------------- state

def open_picker(st: dict, at=None, cable: str | None = None) -> None:
    """Ask for the picker next frame: patches spawn where the menu opened
    (`at`, whatever the menu was given), or, with `cable` (a picture cable's
    id), are spliced into it, and only those that can be are listed. The search starts empty; the layout
    is the last open's."""
    was = st.get(KEY) or {}
    st[KEY] = {"open": True, "at": at, "cable": cable, "query": "", "hover": None, "focus": True,
               "layout": was.get("layout", LAYOUTS[0]), "group": ALL}
    st["patch_picker_layout"] = st[KEY]["layout"]


def state(st: dict) -> dict | None:
    """The picker's state while it is asked for or open, else None."""
    return st.get(KEY)


def row_columns(width: float) -> int:
    """How many list rows fit across `width` px of body (1 … ROW_COLS)."""
    return max(1, min(ROW_COLS, int((width + GAP) // (ROW_W + GAP))))


def columns(width: float) -> int:
    """How many gallery tiles fit across `width` px of body (1 … MAX_COLS)."""
    return max(1, min(MAX_COLS, int((width + GAP) // (TILE_W + GAP))))


def kinds_of(row: dict) -> list[str]:
    """The node kinds a patch is made of, once each, in its layout's order."""
    return list(dict.fromkeys(n["kind"] for n in row["sketch"]["nodes"]))


def leaf_of(row: dict) -> str:
    """The name a tile shows: the patch's own title, else its listed name."""
    return row["title"] or row["name"]


def hue_of(name: str) -> float:
    """A hue 0–1 from `name`, the same each run."""
    return hashlib.blake2b(name.encode(), digest_size=2).digest()[0] / 255.0


NOUNS = {"image": "picture", "mask": "mask", "geometry": "geometry", "field": "field",
         "stack": "stack", "camera": "camera", "value": "control", "trigger": "trigger"}
NOTHING = "—"
STANDALONE = "stands alone"


def _types(row: dict, side: str) -> list[str]:
    """The nouns of the types of a patch's ports that take in (`side`
    "to") or give out ("from"), once each, in the order the ports came."""
    return list(dict.fromkeys(NOUNS.get(p.get("type"), str(p.get("type")))
                              for p in row["ports"] if isinstance(p.get(side), str)))


def group_of(row: dict) -> str:
    """What a patch takes in and gives out, as words: ``picture → picture``,
    ``— → control``, ``control + picture → picture``; "stands alone" with
    no ports."""
    ins, outs = _types(row, "to"), _types(row, "from")
    if not ins and not outs:
        return STANDALONE
    return f"{' + '.join(ins) or NOTHING} → {' + '.join(outs) or NOTHING}"


def group_rank(group: str) -> tuple[int, str]:
    """Where a group sorts: picture → picture first (it splices onto a
    cable), then what makes pictures, then what makes control signals, then
    the rest alphabetically; stands alone last."""
    if group == STANDALONE:
        return (9, group)
    ins, _, outs = group.partition(" → ")
    if ins == "picture" and outs == "picture":
        return (0, group)
    if outs.endswith(("picture", "geometry")):
        return (1, group)
    if "control" in outs or "trigger" in outs:
        return (2, group)
    return (3, group)


def groups_of(rows: list[dict]) -> list[str]:
    """The groups the rows fall in, in `group_rank` order."""
    return sorted({group_of(r) for r in rows}, key=group_rank)


def answering(rows: list[dict], query: str, group: str) -> list[dict]:
    """The rows in `group` ("all": every one) that answer `query`, best
    first; with no query, grouped in `group_rank` order and each group in the
    listing's order. A row answers by its name, its note, the node kinds it
    is made of and its group."""
    mine = [r for r in rows if group == ALL or group_of(r) == group]
    q = query.strip()
    if not q:
        return sorted(mine, key=lambda r: group_rank(group_of(r)))
    scored = [(max(ui_patch_browser.match(r["name"], q),
                   0.5 * ui_patch_browser.match(r["note"], q) if r["note"] else 0.0,
                   0.7 * ui_patch_browser.match(" ".join(kinds_of(r)), q),
                   0.6 * ui_patch_browser.match(group_of(r), q)), r)
              for r in mine]
    scored = [x for x in scored if x[0] > 0.0]
    scored.sort(key=lambda x: -x[0])
    return [r for _, r in scored]


def chips_of(row: dict) -> list[tuple[str, tuple]]:
    """A patch's boundary as chips, ``("picture in", IN_CHIP)`` …: the words
    of its listing (`graphview.patch_words`) split at their middle dots."""
    out: list[tuple[str, tuple]] = []
    for part in row["words"].split(" · "):
        head, _, rest = part.partition(": ")
        if head == "in":
            out.append((f"{rest} in", IN_CHIP))
        elif head == "out":
            out.append((f"{rest} out", OUT_CHIP))
        elif head == "wants":
            out.extend((w.strip(), WANT_CHIP) for w in rest.split(", ") if w.strip())
    return out


# ---------------------------------------------------------------- drawing

def draw(st: dict, panel, rows: list[dict], on_pick: Callable[[str], object],
         now: float | None = None) -> str | None:
    """The picker this frame, if asked for (`ui_effect_picker.draw`'s shape):
    opened on the first frame, drawn while open, its state dropped once
    closed. `on_pick(slug)` spawns. Returns the slug picked this frame."""
    s = state(st)
    client = ui_client.of(panel)
    if s is None or client is None:
        return None
    if s.pop("open", False):
        imgui.open_popup(KEY)
    if not imgui.is_popup_open(KEY):
        st.pop(KEY, None)
        return None
    now = time.monotonic() if now is None else now
    vp = imgui.get_main_viewport()
    if s["layout"] == "list":
        cols = row_columns(vp.work_size.x - 2 * EDGE - 2 * PAD)
        w = cols * ROW_W + (cols - 1) * GAP + 2 * PAD + imgui.get_style().scrollbar_size
    else:
        cols = columns(vp.work_size.x - 2 * EDGE - 2 * PAD)
        w = cols * TILE_W + (cols - 1) * GAP + 2 * PAD + imgui.get_style().scrollbar_size
    h = max(MIN_H, vp.work_size.y - 2 * EDGE)
    imgui.set_next_window_pos(imgui.ImVec2(vp.work_pos.x + (vp.work_size.x - w) / 2,
                                           vp.work_pos.y + EDGE))
    imgui.set_next_window_size(imgui.ImVec2(w, h))
    imgui.push_style_color(imgui.Col_.popup_bg, imgui.ImVec4(*GROUND))
    imgui.push_style_color(imgui.Col_.border, imgui.ImVec4(*BORDER))
    imgui.push_style_var(imgui.StyleVar_.window_rounding, ROUND)
    imgui.push_style_var(imgui.StyleVar_.window_padding, imgui.ImVec2(PAD, PAD))
    picked = None
    flags = (imgui.WindowFlags_.no_move | imgui.WindowFlags_.no_saved_settings
             | imgui.WindowFlags_.no_scrollbar)
    if imgui.begin_popup(KEY, flags):
        s["up"] = True
        picked = _body(s, panel, client, rows, h)
        if picked is None and imgui.is_key_pressed(imgui.Key.escape):
            imgui.close_current_popup()
        imgui.end_popup()
    imgui.pop_style_var(2)
    imgui.pop_style_color(2)
    if picked is not None:
        on_pick(picked)
    return picked


def _body(s: dict, panel, client, rows: list[dict], h: float) -> str | None:
    """The search and switches, the kind chips, the tiles, the foot."""
    picked = None
    imgui.push_style_var(imgui.StyleVar_.frame_padding,
                         imgui.ImVec2(SPACE[3], (SEARCH_H - imgui.get_font_size()) / 2))
    imgui.push_style_var(imgui.StyleVar_.frame_rounding, RADII["md"])
    switch_w = sum(imgui.calc_text_size(x).x + 2 * SPACE[3] for x in LAYOUTS) + 2 * GAP
    imgui.set_next_item_width(imgui.get_content_region_avail().x - switch_w)
    if s.pop("focus", False):
        imgui.set_keyboard_focus_here()
    _, s["query"] = imgui.input_text_with_hint(f"##{SEARCH}", SEARCH_HINT, s["query"])
    imgui.pop_style_var(2)
    for k in LAYOUTS:
        imgui.same_line(0, SPACE[1] if k != LAYOUTS[0] else GAP)
        if ui.chip(f"{k}##{LAYOUT.format(k)}") or False:
            s["layout"] = k
        if s["layout"] == k:
            dl = imgui.get_window_draw_list()
            dl.add_rect(imgui.get_item_rect_min(), imgui.get_item_rect_max(),
                        ui.u32(imgui.ImVec4(*LIT)), RADII["md"], 2.0)
    groups = groups_of(rows)
    if len(groups) > 1:
        imgui.dummy(imgui.ImVec2(0, SPACE[1]))
        for i, f in enumerate((ALL, *groups)):
            if i:
                imgui.same_line(0, SPACE[1])
            if ui.chip(f"{f}##{GROUP.format(f)}"):
                s["group"] = f
            if s["group"] == f:
                imgui.get_window_draw_list().add_rect(
                    imgui.get_item_rect_min(), imgui.get_item_rect_max(),
                    ui.u32(imgui.ImVec4(*LIT)), RADII["md"], 2.0)
    shown = answering(rows, s["query"], s["group"])
    enter = imgui.is_key_pressed(imgui.Key.enter) or imgui.is_key_pressed(imgui.Key.keypad_enter)
    if enter and shown:
        imgui.close_current_popup()
        return shown[0]["slug"]
    imgui.dummy(imgui.ImVec2(0, SPACE[1]))
    body_h = h - 2 * PAD - imgui.get_cursor_pos_y() + PAD - FOOT_H - imgui.get_style().item_spacing.y
    hover = None
    if imgui.begin_child("##spawn.tiles", imgui.ImVec2(0, max(body_h, TILE_H))):
        if not shown:
            imgui.push_font(ui._FONTS["ui"], BODY_PX)
            imgui.text_colored(ui.FAINT, NO_MATCH)
            imgui.pop_font()
        gallery = s["layout"] != "list"
        avail = imgui.get_content_region_avail().x
        cols = columns(avail) if gallery else row_columns(avail)
        row_w = (avail - (cols - 1) * GAP) / cols
        at, last = 0, None
        for row in shown:
            g = group_of(row)
            if not s["query"].strip() and g != last:      # (a search is ranked, not grouped)
                if last is not None:
                    imgui.dummy(imgui.ImVec2(0, SPACE[2]))
                _heading(g, sum(1 for r in shown if group_of(r) == g))
                last, at = g, 0
            if at % cols:
                imgui.same_line(0, GAP)
            got, over = _tile(row) if gallery else _row(row, row_w, s.setdefault("revealed", set()))
            at += 1
            if over:
                hover = row["slug"]
            if got:
                picked = row["slug"]
    imgui.end_child()
    s["hover"] = hover
    _foot(shown, hover, s.get("cable"))
    if picked is not None:
        imgui.close_current_popup()
    return picked


def _heading(group: str, count: int) -> None:
    """A group's heading: its words large, how many under it dim."""
    imgui.push_font(ui._FONTS["ui"], TITLE_PX)
    imgui.text_colored(ui.TEXT, group)
    imgui.pop_font()
    imgui.same_line(0, SPACE[2])
    imgui.text_colored(ui.FAINT, str(count))


def _diagram(dl, row: dict, a, b) -> None:
    """The patch drawn as its wiring in a→b (the module docstring)."""
    hue = hue_of(row["name"])
    r, g, bl = _hsv(hue, 0.50, 0.34)
    r2, g2, b2 = _hsv((hue + 0.10) % 1.0, 0.60, 0.15)
    top, bot = ui.u32(imgui.ImVec4(r, g, bl, 1)), ui.u32(imgui.ImVec4(r2, g2, b2, 1))
    dl.add_rect_filled_multi_color(a, b, top, top, bot, bot)
    sk = row["sketch"]
    nodes = sk["nodes"]
    if not nodes:
        return
    w, h = b.x - a.x, b.y - a.y
    mx, my = 0.14 * w, 0.20 * h
    xs, ys = [n["x"] for n in nodes], [n["y"] for n in nodes]
    x0, y0 = min(xs), min(ys)
    sx = max(max(xs) - x0, 1.0)
    sy = max(max(ys) - y0, 1.0)
    k = min((w - 2 * mx) / sx, (h - 2 * my) / sy)           # one scale: the layout's shape is kept
    ox = a.x + (w - sx * k) / 2
    oy = a.y + (h - sy * k) / 2
    bw, bh = 0.17 * w, 0.17 * h
    at = {n["id"]: (ox + (n["x"] - x0) * k, oy + (n["y"] - y0) * k) for n in nodes}
    line = ui.u32(imgui.ImVec4(1, 1, 1, 0.55))
    for src, dst in sk["wires"]:
        (sx_, sy_), (dx, dy) = at[src], at[dst]
        p0, p3 = imgui.ImVec2(sx_ + bw / 2, sy_), imgui.ImVec2(dx - bw / 2, dy)
        pull = max(abs(p3.x - p0.x) * 0.5, 14.0)
        dl.add_bezier_cubic(p0, imgui.ImVec2(p0.x + pull, p0.y), imgui.ImVec2(p3.x - pull, p3.y),
                            p3, line, 1.6)
    for n in nodes:
        cx, cy = at[n["id"]]
        fr, fg, fb = _hsv(hue_of(n["kind"]), 0.55, 0.95)
        lo, hi = imgui.ImVec2(cx - bw / 2, cy - bh / 2), imgui.ImVec2(cx + bw / 2, cy + bh / 2)
        dl.add_rect_filled(lo, hi, ui.u32(imgui.ImVec4(fr, fg, fb, 0.95)), 4.0)
        dl.add_rect(lo, hi, ui.u32(imgui.ImVec4(0, 0, 0, 0.45)), 4.0, 1.0)
    ins = [p for p in row["ports"] if p.get("to") is not None]
    outs = [p for p in row["ports"] if p.get("from") is not None]
    cy = (a.y + b.y) / 2
    for ports, x in ((ins, a.x + 12), (outs, b.x - 12)):
        for i in range(len(ports)):
            y = cy + (i - (len(ports) - 1) / 2) * 12
            dl.add_circle_filled(imgui.ImVec2(x, y), 4.5, ui.u32(imgui.ImVec4(1, 1, 1, 0.9)))


def _hsv(h: float, s: float, v: float) -> tuple[float, float, float]:
    import colorsys
    return colorsys.hsv_to_rgb(h, s, v)


def _tile(row: dict) -> tuple[bool, bool]:
    """A gallery tile: the picture, the name over its foot on a shade, the
    under the pointer, ringed, the boundary
    as chips along its top. (clicked, hovered)."""
    clicked = imgui.invisible_button(f"##{TILE.format(row['slug'])}",
                                     imgui.ImVec2(TILE_W, TILE_H))
    over = imgui.is_item_hovered()
    a, b = imgui.get_item_rect_min(), imgui.get_item_rect_max()
    dl = imgui.get_window_draw_list()
    _diagram(dl, row, a, b)
    shade_h = 54.0
    clear = ui.u32(imgui.ImVec4(0, 0, 0, 0))
    dark = ui.u32(imgui.ImVec4(0, 0, 0, SHADE))
    dl.add_rect_filled_multi_color(imgui.ImVec2(a.x, b.y - shade_h), b, clear, clear, dark, dark)
    imgui.push_font(ui._FONTS["ui"], TITLE_PX)
    dl.add_text(imgui.ImVec2(a.x + SPACE[3], b.y - SPACE[3] - imgui.get_text_line_height()),
                ui.u32(ui.TEXT), ui.fit_text(leaf_of(row), TILE_W - 2 * SPACE[3]))
    imgui.pop_font()
    if over:
        x = a.x + SPACE[2]
        y = a.y + SPACE[2]
        for text, (fill, ink) in chips_of(row)[:6]:
            w = _pill(dl, text, x, y, fill, ink)
            x += w + SPACE[1]
            if x > b.x - 60:
                x, y = a.x + SPACE[2], y + 22.0
        imgui.set_mouse_cursor(imgui.MouseCursor_.hand)
        if row["note"]:
            ui.tooltip(row["note"])
    ring = imgui.ImVec4(*(LIT if over else BORDER))
    dl.add_rect(a, b, ui.u32(ring), RADII["md"], OUTLINE_LIT if over else OUTLINE)
    return clicked, over


def _row(row: dict, w: float, shown: set) -> tuple[bool, bool]:
    """A list row: the diagram at the left, the name large, the boundary as
    chips under it, and at the right a reveal arrow: its note is behind the
    arrow (opened in place) and the row's hover, never drawn unasked.
    (clicked, hovered)."""
    slug = row["slug"]
    open_ = slug in shown
    lines: list[str] = []
    if open_ and row["note"]:
        imgui.push_font(ui._FONTS["ui"], BODY_PX)
        lines = _wrap(row["note"], w - ROW_PIC_W - 2 * SPACE[4] - REVEAL_W)
        imgui.pop_font()
    h = ROW_H + (len(lines) * (BODY_PX + 3) + SPACE[2] if lines else 0.0)
    clicked = imgui.invisible_button(f"##{TILE.format(slug)}", imgui.ImVec2(w, h))
    over = imgui.is_item_hovered()
    a, b = imgui.get_item_rect_min(), imgui.get_item_rect_max()
    dl = imgui.get_window_draw_list()
    dl.add_rect_filled(a, b, ui.u32(imgui.ImVec4(*(BORDER if over else CARD))), RADII["md"])
    p0 = imgui.ImVec2(a.x + SPACE[2], a.y + SPACE[2])
    p1 = imgui.ImVec2(p0.x + ROW_PIC_W, p0.y + ROW_PIC_W * 9 / 16)
    _diagram(dl, row, p0, p1)
    x = p1.x + SPACE[4]
    imgui.push_font(ui._FONTS["ui"], TITLE_PX + 3)
    dl.add_text(imgui.ImVec2(x, p0.y), ui.u32(ui.TEXT), leaf_of(row))
    imgui.pop_font()
    cx, cy = x, p1.y - 22.0
    for text, (fill, ink) in chips_of(row):
        cw = _pill(dl, text, cx, cy, fill, ink, measure_only=True)
        if cx + cw > b.x - REVEAL_W - SPACE[3]:
            break
        _pill(dl, text, cx, cy, fill, ink)
        cx += cw + SPACE[1]
    if lines:
        imgui.push_font(ui._FONTS["ui"], BODY_PX)
        for i, line in enumerate(lines):
            dl.add_text(imgui.ImVec2(x, p1.y + SPACE[2] + i * (BODY_PX + 3)), ui.u32(ui.DIM), line)
        imgui.pop_font()
    if row["note"]:                      # the reveal arrow, right of the row
        lo = imgui.ImVec2(b.x - REVEAL_W, a.y)
        hot = imgui.is_mouse_hovering_rect(lo, imgui.ImVec2(b.x, a.y + ROW_H))
        mid = imgui.ImVec2(b.x - REVEAL_W / 2, a.y + ROW_H / 2)
        ink = ui.u32(ui.TEXT if hot else ui.FAINT)
        if open_:
            dl.add_triangle_filled(imgui.ImVec2(mid.x - 5, mid.y - 3), imgui.ImVec2(mid.x + 5, mid.y - 3),
                                   imgui.ImVec2(mid.x, mid.y + 4), ink)
        else:
            dl.add_triangle_filled(imgui.ImVec2(mid.x - 3, mid.y - 5), imgui.ImVec2(mid.x - 3, mid.y + 5),
                                   imgui.ImVec2(mid.x + 4, mid.y), ink)
        if hot and clicked:
            shown.symmetric_difference_update({slug})
            clicked = False
        elif over and not hot and not open_:
            ui.tooltip(row["note"])
    if over:
        imgui.set_mouse_cursor(imgui.MouseCursor_.hand)
        dl.add_rect(a, b, ui.u32(imgui.ImVec4(*LIT)), RADII["md"], OUTLINE_LIT)
    return clicked, over


def _wrap(text: str, width: float) -> list[str]:
    """`text` broken into lines no wider than `width` px in the current face."""
    lines, cur = [], ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if cur and imgui.calc_text_size(trial).x > width:
            lines.append(cur)
            cur = word
        else:
            cur = trial
    if cur:
        lines.append(cur)
    return lines


def _pill(dl, text: str, x: float, y: float, fill, ink, measure_only: bool = False) -> float:
    """A small rounded label at x, y; returns its width."""
    imgui.push_font(ui._FONTS["ui"], CHIP_PX)
    sz = imgui.calc_text_size(text)
    w = sz.x + 2 * SPACE[2]
    if not measure_only:
        dl.add_rect_filled(imgui.ImVec2(x, y), imgui.ImVec2(x + w, y + sz.y + SPACE[1]),
                           ui.u32(imgui.ImVec4(*fill)), (sz.y + SPACE[1]) / 2)
        dl.add_text(imgui.ImVec2(x + SPACE[2], y + SPACE[0.5]), ui.u32(imgui.ImVec4(*ink)), text)
    imgui.pop_font()
    return w


def _foot(shown: list[dict], hover: str | None, cable: str | None = None) -> None:
    """The foot: the hovered patch's name and group in a line, else what to
    do. Its note is the hover's tooltip, not drawn here."""
    row = next((x for x in shown if x["slug"] == hover), None) if hover else None
    imgui.push_font(ui._FONTS["ui"], BODY_PX)
    if row is not None:
        imgui.text_colored(ui.TEXT, leaf_of(row))
        imgui.same_line()
        imgui.text_colored(ui.DIM, group_of(row))
    else:
        imgui.text_colored(ui.FAINT, FOOT_SPLICE if cable else FOOT_IDLE)
    imgui.pop_font()
