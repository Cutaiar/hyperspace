"""Helpers the graph json tests share with other test modules."""

from __future__ import annotations

from hyperspace import graph as G


class Stub:
    """What `GraphSection.attach` hands the wiring to (a renderer)."""

    def __init__(self):
        self.wiring, self.ghost_states = G.EMPTY, {}
