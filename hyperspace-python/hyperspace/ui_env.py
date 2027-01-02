"""The envelope editor: one envelope's shape with a handle on every point,
and the drawer over the canvas that holds it.

`editor(panel, env, n, w, h)` draws envelope n (`env` as the panel's client
reads it) and writes its params: a white handle drags a stage's time (and the
peak's `amount` or the `sustain` level), a red dot bends one stage. Every
write is a `set` on a registry param, a drag one gesture and so one undo
step, and each handle carries its param's menu, so Learn reaches it. The
handles sit at the bases; where a modulator moves the shape, what it sounds
like is drawn faint behind.

`drawer(panel)` is that editor over the canvas's foot, for the envelope last
opened by `open_drawer`. Like ui_seq it keeps no state but the panel's: the
open envelope (`panel._env_open`) and the time scale a drag holds
(`panel._env_scale`)."""

from __future__ import annotations

import math
from itertools import pairwise

from imgui_bundle import imgui

from . import ui, ui_client, ui_fields, ui_kit, ui_lfo
from .adsr import CURVE_POW, shape
from .modspec import ENV_GROUP, IDLE, ONE_SHOT, SUSTAIN, T_HI, T_LO
from .surface import Command

KNOB_COLS = 4
KNOBS = (("attack", "attack"), ("hold", "hold"), ("decay", "decay"), ("sustain", "sustain"),
         ("release", "release"), ("curve", "curve"), ("amount", "amount"), ("velocity", "velocity"))
GRAPH_MIN_W = 360.0   # px: a narrower shape puts the knobs under it
GRAPH_STACKED_H = 150.0
SIDE_W = 270.0        # the column of choices
COLUMN_GAP = 28.0     # between the shape, the knobs and the choices
CHOICE_GAP = 6.0
KNOB_ROW_GAP = 8.0
SUS_SHARE = 0.25      # the sustain plateau's width, of the other stages
ROOM = 1.15           # the time axis past the shape's end, to drag into
SAMPLES = 32          # per curved stage
HANDLE_R = 7.0        # a point's handle
BEND_R = 4.5          # a bend's dot
GRAB = 22.0           # a handle's hit box
BENDS = ("attack_curve", "decay_curve", "release_curve")
KEYS = ("attack", "hold", "decay", "sustain", "release", "curve", "amount", *BENDS)
HOT = imgui.ImVec4(1.0, 0.45, 0.45, 1.0)
GHOST = imgui.ImVec4(0.55, 0.55, 0.60, 0.45)
WAIT = imgui.ImVec4(0.95, 0.80, 0.25, 1.0)     # where an open gate waits
GROUND = imgui.ImVec4(0.05, 0.05, 0.063, 1.0)


def open_drawer(panel, n: int | None) -> None:
    panel._env_open = n
    panel._env_scale = None


def times(v: dict) -> tuple[float, float, float, float]:
    """(attack, hold, decay, release) as drawn: hold's knob bottom is 0."""
    hold = v["hold"] if v["hold"] > T_LO else 0.0
    return v["attack"], hold, v["decay"], v["release"]


def span(v: dict, one_shot: bool) -> float:
    """The time the graph's width stands for at `v`'s knobs."""
    total = sum(times(v))
    return ROOM * total * (1.0 if one_shot else 1.0 + SUS_SHARE)


def bend_for(travelled: float) -> float:
    """The curve at which a stage has `travelled` that far half way through
    (`adsr.shape` inverted at x = 0.5)."""
    g = min(max(travelled, 0.5 ** CURVE_POW), 0.5 ** (1.0 / CURVE_POW))
    return math.log(math.log(g) / math.log(0.5), CURVE_POW)


class _Plot:
    """Time and level ↔ pixels."""

    def __init__(self, x0: float, y0: float, w: float, h: float, scale: float):
        self.x0, self.y0, self.w, self.h, self.scale = x0, y0, w, h, scale

    def x(self, t: float) -> float:
        return self.x0 + self.w * t / self.scale

    def y(self, level: float) -> float:
        return self.y0 + self.h * (1.0 - min(max(level, 0.0), 1.0))

    def at(self, t: float, level: float) -> imgui.ImVec2:
        return imgui.ImVec2(self.x(t), self.y(level))

    def time(self, px: float) -> float:
        return (px - self.x0) / self.w * self.scale

    def level(self, py: float) -> float:
        return min(max(1.0 - (py - self.y0) / self.h, 0.0), 1.0)


