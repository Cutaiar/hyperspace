"""The picker, starters, numbering, splicing onto a cable, LFO and envelope banks."""

from __future__ import annotations

from types import SimpleNamespace as NS

from support.graph_edit import free_rig
from support.ui_shell import frame

from hyperspace import envelope, graphview, ui_graph, ui_lfo, ui_seq, undo
from hyperspace import ui_effect_picker as fxpick
from hyperspace.routing import Bindings, Router

from ._2 import bank_rig, bank_undo  # noqa: F401


def test_a_node_dropped_on_a_cable_is_spliced_into_it(tmp_path):
    """An instance 1's entry that says `slots`, put on a cable (`place_node`),
    stays, and its slots with it; the landed section reads clean. How near a
    dropped node must come to a cable grows with the canvas zoomed out, so it is
    never under `NEAR` screen px; zoomed in it stays `NEAR`."""
    rig, e, pushed = free_rig(
        tmp_path, ("scene", "output.all.image"), ("acid.slot.2", "output.2.image"),
        nodes=[{"kind": "effect", "file": "acid", "slots": 2}])
    assert e.place_node(("scene", "output.all.image"), "acid") is None
    gs = rig.loaded_patch.graph
    assert [n for n in gs.doc["nodes"] if n["kind"] == "effect"] == [
        {"kind": "effect", "file": "acid", "slots": 2}]
    assert not gs.spec.notes
    wires = {(w.src, w.dst) for w in gs.spec.wires}
    assert {("scene", "acid.image"), ("acid", "output.all.image"),
            ("acid.slot.2", "output.2.image")} <= wires
    assert len(pushed) == 1

    assert graphview.drop_reach() == graphview.NEAR
    assert graphview.drop_reach(0.5) == graphview.NEAR
    assert graphview.drop_reach(4.0) == 4 * graphview.NEAR


def test_a_node_with_several_inlets_asks_which_on_release_and_a_source_takes_over(tmp_path):
    rig, e, pushed = free_rig(
        tmp_path, ("scene", "composite.under"), ("channel.c", "composite.over"),
        ("composite", "acid.image"), ("acid", "output.all.image"), ("channel.a", "backdrop.image"),
        nodes=[{"kind": "composite"}])
    gs = rig.loaded_patch.graph

    def wires():
        return {(w.src, w.dst) for w in gs.spec.wires}
    before, steps = wires(), len(pushed)
    # two inlets: asked which, and nothing lands until answered
    asked = e.place_node(("acid", "output.all.image"), "composite")
    assert asked == graphview.PICK_INLET.format(name="composite", ports="under or over", src="acid")
    assert wires() == before and len(pushed) == steps
    assert e.place_node(("acid", "output.all.image"), "composite", "between")
    assert wires() == before and len(pushed) == steps
    # answered: it lands
    assert e.place_node(("acid", "output.all.image"), "composite", "under") is None
    assert {("acid", "composite.under"), ("composite", "output.all.image")} <= wires()
    assert len(pushed) == steps + 1
    # a source dropped on a cable takes it over, and says what it leaves
    assert e.place_node(("composite", "output.all.image"), "channel.a") is None
    assert ("channel.a", "output.all.image") in wires()
    assert ("channel.a", "backdrop.image") not in wires()
    assert "channel.a" in e.said and "nothing now" in e.said


def test_the_picker_offers_every_effect_file_and_each_cloud_device():
    got = fxpick.specs_of(["wave", "mystery"], {"wave": type("S", (), {"name": "wave"})()})
    assert [s.name for s in got] == ["wave", "mystery"] and got[1].label == "mystery"
    # device ▸ reads the graph section's renderer (`edit.render` is its last graph)
    devs = [NS(kind="cloud", role="scan"), NS(kind="kinect", role="room"), NS(kind="midi", role="x")]
    gs = NS(renderer=NS(cloud_source=devs))
    e = graphview.Edit(graph=gs, render=NS(nodes={}))
    assert graphview.cloud_devices(e) == ["scan", "room"]
    assert graphview.cloud_devices(graphview.Edit(graph=NS(renderer=None))) == []


