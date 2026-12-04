"""GRAPH page edits land through the patch's graph section as one undo step;
refused edits say why and change nothing."""

from __future__ import annotations

import pytest
from support.graph_edit import free_rig
from support.graph_json import Stub
from support.graph_wires import _edit_rig
from support.loadable import put
from support.undo import boot as undo_boot
from support.undo import settle

from hyperspace import graph as G
from hyperspace import graphview, loadable, undo
from hyperspace.library import LOADABLE

from ._5 import FRAME0, run_of, wires_of


def test_an_edit_lands_through_the_section_as_one_undo_step_and_a_refusal_changes_nothing(
        tmp_path):
    rig, stub, edit, pushed = _edit_rig(tmp_path / "edit")
    rig.loaded_patch.save_as("Base")
    base = rig.loaded_patch.graph.doc                  # (the startup loadable patch's /7)
    assert not rig.lib.is_dirty(LOADABLE)
    assert edit.wire("hands", "output.1.image") == (
        "wire hands → output.1.image — hands makes geometry, output.1.image takes a picture")
    assert pushed == [] and rig.loaded_patch.graph.doc == base
    assert edit.wire("hands.layer", "output.2.hands") is None
    assert pushed == ["wire hands.layer → output.2.hands"]
    assert edit.said == "wired hands.layer → output.2.hands"
    assert G.Wire("hands.layer", "output.2.hands") in stub.wiring.wires
    assert rig.lib.is_dirty(LOADABLE)
    assert loadable.GRAPH_KEY in rig.loaded_patch.document("Base")
    assert edit.wire("scene", "output.2.hands") is None          # replaces it
    wires = set(rig.loaded_patch.graph.spec.wires)
    assert G.Wire("scene", "output.2.hands") in wires
    assert G.Wire("hands.layer", "output.2.hands") not in wires
    # an effect wired after a node: a branch reaching nothing, not a
    # short-key `after`
    assert edit.wire("hands.layer", "palette.image") is None
    assert stub.wiring.placed == ()
    assert "palette" in graphview.unreached(rig.loaded_patch.graph.spec)
    assert edit.unwire("hands.layer", "palette.image") is None
    assert edit.drop_node("palette") is None
    assert edit.unwire("scene", "output.2.hands") is None
    assert not [w for w in rig.loaded_patch.graph.spec.wires if w.node == "output.2"]
    # (no default edge is left to refuse - a wire the section
    # does not have is the one refusal)
    assert edit.unwire("scene", "output.1.image") == graphview.NO_SUCH_WIRE.format(
        wire="scene → output.1.image")
    # a short-key placement is the wires it stood for once loaded, so
    # a wire out of the effect is one more wire - the rest as it was
    put(rig.home, "Placed", graph={"nodes": [{"kind": "effect", "file": "palette",
                                              "after": "hands"}]})
    rig.lib.load(LOADABLE, "Placed")
    before = set(rig.loaded_patch.graph.spec.wires)
    assert edit.wire("palette", "output.1.hands") is None
    spec = rig.loaded_patch.graph.spec
    assert set(spec.wires) - before == {G.Wire("palette", "output.1.hands")}
    assert not [e for e in spec.effects if e.placed]
    # a geometry cable: the hands into the scene is a wire before the shape
    assert edit.wire("hands", "scene.geometry") is None
    into = [w.src for w in rig.loaded_patch.graph.spec.wires if w.dst == "scene.geometry"]
    assert into == ["hands", "shape"]
    assert edit.unwire("hands", "scene.geometry") is None
    assert G.Wire("hands", "scene.geometry") not in rig.loaded_patch.graph.spec.wires

    # a wire landed by the page is one undo step: the graph and the
    # renderer's wiring come back as they were
    r = undo_boot(tmp_path / "home")
    settle(r)
    r.undo.clear()
    stub = Stub()
    r.loaded_patch.graph.attach(stub)
    before = stub.wiring.wires
    edit = graphview.Edit(graph=r.loaded_patch.graph,
                          push=lambda label: undo.push(label, load=True))
    assert edit.wire("hands.layer", "output.2.hands") is None
    settle(r)
    assert G.Wire("hands.layer", "output.2.hands") in stub.wiring.wires
    assert r.undo.undo() and r.undo.status.endswith("wire hands.layer → output.2.hands")
    assert stub.wiring.wires == before


