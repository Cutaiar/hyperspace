"""What a GRAPH delete takes: a wire, a node with its entry and wires, an
effect's slots; the window keeps its ground."""

from __future__ import annotations

import json

import pytest
from support.graph_edit import free_rig
from support.graphview import views
from support.ui_shell import rig as shell_rig  # noqa: F401
from support.undo import settle

from hyperspace import graph as G
from hyperspace import graphview, ui_graph
from hyperspace.outputs import Switches

from ._5 import run_of, wires_of


@pytest.fixture()
def rig(shell_rig):  # noqa: F811
    return shell_rig


def _edit(rig, devs=None):
    table = rig.router.table
    view = graphview.build(table, rig.reg, rig.router, devs, None, None)
    return graphview.Edit(table, rig.reg, rig.router, view), view


@pytest.mark.slow
def test_deleting_an_effect_takes_its_slots_and_closes_the_chain(tmp_path):
    # a cable of the run deletes as any wire: the effect it left stays, named by
    # its other wire, or by its entry once it has none, drawn faint; the effect
    # deleted goes with its wires; deleting a wire the section does not have is
    # the one refusal left
    rig, e, pushed = free_rig(tmp_path / "run", ("scene", "acid.1.slot.1.image"),
                              ("acid.1.slot.1", "wobble.1.slot.1.image"), ("wobble.1.slot.1", "output.all.image"))
    assert e.unwire("acid.1.slot.1", "wobble.1.slot.1.image") is None
    assert wires_of(rig) == {("scene", "acid.1.slot.1.image"), ("wobble.1.slot.1", "output.all.image")}
    assert e.unwire("scene", "acid.1.slot.1.image") is None
    assert G.EffectAt("acid", 1) in rig.loaded_patch.graph.spec.effects     # kept, faint
    assert "acid.1" in graphview.unreached(rig.loaded_patch.graph.spec)
    assert e.drop_node("render:acid.1") is None and e.said == "acid 1 deleted"
    assert G.EffectAt("acid", 1) not in rig.loaded_patch.graph.spec.effects
    n = len(pushed)
    assert e.unwire("scene", "output.all.image") == graphview.NO_SUCH_WIRE.format(
        wire="scene → output.all.image")
    assert len(pushed) == n
    # a run effect deleted closes the chain over it
    assert e.insert_effect(("wobble.1.slot.1", "output.all.image"), "acid") is None
    assert e.drop_node("render:acid.1") is None
    assert wires_of(rig) == {("wobble.1.slot.1", "output.all.image")}

    # `acid` unwired from both sides is kept in the section on no wire, drawn
    # faint, "reaches nothing"; saved, the loadable patch is the schema an
    # edited frame needs; undo puts its wires back
    rig, e, pushed = free_rig(tmp_path / "faint", ("scene", "acid.1.slot.1.image"),
                              ("acid.1.slot.1", "output.all.image"), undo_rig=True)
    rig.reg["acid.1.on"].set(True)
    settle(rig)
    rig.undo.clear()
    assert e.unwire("acid.1.slot.1", "output.all.image") is None
    assert e.unwire("scene", "acid.1.slot.1.image") is None and len(pushed) == 2
    spec = rig.loaded_patch.graph.spec
    assert run_of(rig) == () and wires_of(rig) == set()
    assert G.EffectAt("acid", 1) in spec.effects
    assert {"kind": "effect", "file": "acid"} in rig.loaded_patch.graph.free_doc()["nodes"]
    g = G.build_graph(views(Switches()), spec.wiring(), effects=("acid.1",))
    view = graphview.build(rig.router.table, rig.reg, rig.router, None, g, spec)
    n = view.node("render:acid.1")
    assert n is not None and n.faint and not n.idle
    assert graphview.summary(n)[0] == graphview.REACHES_NOTHING
    doc = json.loads(rig.loaded_patch.save_as("Out").read_text())
    assert doc["schema"] == "hyperspace.loadable/28"
    assert {"kind": "effect", "file": "acid"} in doc["graph"]["nodes"]
    settle(rig)
    assert rig.undo.undo()           # (both unwires inside one settle: one step)
    assert wires_of(rig) == {("scene", "acid.1.slot.1.image"), ("acid.1.slot.1", "output.all.image")}
    # wired in again, it is named by its wires alone
    rig2, e2, _ = free_rig(tmp_path / "again", ("scene", "acid.1.slot.1.image"),
                           ("acid.1.slot.1", "output.all.image"))
    assert e2.unwire("scene", "acid.1.slot.1.image") is None
    assert e2.unwire("acid.1.slot.1", "output.all.image") is None
    assert e2.wire("rout:scene", "rin:output.all/image") is None
    assert e2.place_effect(("scene", "output.all.image"), "acid.1") is None
    assert rig2.loaded_patch.graph.spec.to_json()["nodes"] == [{"kind": "hands"},
                                                                  {"kind": "camera"}]


