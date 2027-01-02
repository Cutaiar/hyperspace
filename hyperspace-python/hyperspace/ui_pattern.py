"""A faces pattern node's panel: everything the pattern is, in the side
pane while it is selected on the canvas (`ui_graph._node_side`, under its
name line). Every pattern node has its own: each function takes the node's
id (`pattern.2`) and reads its params, `<id>.<key>` (the sections hold the
keys).

Top to bottom (`SECTIONS`):

- **pattern**: its mix, the group's preset strip in the header, the clock
  row (`ui_clock`, whose speed knob is the SPEED input,
  `pattern.<n>.mod.3`, with its driver link under it), then every mode as a chip with a small live swatch, the one
  on show lit, four to a row; ‹ and › step through them, at the end of
  the line under the chips that names the mode on show. A swatch is the renderer's
  (`Renderer.want_swatches`): what face 0 shows of that mode on the
  inputs as they are now, one mode redrawn a frame, so the strip is also
  a preview of the current inputs on every pattern. A chip's hover is its
  mode's one line (`patterns.MODES[k].about`); a click sets its `mode`
  — one undo step, like any choice; a right-click is the
  param's menu (learn a knob to step the patterns). Under the chips: the
  mode on show, its line, and the GLSL error while patterns.glsl does not
  compile (the last good version keeps drawing); while the faces of the
  shapes it is wired into are off a line says the pattern shows on
  nothing, with a chip that switches them on.
- **inputs**: the pattern inputs (`pattern.<n>.mod.0–7` but SPEED), two
  lines each. The first is the convention's name, what the input does *in this
  mode* (`patterns.effect`) and, at its right end, what drives it. The
  second is the slider — `base → effective` while a source rides it, the
  white bar at the effective value — and a "1" chip that puts the base
  back to neutral, the pattern as designed. What drives it is the route
  in its adapter's words with any macro scaling it, a desk or meta controller control, a
  macro that sets its base (`drivers`) — a click shows it on the canvas
  to the input. An input nothing drives offers "+ <source>" there: a
  push route at the factory depth (patterns.PATTERN_DEPTH) from the source
  the convention puts on it
  (`suggest`: lane k for SCALE … SHARP, the factory's layout; LFO 1 and
  LFO 2 for HUE and SPREAD), into the loaded patch, staying on this
  panel. Should a performer take the input before it lands, the engine
  asks Replace / Keep, and the panel's modal draws it (`ui_routing.modal`). "all neutral" puts every base back at 1.0 as one undo step. On
  FLAT, which runs no pattern, the rows are dimmed but live.
- **media**: the layer over the pattern — the picture wired into
  its `media` — its alpha, size and path, and the path's depth and
  rate;
- any other param the node has (a keyed node's black is clear) under a
  header of its own, so the panel shows every one of the node's params;
- a last faint line: what a right-click on an input offers.

It reaches the engine through the panel's client alone (`ui_client`): a
value from its mirror, a param's label and kind from its description, what
drives an input and a source's name from the table's reads (`Surface.rows`,
`source`), where the node is wired (`wires`, `matching`), the swatches as
pictures by name (`pictures`, ``swatch``) and the shader's error
(`render_error`). Every write is a command, one undo step each: a base
(``set``), a route (``route``), and "all neutral" one batch of sets. A
function over the Panel, like ui_fx: no state of its own, and a save of this
file lands live (hotreload.MODULES).
"""

from __future__ import annotations

from imgui_bundle import imgui

from . import patterns, ui, ui_client, ui_clock, ui_routing
from .graphmodel import RowRef
from .modspec import CLOCK_FREE
from .nodespec import SHAPE_KIND
from .paramspec import Kind
from .patterns import INPUTS, MODES, N_INPUTS
from .surface import Command
from .surface.pictures import SWATCH_KIND

# each section's params by their keys, under the node's id
MODE, MIX = "mode", "mix"
MOD_KEYS = tuple(f"mod.{k}" for k in range(N_INPUTS))
MEDIA = tuple(f"media_{k}" for k in ("alpha", "scale", "path", "amp", "rate"))
# a shape's faces switch, which a pattern shows on
SHAPE_FACES = rf"{SHAPE_KIND}\.[1-9][0-9]*\.faces"
# (title, the registry group whose preset strip heads it, its params' keys)
SECTIONS: tuple[tuple[str, str | None, tuple[str, ...]], ...] = (
    ("pattern", "pattern", (MODE, MIX, "clock", "division", "lfo")),
    ("inputs", None, MOD_KEYS),
    ("media", None, MEDIA),
)
OTHER = "other"          # the header over a param of the node no section names

