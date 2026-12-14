"""The knob lab: a window of rotary knob prototypes (`ui_knobs`), to try
them in the app beside the faders they could stand in for.

Shown while `ui.knob_lab` is on (the SYSTEM section's switch). Its
values are its own: no param, no route, nothing saved; they start over
each launch and when the lab's state is reset. Nothing here draws or
changes a param's control. The switch is turned off through the panel's
client (`ui_client`), as a command.

  `window`   the lab, its own movable window, drawn each frame (Panel._draw)
  `Lab`      what the knobs are set to, kept on the panel as ``_knob_lab``
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from imgui_bundle import imgui

from . import ui, ui_client, ui_knobs
from .surface import Command
from .ui_knobs import Detent, Pickup

MODES = ["off", "sine", "tri", "saw", "square", "noise"]
RECALLS = (0.82, 0.18, 0.55)    # what Recall puts the soft pickup's value to, in turn
LFO_HZ = 0.35                   # the modulated knob's own sine
DEPTH_MAX = 0.5                 # the satellite's full turn: ± half the throw
ROWS = ("Low", "Mid", "High")
COLS = ("Gain", "Attack", "Release")
BANDS = 6
BAND_KNOBS = ("f", "q", "trim", "exp", "trn", "pre", "post", "atk", "dec", "thr")
SWITCH = "ui.knob_lab"          # the switch that shows the lab
LABEL = "Knob lab"              # …and its label


@dataclass
class Lab:
    """Every lab knob's value."""

    hz: float = 1000.0
    pan: Detent = field(default_factory=Detent)
    base: float = 0.45
    depth: float = 0.18
    mode: int = 1
    turns: float = 0.0
    pick: Pickup = field(default_factory=Pickup)
    recalled: int = 0
    gain: float = 0.7
    smooth: float = 0.3
    lo: float = 0.25
    hi: float = 0.6
    matrix: list[float] = field(default_factory=lambda: [0.5] * (len(ROWS) * len(COLS)))
    bands: list[float] = field(default_factory=lambda: [0.5] * (BANDS * len(BAND_KNOBS)))


def lab_of(panel) -> Lab:
    lab = panel.__dict__.get("_knob_lab")
    if not isinstance(lab, Lab):
        lab = panel._knob_lab = Lab()
    return lab


def declare(panel, r) -> None:
    """`ui.knob_lab`, the switch that shows the lab."""
    r.toggle(SWITCH, LABEL,
             lambda: bool(getattr(panel, "knob_lab", False)),
             lambda on: setattr(panel, "knob_lab", bool(on)), group="ui",
             persist=False, modulatable=False,
             tip="Rotary knob prototypes in a window of their own, to try against the "
                 "faders. The lab's knobs are its own: they change no param.")


def switch(panel) -> None:
    """The lab's switch on the SYSTEM section's row of switches."""
    client = ui_client.of(panel)
    if client is not None and client.entry(SWITCH) is not None:
        ui.beside(ui.check_w(LABEL))
        panel._check(SWITCH)


def window(panel) -> None:
    """The lab, while `ui.knob_lab` is on: a movable window, kept in front
    of the panel as the Poi window is; its × turns the switch off."""
    if not getattr(panel, "knob_lab", False):
        return
    em = ui_knobs.unit()
    io = imgui.get_io()
    imgui.set_next_window_pos(imgui.ImVec2(io.display_size.x / 2, io.display_size.y / 2),
                              imgui.Cond_.first_use_ever, imgui.ImVec2(0.5, 0.5))
    imgui.set_next_window_size(imgui.ImVec2(min(62 * em, io.display_size.x - 24),
                                            min(56 * em, io.display_size.y - 24)),
                               imgui.Cond_.first_use_ever)
    opened, shown = imgui.begin("Knob lab", True, imgui.WindowFlags_.no_collapse
                                | imgui.WindowFlags_.no_focus_on_appearing
                                | imgui.WindowFlags_.no_saved_settings)
    try:
        if not imgui.is_popup_open("", imgui.PopupFlags_.any_popup_id):
            try:
                imgui.internal.bring_window_to_display_front(imgui.internal.get_current_window())
            except Exception:  # noqa: BLE001, S110 — an imgui without the internal call
                pass
        if opened:
            _body(panel, lab_of(panel), em)
    finally:
        imgui.end()
    if not shown:
        client = ui_client.of(panel)
        if client is not None and client.entry(SWITCH) is not None:
            client.send(Command("set", SWITCH, {"on": False}), label="knob lab closed")
        panel.knob_lab = False