def stages(v: dict, one_shot: bool, scale: float) -> list[tuple[float, float, float, float, float]]:
    """The shape as (t0, t1, level0, level1, curve), one for each of attack,
    hold, decay, sustain and release."""
    a, h, d, r = times(v)
    peak = v["amount"]
    low = v["sustain"] * peak
    s = 0.0 if one_shot else SUS_SHARE * scale / ROOM / (1.0 + SUS_SHARE)
    c = v["curve"]
    return [(0.0, a, 0.0, peak, c + v["attack_curve"]),
            (a, a + h, peak, peak, 0.0),
            (a + h, a + h + d, peak, low, c + v["decay_curve"]),
            (a + h + d, a + h + d + s, low, low, 0.0),
            (a + h + d + s, a + h + d + s + r, low, 0.0, c + v["release_curve"])]


def _mid(stage) -> tuple[float, float]:
    t0, t1, a, b, c = stage
    return (t0 + t1) / 2, a + (b - a) * shape(0.5, c)


def _points(plot: _Plot, segs) -> list:
    pts = [plot.at(0.0, 0.0)]
    for t0, t1, a, b, c in segs:
        for k in range(1, SAMPLES + 1):
            f = k / SAMPLES
            pts.append(plot.at(t0 + (t1 - t0) * f, a + (b - a) * shape(f, c)))
    return pts


def _write(panel, key: str, values: dict) -> None:
    """This frame's write of drag `key`: the params in `values`, one gesture."""
    c = ui_client.of(panel)
    if c is not None:
        c.drag(key, *(Command("set", pid, {"value": x}) for pid, x in values.items()),
               label="shape envelope")


def _handle(panel, pid: str, at: imgui.ImVec2, radius: float, colour, tip: str) -> bool:
    """A grab point for `pid`: True while it is being dragged."""
    a = panel._view(pid)
    imgui.set_cursor_screen_pos(imgui.ImVec2(at.x - GRAB / 2, at.y - GRAB / 2))
    imgui.invisible_button(f"##{pid}.handle", imgui.ImVec2(GRAB, GRAB))
    hot = imgui.is_item_hovered() or imgui.is_item_active()
    if imgui.is_item_hovered() and not imgui.is_item_active():
        ui.tooltip(tip)
    panel._ctx(a, ".handle")
    panel._learn_frame(a)
    dl = imgui.get_window_draw_list()
    if radius >= HANDLE_R:
        dl.add_circle_filled(at, radius + (2 if hot else 0), ui.u32(GROUND))
        dl.add_circle(at, radius + (2 if hot else 0), ui.u32(HOT if hot else colour), 0, 2.0)
    else:
        dl.add_circle_filled(at, radius + (2 if hot else 0), ui.u32(HOT if hot else colour))
    return imgui.is_item_active() and imgui.is_mouse_dragging(0, 1.0)


