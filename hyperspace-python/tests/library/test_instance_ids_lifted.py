"""Each geometry's copies an instancing node, `instances.<n>`, between it and
its scene: the tool lifts every stored surface (`tools/migration/instanceids.py`),
the app reads only today's form."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from hyperspace import graph as G
from hyperspace import headless, library, patches, routing, schema, view
from hyperspace.params import INSTANCES_KEYS, NODE_PARAMS, part_of_id
from tools.migration import bindings, fragments, instanceids, loadables, machine

COPIES = {"view.instances": 7, "view.inst_layout": 1, "view.inst_amp": 0.5,
          "view.inst_fit": True}
DEFAULTS = {"view.instances": 1, "view.inst_layout": 0, "view.inst_motion": 0,
            "view.inst_amp": 0.25, "view.inst_rate": 1.0, "view.inst_fit": False,
            "view.inst_spacing": 1.0, "view.inst_persp": 0.5}

# the analyzer node the ladder adds for the bare lane a route reads
ANALYZER = {"kind": "analyzer", "id": "analyzer", "source": "audio", "taps": [[1, 1.0]]}


def _twenty(values: dict, **over) -> dict:
    """A `/20` loadable patch: the shape seen by two scenes, cloud 1 in the first."""
    doc = {"schema": "hyperspace.loadable/20", "name": "t",
           "values": {**values, "shape.1.scale": 0.7},
           "routes": [{"source": "lane:0", "target": "view.inst_amp", "op": "push", "value": 0.2},
                      {"source": "lfo:1", "target": "cloud.1.inst_rate", "op": "push"}],
           "desk": [{"source": "cc:0:50", "target": "view.instances", "op": "abs"}],
           "macros": {"macro.1": {"label": "m", "subs": [
               {"base": "view.inst_spacing", "from": 1.0, "to": 2.0}]}},
           "node_mode": [{"player": 1, "controller": "pad", "node": "render:shape.1"}],
           "graph": {"frame": "wired",
                     "nodes": [{"kind": "scene", "instance": 2}, {"kind": "camera"},
                               {"kind": "camera", "instance": 2}, {"kind": "cloud"}],
                     "wires": [{"from": "camera.1", "to": "scene.camera"},
                               {"from": "shape.1", "to": "scene.geometry"},
                               {"from": "cloud.1", "to": "scene.geometry"},
                               {"from": "camera.2", "to": "scene.2.camera"},
                               {"from": "shape.1", "to": "scene.2.geometry"},
                               {"from": "scene", "to": "output.1.image"},
                               {"from": "scene.2", "to": "output.2.image"}]}}
    return {**doc, **over}


def _wires(sec: dict) -> list[tuple[str, str]]:
    return [(w["from"], w["to"]) for w in sec["wires"]]


def test_a_twenty_whose_copies_were_not_one_gets_an_instancing_node_before_every_scene():
    out = loadables.migrate(_twenty(COPIES)).doc
    assert out["schema"] == schema.SAVE_SCHEMA == "hyperspace.loadable/27"
    sec = out["graph"]
    assert sec["nodes"][-2:] == [{"kind": "instances"}, ANALYZER]
    assert _wires(sec) == [
        ("camera.1", "scene.camera"), ("shape.1", "instances.1.geometry"),
        ("instances.1", "scene.geometry"), ("cloud.1", "scene.geometry"),
        ("camera.2", "scene.2.camera"), ("instances.1", "scene.2.geometry"),
        ("scene", "output.1.image"), ("scene.2", "output.2.image")]
    assert out["values"] == {"instances.1.count": 7, "instances.1.layout": 1,
                             "instances.1.amplitude": 0.5, "instances.1.fit": True,
                             "shape.1.scale": 0.7}
    assert [r["target"] for r in out["routes"]] == ["instances.1.amplitude", "instances.2.rate"]
    assert out["desk"][0]["target"] == "instances.1.count"
    assert out["macros"]["macro.1"]["subs"][0]["base"] == "instances.1.spacing"
    assert out["node_mode"] == _twenty(COPIES)["node_mode"]
    spec = G.read_graph(sec)
    assert spec.notes == () and [x.name for x in spec.instancers] == ["instances.1"]
    # the step is a fixed point, and a second run of the tool changes nothing
    assert instanceids.loadable(out) is out
    assert loadables.migrate(out).doc == out


def test_a_twenty_whose_copies_were_the_default_gets_no_node_and_its_rows_stay_dormant():
    out = loadables.migrate(_twenty(DEFAULTS)).doc
    sec = out["graph"]
    assert not any(e.get("kind") == "instances" for e in sec["nodes"])
    assert _wires(sec) == _wires(_twenty(DEFAULTS)["graph"])
    assert out["values"] == {"shape.1.scale": 0.7}          # the defaults go: nothing lost
    assert [r["target"] for r in out["routes"]] == ["instances.1.amplitude", "instances.2.rate"]


def test_a_clouds_copies_are_its_own_instancing_node_by_its_number():
    values = {**DEFAULTS, "cloud.1.instances": 4, "cloud.1.inst_spacing": 2.0,
              "cloud.1.inst_layout": 0}
    out = instanceids.loadable(_twenty(values))
    sec = out["graph"]
    assert sec["nodes"][-1] == {"kind": "instances", "instance": 2}
    assert ("cloud.1", "instances.2.geometry") in _wires(sec)
    assert ("instances.2", "scene.geometry") in _wires(sec)
    assert ("cloud.1", "scene.geometry") not in _wires(sec)
    assert ("shape.1", "scene.geometry") in _wires(sec)            # the shape's were one copy
    assert out["values"] == {"instances.2.count": 4, "instances.2.spacing": 2.0,
                             "instances.2.layout": 0, "shape.1.scale": 0.7}
    assert G.read_graph(sec).notes == ()


@pytest.mark.parametrize("old", ["hyperspace.loadable/17", "hyperspace.loadable/19"])
def test_an_older_loadable_lifts_its_copies_through_both_passes(old):
    """Every older step reads and writes the old ids; the copies are lifted
    last, on both passes (`graphmigrate.forward`, then `loadables.migrate`'s
    own), into today's form."""
    doc = _twenty(COPIES, schema=old)
    if old.endswith("/17"):
        # the shape's ids before its own: `view.bright` and the old eye
        doc["values"]["view.bright"] = 1.2
        doc["values"]["eye.fov"] = 30.0
        doc["graph"] = {"frame": "wired",
                        "wires": [{"from": "shape", "to": "scene.geometry"},
                                  {"from": "scene", "to": "output.1.image"}]}
    else:
        doc["graph"]["nodes"] = [{"kind": "scene", "instance": 2}, {"kind": "cloud"}]
        doc["graph"]["wires"] = [w for w in doc["graph"]["wires"]
                                 if not w["from"].startswith("camera.")]
    out = loadables.migrate(doc).doc
    assert out["schema"] == schema.SAVE_SCHEMA
    sec = out["graph"]
    assert ("shape.1", "instances.1.geometry") in _wires(sec)
    assert ("instances.1", "scene.geometry") in _wires(sec)
    assert ("shape.1", "scene.geometry") not in _wires(sec)
    assert ("camera.1", "scene.camera") in _wires(sec)
    assert out["values"]["instances.1.count"] == 7
    assert not any(k.startswith("view.") for k in out["values"])
    assert G.read_graph(sec).notes == ()
    assert loadables.migrate(out).doc == out