def _title(n: int, s: str) -> None:
    imgui.text_colored(ui.TEXT, f"{n}. {s}")


def _note(s: str) -> None:
    imgui.push_text_wrap_pos(0.0)
    imgui.text_colored(ui.FAINT, s)
    imgui.pop_text_wrap_pos()


def _readout(s: str, col=None) -> None:
    """A value centred under its knob in the readout face."""
    _centre(ui._readout_width(s))
    ui._readout(s, ui.TEXT if col is None else col)


def _centre(w: float) -> None:
    """Move the cursor so an item `w` wide stands centred in the cell."""
    avail = imgui.get_content_region_avail().x
    if avail > w:
        imgui.set_cursor_pos_x(imgui.get_cursor_pos_x() + (avail - w) / 2)


def _body(panel, lab: Lab, em: float) -> None:
    r = 2.0 * em
    if imgui.button("Reset lab##knoblab.reset"):
        panel._knob_lab = Lab()
        lab = panel._knob_lab
    imgui.same_line()
    imgui.text_colored(ui.FAINT, ui_knobs.TIP)
    flags = (imgui.TableFlags_.borders_inner_v | imgui.TableFlags_.borders_inner_h
             | imgui.TableFlags_.sizing_stretch_same | imgui.TableFlags_.pad_outer_x)
    if imgui.begin_table("##knoblab.grid", 4, flags):
        for n, cell in enumerate((_taper, _bipolar, _modulated, _stepped,
                                  _endless, _pickup, _concentric, _range), start=1):
            imgui.table_next_column()
            imgui.push_id(f"cell{n}")
            cell(lab, n, r, em)
            imgui.pop_id()
            imgui.dummy(imgui.ImVec2(0, 0.4 * em))
        imgui.end_table()
    imgui.dummy(imgui.ImVec2(0, 0.6 * em))
    _matrix(lab, em)
    imgui.dummy(imgui.ImVec2(0, 0.6 * em))
    _band_matrix(lab, em)


def _taper(lab: Lab, n: int, r: float, em: float) -> None:
    _title(n, "Arc with taper scale")
    _centre(ui_knobs.footprint(r, 1.5 * em))
    _, lab.hz = ui_knobs.taper("knoblab.taper", lab.hz, 20.0, 20000.0, 1000.0, r)
    _readout(ui_knobs.hz_text(lab.hz), ui_knobs.AMBER)
    _note("Log taper 20 Hz–20 kHz; ticks and labels in real units.")


def _bipolar(lab: Lab, n: int, r: float, em: float) -> None:
    _title(n, "Bipolar, centre detent")
    _centre(ui_knobs.footprint(r, 0.6 * em))
    ui_knobs.bipolar("knoblab.bipolar", lab.pan, r)
    v = lab.pan.value
    _readout("centre" if v == 0 else f"{v:+.2f}", ui_knobs.AMBER if v == 0 else None)
    _note(f"Fills from 12 o'clock; a dead zone of {lab.pan.dz:.0%} of each side holds 0.")


