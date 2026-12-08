"""An analyzer node's params: ``band.<id>.*`` in its deck's registry as patch
params, declared when the node lands and dropped when it goes, saved in the
loadable's values and landed layout first, under the deck's undo, route
targets. An analyzer device of the same id keeps its own everywhere else:
inside the deck the node's shadow it."""

from __future__ import annotations

import json

import pytest
from built import patch
from support.meta_controller import _pointed
from support.undo import boot, settle

from hyperspace import routing
from hyperspace.params import ANALYZER_NODE_GROUP, META_PARTS, part_of
from hyperspace.routing import Binding

GAIN = "band.bass.gain"


def node(ident="bass", source="audio", taps=((1, 1.0),), name=""):
    e = {"kind": "analyzer", "id": ident, "source": source, "taps": [list(t) for t in taps]}
    return {**e, "name": name} if name else e


def graph(*nodes):
    return {"frame": "wired", "nodes": list(nodes)}


@pytest.fixture()
def x(tmp_path):
    return _pointed(boot(tmp_path / "home"))


def _layout(n: int) -> str:
    """A layout of `n` bands, as `band.<id>.layout` holds one."""
    from hyperspace.analysis import Analyser
    from hyperspace.analyzer import Analyzer

    chain = Analyzer(Analyser(48_000.0))
    while chain.n > n:
        chain.remove_band(chain.n - 1)
    while chain.n < n:
        chain.add_band()
    return json.dumps(chain.layout(), sort_keys=True)


def test_a_landed_node_declares_its_params_in_its_deck_alone_and_takes_them_away(x):
    one, two, meta = x.one.reg, x.two.reg, x.one.reg.meta_reg
    x.one.loaded_patch.load_doc(patch("A", graph=graph(node())))
    ids = [p.id for p in one if p.id.startswith("band.bass.")]
    assert "band.bass.layout" in ids and GAIN in ids and "band.bass.0.atk" in ids
    assert "band.bass.0.reset" in ids
    for pid in ids:
        assert one[pid].group == ANALYZER_NODE_GROUP and part_of(one[pid]) == "patch"
    assert one[GAIN].modulatable and one["band.bass.0.atk"].modulatable
    assert GAIN not in two and GAIN not in meta
    x.one.loaded_patch.load_doc(patch("B"))
    assert not [p.id for p in one if p.id.startswith("band.bass.")]


def test_its_values_save_and_land_layout_first(x, tmp_path):
    lp = x.one.loaded_patch
    lay = _layout(3)
    values = {"band.bass.layout": lay, GAIN: 2.5, "band.bass.2.atk": 0.07}
    lp.load_doc(patch("A", graph=graph(node())))
    assert x.one.analyzers()[0].chain.n != 3
    lp.load_doc(patch("A", graph=graph(node()), values=values))
    assert not [n for n in lp.notes if "band.bass" in n]
    reg = x.one.reg
    assert x.one.analyzers()[0].chain.n == 3
    assert reg[GAIN].value == pytest.approx(2.5)
    assert reg["band.bass.2.atk"].value == pytest.approx(0.07)
    doc = lp.document("A")
    assert doc["values"][GAIN] == pytest.approx(2.5)
    assert doc["values"]["band.bass.layout"] == reg["band.bass.layout"].value
    assert doc["values"]["band.bass.2.atk"] == pytest.approx(0.07)
    assert {"kind": "analyzer", "id": "bass", "source": "audio",
            "taps": [[1, 1.0]]} in doc["graph"]["nodes"]
    lp.load_doc(patch("B"))
    lp.load_doc(doc)
    assert x.one.analyzers()[0].chain.n == 3 and reg[GAIN].value == pytest.approx(2.5)


def test_a_band_layout_landing_rebuilds_the_block(x):
    x.one.loaded_patch.load_doc(patch("A", graph=graph(node())))
    reg = x.one.reg
    reg["band.bass.layout"].set(_layout(2))
    assert x.one.analyzers()[0].chain.n == 2
    assert "band.bass.1.atk" in reg and "band.bass.2.atk" not in reg
    reg["band.bass.layout"].set(_layout(4))
    assert "band.bass.3.atk" in reg


