"""The SEQ page — the step sequencer and its envelopes (sequencer.py,
envelope.py).

Top to bottom:

  seq   ◀ loadable patch ▶ …     the transport: run · span · restart, the beat
                         light and the playhead's step on one line; length,
                         swing and gate as three half faders on the next
        the grid         five lanes × the steps the span holds in the clock's
                         meter (eight in 4/4, seven at 1 bar of 7/8; up to
                         sixteen), the APC40's clip grid on
                         screen in its LED palette: a step on is green, on
                         in a muted lane red, a lit step under the playhead
                         yellow; the playhead's column is tinted and framed
                         in the one red. Columns past `length` are dimmed
                         and take no click. The step numbers over the grid
                         set the length (the APC's clip stop k). On the
                         left of each row: the lane's number (a click
                         selects the lane), its mute, and the envelope it
                         fires (`seq.<l>.env`, a picker over the bank)
  envs  ◀ loadable patch ▶ …     a strip per envelope, by id — the five lane
                         envelopes, then any extras. Every strip but one is
                         folded to half a line, two to a row (a thumbnail of
                         the shape, the name, the live level, a chevron) —
                         so the default page fits without a scroll; the open one is
                         the selected lane's envelope unless another was
                         opened since. It holds the AHDSR shape drawn from
                         the current knobs with a dot at the live level,
                         mode · sync · retrig, and A/H, D/S, R/curve,
                         amount/velocity as half faders. `+ env` adds an
                         extra (cap 16) and `×`, on extras only, removes
                         one — each an undo step; envelopes 1–5 never go.

The page reaches the engine through the panel's client (`ui_client`)
alone. What it draws is the client's reading of the sequencer, read once a
frame (`PanelClient.sequencer`: the grid, the playhead, the bank, each
envelope's knobs and level). Every step, mute, lane envelope and knob is a
registry param, drawn with the panel's own widgets or wired to its menu
(`Panel._ctx`), so a click is a `set` command, one undo step, and
right-click → Learn works on a cell like on any fader; `+ env` and × are the
bank's verbs (`add_voice`, `remove_voice`), one undo step each. A function over the
Panel, like ui_lfo: no state of its own but the selected lane
(`panel._seq_lane`) and an opened envelope (`panel._seq_env`), kept for the
meta controller and never saved; a save of this file lands live
(hotreload.MODULES). Without a sequencer and envelopes on the panel's deck
(a Panel built without app.py) the page says so and draws nothing else.

Per frame the grid is 40 invisible buttons and as many filled rects; the
open envelope's shape is about 80 points and each folded one 17, so even
sixteen envelopes stay cheap.
"""

from __future__ import annotations

from imgui_bundle import imgui

from . import ui, ui_client, ui_env, ui_lfo, ui_tempo
from .adsr import shape
from .modspec import (
    ATTACK,
    DECAY,
    ENV_GROUP,
    HOLD,
    IDLE,
    LANE_ENVS,
    ONE_SHOT,
    RELEASE,
    SEQ_GROUP,
    STAGES,
    SUSTAIN,
    T_LO,
)
from .nodespec import RED as RED_RGB
from .surface import Command

CELL = 48.0           # a step cell's height, and its width where the page has room
GAP = 4.0             # between cells
GAP_TIGHT = 1.0       # between columns, where the span's steps fit no other way
HEAD_H = 18.0         # the step-number row over the grid
LANE_W = 72.0         # the row-label column: lane · mute over the env picker
SPAN_W = 96.0         # the span picker
SCOPE_W = 104.0       # the open envelope's shape
ROW_LABEL_W = 44.0    # a half fader's label column on an envelope strip
STAGE_SAMPLES = 24    # per curved stage of the open shape
THUMB_W = 48.0        # a folded strip's thumbnail (its height is the frame's)
THUMB_SAMPLES = 4     # per curved stage of a thumbnail
NAME_W = 52.0         # a folded strip's name cell; its level bar takes the rest
FOLD_COLS = 2         # folded strips to a line
# GRAPH's side pane (240–320 px). Narrower than `ROOMY`
# the lane column narrows, the cells may thin to `CELL_MIN`, the folded
# strips go one to a line and an open strip's scope sits over its knobs
ROOMY = 320.0         # px: the room the page's own layout wants
LANE_W_NARROW = 56.0  # the lane column in the pane: the number and M over the picker
CELL_MIN = 12.0       # the thinnest a step cell gets in the pane (16 on the page)
BESIDE_SCOPE = 200.0  # px: the knobs want this beside the scope, or go under it
SUS_SHARE = 0.25      # the sustain plateau's width in the drawing, of the other stages

