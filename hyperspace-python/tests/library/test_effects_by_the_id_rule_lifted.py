"""Every effect node is `<file>.<n>` from 1, its params `<node id>.<key>`
with no `fx.`, its slots past the first `<node id>.slot.<k>`: the tool lifts
every stored surface that names one (a loadable patch, a patch, a machine's
`bindings.json`, a device's send in `config.toml` and the shared device
list), and the app reads only the lifted form, refusing the older one in
words."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

import pytest

from hyperspace import graph as G
from hyperspace import patches, routing, schema, view
from hyperspace.fx import FxState
from hyperspace.params import is_node_param
from hyperspace.routing import Binding
from tools.migration import bindings as B
from tools.migration import fragments, idrule, machine
from tools.migration import graphmigrate as M


def _fifteen():
    return {"schema": "hyperspace.loadable/15", "name": "t",
            "values": {"fx.acid.mix": 0.5, "fx.acid.2.twist": 1.5, "acid.key.soft": 0.2,
                       "acid.slot.2.key.level": 0.3, "fx.face_map": 1, "view.speed": 0.4},
            "routes": [{"source": "lfo:1", "target": "fx.wobble.amount", "op": "push"}],
            "desk": [{"source": "cc:0:48", "target": "fx.acid.2.speed", "op": "abs"}],
            "macros": {"macro.1": {"subs": [{"base": "fx.acid.mix", "from": 0.0, "to": 1.0}]}},
            "layout": {"render:acid": [1, 2], "render:acid.2": [3, 4], "rin:wobble/image": [0, 0]},
            "groups": [{"id": "group.1", "name": "g", "open": False,
                        "nodes": ["render:acid", "render:wobble"]}],
            "graph": {"frame": "wired",
                      "nodes": [{"kind": "effect", "file": "acid", "slots": 2},
                                {"kind": "effect", "file": "acid", "instance": 2},
                                {"kind": "delay", "instance": 1}],
                      "wires": [{"from": "shape", "to": "scene.geometry"},
                                {"from": "scene", "to": "acid.image"},
                                {"from": "acid", "to": "wobble.image"},
                                {"from": "line", "to": "wobble.amount", "depth": 0.5},
                                {"from": "wobble", "to": "acid.2.image"},
                                {"from": "acid.2", "to": "output.all.image"},
                                {"from": "scene", "to": "acid.slot.2.image"},
                                {"from": "acid.slot.2", "to": "output.2.image"}],
                      "keys": ["acid", "acid.slot.2"]}}


def test_a_fifteen_names_every_effect_node_its_params_and_its_slots_by_the_rule():
    out = M.forward(_fifteen(), {}).doc
    assert out["schema"] == schema.SAVE_SCHEMA == "hyperspace.loadable/25"
    sec = out["graph"]
    # an entry names no node; hands 1, every old frame's, is given its own
    # and the scene its camera (`cameraids`)
    assert sec["nodes"] == [{"kind": "hands"}, *_fifteen()["graph"]["nodes"], {"kind": "camera"}]
    assert [(w["from"], w["to"]) for w in sec["wires"]] == [
        ("camera.1", "scene.camera"), ("shape.1", "scene.geometry"), ("scene", "acid.1.slot.1.image"), ("acid.1.slot.1", "wobble.1.slot.1.image"),
        ("line.1.slot.1", "wobble.1.amount"), ("wobble.1.slot.1", "acid.2.slot.1.image"),
        ("acid.2.slot.1", "output.all.image"), ("scene", "acid.1.slot.2.image"),
        ("acid.1.slot.2", "output.2.image")]
    assert sec["wires"][4]["depth"] == 0.5
    assert sec["keys"] == ["acid.1.slot.1", "acid.1.slot.2"]
    assert out["values"] == {"acid.1.mix": 0.5, "acid.2.twist": 1.5, "acid.1.slot.1.key.soft": 0.2,
                             "acid.1.slot.2.key.level": 0.3, "shape.1.face_map": 1,
                             "shape.1.speed": 0.4}
    assert out["routes"][0]["target"] == "wobble.1.amount"
    assert out["desk"][0]["target"] == "acid.2.speed"
    assert out["macros"]["macro.1"]["subs"][0]["base"] == "acid.1.mix"
    assert out["layout"] == {"render:acid.1": [1, 2], "render:acid.2": [3, 4],
                             "rin:wobble.1.slot.1/image": [0, 0]}
    assert out["groups"][0]["nodes"] == ["render:acid.1", "render:wobble.1"]
    spec = G.read_graph(sec, effects=set(FxState().files))
    assert spec.notes == ()
    assert [s.name for s in spec.slots] == ["acid.1.slot.1", "acid.1.slot.2", "acid.2.slot.1"]
    assert spec.effect_names() == {"acid.1", "acid.2", "wobble.1", "line.1"}
    # a fixed point: a current file comes back as it is, and the step is idempotent
    assert M.forward(out, {}).doc == out
    assert idrule.loadable(out) is out


def test_the_app_reads_no_fifteen_and_no_bare_effect_or_fx_id():
    assert "tools/migrate_library.py" in schema.refusal({"schema": "hyperspace.loadable/15"},
                                                        where="t")
    with pytest.raises(ValueError, match="run tools/migrate_library.py"):
        patches.forward({"schema": "hyperspace.patch/6", "name": "p"})
    spec = G.read_graph({"frame": "wired", "wires": [{"from": "scene", "to": "acid.image"},
                                                     {"from": "acid", "to": "output.all.image"}]})
    assert any("no node 'acid'" in n for n in spec.notes), spec.notes
    assert any("no input 'acid.image'" in n for n in spec.notes), spec.notes
    for old in ("fx.acid.mix", "fx.acid.2.mix", "acid.key.level", "acid.slot.2.key.level"):
        assert view.before_id_rule(old), old
        assert view.node_owner(old) in (None, "acid", "acid.slot.2")
    for new in ("acid.1.mix", "acid.2.mix", "acid.1.key.level", "shape.1.face_map", "band.1.f",
                "hands.2.alpha", "lfo.1.rate", "output.1.fit"):
        assert not view.before_id_rule(new), new


def test_whose_param_an_effects_is_is_read_off_its_id():
    assert view.node_owner("acid.1.mix") == "acid.1" and is_node_param("acid.1.mix")
    assert view.node_owner("acid.12.twist") == "acid.12"
    assert view.node_owner("acid.1.slot.1.key.level") == "acid.1.slot.1"
    assert view.node_owner("acid.1.slot.2.key.level") == "acid.1.slot.2"
    for other in ("band.1.f", "lfo.1.rate", "hands.smooth", "seq.1.1", "fx.face_map",
                  "teapot.1.mix"):
        assert view.node_owner(other) is None, other


def test_a_patch_six_lifts_its_effects_and_spawns_beside_a_hosts_acid():
    doc = {"schema": "hyperspace.patch/6", "name": "p",
           "nodes": [{"kind": "effect", "file": "acid"}, {"kind": "effect", "file": "wobble"}],
           "wires": [{"from": "acid", "to": "wobble.image"}],
           "keys": ["acid"],
           "values": {"fx.acid.mix": 0.5, "acid.key.level": 0.2, "fx.wobble.amount": 0.1},
           "routes": [{"source": "lfo:1", "target": "fx.acid.speed", "op": "push"}],
           "lfos": [1],
           "ports": [{"id": "in", "type": "image", "to": "acid.image", "was": "scene"},
                     {"id": "out", "type": "image", "from": "wobble",
                      "was": "output.all.image"}],
           "layout": {"render:acid": [0, 0]}}
    out = fragments.forward(doc)
    assert out["schema"] == patches.SCHEMA == "hyperspace.patch/16"
    assert out["wires"] == [{"from": "acid.1.slot.1", "to": "wobble.1.slot.1.image"}]
    assert out["keys"] == ["acid.1.slot.1"]
    assert out["values"] == {"acid.1.mix": 0.5, "acid.1.slot.1.key.level": 0.2,
                             "wobble.1.amount": 0.1}
    assert out["routes"][0]["target"] == "acid.1.speed"
    assert [p.get("to") or p.get("from") for p in out["ports"]] == ["acid.1.slot.1.image", "wobble.1.slot.1"]
    assert out["layout"] == {"render:acid.1": [0, 0]}
    assert patches.check(out) == []
    assert fragments.forward(out) == out
    landing = patches.spawn(out, patches.Host(names=frozenset({"acid.1"})))
    assert landing.refusal is None
    assert landing.values == {"acid.2.mix": 0.5, "acid.2.slot.1.key.level": 0.2,
                              "wobble.1.amount": 0.1}
    assert {(w["from"], w["to"]) for w in landing.wires} == {("acid.2.slot.1", "wobble.1.slot.1.image")}


def test_a_bindings_five_moves_its_effect_ids_and_nothing_else():
    five = {"schema": "hyperspace.bindings/5", "profile": "apc40",
            "units": {"fx.depth": "taper"},
            "bindings": [{"source": "key:F9", "target": "fx.acid.on", "op": "toggle"},
                         {"source": "param:fx.acid.2.mix", "target": "bridge:4", "op": "send"},
                         {"source": "key:F10", "target": "tempo.tap", "op": "fire"}]}
    assert "tools/migrate_library.py" in routing.refusal(five)
    out, notes = B.migrate(five)
    assert out["schema"] == routing.SCHEMA == "hyperspace.bindings/15"
    assert [(r["source"], r["target"]) for r in out["bindings"]] == [
        ("key:F9", "acid.1.on"), ("param:acid.2.mix", "bridge:4"), ("key:F10", "tempo.tap")]
    assert out["units"] == {"fx.depth": "taper"}
    assert len(notes) == 2 and routing.refusal(out) is None and not B.owed(out)
    # a send still naming an effect's old id is refused in words
    old = Binding("param:fx.acid.mix", "bridge:3", routing.SINK_OP)
    assert "tools/migrate_library.py" in routing.sink_refusal(old)
    assert routing.sink_refusal(Binding("param:acid.1.mix", "bridge:3", routing.SINK_OP)) is None


def test_the_factory_bindings_are_current():
    data = json.loads((Path(routing.__file__).parent / "bindings.default.json").read_text())
    assert data["schema"] == routing.SCHEMA and routing.refusal(data) is None
    assert not [r for r in data["bindings"] if view.before_id_rule(r["target"])
                or view.before_id_rule(str(r["source"]).partition(":")[2])]


def test_a_devices_send_names_an_effects_param_by_the_rule():
    text = ('[[devices]]\nkind = "bridge"\nrole = "bridge"\n'
            'send = ["param:fx.acid.mix", "param:fx.acid.2.speed", "param:view.bright"]\n')
    new, notes = machine.config_text(text)
    assert tomllib.loads(new)["devices"][0]["send"] == [
        "param:acid.1.mix", "param:acid.2.speed", "param:shape.1.bright"]
    assert len(notes) == 3 and machine.config_text(new) == (new, [])
    doc = {"schema": "devices/1",
           "devices": [{"kind": "bridge", "role": "b", "send": ["param:fx.warp.amount"]}]}
    got = machine.devices_doc(doc)
    assert got is not None and got["devices"][0]["send"] == ["param:warp.1.amount"]
    assert machine.devices_doc(got) is None


def test_an_effect_nodes_values_live_in_the_view_store():
    from types import SimpleNamespace as NS

    from hyperspace.analysis import Analyser
    from hyperspace.analyzer import Analyzer
    from hyperspace.control import Control
    from hyperspace.fx import declare
    from hyperspace.params import build_registry
    from hyperspace.view import EffectState, ViewState

    v, fx = ViewState(), FxState()
    chain = Analyzer(Analyser())
    reg = build_registry(v, Control(chain), NS(chain=chain), None, fx=fx)
    declare(reg, fx, fx.hold({"acid.1", "acid.2"}))
    assert isinstance(v.nodes["acid.1"], EffectState) and fx.values["acid.1"] is v.nodes["acid.1"]
    reg["acid.2.twist"].set(1.25)
    assert v.nodes["acid.2"]["twist"] == 1.25 and fx.values["acid.1"]["twist"] != 1.25
    assert reg["acid.2.mix"].label == "Acid 2 mix" and reg["acid.1.mix"].label == "Acid 1 mix"
    # a node the graph lets go leaves the store with its params
    declare(reg, fx, fx.hold({"acid.1"}))
    assert "acid.2" not in v.nodes and "acid.2.mix" not in reg and "acid.1.mix" in reg


def test_a_patch_inlet_fed_by_a_numbered_effect_wires_as_saved_after_the_lift(tmp_path):
    """An inlet's `was` names the node that fed it, an outlet's the port it
    fed: both keep a numbered effect's id through the lift, and wire as saved
    reconnects the inlet to the host's `acid.2`."""
    from types import SimpleNamespace as NS

    from support.graph_edit import free_rig

    six = {"schema": "hyperspace.patch/6", "name": "p",
           "nodes": [{"kind": "effect", "file": "wobble"}], "wires": [],
           "ports": [{"id": "in", "type": "image", "to": "wobble.image", "was": "acid.2"},
                     {"id": "out", "type": "image", "from": "wobble", "was": "acid.2.image"},
                     {"id": "in2", "type": "image", "to": "wobble.aux", "was": "acid"}]}
    ports = fragments.forward(six)["ports"]
    assert [(p.get("to") or p.get("from"), p["was"]) for p in ports] == [
        ("wobble.1.slot.1.image", "acid.2.slot.1"), ("wobble.1.slot.1", "acid.2.slot.1.image"), ("wobble.1.slot.1.aux", "acid.1.slot.1")]
    rig, e, _ = free_rig(tmp_path, ("scene", "acid.2.slot.1.image"), ("acid.2.slot.1", "output.all.image"),
                         nodes=[{"kind": "effect", "file": "acid", "instance": 2},
                                {"kind": "effect", "file": "wobble"}])
    e.loaded_patch = NS(groups=[{"id": "group.1", "name": "p", "nodes": ["render:wobble.1"],
                                 "ports": ports[:1]}], layout={})
    assert e.wire_as_saved("group.1") is None
    assert ("acid.2.slot.1", "wobble.1.slot.1.image") in {(w.src, w.dst)
                                            for w in rig.loaded_patch.graph.spec.wires}
