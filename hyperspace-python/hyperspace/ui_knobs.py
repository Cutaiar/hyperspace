"""Rotary knobs drawn on imgui's draw list, one function per kind.

Each knob is an `imgui.invisible_button` (``##<key>``, so the panel driver
finds it) with its picture drawn over it on the window's draw list. It is
drawn at the cursor, takes the room `footprint` says and leaves the cursor
under it. Every knob turns the same way:

- a vertical drag turns it, up to increase, a full throw over
  `ui.KNOB_THROW` px (⇧ held: `ui.FINE` as far);
- the mouse wheel over it nudges it a `NOTCH` (⇧: a tenth of that), and
  so do the ↑ / ↓ keys while the mouse is over it;
- a double-click returns it to its default;
- its tooltip names it and says its value.

The knobs hold no state of their own beyond a drag in progress (`_HELD`,
the unrounded position of a stepped knob) and the endless ring's last
direction (`_DIR`): a caller hands each its value and gets back
``(changed, value)``, or hands a small state object it updates in place.

The pure rules each knob turns by (`angle`, `log_t`, `ticks`, `detent`,
`snap`, `wrap`, `ring_index`, `catch`, `window`, `zone`) import nothing of
imgui's state, so they are tested without a frame.

Colours: `AMBER` a value the hand set, `CYAN` the modulation on it and
the effective value, `BLUE` a second param sharing a knob.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from imgui_bundle import imgui

from . import ui, ui_fields

AMBER = ui.CAUTION
CYAN = imgui.ImVec4(0.36, 0.84, 0.95, 1.0)
BLUE = imgui.ImVec4(0.52, 0.66, 1.0, 1.0)
CAP = imgui.ImVec4(0.15, 0.15, 0.17, 1.0)      # a knob's cap, a shade over the window
CAP_HOT = imgui.ImVec4(0.22, 0.22, 0.25, 1.0)

SWEEP = ui_fields.KNOB_SWEEP     # the throw's turn, the gap at the bottom, as the panel's own knob
START = math.pi / 2 + (2 * math.pi - SWEEP) / 2     # t = 0: bottom-left; clockwise from there
NOTCH = 0.02                     # a wheel notch or an arrow key, in throw fractions
TRACK_W = 0.14                   # a ring's stroke, in radii
TIP = "drag ↕ to turn  ·  ⇧ fine  ·  wheel or ↑↓ nudges  ·  double-click resets"


# ---------------------------------------------------------------- the rules

def clamp(t: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return min(max(t, lo), hi)


def angle(t: float, sweep: float = SWEEP) -> float:
    """The screen angle (radians, clockwise from +x, y down) of throw
    fraction `t`: 0 at the sweep's start bottom-left, 1 at its end
    bottom-right, ½ straight up. `t` outside 0–1 is clamped."""
    start = math.pi / 2 + (2 * math.pi - sweep) / 2
    return start + sweep * clamp(t)


def log_t(v: float, lo: float, hi: float) -> float:
    """`v` on a log taper from `lo` to `hi` as a throw fraction."""
    return clamp(math.log(max(v, lo) / lo) / math.log(hi / lo))


def log_v(t: float, lo: float, hi: float) -> float:
    """The value at throw fraction `t` of a log taper from `lo` to `hi`."""
    return lo * (hi / lo) ** clamp(t)


def ticks(lo: float, hi: float, least_gap: float = 0.15) -> list[tuple[float, bool]]:
    """The 1-2-5 values from `lo` to `hi` (and both ends), each with
    whether it carries a label: the ends first, then each decade that is
    at least `least_gap` of the throw from every label kept so far."""
    vals = {lo, hi}
    k = math.floor(math.log10(lo))
    while 10 ** k <= hi:
        for m in (1, 2, 5):
            v = m * 10 ** k
            if lo <= v <= hi:
                vals.add(float(v))
        k += 1
    out = sorted(vals)
    kept = [log_t(lo, lo, hi), log_t(hi, lo, hi)]
    labels = {lo, hi}
    for v in out:
        if v in labels or not math.isclose(math.log10(v) % 1, 0.0, abs_tol=1e-9):
            continue
        t = log_t(v, lo, hi)
        if all(abs(t - u) >= least_gap for u in kept):
            kept.append(t)
            labels.add(v)
    return [(v, v in labels) for v in out]


def hz_label(v: float) -> str:
    """A frequency as a tick says it: ``20``, ``500``, ``2k``, ``20k``."""
    return f"{v / 1000:g}k" if v >= 1000 else f"{v:.0f}"


def hz_text(v: float) -> str:
    """A frequency as a readout says it: ``440 Hz``, ``1.25 kHz``."""
    return f"{v / 1000:.3g} kHz" if v >= 1000 else f"{v:.0f} Hz"


def detent(raw: float, dz: float) -> float:
    """A bipolar value from its raw throw −1…1 with a dead zone `dz`
    about zero: 0 anywhere inside it, and the rest of the throw stretched
    to reach ±1 at the ends."""
    raw = clamp(raw, -1.0, 1.0)
    mag = max(0.0, abs(raw) - dz) / (1.0 - dz)
    return math.copysign(mag, raw) if mag else 0.0


def snap(t: float, n: int) -> int:
    """The nearest of `n` evenly spaced detents to throw fraction `t`."""
    return round(clamp(t) * (n - 1))


def step_t(i: int, n: int) -> float:
    """Detent `i` of `n` as a throw fraction."""
    return i / (n - 1) if n > 1 else 0.0


def wrap(v: float) -> float:
    """Where an endless value is within its turn, 0 ≤ … < 1."""
    return v - math.floor(v)


def ring_index(v: float, segments: int) -> int:
    """The segment of an endless ring of `segments` that value `v` (in
    turns) lights."""
    return math.floor(wrap(v) * segments) % segments


def catch(value: float, was: float, now: float, caught: bool, eps: float = 1e-3) -> bool:
    """Soft pickup: whether a hardware knob that moved from `was` to `now`
    holds `value`. Once caught it stays caught; it catches when it reaches
    the value or crosses it on the way."""
    return caught or abs(now - value) <= eps or (was - value) * (now - value) <= 0.0


def window(lo: float, hi: float, move: float, grow: float,
           least: float = 0.02) -> tuple[float, float]:
    """A range window `lo`–`hi` in 0–1 moved by `move` and widened by
    `grow`: its width kept between `least` and 1, then the whole window
    slid back inside 0–1, never squeezed."""
    w = clamp(hi - lo + grow, least, 1.0)
    c = clamp((lo + hi) / 2 + move, w / 2, 1.0 - w / 2)
    return c - w / 2, c + w / 2


def zone(dx: float, dy: float, inner_r: float) -> str:
    """Which ring of a concentric pair a point (`dx`, `dy`) from the centre
    is on: ``"inner"`` within `inner_r`, else ``"outer"``."""
    return "inner" if math.hypot(dx, dy) < inner_r else "outer"


# ---------------------------------------------------------------- the frame

@dataclass
class Turn:
    """What the hand did to a knob this frame. `dy` and `dx` are throw
    fractions (up and right positive) while it is held; `nudge` is wheel
    notches and arrow keys while the mouse is over it, in throw fractions."""

    active: bool
    hovered: bool
    dy: float
    dx: float
    nudge: float
    reset: bool


_HELD: dict[str, dict] = {}       # a drag in progress, by key: what the knob keeps unrounded
_DIR: dict[str, float] = {}        # an endless knob's last direction, by key


def unit() -> float:
    """The knobs' size unit: the current font's height, so they grow with the panel's type."""
    return imgui.get_font_size()