# the APC40's LED colours (ui_desk._LED), so the screen and the pads agree
GREEN = imgui.ImVec4(0.30, 0.85, 0.40, 1.0)
YELLOW = imgui.ImVec4(0.95, 0.80, 0.25, 1.0)
OFF = imgui.ImVec4(0.13, 0.13, 0.145, 1.0)        # the frame ground
OFF_HOV = imgui.ImVec4(0.20, 0.20, 0.22, 1.0)
TINT = imgui.ImVec4(*RED_RGB, 0.20)   # the playhead's column
PAST_ALPHA = 0.30     # a column past `length`

# what a cell shows (cell_state)
OFF_S, ON_S, MUTED_S, PLAY_S = "off", "on", "muted", "play"


def page(panel, dt: float) -> None:
    s = reading(panel)
    panel._section("seq", SEQ_GROUP if s is not None else None,
                   note="click a step · right-click Learn")
    if s is None:
        imgui.text_disabled("no sequencer — app.py wires sequencer.py and envelope.py")
        return
    _transport(panel, s)
    _grid(panel, s)
    panel._section("envelopes", ENV_GROUP, note="lanes 1–5 fire env 1–5")
    sel = open_env(panel, s)
    ids = s["envs"]["ids"]
    k = ids.index(sel) if sel in ids else len(ids)
    _folds(panel, s, ids[:k], "before")
    if sel is not None:
        _strip(panel, s, sel)
    _folds(panel, s, ids[k + 1:], "after")


def reading(panel) -> dict | None:
    """The sequencer as the panel's client reads it this frame
    (`PanelClient.sequencer`); None: no client, or no sequencer on its deck."""
    c = ui_client.of(panel)
    return None if c is None else c.sequencer()


def _client(panel) -> ui_client.PanelClient:
    got = ui_client.of(panel)
    if got is None:
        raise RuntimeError("the SEQ page reads and writes through the panel's client")
    return got


# ---- the selection: the Panel's, never the loadable patch's ----

def selected_lane(panel, s: dict) -> int:
    """The selected lane, 0-based: the one picked this session, else lane 1
    (`s` the sequencer's reading)."""
    li = getattr(panel, "_seq_lane", 0)
    if not isinstance(li, int) or not 0 <= li < len(s["lanes"]):
        li = panel._seq_lane = 0
    return li


def select_lane(panel, li: int) -> None:
    """Lane `li` (0-based) is selected, and its envelope's strip opens."""
    panel._seq_lane = li
    panel._seq_env = None


def open_env(panel, s: dict) -> int | None:
    """The open envelope strip's id: one opened by hand this session, else
    the selected lane's envelope, else the first."""
    ids = s["envs"]["ids"]
    n = getattr(panel, "_seq_env", None)
    if n not in ids:
        n = s["lanes"][selected_lane(panel, s)]["env"]
    if n not in ids:
        n = ids[0] if ids else None
    return n


def open_strip(panel, n: int) -> None:
    panel._seq_env = n


# ---- the grid's actions ----

