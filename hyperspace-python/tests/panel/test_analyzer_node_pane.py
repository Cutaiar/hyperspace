"""An analyzer node on the GRAPH page, driven through the panel: added from the
canvas's add menu, its pane (name, source, channel chips, band editor) editing
the node of the loaded patch, a lane cabled to a param, and Delete from its
menu as one undo step."""

from __future__ import annotations

import numpy as np
import pytest
from imgui_bundle import imgui
from support.graph_areas import drawn_ids
from support.ui_shell import build_rig, frame
from ui_driver import Driver

from hyperspace import graph as G
from hyperspace import graphview, ui_analyzer_node, ui_graph, ui_menu, ui_routing
from hyperspace.audio import AudioEngine, Bus
from hyperspace.deck import AnalyzerNodes

NODE = "analyzer:analyzer"
TARGET = "shape.1.bright"


@pytest.fixture()
def rig(tmp_path, monkeypatch):
    eng = AudioEngine()
    bus = Bus(16, 48_000.0)
    eng.attach_bus("bh", bus)
    with build_rig(tmp_path, audio=eng) as r:
        gs = r.loaded_patch.graph
        gs.analyzers = AnalyzerNodes(r.reg, r.router.lanes, eng)
        gs.analyzers.settle(gs.spec.analyzers)
        r.eng, r.bus, r.gs = eng, bus, gs
        r.panel.desk = False
        d = Driver(step=lambda: frame(r.panel, "graph"))
        d.record(monkeypatch.setattr)
        r.d = d
        yield r


def _menu_pick(panel, build, rid: str) -> None:
    m = ui_menu.Menu("t")
    build(m)
    assert m.pick(rid), f"no row {rid!r}"


def _add(rig) -> None:
    rig.d.run(rig.d.wait(2))
    view = ui_graph._state(rig.panel)["view"]
    _menu_pick(rig.panel, lambda m: ui_graph.picker(rig.panel, view, None, m),
               f"graph.pick.{graphview.ANALYZER}")
    rig.panel.select_graph_node(NODE)
    rig.d.run(rig.d.wait(4))
    assert rig.panel.graph_selected == NODE


def _node(rig):
    (a,) = rig.gs.spec.analyzers
    return a


def test_the_add_menu_offers_an_analyzer_of_the_patch_and_it_is_drawn(rig, monkeypatch):
    _add(rig)
    a = _node(rig)
    assert (a.id, a.source, a.taps) == ("analyzer", "audio", ((1, 1.0),))
    assert NODE in drawn_ids(rig, monkeypatch)
    assert "band.analyzer.gain" in rig.panel.reg
    view = ui_graph._state(rig.panel)["view"]
    assert ui_graph.node_hue(view.node(NODE)) == ui_graph.AUDIO_HUE


def test_its_pane_sets_the_source_the_channels_and_the_name(rig):
    _add(rig)
    d = rig.d
    for cid in ("analyzer.analyzer.name", "analyzer.analyzer.source",
                "analyzer.analyzer.ch.1", "analyzer.analyzer.band"):
        d.rect(cid)
    assert ui_analyzer_node.sources(rig.eng) == ["audio", "mic", "file", "mix", "bh"]
    d.run(d.pick("analyzer.analyzer.source", 4), d.park(), d.wait(3))
    assert _node(rig).source == "bh"
    d.rect("analyzer.analyzer.ch.16")
    d.run(d.click("analyzer.analyzer.ch.13"), d.park(), d.wait(2))
    d.run(d.click("analyzer.analyzer.ch.14"), d.park(), d.wait(2))
    d.run(d.click("analyzer.analyzer.ch.1"), d.park(), d.wait(2))
    assert _node(rig).taps == ((13, 0.5), (14, 0.5))
    lst = rig.gs.analyzers.held["analyzer"]
    assert lst.source == "bh" and lst.taps == [(13, 0.5), (14, 0.5)]
    d.run(d.click("analyzer.analyzer.ch.13"), d.park(), d.wait(2))
    d.run(d.click("analyzer.analyzer.ch.14"), d.park(), d.wait(2))
    assert _node(rig).taps == ((14, 1.0),), "one channel stays"
    d.run(d.click("analyzer.analyzer.name"), d.wait(1), d.type("bass"), d.wait(1),
          d.key(imgui.Key.enter), d.wait(3))
    assert _node(rig).name == "bass"
    assert ui_graph._state(rig.panel)["view"].node(NODE).label == "bass"


