"""The shape node is `shape.1` and its params `shape.1.<key>`: a `/17`
loadable patch, a `patch/8`, a `bindings/7` table, a device's send and an
install file's layout are lifted by the tool; the app reads only the lifted
form and refuses the older one in words."""

from __future__ import annotations

import pytest

from hyperspace import graph as G
from hyperspace import patches, routing, schema, view
from hyperspace.loadable import shape_state
from hyperspace.params import part_of_id
from tools.migration import bindings, fragments, loadables, machine, poseids, shapeids, shows

PLANES = ("XY", "XZ", "YZ", "XW", "YW", "ZW")


def _seventeen():
    return {"schema": "hyperspace.loadable/17", "name": "t",
            "values": {"view.shape": 3, "view.bright": 0.5, "camera.zoom": 1.5,
                       "camera.pan.x": 0.25, "camera.pan.y": -0.5, "camera.yaw": 0.2,
                       "rot.rate.XY": 2.0, "view.plane.ZW": False, "fx.face_map": 1,
                       "view.cut_through": True, "delay.1.depth": 4},
            "routes": [{"source": "lfo:1", "target": "camera.pitch", "op": "push"},
                       {"source": "lfo:2", "target": "view.cut_through", "op": "push"}],
            "layout": {"render:shape": [1, 2], "render:scene": [3, 4]},
            "graph": {"frame": "wired", "nodes": [],
                      "wires": [{"from": "shape", "to": "scene.geometry"},
                                {"from": "pattern", "to": "shape.faces"},
                                {"from": "scene", "to": "output.all.image"}],
                      "keys": []},
            "pose": {f"rot.phase.{p}": 0.1 * i for i, p in enumerate(PLANES)},
            "fractal": {"detail": 1.5},
            "dive": {"shape": "Menger sponge", "path": [1]},
            "units": {"camera.pan": "world"}}


def test_a_seventeen_names_the_shape_and_its_params_and_keeps_its_state_in_the_shape():
    got = loadables.migrate(_seventeen())
    out = got.doc
    assert out["schema"] == schema.SAVE_SCHEMA == "hyperspace.loadable/27"
    assert out["values"] == {"shape.1.form": 3, "shape.1.bright": 0.5, "shape.1.scale": 1.5,
                             "shape.1.position.x": 0.25, "shape.1.position.y": -0.5,
                             "shape.1.orientation.x": 0.0, "shape.1.orientation.y": 0.2,
                             "shape.1.orientation.z": 0.0, "shape.1.rate.XY": 2.0,
                             "shape.1.plane.ZW": False, "shape.1.face_map": 1,
                             "delay.1.depth": 4}
    assert [r["target"] for r in out["routes"]] == ["shape.1.orientation.x", "view.cut_through"]
    assert out["layout"] == {"render:shape.1": [1, 2], "render:scene": [3, 4]}
    assert [(w["from"], w["to"]) for w in out["graph"]["wires"]] == [
        ("camera.1", "scene.camera"), ("shape.1", "scene.geometry"),
        ("pattern.1", "shape.1.faces"), ("scene", "output.all.image")]
    assert not {"pose", "fractal", "dive"} & set(out)
    assert shape_state(out) == {"spin": poseids.spin({p: 0.1 * i for i, p in enumerate(PLANES)}),
                                "fractal": {"detail": 1.5},
                                "dive": {"shape": "Menger sponge", "path": [1]}}
    assert "camera.pan" not in out.get("units", {})
    # the cut-through: its value dropped, its route left dormant, both said
    assert shapeids.CUT_THROUGH_DROPPED in got.notes
    assert shapeids.CUT_THROUGH_DORMANT.format(where="a routes row") in got.notes
    assert G.read_graph(out["graph"]).notes == ()
    # once lifted, the step changes nothing
    assert shapeids.loadable(out) is out
    assert loadables.migrate(out).doc == out


def test_a_patch_eight_names_the_shape_in_its_wires_ports_and_rows():
    doc = {"schema": "hyperspace.patch/8", "name": "p", "nodes": [],
           "wires": [{"from": "shape", "to": "scene.geometry"}],
           "values": {"camera.zoom": 2.0, "view.cut_through": False},
           "routes": [{"source": "lfo:1", "target": "rot.rate.XW", "op": "push"}],
           "ports": [{"id": "out", "type": "geometry", "from": "shape", "was": "scene.geometry"},
                     {"id": "in", "type": "image", "to": "shape.faces", "was": "pattern"}],
           "layout": {"render:shape": [0, 0]}}
    notes: list[str] = []
    out = fragments.forward(doc, None, notes)
    assert out["schema"] == patches.SCHEMA == "hyperspace.patch/17"
    assert out["wires"] == [{"from": "shape.1", "to": "scene.geometry"}]
    assert out["values"] == {"shape.1.scale": 2.0}
    assert out["routes"][0]["target"] == "shape.1.rate.XW"
    assert out["ports"] == [
        {"id": "out", "type": "geometry", "from": "shape.1", "was": "scene.geometry"},
        {"id": "in", "type": "image", "to": "shape.1.faces", "was": "pattern.1"}]
    assert out["layout"] == {"render:shape.1": [0, 0]}
    assert shapeids.CUT_THROUGH_DROPPED in notes
    assert fragments.forward(out) == out