def toggle_step(panel, li: int, si: int) -> bool:
    """A click on lane `li`'s step `si` (both 0-based): the step's toggle
    param flips by a `set` command, one undo step, so undo and a
    performer's ownership see an ordinary write. A column past the pattern
    is inert: False, nothing sent."""
    s = reading(panel)
    if s is None or not 0 <= si < s["pattern"]:
        return False
    panel._press(panel._view(f"{SEQ_GROUP}.{li + 1}.{si + 1}"))
    return True


def cell_state(s: dict, li: int, si: int) -> tuple[str, bool]:
    """What the cell shows (`s` the sequencer's reading): (off | on | muted
    | play, under the playhead). `play` is a lit step the playhead is on —
    the yellow pad."""
    lane = s["lanes"][li]
    head = s["playhead"] is not None and si == s["playhead"]
    if lane["steps"][si] <= 0.0:
        return OFF_S, head
    if lane["mute"]:
        return MUTED_S, head
    return (PLAY_S if head else ON_S), head


def fill(state: str) -> imgui.ImVec4 | None:
    """A cell's colour: the APC's LED for a lit state, None for off."""
    if state == ON_S:
        return GREEN
    if state == PLAY_S:
        return YELLOW
    if state == MUTED_S:
        return ui.RED
    return None


def add_env(panel) -> int | None:
    """"+ env": an extra envelope at one past the highest id, its knobs
    declared (`add_voice`), one undo step, landed in the next frame. The id
    it lands at, which opens; None while the bank refuses it."""
    s = reading(panel)
    if s is None or s["envs"]["refusal"] is not None:
        return None
    n = s["envs"]["next"]
    _client(panel).send(Command("add_voice", ENV_GROUP), label="add envelope")
    panel._seq_env = n                # the new one opens, where it can be seen
    return n


def remove_env(panel, n: int) -> bool:
    """The ×: extra envelope `n` and its knobs go (`remove_voice`); a lane
    pointed at it fires nothing until it is pointed elsewhere. One undo
    step, landed in the next frame. A lane envelope, 1–5, or one the bank
    lacks: False, and nothing sent."""
    s = reading(panel)
    if s is None or n in LANE_ENVS or n not in s["envs"]["ids"]:
        return False
    _client(panel).send(Command("remove_voice", f"{ENV_GROUP}.{n}"),
                        label=f"delete envelope {n}")
    return True


# ---- the transport ----

def _transport(panel, s: dict) -> None:
    g = SEQ_GROUP
    panel._lit_button(f"{g}.run", "run", s["run"])
    imgui.same_line()
    panel._combo(f"{g}.span", SPAN_W)
    imgui.same_line()
    panel._button(f"{g}.trigger", "restart", small=True)
    ph = s["playhead"]
    step = "stopped" if ph is None else f"step {ph + 1}/{s['pattern']}"
    t = ui_tempo.now(panel)
    w = ui._micro_width(step) + (ui_tempo.beats_w(t) + 8 if t is not None else 0)
    # flush right on the transport's line, or (the side pane) on a line of its own
    if ui.beside(w + 4):
        imgui.same_line(imgui.get_content_region_avail().x + imgui.get_cursor_pos_x() - w - 4)
    else:
        imgui.set_cursor_pos_x(imgui.get_cursor_pos_x() + imgui.get_content_region_avail().x
                               - w - 4)
    h = imgui.get_frame_height()
    if t is not None:
        ui_tempo.beats(t, h)
        imgui.same_line()
    imgui.begin_group()
    imgui.dummy(imgui.ImVec2(0, max(0.0, (h - ui.FONT_MICRO) / 2 - 4)))
    ui._micro(step, ui.TEXT if ph is not None else ui.FAINT)
    imgui.end_group()
    if imgui.begin_table("##seqknobs", 3, imgui.TableFlags_.sizing_stretch_same):
        imgui.table_next_column()
        panel.half(f"{g}.length", "length", label_w=ui_lfo.ROW_LABEL_W)
        imgui.table_next_column()
        panel.half(f"{g}.swing", "swing", label_w=ui_lfo.ROW_LABEL_W)
        imgui.table_next_column()
        # how long a step holds a gate-mode envelope, a fraction of a step
        panel.half(f"{g}.gate", "gate", label_w=ui_lfo.ROW_LABEL_W)
        imgui.end_table()


