"""A `/14` loadable patch and a `patch/5` are lifted to the id rule by the
tool: every node of an id-rule kind `<kind>.<n>` from 1, its params
`<node id>.<key>`, a keyed node's knobs `<node id>.key.<knob>`; the app
reads only the lifted form and refuses the older one in words."""

from __future__ import annotations

import json
import tomllib

import pytest

from hyperspace import graph as G
from hyperspace import patches, schema
from hyperspace.params import Registry, declare_keys, declare_nodes, is_node_param, part_of_id
from hyperspace.view import node_owner
from tools.migration import fragments, idrule
from tools.migration import graphmigrate as M


def _fourteen():
    return {"schema": "hyperspace.loadable/14", "name": "t",
            "values": {"switch.select": 2, "switch.2.select": 1, "delay.every": 3,
                       "cloud.size": 4.0, "key.delay.level": 0.3, "key.acid.soft": 0.2,
                       "composite.under_alpha": 0.5, "view.speed": 0.4},
            "routes": [{"source": "lfo:1", "target": "resize.crop_x", "op": "push"}],
            "layout": {"render:switch": [1, 2], "render:switch.2": [3, 4]},
            "groups": [{"id": "group.1", "name": "g", "open": False,
                        "nodes": ["render:delay", "render:acid"]}],
            "graph": {"frame": "wired",
                      "nodes": [{"kind": "switch"}, {"kind": "switch", "instance": 2},
                                {"kind": "delay"}, {"kind": "resize"}, {"kind": "segment"},
                                {"kind": "composite"}, {"kind": "cloud", "device": "scan"},
                                {"kind": "effect", "file": "acid"}],
                      "wires": [{"from": "shape", "to": "scene.geometry"},
                                {"from": "cloud", "to": "scene.geometry"},
                                {"from": "scene", "to": "switch.in1"},
                                {"from": "switch", "to": "delay.image"},
                                {"from": "delay", "to": "resize.image"},
                                {"from": "resize", "to": "segment.image"},
                                {"from": "segment.fg", "to": "acid.image"},
                                {"from": "acid", "to": "composite.over"},
                                {"from": "scene", "to": "composite.under"},
                                {"from": "switch.2", "to": "output.2.image"},
                                {"from": "composite", "to": "output.all.image"}],
                      "keys": ["delay", "acid"]}}


def test_a_fourteen_names_every_id_rule_node_and_its_params_by_the_rule():
    fwd = M.forward(_fourteen(), {})
    out = fwd.doc
    assert out["schema"] == M.SAVE_SCHEMA == schema.SAVE_SCHEMA == "hyperspace.loadable/28"
    sec = out["graph"]
    # an entry names no node; hands 1, every old frame's, is given its own
    # and the scene its camera (`cameraids`)
    assert sec["nodes"] == [{"kind": "hands"}, *_fourteen()["graph"]["nodes"], {"kind": "camera"}]
    assert {(w["from"], w["to"]) for w in sec["wires"]} == {
        ("camera.1", "scene.camera"),
        ("shape.1", "scene.geometry"), ("cloud.1", "scene.geometry"),
        ("scene", "switch.1.in1"), ("switch.1", "delay.1.image"),
        ("delay.1", "resize.1.image"), ("resize.1", "segment.1.image"),
        ("segment.1.fg", "acid.1.slot.1.image"), ("acid.1.slot.1", "composite.1.over"),
        ("scene", "composite.1.under"), ("switch.2", "output.2.image"),
        ("composite.1", "output.all.image")}
    assert sec["keys"] == ["delay.1", "acid.1.slot.1"]
    assert out["values"] == {"switch.1.select": 2, "switch.2.select": 1, "delay.1.every": 3,
                             "cloud.1.size": 4.0, "delay.1.key.level": 0.3,
                             "acid.1.slot.1.key.soft": 0.2, "composite.1.under_alpha": 0.5,
                             "shape.1.speed": 0.4}
    assert out["routes"][0]["target"] == "resize.1.crop_x"
    assert out["layout"] == {"render:switch.1": [1, 2], "render:switch.2": [3, 4]}
    assert out["groups"][0]["nodes"] == ["render:delay.1", "render:acid.1"]
    spec = G.read_graph(sec)
    assert spec.notes == ()
    assert [s.name for s in spec.switches] == ["switch.1", "switch.2"]
    # a fixed point: a current file comes back as it is, and the step is idempotent
    assert M.forward(out, {}).doc == out
    assert idrule.loadable(out) is out


