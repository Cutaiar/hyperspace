"""The analyzer node in a patch's graph: read and written as an entry by its
analyzer id, refused in words where it is malformed, never part of the picture
the graph builds, and drawn on the GRAPH page without fault."""

from __future__ import annotations

import pytest
from support.ui_shell import frame
from support.ui_shell import rig as shell_rig  # noqa: F401

from hyperspace import audio
from hyperspace import graph as G

WIRED = {"frame": "wired", "wires": [{"from": "shape.1", "to": "scene.geometry"},
                                     {"from": "scene", "to": "output.all.image"}]}


def with_nodes(*nodes):
    return {**WIRED, "nodes": list(nodes)}


@pytest.fixture()
def rig(shell_rig):  # noqa: F811
    return shell_rig


def test_an_analyzer_entry_reads_and_writes_by_its_id():
    e = {"kind": "analyzer", "id": "bass", "source": "in", "taps": [13, [14, 0.5]],
         "name": "Bass"}
    spec = G.read_graph(with_nodes(e))
    (a,) = spec.analyzers
    assert (a.id, a.source, a.taps, a.name) == ("bass", "in", ((13, 1.0), (14, 0.5)), "Bass")
    assert spec.to_json()["nodes"] == [{"kind": "analyzer", "id": "bass", "source": "in",
                                        "taps": [[13, 1.0], [14, 0.5]], "name": "Bass"}]
    assert G.read_graph(spec.to_json()) == spec
    bare = G.read_graph(with_nodes({"kind": "analyzer", "id": "analyzer"})).analyzers[0]
    assert (bare.source, bare.taps, bare.name) == ("audio", ((1, 1.0),), "")


@pytest.mark.parametrize("entry, words", [
    ({"id": "2"}, "never only digits"),
    ({"id": "sel"}, "desk's analyzer controls"),
    ({"id": "a.b"}, "no '.'"),
    ({}, "needs an id"),
    ({"id": "bass", "taps": [0]}, "a number from 1"),
    ({"id": "bass", "taps": [[1, "x"]]}, "gain is a number"),
    ({"id": "bass", "source": ""}, "source"),
    ({"id": "bass", "instance": 2}, "no key 'instance'"),
])
def test_a_malformed_analyzer_entry_refuses_the_section_in_words(entry, words):
    with pytest.raises(G.GraphError, match=words):
        G.read_graph(with_nodes({"kind": "analyzer", **entry}))


def test_two_analyzer_nodes_of_one_id_refuse_the_section():
    with pytest.raises(G.GraphError, match="two analyzer nodes 'bass'"):
        G.read_graph(with_nodes({"kind": "analyzer", "id": "bass"},
                                {"kind": "analyzer", "id": "bass", "taps": [2]}))


@pytest.mark.parametrize("ident", ["bass", "analyzer", "kick2", "a:b", "x y", "a@b", "7", "",
                                   "ctl", "reload", "low_mid"])
def test_the_graphs_id_rule_is_the_engines(ident):
    assert (G.analyzer_id_refusal(ident) is None) == (audio.id_refusal(ident) is None)


@pytest.mark.parametrize("raw", [None, 3, [1, 2], [[5, 0.0]], [(2, 2)], [0], [True], [[1, "a"]]])
def test_the_graphs_taps_rule_is_the_engines(raw):
    try:
        want = tuple(audio.parse_taps(raw))
    except (ValueError, TypeError):
        want = None
    try:
        got = G.analyzer_taps(raw)
    except ValueError:
        got = None
    assert got == want


def test_an_analyzer_node_builds_nothing_of_the_picture():
    """The wiring, the frame's words and the render graph's key are what they
    are without it: no golden can move."""
    plain = G.read_graph(WIRED)
    held = G.read_graph(with_nodes({"kind": "analyzer", "id": "bass"}))
    assert held.wiring() == plain.wiring()
    assert G.graph_words(held) == G.graph_words(plain)


def test_the_graph_page_draws_a_patch_that_holds_one(rig):
    gs = rig.loaded_patch.graph
    spec = G.read_graph(with_nodes({"kind": "analyzer", "id": "bass", "taps": [13, 14]}))
    gs.land(spec, spec.to_json())
    for _ in range(3):
        frame(rig.panel, "graph")
    assert gs.spec.analyzers[0].id == "bass"