# ---- the grid ----

def _grid(panel, s: dict) -> None:
    lanes, steps, length = len(s["lanes"]), s["columns"], s["pattern"]
    avail = imgui.get_content_region_avail().x
    # the page's layout, or the side pane's: a narrower lane column and
    # thinner cells, the span's steps always across
    lane_w, floor = (LANE_W, 16.0) if avail >= ROOMY else (LANE_W_NARROW, CELL_MIN)
    cw, cg = cell_w(avail, lane_w, floor, steps)
    pitch = cw + cg
    ch = CELL
    o = imgui.get_cursor_screen_pos()
    x0 = o.x + lane_w + GAP
    gy = o.y + HEAD_H + GAP
    dl = imgui.get_window_draw_list()
    ph = s["playhead"]
    head = ph if ph is not None and ph < length else None
    # the playhead's column, under the cells: a red tint and a red frame
    if head is not None:
        cx = x0 + head * pitch
        a = imgui.ImVec2(cx - 2, o.y)
        b = imgui.ImVec2(cx + cw + 2, gy + lanes * (ch + GAP) - GAP + 2)
        dl.add_rect_filled(a, b, ui.u32(TINT), 6.0)
        dl.add_rect(a, b, ui.u32(ui.RED), 6.0, 2.0)
    _heads(panel, x0, o.y, cw, pitch, steps, length)
    sel = selected_lane(panel, s)
    for li in range(lanes):
        y = gy + li * (ch + GAP)
        _lane_label(panel, s, li, o.x, y, ch, li == sel, lane_w)
        for si in range(steps):
            _cell(panel, s, li, si, x0 + si * pitch, y, cw, ch, si >= length)
    # the grid's extent as one item, so the page lays out below it
    imgui.set_cursor_screen_pos(o)
    imgui.dummy(imgui.ImVec2(lane_w + GAP + steps * pitch - cg,
                             HEAD_H + GAP + lanes * (ch + GAP) - GAP))


def cell_w(avail: float, lane_w: float, floor: float, steps: int) -> tuple[float, float]:
    """A step cell's width and the gap between columns, for `steps` columns
    beside a `lane_w` lane column in `avail` px: at most `CELL` wide, `GAP`
    apart while a cell keeps `floor`; past that the columns close to
    `GAP_TIGHT` and the cells thin, so every step stays inside `avail`."""
    cw = 0.0
    for cg in (GAP, GAP_TIGHT):
        cw = min(CELL, (avail - lane_w - GAP - cg * (steps - 1)) / steps)
        if cw >= floor:
            return cw, cg
    return max(1.0, cw), GAP_TIGHT


def _heads(panel, x0: float, y: float, cw: float, pitch: float, steps: int,
           length: int) -> None:
    """The step numbers: a click on k sets the length to k (clip stop k)."""
    a = panel._view(f"{SEQ_GROUP}.length")
    dl = imgui.get_window_draw_list()
    imgui.push_font(ui._FONTS["micro"], ui.FONT_MICRO)
    for si in range(steps):
        x = x0 + si * pitch
        imgui.set_cursor_screen_pos(imgui.ImVec2(x, y))
        imgui.pop_font()
        hit = imgui.invisible_button(f"##seq.head.{si + 1}", imgui.ImVec2(cw, HEAD_H))
        hov = imgui.is_item_hovered()
        if hov:
            ui.tooltip(f"length {si + 1}: the pattern wraps after step {si + 1}")
        panel._ctx(a, f".{si + 1}")
        imgui.push_font(ui._FONTS["micro"], ui.FONT_MICRO)
        if hit:
            panel._set(a, {"value": si + 1})
        t = str(si + 1)
        col = ui.TEXT if hov else ui.DIM if si < length else ui.LINE
        tw = imgui.calc_text_size(t).x
        dl.add_text(imgui.ImVec2(x + (cw - tw) / 2, y + (HEAD_H - ui.FONT_MICRO) / 2 - 1),
                    ui.u32(col), t)
    imgui.pop_font()


