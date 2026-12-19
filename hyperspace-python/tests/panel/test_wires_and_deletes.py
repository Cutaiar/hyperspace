"""One wire per port; what a delete takes and what it keeps."""

from __future__ import annotations

from support.graph_wires import _edit_rig
from support.loadable import put
from support.ui_shell import frame
from support.ui_shell import rig as shell_rig  # noqa: F401

from hyperspace import graphview, ui_client, ui_graph
from hyperspace.library import LOADABLE


def test_deleting_a_node_closes_the_chain_over_it_and_keeps_what_others_name(tmp_path):
    """A node deleted out of a chain is bypassed — what fed it wired on into what
    it fed. Into a knob the bypass keeps the cable's depth; where what fed it is
    a picture (To field's input), a knob or field port cannot take it, so that
    cable goes and the deletion lands. Wave named only by the cable from To
    field into its Waves (a loaded patch's wires, no entry) stays in the
    declared nodes when To field goes."""
    rig, _, edit, _ = _edit_rig(tmp_path)
    for f in ("line", "scale", "wave", "tofield", "displace"):
        assert edit.add_node("effect", f) is None
    assert edit.wire("rout:line.1.slot.1", "rin:scale.1.slot.1/image") is None
    assert edit.wire("rout:scale.1.slot.1", "rin:wave.1/amount") is None
    w = next(w for w in rig.loaded_patch.graph.spec.wires if w.dst == "wave.1.amount")
    assert edit.set_depth(w, 0.125) is None
    assert edit.drop_node("scale.1") is None
    got = [w for w in rig.loaded_patch.graph.spec.wires if w.dst == "wave.1.amount"]
    assert [(w.src, w.depth) for w in got] == [("line.1.slot.1", 0.125)]
    # a picture fed To field: neither the knob nor Displace's field port takes it
    assert edit.wire("scene", "tofield.1.slot.1.image") is None
    assert edit.wire("rout:tofield.1.slot.1", "rin:wave.1/waves") is None
    assert edit.wire("rout:tofield.1.slot.1", "rin:displace.1.slot.1/field") is None
    assert edit.drop_node("tofield.1") is None
    wires = rig.loaded_patch.graph.spec.wires
    assert not [w for w in wires if w.dst in ("wave.waves", "displace.1.slot.1.field")]

    put(rig.home, "Only", graph={"frame": "wired", "nodes": [], "wires": [
        {"from": "shape.1", "to": "scene.geometry"}, {"from": "scene", "to": "tofield.1.slot.1.image"},
        {"from": "tofield.1.slot.1", "to": "wave.1.waves"}]})
    rig.lib.load(LOADABLE, "Only")
    assert "wave.1" in graphview._named(rig.loaded_patch.graph.doc)
    assert edit.drop_node("tofield.1") is None
    assert "wave.1" in graphview._named(rig.loaded_patch.graph.doc)
    assert "tofield.1" not in graphview._named(rig.loaded_patch.graph.doc)


def test_a_cable_deleted_with_its_node_goes_with_it_or_on_its_own_when_the_node_is_refused(
        shell_rig, monkeypatch):  # noqa: F811
    """The Delete key on a render node and one of its cables: the cable is
    no command of its own while the node's drop is on its way; if the
    engine lands the drop the cable went with it, and if it refuses the
    node the cable is taken out by itself."""
    panel = shell_rig.panel
    frame(panel, "graph")
    st = ui_graph._state(panel)
    view = st["view"]
    monkeypatch.setattr(ui_graph.ed, "accept_deleted_item", lambda *a, **k: True)
    monkeypatch.setattr(ui_graph.ed, "reject_deleted_item", lambda *a, **k: None)
    cut: list[str] = []
    monkeypatch.setattr(ui_graph, "disconnect", lambda panel, c: cut.append(c.id))
    for refused in ("the engine's words", None):
        drop = ui_client.Asked()
        monkeypatch.setattr(ui_graph, "delete_render_node", lambda panel, st, n, drop=drop: drop)
        n = view.node("render:scene")
        c = next(x for x in view.cables_of(n.id) if x.kind == "render")
        st["dropped"], cut[:] = {}, []
        ui_graph._delete_render_node(panel, st, view, n)
        ui_graph._delete_render_cable(panel, st, view, c)
        assert cut == []
        drop.settle(refused)
        assert cut == ([c.id] if refused else [])
