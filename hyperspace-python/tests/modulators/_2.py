"""Shared envelope helpers for the envelope tests of this part."""

from hyperspace.envelope import Envelope


def env(**kw):
    """Linear, round numbers: attack 1, hold 0.5, decay 1, sustain 0.5, release 2."""
    base = {"attack": 1.0, "hold": 0.5, "decay": 1.0, "sustain": 0.5, "rel": 2.0, "curve": 0.0}
    base.update(kw)
    return Envelope(**base)
