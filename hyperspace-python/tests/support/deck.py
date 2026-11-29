"""Helpers shared by the tests of the deck module."""

from __future__ import annotations

import numpy as np

from hyperspace import hands
from hyperspace.routing import Sources


def _feed(src: Sources, t: float) -> None:
    """One frame of what the rig's sources say, into `src`: the hands'
    lanes (named, as the adapter publishes them) and the pad's axes, each
    a slow wave of its own; the analyzer's lanes are the chain's."""
    from hyperspace import gamepad
    from hyperspace.hands.core import Layout

    if "hand" not in src.names:
        lay = Layout(hands.HandSettings.from_config({}).axes)
        src.labels["hand"], src.gates["hand"] = lay.names, lay.gates
        src.names["hand"] = lay.index
        gamepad.publish(src)
    n = len(src.names["hand"])
    src.feed("hand", 0.5 + 0.45 * np.sin(t * (1.0 + 0.13 * np.arange(n))))
    k = len(gamepad.LANES)
    src.feed("axis", 0.5 + 0.4 * np.cos(t * (0.7 + 0.11 * np.arange(k))))