def _lane_label(panel, s: dict, li: int, x: float, y: float, h: float,
                sel: bool, lane_w: float = LANE_W) -> None:
    """Lane li's label: its number (select) and mute over its envelope picker."""
    lane = s["lanes"][li]
    p = f"{SEQ_GROUP}.{li + 1}"
    ch = ui.FONT_BASE + 2 * ui.CHIP_PAD.y
    top = y + (h - 2 * ch - 4) / 2
    imgui.set_cursor_screen_pos(imgui.ImVec2(x, top))
    if ui.lit_chip(f"{li + 1}##{p}.sel", sel):
        select_lane(panel, li)
    if imgui.is_item_hovered():
        ui.tooltip(f"Lane {li + 1} → env {lane['env']}: click to select it and open "
                          "its envelope")
    imgui.same_line(0, 4)
    panel._lit_button(f"{p}.mute", "M", lane["mute"])
    imgui.set_cursor_screen_pos(imgui.ImVec2(x, top + ch + 4))
    _env_picker(panel, s["envs"]["ids"], f"{p}.env", lane["env"], lane_w)


def _env_picker(panel, ids: list[int], pid: str, cur: int, lane_w: float = LANE_W) -> None:
    """`seq.<l>.env` as a picker over the bank's `ids`; a lane pointed at a
    removed extra says so."""
    a = panel._view(pid)
    gone = cur not in ids
    imgui.push_style_var(imgui.StyleVar_.frame_padding, ui.CHIP_PAD)
    imgui.set_next_item_width(lane_w - 4)
    if gone:
        imgui.push_style_color(imgui.Col_.text, ui.WARN)
    opened = imgui.begin_combo(f"##{pid}", f"env {cur}",
                               imgui.ComboFlags_.no_arrow_button)
    if gone:
        imgui.pop_style_color()
    imgui.pop_style_var()
    if opened:
        for n in ids:
            if imgui.selectable(f"env {n}##{pid}.{n}", n == cur)[0] and n != cur:
                panel._set(a, {"value": n})
        imgui.end_combo()
    panel._tip(a, (f"env {cur} is gone: this lane fires nothing until it is pointed at "
                   "another") if gone else None)
    panel._ctx(a)
    panel._learn_frame(a)
    panel._mod_dot(a)


def _cell(panel, s: dict, li: int, si: int, x: float, y: float, w: float, h: float,
          past: bool) -> None:
    pid = f"{SEQ_GROUP}.{li + 1}.{si + 1}"
    a = panel._view(pid)
    imgui.set_cursor_screen_pos(imgui.ImVec2(x, y))
    if past:
        imgui.begin_disabled()
    hit = imgui.invisible_button(f"##{pid}", imgui.ImVec2(w, h))
    hov = imgui.is_item_hovered()
    if past:
        imgui.end_disabled()
    else:
        panel._tip(a, f"lane {li + 1} step {si + 1} — click to toggle")
        panel._ctx(a)
    state, _head = cell_state(s, li, si)
    col = fill(state)
    if col is None:
        col = OFF_HOV if hov and not past else OFF
    if past:
        col = imgui.ImVec4(col.x, col.y, col.z, PAST_ALPHA)
    imgui.get_window_draw_list().add_rect_filled(
        imgui.ImVec2(x, y), imgui.ImVec2(x + w, y + h), ui.u32(col), 6.0)
    panel._learn_frame(a)
    panel._mod_dot(a)
    if hit and not past:
        toggle_step(panel, li, si)


# ---- one envelope ----