def test_the_app_reads_no_fourteen_and_no_bare_node_name():
    assert "tools/migrate_library.py" in schema.refusal({"schema": "hyperspace.loadable/14"}, where="t")
    with pytest.raises(ValueError, match="run tools/migrate_library.py"):
        patches.forward({"schema": "hyperspace.patch/5", "name": "p"})
    spec = G.read_graph({"frame": "wired", "nodes": [{"kind": "switch"}],
                         "wires": [{"from": "scene", "to": "switch.in1"},
                                   {"from": "switch", "to": "output.all.image"}]})
    assert any("no node 'switch'" in n for n in spec.notes), spec.notes
    assert any("no input 'switch.in1'" in n for n in spec.notes), spec.notes


def test_before_thirteen_a_bare_cloud_look_is_no_nodes_until_the_clouds_are_made():
    # (a `/12` `cloud.size` was the meta controller's one look: `thirteen`
    # copies it to each cloud it makes, the first's then named by the rule)
    doc = {"schema": M.TWELVE_SCHEMA,
           "graph": {"frame": "wired", "nodes": [],
                     "wires": [{"from": "shape", "to": "scene.geometry"},
                               {"from": "scene", "to": "output.all.image"}]},
           "values": {"cloud.size": 4.0}}
    out = M.forward(doc, {}, clouds=("scan", "desk")).doc
    assert out["values"] == {"cloud.1.size": 4.0, "cloud.2.size": 4.0}
    assert {"from": "cloud.1", "to": "scene.geometry"} in out["graph"]["wires"]


def test_a_patch_five_lifts_its_nodes_ports_and_rows_and_spawns_by_the_rule():
    doc = {"schema": "hyperspace.patch/5", "name": "p",
           "nodes": [{"kind": "delay"}, {"kind": "effect", "file": "acid"}],
           "wires": [{"from": "delay", "to": "acid.image"}],
           "keys": ["delay"],
           "values": {"delay.depth": 4, "key.delay.level": 0.2, "fx.acid.mix": 0.5},
           "routes": [{"source": "lfo:1", "target": "delay.hz", "op": "push"}],
           "lfos": [1],
           "ports": [{"id": "in", "type": "image", "to": "delay.image", "was": "scene"},
                     {"id": "out", "type": "image", "from": "acid",
                      "was": "composite.under"}],
           "layout": {"render:delay": [0, 0]}}
    out = fragments.forward(doc)
    assert out["schema"] == patches.SCHEMA == "hyperspace.patch/18"
    assert out["wires"] == [{"from": "delay.1", "to": "acid.1.slot.1.image"}]
    assert out["keys"] == ["delay.1"]
    assert out["values"] == {"delay.1.depth": 4, "delay.1.key.level": 0.2, "acid.1.mix": 0.5}
    assert out["routes"][0]["target"] == "delay.1.hz"
    assert [p.get("to") or p.get("from") for p in out["ports"]] == ["delay.1.image", "acid.1.slot.1"]
    assert out["ports"][1]["was"] == "composite.1.under"
    assert out["layout"] == {"render:delay.1": [0, 0]}
    assert patches.check(out) == []
    assert fragments.forward(out) == out
    # spawned beside a host's own delay: the next number, its params and knobs after it
    landing = patches.spawn(out, patches.Host(names=frozenset({"delay.1"})))
    assert landing.refusal is None
    assert landing.values == {"delay.2.depth": 4, "delay.2.key.level": 0.2, "acid.1.mix": 0.5}
    assert {(w["from"], w["to"]) for w in landing.wires} == {("delay.2", "acid.1.slot.1.image")}


def test_whose_param_is_read_off_its_id():
    r = Registry()
    declare_nodes(r, "delay", ["delay.1", "delay.12"])
    declare_keys(r, ["delay.1", "acid.1", "hands.2.layer"])
    for pid in ("delay.1.every", "delay.12.hz", "delay.1.key.level"):
        assert pid in r and is_node_param(pid)
    assert node_owner("delay.1.every") == node_owner("delay.1.key.level") == "delay.1"
    assert node_owner("delay.12.hz") == "delay.12" and node_owner("acid.1.slot.1.key.soft") == "acid.1.slot.1"
    assert node_owner("hands.2.layer.key.ramp") == "hands.2.layer"
    assert node_owner("fx.acid.mix") is None and node_owner("delay.every") is None
    # a per-node param is the patch's whatever its node
    assert part_of_id("acid.1.slot.1.key.level") == part_of_id("delay.1.every") == "patch"


