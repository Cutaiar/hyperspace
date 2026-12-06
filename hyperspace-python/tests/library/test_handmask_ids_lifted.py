"""A hand mask's camera as a wire into its `camera` port: the tool lifts every
stored surface (`tools/migration/handmaskids.py`), the app reads only today's
form, and a patch carries the wire as any other."""

from __future__ import annotations

import copy

import pytest

from hyperspace import graph as G
from hyperspace import params, patches, routing, schema, view
from tools.migration import bindings, fragments, handmaskids, loadables, machine


def _twenty_one(**over) -> dict:
    """A `/21` loadable patch: two hand masks on hands 1, one through the scene's camera."""
    doc = {"schema": "hyperspace.loadable/21", "name": "handmask.1.eye", "note": "eye",
           "values": {"handmask.1.eye": 1, "handmask.1.grow": 4.0, "handmask.2.eye": 0,
                      "shape.1.scale": 0.7},
           "routes": [{"source": "lane:0", "target": "handmask.1.eye", "op": "push"},
                      {"source": "param:handmask.2.eye", "target": "b:0", "op": "abs"},
                      {"source": "lane:1", "target": "handmask.1.grow", "op": "push"}],
           "desk": [{"source": "cc:0:50", "target": "handmask.1.eye", "op": "abs"}],
           "macros": {"macro.1": {"label": "m", "subs": [
               {"base": "handmask.1.eye", "from": 0, "to": 1},
               {"base": "handmask.1.grow", "from": 0, "to": 8}]}},
           "node_mode": [{"player": 1, "controller": "pad", "node": "render:handmask.1"}],
           "graph": {"frame": "wired",
                     "nodes": [{"kind": "hands"}, {"kind": "handmask"},
                               {"kind": "handmask", "instance": 2}, {"kind": "camera"},
                               {"kind": "cut"}],
                     "wires": [{"from": "camera.1", "to": "scene.camera"},
                               {"from": "shape.1", "to": "scene.geometry"},
                               {"from": "hands.1", "to": "scene.geometry"},
                               {"from": "hands.1", "to": "handmask.1.hands"},
                               {"from": "hands.1", "to": "handmask.2.hands"},
                               {"from": "lfo.1", "to": "handmask.1.eye"},
                               {"from": "scene", "to": "cut.1.image"},
                               {"from": "handmask.1", "to": "cut.1.mask"},
                               {"from": "cut.1", "to": "output.1.image"}]}}
    return {**doc, **over}


def test_a_twenty_one_wires_the_chosen_camera_and_drops_what_drove_the_choice():
    doc = _twenty_one()
    got = loadables.migrate(copy.deepcopy(doc))
    out = got.doc
    assert out["schema"] == schema.SAVE_SCHEMA == "hyperspace.loadable/26"
    # 1, "the scene", was camera.1: a wire; 0, the hands layer, is none
    wires = out["graph"]["wires"]
    assert {"from": "camera.1", "to": "handmask.1.camera"} in wires
    assert not any(w["to"] == "handmask.2.camera" for w in wires)
    assert out["values"] == {"handmask.1.grow": 4.0, "shape.1.scale": 0.7}
    # what drove or read the choice has nothing left to drive: dropped, each said
    assert [r["target"] for r in out["routes"]] == ["handmask.1.grow"]
    assert out["desk"] == []
    assert [s["base"] for s in out["macros"]["macro.1"]["subs"]] == ["handmask.1.grow"]
    assert not any(w["to"] == "handmask.1.eye" for w in wires)
    said = " ".join(got.notes)
    for gone in ("lane:0 → handmask.1.eye", "param:handmask.2.eye → b:0",
                 "cc:0:50 → handmask.1.eye", "lfo.1 → handmask.1.eye"):
        assert gone in said, gone
    # its words stay, the rest is as it was
    assert (out["name"], out["note"]) == (doc["name"], doc["note"])
    assert out["node_mode"] == doc["node_mode"]
    # the section reads, the camera wire is a camera's into a mask's camera
    assert G.read_graph(out["graph"]).notes == ()
    assert handmaskids.loadable(out) is out


