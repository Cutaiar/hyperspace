"""Helpers the ghost tests share with other test modules."""

from __future__ import annotations

from types import SimpleNamespace as NS

from fake_hands import hand

from hyperspace.hands.leapwire import skeleton

W, H = 480, 320


def both(left="open", right="fist") -> dict:
    return {"left": skeleton(hand("left", left, (-90.0, 210.0, 0.0))),
            "right": skeleton(hand("right", right, (90.0, 200.0, 10.0)))}


def tracker(skel=None, mode="desktop") -> NS:
    """What the Ghost reads of a HandsIO: the skeletons present, the mode."""
    return NS(skeleton=both() if skel is None else skel, cfg={"mode": mode})