def test_a_bindings_seven_names_the_shapes_params_and_leaves_cut_through_dormant():
    doc = {"schema": "hyperspace.bindings/7", "profile": "apc40",
           "bindings": [{"source": "key:Z", "target": "camera.reset", "op": "fire"},
                        {"source": "param:view.bright", "target": "b:0", "op": "abs"},
                        {"source": "key:C", "target": "view.cut_through", "op": "toggle"}]}
    out, notes = bindings.migrate(doc)
    assert out["schema"] == routing.SCHEMA == "hyperspace.bindings/17"
    rows = [(r["source"], r["target"]) for r in out["bindings"]]
    assert rows == [("key:Z", "shape.1.reset"), ("param:shape.1.bright", "b:0"),
                    ("key:C", "view.cut_through")]
    assert ("key:C's row onto view.cut_through left dormant: cut-through is each output's "
            "now (output.<n>.cut_through)") in notes
    assert "renamed key:Z → camera.reset to key:Z → shape.1.reset (the shape node's params)" \
        in notes
    assert bindings.migrate(out)[0] == out


def test_a_devices_send_and_an_install_layout_name_the_shape_by_today_ids():
    new, notes = machine.config_text('[[devices]]\nkind = "bridge"\nrole = "b"\n'
                                     'send = ["param:camera.zoom", "param:rot.phase.XY"]\n')
    assert '"param:shape.1.scale", "param:shape.1.phase.XY"' in new
    assert len(notes) == 2
    doc = {"schema": "devices/1",
           "devices": [{"kind": "bridge", "role": "b", "send": "param:fx.face_map"}]}
    got = machine.devices_doc(doc)
    assert got is not None and got["devices"][0]["send"] == "param:shape.1.face_map"
    install = {"schema": shows.INSTALL_SCHEMA, "layout": {"render:shape": [5, 6]}}
    got = shows.install_tidy(install)
    assert got is not None and got["layout"] == {"render:shape.1": [5, 6]}
    assert shows.install_tidy(got) is None


def test_the_app_reads_no_seventeen_and_no_old_shape_id():
    assert "tools/migrate_library.py" in schema.refusal({"schema": "hyperspace.loadable/17"},
                                                        where="t")
    with pytest.raises(ValueError, match="run tools/migrate_library.py"):
        patches.forward({"schema": "hyperspace.patch/8", "name": "p"})
    assert "hyperspace.bindings/17" in routing.refusal({"schema": "hyperspace.bindings/7",
                                                       "bindings": []})
    spec = G.read_graph({"frame": "wired",
                         "wires": [{"from": "shape", "to": "scene.geometry"}]})
    assert any("no node 'shape'" in n for n in spec.notes), spec.notes
    for old in ("view.shape", "view.bright", "camera.zoom", "camera.pan.x", "camera.yaw",
                "camera.reset", "rot.rate.XY", "rot.phase.ZW", "view.plane.XW", "fx.face_map"):
        assert view.before_id_rule(old), old
    for new in ("shape.1.form", "shape.1.bright", "shape.1.scale", "shape.1.position.x",
                "shape.1.rate.XY", "instances.1.count", "output.1.cut_through"):
        assert not view.before_id_rule(new), new
    b = routing.Binding("param:camera.zoom", "b:0", "abs")
    assert "old id" in routing.sink_refusal(b)


def test_the_shapes_params_are_the_patchs_read_off_their_id():
    assert view.node_owner("shape.1.scale") == view.SHAPE == "shape.1"
    assert part_of_id("shape.1.scale") == part_of_id("shape.1.form") == "patch"


def test_an_inlets_before_names_the_shape_by_today_id():
    doc = {"schema": "hyperspace.patch/8", "name": "p",
           "nodes": [{"kind": "hands", "instance": 2}],
           "wires": [{"from": "hands.2", "to": "scene.geometry"}],
           "ports": [{"id": "in", "type": "geometry", "to": "scene.geometry",
                      "was": "hands.1", "before": "shape"}]}
    out = fragments.forward(doc)
    assert out["ports"] == [{"id": "in", "type": "geometry", "to": "scene.geometry",
                             "was": "hands.1", "before": "shape.1"}]
    assert fragments.forward(out) == out


def test_a_loop_through_the_shapes_faces_drops_the_old_wire_and_keeps_the_geometry():
    doc = {"schema": "hyperspace.preset/5", "name": "t", "values": {},
           "graph": {"nodes": [{"kind": "resize"}],
                     "wires": [{"from": "frame", "to": "fx.image"},
                               {"from": "scene", "to": "resize.1.image"},
                               {"from": "resize.1", "to": "shape.faces"}]}}
    got = loadables.migrate(doc)
    pairs = [(w["from"], w["to"]) for w in got.doc["graph"]["wires"]]
    assert ("shape.1", "scene.geometry") in pairs
    assert ("resize.1", "shape.1.faces") not in pairs
    assert any(n.startswith("wire resize.1 → shape.1.faces — ") and "loop" in n
               for n in got.notes), got.notes
    spec = G.read_graph(got.doc["graph"])
    assert spec.notes == ()
    assert G.Wire("shape.1", "scene.geometry") in spec.wiring().wires


def test_an_old_wired_frame_draws_the_pattern_on_the_shapes_faces():
    doc = {"schema": "hyperspace.preset/6", "name": "t",
           "values": {"view.pattern": 3, "view.faces": True},
           "graph": {"frame": "wired", "nodes": [],
                     "wires": [{"from": "shape", "to": "scene.geometry"},
                               {"from": "scene", "to": "output.all.image"}]}}
    got = loadables.migrate(doc).doc
    pairs = [(w["from"], w["to"]) for w in got["graph"]["wires"]]
    assert ("pattern.1", "shape.1.faces") in pairs
    spec = G.read_graph(got["graph"])
    assert spec.notes == ()
    assert G.Wire("pattern.1", "shape.1.faces") in spec.wiring().wires
