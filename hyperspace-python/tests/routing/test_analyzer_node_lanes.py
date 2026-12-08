"""A loaded patch's analyzer nodes are its deck's analyzers: a node landing
runs one for that deck, its ``lane@<id>`` reaches that deck's rows alone, an
edit of the node updates it in place, and a node or a patch going drops it.
A patch with no analyzer node reads the environment's ``lane@analyzer`` as
before, and the desk's controls reach the on-air deck's node."""

from __future__ import annotations

import numpy as np
import pytest
from built import patch
from support.meta_controller import _pointed
from support.undo import boot

from hyperspace import graph as G
from hyperspace import graphview, patches
from hyperspace.audio import ENV, Bus

DT = 1 / 60
BLOCK = 800
RATE = 48_000.0
TARGET = "shape.1.bright"


def node(ident="bass", source="desk", taps=((1, 1.0),), name=""):
    e = {"kind": "analyzer", "id": ident, "source": source, "taps": [list(t) for t in taps]}
    return {**e, "name": name} if name else e


def loadable(*nodes, route="lane@bass:0"):
    return patch("A", graph={"frame": "wired", "nodes": list(nodes)},
                 routes=[{"source": route, "target": TARGET, "op": "push", "value": 1.0}])


@pytest.fixture()
def x(tmp_path):
    x = _pointed(boot(tmp_path / "home"))
    x.audio = x.r.audio
    x.bus = Bus(4, RATE)
    x.audio.attach_bus("desk", x.bus)
    x.k = 0
    return x


def _frames(x, n: int, **tones) -> None:
    """`n` frames in app.frame's order. ``c<n>=hz``: a tone on channel n."""
    for _ in range(n):
        block = np.zeros((BLOCK, x.bus.channels))
        t = (np.arange(BLOCK) + x.k * BLOCK) / RATE
        for name, hz in tones.items():
            block[:, int(name[1:]) - 1] = 0.4 * np.sin(2 * np.pi * hz * t)
        x.k += 1
        x.bus.push(block)
        x.audio.step(DT)
        x.audio.publish(x.one.sources)
        for d in (x.one, x.two):
            d.router.modulate(DT)
            d.reg.apply()


def _hz(lst) -> float:
    return float(lst.chain.spec[0].f)


def test_a_landed_node_runs_for_its_deck_and_its_lanes_reach_that_deck_alone(x):
    x.one.loaded_patch.load_doc(loadable(node()))
    x.two.loaded_patch.load_doc(patch("B", routes=[
        {"source": "lane@bass:0", "target": TARGET, "op": "push", "value": 1.0}]))
    (lst,) = x.one.analyzers()
    assert lst.id == "bass" and lst.owner is x.one.analyzer_owner and x.two.analyzers() == []
    base = float(x.one.reg[TARGET].value), float(x.two.reg[TARGET].value)
    _frames(x, 40, c1=_hz(lst))
    assert x.one.router.feeds["lane@bass"].max() > 0.2
    assert abs(float(x.one.reg[TARGET].value) - base[0]) > 0.05
    assert float(x.two.reg[TARGET].value) == base[1]
    assert x.two.router.feeds.get("lane@bass") is None


def test_an_edit_of_the_node_updates_it_in_place_and_a_delete_drops_it(x):
    gs = x.one.loaded_patch.graph
    x.one.loaded_patch.load_doc(loadable(node(), node("kick", taps=((2, 1.0),))))
    bass, _kick = x.one.analyzers()
    x.one.reg["band.bass.gain"].set(2.0)
    moved = G.read_graph({"frame": "wired", "nodes": [
        node(taps=((3, 0.5),), name="Bass"), node("kick", taps=((2, 1.0),))]})
    gs.land(moved, moved.to_json())
    assert x.one.analyzers()[0] is bass and bass.taps == [(3, 0.5)] and bass.name == "Bass"
    assert x.one.reg["band.bass.gain"].value == pytest.approx(2.0)      # its tuning kept
    one = G.read_graph({"frame": "wired", "nodes": [node(taps=((3, 0.5),), name="Bass")]})
    gs.land(one, one.to_json())
    assert x.one.analyzers() == [bass]
    assert "band.kick.gain" not in x.one.reg
    assert "lane@kick" not in x.one.router.lanes.feeds