def test_the_app_loads_a_lifted_patch_with_its_copies_declared(tmp_path):
    out = loadables.migrate(_twenty(COPIES)).doc
    folder = tmp_path / library.LOADABLE
    folder.mkdir(parents=True)
    (folder / "t.json").write_text(json.dumps(out))
    app = headless.make_app(tmp_path)
    assert app.loaded_patch.load("t") == [] and app.loaded_patch.notes == []
    assert app.reg["instances.1.count"].base == 7
    assert app.reg["instances.1.fit"].base is True
    assert [f"instances.1.{k}" for k in INSTANCES_KEYS] == [
        p.id for p in app.reg if p.id.startswith("instances.1.")]
    assert app.router.table.owner("instances.1.amplitude").source == "lane@analyzer:0"


def _patch(values: dict, **over) -> dict:
    doc = {"schema": "hyperspace.patch/11", "name": "p",
           "nodes": [{"kind": "shape"}, {"kind": "scene", "instance": 2}],
           "wires": [{"from": "shape.1", "to": "scene.2.geometry"}],
           "ports": [{"id": "out", "type": "geometry", "from": "shape.1",
                      "was": "scene.geometry"},
                     {"id": "in", "type": "image", "to": "scene.2.camera",
                      "was": "camera.2"}],
           "values": values,
           "routes": [{"source": "lane:0", "target": "view.inst_amp", "op": "push"}]}
    return {**doc, **over}