def editor(panel, env: dict, n: int, w: float, h: float) -> None:
    p = f"{ENV_GROUP}.{n}"
    base = {k: float(panel._view(f"{p}.{k}").base) for k in KEYS}
    one_shot = int(env["mode"]) == ONE_SHOT
    pos = imgui.get_cursor_screen_pos()
    # the scale is held while a button is down, so a drag does not move the axis
    scale = getattr(panel, "_env_scale", None)
    if scale is None or not imgui.is_mouse_down(0):
        scale = panel._env_scale = max(span(base, one_shot), 0.05)
    pad = HANDLE_R + 3
    plot = _Plot(pos.x + pad, pos.y + pad, w - 2 * pad, h - 2 * pad, scale)
    dl = imgui.get_window_draw_list()
    dl.add_rect_filled(pos, imgui.ImVec2(pos.x + w, pos.y + h), ui.u32(GROUND), 6.0)
    for k in range(1, 8):
        x = plot.x0 + plot.w * k / 8
        dl.add_line(imgui.ImVec2(x, pos.y), imgui.ImVec2(x, pos.y + h), ui.u32(ui.LINE))
    for k in range(1, 4):
        y = plot.y0 + plot.h * k / 4
        dl.add_line(imgui.ImVec2(pos.x, y), imgui.ImVec2(pos.x + w, y), ui.u32(ui.LINE))
    dl.push_clip_rect(pos, imgui.ImVec2(pos.x + w, pos.y + h), True)
    segs = stages(base, one_shot, scale)
    rides = {k: env[k] for k in KEYS}
    if any(abs(rides[k] - base[k]) > 1e-4 for k in KEYS):
        dl.add_polyline(_points(plot, stages(rides, one_shot, scale)), ui.u32(GHOST), 1.5, 0)
    line = _points(plot, segs)
    fill = imgui.ImVec4(ui.RED.x, ui.RED.y, ui.RED.z, 0.16)
    floor = plot.y(0.0)
    flags = dl.flags        # no soft edges between the slices: they add up to stripes
    dl.flags = flags & ~int(imgui.ImDrawListFlags_.anti_aliased_fill)
    for a, b in pairwise(line):
        if b.x > a.x:
            dl.add_quad_filled(a, b, imgui.ImVec2(b.x, floor), imgui.ImVec2(a.x, floor), ui.u32(fill))
    dl.flags = flags
    dl.add_polyline(line, ui.u32(ui_lfo.WAVE), 2.5, 0)
    attack, hold, decay, _sus, release = segs
    if not one_shot:                                  # where an open gate waits
        x = plot.x(decay[1])
        for y in range(int(pos.y), int(pos.y + h), 9):
            dl.add_line(imgui.ImVec2(x, y), imgui.ImVec2(x, y + 4), ui.u32(WAIT))
    _dot(dl, plot, env, segs)
    dl.pop_clip_rect()

    mouse = imgui.get_io().mouse_pos
    t, level = plot.time(mouse.x), plot.level(mouse.y)

    def seconds(x: float, lo: float = T_LO) -> float:
        return min(max(x, lo), T_HI)

    # the bends first, so a point's handle wins where the two overlap
    for key, stage, name in (("attack_curve", attack, "attack"), ("decay_curve", decay, "decay"),
                             ("release_curve", release, "release")):
        _t0, _t1, a, b, _c = stage
        if abs(b - a) < 0.02:
            continue
        if _handle(panel, f"{p}.{key}", plot.at(*_mid(stage)), BEND_R, ui.RED,
                   f"drag to bend the {name}"):
            _write(panel, f"{p}.{key}", {f"{p}.{key}": bend_for((level - a) / (b - a)) - base["curve"]})
    if _handle(panel, f"{p}.attack", plot.at(attack[1], attack[3]), HANDLE_R, ui.TEXT,
               "drag: attack time ↔, peak amount ↕"):
        _write(panel, f"{p}.peak", {f"{p}.attack": seconds(t), f"{p}.amount": level})
    if _handle(panel, f"{p}.hold", plot.at(hold[1] if hold[1] > hold[0] else hold[0] + scale * 0.02,
                                            hold[3]), HANDLE_R, ui.TEXT, "drag ↔: hold time"):
        _write(panel, f"{p}.hold", {f"{p}.hold": seconds(t - hold[0])})
    corner = {f"{p}.decay": seconds(t - decay[0])}
    if base["amount"] > 0:
        corner[f"{p}.sustain"] = min(level / base["amount"], 1.0)
    if _handle(panel, f"{p}.sustain", plot.at(decay[1], decay[3]), HANDLE_R,
               ui.TEXT if one_shot else WAIT, "drag: decay time ↔, sustain level ↕"):
        _write(panel, f"{p}.corner", corner)
    if _handle(panel, f"{p}.release", plot.at(release[1], 0.0), HANDLE_R, ui.TEXT,
               "drag ↔: release time"):
        _write(panel, f"{p}.release", {f"{p}.release": seconds(t - release[0])})
    imgui.set_cursor_screen_pos(pos)
    imgui.dummy(imgui.ImVec2(w, h))