def _lanes_of(s: dict, n: int) -> str:
    on = [str(i + 1) for i, lane in enumerate(s["lanes"]) if lane["env"] == n]
    if not on:
        return "no lane"
    return ("lane " if len(on) == 1 else "lanes ") + ",".join(on)


def voice(s: dict, n: int) -> dict:
    """Envelope `n` as the reading holds it: its knobs and where it is."""
    return next(v for v in s["envs"]["voices"] if v["id"] == n)


def _strip(panel, s: dict, n: int) -> None:
    env = voice(s, n)
    p = f"{ENV_GROUP}.{n}"
    extra = n not in LANE_ENVS
    imgui.push_id(p)
    chips = ["+ env", "gate"] + (["×"] if extra else [])
    ui._micro(f"env {n}")
    sp = imgui.get_style().item_spacing.x
    imgui.same_line(SCOPE_W + sp)
    # (fitted to what the chips leave it: the side pane is narrow)
    room = imgui.get_content_region_avail().x - ui.chip_w(*chips) - 12
    ui._micro(ui.fit_micro(f"{_lanes_of(s, n)} · {STAGES[env['stage']]} · "
                           f"out {env['out']:.2f}", room), ui.FAINT)
    # the head's chips, flush right on the label line: `+ env` lives here,
    # since there is always an open strip (the lane envelopes never go)
    imgui.same_line(imgui.get_content_region_avail().x + imgui.get_cursor_pos_x()
                    - ui.chip_w(*chips) - 4)
    _add_chip(panel, s["envs"])
    imgui.same_line()
    panel._lit_button(f"{p}.gate", "gate", env["held"])
    if extra:
        imgui.same_line()
        if ui.chip(f"×##{p}.del"):
            remove_env(panel, n)
        if imgui.is_item_hovered():
            ui.tooltip(f"Remove env {n} — the others keep their numbers; a lane "
                              "on it fires nothing")
    rows = 5
    fh = imgui.get_frame_height_with_spacing()
    if _scope(env, rows * fh - imgui.get_style().item_spacing.y):
        ui_env.open_drawer(panel, n)
    # the knobs beside the shape, or under it where the room is narrow (the pane)
    if imgui.get_content_region_avail().x - SCOPE_W - sp >= BESIDE_SCOPE:
        imgui.same_line()
    imgui.begin_group()
    cw = (imgui.get_content_region_avail().x - 2 * sp) / 3
    panel._combo(f"{p}.mode", cw)
    imgui.same_line()
    panel._combo(f"{p}.sync", cw)
    imgui.same_line()
    panel._combo(f"{p}.retrig", cw)
    for k, (l_id, l_lab, r_id, r_lab) in enumerate((
            ("attack", "A", "hold", "H"), ("decay", "D", "sustain", "S"),
            ("release", "R", "curve", "crv"), ("amount", "amt", "velocity", "vel"))):
        if imgui.begin_table(f"##env{k}", 2, imgui.TableFlags_.sizing_stretch_same):
            imgui.table_next_column()
            panel.half(f"{p}.{l_id}", l_lab, label_w=ROW_LABEL_W)
            imgui.table_next_column()
            panel.half(f"{p}.{r_id}", r_lab, label_w=ROW_LABEL_W)
            imgui.end_table()
    imgui.end_group()
    imgui.pop_id()


def _add_chip(panel, bank: dict) -> None:
    """`+ env`, greyed out at the cap with the reason on hover."""
    can = bank["refusal"] is None
    imgui.begin_disabled(not can)
    if ui.chip("+ env##env.add") and can:
        add_env(panel)
    imgui.end_disabled()
    if imgui.is_item_hovered(imgui.HoveredFlags_.allow_when_disabled):
        ui.tooltip(add_tip(bank))


