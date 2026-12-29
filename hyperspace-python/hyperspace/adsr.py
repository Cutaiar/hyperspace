"""The curve every stage of an AHDSR envelope travels along: the function
the envelope (`envelope`) runs on and the panel's drawing of it (`ui_seq`)
both read. A pure leaf: it imports nothing."""

from __future__ import annotations

# the modifiers' curve exponent (modifiers.CURVE_POW), copied: a leaf imports nothing
CURVE_POW = 4.0


def shape(x: float, curve: float) -> float:
    """How far a stage x ∈ [0, 1] of the way through has travelled, at
    `curve` −1…1: ``x ** CURVE_POW ** curve``."""
    x = 0.0 if x < 0.0 else min(x, 1.0)
    c = -1.0 if curve < -1.0 else min(curve, 1.0)
    return x ** (CURVE_POW ** c)