def test_a_learned_device_send_follows_the_id_rule_and_sends_the_param():
    from hyperspace import routing
    from hyperspace.routing import Binding
    from tools.migration import bindings as B

    four = {"schema": "hyperspace.bindings/4", "profile": "apc40",
            "bindings": [{"source": "param:delay.hz", "target": "bridge:3", "op": "send"},
                         {"source": "param:key.acid.level", "target": "bridge:4", "op": "send"}]}
    assert "tools/migrate_library.py" in routing.refusal(four)
    out, notes = B.migrate(four)
    assert out["schema"] == routing.SCHEMA == "hyperspace.bindings/18"
    assert [r["source"] for r in out["bindings"]] == ["param:delay.1.hz", "param:acid.1.slot.1.key.level"]
    assert any("delay.1.hz" in n for n in notes)
    assert routing.refusal(out) is None
    assert not B.owed(out)                                           # nothing more to lift
    # the lifted row sends the param the patch declares
    r = Registry()
    declare_nodes(r, "delay", ["delay.1"])
    r["delay.1.hz"].set(60.0)
    rows = [Binding.from_json(d) for d in out["bindings"]]
    got = routing.sink_values(rows[:1], r)
    assert got[3] == pytest.approx(r["delay.1.hz"].eff_norm) and got[3] > 0.0
    # a send still naming the old id is refused in words, never sent as zero
    old = Binding("param:delay.hz", "bridge:3", routing.SINK_OP)
    assert "tools/migrate_library.py" in routing.sink_refusal(old)
    made, bad = routing.sink_rows_from_send("bridge", ["param:delay.hz", "param:delay.1.hz"])
    assert [b.source for b in made] == ["param:delay.1.hz"] and len(bad) == 1


def test_a_devices_send_in_config_and_the_shared_list_follows_the_id_rule():
    from tools.migration import machine

    text = ('# my rig\n[[devices]]\nkind = "bridge"\nrole = "bridge"\n'
            'send = ["lane:*", "param:delay.hz", "param:view.bright"]  # out\n')
    new, notes = machine.config_text(text)
    assert new == text.replace('"param:delay.hz"', '"param:delay.1.hz"').replace(
        '"param:view.bright"', '"param:shape.1.bright"').replace('"lane:*"', '"lane@analyzer:*"')
    assert notes == ["send lane:* is lane@analyzer:* (today's ids)",
                     "send param:delay.hz is param:delay.1.hz (today's ids)",
                     "send param:view.bright is param:shape.1.bright (today's ids)"]
    assert machine.config_text(new) == (new, [])
    doc = {"schema": "devices/1",
           "devices": [{"kind": "bridge", "role": "b", "send": ["param:cloud.size"]}],
           "unwritten": [{"entry": {"kind": "bridge", "role": "c", "send": "param:matte.key"}}]}
    got = machine.devices_doc(doc)
    assert got is not None
    assert got["devices"][0]["send"] == ["param:cloud.1.size"]
    assert got["unwritten"][0]["entry"]["send"] == "param:matte.1.key"
    assert machine.devices_doc(got) is None


def test_a_send_is_lifted_whichever_way_its_strings_are_quoted_and_keeps_its_channels():
    from hyperspace import routing
    from tools.migration import machine

    text = ("[[devices]] # the bridge\nkind = 'bridge'\nrole = 'b'\n"
            "send = ['param:delay.hz', \"param:matte\\u002Ekey\", 'param:view.bright']"
            "  # 'param:delay.hz' stays in a comment\n")
    new, notes = machine.config_text(text)
    assert tomllib.loads(new)["devices"][0]["send"] == [
        "param:delay.1.hz", "param:matte.1.key", "param:shape.1.bright"]
    assert "# the bridge" in new and "# 'param:delay.hz' stays in a comment" in new
    assert len(notes) == 3
    rows, bad = routing.sink_rows_from_send("b", tomllib.loads(new)["devices"][0]["send"])
    assert bad == [] and [(b.source, b.target) for b in rows] == [
        ("param:delay.1.hz", "b:0"), ("param:matte.1.key", "b:1"), ("param:shape.1.bright", "b:2")]


@pytest.mark.parametrize("text", [
    '[[ devices ]]\nkind = "bridge"\nrole = "b"\nsend = ["param:delay.hz"]\n',
    '[[ "devices" ]]\nkind = "bridge"\nrole = "b"\nsend = ["param:delay.hz"]\n',
    '[[devices]]\nkind = "bridge"\nrole = "b"\n"send" = ["param:delay.hz"]\n',
    "[[devices]]\nkind = 'bridge'\nrole = 'b'\n'send' = 'param:delay.hz'\n",
    '[ bridge ]\nenabled = true\n"send" = ["param:delay.hz"]\n',
], ids=["spaced header", "quoted table name", "quoted key", "literal key and one send",
        "spaced old bridge table"])