def footprint(r: float, margin: float = 0.0) -> float:
    """The side of the square a knob of radius `r` takes with `margin`
    round it for its labels."""
    return 2 * (r + margin)


def _turn(key: str, cx: float, cy: float, r: float) -> Turn:
    """The knob's item, a square of side 2`r` about (`cx`, `cy`), and what
    the hand did to it."""
    imgui.set_cursor_screen_pos(imgui.ImVec2(cx - r, cy - r))
    imgui.invisible_button(f"##{key}", imgui.ImVec2(2 * r, 2 * r))
    active, hovered = imgui.is_item_active(), imgui.is_item_hovered()
    io = imgui.get_io()
    fine = ui.FINE if io.key_shift else 1.0
    dy = dx = nudge = 0.0
    if active:
        dy = -io.mouse_delta.y / ui.KNOB_THROW * fine
        dx = io.mouse_delta.x / ui.KNOB_THROW * fine
    if hovered:
        imgui.set_item_key_owner(imgui.Key.mouse_wheel_y)      # the window does not scroll under it
        imgui.set_item_key_owner(imgui.Key.up_arrow)
        imgui.set_item_key_owner(imgui.Key.down_arrow)
        nudge = io.mouse_wheel * NOTCH * fine
        if imgui.is_key_pressed(imgui.Key.up_arrow, True):
            nudge += NOTCH * fine
        if imgui.is_key_pressed(imgui.Key.down_arrow, True):
            nudge -= NOTCH * fine
    reset = hovered and imgui.is_mouse_double_clicked(imgui.MouseButton_.left)
    if not active:
        _HELD.pop(key, None)
    return Turn(active, hovered, dy, dx, nudge, reset)


