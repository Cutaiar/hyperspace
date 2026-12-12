"""What a client reads of the effect nodes: one node as its file declares it,
its file's error and whether the faces draw; and where every effect's paths
end on the deck's loaded graph, in the strip's words."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from hyperspace import graph as G
from hyperspace.fx import FxState
from hyperspace.surface import ClientsDevice, Refusal, Surface
from hyperspace.surface import effects as E
from hyperspace.surface.refusal import NO_NODE
from hyperspace.ui_client import PanelClient
from hyperspace.view import ShapeState


@pytest.fixture(scope="module")
def fx():
    st = FxState()
    st.set_node_counts({})      # every file's node 1
    return st


def _deck(fx, *, error=lambda n: "", nodes=None, spec=None, renderer=True):
    chain = SimpleNamespace(state=fx, error=error)
    return SimpleNamespace(
        reg=None, learn=None, table=None,
        renderer=SimpleNamespace(fx=chain) if renderer else None,
        view=SimpleNamespace(nodes=nodes or {}),
        loaded_patch=SimpleNamespace(graph=SimpleNamespace(spec=spec, epoch=0)))


def _wired(fx, *wires, nodes=("colour",)):
    return G.read_graph({"frame": "wired",
                         "nodes": [{"kind": "effect", "file": n} for n in nodes],
                         "wires": [{"from": a, "to": b} for a, b in wires]},
                        effects=set(fx.specs))


def test_an_effect_is_its_files_words_params_and_pads_and_is_json(fx):
    api = Surface(deck=_deck(fx))
    got = api.effect(api.hello("phone"), "colour.1")
    assert json.loads(json.dumps(got)) == got
    spec = fx.specs["colour.1"]
    assert (got["name"], got["file"], got["label"], got["tip"]) == (
        "colour.1", spec.name, spec.label, spec.tip)
    assert [p["key"] for p in got["params"]] == [p.key for p in spec.params]
    assert got["pads"] == [{"keys": ["hue", "saturation", "value"], "label": "HSV"}]
    assert got["error"] == "" and got["faces"] is True


def test_a_choice_param_says_its_names(fx):
    api = Surface(deck=_deck(fx))
    got = api.effect(api.hello("phone"), "palette.1")
    mode = next(p for p in got["params"] if p["key"] == "mode")
    assert mode["choices"] == list(next(p for p in fx.specs["palette.1"].params
                                        if p.key == "mode").choices) and mode["choices"]


def test_an_effect_says_its_files_error_as_the_chain_says_it(fx):
    api = Surface(deck=_deck(fx, error=lambda n: f"{n}: line 3: no such uniform"))
    assert api.effect(api.hello("phone"), "acid.1")["error"] == "acid.1: line 3: no such uniform"


def test_the_faces_draw_while_any_shape_has_them_on_or_there_is_no_shape(fx):
    off, on = ShapeState(), ShapeState()
    on.faces = True
    for nodes, faces in (({}, True), ({"shape.1": off}, False),
                         ({"shape.1": off, "shape.2": on}, True)):
        api = Surface(deck=_deck(fx, nodes=nodes))
        assert api.effect(api.hello("phone"), "acid.1")["faces"] is faces


def test_no_renderer_or_no_such_node_is_refused_in_words(fx):
    api = Surface(deck=_deck(fx, renderer=False))
    got = api.effect(api.hello("phone"), "acid.1")
    assert isinstance(got, Refusal) and got.code == NO_NODE and got.words == "no renderer"
    api = Surface(deck=_deck(fx))
    for name in ("acid.9", None, 3):
        got = api.effect(api.hello("phone"), name)
        assert isinstance(got, Refusal) and got.code == NO_NODE and got.words == f"no effect {name}"


def test_the_ends_are_the_loaded_graphs_groups_in_the_strips_words(fx):
    spec = _wired(fx, ("colour.1.slot.1", "output.1.image"))
    api = Surface(deck=_deck(fx, spec=spec))
    got = api.effect_ends(api.hello("phone"))
    assert json.loads(json.dumps(got)) == got == [["→ output 1", ["colour.1"]]]
    alone = Surface(deck=_deck(fx, spec=_wired(fx, nodes=("wave",))))
    assert alone.effect_ends(alone.hello("phone")) == [[E.UNREACHED, ["wave.1"]]]


def test_no_graph_landed_has_no_ends(fx):
    api = Surface(deck=_deck(fx))
    assert api.effect_ends(api.hello("phone")) == []
    assert E.groups(None) == []


def test_the_panels_client_reads_an_effect_its_ends_and_a_refusals_words(fx):
    spec = _wired(fx, ("colour.1.slot.1", "output.1.image"))
    api = Surface(deck=_deck(fx, spec=spec))
    c = PanelClient(api, ClientsDevice(api), lands=True)
    assert c.effect("colour.1")["file"] == "colour"
    assert c.effect("acid.9") == "no effect acid.9"
    assert c.effect_ends() == [["→ output 1", ["colour.1"]]]
