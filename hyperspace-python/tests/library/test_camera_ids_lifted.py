"""Each scene's camera a camera node, `camera.<n>`, wired into the scene:
the tool lifts every stored surface (`tools/migration/cameraids.py`), the
app reads only today's form."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import numpy as np
import pytest

from hyperspace import graph as G
from hyperspace import patches, routing, schema, view
from hyperspace.params import CAMERA_KEYS, NODE_PARAMS, part_of_id
from tools.migration import bindings, cameraids, fragments, loadables, machine, shows

# the analyzer node the ladder adds for the bare lane the route reads
ANALYZER = {"kind": "analyzer", "id": "analyzer", "source": "audio", "taps": [[1, 1.0]]}


def _nineteen(**over):
    doc = {"schema": "hyperspace.loadable/19", "name": "t",
           "values": {"eye.fov": 30.0, "eye.distance": 5.0, "eye.2.yaw": 0.5,
                      "shape.1.scale": 0.7},
           "routes": [{"source": "lane:0", "target": "eye.fov", "op": "push", "value": 0.2},
                      {"source": "lfo:1", "target": "eye.2.pitch", "op": "push"}],
           "desk": [{"source": "cc:0:51", "target": "eye.distance", "op": "abs"}],
           "macros": {"macro.1": {"label": "m", "subs": [
               {"base": "eye.2.distance", "from": 2.0, "to": 6.0}]}},
           "layout": {"render:camera": [1, 2], "render:scene": [3, 4]},
           "graph": {"frame": "wired", "nodes": [{"kind": "scene", "instance": 2}],
                     "wires": [{"from": "scene", "to": "output.1.image"},
                               {"from": "shape.1", "to": "scene.geometry"},
                               {"from": "shape.1", "to": "scene.2.geometry"},
                               {"from": "scene.2", "to": "output.2.image"}]}}
    return {**doc, **over}


def test_a_nineteen_gives_each_scene_its_camera_wired_in_with_its_eyes_values():
    out = loadables.migrate(_nineteen()).doc
    assert out["schema"] == schema.SAVE_SCHEMA == "hyperspace.loadable/27"
    sec = out["graph"]
    assert sec["nodes"] == [{"kind": "scene", "instance": 2}, {"kind": "camera"},
                            {"kind": "camera", "instance": 2}, ANALYZER]
    assert [(w["from"], w["to"]) for w in sec["wires"]] == [
        ("scene", "output.1.image"), ("camera.1", "scene.camera"),
        ("shape.1", "scene.geometry"), ("camera.2", "scene.2.camera"),
        ("shape.1", "scene.2.geometry"), ("scene.2", "output.2.image")]
    assert out["values"] == {"camera.1.fov": 30.0, "camera.1.distance": 5.0,
                             "camera.2.yaw": 0.5, "shape.1.scale": 0.7}
    assert [r["target"] for r in out["routes"]] == ["camera.1.fov", "camera.2.pitch"]
    assert out["desk"][0]["target"] == "camera.1.distance"
    assert out["macros"]["macro.1"]["subs"][0]["base"] == "camera.2.distance"
    assert {k: v for k, v in out["layout"].items() if k != "analyzer:analyzer"} == {
        "render:camera.1": [1, 2], "render:scene": [3, 4]}
    spec = G.read_graph(sec)
    assert spec.notes == () and [c.name for c in spec.cameras] == ["camera.1", "camera.2"]
    # the step is a fixed point
    assert cameraids.loadable(out) is out


def test_a_nineteen_with_no_scene_drops_its_eyes_values_and_says_so():
    notes: list[str] = []
    doc = _nineteen(graph={"frame": "wired", "wires": []})
    out = cameraids.loadable(doc, notes)
    assert "camera.1.fov" not in out["values"] and out["values"]["shape.1.scale"] == 0.7
    assert notes == [cameraids.NO_SCENE_DROPPED.format(
        ids="camera.1.fov, camera.1.distance, camera.2.yaw")]
    assert out["graph"] == {"frame": "wired", "wires": []}


def test_a_patch_ten_gives_a_scene_past_the_first_its_camera_and_the_first_none():
    doc = {"schema": "hyperspace.patch/10", "name": "p",
           "nodes": [{"kind": "scene", "instance": 2}], "wires": [],
           "ports": [{"id": "out", "type": "image", "from": "scene.2", "was": "output.1.image"}],
           "values": {"eye.2.fov": 40.0},
           "routes": [{"source": "lane:0", "target": "eye.2.yaw", "op": "push"}]}
    out = fragments.forward(doc)
    assert out["schema"] == patches.SCHEMA == "hyperspace.patch/17"
    assert out["nodes"] == [{"kind": "scene", "instance": 2}, {"kind": "camera", "instance": 2}]
    assert out["wires"] == [{"from": "camera.2", "to": "scene.2.camera"}]
    assert out["ports"] == doc["ports"]                 # (no node is renamed)
    assert out["values"] == {"camera.2.fov": 40.0}
    assert out["routes"][0]["target"] == "camera.2.yaw"
    assert patches.check(out) == []
    assert fragments.forward(out) == out
    # the first scene's eye was the look's: a patch holding it gets no camera
    first = fragments.forward({**doc, "nodes": [{"kind": "scene"}], "ports": [], "values": {},
                               "routes": []})
    assert first["nodes"] == [{"kind": "scene"}] and first["wires"] == []


def test_the_placement_group_is_transform_and_the_eye_group_is_the_cameras():
    old = {"schema": "hyperspace.patch/10", "name": "wide", "group": "camera",
           "values": {"shape.1.scale": 0.5}}
    assert fragments.forward(old) == {**old, "schema": patches.SCHEMA, "group": "transform"}
    eye = {"schema": "hyperspace.patch/10", "name": "tele", "group": "eye",
           "values": {"eye.fov": 20.0, "eye.distance": 8.0}}
    assert fragments.forward(eye) == {**eye, "schema": patches.SCHEMA, "group": "camera",
                                      "values": {"camera.1.fov": 20.0,
                                                 "camera.1.distance": 8.0}}
    module = {"schema": "hyperspace.preset/1", "name": "tele", "group": "eye",
              "values": {"eye.fov": 20.0}}
    assert fragments.forward(module)["group"] == "camera"


def _tool():
    tools = Path(__file__).resolve().parents[2] / "tools"
    spec = importlib.util.spec_from_file_location("migrate_library_cameras",
                                                  tools / "migrate_library.py")
    tool = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = tool
    spec.loader.exec_module(tool)
    return tool


def test_the_tool_moves_each_group_patch_into_its_groups_folder_today(tmp_path):
    """A placement patch leaves `patches/camera/` for `patches/transform/`, an eye
    patch `patches/eye/` for `patches/camera/`, a current camera patch stays."""
    for group, name, values in (("camera", "wide", {"shape.1.scale": 0.5}),
                                ("eye", "wide", {"eye.fov": 20.0})):
        (tmp_path / "patches" / group).mkdir(parents=True)
        (tmp_path / "patches" / group / f"{name}.json").write_text(json.dumps({
            "schema": "hyperspace.patch/10", "name": name, "group": group, "values": values}))
    tool = _tool()
    try:
        todo, said = tool.group_plan(tmp_path)
        assert said == []
        assert tool.group_write(todo) == []
        again, _ = tool.group_plan(tmp_path)
    finally:
        del sys.modules["migrate_library_cameras"]
    placed = json.loads((tmp_path / "patches" / "transform" / "wide.json").read_text())
    assert placed["group"] == "transform" and placed["values"] == {"shape.1.scale": 0.5}
    framed = json.loads((tmp_path / "patches" / "camera" / "wide.json").read_text())
    assert framed["group"] == "camera" and framed["values"] == {"camera.1.fov": 20.0}
    assert not (tmp_path / "patches" / "eye").exists() and again == []


def test_two_placement_presets_of_one_name_never_write_over_each_other(tmp_path):
    """An old module preset `camera/wide.json` and a patch `patches/camera/wide.json`
    both land at `patches/transform/wide.json`: the first moves, the second,
    of other values, is left where it is and said; of the same values, it
    moves too."""
    def write(where, doc):
        where.parent.mkdir(parents=True, exist_ok=True)
        where.write_text(json.dumps(doc))
    old = tmp_path / "camera" / "wide.json"
    patch = tmp_path / "patches" / "camera" / "wide.json"
    write(old, {"schema": "hyperspace.preset/1", "name": "wide", "group": "camera",
                "values": {"shape.1.scale": 0.5}})
    write(patch, {"schema": "hyperspace.patch/10", "name": "wide", "group": "camera",
                  "values": {"shape.1.scale": 0.25}})
    tool = _tool()
    try:
        todo, said = tool.group_plan(tmp_path)
        assert tool.group_write(todo) == []
        dest = tmp_path / "patches" / "transform" / "wide.json"
        assert json.loads(dest.read_text())["values"] == {"shape.1.scale": 0.5}
        assert patch.exists() and json.loads(patch.read_text())["schema"] == "hyperspace.patch/10"
        assert said == [("patches/camera/wide.json: patches/transform/wide.json holds another "
                        "file — left as it is")]
        # the same values: the second lands on the first, bytes equal, and both move
        write(old, {"schema": "hyperspace.preset/1", "name": "wide", "group": "camera",
                    "values": {"shape.1.scale": 0.5}})
        dest.unlink()
        patch.write_text(json.dumps({"schema": "hyperspace.patch/10", "name": "wide",
                                     "group": "camera", "values": {"shape.1.scale": 0.5}}))
        todo, said = tool.group_plan(tmp_path)
        assert said == [] and tool.group_write(todo) == []
        assert not old.exists() and not patch.exists()
        assert json.loads(dest.read_text())["values"] == {"shape.1.scale": 0.5}
    finally:
        del sys.modules["migrate_library_cameras"]


def test_an_older_graph_patch_with_no_group_is_rewritten_where_it_is(tmp_path):
    """A patch of no group in a folder the rename table does not name (a graph
    patch filed under `patches/band/`) is lifted in place, and the run goes on
    to the next file."""
    where = tmp_path / "patches" / "band" / "graph.json"
    where.parent.mkdir(parents=True)
    where.write_text(json.dumps({"schema": "hyperspace.patch/10", "name": "graph",
                                 "nodes": [{"kind": "scene", "instance": 2}], "wires": []}))
    other = tmp_path / "patches" / "eye" / "tele.json"
    other.parent.mkdir(parents=True)
    other.write_text(json.dumps({"schema": "hyperspace.patch/10", "name": "tele",
                                 "group": "eye", "values": {"eye.fov": 20.0}}))
    tool = _tool()
    try:
        assert tool._renamed_group("band", None) == "band"
        todo, said = tool.group_plan(tmp_path)
        assert said == []
        assert [(src, dest) for src, dest, _ in todo] == [
            (where, where), (other, tmp_path / "patches" / "camera" / "tele.json")]
        assert tool.group_write(todo) == []
    finally:
        del sys.modules["migrate_library_cameras"]
    doc = json.loads(where.read_text())
    assert doc["schema"] == patches.SCHEMA and "group" not in doc
    assert doc["wires"] == [{"from": "camera.2", "to": "scene.2.camera"}]


def test_a_patchs_group_is_never_a_path(tmp_path):
    """Only a rename the tool knows moves a group patch (`cameraids.GROUPS`):
    a group a document names stays a word, and a folder name that is no
    plain component, or leaves the library, is refused."""
    where = tmp_path / "patches" / "camera" / "evil.json"
    where.parent.mkdir(parents=True)
    where.write_text(json.dumps({"schema": "hyperspace.patch/10", "name": "evil",
                                 "group": "../../outside", "values": {"eye.fov": 20.0}}))
    tool = _tool()
    try:
        todo, _ = tool.group_plan(tmp_path)
        assert [dest for _src, dest, _ in todo] == [where]          # rewritten in place
        assert tool._renamed_group("camera", "transform") == "transform"
        assert tool._renamed_group("camera", "../x") == "camera"
        assert tool._renamed_group("view", "camera") == "view"
        for bad in ("", ".", "..", "a/b", "a\\b", "/abs", "../up"):
            with pytest.raises(ValueError):
                tool._group_folder(tmp_path, bad)
        assert tool._group_folder(tmp_path, "transform") == tmp_path / "patches" / "transform"
    finally:
        del sys.modules["migrate_library_cameras"]


def test_a_bindings_nine_names_the_cameras_params_and_nothing_else():
    doc = {"schema": "hyperspace.bindings/9", "profile": "apc40",
           "bindings": [{"source": "cc:0:51", "target": "eye.fov", "op": "abs"},
                        {"source": "param:eye.2.yaw", "target": "b:0", "op": "abs"},
                        {"source": "key:Z", "target": "shape.1.reset", "op": "fire"}]}
    out, notes = bindings.migrate(doc)
    assert out["schema"] == routing.SCHEMA == "hyperspace.bindings/15"
    rows = [(r["source"], r["target"]) for r in out["bindings"]]
    assert rows == [("cc:0:51", "camera.1.fov"), ("param:camera.2.yaw", "b:0"),
                    ("key:Z", "shape.1.reset")]
    assert ("renamed cc:0:51 → eye.fov to cc:0:51 → camera.1.fov "
            "(a scene's camera's params)") in notes
    assert routing.refusal(out) is None
    assert bindings.migrate(out)[0] == out


def test_a_devices_send_and_an_install_layout_name_the_camera_by_today_ids():
    new, notes = machine.config_text('[[devices]]\nkind = "bridge"\nrole = "b"\n'
                                     'send = ["param:eye.fov", "param:eye.3.pitch"]\n')
    assert '"param:camera.1.fov", "param:camera.3.pitch"' in new
    assert len(notes) == 2
    doc = {"schema": "devices/1",
           "devices": [{"kind": "bridge", "role": "b", "send": "param:eye.distance"}]}
    got = machine.devices_doc(doc)
    assert got is not None and got["devices"][0]["send"] == "param:camera.1.distance"
    install = {"schema": shows.INSTALL_SCHEMA, "layout": {"render:camera.2": [5, 6],
                                                          "render:camera": [1, 2]}}
    got = shows.install_tidy(install)
    # (the look's old camera is no install's: out of its layout, as before)
    assert got is not None and got["layout"] == {"render:camera.2": [5, 6]}
    assert shows.install_tidy(got) is None


def test_the_app_reads_no_nineteen_and_no_eye():
    assert "tools/migrate_library.py" in schema.refusal({"schema": "hyperspace.loadable/19"},
                                                        where="t")
    with pytest.raises(ValueError, match="run tools/migrate_library.py"):
        patches.forward({"schema": "hyperspace.patch/10", "name": "p"})
    assert "hyperspace.bindings/15" in routing.refusal({"schema": "hyperspace.bindings/9",
                                                       "bindings": []})
    for old in ("eye.fov", "eye.distance", "eye.2.yaw", "eye.12.pitch"):
        assert view.before_id_rule(old), old
    for new in ("camera.1.fov", "camera.2.yaw", "camera.1.target.x"):
        assert not view.before_id_rule(new), new
    b = routing.Binding("param:eye.fov", "b:0", "abs")
    assert "old id" in routing.sink_refusal(b)


def test_a_scene_takes_a_camera_alone_and_a_camera_goes_nowhere_else():
    ok = G.read_graph({"frame": "wired", "nodes": [{"kind": "camera"}],
                       "wires": [{"from": "camera.1", "to": "scene.camera"},
                                 {"from": "scene", "to": "output.1.image"}]})
    assert ok.notes == () and ok.cameras == (G.CameraAt(1),)
    assert G.wire_error(G.Wire("scene.2", "scene.camera")) == G.SCENE_TAKES_CAMERA.format(
        dst="scene.camera")
    said = G.wire_error(G.Wire("camera.1", "output.1.image"))
    assert said == "camera.1 makes a camera, output.1.image takes a picture"
    with pytest.raises(G.GraphError):
        G.read_graph({"frame": "wired", "nodes": [{"kind": "camera", "instance": 0}]})


def test_a_cameras_params_are_the_patchs_read_off_their_id():
    assert view.node_owner("camera.2.fov") == "camera.2"
    assert view.node_owner("camera.1.target.z") == "camera.1"
    assert part_of_id("camera.1.fov") == "patch"
    assert NODE_PARAMS["camera"].keys == CAMERA_KEYS


def test_a_scene_sees_through_the_camera_wired_into_it_else_the_default():
    from hyperspace.geometry import eye_matrix
    cam = view.CameraState(fov=30.0, orbit=view.Orbit(yaw=0.4, target=[1.0, 0.0, 0.0]))
    cam.aim()
    stub = type("F", (), {"nodes": {view.SHAPE: view.ShapeState(), "camera.3": cam}})()
    assert G.Frame.camera_of(stub, "camera.3") is cam
    assert G.Frame.camera_of(stub, None) is view.DEFAULT_CAMERA
    assert G.Frame.camera_of(stub, "camera.4") is view.DEFAULT_CAMERA     # (not declared yet)
    # the default camera is project_h's divide, exactly as before the camera node
    assert np.array_equal(eye_matrix(1200, 800, view.DEFAULT_CAMERA.pose),
                          eye_matrix(1200, 800))