def _tip(t: Turn, label: str, said: str) -> None:
    if t.hovered and not t.active:
        ui.tooltip(f"{label}: {said}\n{TIP}")


def _leave(x: float, y: float, w: float, h: float) -> None:
    """Leave the cursor under the knob's room, as an item that size would."""
    imgui.set_cursor_screen_pos(imgui.ImVec2(x, y))
    imgui.dummy(imgui.ImVec2(w, h))


def _v(x: float, y: float) -> imgui.ImVec2:
    return imgui.ImVec2(x, y)


def _at(cx: float, cy: float, r: float, a: float) -> imgui.ImVec2:
    return imgui.ImVec2(cx + math.cos(a) * r, cy + math.sin(a) * r)


def _arc(dl, cx: float, cy: float, r: float, t0: float, t1: float, col, w: float) -> None:
    """A stroke along the throw from `t0` to `t1` (either order)."""
    a0, a1 = sorted((angle(t0), angle(t1)))
    if a1 - a0 < 1e-3:
        return
    dl.path_arc_to(_v(cx, cy), r, a0, a1, max(6, int((a1 - a0) * r / 3)))
    dl.path_stroke(ui.u32(col), thickness=w)


def _dashed(dl, cx: float, cy: float, r: float, t0: float, t1: float, col, w: float) -> None:
    """`_arc` broken into dashes about three strokes long."""
    a0, a1 = sorted((angle(t0), angle(t1)))
    step = max(3 * w / r, 0.12)
    a = a0
    while a < a1:
        b = min(a + step, a1)
        dl.path_arc_to(_v(cx, cy), r, a, b, 4)
        dl.path_stroke(ui.u32(col), thickness=w)
        a += 2 * step


def _cap(dl, cx: float, cy: float, r: float, t: float, col, hot: bool) -> None:
    """The cap inside the ring and its pointer at `t`."""
    dl.add_circle_filled(_v(cx, cy), r, ui.u32(CAP_HOT if hot else CAP), 32)
    dl.add_circle(_v(cx, cy), r, ui.u32(ui.LINE), 32, 1.0)
    a = angle(t)
    dl.add_line(_at(cx, cy, r * 0.25, a), _at(cx, cy, r * 0.92, a), ui.u32(col), max(2.0, r * 0.12))


def text_at(dl, x: float, y: float, s: str, col, ax: float = 0.5, ay: float = 0.5,
          face: str = "micro") -> imgui.ImVec2:
    """`s` in one of the panel's faces with its anchor (`ax`, `ay`, 0–1
    across its box) at (`x`, `y`); its size."""
    size = ui.FONT_MICRO if face == "micro" else ui.FONT_NUM
    imgui.push_font(ui._FONTS[face], size)
    try:
        ext = imgui.calc_text_size(s)
        dl.add_text(_v(round(x - ext.x * ax), round(y - ext.y * ay)), ui.u32(col), s)
        return ext
    finally:
        imgui.pop_font()


def _text_round(dl, cx: float, cy: float, r: float, a: float, s: str, col) -> None:
    """`s` just outside radius `r` at angle `a`, pushed out by half its box."""
    text_at(dl, cx + math.cos(a) * r, cy + math.sin(a) * r, s, col,
          0.5 - 0.5 * math.cos(a), 0.5 - 0.5 * math.sin(a))


def _ring(dl, cx: float, cy: float, r: float, col=None) -> None:
    _arc(dl, cx, cy, r, 0.0, 1.0, ui.LINE if col is None else col, r * TRACK_W)


