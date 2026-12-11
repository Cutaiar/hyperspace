"""A placed node's turn and a point cloud's place by their pose params, and a
saved spin by its quaternions, in every stored surface
(`tools/migration/poseids.py`), and the app reads only today's form."""

from __future__ import annotations

import copy
import json
import math

import numpy as np
import pytest
from support.loadable import put
from support.undo import boot

from hyperspace import geometry as G
from hyperspace import headless, loadable, patches, routing, schema
from hyperspace import world as W
from hyperspace.view import ShapeState, orientation_of
from tools.migration import bindings, fragments, loadables, machine, poseids

SPONGE = G.shape_index("Menger sponge")


def test_the_rename_and_the_angles_into_a_rotation_vector():
    assert poseids.rename("shape.2.yaw") == "shape.2.orientation.y"
    assert poseids.rename("shape.1.pitch") == "shape.1.orientation.x"
    assert poseids.rename("cloud.3.pitch") == "cloud.3.orientation.x"
    assert poseids.rename("cloud.1.pan.y") == "cloud.1.position.y"
    assert poseids.rename("param:shape.1.yaw") == "param:shape.1.orientation.y"
    for same in ("shape.1.position.x", "camera.1.yaw", "hand:right.room.yaw", "shape.1.scale",
                 "motion:pitch", None, 3):
        assert poseids.rename(same) == same
    # one angle alone is its axis's part, exactly; both, the turn yaw then pitch
    assert poseids.orientation(0.2, 0.0) == [0.0, 0.2, 0.0]
    assert poseids.orientation(0.0, -0.3) == [-0.3, 0.0, 0.0]
    r = poseids.orientation(0.4, 0.25)
    assert np.allclose(W.rot3(W.qexp(r)), G.turn_matrix(0.4, 0.25), atol=1e-12)
    assert r == orientation_of(0.4, 0.25)


def test_a_saved_pose_becomes_the_spin_it_draws():
    pose = {"XY": 0.3, "XZ": -0.7, "YZ": 1.1, "XW": 0.5, "YW": -0.9, "ZW": 1.3}
    spin = poseids.spin(pose)
    assert np.allclose(W.pair_matrix((spin["ql"], spin["qr"])),
                       G.rot_matrix(list(pose.values())), atol=1e-8)
    assert poseids.spin({"XY": 0.3}) is None and poseids.spin(None) is None
    s = ShapeState(form=3)
    s.set_spin(spin["ql"], spin["qr"])
    assert np.allclose(s.spin_matrix(), G.rot_matrix(list(pose.values())), atol=1e-8)


def _twenty_four() -> dict:
    return {"schema": "hyperspace.loadable/24", "name": "shape.1.yaw", "note": "a turn",
            "values": {"shape.1.scale": 1.5, "shape.1.yaw": 0.4, "shape.1.position.x": 0.1,
                       "shape.1.pitch": 0.25, "cloud.1.yaw": 0.2, "cloud.1.pan.x": 0.3,
                       "cloud.1.pan.y": -0.2},
            "routes": [{"source": "motion:roll", "target": "shape.1.yaw", "op": "push",
                        "value": 0.5},
                       {"source": "lfo.1", "target": "cloud.1.pan.y", "op": "add", "depth": 0.2}],
            "desk": [{"source": "cc:0:16", "target": "shape.1.pitch", "op": "abs"}],
            "macros": {"macro.1": {"label": "turn", "subs": [{"base": "shape.1.yaw",
                                                              "from": 0.0, "to": 1.0}]}},
            "graph": {"frame": "wired",
                      "nodes": [{"kind": "camera"}, {"kind": "cloud", "device": "kinect"}],
                      "wires": [{"from": "camera.1", "to": "scene.camera"},
                                {"from": "shape.1", "to": "scene.geometry"},
                                {"from": "cloud.1", "to": "scene.geometry"},
                                {"from": "scene", "to": "output.all.image"}],
                      "keys": []},
            "state": {"shape.1": {"pose": {"XY": 0.0, "XZ": 0.0, "YZ": 1.0, "XW": 0.5,
                                           "YW": 0.0, "ZW": 0.0}}}}


