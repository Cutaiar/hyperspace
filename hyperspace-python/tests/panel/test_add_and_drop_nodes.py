"""The picker, starters, numbering, splicing onto a cable, LFO and envelope banks."""

from __future__ import annotations

from types import SimpleNamespace as NS

from support.graph_edit import free_rig
from support.ui_shell import frame

from hyperspace import envelope, graphview, ui_graph, ui_seq, undo
from hyperspace import ui_effect_picker as fxpick
from hyperspace.routing import Bindings, Router

from ._2 import bank_rig, bank_undo  # noqa: F401


def test_a_node_dropped_on_a_cable_is_spliced_into_it(tmp_path):
    """An instance 1's entry that says `slots`, put on a cable (`place_node`),
    stays, and its slots with it; the landed section reads clean. How near a
    dropped node must come to a cable grows with the canvas zoomed out, so it is
    never under `NEAR` screen px; zoomed in it stays `NEAR`."""
    rig, e, pushed = free_rig(
        tmp_path, ("scene", "output.all.image"), ("acid.1.slot.2", "output.2.image"),
        nodes=[{"kind": "effect", "file": "acid", "slots": 2}])
    assert e.place_node(("scene", "output.all.image"), "acid.1") is None
    gs = rig.loaded_patch.graph
    assert [n for n in gs.doc["nodes"] if n["kind"] == "effect"] == [
        {"kind": "effect", "file": "acid", "slots": 2}]
    assert not gs.spec.notes
    wires = {(w.src, w.dst) for w in gs.spec.wires}
    assert {("scene", "acid.1.slot.1.image"), ("acid.1.slot.1", "output.all.image"),
            ("acid.1.slot.2", "output.2.image")} <= wires
    assert len(pushed) == 1

    assert graphview.drop_reach() == graphview.NEAR
    assert graphview.drop_reach(0.5) == graphview.NEAR
    assert graphview.drop_reach(4.0) == 4 * graphview.NEAR


def test_a_node_with_several_inlets_asks_which_on_release_and_a_source_takes_over(tmp_path):
    rig, e, pushed = free_rig(
        tmp_path, ("scene", "composite.1.under"), ("channel.c", "composite.1.over"),
        ("composite.1", "acid.1.slot.1.image"), ("acid.1.slot.1", "output.all.image"), ("channel.a", "pattern.1.media"),
        nodes=[{"kind": "composite"}])
    gs = rig.loaded_patch.graph

    def wires():
        return {(w.src, w.dst) for w in gs.spec.wires}
    before, steps = wires(), len(pushed)
    # two inlets: asked which, and nothing lands until answered
    asked = e.place_node(("acid.1.slot.1", "output.all.image"), "composite.1")
    assert asked == graphview.PICK_INLET.format(name="composite.1", ports="under or over",
                                           src="acid.1.slot.1")
    assert wires() == before and len(pushed) == steps
    assert e.place_node(("acid.1.slot.1", "output.all.image"), "composite.1", "between")
    assert wires() == before and len(pushed) == steps
    # answered: it lands
    assert e.place_node(("acid.1.slot.1", "output.all.image"), "composite.1", "under") is None
    assert {("acid.1.slot.1", "composite.1.under"), ("composite.1", "output.all.image")} <= wires()
    assert len(pushed) == steps + 1
    # a source dropped on a cable takes it over, and says what it leaves
    assert e.place_node(("composite.1", "output.all.image"), "channel.a") is None
    assert ("channel.a", "output.all.image") in wires()
    assert ("channel.a", "pattern.1.media") not in wires()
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


def test_a_cloud_device_pick_offers_the_listed_roles_the_named_one_and_none():
    devs = [NS(kind="cloud", role="scan"), NS(kind="kinect", role="room")]

    def edit(*clouds):
        return graphview.Edit(graph=NS(renderer=NS(cloud_source=devs), spec=NS(clouds=clouds)))

    named = edit(NS(name="cloud", device="room"), NS(name="cloud.2", device=""))
    assert graphview.cloud_device(named, "cloud") == "room"
    assert graphview.cloud_device_choices(named, "cloud") == (["scan", "room", ""], 1)
    assert graphview.cloud_device_choices(named, "cloud.2") == (["scan", "room", ""], 2)
    # a role the patch names that this Mac does not list stays in the pick, and none is last
    away = edit(NS(name="cloud", device="stage"))
    assert graphview.cloud_device_choices(away, "cloud") == (["scan", "room", "stage", ""], 2)
    assert ui_graph.cloud_device_names(["scan", "stage", ""], ["scan", "room"]) == [
        "scan", ui_graph.CLOUD_DEVICE_ABSENT.format(role="stage"), "none"]


def test_an_envelope_added_or_removed_is_one_undo_step_through_its_bank(bank_rig):  # noqa: F811
    """The SEQ page's chips (add_env, remove_env) are one undo step each, and
    × asks nothing."""
    rig = bank_rig
    try:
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
    # each bank's own door beside the canvas's: an envelope has the SEQ page's
    # chip, an LFO the canvas alone
    adds = {"lfo": (rig.lfos, lambda: None, "lfo.5"),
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
    frame(panel, "seq")                              # the disabled chip draws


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