def _origin(margin: float, r: float) -> tuple[float, float, float, float]:
    """The cursor's corner and the knob's centre for a knob `r` with `margin`."""
    p = imgui.get_cursor_screen_pos()
    return p.x, p.y, p.x + margin + r, p.y + margin + r


# ---------------------------------------------------------------- the knobs

def small(key: str, value: float, default: float, r: float, label: str = "",
          col=AMBER, said: str | None = None) -> tuple[bool, float]:
    """A plain unipolar knob for `value` in 0–1: the ring filled from its
    start, a pointer, no cap. The matrix's knob, and the satellite on a
    modulated one."""
    x, y, cx, cy = _origin(0.0, r)
    t = _turn(key, cx, cy, r)
    v = clamp(value + t.dy + t.nudge)
    if t.reset:
        v = default
    _tip(t, label or key, said if said is not None else f"{v:.2f}")
    dl = imgui.get_window_draw_list()
    ring = r * 0.82
    w = max(2.0, r * 0.2)
    _arc(dl, cx, cy, ring, 0.0, 1.0, ui.LINE, w)
    _arc(dl, cx, cy, ring, 0.0, v, col, w)
    a = angle(v)
    dl.add_line(_at(cx, cy, ring * 0.2, a), _at(cx, cy, ring, a),
                ui.u32(ui.TEXT if t.active or t.hovered else ui.DIM), max(1.5, r * 0.12))
    _leave(x, y, 2 * r, 2 * r)
    return v != value, v


def taper(key: str, hz: float, lo: float, hi: float, default: float, r: float,
          label: str = "frequency") -> tuple[bool, float]:
    """A frequency on a log taper `lo`–`hi`: the 270° ring filled from its
    low end, the pointer on a cap, and a tick per 1-2-5 value outside the
    ring, the decades labelled (`ticks`)."""
    margin = 1.5 * unit()
    x, y, cx, cy = _origin(margin, r)
    t = _turn(key, cx, cy, r)
    v = log_v(log_t(hz, lo, hi) + t.dy + t.nudge, lo, hi) if t.dy or t.nudge else hz
    if t.reset:
        v = default
    _tip(t, label, hz_text(v))
    dl = imgui.get_window_draw_list()
    tv = log_t(v, lo, hi)
    ring = r * 0.86
    w = r * TRACK_W
    _arc(dl, cx, cy, ring, 0.0, 1.0, ui.LINE, w)
    _arc(dl, cx, cy, ring, 0.0, tv, AMBER, w)
    for tick, named in ticks(lo, hi):
        a = angle(log_t(tick, lo, hi))
        out = r + (6.0 if named else 3.5)
        dl.add_line(_at(cx, cy, r + 1.5, a), _at(cx, cy, out, a),
                    ui.u32(ui.DIM if named else ui.FAINT), 1.5 if named else 1.0)
        if named:
            _text_round(dl, cx, cy, out + 2, a, hz_label(tick),
                        AMBER if abs(log_t(tick, lo, hi) - tv) < 0.02 else ui.FAINT)
    _cap(dl, cx, cy, ring - w, tv, ui.TEXT, t.active or t.hovered)
    side = footprint(r, margin)
    _leave(x, y, side, side)
    return v != hz, v


@dataclass
class Detent:
    """A bipolar knob's state: its raw throw −1…1, where a drag adds up,
    and the dead zone about 0. Its value is `detent(raw, dz)`."""

    raw: float = 0.0
    dz: float = 0.12

    @property
    def value(self) -> float:
        return detent(self.raw, self.dz)


