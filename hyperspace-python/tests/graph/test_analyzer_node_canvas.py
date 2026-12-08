"""An analyzer node on GRAPH, on a real deck: added from the page with the next
free id, drawn as a node of the patch with a band out per lane, a cable from a
lane to a param is a route, an edit of its source or taps lands the section and
updates the running analysis, Delete takes it out in one undo step with no
question asked, and a patch of five of them spawns drawn."""

from __future__ import annotations

import pytest
from built import patch
from support.meta_controller import _pointed
from support.undo import boot

from hyperspace import graph as G
from hyperspace import graphview, patches
from hyperspace.routing import Binding

TARGET = "shape.1.bright"
STEMS = ("kick", "snare", "hats", "bass", "vox")


@pytest.fixture()
def x(tmp_path):
    x = _pointed(boot(tmp_path / "home"))
    x.lp = x.one.loaded_patch
    x.lp.load_doc(patch("A", graph={"frame": "wired", "nodes": []}))
    x.r.undo.clear()
    return x


def _edit(x, view=None) -> graphview.Edit:
    e = graphview.Edit(x.one.table, x.one.reg, x.one.router, view, graph=x.lp.graph,
                       push=lambda label: x.r.undo.push(label, load=True))
    e.loaded_patch = x.lp
    return e


def _view(x) -> graphview.View:
    gs = x.lp.graph
    return graphview.build(x.one.table, x.one.reg, x.one.router, None, None, gs.spec,
                           analyzers=gs.analyzers.held)


def test_added_nodes_take_the_next_free_id_and_draw_a_band_out_per_lane(x):
    e = _edit(x)
    assert graphview.analyzer_add(e) is None
    assert e.added == "analyzer:analyzer"
    assert graphview.analyzer_add(e) is None
    assert e.added == "analyzer:analyzer2"
    (a, b) = x.lp.graph.spec.analyzers
    assert (a.id, a.source, a.taps) == ("analyzer", "audio", ((1, 1.0),))
    assert b.id == "analyzer2"
    assert x.one.reg["band.analyzer2.gain"].group == "bands"
    view = _view(x)
    n = view.node("analyzer:analyzer")
    lst = x.lp.graph.analyzers.held["analyzer"]
    assert n.kind == graphview.ANALYZER and n.ref == a
    assert [p.addr for p in n.ports] == [f"lane@analyzer:{i}" for i in range(lst.chain.n)]
    assert [p.name for p in n.ports] == list(lst.chain.band_names)
    assert graphview.home(n) == graphview.PATCH_SECTION and not graphview.outside(n)
    assert not n.idle and "analyzer:analyzer" in graphview.patch_only(view)
    assert graphview.summary(n)[0] == f"{lst.chain.n} bands · 0 patched"


def test_a_cable_from_a_lane_to_a_param_is_a_route_drawn_from_the_node(x):
    e = _edit(x)
    graphview.analyzer_add(e)
    view = _view(x)
    e = _edit(x, view)
    e.connect("out:lane@analyzer:1", f"mod:{TARGET}")
    assert ("lane@analyzer:1", TARGET) in {(b.source, b.target) for b in x.one.table.routes()}
    view = _view(x)
    (c,) = [c for c in view.cables if c.kind == "route" and c.ref.target == TARGET]
    assert c.src_port == "out:lane@analyzer:1"
    assert graphview.node_of(view, c.src_port) == "analyzer:analyzer"


def test_a_band_past_the_nodes_count_rests_on_its_node(x):
    graphview.analyzer_add(_edit(x))
    x.one.table.add(Binding("lane@analyzer:30", TARGET, "push", 0.5))
    view = _view(x)
    (c,) = [c for c in view.cables if c.kind == "route"]
    assert graphview.node_of(view, c.src_port) == "analyzer:analyzer"


