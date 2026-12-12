"""Every picture of an effect as its slot by the id rule, `acid.1.slot.1`
the first: the tool lifts every stored surface that can name an effect's
first picture (`tools/migration/slotids.py`), and the app reads only today's
form."""

from __future__ import annotations

import copy

import pytest

from hyperspace import graph as G
from hyperspace import patches, routing, schema
from tools.migration import bindings, fragments, loadables, machine, slotids


def test_the_rename_moves_only_an_effects_picture_and_its_black_is_clear():
    assert slotids.node("acid.1") == "acid.1.slot.1"
    assert slotids.end("acid.1.image") == "acid.1.slot.1.image"
    assert slotids.end("trail.1.stack") == "trail.1.slot.1.stack"
    assert slotids.end("wave.1.amount") == "wave.1.amount"         # a knob stays on the node
    assert slotids.rename("fade.1.key.level") == "fade.1.slot.1.key.level"
    assert slotids.rename("param:fade.1.key.level") == "param:fade.1.slot.1.key.level"
    assert slotids.canvas("rout:acid.1") == "rout:acid.1.slot.1"
    assert slotids.canvas("rin:acid.1/aux") == "rin:acid.1.slot.1/aux"
    for same in ("acid.1.slot.2", "acid.1.slot.2.image", "acid.1.mix", "switch.1",
                 "switch.1.in1", "delay.1.key.level", "scene", "render:acid.1",
                 "rin:acid.1/amount", 3):
        assert slotids.node(same) == same and slotids.end(same) == same
        assert slotids.rename(same) == same and slotids.canvas(same) == same


def _twenty_three() -> dict:
    return {"schema": "hyperspace.loadable/23", "name": "acid.1", "note": "keyed acid.1",
            "values": {"acid.1.on": True, "acid.1.key.level": 0.3},
            "routes": [{"source": "lane:0", "target": "acid.1.key.level", "op": "push",
                        "value": 0.5}],
            "graph": {"frame": "wired",
                      "nodes": [{"kind": "hands", "laid": "over"},
                                {"kind": "effect", "file": "acid", "slots": 2},
                                {"kind": "effect", "file": "wave"}, {"kind": "camera"}],
                      "wires": [{"from": "camera.1", "to": "scene.camera"},
                                {"from": "shape.1", "to": "scene.geometry"},
                                {"from": "scene", "to": "acid.1.image"},
                                {"from": "scene", "to": "acid.1.aux"},
                                {"from": "wave.1", "to": "acid.1.slot.2.image"},
                                {"from": "acid.1", "to": "output.all.image"},
                                {"from": "acid.1.slot.2", "to": "output.2.image"},
                                {"from": "scene", "to": "wave.1.image"}],
                      "keys": ["acid.1"]}}


def test_a_loadable_twenty_three_names_every_picture_by_its_slot():
    doc = _twenty_three()
    out = loadables.migrate(copy.deepcopy(doc)).doc
    assert out["schema"] == schema.SAVE_SCHEMA == "hyperspace.loadable/27"
    pairs = [(w["from"], w["to"]) for w in out["graph"]["wires"]]
    assert {("scene", "acid.1.slot.1.image"), ("scene", "acid.1.slot.1.aux"),
            ("wave.1.slot.1", "acid.1.slot.2.image"), ("acid.1.slot.1", "output.all.image"),
            ("acid.1.slot.2", "output.2.image")} <= set(pairs)
    assert out["graph"]["keys"] == ["acid.1.slot.1"]
    assert out["values"]["acid.1.slot.1.key.level"] == 0.3 and out["values"]["acid.1.on"]
    assert out["routes"][0]["target"] == "acid.1.slot.1.key.level"
    # the words stay as written
    assert (out["name"], out["note"]) == ("acid.1", "keyed acid.1")
    spec = G.read_graph(out["graph"])
    assert spec.notes == () and G.run_back(spec, "output.all.image") == ("acid.1.slot.1",)
    assert loadables.migrate(copy.deepcopy(out)).doc == out
    assert "tools/migrate_library.py" in schema.refusal(doc, where="t")