def test_an_lfo_or_envelope_added_or_removed_is_one_undo_step_through_its_bank(bank_rig):  # noqa: F811
    """The chips' actions (add_lfo, remove_lfo, add_env, remove_env) are one undo
    step each, and × asks nothing."""
    rig = bank_rig
    try:
        u, settle = bank_undo(rig, lfo=rig.lfos)
        n = ui_lfo.add_lfo(rig.panel, rig.lfos)
        settle()
        assert n == 5 and rig.lfos.ids() == [1, 2, 3, 4, 5]
        ui_lfo.remove_lfo(rig.panel, rig.lfos, 2)
        settle()
        assert rig.lfos.ids() == [1, 3, 4, 5] and "lfo.2.rate" not in rig.reg
        assert u.undo() and rig.lfos.ids() == [1, 2, 3, 4, 5]
        assert u.undo() and rig.lfos.ids() == [1, 2, 3, 4] and "lfo.5.rate" not in rig.reg
        assert u.redo() and rig.lfos.ids() == [1, 2, 3, 4, 5]
        frame(rig.panel, "lfo")

        u, settle = bank_undo(rig, env=rig.envs)
        n = ui_seq.add_env(rig.panel, rig.envs)
        settle()
        assert n == 6 and rig.envs.ids() == [1, 2, 3, 4, 5, 6] and "env.6.decay" in rig.reg
        assert ui_seq.open_env(rig.panel, rig.seq, rig.envs) == 6
        frame(rig.panel, "seq")
        assert ui_seq.remove_env(rig.panel, rig.envs, 6)
        settle()
        assert rig.envs.ids() == [1, 2, 3, 4, 5] and "env.6.decay" not in rig.reg
        assert u.undo() and rig.envs.ids() == [1, 2, 3, 4, 5, 6]
        assert u.undo() and rig.envs.ids() == [1, 2, 3, 4, 5]
        assert u.redo() and rig.envs.ids() == [1, 2, 3, 4, 5, 6]
        frame(rig.panel, "seq")
    finally:
        undo.install(None)


def test_a_full_bank_refuses_another_lfo_or_envelope(bank_rig):  # noqa: F811
    rig = bank_rig
    panel, reg = rig.panel, rig.reg
    router = Router(reg, Bindings([]))
    router.use_lfos(rig.lfos, rig.clock)
    router.use_bank(rig.envs, rig.clock)
    panel.router = router
    e = graphview.Edit(router.table, reg, router, graphview.build(router.table, reg, router))
    adds = {"lfo": (rig.lfos, lambda: ui_lfo.add_lfo(panel, rig.lfos), "lfo.5"),
            "env": (rig.envs, lambda: ui_seq.add_env(panel, rig.envs), "env.6")}
    for scheme, (bank, add, nid) in adds.items():
        # with room: allowed
        assert bank.can_add() and ui_graph.add_refusal(panel, scheme) is None
        assert e.add_voice(scheme) == nid
        assert nid.partition(".")[2] and int(nid.partition(".")[2]) in bank
        while bank.can_add():
            bank.add()
        # at the cap: every door refuses and the bank is unchanged
        held = list(bank.ids())
        assert len(bank) == bank.MAX == 16
        assert add() is None
        assert ui_graph.add_refusal(panel, scheme)
        assert isinstance(e.add_voice(scheme), graphview.Refusal)
        assert bank.ids() == held
    frame(panel, "lfo")                              # the disabled chip draws
    frame(panel, "seq")


def test_lane_envelopes_are_never_removed(bank_rig):  # noqa: F811
    rig = bank_rig
    u, settle = bank_undo(rig, env=rig.envs)
    try:
        depth = len(u.stack)
        for n in envelope.LANE_ENVS:
            assert not ui_seq.remove_env(rig.panel, rig.envs, n)
        assert not ui_seq.remove_env(rig.panel, rig.envs, 12)     # no such envelope
        settle()
        assert rig.envs.ids() == [1, 2, 3, 4, 5] and len(u.stack) == depth
    finally:
        undo.install(None)
