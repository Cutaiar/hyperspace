"""Rigs for the graph-section tests: a wiring in the old words, without its
run, and a stand-in for what a graph section attaches its wiring to."""

from __future__ import annotations

from dataclasses import replace

from wiredframe import unwired

from hyperspace import graph as G


def _old(w: G.Wiring) -> G.Wiring:
    """The old-words wiring a landed wiring says (every load lands a wired
    frame, read back by its round trip, `graphmigrate.unwired`, from the
    section the wiring was read from, so these tests keep asking what the
    frame is in those words). A wiring of no wired frame is itself."""

    if not w.wired:
        return w
    nodes = [{"kind": "hands", **({"draw": w.draw} if w.draw != "solid" else {}),
              **({"laid": w.blend} if w.blend != "over" else {})}]
    nodes += [{"kind": "hands", "instance": h.n, **({"draw": h.draw} if h.draw != "solid"
                                                    else {})} for h in w.extra]
    nodes += [{"kind": "effect", "file": e.file, **({"instance": e.n} if e.n != 1 else {}),
               e.where[0]: e.where[1]} for e in w.placed]
    nodes += [c.to_json() for c in w.composites]
    assert not w.slots                     # an effect's slot is no old word
    section = {"frame": "wired", "nodes": nodes, "wires": [x.to_json() for x in w.wires]}
    got = unwired(section)
    assert got is not None, section
    return G.read_graph(got[0]).wiring()


def _bare(w: G.Wiring) -> G.Wiring:
    """`w` without its run (every loaded patch carries its run as wires,
    `Wiring.run`; these tests are about the rest), in the old words
    (`_old`)."""
    return replace(_old(w), run=None)


class Stub:
    """What `GraphSection.attach` hands the wiring to (a renderer)."""

    def __init__(self):
        self.wiring, self.ghost_states = G.Wiring(), {}