def test_a_delete_the_patch_cannot_take_is_refused_in_words(rig, monkeypatch):
    from imgui_bundle import imgui_node_editor as ed
    monkeypatch.setattr(ed, "reject_deleted_item", lambda: None)
    st = {"note": ""}
    assert ui_graph.DELETE_NODE["output"] is ui_graph._delete_render_node
    group = graphview.VNode("group:tempo", "group", "tempo")
    ui_graph.DELETE_NODE.get(group.kind, ui_graph._fixture_node_cut)(rig.panel, st, None, group)
    assert st["note"] == graphview.NOT_REMOVABLE.format(label="tempo")
    # an LFO and an envelope go through their bank; a lane
    # envelope is kept, said
    assert ui_graph.DELETE_NODE["lfo"] is ui_graph.DELETE_NODE["env"] is ui_graph._voice_node_cut
    env = graphview.VNode("env.2", "env", "env 2")
    ui_graph.DELETE_NODE[env.kind](rig.panel, st, None, env)
    assert st["note"] == graphview.LANE_ENV_KEPT.format(label="env 2")
    table = rig.router.table
    e, _ = _edit(rig)
    e.show_macro("macro.5")
    e.connect("bus:macro.5", "base:view.bright")
    serial = table.macros_serial
    assert e.remove_node("macro.5") == []
    assert "macro.5" not in table.macros and table.macros_serial > serial


def test_deleting_a_keyed_effect_takes_its_slot_one_its_key_and_bypasses_it(tmp_path):
    # its picture is its slot 1: the chain closes over it, its aux cable goes,
    # its key goes with it and nothing brings its entry back
    rig, e, _ = free_rig(tmp_path, ("scene", "acid.1.slot.1.image"),
                         ("channel.a", "acid.1.slot.1.aux"),
                         ("acid.1.slot.1", "output.all.image"),
                         nodes=[{"kind": "channel", "channel": "a"}])
    assert e.set_key("acid.1", True) is None
    assert rig.loaded_patch.graph.spec.keys == ("acid.1.slot.1",)
    assert e.drop_node("render:acid.1") is None
    spec = rig.loaded_patch.graph.spec
    assert ("scene", "output.all.image") in wires_of(rig)
    assert not [w for w in spec.wires if G.effect_of(w.src) == "acid.1"
                or G.effect_of(w.node) == "acid.1"]
    assert spec.keys == () and not [x for x in spec.effects if x.name == "acid.1"]


def test_deleting_a_composite_closes_the_chain_over_its_first_inlet(tmp_path):
    rig, e, pushed = free_rig(tmp_path / "comp", ("scene", "acid.1.slot.1.image"),
                              ("acid.1.slot.1", "composite.1.under"),
                              ("composite.1", "output.all.image"),
                              nodes=({"kind": "composite"},))
    assert e.drop_node("render:composite.1") is None
    assert wires_of(rig) == {("scene", "acid.1.slot.1.image"), ("acid.1.slot.1", "output.all.image")}
    assert len(pushed) == 1


def test_deleting_a_group_takes_every_member_and_closes_the_chain_around_them(tmp_path):
    rig, e, pushed = free_rig(tmp_path / "grp", ("scene", "acid.1.slot.1.image"),
                              ("acid.1.slot.1", "wobble.1.slot.1.image"),
                              ("wobble.1.slot.1", "output.all.image"))
    pre = rig.loaded_patch
    pre.groups = [{"id": "group.1", "name": "pair", "open": False,
                   "nodes": ["render:acid.1", "render:wobble.1"]}]
    e.loaded_patch = pre
    assert e.delete_group("group.1") is None
    assert pre.groups == []
    assert wires_of(rig) == {("scene", "output.all.image")}
    assert pushed == ["delete pair"] and e.said == "pair deleted, with its 2 nodes"
    assert e.delete_group("group.1") == graphview.NO_GROUP.format(gid="group.1")