def test_only_what_refers_to_the_choice_goes_a_name_like_it_stays():
    doc = _twenty_one(
        groups=[{"id": "group.1", "name": "handmask.1.eye", "open": False,
                 "nodes": ["render:handmask.1", "render:cut.1"]}],
        macros={"macro.1": {"label": "handmask.1.eye", "subs": [
            {"depth": {"source": "lane:0", "target": "handmask.1.eye"}, "from": 0, "to": 1},
            {"depth": {"source": "lane:1", "target": "handmask.1.grow"}, "from": 0, "to": 1}]}})
    got = loadables.migrate(copy.deepcopy(doc))
    # a group (and a macro) named like the retired id keeps its name and members
    assert got.doc["groups"] == doc["groups"]
    assert got.doc["macros"]["macro.1"]["label"] == "handmask.1.eye"
    # the depth subscriber on the retired route goes with the route, said; the other
    # stays, on the analyzer device's lane
    assert got.doc["macros"]["macro.1"]["subs"] == [
        {"depth": {"source": "lane@analyzer:1", "target": "handmask.1.grow"},
         "from": 0, "to": 1}]
    assert any("depth subscriber on the row lane:0 → handmask.1.eye" in n for n in got.notes)


def test_a_choice_of_a_camera_the_look_does_not_hold_is_no_wire_and_said():
    doc = _twenty_one()
    doc["values"]["handmask.1.eye"] = 3
    got = loadables.migrate(doc)
    assert not any(w["to"] == "handmask.1.camera" for w in got.doc["graph"]["wires"])
    assert any("camera.3" in n and "hands layer" in n for n in got.notes)


def test_a_patch_twelve_wires_its_own_camera_and_drops_an_inlet_on_the_choice():
    doc = {"schema": "hyperspace.patch/12", "name": "mask", "note": "",
           "nodes": [{"kind": "hands"}, {"kind": "handmask"}, {"kind": "camera", "instance": 2}],
           "wires": [{"from": "hands.1", "to": "handmask.1.hands"},
                     {"from": "camera.2", "to": "scene.2.camera"}],
           "values": {"handmask.1.eye": 2},
           "ports": [{"id": "in", "type": "value", "to": "handmask.1.eye",
                      "was": "lfo.1"}]}
    notes: list[str] = []
    out = fragments.forward(copy.deepcopy(doc), notes=notes)
    assert out["schema"] == patches.SCHEMA == "hyperspace.patch/16"
    assert out["values"] == {}
    assert {"from": "camera.2", "to": "handmask.1.camera"} in out["wires"]
    assert out["ports"] == []
    assert any("handmask.1.eye" in n for n in notes)
    assert fragments.forward(copy.deepcopy(out)) == out
    # a handmask group patch's choice has no mask to wire: dropped, said
    group = {"schema": "hyperspace.patch/12", "name": "g", "group": "handmask",
             "values": {"handmask.2.eye": 1, "handmask.2.feather": 3.0}}
    notes = []
    assert fragments.forward(group, notes=notes)["values"] == {"handmask.2.feather": 3.0}
    assert any("handmask.2.eye" in n for n in notes)


