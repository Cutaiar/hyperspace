"""An analyzer node in a patch: lifted with its params and the rows on its
lanes, checked, and spawned as an ordinary member — under a fresh id where the
host holds one of its id, its params and lanes renamed with it, and no
device landing."""

from __future__ import annotations

from hyperspace import graph as G
from hyperspace import patches
from hyperspace.patches import Host, spawn
from hyperspace.routing import Binding, Bindings

BASS = {"kind": "analyzer", "id": "bass", "source": "in", "taps": [[13, 1.0], [14, 1.0]]}


def _host():
    spec = G.read_graph({"frame": "wired", "nodes": [BASS],
                         "wires": [{"from": "shape.1", "to": "scene.geometry"},
                                   {"from": "scene", "to": "output.all.image"}]})
    table = Bindings([Binding("lane@bass:0", "shape.1.bright", "push", 0.5),
                      Binding("lane@analyzer:1", "band.bass.0.atk", "push", 0.2),
                      Binding("lfo:0", "shape.1.speed", "push", 0.3)])
    values = {"band.bass.gain": 2.0, "band.bass.layout": "{}", "band.bass.0.atk": 0.05,
              "shape.1.bright": 0.4}
    return spec, table, values


def test_a_lift_carries_the_node_its_params_and_the_rows_on_its_lanes():
    spec, table, values = _host()
    doc, refused = patches.lift(spec, table, values, {"analyzer:bass": [40, 20]},
                                ["analyzer:bass"])
    assert refused == []
    assert doc["nodes"] == [BASS]
    assert doc["values"] == {"band.bass.0.atk": 0.05, "band.bass.gain": 2.0,
                             "band.bass.layout": "{}"}
    rows = {(r["source"], r["target"]) for r in doc["routes"]}
    assert rows == {("lane@bass:0", "shape.1.bright"), ("lane@analyzer:1", "band.bass.0.atk")}
    assert doc["layout"] == {"analyzer:bass": [0, 0]}
    assert "devices" not in doc
    assert patches.check({**doc, "name": "low end"}) == []
    p = patches.read({**doc, "name": "low end"})
    # its lane onto a host param is an outlet, a host's band onto it a control row
    assert [x["from"] for x in p.host_ports] == ["lane@bass:0"]
    assert [r["source"] for r in p.control_rows] == ["lane@analyzer:1"]


def test_a_node_the_section_lacks_is_refused_in_words():
    spec, table, values = _host()
    _doc, refused = patches.lift(spec, table, values, {}, ["analyzer:kick"])
    assert refused == ["analyzer:kick: no such node; left out"]


def test_a_spawn_lands_it_as_a_member_under_a_free_id():
    spec, table, values = _host()
    doc, _ = patches.lift(spec, table, values, {"analyzer:bass": [0, 0]}, ["analyzer:bass"])
    doc["name"] = "low end"
    alone = spawn(doc, Host())
    assert alone.nodes == (BASS,) and alone.renames == {} and alone.devices == ()
    assert alone.group["nodes"] == ["analyzer:bass"]
    landing = spawn(doc, Host.of(spec, table), at=(100.0, 50.0))
    assert landing.nodes == ({**BASS, "id": "bass2"},)
    assert landing.renames == {"analyzer:bass": "analyzer:bass2"}
    assert set(landing.values) == {"band.bass2.gain", "band.bass2.layout", "band.bass2.0.atk"}
    assert {(r["source"], r["target"]) for r in landing.routes} == {
        ("lane@bass2:0", "shape.1.bright"), ("lane@analyzer:1", "band.bass2.0.atk")}
    assert landing.layout == {"analyzer:bass2": [100, 50]}
    assert landing.group["nodes"] == ["analyzer:bass2"]
    assert "lane@bass2" not in landing.wants          # its own lane is no want
    assert patches.check({**doc, "nodes": [BASS, BASS]}) == ["an analyzer node named twice"]


KIT = ({"role": "scarlett", "kind": "audio-in", "device": "Scarlett 18i20"},
       {"role": "scar-1", "kind": "analyzer", "source": "scarlett", "taps": [[1, 1.0]]})


def test_a_patch_of_nodes_and_old_device_members_lands_only_the_devices_as_devices():
    """Analyzer nodes are ordinary members; analyzer and audio-in device
    members still land in the environment's list, once by role."""
    spec, table, values = _host()
    doc, _ = patches.lift(spec, table, values, {}, ["analyzer:bass"])
    doc = {**doc, "name": "stems", patches.DEVICES: [dict(e) for e in KIT]}
    assert patches.check(doc) == []
    landing = spawn(doc, Host())
    assert landing.nodes == (BASS,)
    assert landing.devices == KIT
    assert landing.group["nodes"] == ["analyzer:bass"]
    assert landing.group["devices"] == ["scarlett", "scar-1"]
    plan = patches.device_plan(landing.devices, [])
    assert [e["role"] for e in plan.add] == ["scarlett", "scar-1"]
    assert patches.device_plan(landing.devices, KIT).same == ("scarlett", "scar-1")
