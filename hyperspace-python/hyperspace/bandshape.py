"""A band's shape: where it listens, as numbers alone.

A band is (f, q): f the geometric centre in Hz, q = f / (hi − lo). Its edges
are derived (`edges`, and back again `centre_q`); f and q keep to
`F_LO`..`F_HI` and `Q_LO`..`Q_HI`. A band weighs the spectrum by one of
`CURVES`, shaped in log frequency about the centre with the edges as its
half-power points (TRI: zero at the edges; RECT: every bin between them).
`weighting` rasterises a band's curve on any frequency axis, peak 1.

A leaf: numpy and the standard library only, so the analyzer and the panel
both read one spelling of these rules."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

F_LO, F_HI = 20.0, 20000.0     # centre frequency range, Hz
Q_LO, Q_HI = 0.1, 20.0         # from ten octaves wide to a sliver
N_MAX = 16                     # an analyzer's bands, at most
BUTTER_ORDER = 4
KNEE = 1.25                    # where a band's soft ceiling starts to bend
CEIL = 2.6                     # a band's asymptotic ceiling, fader output

_SQRT_2LN2 = math.sqrt(2 * math.log(2))


def edges(f: float, q: float) -> tuple[float, float]:
    """(lo, hi) Hz of a band with centre f and Q; hi − lo = f / q, lo·hi = f²."""
    h = 1 / (2 * q)
    r = math.sqrt(1 + h * h)
    return f * (r - h), f * (r + h)


def centre_q(lo: float, hi: float) -> tuple[float, float]:
    """The inverse of `edges`: geometric centre and f / bandwidth."""
    f = math.sqrt(lo * hi)
    return f, f / (hi - lo)


def width_oct(q: float) -> float:
    """Octaves between the edges of a band of Q `q`."""
    return 2.0 * math.asinh(1.0 / (2.0 * q)) / math.log(2.0)


# a curve maps x (octaves from the centre) and hw (half-width in octaves,
# the edges) to a weight in [0, 1]; vectorised over x

def _cv_rect(x, hw):
    return np.where(np.abs(x) <= hw, 1.0, 0.0)


def _cv_tri(x, hw):
    return np.maximum(0.0, 1 - np.abs(x) / hw)


def _cv_gauss(x, hw):
    return np.exp(-0.5 * (x / (hw / _SQRT_2LN2)) ** 2)   # half power at the edges


def _cv_butter(x, hw):
    return 1 / (1 + (np.abs(x) / hw) ** (2 * BUTTER_ORDER))


@dataclass(frozen=True)
class Curve:
    tag: str
    name: str
    f: Callable[[np.ndarray, float], np.ndarray] = field(repr=False)


# A curve's tag is an enum option's words on screen, and it is also what a
# saved layout holds. `curve_index` reads a tag in any case, so "RECT" in an
# old layout still loads.
CURVES = [
    Curve("rect", "Rectangular — every bin between the edges, equally", _cv_rect),
    Curve("tri", "Triangular — full at the centre, zero at the edges", _cv_tri),
    Curve("gauss", "Gaussian — half power at the edges, soft skirts", _cv_gauss),
    Curve("butter", "Butterworth — flat top, 4th-order skirts, half power at the edges",
          _cv_butter),
]
RECT = 0


def curve_index(c) -> int:
    """A curve tag (any case), a Curve or an index → index into CURVES."""
    if isinstance(c, Curve):
        return CURVES.index(c)
    if isinstance(c, str):
        # case-folded on both sides, so the match is case-insensitive
        tags = [cv.tag.lower() for cv in CURVES]
        return tags.index(c.lower())
    i = int(c)
    if not 0 <= i < len(CURVES):
        raise ValueError(f"no curve {c}")
    return i


def weighting(curve: int, freqs, f: float, q: float) -> np.ndarray:
    """Curve `curve`'s weight for a band at (f, q), rasterised on the frequency
    axis `freqs` (Hz), peak 1. RECT is compared in Hz, so the edges
    themselves are inside."""
    lo, hi = edges(float(f), float(q))
    fx = np.maximum(np.asarray(freqs, dtype=float), 1e-9)
    if curve == RECT:
        return ((fx >= lo) & (fx <= hi)).astype(float)
    return np.asarray(CURVES[curve].f(np.log2(fx / f), math.log2(hi / f)), dtype=float)
