"""Who holds what as this Mac's store remembers it."""

from __future__ import annotations

from hyperspace import machinestore
from hyperspace.players import KEY


def players_held(machine):
    """The players the store under `machine` holds (its ``meta.players``); None for none."""
    return machinestore.read(machine, machinestore.META).get(KEY)
