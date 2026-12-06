"""The hidden edges are wires: the edge tables are gone, and the OUTPUT
page's hands through the effects on a depth-laid frame wires its
composite's depth."""

from __future__ import annotations

import frame_runs

from hyperspace import framewords as W
from hyperspace import graph as G


def test_the_edge_tables_are_gone():
    """Nothing reads an edge no wire says: the tables and their loop words
    are deleted, and loops are found over the drawn wires alone."""
    for name in ("HIDDEN_EDGES", "IMPLICIT_EDGES", "FRAME_EDGES", "LOOP_FRAME", "sink_loops"):
        assert not hasattr(G, name), name


def test_through_on_a_depth_laid_frame_wires_its_composites_depth():
    spec = G.read_graph(frame_runs.section("acid.1", laid="depth"))
    import _eq  # TEMP-EQ

    from tools.migration import graphmigrate as M  # TEMP-EQ
    _eq.same(M.seven({"values": {}, "graph": {"nodes": [{"kind": "hands", "laid": "depth"}], "wires": [{"from": "frame", "to": "acid.1.image"}, {"from": "acid.1", "to": "fx.image"}]}}, {})[0]["graph"], spec)  # TEMP-EQ
    got = W.through_wires(spec, 1)
    comp = next(e for e in got if e.get("kind") == "composite")
    assert comp["blend"] == "depth"
    name = "composite.1" if comp.get("instance", 1) == 1 else f"composite.{comp['instance']}"
    assert {"from": "scene.depth", "to": f"{name}.depth"} in got
