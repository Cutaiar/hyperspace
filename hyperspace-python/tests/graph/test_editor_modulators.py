"""GRAPH draws the envelopes and the sequencer, and adds or removes LFOs and
envelopes through their banks, each an undo step."""

from __future__ import annotations

from types import SimpleNamespace

from support.local_client import with_client
from support.modulator_wiring import frame, rig
from support.ui_shell import answered

from hyperspace import graphview, ui_graph, ui_graph_layout
from hyperspace.routing import Binding

from ._6 import page  # noqa: F401


def build(r):
    return graphview.build(r.router.table, r.reg, r.router)


def collapsed_wiring(view):
    return graphview.wiring(view, lambda nid: True, shown=lambda nid: not view.node(nid).idle)


def test_envelopes_and_the_sequencer_are_drawn_idle_until_routed(page, monkeypatch):  # noqa: F811
    assert {"env", "seq"} <= set(graphview.KINDS)
    assert {"env", "seq"} <= set(graphview.NO_DEVICE)
    assert {"env", "seq"} <= set(graphview.IDLE_KINDS)
    assert "lane" in graphview.CABLE_KINDS
    view = build(rig())
    envs = [n for n in view.nodes if n.kind == "env"]
    assert [n.id for n in envs] == [f"env.{k}" for k in range(1, 6)]
    seq = view.node(graphview.SEQ)
    assert seq is not None and seq.kind == "seq" and seq.label == "sequencer"
    for n in (*envs, seq):
        assert graphview.home(n) == graphview.PATCH_SECTION     # the loadable patch's layout
    # every envelope param on its envelope's node, the grid's on the sequencer
    assert view.owner("mod:env.3.decay")[0].id == "env.3"
    assert view.owner("base:env.3.fire")[0].id == "env.3"
    assert view.owner("mod:seq.2.5")[0].id == graphview.SEQ
    assert view.node("group:env") is None and view.node("group:seq") is None
    # the five trigger outputs, lane 1–5
    outs = [p for p in seq.ports if p.direction == graphview.OUT]
    assert [p.id for p in outs] == [f"out:seq:{i}" for i in range(5)]
    assert [p.name for p in outs] == [f"lane {i}" for i in range(1, 6)]
    assert {p.type for p in outs} == {graphview.TRIGGER}
    # with the defaults the envelopes and the sequencer sit idle, off the canvas, and
    # nothing grey stands in for them
    assert all(n.idle for n in view.nodes if n.kind in ("env", "seq"))
    assert not [n for n in view.nodes if n.placeholder or n.kind == "source"]
    assert not [c for c in view.cables if c.kind == "lane"]
    # an idle node has no place on the canvas until it is brought on
    lay = ui_graph_layout.layout(view)
    assert not {"env.1", graphview.SEQ} & lay.nodes.keys()
    assert {"env.1", graphview.SEQ} <= ui_graph_layout.layout(
        view, revealed={"env.1", graphview.SEQ}).nodes.keys()
    # a routed envelope is drawn with one bundle to its target
    r = rig([Binding("env:1", "t.x", "position", 1.0),
             Binding("env:1", "t.hit", "fire", 1.0, enabled=False)])
    view = build(r)
    n = view.node("env.2")
    assert not n.idle and n.wires == 2
    assert view.node("env.1").idle                    # unrouted, still idle
    routes = [c for c in view.cables if c.kind == "route"]
    assert {c.src_port for c in routes} == {"out:env:1"}
    assert not [x for x in view.nodes if x.id.startswith(("device:", "source:"))]
    _, bundles = collapsed_wiring(view)
    mine = [b for b in bundles if b.src == "env.2"]
    assert len(mine) == 1 and mine[0].count == 2      # one wire per node pair
    assert graphview.summary(n)[0].startswith("out ")
    # a route from a sequencer lane leaves the sequencer node
    view = build(rig([Binding("seq:2", "t.hit", "fire", 1.0)]))
    c = next(c for c in view.cables if c.addr == "seq:2" and c.kind != "lane")
    assert c.src_port == "out:seq:2" and view.owner(c.src_port)[0].id == graphview.SEQ
    assert c.type == graphview.TRIGGER
    assert not view.node(graphview.SEQ).idle
    assert not [n for n in view.nodes if n.placeholder or n.kind == "source"]
    # a fresh LFO is idle, so it would not be drawn — and preset only would hide it
    # too: the picker's add reveals it, drawn until deleted
    monkeypatch.setattr(ui_graph, "PATCH_ONLY", True)
    panel = page.panel
    nid = answered(panel, ui_graph.add_voice(panel, "lfo", at=(10, 20)))
    assert nid == "lfo.5"
    view = ui_graph.view_of(panel)
    st = ui_graph._state(panel)
    st["hide"] = ui_graph.hidden_ids(st, view)
    n = view.node(nid)
    assert n is not None and n.idle
    assert nid in st["revealed"] and ui_graph.drawn_node(st, n)
    assert not isinstance(answered(panel, ui_graph.remove_node(panel, nid)), graphview.Refusal)
    assert nid not in st["revealed"]
    assert ui_graph.view_of(panel).node(nid) is None