def bipolar(key: str, st: Detent, r: float, label: str = "pan") -> bool:
    """A bipolar knob, −1…1 with 0 straight up: the fill runs from 12
    o'clock either way, the dead zone (`Detent.dz`) holds it at 0 so the
    neutral is easy to land, and the notch at the top lights while it is
    there. A double-click puts it at 0."""
    margin = 0.6 * unit()
    x, y, cx, cy = _origin(margin, r)
    t = _turn(key, cx, cy, r)
    was = st.value
    st.raw = clamp(st.raw + 2 * (t.dy + t.nudge), -1.0, 1.0)
    if t.reset:
        st.raw = 0.0
    v = st.value
    _tip(t, label, f"{v:+.2f}" if v else "0 (centre)")
    dl = imgui.get_window_draw_list()
    ring = r * 0.86
    w = r * TRACK_W
    _arc(dl, cx, cy, ring, 0.0, 1.0, ui.LINE, w)
    half = st.dz / 2               # the dead zone, drawn on the raw throw it takes
    _arc(dl, cx, cy, r + 3, 0.5 - half, 0.5 + half, ui.FAINT, 2.0)
    tv = (v + 1) / 2
    _arc(dl, cx, cy, ring, 0.5, tv, AMBER, w)
    top = angle(0.5)
    lit = v == 0.0
    dl.add_line(_at(cx, cy, r + 1, top), _at(cx, cy, r + 7, top),
                ui.u32(AMBER if lit else ui.FAINT), 3.0 if lit else 1.5)
    if lit:
        dl.add_circle_filled(_at(cx, cy, r + 9.5, top), 2.5, ui.u32(AMBER), 12)
    _cap(dl, cx, cy, ring - w, tv, ui.TEXT, t.active or t.hovered)
    side = footprint(r, margin)
    _leave(x, y, side, side)
    return v != was


def modulated(key: str, base: float, depth: float, effective: float, default: float,
              r: float, label: str = "amount") -> tuple[bool, float]:
    """A base the hand sets under modulation: the amber pointer is the base,
    the translucent cyan arc the span the modulation can reach (base ±
    `depth`, clamped to the throw), the cyan dot on the ring the effective
    value now. The hand turns the base only; depth is another control's."""
    margin = 0.4 * unit()
    x, y, cx, cy = _origin(margin, r)
    t = _turn(key, cx, cy, r)
    v = clamp(base + t.dy + t.nudge)
    if t.reset:
        v = default
    _tip(t, label, f"base {v:.2f}  ·  effective {effective:.2f}  ·  depth ±{depth:.2f}")
    dl = imgui.get_window_draw_list()
    ring = r * 0.86
    w = r * TRACK_W
    _arc(dl, cx, cy, ring, 0.0, 1.0, ui.LINE, w)
    span = imgui.ImVec4(CYAN.x, CYAN.y, CYAN.z, 0.32)
    _arc(dl, cx, cy, ring, v - depth, v + depth, span, w * 2.2)
    _arc(dl, cx, cy, ring, 0.0, v, imgui.ImVec4(AMBER.x, AMBER.y, AMBER.z, 0.55), w * 0.5)
    _cap(dl, cx, cy, ring - w * 1.6, v, AMBER, t.active or t.hovered)
    dl.add_circle_filled(_at(cx, cy, ring, angle(effective)), max(3.0, w * 1.1), ui.u32(CYAN), 16)
    side = footprint(r, margin)
    _leave(x, y, side, side)
    return v != base, v


def stepped(key: str, index: int, names: list[str], default: int, r: float,
            label: str = "mode") -> tuple[bool, int]:
    """A selector with a detent per name, each name printed round the knob
    at its angle, the one chosen lit. A drag adds up unrounded and the knob
    snaps to the nearest detent; a wheel notch or an arrow is one detent."""
    n = len(names)
    margin = 2.6 * unit()
    x, y, cx, cy = _origin(margin, r)
    t = _turn(key, cx, cy, r)
    i = index
    if t.active:
        held = _HELD.setdefault(key, {"t": step_t(index, n)})
        held["t"] = clamp(held["t"] + t.dy * 2)    # a detent every throw / (n − 1) / 2
        i = snap(held["t"], n)
    if t.nudge:
        i = int(clamp(i + (1 if t.nudge > 0 else -1), 0, n - 1))
    if t.reset:
        i = default
    _tip(t, label, names[i])
    dl = imgui.get_window_draw_list()
    ring = r * 0.86
    w = r * TRACK_W
    _arc(dl, cx, cy, ring, 0.0, 1.0, ui.LINE, w)
    for k, name in enumerate(names):
        a = angle(step_t(k, n))
        on = k == i
        dl.add_circle_filled(_at(cx, cy, r + 4, a), 3.0 if on else 2.0,
                             ui.u32(AMBER if on else ui.FAINT), 12)
        _text_round(dl, cx, cy, r + 12, a, name, AMBER if on else ui.DIM)
    _arc(dl, cx, cy, ring, 0.0, step_t(i, n), AMBER, w)
    _cap(dl, cx, cy, ring - w, step_t(i, n), ui.TEXT, t.active or t.hovered)
    side = footprint(r, margin)
    _leave(x, y, side, side)
    return i != index, i