def test_a_send_is_lifted_however_its_table_header_and_key_are_spelled(text):
    from tools.migration import machine

    new, notes = machine.config_text(text)
    sends = [e["send"] for e in tomllib.loads(new)["devices"] if "send" in e]
    assert sends in ([["param:delay.1.hz"]], ["param:delay.1.hz"])
    assert notes[0] == "send param:delay.hz is param:delay.1.hz (today's ids)"


@pytest.mark.parametrize("text", [
    '[[ devices ]]\nkind = "bridge"\nrole = "b"\nsend = ["param:camera.zoom"]\n',
    "[[devices]]\nkind = 'bridge'\nrole = 'b'\n'send' = 'param:camera.zoom'\n",
    '[ bridge ]\nenabled = true\n"send" = ["param:camera.zoom"]\n',
], ids=["spaced header", "literal key and one send", "spaced old bridge table"])
def test_a_send_on_the_shapes_old_ids_is_lifted_however_it_is_spelled(text):
    from tools.migration import machine

    new, notes = machine.config_text(text)
    sends = [e["send"] for e in tomllib.loads(new)["devices"] if "send" in e]
    assert sends in ([["param:shape.1.scale"]], ["param:shape.1.scale"])
    assert notes[0] == "send param:camera.zoom is param:shape.1.scale (today's ids)"


@pytest.mark.parametrize(("text", "want"), [
    ('devices = [{kind = "bridge", role = "b", send = ["param:delay.hz"]}]\n', "param:delay.1.hz"),
    ('bridge.enabled = true\nbridge.send = ["param:delay.hz"]\n', "param:delay.1.hz"),
    ('devices = [{kind = "bridge", role = "b", send = ["param:view.bright"]}]\n',
     "param:shape.1.bright"),
], ids=["inline entry", "dotted key", "inline entry on the shape's old id"])
def test_a_send_spelled_any_other_way_is_reported_and_its_file_left(tmp_path, text, want):
    from tools.migration import machine

    path = tmp_path / "config.toml"
    path.write_text(text)
    lifts, problems = machine.plan(tmp_path, None)
    assert path not in [x.path for x in lifts]
    assert len(problems) == 1 and str(path) in problems[0]
    assert "edit it by hand" in problems[0] and want in problems[0]
    machine.write(lifts, tmp_path)
    assert path.read_text() == text


def _seeding(tmp_path, monkeypatch, listed):
    from tools.migration import devicelistfile as devicelist

    home, lib = tmp_path / "machine", tmp_path / "Drive"
    (lib / "loadable").mkdir(parents=True)
    home.mkdir()
    monkeypatch.setenv("HYPERSPACE_HOME", str(home))
    (home / "config.toml").write_text(
        f'[library]\npath = "{lib}"\n[bridge]\nenabled = true\n'
        "send = ['param:delay.hz', \"lane:3\"]\n")
    if listed is not None:
        (lib / devicelist.FILE).write_text(devicelist.text(listed))
    lifts, problems = machine_plan(home, lib)
    assert problems == []
    return home, lib, lifts


def machine_plan(home, lib):
    from tools.migration import machine
    return machine.plan(home, lib)


@pytest.mark.parametrize("listed", [None, [{"role": "other", "kind": "bridge",
                                            "send": ["param:cloud.size"]}]],
                         ids=["no shared list", "a shared list"])
def test_the_device_seed_and_its_sends_are_one_write_of_the_shared_list(
        tmp_path, monkeypatch, listed):
    from tools.migration import devicelistfile as devicelist
    from tools.migration import machine

    home, lib, lifts = _seeding(tmp_path, monkeypatch, listed)
    path = lib / devicelist.FILE
    mine = [x for x in lifts if x.path == path]
    assert len(mine) == 1 and mine[0].old == (path.read_bytes() if listed else b"")
    assert [x.path for x in lifts].index(path) < [x.path for x in lifts].index(
        home / devicelist.HERE) < [x.path for x in lifts].index(home / "config.toml")
    assert machine.write(lifts, home)[1] == []
    sends = {e["role"]: e.get("send") for e in json.loads(path.read_text())["devices"]}
    assert sends["bridge"] == ["param:delay.1.hz", "lane@analyzer:3"]
    if listed:
        assert sends["other"] == ["param:cloud.1.size"]
    assert "param:delay.1.hz" in (home / "config.toml").read_text()