def _dot(dl, plot: _Plot, env: dict, segs) -> None:
    """The voice now: a line at its place in time, a dot at its level."""
    st = env["stage"]
    if st == IDLE:
        return
    k = st - 1                                        # the stages after idle are `segs`' five
    t0, t1 = segs[k][0], segs[k][1]
    t = (t0 + t1) / 2 if st == SUSTAIN else t0 + (t1 - t0) * min(max(env["p"], 0.0), 1.0)
    x = plot.x(t)
    dl.add_line(imgui.ImVec2(x, plot.y(1.0)), imgui.ImVec2(x, plot.y(0.0)), ui.u32(ui.RED), 1.0)
    dl.add_circle_filled(plot.at(t, env["out"]), 5.0, ui.u32(ui.RED))


def drawer(panel) -> None:
    """Shape, knobs, choices, left to right and one height; where the canvas
    is too narrow for that, the shape on a line of its own above the rest."""
    n = getattr(panel, "_env_open", None)
    c = ui_client.of(panel)
    s = None if c is None or n is None else c.sequencer()
    free = getattr(panel, "canvas_free", None)
    if s is None or n is None or n not in s["envs"]["ids"] or free is None:
        return
    env = next(v for v in s["envs"]["voices"] if v["id"] == n)
    x, y, w, h = free
    pad = 14.0
    rows = len(KNOBS) // KNOB_COLS
    knobs_w = KNOB_COLS * ui.KNOB_COL
    body_h = rows * ui_fields.knob_upright_h() + (rows - 1) * KNOB_ROW_GAP
    beside = w - 2 * (pad + COLUMN_GAP) - knobs_w - SIDE_W >= GRAPH_MIN_W
    height = min(2 * pad + body_h + (0.0 if beside else GRAPH_STACKED_H + KNOB_ROW_GAP), h)
    imgui.set_next_window_pos(imgui.ImVec2(x, y + h - height), imgui.Cond_.always)
    imgui.set_next_window_size(imgui.ImVec2(w, height), imgui.Cond_.always)
    imgui.push_style_var(imgui.StyleVar_.window_padding, imgui.ImVec2(pad, pad))
    imgui.begin("##envdrawer", None, imgui.WindowFlags_.no_decoration | imgui.WindowFlags_.no_move
                | imgui.WindowFlags_.no_saved_settings)
    imgui.pop_style_var()
    o = imgui.get_cursor_screen_pos()
    inner = imgui.get_content_region_avail().x
    if beside:
        gw, top = inner - knobs_w - SIDE_W - 2 * COLUMN_GAP, o.y
        editor(panel, env, n, gw, body_h)
        kx = o.x + gw + COLUMN_GAP
        _rule(kx - COLUMN_GAP / 2, o.y, body_h)
    else:
        editor(panel, env, n, inner, GRAPH_STACKED_H)
        kx, top = o.x, o.y + GRAPH_STACKED_H + KNOB_ROW_GAP
    sx = kx + knobs_w + COLUMN_GAP
    _rule(sx - COLUMN_GAP / 2, top, body_h)
    imgui.set_cursor_screen_pos(imgui.ImVec2(kx, top))
    knobs(panel, f"{ENV_GROUP}.{n}", knobs_w)
    _side(panel, s, env, n, (sx, top, min(SIDE_W, o.x + inner - sx), body_h))
    imgui.set_cursor_screen_pos(o)
    imgui.dummy(imgui.ImVec2(inner, height - 2 * pad))
    imgui.end()


def _rule(x: float, y: float, h: float) -> None:
    imgui.get_window_draw_list().add_line(imgui.ImVec2(x, y), imgui.ImVec2(x, y + h),
                                          ui.u32(ui.LINE))


