"""A picture-graph edit on GRAPH lands only if the section reads clean, as one
undo step; one that makes no difference says so and pushes none."""

from __future__ import annotations

import json

import pytest
from support.graph_edit import free_rig
from support.graph_wires import _edit_rig
from support.loadable import put
from support.media_loadable import save_text
from support.ui_pane import _focus_rig, _spills, _st
from support.ui_shell import frame
from support.ui_shell import rig as shell_rig  # noqa: F401
from support.undo import settle

from hyperspace import framewords as W
from hyperspace import graph as G
from hyperspace import graphview, ui_graph, ui_menu
from hyperspace.library import LOADABLE
from hyperspace.params import key_ids
from hyperspace.ui import PAGE_KEYS, shows_line

from ._2 import ACID, DEFAULT, pairs_of, section_with


@pytest.fixture()
def edit_rig(tmp_path):
    rig, stub, edit, pushed = _edit_rig(tmp_path / "edit")
    put(rig.home, "Plain", graph={"frame": "wired", "nodes": [], "wires": [
        {"from": "shape.1", "to": "scene.geometry"}, {"from": "scene", "to": "output.all.image"}]})
    rig.lib.load(LOADABLE, "Plain")
    return rig, stub, edit, pushed


def test_keying_a_node_is_one_undo_step_that_saves_and_reloads(edit_rig, shell_rig):  # noqa: F811
    """`set_key` puts the node in the section's keys and its knobs appear; the
    knobs save with the patch, and a load of the save lands them; off again,
    they go. A node that makes no picture is refused in words. GRAPH's node
    menu has **black is clear** on a picture node (absent on a shape), and a
    keyed node's knobs are on its own canvas node."""
    keyed, stub, edit, pushed = edit_rig
    assert edit.set_key("scene", True) is None
    assert keyed.loaded_patch.graph.spec.keys == ("scene",) and len(pushed) == 1
    assert stub.wiring.keys == ("scene",)
    assert all(i in keyed.reg for i in key_ids("scene"))
    assert graphview.keyed(edit, "scene") and "black is clear" in edit.said
    keyed.reg["scene.key.level"].set(0.25)
    doc = json.loads(save_text(keyed, "keyed"))
    assert doc["graph"]["keys"] == ["scene"] and doc["values"]["scene.key.level"] == 0.25
    assert edit.set_key("scene", False) is None
    assert "keys" not in keyed.loaded_patch.document("x")["graph"]
    assert not any(i in keyed.reg for i in key_ids("scene"))
    assert keyed.loaded_patch.load_doc(doc) == [] and keyed.loaded_patch.notes == []
    assert keyed.reg["scene.key.level"].value == 0.25
    assert edit.set_key("shape.1", True) == graphview.KEY_NO_PICTURE.format(name="shape.1")

    # the node menu: unchecked on a picture node, picked it keys the node and
    # the row is checked; absent on a geometry
    panel = shell_rig.panel
    panel.library.loaded_patch.new((0.0, 0.0))
    frame(panel, "graph")
    view = ui_graph._state(panel)["view"]

    def items_of(node):
        m = ui_menu.Menu("t.menu")
        ui_graph.render_node_menu(panel, view.node(node), m)
        return m, {row.label: row for row in m.walk() if row.kind == ui_menu.ITEM}

    m, items = items_of("render:scene")
    row = items[ui_graph.KEY_ITEM]
    assert row.checked is False
    assert m.pick(row.id)
    assert panel.library.loaded_patch.graph.spec.keys == ("scene",)
    assert "scene.key.level" in shell_rig.reg
    frame(panel, "graph")
    view = ui_graph._state(panel)["view"]
    _, items = items_of("render:scene")
    assert items[ui_graph.KEY_ITEM].checked is True
    _, items = items_of("render:shape.1")
    assert ui_graph.KEY_ITEM not in items

    # the selection: a keyed scene's and a keyed effect's knobs are on their
    # own canvas nodes, and no node of their own appears for them
    panel.library.loaded_patch.new((0.0, 0.0))
    e = ui_graph.render_edit(panel)
    assert e.insert_effect(("scene", "output.all.image"), "fade") is None
    assert e.set_key("scene", True) is None and e.set_key("fade.1", True) is None
    for _ in range(2):
        frame(panel, "graph")
    view = ui_graph._state(panel)["view"]
    for node in ("scene", "fade.1"):
        ports = {p.param for p in view.node(f"render:{node}").ports if p.param}
        assert set(key_ids(G.picture_of(node))) <= ports, node
    assert not any(n.id == "group:key" for n in view.nodes)