COLS = 4                # mode chips to a row
CELL_H = 24.0           # a mode chip's height, px; its swatch is a disc inset in it
GRID_GAP = 4.0          # px between rows of mode chips (17 modes: five rows)
SWATCH_INSET = 3.0
NEUTRAL = 1.0
NEUTRAL_CHIP = "1"
NEUTRAL_TIP = "Back to 1.0 — the pattern as designed."
ALL_NEUTRAL = "all neutral"
ALL_NEUTRAL_TIP = "Every input back to 1.0 — the pattern as designed. One undo step."
NEUTRAL_STEP = "neutral pattern inputs"     # the undo step "all neutral" is
FACES_ON = "faces on"                       # …and the faces chip
PREV, NEXT = "‹", "›"
FACES_OFF = "Faces is off"
FLAT_NOTE = "a plain fill: no pattern runs, so the inputs do nothing"
FLAT_ROW = "flat reads no input"
HINT = "right-click an input: learn a knob or a hand"
ROUTE_DEPTH = patterns.PATTERN_DEPTH   # a "+ source" route's push depth: the factory's
SUGGEST = {patterns.HUE: "lfo:0", patterns.SPREAD: "lfo:1"}   # the rest: lane k
DRIVER_TIP = "Show it on the canvas."
LINK_MAX = 0.62        # of the row's width, at most, for what drives it
ROW_GAP = 2.0           # px between an input's two lines
ROWS_GAP = 5.0          # px between one input and the next
IDLE_ALPHA = 0.45       # how much of FLAT's rows shows through the veil (ui_fx's)


def ids(name: str, keys) -> tuple[str, ...]:
    """Pattern node `name`'s params of `keys`: `ids("pattern.2", MOD_KEYS)`."""
    return tuple(f"{name}.{k}" for k in keys)


def swatch_id(name: str, k: int) -> str:
    """Mode `k`'s swatch of pattern node `name`, as a picture by name."""
    return f"{name}:{k}"


def faces_of(panel, name: str) -> list[str]:
    """The faces switches pattern node `name` shows on: those of the shapes
    its wires go into the faces of (`shape.2.faces`); with none straight (a
    run of effects between, or no graph to ask), every shape's."""
    c = ui_client.of(panel)
    if c is None:
        return []
    fed = [f"{w['node']}.faces" for w in c.wires(name) if w["port"] == "faces"]
    got = fed or c.matching(SHAPE_FACES)
    return [pid for pid in got if c.describe(pid) is not None]


def draw(panel, name: str, pids) -> None:
    """Pattern node `name`'s sections (`SECTIONS`), then any of `pids` — the
    node's param ids — that no section names, under `OTHER`, then the hint."""
    c = ui_client.of(panel)
    p = None if c is None else c.view(f"{name}.{MODE}")
    if c is None or p is None:
        return
    # the strip's pictures: drawn only while asked
    c.ask_pictures(SWATCH_KIND, [swatch_id(name, k) for k in range(len(MODES))])
    mode = int(p.value or 0)            # what shows: the effective choice
    mode = mode if 0 <= mode < len(MODES) else 0

    imgui.spacing()
    panel._section("pattern", "pattern")
    panel._slider(f"{name}.{MIX}")
    ui_clock.draw(panel, name, speed=f"{name}.{MOD_KEYS[patterns.SPEED]}")
    _speed_link(panel, name, mode)
    _browser(panel, name, p, mode)
    _about(panel, name, p, mode)
    imgui.spacing()
    _inputs(panel, name, mode)
    imgui.spacing()
    panel._section("media", note=f"the picture wired into {name}.media")
    for pid in ids(name, MEDIA):
        v = c.view(pid)
        if v is None:
            continue
        ui._micro(v.label, ui.FAINT)     # its name over it: the slider says the value
        _stock(panel, v)
    named = {pid for _, _, keys in SECTIONS for pid in ids(name, keys)}
    rest = [v for v in (c.view(pid) for pid in pids if pid not in named) if v is not None]
    if rest:
        imgui.spacing()
        panel._section(OTHER)
        for v in rest:
            _stock(panel, v)
    _faint(HINT)