def test_a_patch_going_takes_its_analyzers_and_their_lanes_with_it(x):
    x.one.loaded_patch.load_doc(loadable(node()))
    _frames(x, 2)
    assert "lane@bass" in x.one.router.lanes.feeds
    x.one.loaded_patch.load_doc(patch("B"))
    assert x.one.analyzers() == [] and x.audio.held(x.one.analyzer_owner) == {}
    assert "lane@bass" not in x.one.router.lanes.feeds
    assert "band.bass.gain" not in x.one.reg


def test_an_undo_of_the_load_brings_the_node_back(x):
    r = x.r
    x.one.loaded_patch.load_doc(loadable(node()))
    r.undo.clear()
    x.one.loaded_patch.load_doc(patch("B"))
    assert x.one.analyzers() == []
    assert r.undo.undo()
    assert [a.id for a in x.one.analyzers()] == ["bass"] and "band.bass.gain" in x.one.reg


def test_a_patch_with_no_analyzer_node_reads_the_environments_lane(x):
    """The startup's ``lane@analyzer``: the environment's device, as before."""
    env = x.audio.analyzer("analyzer")
    env.source, env.taps = "desk", [(1, 1.0)]
    x.one.loaded_patch.load_doc(loadable(route="lane@analyzer:0"))
    assert x.one.analyzers() == []
    base = float(x.one.reg[TARGET].value)
    _frames(x, 40, c1=_hz(env))
    assert x.one.router.feeds["lane@analyzer"] is x.one.sources.feeds["lane@analyzer"]
    assert abs(float(x.one.reg[TARGET].value) - base) > 0.05


def test_the_desks_controls_reach_the_on_air_decks_node(x):
    """`band.ctl.*` and `band.sel.*` are views onto the analyzer the desk controls;
    an analyzer node's real params are its deck's (`Registry.real`)."""
    meta = x.one.reg.meta_reg
    x.two.loaded_patch.load_doc(loadable(node()))
    assert x.audio.controls().owner == ENV
    x.meta._go_on_air(x.two)
    (lst,) = x.two.analyzers()
    assert x.audio.controls() is lst
    ctl = meta["band.ctl.gain"]
    assert x.two.reg.real(ctl) is x.two.reg["band.bass.gain"]
    assert x.two.reg.real(meta["band.sel.atk"]) is x.two.reg["band.bass.0.atk"]
    ctl.set(2.5)                              # the alias writes the node's analyzer
    assert lst.chain.gain == pytest.approx(2.5)
    assert x.two.reg["band.bass.gain"].value == pytest.approx(2.5)
    n = lst.chain.n
    x.r.control.add_band()                   # the desk's add: the node's block follows
    assert lst.chain.n == n + 1 and f"band.bass.{n}.atk" in x.two.reg
    assert f"band.ctl.{n}.atk" in meta
    x.meta._go_on_air(x.one)
    assert x.audio.controls().owner == ENV


def test_a_spawned_patch_of_analyzer_nodes_lands_them_on_the_deck(x):
    """Through the GRAPH page's spawn: the node lands in the section under a
    free id, runs for the deck, and its values, its rows and its group come
    with it."""
    lp = x.one.loaded_patch
    lp.load_doc(loadable(node()))
    x.one.reg["band.bass.gain"].set(3.0)
    doc, _ = patches.lift(lp.graph.spec, x.one.table, x.one.reg.snapshot(part="patch"),
                          {}, ["analyzer:bass"])
    x.one.reg["band.bass.gain"].set(1.5)
    e = graphview.Edit(x.one.table, x.one.reg, x.one.router, graph=lp.graph,
                       push=lambda _label: None)
    e.loaded_patch = lp
    landing = patches.spawn({**doc, "name": "low end"},
                            patches.Host.of(lp.graph.spec, x.one.table))
    assert e.spawn(landing) is None
    assert [a.id for a in x.one.analyzers()] == ["bass", "bass2"]
    assert x.one.reg["band.bass2.gain"].group == "bands"
    assert x.one.reg["band.bass2.gain"].value == pytest.approx(3.0)
    assert x.one.reg["band.bass.gain"].value == pytest.approx(1.5)
    assert ("lane@bass2:0", TARGET) in {(b.source, b.target) for b in x.one.table.routes()}
    assert [g["nodes"] for g in lp.groups] == [["analyzer:bass2"]]
