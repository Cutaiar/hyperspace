"""A `/14` loadable patch and a `patch/5` are lifted to the id rule by the
tool: every node of an id-rule kind `<kind>.<n>` from 1, its params
`<node id>.<key>`, a keyed node's knobs `<node id>.key.<knob>`; the app
reads only the lifted form and refuses the older one in words."""

from __future__ import annotations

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
    assert out["schema"] == M.FIFTEEN_SCHEMA == schema.SAVE_SCHEMA == "hyperspace.loadable/15"
    sec = out["graph"]
    assert sec["nodes"] == _fourteen()["graph"]["nodes"]           # an entry names no node
    assert {(w["from"], w["to"]) for w in sec["wires"]} == {
        ("shape", "scene.geometry"), ("cloud.1", "scene.geometry"),
        ("scene", "switch.1.in1"), ("switch.1", "delay.1.image"),
        ("delay.1", "resize.1.image"), ("resize.1", "segment.1.image"),
        ("segment.1.fg", "acid.image"), ("acid", "composite.1.over"),
        ("scene", "composite.1.under"), ("switch.2", "output.2.image"),
        ("composite.1", "output.all.image")}
    assert sec["keys"] == ["delay.1", "acid"]
    assert out["values"] == {"switch.1.select": 2, "switch.2.select": 1, "delay.1.every": 3,
                             "cloud.1.size": 4.0, "delay.1.key.level": 0.3,
                             "acid.key.soft": 0.2, "composite.1.under_alpha": 0.5,
                             "view.speed": 0.4}
    assert out["routes"][0]["target"] == "resize.1.crop_x"
    assert out["layout"] == {"render:switch.1": [1, 2], "render:switch.2": [3, 4]}
    assert out["groups"][0]["nodes"] == ["render:delay.1", "render:acid"]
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
    assert out["schema"] == patches.SCHEMA == "hyperspace.patch/6"
    assert out["wires"] == [{"from": "delay.1", "to": "acid.image"}]
    assert out["keys"] == ["delay.1"]
    assert out["values"] == {"delay.1.depth": 4, "delay.1.key.level": 0.2, "fx.acid.mix": 0.5}
    assert out["routes"][0]["target"] == "delay.1.hz"
    assert [p.get("to") or p.get("from") for p in out["ports"]] == ["delay.1.image", "acid"]
    assert out["ports"][1]["was"] == "composite.1.under"
    assert out["layout"] == {"render:delay.1": [0, 0]}
    assert patches.check(out) == []
    assert fragments.forward(out) == out
    # spawned beside a host's own delay: the next number, its params and knobs after it
    landing = patches.spawn(out, patches.Host(names=frozenset({"delay.1"})))
    assert landing.refusal is None
    assert landing.values == {"delay.2.depth": 4, "delay.2.key.level": 0.2, "fx.acid.mix": 0.5}
    assert {(w["from"], w["to"]) for w in landing.wires} == {("delay.2", "acid.image")}


def test_whose_param_is_read_off_its_id():
    r = Registry()
    declare_nodes(r, "delay", ["delay.1", "delay.12"])
    declare_keys(r, ["delay.1", "acid", "hands.2.layer"])
    for pid in ("delay.1.every", "delay.12.hz", "delay.1.key.level"):
        assert pid in r and is_node_param(pid)
    assert node_owner("delay.1.every") == node_owner("delay.1.key.level") == "delay.1"
    assert node_owner("delay.12.hz") == "delay.12" and node_owner("acid.key.soft") == "acid"
    assert node_owner("hands.2.layer.key.ramp") == "hands.2.layer"
    assert node_owner("fx.acid.mix") is None and node_owner("delay.every") is None
    # a per-node param is the patch's whatever its node
    assert part_of_id("acid.key.level") == part_of_id("delay.1.every") == "patch"
