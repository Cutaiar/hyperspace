"""`tools/set_hands_look.py` over a current wired patch: a hands layer that
reaches no output gets the standard wires; one that reaches one is left as
it is."""

from __future__ import annotations

import copy

from hyperspace import graph as G
from tools import set_hands_look as T

SCENE = [{"from": "shape.1", "to": "scene.geometry"},
         {"from": "scene", "to": "output.all.image"}]


def _doc(*extra: dict) -> dict:
    return {"graph": {"frame": "wired", "nodes": [{"kind": "hands", "laid": "over"}],
                      "wires": [*SCENE, *extra]}}


def test_a_layer_that_reaches_nothing_gets_the_standard_wires():
    doc, added = T.wire_layer(_doc(), None)
    assert added == [f"{a} → {b}" for a, b in T.STANDARD_WIRES]
    assert T.LAYER in G.reaches(G.read_graph(doc["graph"]))


def test_a_layer_that_reaches_an_output_is_left_alone():
    doc = _doc(*({"from": a, "to": b} for a, b in T.STANDARD_WIRES))
    before = copy.deepcopy(doc)
    got, added = T.wire_layer(doc, None)
    assert added == [] and got == before
