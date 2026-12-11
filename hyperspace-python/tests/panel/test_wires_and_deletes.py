"""One wire per port; what a delete takes and what it keeps."""

from __future__ import annotations

from support.graph_wires import _edit_rig
from support.loadable import put

from hyperspace import graphview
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