def test_a_knob_on_it_is_one_undo_step_of_the_deck(x):
    r = x.r
    x.one.loaded_patch.load_doc(patch("A", graph=graph(node())))
    settle(r)
    r.undo.clear()
    p = x.one.reg[GAIN]
    was = p.base
    p.set(3.0)
    settle(r)
    assert len(r.undo.stack) == 1
    assert r.undo.undo()
    assert x.one.reg[GAIN].base == pytest.approx(was)


def test_a_route_onto_it_lands_and_drives_it(x):
    x.one.loaded_patch.load_doc(patch("A", graph=graph(node()), routes=[
        {"source": "lfo:0", "target": "band.bass.0.atk", "op": "push", "value": 0.5}]))
    assert [b.target for b in x.one.table.routes()] == ["band.bass.0.atk"]
    assert not [n for n in x.one.loaded_patch.notes if "band.bass" in n]


def test_the_node_shadows_an_analyzer_device_of_its_id_inside_its_deck_only(x):
    """`Registry.add` puts the node's param over the device's in the deck's map;
    the meta registry and deck 2 hold the device's; a rebuild of the device's
    block while it is shadowed leaves the node's standing; dropping the node
    lets the device's read through again."""
    audio = x.r.audio
    audio.add_analyzer("bass", "audio", [1])               # the environment's device `bass`
    one, two, meta = x.one.reg, x.two.reg, x.one.reg.meta_reg
    dev = meta[GAIN]
    assert one[GAIN] is dev and two[GAIN] is dev and part_of(dev) in META_PARTS
    x.one.loaded_patch.load_doc(patch("A", graph=graph(node()), values={GAIN: 3.0}))
    own, dev = one[GAIN], meta[GAIN]       # (the device's block is rebuilt on any analyzer change)
    assert own is not dev and own.group == ANALYZER_NODE_GROUP and dev.group == "analyzer"
    assert two[GAIN] is dev
    assert own.value == pytest.approx(3.0) and dev.value != pytest.approx(3.0)
    own.set(4.0)
    assert dev.value != pytest.approx(4.0)
    audio.analyzers_changed()                              # the device's block rebuilt
    assert one[GAIN] is own and two[GAIN] is meta[GAIN] is not own
    # the deck's rows: its own param, never the device's
    assert routing.meta_row_refusal(Binding("lfo:0", GAIN, "push", 0.5), reg=one) is None
    assert routing.meta_row_refusal(Binding("lfo:0", GAIN, "push", 0.5), reg=two) is not None
    # what the deck saves is the node's
    assert x.one.loaded_patch.document("A")["values"][GAIN] == pytest.approx(4.0)
    x.one.loaded_patch.load_doc(patch("B"))
    assert one[GAIN] is meta[GAIN] and part_of(one[GAIN]) in META_PARTS


def test_a_row_on_an_analyzer_devices_param_is_still_refused_where_no_node_shadows_it(x):
    """By the id alone ``band.<id>.*`` is an analyzer node's, a patch's; where the
    deck holds the device's under it, every door with the deck's registry
    refuses a patch's row on it."""
    table = x.one.table
    with pytest.raises(ValueError, match="meta controller's"):
        table.add(Binding("lfo:0", "band.analyzer.gain", "push", 0.5))
    assert table.set_desk([Binding("cc:0:14", "band.analyzer.gain", "abs", layer="preset")])
    assert not [b for b in table.desk() if b.target == "band.analyzer.gain"]
    x.one.loaded_patch.load_doc(patch("A", routes=[
        {"source": "lfo:0", "target": "band.analyzer.gain", "op": "push", "value": 0.5}]))
    assert not table.routes_to("band.analyzer.gain")


def test_with_no_engine_a_node_is_read_and_saved_and_runs_nowhere(x):
    x.two.loaded_patch.graph.analyzers.audio = None
    x.two.loaded_patch.load_doc(patch("A", graph=graph(node()), values={GAIN: 2.0}))
    assert x.two.reg[GAIN].value == pytest.approx(2.0)
    assert x.r.audio.held(x.two.analyzer_owner) == {}
    assert x.two.loaded_patch.document("A")["values"][GAIN] == pytest.approx(2.0)