def test_a_loadable_twenty_four_names_the_pose_by_its_params_and_saves_the_spin():
    doc = _twenty_four()
    out = loadables.migrate(copy.deepcopy(doc)).doc
    assert out["schema"] == schema.SAVE_SCHEMA == "hyperspace.loadable/28"
    v = out["values"]
    assert [k for k in v if k.startswith("shape.1.")] == [
        "shape.1.scale", "shape.1.orientation.x", "shape.1.orientation.y",
        "shape.1.orientation.z", "shape.1.position.x"]
    assert [v[f"shape.1.orientation.{a}"] for a in "xyz"] == orientation_of(0.4, 0.25)
    assert [v[f"cloud.1.orientation.{a}"] for a in "xyz"] == [0.0, 0.2, 0.0]
    assert (v["cloud.1.position.x"], v["cloud.1.position.y"]) == (0.3, -0.2)
    assert [r["target"] for r in out["routes"]] == ["shape.1.orientation.y", "cloud.1.position.y"]
    assert out["desk"][0]["target"] == "shape.1.orientation.x"
    assert out["macros"]["macro.1"]["subs"][0]["base"] == "shape.1.orientation.y"
    spin = out["state"]["shape.1"]["spin"]
    assert np.allclose(W.pair_matrix((spin["ql"], spin["qr"])),
                       G.rot_matrix([0.0, 0.0, 1.0, 0.5, 0.0, 0.0]), atol=1e-8)
    assert "pose" not in out["state"]["shape.1"]
    # the words stay as written, and a second lift moves nothing
    assert (out["name"], out["note"]) == ("shape.1.yaw", "a turn")
    assert loadables.migrate(copy.deepcopy(out)).doc == out
    assert "tools/migrate_library.py" in schema.refusal(doc, where="t")


def test_a_patch_fifteen_names_its_values_and_rows_by_the_pose_params():
    doc = {"schema": "hyperspace.patch/15", "name": "p", "note": "",
           "nodes": [{"kind": "cloud", "device": "kinect"}], "wires": [], "keys": [],
           "values": {"cloud.1.pitch": -0.3, "cloud.1.pan.x": 0.1}, "modifiers": [],
           "routes": [{"source": "lfo.1", "target": "cloud.1.yaw", "op": "add", "depth": 0.1}],
           "desk": [], "macros": {}, "lfos": [], "envs": [], "ports": [], "layout": {}}
    out = fragments.forward(copy.deepcopy(doc))
    assert out["schema"] == patches.SCHEMA == "hyperspace.patch/18"
    assert out["values"] == {"cloud.1.orientation.x": -0.3, "cloud.1.orientation.y": 0.0,
                             "cloud.1.orientation.z": 0.0, "cloud.1.position.x": 0.1}
    assert out["routes"][0]["target"] == "cloud.1.orientation.y"
    assert fragments.forward(copy.deepcopy(out)) == out
    with pytest.raises(ValueError, match="run tools/migrate_library.py"):
        patches.forward(doc)


def test_a_bindings_fourteen_gets_only_the_rename():
    doc = {"schema": "hyperspace.bindings/14", "profile": "apc40",
           "bindings": [{"source": "key:Q", "target": "shape.1.yaw", "op": "step", "value": 1},
                        {"source": "param:cloud.2.pan.x", "target": "b:0", "op": "abs"},
                        {"source": "key:Z", "target": "shape.1.reset", "op": "fire"}],
           "units": {"depth": "taper"}}
    out, notes = bindings.migrate(copy.deepcopy(doc))
    assert out["schema"] == routing.SCHEMA == "hyperspace.bindings/17"
    assert [(r["source"], r["target"]) for r in out["bindings"]] == [
        ("key:Q", "shape.1.orientation.y"), ("param:cloud.2.position.x", "b:0"),
        ("key:Z", "shape.1.reset")]
    assert {k: v for k, v in out.items() if k != "bindings"} == {
        **{k: v for k, v in doc.items() if k != "bindings"}, "schema": routing.SCHEMA,
        "units": out["units"]}
    assert len(notes) == 2 and all("pose params" in n for n in notes)
    assert routing.refusal(out) is None and routing.refusal(doc) is not None
    assert bindings.migrate(out)[0] == out