def test_a_patch_eleven_puts_the_node_on_its_wires_and_its_outlet_and_keeps_was():
    out = fragments.forward(_patch({"view.instances": 3, "view.inst_amp": 0.25}))
    assert out["schema"] == patches.SCHEMA == "hyperspace.patch/17"
    assert out["nodes"] == [{"kind": "shape"}, {"kind": "scene", "instance": 2},
                            {"kind": "instances"}]
    assert out["wires"] == [{"from": "shape.1", "to": "instances.1.geometry"},
                            {"from": "instances.1", "to": "scene.2.geometry"}]
    # the outlet the shape fed is the node's now; its `was` (a port), and an
    # inlet's (a node), are where they went and came from, as before
    assert out["ports"] == [
        {"id": "out", "type": "geometry", "from": "instances.1", "was": "scene.geometry"},
        {"id": "in", "type": "image", "to": "scene.2.camera", "was": "camera.2"}]
    assert out["values"] == {"instances.1.count": 3, "instances.1.amplitude": 0.25}
    assert out["routes"][0]["target"] == "instances.1.amplitude"
    assert patches.check({**out, "name": "p"}) == []
    assert fragments.forward(out) == out


CLOUD_COPIES = {"cloud.1.instances": 4}


def test_a_copied_clouds_wire_into_a_body_mask_stays_the_clouds():
    """Only a wire into a scene's geometry is the instancing node's: a body
    mask takes the cloud itself, so its wire is left on the cloud."""
    doc = _twenty(CLOUD_COPIES)
    doc["graph"]["nodes"].append({"kind": "bodymask"})
    doc["graph"]["wires"].append({"from": "cloud.1", "to": "bodymask.1.cloud"})
    sec = instanceids.loadable(doc)["graph"]
    assert ("cloud.1", "bodymask.1.cloud") in _wires(sec)
    assert ("instances.2", "scene.geometry") in _wires(sec)
    assert not any(w["from"] == "instances.2" and w["to"].startswith("bodymask")
                   for w in sec["wires"])


def test_a_copied_clouds_outlet_into_a_body_mask_stays_the_clouds():
    """A patch's outlet is the instancing node's only where its wire went
    into a scene's geometry (`was`); one into a body mask stays the cloud's."""
    doc = _patch(CLOUD_COPIES,
                 nodes=[{"kind": "cloud"}, {"kind": "scene", "instance": 2}],
                 wires=[{"from": "cloud.1", "to": "scene.2.geometry"}],
                 ports=[{"id": "out", "type": "geometry", "from": "cloud.1",
                         "was": "scene.geometry"},
                        {"id": "mask", "type": "geometry", "from": "cloud.1",
                         "was": "bodymask.1.cloud"}])
    out = fragments.forward(doc)
    assert out["wires"] == [{"from": "cloud.1", "to": "instances.2.geometry"},
                            {"from": "instances.2", "to": "scene.2.geometry"}]
    assert out["ports"] == [
        {"id": "out", "type": "geometry", "from": "instances.2", "was": "scene.geometry"},
        {"id": "mask", "type": "geometry", "from": "cloud.1", "was": "bodymask.1.cloud"}]
    assert fragments.forward(out) == out


def test_a_patch_eleven_whose_copies_were_one_gets_no_node():
    out = fragments.forward(_patch({"view.instances": 1, "view.inst_amp": 0.25}))
    assert out["nodes"] == [{"kind": "shape"}, {"kind": "scene", "instance": 2}]
    assert out["wires"] == [{"from": "shape.1", "to": "scene.2.geometry"}]
    assert out["values"] == {}
    assert out["routes"][0]["target"] == "instances.1.amplitude"