@pytest.mark.slow
@pytest.mark.parametrize("layout", ["band", "min", "default"])
def test_keying_a_channel_in_its_side_pane_by_the_mouse_fits_at_three_widths(
        shell_rig, monkeypatch, layout):  # noqa: F811
    """Channel A selected on GRAPH, its side pane driven by control id: the
    switch is drawn and the knobs are not; a click keys `channel.a` in the
    graph (the same edit as GRAPH's menu) and its knobs appear, none past the
    pane's right edge at any width; a typed level lands; a second click
    un-keys it."""
    knobs = [i for i in key_ids("channel.a") if not i.endswith((".keep", ".invert"))]
    r = shell_rig
    d = _focus_rig(r, monkeypatch, layout)
    r.reg["ui.page"].set(PAGE_KEYS.index("graph"))
    ui_graph.select_node(r.panel, "channel.a")
    d.run(d.wait(4))
    assert "media.a.key" in d.rects and not any(k in d.rects for k in knobs)
    d.run(d.click("media.a.key"), d.park(), d.wait(2))
    assert r.panel.library.loaded_patch.graph.spec.keys == ("channel.a",)
    assert all(k in d.rects for k in knobs), sorted(k for k in knobs if k not in d.rects)
    assert not _spills(d, _st(r)), sorted(_spills(d, _st(r)))
    d.run(d.enter("channel.a.key.level", 0.1))
    assert r.reg["channel.a.key.level"].value == pytest.approx(0.1)
    d.run(d.click("media.a.key"), d.park(), d.wait(2))
    assert r.panel.library.loaded_patch.graph.spec.keys == ()
    assert not any(k in d.rects for k in knobs)


def test_a_knob_field_is_wired_with_its_depth_as_one_undo_step(tmp_path):
    """On GRAPH: a field cable dropped on Wave's Amount row wires
    `line → wave.amount`; its menu's depth lands one undo step, saved in the
    loadable patch as the wire's `depth`; a field dropped on Along is refused
    in words, nothing changed."""
    rig, stub, edit, pushed = _edit_rig(tmp_path)
    assert edit.add_node("effect", "line") is None
    assert edit.add_node("effect", "wave") is None
    n = len(pushed)
    assert edit.wire("rout:line.1.slot.1", "param:wave.1.amount") is None
    w = next(w for w in rig.loaded_patch.graph.spec.wires if w.dst == "wave.1.amount")
    assert w == G.Wire("line.1.slot.1", "wave.1.amount") and w.depth == 1.0
    choices = dict(graphview.depth_choices(w))
    assert set(choices) >= {1.0, 0.5, -0.5, 0.125, 0.0625}        # Amount spans 0 … 0.5
    assert edit.set_depth(w, 0.125) is None
    assert len(pushed) == n + 2
    w = next(w for w in rig.loaded_patch.graph.spec.wires if w.dst == "wave.1.amount")
    assert w.depth == 0.125
    assert {"from": "line.1.slot.1", "to": "wave.1.amount", "depth": 0.125} in rig.loaded_patch.graph.doc["wires"]
    assert next(x for x in stub.wiring.wires if x.dst == "wave.1.amount").depth == 0.125
    said = edit.wire("rout:line.1.slot.1", "base:wave.1.along")
    assert said is not None and "a choice takes no field" in said
    assert graphview.depth_choices(G.Wire("scene", "wave.1.slot.1.image")) == []