def test_a_device_send_names_the_pose_params():
    doc = {"schema": "devices/1",
           "devices": [{"kind": "midi", "role": "a", "send": ["param:shape.1.yaw"]},
                       {"kind": "bridge", "role": "c", "send": "param:cloud.1.pan.y"}]}
    got = machine.devices_doc(doc)
    assert got is not None
    assert got["devices"][0]["send"] == ["param:shape.1.orientation.y"]
    assert got["devices"][1]["send"] == "param:cloud.1.position.y"
    assert machine.devices_doc(got) is None
    text = '# the rig\n[[devices]]\nrole = "a"  # mine\nsend = ["param:shape.1.pitch"]\n'
    new, _ = machine.config_text(text)
    assert new == text.replace("shape.1.pitch", "shape.1.orientation.x")


def test_the_app_refuses_the_old_ids_in_words():
    from hyperspace.view import before_id_rule
    for old in ("shape.1.yaw", "shape.3.pitch", "cloud.2.yaw", "cloud.1.pan.x"):
        assert before_id_rule(old), old
    for today in ("shape.1.orientation.y", "cloud.1.position.x", "camera.1.yaw"):
        assert not before_id_rule(today), today
    assert math.isclose(orientation_of(0.4, 0.0)[1], 0.4)


def test_a_second_shapes_fractal_settings_come_through_the_migration_and_the_load(tmp_path):
    graph = {"frame": "wired", "nodes": [],
             "wires": [{"from": "shape.1", "to": "scene.geometry"},
                       {"from": "shape.2", "to": "scene.geometry"},
                       {"from": "scene", "to": "output.all.image"}], "keys": []}
    old = {"schema": "hyperspace.loadable/24", "name": "Two", "graph": graph,
           "values": {"shape.2.form": SPONGE, "shape.2.frac_detail": 1.5,
                      "shape.2.frac_dive": 0.25, "shape.1.form": 3, "shape.1.frac_far": 2.0},
           "routes": [], "desk": [], "macros": {}}
    out = loadables.migrate(copy.deepcopy(old)).doc
    assert not any(k.startswith("shape.2.frac_") for k in out["values"])
    assert loadable.shape_state(out, "shape.2")["fractal"] == {"detail": 1.5, "dive": 0.25}
    r = boot(tmp_path / "home")
    put(tmp_path / "home", "Two", **{k: v for k, v in out.items() if k != "name"})
    r.lib.load("loadable", "two")
    assert r.reg["shape.2.frac_detail"].base == 1.5
    assert r.reg["shape.2.frac_dive"].base == 0.25
    # a shape that is no fractal keeps its settings, and they apply once it is one
    assert loadable.shape_state(out, "shape.1")["fractal"] == {"far": 2.0}
    assert r.reg["shape.1.frac_far"].base == 2.0
    saved = json.loads(loadable.dumps(r.loaded_patch.document("Two")))
    assert loadable.shape_state(saved, "shape.1")["fractal"]["far"] == 2.0
    r.reg["shape.1.form"].set(SPONGE)
    assert r.reg["shape.1.frac_far"].base == 2.0


def test_a_patchs_fractal_settings_stay_among_its_values(tmp_path):
    group = {"schema": "hyperspace.patch/15", "name": "Fine", "group": "view",
             "values": {"shape.1.frac_detail": 1.75, "shape.1.yaw": 0.2}}
    graph = {"schema": "hyperspace.patch/15", "name": "g", "note": "", "nodes": [{"kind": "shape"}],
             "wires": [], "keys": [], "values": {"shape.1.frac_detail": 1.75},
             "modifiers": [], "routes": [], "desk": [], "macros": {}, "lfos": [],
             "envs": [], "ports": [], "layout": {}}
    for doc in (group, graph):
        out = fragments.forward(copy.deepcopy(doc))
        assert out["schema"] == patches.SCHEMA
        assert "state" not in out and out["values"]["shape.1.frac_detail"] == 1.75
        assert patches.check(out) == []
    assert patches.read(fragments.forward(copy.deepcopy(graph))).values[
        "shape.1.frac_detail"] == 1.75
    out = fragments.forward(copy.deepcopy(group))
    assert "shape.1.orientation.y" in out["values"]
    folder = tmp_path / "patches" / "view"
    folder.mkdir(parents=True)
    (folder / "fine.json").write_text(json.dumps(out))
    app = headless.make_app(tmp_path)
    assert app.lib.load("view", "fine") == [] and not app.lib.warning
    assert app.reg["shape.1.frac_detail"].value == pytest.approx(1.75)