def endless(key: str, turns: float, default: float, r: float, segments: int = 24,
            label: str = "encoder") -> tuple[bool, float]:
    """An encoder with no stops: `turns` runs without bound, a full throw
    one turn. A ring of `segments` LEDs lights the head (`ring_index`) and
    a trail behind it that fades the way it came, so the ring says which
    way it last went."""
    margin = 0.4 * unit()
    x, y, cx, cy = _origin(margin, r)
    t = _turn(key, cx, cy, r)
    d = t.dy + t.nudge
    v = turns + d
    if t.reset:
        v = default
    if d:
        _DIR[key] = 1.0 if d > 0 else -1.0
    _tip(t, label, f"{v:+.2f} turns")
    dl = imgui.get_window_draw_list()
    head = ring_index(v, segments)
    way = _DIR.get(key, 1.0)
    trail = {(head - int(way) * k) % segments: 0.55 ** k for k in range(1, 6)}
    gap = 0.18 * 2 * math.pi / segments
    ring = r * 0.86
    w = r * TRACK_W * 1.3
    for s in range(segments):
        a0 = -math.pi / 2 + 2 * math.pi * s / segments + gap / 2
        a1 = a0 + 2 * math.pi / segments - gap
        if s == head:
            col = CYAN
        elif s in trail:
            col = imgui.ImVec4(CYAN.x, CYAN.y, CYAN.z, 0.15 + 0.6 * trail[s])
        else:
            col = ui.LINE
        dl.path_arc_to(_v(cx, cy), ring, a0, a1, 4)
        dl.path_stroke(ui.u32(col), thickness=w)
    dl.add_circle_filled(_v(cx, cy), ring - w * 1.2, ui.u32(CAP_HOT if t.active or t.hovered else CAP), 32)
    a = -math.pi / 2 + 2 * math.pi * wrap(v)
    dl.add_circle_filled(_at(cx, cy, (ring - w * 1.2) * 0.7, a), max(2.0, r * 0.08), ui.u32(ui.TEXT), 12)
    side = footprint(r, margin)
    _leave(x, y, side, side)
    return v != turns, v


@dataclass
class Pickup:
    """Soft pickup: `value` the param, `hw` where the hardware knob is,
    `caught` whether the knob holds the value. Recalling a value lets go
    of it (`recall`); the knob follows again once it reaches or crosses it
    (`catch`)."""

    value: float = 0.5
    hw: float = 0.5
    caught: bool = True

    def recall(self, value: float) -> None:
        self.value = value
        self.caught = abs(self.hw - value) <= 1e-3

    def move(self, hw: float) -> None:
        hw = clamp(hw)
        self.caught = catch(self.value, self.hw, hw, self.caught)
        self.hw = hw
        if self.caught:
            self.value = hw


def pickup(key: str, st: Pickup, r: float, label: str = "soft pickup") -> bool:
    """A knob that stands in for a hardware knob under soft pickup: the drag
    moves the hardware (the hollow dot and its pointer), the amber pointer
    is the value. While the two are apart a dashed arc spans the gap the
    hardware has to travel."""
    margin = 0.4 * unit()
    x, y, cx, cy = _origin(margin, r)
    t = _turn(key, cx, cy, r)
    was = st.value
    if t.dy or t.nudge:
        st.move(st.hw + t.dy + t.nudge)
    if t.reset:
        st.move(st.value)
    _tip(t, label, f"value {st.value:.2f}  ·  hardware {st.hw:.2f}"
         + ("" if st.caught else "  ·  not caught"))
    dl = imgui.get_window_draw_list()
    ring = r * 0.86
    w = r * TRACK_W
    _arc(dl, cx, cy, ring, 0.0, 1.0, ui.LINE, w)
    _arc(dl, cx, cy, ring, 0.0, st.value, AMBER, w)
    if not st.caught:
        _dashed(dl, cx, cy, r + 4, st.hw, st.value, ui.DIM, 2.0)
    _cap(dl, cx, cy, ring - w, st.value, AMBER, t.active or t.hovered)
    a = angle(st.hw)
    dl.add_line(_at(cx, cy, r * 0.3, a), _at(cx, cy, ring - w, a), ui.u32(ui.DIM), 1.5)
    dl.add_circle(_at(cx, cy, ring, a), max(3.5, w * 1.2), ui.u32(ui.TEXT), 16, 2.0)
    side = footprint(r, margin)
    _leave(x, y, side, side)
    return st.value != was