def test_hands_through_writes_only_its_wires_and_refuses_in_words(tmp_path):
    """`set_through(e, 2, True)` lands `through_wires(…, 2)` — the composite and
    a slot of each effect of the run into the window's picture, `ground` on its
    hands, the guide bus kept, one undo step; `False` takes them and their wires
    away, the section its former `to_json()` again. A picture picked while
    through is that one wire. A window with a picture of its own, no picture, or
    its own hands is refused and nothing changes."""
    rig, e, pushed = free_rig(tmp_path / "on", *pairs_of(ACID), nodes=ACID["nodes"])
    e.loaded_patch = rig.loaded_patch
    gs = rig.loaded_patch.graph
    before = gs.spec.to_json()
    want = W.through_wires(G.read_graph(before), 2)
    assert graphview.set_through(e, 2, True) is None and len(pushed) == 1
    got = gs.spec.to_json()
    assert all(x in got["nodes"] for x in want if "kind" in x)
    assert all(x in got["wires"] for x in want if "kind" not in x)
    guide = [x for x in before["wires"] if x["to"] == "output.2.guide"]
    assert [x for x in got["wires"] if x["to"] == "output.2.guide"] == guide
    assert G.through_layer(gs.spec.wiring(), 2) == "hands.1.layer"
    assert graphview.is_through(gs.spec, 2) and not graphview.is_through(gs.spec, 1)
    assert shows_line(gs.spec, 2)
    assert graphview.set_through(e, 2, True) is None and e.said == "already so"
    assert len(pushed) == 1
    assert graphview.set_through(e, 2, False) is None and len(pushed) == 2
    assert gs.spec.to_json() == before
    # a picture picked while through: that one wire — the chain stays,
    # reaching nothing (faint), and so does the ground on the hands
    assert graphview.set_through(e, 2, True) is None
    thru = gs.spec.to_json()
    assert graphview.set_picture(e, "output.2.image", "scene") is None
    got = gs.spec.to_json()
    assert got["nodes"] == thru["nodes"]
    assert sorted(map(str, got["wires"])) == sorted(map(str, [
        *(x for x in thru["wires"] if x["to"] != "output.2.image"),
        {"from": "scene", "to": "output.2.image"}]))
    assert "composite.2" in graphview.unreached(gs.spec)
    # acid's slot 2 reaches nothing; acid's node, reached by its own
    # slot, is drawn as it was
    assert "acid.1.slot.2" not in G.reaches(gs.spec) and "acid.1" not in graphview.unreached(gs.spec)
    # refused: a window with its own picture
    steps = len(pushed)
    why = graphview.set_through(e, 2, True)
    assert why == graphview.THROUGH_OWN_PICTURE.format(label="Output 2", src="Scene")
    assert len(pushed) == steps and gs.spec.to_json() == got

    # refused: a window whose picture cable from All outputs is cut, and one
    # whose hands port is wired; each changes nothing
    for name, setup in (("no_picture", lambda e: e.unwire("output.2.image")),
                        ("own_hands", lambda e: e.wire("hands.1.layer", "output.2.hands"))):
        rig, e, pushed = free_rig(tmp_path / name, *pairs_of(ACID), nodes=ACID["nodes"])
        e.loaded_patch = rig.loaded_patch
        assert setup(e) is None
        steps, held = len(pushed), rig.loaded_patch.graph.spec.to_json()
        why = graphview.set_through(e, 2, True)
        assert isinstance(why, str) and why, name
        assert len(pushed) == steps and rig.loaded_patch.graph.spec.to_json() == held, name