def _stock(panel, v: ui_client.ParamView) -> None:
    """One param as the stock widget for its kind."""
    pid, kind = v.id, v.kind
    if kind is Kind.CONTINUOUS:
        panel._slider(pid)
    elif kind is Kind.TOGGLE:
        panel._check(pid)
    elif kind is Kind.ENUM:
        panel._combo(pid, -1)
    else:
        panel._button(pid)


# ---- the patterns ----

def _browser(panel, name: str, p: ui_client.ParamView, mode: int) -> None:
    """A chip per mode, COLS to a row, the rows close together."""
    sp = imgui.get_style().item_spacing.x
    n = len(MODES)
    imgui.spacing()
    w = (imgui.get_content_region_avail().x - sp * (COLS - 1)) / COLS
    imgui.push_style_var(imgui.StyleVar_.item_spacing, imgui.ImVec2(sp, GRID_GAP))
    for k in range(n):
        if k % COLS:
            imgui.same_line()
        if _mode_chip(panel, name, p, k, k == mode, w) and k != int(p.base):
            panel._choose(p, k)
    imgui.pop_style_var()


def _steps(panel, p: ui_client.ParamView) -> None:
    """‹ and ›: the previous and the next pattern, round the ends."""
    n = len(MODES)
    for step, label in zip((-1, 1), _step_labels(p), strict=True):
        if step > 0:
            imgui.same_line()
        if ui.chip(label):
            panel._choose(p, (int(p.base) + step) % n)
        panel._tip(p, "previous pattern" if step < 0 else "next pattern")
        panel._ctx(p, key=f".step{step}")


def _step_labels(p) -> tuple[str, str]:
    return f"{PREV}##prev.{p.id}", f"{NEXT}##next.{p.id}"


def _mode_chip(panel, name: str, p: ui_client.ParamView, k: int, lit: bool, w: float) -> bool:
    """One mode: its swatch, a disc at the left end, and its name; solid
    red while it is the one on show. Returns the click."""
    pos = imgui.get_cursor_screen_pos()
    hit = imgui.invisible_button(f"##mode.{k}", imgui.ImVec2(w, CELL_H))
    hov = imgui.is_item_hovered()
    dl = imgui.get_window_draw_list()
    end = imgui.ImVec2(pos.x + w, pos.y + CELL_H)
    ground = (ui.u32(ui.RED) if lit else imgui.get_color_u32(
        imgui.Col_.button_hovered if hov else imgui.Col_.button))
    dl.add_rect_filled(pos, end, ground, CELL_H / 2)
    d = CELL_H - 2 * SWATCH_INSET
    a = imgui.ImVec2(pos.x + SWATCH_INSET, pos.y + SWATCH_INSET)
    b = imgui.ImVec2(a.x + d, a.y + d)
    c = ui_client.of(panel)
    got = None if c is None else c.picture(SWATCH_KIND, swatch_id(name, k))
    if got is not None:
        dl.add_image_rounded(imgui.ImTextureRef(got["glo"]), a, b, imgui.ImVec2(*got["uv0"]),
                             imgui.ImVec2(*got["uv1"]), ui.u32(imgui.ImVec4(1, 1, 1, 1)), d / 2)
    else:
        dl.add_circle_filled(imgui.ImVec2(a.x + d / 2, a.y + d / 2), d / 2, ui.u32(ui.LINE))
    imgui.push_font(ui._FONTS["micro"], ui.FONT_MICRO)
    # the name after the swatch, nearer it when it is long, and never past
    # the chip's rounded end (TRUCHET, at four to a row)
    tw = imgui.calc_text_size(MODES[k].name).x
    x = min(b.x + 6, end.x - CELL_H / 2 - tw + 4)
    dl.add_text(imgui.ImVec2(max(x, b.x + 2), pos.y + (CELL_H - ui.FONT_MICRO) / 2 - 1),
                ui.u32(imgui.ImVec4(1, 1, 1, 1) if lit else ui.TEXT if hov else ui.DIM),
                MODES[k].name)
    imgui.pop_font()
    panel._tip(p, f"{MODES[k].name} — {MODES[k].about}")
    panel._ctx(p, key=f".mode{k}")      # a key each: one popup id per chip
    if lit:
        panel._learn_frame(p)
        panel._mod_dot(p)
    return hit