def test_a_group_patchs_copies_move_into_the_instances_groups_patch_of_its_name():
    view_doc = {"schema": "hyperspace.patch/11", "name": "v", "note": "n", "group": "view",
                "values": {"shape.1.bright": 1.2, "view.instances": 3}}
    notes: list[str] = []
    out, moved = fragments.split(view_doc, None, notes)
    assert out["values"] == {"shape.1.bright": 1.2}
    assert moved == [{"schema": patches.SCHEMA, "name": "v",
                      "note": fragments.moved_note("view", "instances", "v",
                                                   {"instances.1.count": 3}) + " n",
                      "group": "instances", "values": {"instances.1.count": 3}}]
    assert notes == [instanceids.GROUP_MOVED.format(ids="instances.1.count", src="view",
                                                    dst="instances", name="v")]
    assert fragments.split(out) == (out, [])
    cloud_doc = {"schema": "hyperspace.patch/11", "name": "c", "group": "cloud",
                 "values": {"cloud.2.size": 3.0, "cloud.2.inst_rate": 2.0}}
    out, moved = fragments.split(cloud_doc)
    assert out["values"] == {"cloud.2.size": 3.0}
    assert moved[0]["group"] == "instances" and moved[0]["values"] == {"instances.3.rate": 2.0}
    # an old view patch of the faces pattern and the copies: a companion of each
    nine = {"schema": "hyperspace.patch/9", "name": "both", "group": "view",
            "values": {"view.pattern": 4, "view.inst_amp": 0.5, "view.bright": 0.7}}
    out, moved = fragments.split(nine)
    assert out["values"] == {"shape.1.bright": 0.7}
    assert {m["group"]: m["values"] for m in moved} == {
        "pattern": {"pattern.1.mode": 4}, "instances": {"instances.1.amplitude": 0.5}}


def test_a_current_camera_group_patch_is_never_renamed_again():
    """A `patch/11` of the `camera` group is the camera node's: the camera
    step's group rename (the shape's placement before `/11`) is not run on it."""
    doc = {"schema": "hyperspace.patch/11", "name": "wide", "group": "camera",
           "values": {"camera.1.fov": 20.0}}
    assert fragments.forward(doc) == {**doc, "schema": patches.SCHEMA}


def _tool():
    tools = Path(__file__).resolve().parents[2] / "tools"
    spec = importlib.util.spec_from_file_location("migrate_library_instances",
                                                  tools / "migrate_library.py")
    tool = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = tool
    spec.loader.exec_module(tool)
    return tool


def test_the_tool_moves_copies_into_instances_patches_that_never_write_over_each_other(
        tmp_path):
    """A cloud patch and a view patch of one name both hold copies: each gets
    its instances patch, the second (by folder) under a free name, said;
    the run is a fixed point; and a recall finds the copies where they went."""
    from support.params import make

    for group, values in (("view", {"view.instances": 3, "view.bright": 0.7}),
                          ("cloud", {"cloud.1.inst_amp": 0.6})):
        (tmp_path / "patches" / group).mkdir(parents=True)
        (tmp_path / "patches" / group / "look.json").write_text(json.dumps({
            "schema": "hyperspace.patch/10", "name": "look", "group": group,
            "values": values}))
    tool = _tool()
    try:
        todo, said = tool.group_plan(tmp_path)
        made = sorted(d.name for s, d, _ in todo if isinstance(s, tool.Made))
        assert made == ["look-from-view.json", "look.json"], made
        assert tool.group_write(todo) == []
        again, _ = tool.group_plan(tmp_path)
    finally:
        del sys.modules["migrate_library_instances"]
    assert any("'look (from view)'" in w for w in said), said
    assert again == []
    folder = tmp_path / "patches" / "instances"
    got = {json.loads(p.read_text())["name"]: json.loads(p.read_text())["values"]
           for p in folder.iterdir()}
    assert got == {"look": {"instances.2.amplitude": 0.6},
                   "look (from view)": {"instances.1.count": 3}}
    reg = make(tmp_path)[0]              # (an instancing node declared, as a graph holding it)
    lib = library.Library(tmp_path, period=0.0)
    lib.attach(reg)
    lib.load("instances", "look (from view)")
    assert reg["instances.1.count"].value == 3
    lib.load("view", "look")
    assert reg["shape.1.bright"].value == pytest.approx(0.7)