def test_picking_an_outputs_picture_wires_it_and_already_so_pushes_nothing(tmp_path):
    """OUTPUT's combo offers every channel whose bin holds a source, though
    nothing wires it yet, and not an empty one nor a filled one on a delay's
    input; its pick wires `channel.<c>` straight into the window's picture (or
    All outputs'), one landing. "Nothing" is `ground` there; "as All outputs"
    removes the override; undo steps back through each; a pick that is so
    already lands nothing."""
    from types import SimpleNamespace as NS

    reg = NS(media=NS(channels={"a": NS(bin=[None, None]), "c": NS(bin=[None, "clip-1"]),
                                "b": NS(bin=["still-2"])}))
    spec = G.read_graph(DEFAULT)
    got = graphview.picture_choices(spec, "output.2.image", reg)
    # the faces' pattern is a picture of the graph's: a wire's
    assert got == ["as All outputs", "nothing", "delay.1", "pattern.1", "scene", "hands.1.layer",
                   "fade.1.slot.1", "trail.1.slot.1", "composite.1", "resize.1", "channel.b",
                   "channel.c"]
    assert graphview.picture_choices(spec, "output.all.image", reg)[-2:] == [
        "channel.b", "channel.c"]
    assert "channel.b" not in graphview.picture_choices(spec, "delay.1.image", reg)
    # a channel the graph wires already is listed once, where the graph has it
    both = G.read_graph(section_with(DEFAULT, ("channel.c", "shape.1.faces")))
    assert graphview.picture_choices(both, "output.2.image", reg) == [
        "as All outputs", "nothing", "delay.1", "channel.c", "scene", "hands.1.layer",
        "fade.1.slot.1", "trail.1.slot.1", "composite.1", "resize.1", "channel.b"]
    rig, e, pushed = free_rig(tmp_path / "pick", *pairs_of(DEFAULT), nodes=DEFAULT["nodes"])
    assert graphview.set_picture(e, "output.2.image", "channel.b") is None
    assert G.Wire("channel.b", "output.2.image") in rig.loaded_patch.graph.spec.wires
    assert len(pushed) == 1
    assert graphview.set_picture(e, "output.all.image", "channel.c") is None
    assert G.Wire("channel.c", "output.all.image") in rig.loaded_patch.graph.spec.wires
    assert len(pushed) == 2

    # (the section's own wire first: the order a landing writes, `_frame_order`)
    section = {**DEFAULT, "wires": [{"from": "channel.a", "to": "shape.1.faces"},
                                    *(w for w in DEFAULT["wires"] if w["to"] != "shape.1.faces")]}
    rig, e, pushed = free_rig(tmp_path / "undo", *pairs_of(section), nodes=section["nodes"],
                              undo_rig=True)
    before = rig.loaded_patch.graph.spec.to_json()
    assert graphview.set_picture(e, "output.2.image", "channel.a") is None
    spec = rig.loaded_patch.graph.spec
    assert G.Wire("channel.a", "output.2.image") in spec.wires and len(pushed) == 1
    assert graphview.picture_now(spec, "output.2.image") == "channel.a"
    settle(rig)
    assert graphview.set_picture(e, "output.2.image", "nothing") is None
    assert G.Wire("ground", "output.2.image") in rig.loaded_patch.graph.spec.wires
    settle(rig)
    assert graphview.set_picture(e, "output.2.image", "as All outputs") is None
    assert rig.loaded_patch.graph.spec.to_json() == before and len(pushed) == 3
    settle(rig)
    # (a pick that is so already lands nothing)
    assert graphview.set_picture(e, "output.2.image", "as All outputs") is None
    assert e.said == "already so" and len(pushed) == 3
    assert rig.undo.undo()
    assert G.Wire("ground", "output.2.image") in rig.loaded_patch.graph.spec.wires
    assert rig.undo.undo()
    assert G.Wire("channel.a", "output.2.image") in rig.loaded_patch.graph.spec.wires
    assert rig.undo.undo()
    assert rig.loaded_patch.graph.spec.to_json() == before
    # the same refusals GRAPH gives: a picture is no geometry
    assert graphview.set_picture(e, "output.2.image", "shape") is not None
    # All outputs' block: "nothing" takes its picture's wire away
    assert graphview.set_picture(e, "output.all.image", "nothing") is None
    assert graphview.picture_now(rig.loaded_patch.graph.spec, "output.all.image") == "nothing"


def test_an_edit_that_would_loop_or_mismatch_a_port_is_refused_and_changes_nothing(tmp_path):
    """A wire that would close a loop and one into a port of the wrong type are
    each refused on the head (`wire`) and on the drag (`wire_refusal`), the
    section, the undo stack and the dirty dot unchanged."""
    rig, e, pushed = free_rig(
        tmp_path, ("shape.1", "scene.geometry"), ("scene", "acid.1.slot.1.image"), ("acid.1.slot.1", "wobble.1.slot.1.image"),
        ("wobble.1.slot.1", "output.all.image"),
        nodes=[{"kind": "effect", "file": "acid"}, {"kind": "effect", "file": "wobble"}],
        undo_rig=True)
    section = rig.loaded_patch.graph.spec.to_json()
    steps, dirty = list(rig.undo.stack), rig.lib.is_dirty(LOADABLE)
    for src, dst in (("rout:wobble.1.slot.1", "rin:acid.1.slot.1/aux"),            # a loop
                     ("rout:hands.1", "rin:output.all/image")):    # geometry into a picture port
        drag = e.wire_refusal(src, dst)
        head = e.wire(src, dst)
        assert isinstance(head, str) and head and head == drag, (src, dst)
        assert rig.loaded_patch.graph.spec.to_json() == section
        assert pushed == [] and list(rig.undo.stack) == steps
        assert rig.lib.is_dirty(LOADABLE) == dirty
