"""GRAPH's read: a client's deck's graph as values (`Surface.graph`), built
again only when what it is made of moves, its readings this frame's, the
``panel`` role's alone; and the panel's client reads it once a frame."""

from __future__ import annotations

import dataclasses

import pytest
from support.undo import DT, SETTLE, boot

from hyperspace import graphmodel, surface, ui_client, undo
from hyperspace.routing import Binding
from hyperspace.surface.refusal import BAD_COMMAND, ROLE

# what a value of the view may hold: words, numbers, the model's own types and
# containers of them
PLAIN = (str, int, float, bool, type(None))
MODEL = (graphmodel.VPort, graphmodel.VNode, graphmodel.VCable, graphmodel.VGroup,
         graphmodel.VCluster, graphmodel.NodeRef, graphmodel.RowRef, graphmodel.SubRef,
         graphmodel.ModRef, graphmodel.WireRef, graphmodel.NodeWords, graphmodel.LayoutMap)


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    undo.install(r.undo)
    r.api = surface.Surface(deck=r.deck)
    r.cd = surface.ClientsDevice(r.api)
    r.me = r.api.hello("panel", role=surface.PANEL)
    yield r
    undo.install(None)


def _frame(r, n: int = 1) -> None:
    for _ in range(n):
        r.t += DT
        r.clock.tick(r.t)
        r.cd.poll(DT, r.t)
        r.undo.tick(r.t)
        r.reg.apply()


def _foreign(x, seen=None) -> list[str]:
    """Every object reachable from `x` that is neither plain nor the model's own:
    a live engine object handed out."""
    seen = set() if seen is None else seen
    if id(x) in seen or isinstance(x, PLAIN):
        return []
    seen.add(id(x))
    if isinstance(x, dict):
        return [y for k, v in x.items() for y in (*_foreign(k, seen), *_foreign(v, seen))]
    if isinstance(x, (list, tuple, set, frozenset)):
        return [y for v in x for y in _foreign(v, seen)]
    if isinstance(x, (*MODEL, graphmodel.View)):
        return [y for f in dataclasses.fields(x) for y in _foreign(getattr(x, f.name), seen)]
    return [type(x).__name__]


def test_the_graph_is_read_as_values_alone(rig):
    rig.table.add(Binding("lfo:1", "shape.1.bright", "position", 0.5))
    _frame(rig, SETTLE)
    view = rig.api.graph(rig.me)
    assert isinstance(view, graphmodel.View) and view.nodes and view.cables
    assert _foreign(view) == [], "no live engine object crosses"
    assert view.spec is None and view.loaded and view.epoch == rig.api.epoch_of(rig.deck)
    route = next(c for c in view.cables if c.kind == "route" and c.ref.target == "shape.1.bright")
    assert route.ref.key == ("lfo:1", "shape.1.bright", "position", True)
    assert graphmodel.is_a(view.node("render:shape.1").ref, "Shape")


def test_nothing_moved_is_the_same_view_and_a_new_row_a_new_one(rig):
    _frame(rig, SETTLE)
    first = rig.api.graph(rig.me)
    _frame(rig)
    assert rig.api.graph(rig.me) is first
    rig.table.add(Binding("lfo:2", "shape.1.bright", "position", 0.5))
    again = rig.api.graph(rig.me)
    assert again is not first
    assert any(c.kind == "route" and c.ref.source == "lfo:2" for c in again.cables)


def test_the_readings_are_this_frames_on_the_same_view(rig):
    _frame(rig, SETTLE)
    nid = "render:shape.1"
    view = rig.api.graph(rig.me, [nid])
    port = next(p for p in view.node(nid).ports if p.param == "shape.1.bright")
    p = rig.reg["shape.1.bright"]
    seen = []
    for value in (0.25, 0.75):
        p.set(value)
        _frame(rig)
        assert rig.api.graph(rig.me, [nid]) is view
        assert port.live == pytest.approx(p.eff_norm)
        seen.append(port.live)
    assert seen[0] != seen[1]


def test_only_the_panel_may_read_the_graph(rig):
    performer = rig.api.hello("phone")
    got = rig.api.graph(performer)
    assert isinstance(got, surface.Refusal) and got.code == ROLE
    bad = rig.api.graph(rig.me, "render:shape.1")
    assert isinstance(bad, surface.Refusal) and bad.code == BAD_COMMAND


def test_the_panels_client_reads_it_once_a_frame(rig, monkeypatch):
    pc = ui_client.PanelClient(rig.api, rig.cd)
    asks = []
    real = rig.api.graph
    monkeypatch.setattr(rig.api, "graph", lambda by, opened=(): (asks.append(opened), real(by, opened))[1])
    view = pc.graph()
    assert pc.graph() is view and len(asks) == 1
    pc.graph(frozenset({"render:shape.1"}))
    assert len(asks) == 2, "another set of expanded nodes is another read"
    pc.frame()
    pc.graph(frozenset({"render:shape.1"}))
    assert len(asks) == 3
    pc.forget_graph()
    pc.graph(frozenset({"render:shape.1"}))
    assert len(asks) == 4