def test_a_lane_cable_follows_its_envelope_and_cannot_be_deleted():
    r = rig()
    k0 = graphview.key(r.router.table, r.reg, r.router, None, None, None)
    r.reg["seq.1.3"].set(True)
    k1 = graphview.key(r.router.table, r.reg, r.router, None, None, None)
    assert k1 != k0                                   # the page rebuilds
    view = build(r)
    lanes = [c for c in view.cables if c.kind == "lane"]
    assert len(lanes) == 1
    c = lanes[0]
    assert (c.src_port, c.dst_port, c.ref) == ("out:seq:0", "base:env.1.fire", (0, 1))
    assert c.off and c.dormant and "stopped" in c.label   # stopped: drawn, dormant
    assert not view.node("env.1").idle and not view.node(graphview.SEQ).idle
    assert view.node("env.2").idle
    _, bundles = collapsed_wiring(view)
    b = next(b for b in bundles if (b.src, b.dst) == (graphview.SEQ, "env.1"))
    assert b.type == graphview.TRIGGER and b.count == 1
    # running: every bound lane counts, and lane 1's cable is live
    r.reg["seq.run"].set(True)
    frame(r, 0.5)                                     # the sequencer publishes its lanes
    view = build(r)
    lanes = {c.ref: c for c in view.cables if c.kind == "lane"}
    assert set(lanes) == {(i, i + 1) for i in range(5)}
    assert not lanes[(0, 1)].off and not lanes[(0, 1)].dormant
    # a muted lane's binding is dormant
    r.reg["seq.2.mute"].set(True)
    view = build(r)
    c = next(c for c in view.cables if c.kind == "lane" and c.ref == (1, 2))
    assert c.off and "muted" in c.label
    # a lane rebinds by a drag onto an envelope's fire and cannot be deleted
    r = rig()
    r.reg["seq.1.1"].set(True)
    view = build(r)
    e = graphview.Edit(r.router.table, r.reg, r.router, view)
    assert e.refusal("out:seq:0", "base:env.3.fire") is None
    assert e.connect("base:env.3.fire", "out:seq:0") == (0, 3)     # either end
    assert r.reg["seq.1.env"].value == 3 and r.seq.lanes[0].env == 3
    assert not r.router.table.bindings                              # no row
    assert e.refusal("out:seq:0", "base:env.3.fire") == graphview.LANE_BOUND.format(
        lane=1, env=3)
    view = build(r)
    c = next(c for c in view.cables if c.kind == "lane")
    assert c.dst_port == "base:env.3.fire"
    e = graphview.Edit(r.router.table, r.reg, r.router, view)
    assert e.disconnect(c) == graphview.LANE_NO_DELETE
    # onto `mod` it is a route, as from any trigger lane
    row = e.connect("out:seq:0", "mod:env.4.fire")
    assert isinstance(row, Binding) and row.source == "seq:0"
    # a lane bound to a removed envelope draws nothing
    r = rig()
    n = r.envs.add()
    r.reg["seq.4.env"].set(n)
    r.reg["seq.4.2"].set(True)
    assert any(c.ref == (3, n) for c in build(r).cables if c.kind == "lane")
    r.envs.remove(n)
    assert not [c for c in build(r).cables if c.kind == "lane"]