def test_a_bindings_eleven_drops_a_row_on_the_choice_and_keeps_the_rest_as_it_was():
    doc = {"schema": "hyperspace.bindings/11", "profile": "apc40",
           "bindings": [{"source": "param:handmask.1.eye", "target": "b:0", "op": "abs"},
                        {"source": "cc:0:48", "target": "handmask.1.eye", "op": "abs"},
                        {"source": "key:Z", "target": "shape.1.reset", "op": "fire"}],
           "units": {"depth": "taper"}}
    out, notes = bindings.migrate(copy.deepcopy(doc))
    assert out["schema"] == routing.SCHEMA == "hyperspace.bindings/15"
    assert [(r["source"], r["target"]) for r in out["bindings"]] == [("key:Z", "shape.1.reset")]
    assert {k: v for k, v in out.items() if k != "bindings"} == {
        **{k: v for k, v in doc.items() if k != "bindings"}, "schema": routing.SCHEMA,
        "units": out["units"]}
    assert len(notes) == 2 and all("a hand mask's camera choice" in n for n in notes)
    assert routing.refusal(out) is None
    assert bindings.migrate(out)[0] == out


HEAD = '# my rig\n[[devices]]\nkind = "bridge"\nrole = "b"\n'


@pytest.mark.parametrize(("send", "want"), [
    # an inline list: first, last, middle
    ('send = ["param:handmask.3.eye", "param:delay.1.hz"]\n',
     'send = ["param:delay.1.hz"]\n'),
    ("send = ['param:delay.1.hz', 'param:handmask.3.eye']\n",
     "send = ['param:delay.1.hz']\n"),
    ('send = ["param:delay.1.hz", "param:handmask.3.eye", "param:shape.1.bright"]  # out\n',
     'send = ["param:delay.1.hz", "param:shape.1.bright"]  # out\n'),
    # a list over several lines
    (('send = [\n    "param:delay.1.hz",\n    "param:handmask.3.eye",\n'
      '    "param:shape.1.bright",\n]\n'),
     'send = [\n    "param:delay.1.hz",\n    "param:shape.1.bright",\n]\n'),
    # the list's only element, and a send that is the choice alone
    ('send = ["param:handmask.3.eye"]\n', 'send = []\n'),
    ('send = "param:handmask.3.eye"\nchannel = 2\n', 'channel = 2\n'),
    # a comment between the item and its comma, the comma on the next line
    ('send = ["param:handmask.3.eye"  # gone\n  , "param:delay.1.hz"]\n',
     'send = [  # gone\n   "param:delay.1.hz"]\n'),
    # the id spelled with an escape, and in a literal string
    ('send = ["param:handmask.3.\\u0065ye", "param:delay.1.hz"]\n',
     'send = ["param:delay.1.hz"]\n'),
    ("send = ['param:delay.1.hz', 'param:handmask.3.eye']  # two\n",
     "send = ['param:delay.1.hz']  # two\n"),
    # a comment on the cut item's line, or the cut send's, stays at its indent
    (('send = [\n    "param:delay.1.hz",\n    "param:handmask.3.eye",  # the mask\n'
      '    "param:shape.1.bright",\n]\n'),
     'send = [\n    "param:delay.1.hz",\n    # the mask\n    "param:shape.1.bright",\n]\n'),
    ('  send = "param:handmask.3.eye"  # the mask\nchannel = 2\n',
     '  # the mask\nchannel = 2\n'),
])
def test_a_send_on_the_choice_is_dropped_from_config_and_said(send, want):
    new, notes = machine.config_text(HEAD + send)
    assert new == HEAD + want
    assert len(notes) == 1 and "dropped send param:handmask.3.eye" in notes[0]
    assert machine.config_text(new) == (new, [])


def test_a_send_on_the_choice_is_cut_from_a_crlf_file_and_its_other_lines_keep_theirs():
    head = HEAD.replace("\n", "\r\n")
    new, notes = machine.config_text(head + 'send = "param:handmask.3.eye"\r\nchannel = 2\r\n')
    assert new == head + "channel = 2\r\n" and len(notes) == 1
    new, _ = machine.config_text(head + 'send = [\r\n  "param:handmask.3.eye",\r\n'
                                        '  "param:delay.1.hz",\r\n]\r\n')
    assert new == head + 'send = [\r\n  "param:delay.1.hz",\r\n]\r\n'