def _modulated(lab: Lab, n: int, r: float, em: float) -> None:
    _title(n, "Base → effective")
    sat = 0.9 * em
    _centre(ui_knobs.footprint(r, 0.4 * em) + sat * 2 + 0.6 * em)
    eff = ui_knobs.clamp(lab.base + lab.depth * math.sin(2 * math.pi * LFO_HZ * imgui.get_time()))
    x0 = imgui.get_cursor_screen_pos()
    _, lab.base = ui_knobs.modulated("knoblab.mod", lab.base, lab.depth, eff, 0.45, r)
    end = imgui.get_cursor_screen_pos()
    side = ui_knobs.footprint(r, 0.4 * em)
    imgui.set_cursor_screen_pos(imgui.ImVec2(x0.x + side + 0.6 * em, x0.y + side - 2 * sat))
    _, d = ui_knobs.small("knoblab.mod.depth", lab.depth / DEPTH_MAX, 0.36, sat, "depth",
                          ui_knobs.BLUE, f"±{lab.depth:.2f}")
    lab.depth = d * DEPTH_MAX
    imgui.set_cursor_screen_pos(end)
    _readout(f"{lab.base:.2f} → {eff:.2f}", ui_knobs.CYAN)
    _note("Amber: the base you set. Cyan: the span (base ± depth) and the live value. "
          "The small knob sets depth.")


def _stepped(lab: Lab, n: int, r: float, em: float) -> None:
    _title(n, "Stepped selector")
    _centre(ui_knobs.footprint(r, 2.6 * em))
    _, lab.mode = ui_knobs.stepped("knoblab.stepped", lab.mode, MODES, 1, r)
    _readout(MODES[lab.mode], ui_knobs.AMBER)
    _note(f"{len(MODES)} detents; a drag snaps to the nearest.")


def _endless(lab: Lab, n: int, r: float, em: float) -> None:
    _title(n, "Endless encoder")
    _centre(ui_knobs.footprint(r, 0.4 * em))
    _, lab.turns = ui_knobs.endless("knoblab.endless", lab.turns, 0.0, r)
    _readout(f"{lab.turns:+.2f} turns  ·  zoom ×{2 ** lab.turns:.3g}")
    _note("No stops. 24 LEDs: the head and a trail the way it last turned.")


def _pickup(lab: Lab, n: int, r: float, em: float) -> None:
    _title(n, "Soft pickup")
    _centre(ui_knobs.footprint(r, 0.4 * em))
    ui_knobs.pickup("knoblab.pickup", lab.pick, r)
    st = lab.pick
    if imgui.button("Recall a value##knoblab.recall"):
        st.recall(RECALLS[lab.recalled % len(RECALLS)])
        lab.recalled += 1
    imgui.same_line()
    ui._readout(f"{st.value:.2f}", ui_knobs.AMBER)
    if st.caught:
        imgui.text_colored(ui.DIM, "caught: the knob holds the value")
    else:
        way = "up" if st.value > st.hw else "down"
        imgui.text_colored(ui.CAUTION, f"waiting: turn {way} past {st.value:.2f}")
    _note("Hollow dot: the hardware knob. Amber: the value.")


def _concentric(lab: Lab, n: int, r: float, em: float) -> None:
    _title(n, "Concentric pair")
    _centre(ui_knobs.footprint(r, 0.4 * em))
    _, lab.gain, lab.smooth = ui_knobs.concentric("knoblab.pair", lab.gain, lab.smooth,
                                                  (0.7, 0.3), r)
    ui._readout(f"gain {lab.gain:.2f}", ui_knobs.AMBER)
    imgui.same_line()
    ui._readout(f"smooth {lab.smooth:.2f}", ui_knobs.BLUE)
    _note("Ring: gain. Cap: smoothing. Each its own hit zone.")


def _range(lab: Lab, n: int, r: float, em: float) -> None:
    _title(n, "Range window")
    _centre(ui_knobs.footprint(r, 0.4 * em))
    _, lab.lo, lab.hi = ui_knobs.range_window("knoblab.range", lab.lo, lab.hi, (0.25, 0.6), r)
    _readout(f"{lab.lo:.2f} – {lab.hi:.2f}", ui_knobs.AMBER)
    _note("Drag ↕ moves the window, drag ↔ widens or narrows it.")