def test_setting_its_source_and_taps_updates_the_running_analysis_in_place(x):
    e = _edit(x)
    graphview.analyzer_add(e)
    lst = x.lp.graph.analyzers.held["analyzer"]
    x.one.reg["band.analyzer.gain"].set(2.0)
    assert graphview.analyzer_set(e, "analyzer", source="bh", taps=[[13, 1.0], [14, 1.0]],
                                  name="bass") is None
    (a,) = x.lp.graph.spec.analyzers
    assert (a.source, a.taps, a.name) == ("bh", ((13, 1.0), (14, 1.0)), "bass")
    assert x.lp.graph.analyzers.held["analyzer"] is lst
    assert lst.source == "bh" and lst.taps == [(13, 1.0), (14, 1.0)]
    assert x.one.reg["band.analyzer.gain"].value == pytest.approx(2.0)
    assert graphview.analyzer_set(e, "gone", name="x") == graphview.NO_ANALYZER.format(
        ident="gone")
    assert _view(x).node("analyzer:analyzer").label == "bass"


def test_delete_is_one_undo_step_its_routes_stay_resting_and_an_undo_brings_it_back(x):
    bass = G.AnalyzerAt("bass", "audio").to_json()
    x.lp.load_doc(patch("A", graph={"frame": "wired", "nodes": [bass]},
                        routes=[{"source": "lane@bass:0", "target": TARGET, "op": "push",
                                 "value": 0.5}]))
    x.one.reg["band.bass.gain"].set(2.0)
    x.r.undo.clear()
    assert graphview.analyzer_drop(_edit(x), "bass") is None
    assert x.lp.graph.spec.analyzers == () and x.one.analyzers() == []
    assert "band.bass.gain" not in x.one.reg
    assert ("lane@bass:0", TARGET) in {(b.source, b.target) for b in x.one.table.routes()}
    view = _view(x)
    assert view.node("analyzer:bass") is None
    (c,) = [c for c in view.cables if c.kind == "route"]
    assert graphview.node_of(view, c.src_port) == "source:lane@bass"
    graphview.refresh(view, x.one.reg, x.one.router)
    assert c.dormant, "nothing this deck reads publishes lane@bass"
    assert x.r.undo.undo()
    assert [a.id for a in x.one.analyzers()] == ["bass"]
    assert x.one.reg["band.bass.gain"].value == pytest.approx(2.0)


def test_a_node_deleted_over_an_analyzer_device_of_its_id_gives_the_lane_back_to_it(x):
    """Until the old casting goes: the environment's ``analyzer`` device is
    shadowed in this deck while the node stands, and read again once it goes."""
    graphview.analyzer_add(_edit(x))
    assert x.one.reg["band.analyzer.gain"].group == "bands"
    assert graphview.analyzer_drop(_edit(x), "analyzer") is None
    assert x.one.reg["band.analyzer.gain"].group == "analyzer"


def test_a_stems_patch_of_five_nodes_spawns_drawn_and_placed(x):
    nodes = [G.AnalyzerAt(s, "in", ((k + 1, 1.0),), s.title()).to_json()
             for k, s in enumerate(STEMS)]
    x.lp.load_doc(patch("stems", graph={"frame": "wired", "nodes": nodes}))
    lift, refused = patches.lift(x.lp.graph.spec, x.one.table,
                                 x.one.reg.snapshot(part="patch"),
                                 {graphview.analyzer_node_id(s): [0, 120 * k]
                                  for k, s in enumerate(STEMS)},
                                 [graphview.analyzer_node_id(s) for s in STEMS])
    assert refused == []
    x.lp.load_doc(patch("B", graph={"frame": "wired", "nodes": []}))
    e = _edit(x)
    landing = patches.spawn({**lift, "name": "stems"}, patches.Host.of(x.lp.graph.spec,
                                                                        x.one.table),
                            at=(40.0, 20.0))
    assert e.spawn(landing) is None
    assert sorted(a.id for a in x.lp.graph.spec.analyzers) == sorted(STEMS)
    view = _view(x)
    for s in STEMS:
        n = view.node(graphview.analyzer_node_id(s))
        assert n is not None and n.kind == graphview.ANALYZER and len(n.ports) == 6
        assert n.grey, "its source `in` is not on this test's engine: it rests"
        assert graphview.analyzer_node_id(s) in x.lp.layout
    (g,) = x.lp.groups
    assert sorted(g["nodes"]) == sorted(graphview.analyzer_node_id(s) for s in STEMS)