def concentric(key: str, outer: float, inner: float, defaults: tuple[float, float], r: float,
               labels: tuple[str, str] = ("gain", "smoothing")) -> tuple[bool, float, float]:
    """Two params on one knob: the outer ring the first (amber), the inner
    cap the second (blue). Each has its own hit zone (`zone`): a drag,
    wheel or double-click acts on the one it began over."""
    margin = 0.4 * unit()
    x, y, cx, cy = _origin(margin, r)
    t = _turn(key, cx, cy, r)
    inner_r = r * 0.55
    m = imgui.get_mouse_pos()
    over = zone(m.x - cx, m.y - cy, inner_r)
    if t.active:
        over = _HELD.setdefault(key, {"zone": over})["zone"]
    o, i = outer, inner
    d = t.dy + t.nudge
    if over == "outer":
        o = clamp(o + d)
        if t.reset:
            o = defaults[0]
    else:
        i = clamp(i + d)
        if t.reset:
            i = defaults[1]
    if t.hovered and not t.active:
        name = labels[0] if over == "outer" else labels[1]
        ui.tooltip(f"{labels[0]} {o:.2f}  ·  {labels[1]} {i:.2f}\n"
                   f"over the {'ring' if over == 'outer' else 'cap'}: turns {name}\n{TIP}")
    dl = imgui.get_window_draw_list()
    ring = r * 0.86
    w = r * TRACK_W
    hot_o = (t.hovered or t.active) and over == "outer"
    hot_i = (t.hovered or t.active) and over == "inner"
    _arc(dl, cx, cy, ring, 0.0, 1.0, ui.FAINT if hot_o else ui.LINE, w)
    _arc(dl, cx, cy, ring, 0.0, o, AMBER, w)
    a = angle(o)
    dl.add_circle_filled(_at(cx, cy, ring, a), w * 0.9, ui.u32(ui.TEXT), 12)
    dl.add_circle_filled(_v(cx, cy), inner_r, ui.u32(CAP_HOT if hot_i else CAP), 32)
    _arc(dl, cx, cy, inner_r * 0.78, 0.0, 1.0, ui.LINE, w * 0.8)
    _arc(dl, cx, cy, inner_r * 0.78, 0.0, i, BLUE, w * 0.8)
    b = angle(i)
    dl.add_line(_at(cx, cy, inner_r * 0.15, b), _at(cx, cy, inner_r * 0.78, b), ui.u32(ui.TEXT), 2.0)
    side = footprint(r, margin)
    _leave(x, y, side, side)
    return (o, i) != (outer, inner), o, i


def range_window(key: str, lo: float, hi: float, defaults: tuple[float, float], r: float,
                 label: str = "range") -> tuple[bool, float, float]:
    """A range `lo`–`hi` in 0–1 on one knob: a vertical drag (or the wheel)
    moves the window, a horizontal drag widens it (right) or narrows it
    (left); it never leaves the throw (`window`)."""
    margin = 0.4 * unit()
    x, y, cx, cy = _origin(margin, r)
    t = _turn(key, cx, cy, r)
    a, b = window(lo, hi, t.dy + t.nudge, t.dx) if t.dy or t.dx or t.nudge else (lo, hi)
    if t.reset:
        a, b = defaults
    _tip(t, label, f"{a:.2f} – {b:.2f}\ndrag ↔ to widen or narrow")
    dl = imgui.get_window_draw_list()
    ring = r * 0.86
    w = r * TRACK_W
    _arc(dl, cx, cy, ring, 0.0, 1.0, ui.LINE, w)
    _arc(dl, cx, cy, ring, a, b, AMBER, w * 1.6)
    for end in (a, b):
        u = angle(end)
        dl.add_line(_at(cx, cy, ring - w * 1.6, u), _at(cx, cy, ring + w * 1.6, u), ui.u32(ui.TEXT), 2.0)
    _cap(dl, cx, cy, ring - w * 1.8, (a + b) / 2, AMBER, t.active or t.hovered)
    side = footprint(r, margin)
    _leave(x, y, side, side)
    return (a, b) != (lo, hi), a, b