def add_tip(bank: dict) -> str:
    """`+ env`'s tooltip (`bank` the reading's ``envs``): the envelope it
    would add, or the bank's reason not (`modbank.Bank.refusal`)."""
    why = bank["refusal"]
    if why is not None:
        return why + (" — remove an extra with its × to add another"
                      if len(bank["ids"]) >= bank["max"] else "")
    return (f"Another envelope, env {bank['next']} (up to {bank['max']}); "
            "point a lane at it with its picker")


def _folds(panel, s: dict, ids, key: str) -> None:
    """The folded strips, two to a line: half the rows a strip each would take."""
    if not ids:
        return
    cols = FOLD_COLS if imgui.get_content_region_avail().x >= ROOMY else 1    # the pane: one
    if imgui.begin_table(f"##envfold.{key}", cols, imgui.TableFlags_.sizing_stretch_same):
        for n in ids:
            imgui.table_next_column()
            _folded(panel, s, n)
        imgui.end_table()


def _folded(panel, s: dict, n: int) -> None:
    """Half a line: thumbnail · name · level bar · chevron; a click opens it."""
    env = voice(s, n)
    p = f"{ENV_GROUP}.{n}"
    imgui.push_id(p)
    h = imgui.get_frame_height()
    sp = imgui.get_style().item_spacing.x
    pos = imgui.get_cursor_screen_pos()
    w = max(THUMB_W + NAME_W + 2 * sp, imgui.get_content_region_avail().x - h - sp)
    hit = imgui.invisible_button(f"##{p}.row", imgui.ImVec2(w, h))
    hov = imgui.is_item_hovered()
    dl = imgui.get_window_draw_list()
    if hov:
        dl.add_rect_filled(pos, imgui.ImVec2(pos.x + w, pos.y + h),
                           imgui.get_color_u32(imgui.Col_.button_hovered), 4.0)
        ui.tooltip(f"env {n} ({_lanes_of(s, n)}): {STAGES[env['stage']]}, "
                          f"out {env['out']:.2f} — click to open it")
    dl.add_rect(pos, imgui.ImVec2(pos.x + THUMB_W, pos.y + h), ui.u32(ui.LINE))
    _shape(dl, env, pos.x, pos.y + 2, THUMB_W, h - 4, THUMB_SAMPLES, 1.0, 2.5)
    imgui.push_font(ui._FONTS["micro"], ui.FONT_MICRO)
    dl.add_text(imgui.ImVec2(pos.x + THUMB_W + sp, pos.y + (h - ui.FONT_MICRO) / 2 - 1),
                ui.u32(ui.TEXT if hov else ui.DIM), f"env {n}")
    imgui.pop_font()
    bx = THUMB_W + sp + NAME_W
    _level_bar(dl, env["out"], pos.x + bx, pos.y, max(w - bx, 0.0), h)
    imgui.same_line(0, sp)
    if ui.arrow_button(f"##{p}.open", imgui.Dir.right) or hit:
        open_strip(panel, n)
    if imgui.is_item_hovered():
        ui.tooltip(f"Open env {n} (the open one folds)")
    imgui.pop_id()


def _level_bar(dl, out: float, x0: float, y0: float, w: float, h: float) -> None:
    pad = h * 0.25
    a, b = imgui.ImVec2(x0, y0 + pad), imgui.ImVec2(x0 + w, y0 + h - pad)
    dl.add_rect_filled(a, b, ui.u32(ui.LINE), 3.0)
    v = min(max(out, 0.0), 1.0)
    if v > 0:
        dl.add_rect_filled(a, imgui.ImVec2(x0 + w * v, b.y), ui.u32(ui.RED), 3.0)


# ---- the shape: drawn from the knobs, the dot from the voice ----