def test_a_drag_that_closes_a_loop_is_refused_pointing_at_a_delay(tmp_path):
    # a sink loop: the dry run reads the loop at read, so `scene -> shape.faces`
    # goes red with words and nothing changes; with a delay declared,
    # `delay -> shape.faces` lands
    rig, e, pushed = free_rig(tmp_path / "sink", *FRAME0, ("scene", "output.all.image"))
    before = rig.loaded_patch.graph.spec.to_json()
    why = e.refusal("rout:scene", "rin:shape/faces")
    assert isinstance(why, str) and "a loop through the faces" in why and "delay" in why
    assert rig.loaded_patch.graph.spec.to_json() == before and pushed == []
    assert e.add_node("delay") is None and e.added == "delay"
    assert graphview.render_wire(e, "rout:delay", "rin:shape/faces", dry=True) is None

    # a plain loop (`wobble -> acid.aux` with `acid -> wobble` wired) is refused
    # in `LOOP_PLAIN`'s words, which point at a delay; wired through one it
    # lands, the section read with no notes
    rig, e, _ = free_rig(
        tmp_path / "plain", *FRAME0, ("scene", "acid.image"), ("acid", "wobble.image"),
        ("wobble", "output.all.image"),
        nodes=[{"kind": "effect", "file": "acid"}, {"kind": "effect", "file": "wobble"}])
    before = rig.loaded_patch.graph.spec.to_json()
    why = e.refusal("rout:wobble", "rin:acid/aux")
    assert isinstance(why, str) and why.startswith("wire ") and "that makes a loop (" in why
    assert why.endswith(": wire it through a delay for last frame's picture")
    assert rig.loaded_patch.graph.spec.to_json() == before
    assert e.add_node("delay") is None
    assert graphview.render_wire(e, "rout:wobble", "rin:delay/image") is None
    assert graphview.render_wire(e, "rout:delay", "rin:acid/aux") is None
    spec = rig.loaded_patch.graph.spec
    assert not spec.notes
    assert any((w.src, w.dst) == ("delay", "acid.aux") for w in spec.wires)


CHANNELS_BUT_C = [{"kind": "channel", "channel": c} for c in "abdefghi"]


def test_switch_over_the_channels_wires_the_patchs_first_eight_in_one_undo_step(tmp_path):
    rig, e, pushed = free_rig(tmp_path / "wire", ("scene", "output.all.image"),
                              ("channel.c", "pattern.media"), nodes=CHANNELS_BUT_C)
    items = graphview.picker(e)
    assert ("channels", "pattern.media", "faces media") in items
    assert ("channels", "backdrop.image", "backdrop") in items
    assert e.switch_channels("pattern.media") is None and e.added == "switch"
    got = wires_of(rig)
    for i, c in enumerate("abcdefgh", 1):
        assert (f"channel.{c}", f"switch.in{i}") in got
    assert not any(src == "channel.i" for src, _ in got)
    assert ("switch", "pattern.media") in got and ("channel.c", "pattern.media") not in got
    assert rig.reg["switch.select"].value == 3 and len(pushed) == 1
    assert e.switch_channels("backdrop.image") is None and e.added == "switch.2"
    assert ("switch.2", "backdrop.image") in wires_of(rig)
    assert rig.reg["switch.2.select"].value == 1 and len(pushed) == 2
    assert e.switch_channels("output.1.image") == (
        "a switch over the channels goes into pattern.media or backdrop.image")

    # the switch, its nine wires and its `select` are one undo step
    rig, e, _ = free_rig(tmp_path / "undo", ("scene", "output.all.image"),
                         ("channel.c", "pattern.media"), nodes=CHANNELS_BUT_C, undo_rig=True)
    assert e.switch_channels("pattern.media") is None
    assert rig.reg["switch.select"].value == 3
    settle(rig)
    assert len(rig.undo.stack) == 1 and rig.undo.undo()
    assert wires_of(rig) == {("scene", "output.all.image"), ("channel.c", "pattern.media")}
    assert rig.loaded_patch.graph.spec.switches == () and "switch.select" not in rig.reg


@pytest.mark.slow
def test_inserting_an_effect_on_a_cable_is_one_undo_step_with_its_on_value(tmp_path):
    rig, e, pushed = free_rig(tmp_path / "cable", ("scene", "output.all.image"),
                              ("channel.a", "shape.faces"), undo_rig=True)
    cable = graphview.VCable("c", "rout:channel.a", "rin:shape/faces", graphview.IMAGE,
                             kind="render")
    # no wire, node or placement holds kaleido, so it is instance 1
    assert e.insert_effect(cable, "kaleido") is None and e.added == "kaleido"
    got = wires_of(rig)
    assert ("channel.a", "kaleido.image") in got and ("kaleido", "shape.faces") in got
    assert ("channel.a", "shape.faces") not in got and len(pushed) == 1
    settle(rig)
    assert rig.undo.undo()
    assert ("channel.a", "shape.faces") in wires_of(rig)
    assert "kaleido" not in {x.name for x in rig.loaded_patch.graph.spec.effects}
    assert e.insert_effect(("scene", "output.all.image"), "acid") is None
    assert run_of(rig) == ("acid",)
    assert ("scene", "output.all.image") not in wires_of(rig)
    assert e.insert_effect(cable, "teapot") == "no teapot effect in this build"

    # the insert and its `on` are one undo step: the effect leaves the cable
    # and `fx.kaleido.on` goes back off
    rig, e, _ = free_rig(tmp_path / "on", ("scene", "output.all.image"), undo_rig=True)
    assert "fx.kaleido.on" not in rig.reg            # not in the section
    assert e.insert_effect(("scene", "output.all.image"), "kaleido") is None
    assert rig.reg["fx.kaleido.on"].value is True
    settle(rig)
    assert len(rig.undo.stack) == 1 and rig.undo.undo()
    assert "fx.kaleido.on" not in rig.reg           # gone with its node
    assert run_of(rig) == () and wires_of(rig) == {("scene", "output.all.image")}