def test_a_bindings_ten_gets_only_the_rename():
    doc = {"schema": "hyperspace.bindings/10", "profile": "apc40",
           "bindings": [{"source": "param:view.inst_rate", "target": "b:0", "op": "abs"},
                        {"source": "param:cloud.3.instances", "target": "b:1", "op": "abs"},
                        {"source": "key:Z", "target": "shape.1.reset", "op": "fire"}]}
    out, notes = bindings.migrate(doc)
    assert out["schema"] == routing.SCHEMA == "hyperspace.bindings/15"
    assert [(r["source"], r["target"]) for r in out["bindings"]] == [
        ("param:instances.1.rate", "b:0"), ("param:instances.4.count", "b:1"),
        ("key:Z", "shape.1.reset")]
    assert {k: v for k, v in out.items() if k != "bindings"} == {
        **{k: v for k, v in doc.items() if k != "bindings"}, "schema": routing.SCHEMA,
        "units": out["units"]}
    assert len(notes) == 2 and all("an instancing node's" in n for n in notes)
    assert routing.refusal(out) is None
    assert bindings.migrate(out)[0] == out


def test_a_devices_send_names_the_copies_by_today_ids():
    new, notes = machine.config_text('[[devices]]\nkind = "bridge"\nrole = "b"\n'
                                     'send = ["param:view.instances", "param:cloud.2.inst_amp"]\n')
    assert '"param:instances.1.count", "param:instances.3.amplitude"' in new
    assert len(notes) == 2
    doc = {"schema": "devices/1",
           "devices": [{"kind": "bridge", "role": "b", "send": "param:view.inst_fit"}]}
    got = machine.devices_doc(doc)
    assert got is not None and got["devices"][0]["send"] == "param:instances.1.fit"


def test_the_app_reads_no_twenty_and_no_old_copies_id():
    assert "tools/migrate_library.py" in schema.refusal({"schema": "hyperspace.loadable/20"},
                                                        where="t")
    with pytest.raises(ValueError, match="run tools/migrate_library.py"):
        patches.forward({"schema": "hyperspace.patch/11", "name": "p"})
    assert "hyperspace.bindings/15" in routing.refusal({"schema": "hyperspace.bindings/10",
                                                       "bindings": []})
    for old in ("view.instances", "view.inst_amp", "view.anything", "cloud.1.instances",
                "cloud.12.inst_persp"):
        assert view.before_id_rule(old), old
    for new in ("instances.1.count", "instances.3.phase", "cloud.1.size", "shape.1.bright"):
        assert not view.before_id_rule(new), new
    b = routing.Binding("param:view.inst_amp", "b:0", "abs")
    assert "old id" in routing.sink_refusal(b)


def test_an_instancing_nodes_params_are_the_patchs_read_off_their_id():
    assert view.node_owner("instances.2.count") == "instances.2"
    assert part_of_id("instances.1.amplitude") == "patch"
    assert NODE_PARAMS["instances"].keys == INSTANCES_KEYS
    assert NODE_PARAMS["instances"].always == ()


def test_the_repositorys_patches_hold_no_old_copies_id():
    """The loadable patches the repository ships are today's form: no
    `view.` id and no cloud's own copies."""
    root = Path(__file__).resolve().parents[2]
    for path in sorted((root / "loadable").rglob("*.json")):
        text = path.read_text()
        assert '"view.' not in text and ".inst_" not in text, path
        doc = json.loads(text)
        assert doc["schema"] == schema.SAVE_SCHEMA, path
    wand = json.loads((root / "loadable" / "kinetic" / "kinetic-wand.json").read_text())
    assert ("instances.1", "scene.geometry") in _wires(wand["graph"])
