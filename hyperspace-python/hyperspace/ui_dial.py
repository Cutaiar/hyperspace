"""The rules a rotary control turns by: where a throw fraction points, a
log scale's ticks, a dead-zone detent, steps, wrapping, soft pickup, a
range window and a concentric pair's zones.

Pure: it imports nothing of the package and nothing of imgui's state, so
the panel's param knob (`ui_fields.knob`) and the knob lab (`ui_knobs`)
share it and it is tested without a frame.

A throw fraction `t` runs 0..1 over `SWEEP` radians: 0 bottom-left, ½
straight up, 1 bottom-right, clockwise on screen (y down). An endless
control has no stops: a whole turn is one throw (`turn_angle`).
"""

from __future__ import annotations

import math

SWEEP = 1.5 * math.pi     # radians a knob turns over its throw, the gap at the bottom


def clamp(t: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return min(max(t, lo), hi)


def angle(t: float, sweep: float = SWEEP) -> float:
    """The screen angle (radians, clockwise from +x, y down) of throw
    fraction `t`: 0 at the sweep's start bottom-left, 1 at its end
    bottom-right, ½ straight up. `t` outside 0–1 is clamped."""
    start = math.pi / 2 + (2 * math.pi - sweep) / 2
    return start + sweep * clamp(t)


def turn_angle(t: float) -> float:
    """The screen angle of an endless control at `t` turns: 0 straight up,
    a whole turn per unit, clockwise."""
    return -math.pi / 2 + 2 * math.pi * wrap(t)


def log_t(v: float, lo: float, hi: float) -> float:
    """`v` on a log taper from `lo` to `hi` as a throw fraction."""
    return clamp(math.log(max(v, lo) / lo) / math.log(hi / lo))


def log_v(t: float, lo: float, hi: float) -> float:
    """The value at throw fraction `t` of a log taper from `lo` to `hi`."""
    return lo * (hi / lo) ** clamp(t)


def ticks(lo: float, hi: float, least_gap: float = 0.15) -> list[tuple[float, bool]]:
    """The 1-2-5 values from `lo` to `hi` (and both ends; `lo` > 0), each
    with whether it carries a label: the ends first, then each decade that
    is at least `least_gap` of the throw from every label kept so far."""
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
