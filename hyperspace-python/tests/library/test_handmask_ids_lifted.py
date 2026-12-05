"""A hand mask's camera choice by its name today, `handmask.<n>.camera`, naming
a camera: the tool lifts every stored surface (`tools/migration/handmaskids.py`),
the app reads only today's form."""

from __future__ import annotations

import copy

import pytest

from hyperspace import graph as G
from hyperspace import patches, routing, schema, view
from tools.migration import bindings, fragments, handmaskids, loadables, machine


def _twenty_one(**over) -> dict:
    """A `/21` loadable patch: a hand mask on hands 1, seeing them through the scene."""
    doc = {"schema": "hyperspace.loadable/21", "name": "handmask.1.eye", "note": "eye",
           "values": {"handmask.1.eye": 1, "handmask.1.grow": 4.0, "shape.1.scale": 0.7},
           "routes": [{"source": "lane:0", "target": "handmask.1.eye", "op": "push"},
                      {"source": "param:handmask.2.eye", "target": "b:0", "op": "abs"}],
           "desk": [{"source": "cc:0:50", "target": "handmask.1.eye", "op": "abs"}],
           "macros": {"macro.1": {"label": "m", "subs": [
               {"base": "handmask.1.eye", "from": 0, "to": 1}]}},
           "node_mode": [{"player": 1, "controller": "pad", "node": "render:handmask.1"}],
           "groups": [{"id": "group.1", "name": "g", "open": False,
                       "nodes": ["render:handmask.1"]}],
           "graph": {"frame": "wired",
                     "nodes": [{"kind": "hands"}, {"kind": "handmask"}, {"kind": "camera"},
                               {"kind": "cut"}],
                     "wires": [{"from": "camera.1", "to": "scene.camera"},
                               {"from": "shape.1", "to": "scene.geometry"},
                               {"from": "hands.1", "to": "scene.geometry"},
                               {"from": "hands.1", "to": "handmask.1.hands"},
                               {"from": "lfo.1", "to": "handmask.1.eye"},
                               {"from": "scene", "to": "cut.1.image"},
                               {"from": "handmask.1", "to": "cut.1.mask"},
                               {"from": "cut.1", "to": "output.1.image"}]}}
    return {**doc, **over}


def test_a_twenty_one_names_the_choice_camera_and_keeps_its_value():
    doc = _twenty_one()
    out = loadables.migrate(copy.deepcopy(doc)).doc
    assert out["schema"] == schema.SAVE_SCHEMA == "hyperspace.loadable/22"
    assert out["values"] == {"handmask.1.camera": 1, "handmask.1.grow": 4.0,
                             "shape.1.scale": 0.7}
    assert [r["target"] for r in out["routes"]] == ["handmask.1.camera", "b:0"]
    assert out["routes"][1]["source"] == "param:handmask.2.camera"
    assert out["desk"][0]["target"] == "handmask.1.camera"
    assert out["macros"]["macro.1"]["subs"][0]["base"] == "handmask.1.camera"
    assert {"from": "lfo.1", "to": "handmask.1.camera"} in out["graph"]["wires"]
    # its words stay as they were, and nothing else moved
    assert (out["name"], out["note"]) == (doc["name"], doc["note"])
    assert out["node_mode"] == doc["node_mode"] and out["groups"] == doc["groups"]
    # what the value means is unchanged: 1 was the first scene's camera, camera.1
    assert view.handmask_camera(out["values"]["handmask.1.camera"]) == "camera.1"
    # a document in today's form is a fixed point
    assert handmaskids.loadable(out) is out
    assert loadables.migrate(copy.deepcopy(out)).doc["values"] == out["values"]


def test_a_patch_twelve_renames_its_values_wires_and_was():
    doc = {"schema": "hyperspace.patch/12", "name": "mask", "note": "",
           "nodes": [{"kind": "hands"}, {"kind": "handmask"}],
           "wires": [{"from": "hands.1", "to": "handmask.1.hands"}],
           "values": {"handmask.1.eye": 1},
           "ports": [{"to": "handmask.1.eye", "was": "handmask.1.eye"}]}
    out = fragments.forward(copy.deepcopy(doc))
    assert out["schema"] == patches.SCHEMA == "hyperspace.patch/13"
    assert out["values"] == {"handmask.1.camera": 1}
    assert out["ports"] == [{"to": "handmask.1.camera", "was": "handmask.1.camera"}]
    assert out["wires"] == doc["wires"] and out["nodes"] == doc["nodes"]
    assert fragments.forward(copy.deepcopy(out)) == out
    # a handmask group patch's values too
    group = {"schema": "hyperspace.patch/12", "name": "g", "group": "handmask",
             "values": {"handmask.2.eye": 0, "handmask.2.feather": 3.0}}
    assert fragments.forward(group)["values"] == {"handmask.2.camera": 0,
                                                  "handmask.2.feather": 3.0}


def test_a_bindings_eleven_gets_only_the_rename():
    doc = {"schema": "hyperspace.bindings/11", "profile": "apc40",
           "bindings": [{"source": "param:handmask.1.eye", "target": "b:0", "op": "abs"},
                        {"source": "key:Z", "target": "shape.1.reset", "op": "fire"}],
           "units": {"depth": "taper"}}
    out, notes = bindings.migrate(copy.deepcopy(doc))
    assert out["schema"] == routing.SCHEMA == "hyperspace.bindings/12"
    assert [(r["source"], r["target"]) for r in out["bindings"]] == [
        ("param:handmask.1.camera", "b:0"), ("key:Z", "shape.1.reset")]
    assert {k: v for k, v in out.items() if k != "bindings"} == {
        **{k: v for k, v in doc.items() if k != "bindings"}, "schema": routing.SCHEMA,
        "units": out["units"]}
    assert len(notes) == 1 and "a hand mask's camera choice" in notes[0]
    assert routing.refusal(out) is None
    assert bindings.migrate(out)[0] == out


def test_a_devices_send_names_the_choice_by_today_id():
    new, notes = machine.config_text('[[devices]]\nkind = "bridge"\nrole = "b"\n'
                                     'send = ["param:handmask.3.eye"]\n')
    assert '"param:handmask.3.camera"' in new and len(notes) == 1
    doc = {"schema": "devices/1",
           "devices": [{"kind": "bridge", "role": "b", "send": "param:handmask.1.eye"}]}
    got = machine.devices_doc(doc)
    assert got is not None and got["devices"][0]["send"] == "param:handmask.1.camera"


def test_the_app_reads_no_twenty_one_and_no_eye_choice():
    assert "tools/migrate_library.py" in schema.refusal({"schema": "hyperspace.loadable/21"},
                                                        where="t")
    with pytest.raises(ValueError, match="run tools/migrate_library.py"):
        patches.forward({"schema": "hyperspace.patch/12", "name": "p"})
    assert "hyperspace.bindings/12" in routing.refusal({"schema": "hyperspace.bindings/11",
                                                       "bindings": []})
    for old in ("handmask.1.eye", "handmask.12.eye"):
        assert view.before_id_rule(old), old
    for new in ("handmask.1.camera", "handmask.1.grow", "camera.1.fov"):
        assert not view.before_id_rule(new), new
    assert "old id" in routing.sink_refusal(routing.Binding("param:handmask.1.eye", "b:0", "abs"))
    # the choice is the hand mask's own param, read off its id
    assert G.node_owner("handmask.2.camera") == "handmask.2"