def test_banks_add_and_remove_voices_in_one_undo_step_and_keep_their_gaps(page):  # noqa: F811
    r, panel = page.r, page.panel
    # the menu deletes an LFO through its bank, one undo step; its route stays, dormant
    ui_graph.view_of(panel)
    assert answered(panel, ui_graph.remove_node(panel, "lfo.2")) is None
    assert r.lfos.ids() == [1, 3, 4] and "lfo.2.depth" not in r.reg
    view = ui_graph.view_of(panel)
    assert view.node("lfo.2") is None
    c = next(c for c in view.cables if c.kind == "route")
    assert c.dormant                                  # the route stays, dormant
    page.settle()
    assert page.u.undo() and r.lfos.ids() == [1, 2, 3, 4] and "lfo.2.depth" in r.reg
    page.settle()                                     # the page reads the undo a frame later
    assert ui_graph.view_of(panel).node("lfo.2") is not None
    # a lane's envelope is refused, an extra one goes
    ui_graph.view_of(panel)
    depth = len(page.u.stack)
    assert answered(panel, ui_graph.remove_node(panel, "env.1")) == graphview.LANE_ENV_KEPT.format(label="env 1")
    assert r.envs.ids() == [1, 2, 3, 4, 5] and len(page.u.stack) == depth   # no step
    assert ui_graph.voice_refusal(panel, ui_graph.view_of(panel).node("env.5")) is not None
    nid = answered(panel, ui_graph.add_voice(panel, "env", at=(10, 20)))
    assert nid == "env.6" and r.envs.ids() == [1, 2, 3, 4, 5, 6]
    page.settle()
    assert ui_graph.view_of(panel).node("env.6").kind == "env"
    assert ui_graph.voice_refusal(panel, ui_graph.view_of(panel).node("env.6")) is None
    assert answered(panel, ui_graph.remove_node(panel, "env.6")) is None and 6 not in r.envs
    page.settle()
    assert page.u.undo() and r.envs.ids() == [1, 2, 3, 4, 5, 6]
    page.settle()
    assert page.u.undo() and r.envs.ids() == [1, 2, 3, 4, 5]
    # the picker adds an LFO up to the cap, and refuses past it in words
    assert ui_graph.add_refusal(panel, "lfo") is None
    assert answered(panel, ui_graph.add_voice(panel, "lfo")) == "lfo.5"
    page.settle()
    assert page.u.undo() and r.lfos.ids() == [1, 2, 3, 4]
    while r.lfos.can_add():
        r.lfos.add()
    why = graphview.BANK_FULL.format(k=r.lfos.MAX, what="LFOs")
    assert ui_graph.add_refusal(panel, "lfo") == why
    assert answered(panel, ui_graph.add_voice(panel, "lfo")) == why and len(r.lfos) == r.lfos.MAX
    # a rig with no bank says so
    bare = with_client(SimpleNamespace(router=SimpleNamespace(table=r.router.table), reg=r.reg))
    assert ui_graph.add_refusal(bare, "env") == graphview.NO_BANK.format(what="envelope")
    # ids keep their gaps
    r = rig([Binding("lfo:2", "t.x", "position", 1.0)])
    r.lfos.remove(2)
    n = r.envs.add()
    r.envs.add()
    r.envs.remove(n)
    view = build(r)
    assert [x.id for x in view.nodes if x.kind == "lfo"] == ["lfo.1", "lfo.3", "lfo.4"]
    assert [x.id for x in view.nodes if x.kind == "env"] == [f"env.{k}" for k in (1, 2, 3, 4, 5, 7)]
    assert graphview.bank_ids(r.router, r.reg, "env") == [1, 2, 3, 4, 5, 7]
    # a bare router reads the ids off the registry
    assert graphview.bank_ids(None, r.reg, "lfo") == [1, 3, 4]
    c = next(c for c in view.cables if c.kind == "route")
    assert view.owner(c.src_port)[0].id == "lfo.3"   # lfo:2 is LFO 3, its id unmoved


def test_the_picker_brings_an_idle_node_on_and_delete_takes_it_off(page):  # noqa: F811
    panel = page.panel
    view = ui_graph.view_of(panel)
    st = ui_graph._state(panel)
    # the patch's own unused nodes sit under their kind; external ▸ holds only what is
    # outside the patch
    assert [n.id for n in ui_graph.unused(st, view, graphview.SEQ)] == [graphview.SEQ]
    assert [n.id for n in ui_graph.unused(st, view, "env")] == [f"env.{k}" for k in range(1, 6)]
    assert all(graphview.outside(n) for n in ui_graph.external(st, view))
    assert not [n for n in ui_graph.external(st, view) if n.kind in ("lfo", "env", "seq")]
    seq = view.node(graphview.SEQ)
    ui_graph.bring_on(panel, seq, at=(10, 20))
    assert ui_graph.drawn_node(st, seq) and not ui_graph.unused(st, view, graphview.SEQ)
    assert graphview.SEQ in ui_graph.layout_of(st, view)
    # Delete: off the canvas again, the sequencer itself untouched
    assert ui_graph.take_off(st, seq) is not None
    assert not ui_graph.drawn_node(st, seq) and ui_graph.view_of(panel).node(graphview.SEQ) is not None