def _side(panel, s: dict, env: dict, n: int, rect) -> None:
    """Which envelope at the top, its choices in the middle, the gate at the
    foot: one column, every control its full width."""
    p = f"{ENV_GROUP}.{n}"
    x, y, w, h = rect
    ids = s["envs"]["ids"]
    lanes = [str(k + 1) for k, lane in enumerate(s["lanes"]) if lane["env"] == n]
    fires = f"lane {','.join(lanes)}" if lanes else "no lane"
    imgui.set_cursor_screen_pos(imgui.ImVec2(x, y))
    ui._micro(f"envelope {n}")
    imgui.set_cursor_screen_pos(imgui.ImVec2(x + ui._micro_width(f"envelope {n}") + 8, y))
    ui._micro(fires, ui.FAINT)
    head = ui_fields.head_h()
    imgui.set_cursor_screen_pos(imgui.ImVec2(x + w - 20, y - 2))
    if imgui.invisible_button("##envd.close", imgui.ImVec2(20, head + 4)):
        open_drawer(panel, None)
    hot = imgui.is_item_hovered()
    if hot:
        ui.tooltip("close the envelope editor")
    ui_fields.text(imgui.get_window_draw_list(), x + w - 14, y - 2, head + 4, "×", "ui",
                   ui.FONT_BASE + 4, ui.TEXT if hot else ui.DIM)
    tabs_y = y + head + 8
    foot_y = y + h - ui.FIELD_ROW_H
    cells = (w - 2 * CHOICE_GAP) / 3
    choices_h = head + 4 + ui.FIELD_ROW_H
    choices_y = tabs_y + ui.FIELD_ROW_H + (foot_y - tabs_y - ui.FIELD_ROW_H - choices_h) / 2
    gate = panel._view(f"{p}.gate")
    if not ui_kit.ready():
        imgui.set_cursor_screen_pos(imgui.ImVec2(x, tabs_y))
        for i in ids:
            if ui.lit_chip(f"{i}##envd.{i}", i == n):
                open_drawer(panel, i)
            imgui.same_line()
        for k, key in enumerate(("mode", "sync", "retrig")):
            imgui.set_cursor_screen_pos(imgui.ImVec2(x + k * (cells + CHOICE_GAP), choices_y))
            panel._combo(f"{p}.{key}", cells)
        imgui.set_cursor_screen_pos(imgui.ImVec2(x, foot_y))
        imgui.button("hold to play##envd.play", imgui.ImVec2(w, ui.FIELD_ROW_H))
        _hold(panel, gate)
        return
    k = ui_kit.begin(panel)
    with ui_kit.mod("uictx").chrome(k):
        hit, _w = ui_kit.mod("interact").tabs(
            k, "envd.tabs", x, tabs_y, ui.FIELD_ROW_H, [str(i) for i in ids], ids.index(n),
            keys=[f"envd.{i}" for i in ids], w=w)
        if hit is not None:
            open_drawer(panel, ids[hit])
        for j, (key, label) in enumerate((("mode", "mode"), ("sync", "time"),
                                          ("retrig", "retrig"))):
            ui_fields.labelled(panel, k, f"{p}.{key}",
                               (x + j * (cells + CHOICE_GAP), choices_y, cells, choices_h), label)
        ui_kit.mod("comp_button").ui_button(
            k, "envd.play", x, foot_y, w, ui.FIELD_ROW_H, "hold to play",
            variant="default" if env["held"] else "secondary", size=ui_fields.BUTTON_SIZE)
        _hold(panel, gate)


def _hold(panel, gate) -> None:
    """The last item, held, holds the gate open."""
    if imgui.is_item_activated():
        panel._set(gate, {"on": True})
    if imgui.is_item_deactivated():
        panel._set(gate, {"on": False})
    panel._ctx(gate)


def knobs(panel, p: str, w: float) -> None:
    """The knobs in their grid, on the kit; sliders where the kit is off."""
    cw, ch = w / KNOB_COLS, ui_fields.knob_upright_h()
    rows = len(KNOBS) // KNOB_COLS
    if not ui_kit.ready():
        imgui.begin_group()
        for key, label in KNOBS:
            imgui.set_next_item_width(w - 80)
            panel.half(f"{p}.{key}", label, label_w=64.0)
        imgui.end_group()
        return
    k = ui_kit.begin(panel)
    at = imgui.get_cursor_screen_pos()
    with ui_kit.mod("uictx").chrome(k):
        for i, (key, label) in enumerate(KNOBS):
            row, col = divmod(i, KNOB_COLS)
            ui_fields.knob_upright(panel, k, f"{p}.{key}",
                                   (at.x + col * cw, at.y + row * (ch + KNOB_ROW_GAP), cw, ch), label)
    ui_kit.end_block((at.x, at.y, w, rows * ch + (rows - 1) * KNOB_ROW_GAP))