def test_a_patch_fourteen_names_its_wires_ports_keys_and_layout_by_the_slot():
    doc = {"schema": "hyperspace.patch/14", "name": "p", "note": "",
           "nodes": [{"kind": "effect", "file": "acid"}, {"kind": "effect", "file": "wobble"}],
           "wires": [{"from": "acid.1", "to": "wobble.1.image"}],
           "keys": ["wobble.1"], "values": {"wobble.1.key.level": 0.1}, "modifiers": [],
           "routes": [], "desk": [], "macros": {}, "lfos": [], "envs": [],
           "ports": [{"id": "in", "type": "image", "to": "acid.1.image", "was": "scene"},
                     {"id": "out", "type": "image", "from": "wobble.1",
                      "was": "zoomblur.2.image"},
                     {"id": "in2", "type": "image", "to": "wobble.1.aux", "was": "zoomblur.2"}],
           "layout": {"render:acid.1": [0, 0], "render:wobble.1": [1, 0]}}
    out = fragments.forward(copy.deepcopy(doc))
    assert out["schema"] == patches.SCHEMA == "hyperspace.patch/17"
    assert out["wires"] == [{"from": "acid.1.slot.1", "to": "wobble.1.slot.1.image"}]
    assert out["keys"] == ["wobble.1.slot.1"]
    assert out["values"] == {"wobble.1.slot.1.key.level": 0.1}
    assert [(p.get("to") or p.get("from"), p["was"]) for p in out["ports"]] == [
        ("acid.1.slot.1.image", "scene"), ("wobble.1.slot.1", "zoomblur.2.slot.1.image"),
        ("wobble.1.slot.1.aux", "zoomblur.2.slot.1")]
    assert out["layout"] == doc["layout"]          # (a node keeps its place)
    assert fragments.forward(copy.deepcopy(out)) == out
    assert patches.check(out) == []
    with pytest.raises(ValueError, match="run tools/migrate_library.py"):
        patches.forward(doc)


def test_a_bindings_thirteen_gets_only_the_rename():
    doc = {"schema": "hyperspace.bindings/13", "profile": "apc40",
           "bindings": [{"source": "param:fade.1.key.level", "target": "b:0", "op": "abs"},
                        {"source": "cc:0:48", "target": "band.ctl.gain", "op": "abs"},
                        {"source": "key:Z", "target": "shape.1.reset", "op": "fire"}],
           "units": {"depth": "taper"}}
    out, notes = bindings.migrate(copy.deepcopy(doc))
    assert out["schema"] == routing.SCHEMA == "hyperspace.bindings/17"
    assert [(r["source"], r["target"], r.get("scale")) for r in out["bindings"]] == [
        ("param:fade.1.slot.1.key.level", "b:0", None),
        ("cc:0:48", "band.ctl.gain", None), ("key:Z", "shape.1.reset", None)]
    assert {k: v for k, v in out.items() if k != "bindings"} == {
        **{k: v for k, v in doc.items() if k != "bindings"}, "schema": routing.SCHEMA,
        "units": out["units"]}
    assert len(notes) == 1 and "slot 1" in notes[0]
    assert routing.refusal(out) is None and routing.refusal(doc) is not None
    assert bindings.migrate(out)[0] == out


def test_a_device_send_names_the_slots_black_is_clear():
    doc = {"schema": "devices/1",
           "devices": [{"kind": "midi", "role": "a", "send": ["param:fade.1.key.level"]},
                       {"kind": "bridge", "role": "c", "send": "param:acid.2.key.soft"}]}
    got = machine.devices_doc(doc)
    assert got is not None
    assert got["devices"][0]["send"] == ["param:fade.1.slot.1.key.level"]
    assert got["devices"][1]["send"] == "param:acid.2.slot.1.key.soft"
    assert machine.devices_doc(got) is None
    text = '# the rig\n[[devices]]\nrole = "a"  # mine\nsend = ["param:fade.1.key.level"]\n'
    new, _ = machine.config_text(text)
    assert new == text.replace("fade.1.key.level", "fade.1.slot.1.key.level")
