"""The hidden edges are wires: the edge tables are gone."""

from __future__ import annotations

from hyperspace import graph as G


def test_the_edge_tables_are_gone():
    """Nothing reads an edge no wire says: the tables and their loop words
    are deleted, and loops are found over the drawn wires alone."""
    for name in ("HIDDEN_EDGES", "IMPLICIT_EDGES", "FRAME_EDGES", "LOOP_FRAME", "sink_loops"):
        assert not hasattr(G, name), name