def test_a_source_not_on_this_mac_is_shown_as_its_own_and_the_node_rests(rig):
    _add(rig)
    e = ui_graph.render_edit(rig.panel)
    assert graphview.analyzer_set(e, "analyzer", source="volt", taps=[[3, 1.0]]) is None
    seen = []
    real = ui_analyzer_node.imgui.text_colored
    ui_analyzer_node.imgui.text_colored = lambda c, s, *a: (seen.append(s), real(c, s, *a))[1]
    try:
        rig.d.run(rig.d.wait(3))
    finally:
        ui_analyzer_node.imgui.text_colored = real
    assert ui_analyzer_node.RESTS.format(source="volt") in seen
    assert ui_analyzer_node.source_label(rig.eng, "volt") == "volt — not on this Mac"
    assert "analyzer.analyzer.ch.1" not in rig.d.rects
    rig.bus.push(np.ones((800, 16)) * 0.2)
    rig.eng.step(1 / 60)
    assert not rig.gs.analyzers.held["analyzer"].live
    assert ui_graph._state(rig.panel)["view"].node(NODE).grey


def test_a_band_added_and_removed_from_the_pane_rebuilds_its_params(rig):
    _add(rig)
    lst = rig.gs.analyzers.held["analyzer"]
    n = lst.chain.n
    assert ui_analyzer_node.add_band(rig.panel, lst)
    assert lst.chain.n == n + 1 and f"band.analyzer.{n}.atk" in rig.panel.reg
    assert ui_analyzer_node.remove_band(rig.panel, lst, 0)
    assert lst.chain.n == n and f"band.analyzer.{n}.atk" not in rig.panel.reg


def test_a_lane_cabled_to_a_param_is_a_route_and_delete_keeps_it_resting(rig):
    _add(rig)
    ui_graph.connect(rig.panel, "out:lane@analyzer:0", f"mod:{TARGET}")
    rows = rig.router.table.routes()
    assert ("lane@analyzer:0", TARGET) in {(b.source, b.target) for b in rows}
    rig.d.run(rig.d.wait(2))
    view = ui_graph._state(rig.panel)["view"]
    assert ui_graph.DELETE_NODE[graphview.ANALYZER] is ui_graph._analyzer_node_cut
    _menu_pick(rig.panel, lambda m: ui_graph._node_menu(rig.panel, view, view.node(NODE), m),
               "delete")
    rig.d.run(rig.d.wait(2))
    assert rig.gs.spec.analyzers == () and "band.analyzer.gain" not in rig.panel.reg
    assert ("lane@analyzer:0", TARGET) in {(b.source, b.target)
                                           for b in rig.router.table.routes()}


def test_the_scale_menu_offers_this_decks_node_drive(rig):
    _add(rig)
    got = [p.id for p in ui_routing._scales(rig.panel, TARGET)]
    assert "band.analyzer.gain" in got and "band.analyzer.0.atk" not in got


STEMS = ("kick", "snare", "hats", "bass", "vox")


def test_a_stems_patch_of_five_nodes_spawns_from_the_patch_list_drawn(rig, monkeypatch):
    """Five analyzer nodes grouped and saved as a patch, taken out, then spawned
    from GRAPH's spawn ▸: the five land in the section, run, and are drawn."""
    nodes = [G.AnalyzerAt(s, "bh", ((k + 1, 1.0),), s).to_json() for k, s in enumerate(STEMS)]
    doc = rig.gs.spec.to_json()
    spec = G.read_graph({**doc, "nodes": [*doc["nodes"], *nodes]})
    rig.gs.land(spec, spec.to_json())
    rig.d.run(rig.d.wait(2))
    ids = [graphview.analyzer_node_id(s) for s in STEMS]
    entry = ui_graph.group_nodes(rig.panel, ids)
    assert entry is not None and sorted(entry["nodes"]) == sorted(ids)
    assert ui_graph.save_patch(rig.panel, entry["id"], "stems") is None
    ui_graph.ungroup(rig.panel, entry["id"])
    for s in STEMS:
        assert ui_analyzer_node.delete(rig.panel, s) is None
    assert rig.gs.spec.analyzers == () and rig.gs.analyzers.held == {}
    rig.d.run(rig.d.wait(2))
    view = ui_graph._state(rig.panel)["view"]
    _menu_pick(rig.panel, lambda m: ui_graph.picker(rig.panel, view, None, m), "spawn.stems")
    assert sorted(a.id for a in rig.gs.spec.analyzers) == sorted(STEMS)
    assert sorted(rig.gs.analyzers.held) == sorted(STEMS)
    rig.d.run(rig.d.wait(2))
    view = ui_graph._state(rig.panel)["view"]
    (g,) = view.groups
    assert sorted(n.id for n in g.members) == sorted(ids), "landed as the patch's group"
    assert ui_graph.set_open(rig.panel, g.id, True) is None
    rig.d.run(rig.d.wait(2))
    seen = drawn_ids(rig, monkeypatch)
    assert set(ids) <= set(seen), "opened, each node is drawn"
    view = ui_graph._state(rig.panel)["view"]
    assert all(len(view.node(i).ports) == 6 for i in ids)
