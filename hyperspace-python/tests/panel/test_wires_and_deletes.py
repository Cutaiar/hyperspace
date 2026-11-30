"""One wire per port; what a delete takes and what it keeps."""

from __future__ import annotations

from support.graph_edit import free_rig
from support.graph_wires import _edit_rig
from support.loadable import put

from hyperspace import graphview
from hyperspace.library import LOADABLE

from ._2 import DEFAULT, pairs_of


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
    assert edit.wire("rout:line", "rin:scale/image") is None
    assert edit.wire("rout:scale", "rin:wave/amount") is None
    w = next(w for w in rig.loaded_patch.graph.spec.wires if w.dst == "wave.amount")
    assert edit.set_depth(w, 0.125) is None
    assert edit.drop_node("scale") is None
    got = [w for w in rig.loaded_patch.graph.spec.wires if w.dst == "wave.amount"]
    assert [(w.src, w.depth) for w in got] == [("line", 0.125)]
    # a picture fed To field: neither the knob nor Displace's field port takes it
    assert edit.wire("scene", "tofield.image") is None
    assert edit.wire("rout:tofield", "rin:wave/waves") is None
    assert edit.wire("rout:tofield", "rin:displace/field") is None
    assert edit.drop_node("tofield") is None
    wires = rig.loaded_patch.graph.spec.wires
    assert not [w for w in wires if w.dst in ("wave.waves", "displace.field")]

    put(rig.home, "Only", graph={"frame": "wired", "nodes": [], "wires": [
        {"from": "shape", "to": "scene.geometry"}, {"from": "scene", "to": "tofield.image"},
        {"from": "tofield", "to": "wave.waves"}]})
    rig.lib.load(LOADABLE, "Only")
    assert "wave" in graphview._named(rig.loaded_patch.graph.doc)
    assert edit.drop_node("tofield") is None
    assert "wave" in graphview._named(rig.loaded_patch.graph.doc)
    assert "tofield" not in graphview._named(rig.loaded_patch.graph.doc)


def test_the_camera_is_never_deleted(tmp_path):
    """The camera is no fixture node: its position is the loadable patch's, and
    no door names it for a delete."""
    assert "camera" not in graphview.FIXTURE_KINDS and "camera" in graphview.ALWAYS_KINDS
    cam = graphview.VNode("render:camera", "render", "Camera")
    assert graphview.home(cam) == graphview.PATCH_SECTION
    got, why = graphview.spec_name("render:camera")
    assert got is None and why == graphview.CAMERA_KEPT.format(label="Camera")
    rig, e, pushed = free_rig(tmp_path, *pairs_of(DEFAULT), nodes=DEFAULT["nodes"])
    before = rig.loaded_patch.graph.spec.to_json()
    why = e.drop_node("render:camera")
    assert why == graphview.CAMERA_KEPT.format(label="Camera")
    assert rig.loaded_patch.graph.spec.to_json() == before and pushed == []