def _about(panel, name: str, p: ui_client.ParamView, mode: int) -> None:
    """The mode on show: its name and its line, wrapped short of ‹ ›,
    which sit at the right end of its first line. In the line's place, so
    the panel is no taller for them: the GLSL error while patterns.glsl
    does not compile, else while the faces it shows on are off a line
    saying so and a chip that switches them on."""
    m = MODES[mode]
    c = ui_client.of(panel)
    if c is None:
        return
    err = c.render_error("pattern")
    faces = faces_of(panel, name)
    off = bool(faces) and not any(c.base(pid) for pid in faces)
    sp = imgui.get_style().item_spacing.x
    avail = imgui.get_content_region_avail().x
    left, y0 = imgui.get_cursor_pos_x(), imgui.get_cursor_pos_y()
    chips_w = ui.chip_w(*_step_labels(p))
    stop = left + avail - chips_w - sp          # where the line's text must end
    _baseline()
    ui._micro(m.name, ui.TEXT)
    imgui.same_line()
    if err:                 # one line: the whole of it on hover
        text = f"GLSL: {err}"
        shown = ui.fit_text(text, stop - imgui.get_cursor_pos_x())
        imgui.text_colored(ui.WARN, shown)
        if shown != text and imgui.is_item_hovered():
            ui.tooltip(text)
    elif off:
        imgui.text_colored(ui.WARN, FACES_OFF)
        imgui.same_line()
        f = faces[0]
        if ui.chip(f"{FACES_ON}##idle.{f}"):
            c.send(*(Command("set", pid, {"on": True}) for pid in faces), label=FACES_ON)
        panel._tip(c.view(f), "Switch the faces on.")
    elif mode == 0:
        imgui.push_text_wrap_pos(stop)
        imgui.text_colored(ui.FAINT, FLAT_NOTE)
        imgui.pop_text_wrap_pos()
    else:
        ui.info_mark(m.about)
    y1 = imgui.get_cursor_pos_y()
    imgui.set_cursor_pos(imgui.ImVec2(left + avail - chips_w, y0))
    _steps(panel, p)
    imgui.set_cursor_pos(imgui.ImVec2(left, max(y1, imgui.get_cursor_pos_y())))


# ---- the inputs ----

def _inputs(panel, name: str, mode: int) -> None:
    """The section header ("all neutral" at its right end) and a row per
    input."""
    sp = imgui.get_style().item_spacing.x
    avail = imgui.get_content_region_avail().x
    left = imgui.get_cursor_pos_x()
    label = f"{ALL_NEUTRAL}##neutral.all"
    _baseline()
    ui._micro(f"inputs · {MODES[mode].name}", ui.TEXT)
    imgui.same_line(left + avail - ui.chip_w(label))
    if ui.chip(label):
        neutral_all(panel, name)
    if imgui.is_item_hovered():
        ui.tooltip(ALL_NEUTRAL_TIP)
    imgui.separator()
    imgui.dummy(imgui.ImVec2(0, 1))
    top = imgui.get_cursor_screen_pos()
    right = top.x + avail
    gap = imgui.get_style().item_spacing
    imgui.push_style_var(imgui.StyleVar_.item_spacing, imgui.ImVec2(gap.x, ROWS_GAP))
    for k in range(N_INPUTS):
        if k != patterns.SPEED:        # the clock row's knob
            _input_row(panel, name, k, mode, sp)
    imgui.pop_style_var()
    if mode == 0:
        _dim(top, imgui.ImVec2(right, imgui.get_cursor_screen_pos().y))