def test_a_relearned_four_keeps_every_row_and_opens(tmp_path):
    from hyperspace import routing
    from hyperspace.routing import Binding, Bindings
    from tools.migration import bindings as B

    table = Bindings.factory()
    view = Binding("pad:VIEW", "tempo.tap", "fire")
    table.bindings = [b for b in table.bindings if b.source != "pad:VIEW"] + [view]
    four = {**table.to_json(), "schema": "hyperspace.bindings/4"}
    four["bindings"].append({"source": "param:delay.hz", "target": "bridge:3",
                             "op": routing.SINK_OP})
    out, notes = B.migrate(four)
    assert out["schema"] == routing.SCHEMA
    assert out["bindings"][:-1] == four["bindings"][:-1]           # every row as it was
    assert out["bindings"][-1]["source"] == "param:delay.1.hz"
    assert len(notes) == 1
    path = tmp_path / "bindings.json"
    path.write_text(json.dumps(out))
    got = Bindings.load(path)
    assert got.error == "" and not got.refused
    assert any(b.source == "pad:VIEW" and b.target == "tempo.tap" for b in got.bindings)


def test_an_unmarked_four_has_its_depths_retapered_its_relearned_rows_kept():
    from hyperspace.params import DEPTH_TAPER, DEPTH_UNIT, UNITS_KEY
    from hyperspace.routing import Binding, Bindings
    from tools.migration import bindings as B
    from tools.migration.retaper import fx_files, retaper_depths

    row = {"source": "note:0:53", "target": "fx.warp.amount", "op": "set", "value": 0.5}
    table = Bindings.factory()
    table.bindings = [b for b in table.bindings if b.source != "pad:VIEW"] + [
        Binding("pad:VIEW", "tempo.tap", "fire")]
    four = {**table.to_json(), "schema": "hyperspace.bindings/4"}
    four.pop(UNITS_KEY, None)
    four["bindings"].append(dict(row))
    want, _ = retaper_depths({"bindings": [dict(row)]}, fx_files())
    out, notes = B.migrate(four)
    assert out[UNITS_KEY] == {DEPTH_UNIT: DEPTH_TAPER}
    got = next(r for r in out["bindings"] if r["target"] == "warp.1.amount")
    assert got["value"] == want["bindings"][0]["value"] != 0.5
    assert any("fx.warp.amount" in n for n in notes)
    assert {"source": "pad:VIEW", "target": "tempo.tap", "op": "fire"} in out["bindings"]
    # a marked one keeps its depths as they are
    marked, _ = B.migrate({**four, UNITS_KEY: {DEPTH_UNIT: DEPTH_TAPER}})
    assert next(r for r in marked["bindings"] if r["target"] == "warp.1.amount")["value"] == 0.5


def test_only_a_devices_send_moves_and_a_nan_elsewhere_stands():
    from tools.migration import machine

    text = ('[library]\npath = "param:delay.hz"  # a folder\nalpha = nan\n'
            "[[devices]] # the bridge\nkind = 'bridge'\nrole = 'b'\n"
            "send = [\n  'param:delay.hz', # one\n  \"param:view.bright\",\n]\n")
    new, notes = machine.config_text(text)
    data = tomllib.loads(new)
    assert data["library"]["path"] == "param:delay.hz"
    assert data["devices"][0]["send"] == ["param:delay.1.hz", "param:shape.1.bright"]
    assert "# a folder" in new and "# one" in new and "alpha = nan" in new
    assert len(notes) == 2
    # the old bridge table's send, which becomes a listed entry
    old = '[library]\npath = "param:delay.hz"\n[bridge]\nsend = [\'param:cut.amount\']\n'
    new, _ = machine.config_text(old)
    data = tomllib.loads(new)
    assert data["library"]["path"] == "param:delay.hz"
    assert [e["send"] for e in data["devices"] if "send" in e] == [["param:cut.1.amount"]]


def test_a_twelve_that_cut_its_first_cloud_keeps_it_out_of_the_scene():
    doc = {"schema": M.TWELVE_SCHEMA,
           "graph": {"frame": "wired", "nodes": [],
                     "wires": [{"from": "shape", "to": "scene.geometry"},
                               {"from": "scene", "to": "output.all.image"}]},
           "bus": {"cut": [{"from": "cloud", "to": "scene.geometry"}]}}
    out = M.forward(doc, {}, clouds=("scan", "desk")).doc
    sec = out["graph"]
    assert {"from": "cloud.2", "to": "scene.geometry"} in sec["wires"]
    assert not any(w["from"] == "cloud.1" for w in sec["wires"])
    assert [e.get("instance", 1) for e in sec["nodes"] if e.get("kind") == "cloud"] == [2]
    assert "cut" not in (out.get("bus") or {})