def test_only_a_devices_send_is_cut_and_a_send_it_cannot_cut_is_refused_whole():
    # the id anywhere but a device's send is left as it is
    text = HEAD + 'send = ["param:delay.1.hz"]\nnote = "param:handmask.3.eye"\n'
    assert machine.config_text(text) == (text, [])
    # a send in an inline table is not one this tool cuts: refused, never written broken
    with pytest.raises(ValueError, match="by hand"):
        machine.config_text('devices = [{kind = "bridge", role = "b", '
                            'send = "param:handmask.3.eye"}]\n')


def test_a_devices_send_on_the_choice_is_dropped_from_the_shared_list():
    doc = {"schema": "devices/1",
           "devices": [{"kind": "bridge", "role": "b",
                        "send": ["param:handmask.1.eye", "param:delay.1.hz"]},
                       {"kind": "bridge", "role": "c", "send": "param:handmask.1.eye"}]}
    got = machine.devices_doc(doc)
    assert got is not None and got["devices"][0]["send"] == ["param:delay.1.hz"]
    assert "send" not in got["devices"][1]


def test_the_app_reads_no_twenty_one_and_no_eye_choice():
    assert "tools/migrate_library.py" in schema.refusal({"schema": "hyperspace.loadable/21"},
                                                        where="t")
    with pytest.raises(ValueError, match="run tools/migrate_library.py"):
        patches.forward({"schema": "hyperspace.patch/12", "name": "p"})
    assert "hyperspace.bindings/15" in routing.refusal({"schema": "hyperspace.bindings/11",
                                                       "bindings": []})
    for old in ("handmask.1.eye", "handmask.12.eye"):
        assert view.before_id_rule(old), old
    assert "old id" in routing.sink_refusal(routing.Binding("param:handmask.1.eye", "b:0", "abs"))
    # a hand mask has no camera param: its camera is a wire
    assert params.node_ids("handmask", "handmask.1") == [
        "handmask.1.grow", "handmask.1.feather", "handmask.1.invert"]
    assert G.WIRED_TAKES["handmask"]["camera"] == G.CAMERA


MASKED = {"frame": "wired",
          "nodes": [{"kind": "hands"}, {"kind": "handmask"}, {"kind": "camera", "instance": 2},
                    {"kind": "cut"}],
          "wires": [{"from": "hands.1", "to": "handmask.1.hands"},
                    {"from": "camera.2", "to": "handmask.1.camera"},
                    {"from": "scene", "to": "cut.1.image"},
                    {"from": "handmask.1", "to": "cut.1.mask"},
                    {"from": "cut.1", "to": "output.1.image"}]}


def test_a_patch_carries_the_masks_camera_wire_renamed_with_its_camera():
    spec = G.read_graph(MASKED)
    assert spec.notes == ()
    # saved as a patch: the camera is compacted to camera.1, its wire with it
    doc, refused = patches.lift(spec, routing.Bindings(), {}, {},
                                ["render:hands.1", "render:handmask.1", "render:camera.2"])
    assert refused == []
    assert {"from": "camera.1", "to": "handmask.1.camera"} in doc["wires"]
    # spawned into a host that holds camera.1 and handmask.1: both move, the wire too
    landing = patches.spawn({**doc, "schema": patches.SCHEMA, "name": "m", "note": ""},
                            patches.Host(names=frozenset({"camera.1", "handmask.1",
                                                          "hands.1"})))
    assert landing.refusal is None
    pairs = {(w["from"], w["to"]) for w in landing.wires}
    assert ("camera.2", "handmask.2.camera") in pairs


def test_a_wire_into_a_masks_camera_takes_a_camera_alone():
    spec = G.read_graph({**MASKED, "wires": [*MASKED["wires"],
                                             {"from": "hands.1", "to": "handmask.1.camera"}]})
    assert any(G.HANDMASK_TAKES_CAMERA.format(dst="handmask.1.camera") in n
               for n in spec.notes)