def _driver_link(panel, p, link: str, said: str, offer: tuple[str, str] | None) -> None:
    """The link on input param `p`: what drives it (`said`), which shows
    it on the canvas, or the source on `offer`, which routes it."""
    c = ui_client.of(panel)
    if c is None:
        return
    pid = p.id
    if said:
        if _link(f"{link}##drv.{pid}", ui.TEXT):
            show_driver(panel, pid)
        if imgui.is_item_hovered():
            ui.tooltip(f"{said}\n{DRIVER_TIP}")
    elif offer is not None:
        src, named = offer
        if _link(f"+ {named}##route.{pid}", ui.DIM):
            c.send(Command("route", pid, {"source": src, "depth": ROUTE_DEPTH}),
                   label=f"route {named} into {p.label}")
        elif imgui.is_item_hovered():
            ui.tooltip(f"Route {named} here: a push at depth {ROUTE_DEPTH}, into "
                       "the loaded patch. Its cable on the canvas edits it.")


def _speed_link(panel, name: str, mode: int) -> None:
    """SPEED's driver link or offer, under the clock row at its right end,
    while the clock runs free and so SPEED counts."""
    pid = f"{name}.{MOD_KEYS[patterns.SPEED]}"
    c = ui_client.of(panel)
    p = None if c is None else c.view(pid)
    clock = None if c is None else c.view(f"{name}.clock")
    if p is None or clock is None or int(clock.base or 0) != CLOCK_FREE:
        return
    said = drivers(panel, pid)
    offer = None if said or mode == 0 else suggest(panel, patterns.SPEED)
    avail = imgui.get_content_region_avail().x
    link = ui.fit_text(said, avail * LINK_MAX - 2 * LINK_PAD.x) if said else (
        f"+ {offer[1]}" if offer else "")
    if link:
        imgui.set_cursor_pos_x(imgui.get_cursor_pos_x() + avail - _link_w(link))
        _driver_link(panel, p, link, said, offer)


def _input_row(panel, node: str, k: int, mode: int, sp: float) -> None:
    """Two lines: the name, what it does in this mode and what drives it;
    then the slider and the neutral chip."""
    pid = f"{node}.{MOD_KEYS[k]}"
    c = ui_client.of(panel)
    p = None if c is None else c.view(pid)
    if c is None or p is None:
        return
    name = INPUTS[k].name
    x0 = imgui.get_cursor_pos_x()
    avail = imgui.get_content_region_avail().x
    # the first line
    said = drivers(panel, pid)
    offer = None if said or mode == 0 else suggest(panel, k)
    # the driver's link takes up to LINK_MAX of the line, cut short beyond
    link = ui.fit_text(said, avail * LINK_MAX - 2 * LINK_PAD.x) if said else (
        f"+ {offer[1]}" if offer else "")
    link_w = _link_w(link) if link else 0.0
    _baseline_link()
    ui._micro(name, ui.TEXT)
    panel._tip(p, lambda: f"{name} — {INPUTS[k].meaning}")
    panel._ctx_label(p)
    imgui.same_line(0, 8)
    what = patterns.effect(mode, k) or FLAT_ROW
    room = x0 + avail - imgui.get_cursor_pos_x() - (link_w + sp if link else 0.0)
    shown = ui.fit_text(what, room)
    imgui.text_colored(ui.FAINT, shown)
    if shown != what and imgui.is_item_hovered():
        ui.tooltip(what)
    if link:
        imgui.same_line(x0 + avail - link_w)
        _driver_link(panel, p, link, said, offer)
    imgui.set_cursor_pos_y(imgui.get_cursor_pos_y() - (ROWS_GAP - ROW_GAP))
    # the second line: the slider, then neutral
    chip = f"{NEUTRAL_CHIP}##neutral.{pid}"
    panel._slider(pid, -(ui.chip_w(chip) + sp))
    imgui.same_line()
    at = abs(p.base - NEUTRAL) < 1e-9
    imgui.push_style_color(imgui.Col_.text, ui.FAINT if at else ui.TEXT)
    if ui.chip(chip) and not at:
        panel._set(p, {"value": NEUTRAL})
    imgui.pop_style_color()
    if imgui.is_item_hovered():
        ui.tooltip(NEUTRAL_TIP)