def segments(env: dict) -> tuple[float, float, float, float, float]:
    """The drawing's stage widths (A, H, D, S, R) in the voice's time
    units (`env` an envelope as the reading holds it): the sustain is a
    plateau a quarter as wide as the rest, none in one-shot (decay's end
    releases from the sustain level)."""
    a = max(env["attack"], 0.0)
    h = env["hold"] if env["hold"] > T_LO else 0.0
    d, r = max(env["decay"], 0.0), max(env["release"], 0.0)
    s = 0.0 if env["mode"] == ONE_SHOT else SUS_SHARE * (a + h + d + r)
    return a, h, d, s, r


def now_at(env: dict) -> float | None:
    """Where the voice is, in the drawing's time units; None at rest."""
    a, h, d, s, r = segments(env)
    st, p = env["stage"], env["p"]
    if st == ATTACK:
        return a * p
    if st == HOLD:
        return a + h * p
    if st == DECAY:
        return a + h + d * p
    if st == SUSTAIN:
        return a + h + d + s / 2
    if st == RELEASE:
        return a + h + d + s + r * p
    return None


def _shape(dl, env: dict, x0: float, y0: float, w: float, h: float, n: int,
           thick: float, dot: float) -> None:
    """The AHDSR polyline at the current knobs (peak = amount), and the
    live level as a red dot where the voice is."""
    a, hd, d, s, r = segments(env)
    total = a + hd + d + s + r
    if total <= 0.0:
        total = 1.0
    sx, sus, amt = w / total, env["sustain"], env["amount"]
    ca, cd, cr = (env["curve"] + env[k] for k in ("attack_curve", "decay_curve", "release_curve"))
    pts = [imgui.ImVec2(x0, y0 + h)]

    def y(level):
        return y0 + h * (1.0 - min(max(level * amt, 0.0), 1.0))
    for k in range(1, n + 1):
        f = k / n
        pts.append(imgui.ImVec2(x0 + sx * a * f, y(shape(f, ca))))
    t = a + hd
    pts.append(imgui.ImVec2(x0 + sx * t, y(1.0)))
    for k in range(1, n + 1):
        f = k / n
        pts.append(imgui.ImVec2(x0 + sx * (t + d * f), y(1.0 + (sus - 1.0) * shape(f, cd))))
    t += d + s
    pts.append(imgui.ImVec2(x0 + sx * t, y(sus)))
    for k in range(1, n + 1):
        f = k / n
        pts.append(imgui.ImVec2(x0 + sx * (t + r * f), y(sus * (1.0 - shape(f, cr)))))
    dl.add_polyline(pts, ui.u32(ui_lfo.WAVE), thick, 0)   # read late: ui_lfo → ui → ui_seq is a cycle
    at = now_at(env)
    if at is not None and env["stage"] != IDLE:
        dl.add_circle_filled(
            imgui.ImVec2(x0 + sx * at, y0 + h * (1.0 - min(max(env["out"], 0.0), 1.0))),
            dot, ui.u32(ui.RED))


def _scope(env: dict, height: float) -> bool:
    pos = imgui.get_cursor_screen_pos()
    dl = imgui.get_window_draw_list()
    x0, y0 = pos.x, pos.y
    dl.add_rect(imgui.ImVec2(x0, y0), imgui.ImVec2(x0 + SCOPE_W, y0 + height),
                ui.u32(ui.LINE))
    ym = y0 + 2 + (height - 4) * (1.0 - env["sustain"] * env["amount"])
    dl.add_line(imgui.ImVec2(x0, ym), imgui.ImVec2(x0 + SCOPE_W, ym), ui.u32(ui.LINE))
    _shape(dl, env, x0 + 2, y0 + 2, SCOPE_W - 4, height - 4, STAGE_SAMPLES, 1.2, 3.0)
    hit = imgui.invisible_button("##env.scope", imgui.ImVec2(SCOPE_W, height))
    if imgui.is_item_hovered():
        ui.tooltip(f"the shape at the knobs (peak {env['amount']:.2f}, sustain "
                          f"{env['sustain']:.2f}); the dot is the level now "
                          f"({env['out']:.2f}, {STAGES[env['stage']]}) — click to edit it large")
    return hit