def _matrix(lab: Lab, em: float) -> None:
    """Nine values as a 3 × 3 matrix of small knobs, and the same nine as a
    bank of vertical sliders beside it."""
    _title(9, "Knob matrix vs fader bank")
    r = 1.1 * em
    pitch = 2 * r + 1.6 * em
    label_w = 3.2 * em
    dl = imgui.get_window_draw_list()
    p = imgui.get_cursor_screen_pos()
    head = 1.2 * em
    for c, name in enumerate(COLS):
        ui_knobs.text_at(dl, p.x + label_w + c * pitch + pitch / 2, p.y + head / 2, name, ui.DIM)
    for row, rname in enumerate(ROWS):
        y = p.y + head + row * pitch
        ui_knobs.text_at(dl, p.x, y + pitch / 2, rname, ui.DIM, ax=0.0)
        for c in range(len(COLS)):
            k = row * len(COLS) + c
            imgui.set_cursor_screen_pos(imgui.ImVec2(p.x + label_w + c * pitch + (pitch - 2 * r) / 2,
                                                     y + (pitch - 2 * r) / 2))
            _, lab.matrix[k] = ui_knobs.small(f"knoblab.m.{k}", lab.matrix[k], 0.5, r,
                                              f"{rname} {COLS[c].lower()}")
            ui_knobs.text_at(dl, p.x + label_w + c * pitch + pitch / 2, y + pitch - 0.45 * em,
                           f"{lab.matrix[k]:.2f}", ui.FAINT)
    grid_w = label_w + len(COLS) * pitch
    grid_h = head + len(ROWS) * pitch
    # the fader bank: the same nine, a slider each, grouped by band
    sx = p.x + grid_w + 2.5 * em
    sw = 1.4 * em
    sh = grid_h - 1.6 * em
    for k in range(len(lab.matrix)):
        row, c = divmod(k, len(COLS))
        x = sx + k * (sw + 0.35 * em) + row * 0.9 * em
        if c == 0:
            ui_knobs.text_at(dl, x, p.y + head / 2, ROWS[row], ui.DIM, ax=0.0)
        imgui.set_cursor_screen_pos(imgui.ImVec2(x, p.y + head))
        _, lab.matrix[k] = imgui.v_slider_float(f"##knoblab.s.{k}", imgui.ImVec2(sw, sh),
                                                lab.matrix[k], 0.0, 1.0, "")
        if imgui.is_item_hovered():
            ui.tooltip(f"{ROWS[row]} {COLS[c].lower()}: {lab.matrix[k]:.2f}")
        ui_knobs.text_at(dl, x + sw / 2, p.y + head + sh + 0.6 * em, COLS[c][0], ui.FAINT)
    imgui.set_cursor_screen_pos(imgui.ImVec2(p.x, p.y + grid_h))
    imgui.dummy(imgui.ImVec2(grid_w, 0.2 * em))
    _note("The same nine values: knobs left, the panel's plain vertical sliders right.")


def _band_matrix(lab: Lab, em: float) -> None:
    """The band strip's density as knobs: a row per band, a knob per band param."""
    imgui.text_colored(ui.TEXT, f"   At the band strip's density: {BANDS} bands × {len(BAND_KNOBS)}")
    r = 0.75 * em
    pitch = 2 * r + 1.0 * em
    label_w = 3.6 * em
    head = 1.1 * em
    dl = imgui.get_window_draw_list()
    p = imgui.get_cursor_screen_pos()
    for c, name in enumerate(BAND_KNOBS):
        ui_knobs.text_at(dl, p.x + label_w + c * pitch + pitch / 2, p.y + head / 2, name, ui.DIM)
    for b in range(BANDS):
        y = p.y + head + b * pitch
        ui_knobs.text_at(dl, p.x, y + pitch / 2, f"band {b + 1}", ui.DIM, ax=0.0)
        for c, name in enumerate(BAND_KNOBS):
            k = b * len(BAND_KNOBS) + c
            imgui.set_cursor_screen_pos(imgui.ImVec2(p.x + label_w + c * pitch + (pitch - 2 * r) / 2,
                                                     y + (pitch - 2 * r) / 2))
            _, lab.bands[k] = ui_knobs.small(f"knoblab.b.{k}", lab.bands[k], 0.5, r,
                                             f"band {b + 1} {name}")
    imgui.set_cursor_screen_pos(imgui.ImVec2(p.x, p.y + head + BANDS * pitch))
    imgui.dummy(imgui.ImVec2(label_w + len(BAND_KNOBS) * pitch, 0.2 * em))