def drivers(panel, pid: str) -> str:
    """What drives `pid`, one line: each route in its adapter's words
    ("SUB pushes +0.5", "(off)" while disabled) with the macros scaling it
    ("× macro.2"), each desk control on it ("K3 sets it"), each macro that
    sets its base ("macro.4 sets its base"). A desk control is the loaded
    loadable patch's or the meta controller's (meta.desk's): either sets the base, so
    a row it drives offers no "+ <source>". "" when nothing does, or with
    no table (`Surface.rows`)."""
    c = ui_client.of(panel)
    if c is None:
        return ""
    got = c.rows(pid)
    said = []
    for r in got["routes"]:
        line = r["words"] + "".join(f" × {m}" for m in r["scaled"])
        said.append(line if r["enabled"] else f"{line} (off)")
    said += [f"{r['words']} sets it" for r in got["desk"] + got["meta"]]
    said += [f"{m} sets its base" for m in got["macros"]]
    return " · ".join(said)


def suggest(panel, k: int) -> tuple[str, str] | None:
    """(source, its name) the convention puts on input `k`: lane k of the
    analyzer the desk controls for SCALE … SHARP (the factory routes' layout —
    SUB on SCALE … AIR on SHARP), LFO 1 and 2 for HUE and SPREAD while the
    patch has them (an LFO is added on the canvas, not offered here). None
    with no table, or no analyzer for a lane (`Surface.source`)."""
    c = ui_client.of(panel)
    if c is None:
        return None
    got = c.source(SUGGEST[k]) if k in SUGGEST else c.source(lane=k)
    return None if got is None else (got["source"], got["name"])


def neutral_all(panel, name: str) -> None:
    """Every input of pattern node `name` back to 1.0, as one batch: one
    named undo step, sent only when something moves."""
    c = ui_client.of(panel)
    if c is None:
        return
    moved = [pid for pid in ids(name, MOD_KEYS)
             if (v := c.base(pid, act=True)) is not None and abs(v - NEUTRAL) > 1e-9]
    if moved:
        c.send(*(Command("set", pid, {"value": NEUTRAL}) for pid in moved), label=NEUTRAL_STEP)


def show_driver(panel, pid: str) -> None:
    """The canvas on what drives `pid`: the cable of its first route, else of
    its first desk or meta control (its row in the side pane), else the macro
    that sets its base."""
    c = ui_client.of(panel)
    if c is None:
        return
    got = c.rows(pid)
    for kind in ("routes", "desk", "meta"):
        if got[kind]:
            r = got[kind][0]
            ui_routing._state(panel)["reveal"] = RowRef(r["source"], pid, r["op"],
                                                        meta=kind == "meta")
            return
    for mid, m in ui_routing.table_read(panel)["macros"].items():
        if any(s["base"] == pid for s in m["subs"]):
            panel.select_graph_node(mid)
            return


# ---- small drawing helpers ----

LINK_PAD = imgui.ImVec2(6, 0)   # a link is a chip one text line tall


def _link(label: str, color: imgui.ImVec4) -> bool:
    imgui.push_style_var(imgui.StyleVar_.frame_padding, LINK_PAD)
    imgui.push_style_var(imgui.StyleVar_.frame_rounding, 999.0)
    imgui.push_style_color(imgui.Col_.text, color)
    hit = ui.button(label)
    imgui.pop_style_color()
    imgui.pop_style_var(2)
    return hit


def _link_w(text: str) -> float:
    return imgui.calc_text_size(text).x + 2 * LINK_PAD.x


def _baseline() -> None:
    """The next text on the baseline of a chip beside it (ui_fx's)."""
    imgui.push_style_var(imgui.StyleVar_.frame_padding, ui.CHIP_PAD)
    imgui.align_text_to_frame_padding()
    imgui.pop_style_var()


def _baseline_link() -> None:
    imgui.push_style_var(imgui.StyleVar_.frame_padding, LINK_PAD)
    imgui.align_text_to_frame_padding()
    imgui.pop_style_var()


def _faint(text: str) -> None:
    imgui.push_style_color(imgui.Col_.text, ui.FAINT)
    imgui.text_wrapped(text)
    imgui.pop_style_color()


def _dim(lo: imgui.ImVec2, hi: imgui.ImVec2) -> None:
    """A veil of the window's ground over what is drawn in the rect; the
    controls under it stay live (ui_fx._dim)."""
    c = imgui.get_style_color_vec4(imgui.Col_.window_bg)
    imgui.get_window_draw_list().add_rect_filled(
        lo, hi, ui.u32(imgui.ImVec4(c.x, c.y, c.z, 1.0 - IDLE_ALPHA)))
