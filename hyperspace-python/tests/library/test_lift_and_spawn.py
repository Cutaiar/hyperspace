"""Lifting a selection into a patch and spawning it into a host."""

import json
from pathlib import Path

import pytest
from support.black_is_clear import _section
from support.graph_wires import _edit_rig
from support.patches import example, parts

from hyperspace import fx, graphview, headless, params, patches
from hyperspace import graph as G
from hyperspace.fx import FxState
from hyperspace.params import DEPTH_TAPER, DEPTH_UNIT, UNITS_KEY, Kind, Param
from hyperspace.patches import Host, read, spawn
from hyperspace.routing import Binding, Bindings
from tools.migration import fragments

ROOT = Path(__file__).resolve().parents[2]
# a patch from before the tapers: no `units` marker
OLD_PATCH = ROOT / "tests" / "fixtures" / "patches" / "acid-wash-1.json"


def test_lift_renames_to_the_lowest_ids_and_records_each_crossing_as_a_port():
    # acid.2 and acid.4 -> acid, acid.2; mod.3 -> mod.1; lfo.5 -> lfo.1; env.7 -> env.6;
    # macro.2 stays; every reference rewritten; the layout's top-left at (0, 0)
    sec = {"frame": "wired", "nodes": [{"kind": "hands", "laid": "over"},
                                       {"kind": "effect", "file": "acid", "instance": 2},
                                       {"kind": "effect", "file": "acid", "instance": 4}],
           "wires": [{"from": "scene", "to": "acid.2.image"},
                     {"from": "acid.2", "to": "acid.4.image"},
                     {"from": "acid.4", "to": "output.all.image"},
                     {"from": "shape.1", "to": "scene.geometry"}]}
    doc = {"graph": sec,
           "values": {"acid.2.bend": 0.1, "acid.4.bend": 0.2, "acid.1.bend": 9.0,
                      "lfo.5.rate": 2.0, "env.7.attack": 0.3, "macro.2": 0.5,
                      "shape.1.bright": 1.0},
           "routes": [{"source": "mod:3", "target": "acid.4.twist", "op": "push"},
                      {"source": "lfo:4", "target": "acid.2.twist", "op": "push"},
                      {"source": "env:6", "target": "shape.1.bright", "op": "push"},
                      {"source": "hand:left.y", "target": "acid.4.bend", "op": "push"}],
           "desk": [{"source": "cc:0:48", "target": "macro.2", "op": "abs"}],
           "modifiers": [{"id": "mod.3", "kind": "smooth", "in": ["lfo:4"]}],
           "macros": {"macro.2": {"label": "wash", "subs": [
               {"base": "acid.2.reach", "from": 1, "to": 9},
               {"depth": {"source": "lfo:4", "target": "acid.2.twist"}, "from": 0,
                "to": 1}]}},
           "layout": {"render:acid.2": [300, 120], "render:acid.4": [560, 140],
                      "mod.3": [300, 400], "lfo.5": [100, 400], "macro.2": [120, 90]}}
    got, refused = patches.lift(*parts(doc), ["render:acid.4", "render:acid.2", "mod.3",
                                              "lfo.5", "env.7", "macro.2"])
    assert refused == []
    assert got["nodes"] == [{"kind": "effect", "file": "acid"},
                            {"kind": "effect", "file": "acid", "instance": 2}]
    assert got["wires"] == [{"from": "acid.1", "to": "acid.2.image"}]
    assert got["values"] == {"env.6.attack": 0.3, "acid.2.bend": 0.2, "acid.1.bend": 0.1,
                             "lfo.1.rate": 2.0, "macro.2": 0.5}
    assert got["routes"] == [
        {"source": "mod:1", "target": "acid.2.twist", "op": "push"},
        {"source": "lfo:0", "target": "acid.1.twist", "op": "push"},
        {"source": "env:5", "target": "shape.1.bright", "op": "push"},
        {"source": "hand:left.y", "target": "acid.2.bend", "op": "push"}]
    assert got["desk"] == [{"source": "cc:0:48", "target": "macro.2", "op": "abs"}]
    assert got["modifiers"][0]["id"] == "mod.1" and got["modifiers"][0]["in"] == ["lfo:0"]
    assert got["macros"] == {"macro.2": {"label": "wash", "subs": [
        {"base": "acid.1.reach", "from": 1.0, "to": 9.0},
        {"depth": {"source": "lfo:0", "target": "acid.1.twist"}, "from": 0.0, "to": 1.0}]}}
    assert got["lfos"] == [1] and got["envs"] == [6]
    assert got["layout"] == {"render:acid.1": [200, 30], "render:acid.2": [460, 50],
                             "mod.1": [200, 310], "lfo.1": [0, 310], "macro.2": [20, 0]}
    assert patches.check({**got, "name": "x"}) == []


def test_a_lifted_node_takes_its_own_knobs_and_no_shared_ones(tmp_path):
    # over the whole registry: where `patches._param_rows` gives a frame kind's param an
    # owner it is the node the canvas puts it on (`graphview.OWNERS`); no frame kind owns a
    # shared meta group's, and none owns one by a table: the shape's, the faces pattern's
    # and an instancing node's are read off their ids
    app = headless.make_app(tmp_path)
    frame_kinds = ("scene", "shape.1", "pattern.1", "instances.1")
    mem = patches._Members(frame_kinds)
    owned = 0
    for p in app.reg:
        pid = p.id
        who = patches._owner(pid, mem.param_rows, ())
        if who is None:
            continue
        owned += 1
        assert p.group in params.PATCH_GROUPS, pid
        rule = graphview.OWNERS.get(p.group)
        got = rule(pid, None) if callable(rule) else rule
        assert got == who, pid
    assert owned == 0
    assert mem.owns("pattern.1.mode") and mem.owns("pattern.1.mod.3")
    assert mem.owns("instances.1.count") and mem.owns("shape.1.scale")
    assert not patches._Members(("shape.1",)).owns("instances.1.count")
    # the dream is an effect: it owns its `fx.dream.*`, no other part's; the trail's parts
    # own their own
    only_dream = patches._Members(("dream.1",))
    for pid in ("dream.1.on", "dream.1.mix", "dream.1.k", "dream.1.layer"):
        assert only_dream.owns(pid), pid
    assert not only_dream.owns("trail.1.level") and not only_dream.owns("delay.1.depth")
    trail, delay = patches._Members(("trail.1",)), patches._Members(("delay.1",))
    assert trail.owns("trail.1.level") and not trail.owns("dream.1.mix")
    assert delay.owns("delay.1.depth") and not delay.owns("trail.1.level")


def _two(*extra: dict, nodes=({"kind": "scene", "instance": 2},)) -> dict:
    """One tesseract, seen by two scenes, each into its own output."""
    return {"frame": "wired", "nodes": list(nodes), "wires": [
        {"from": "shape.1", "to": "scene.geometry"}, {"from": "shape.1", "to": "scene.2.geometry"},
        {"from": "scene", "to": "output.1.image"}, {"from": "scene.2", "to": "output.2.image"},
        *extra]}


def _slot_patch() -> dict:
    return {"schema": patches.SCHEMA, "name": "f",
            "nodes": [{"kind": "effect", "file": "acid", "slots": 2}],
            "wires": [{"from": "acid.1", "to": "acid.1.slot.2.image"}], "keys": ["acid.1.slot.2"],
            "values": {"acid.1.slot.2.key.level": 0.7}}


def _keyed_composite() -> dict:
    doc = _section(["composite.2"], (("scene", "composite.2.under"),
                                     ("composite.2", "output.all.image")),
                   [{"kind": "composite", "instance": 2}])
    values = {"composite.2.key.level": 0.25, "composite.2.key.keep": False, "shape.1.bright": 1}
    got, refused = patches.lift(G.read_graph(doc), Bindings([]), values, {},
                                ["render:composite.2"])
    assert refused == [] and got["keys"] == ["composite.1"]
    assert got["values"] == {"composite.1.key.keep": False, "composite.1.key.level": 0.25}
    assert read(got).keys == ("composite.1",)
    plain, _ = patches.lift(G.read_graph(_section(None, (("scene", "composite.2.under"),),
                                                  [{"kind": "composite", "instance": 2}])),
                            Bindings([]), {}, {}, ["render:composite.2"])
    assert "keys" not in plain and read(plain).keys == ()
    return got


def _numbered_scene() -> dict:
    graph = _two({"from": "camera.2", "to": "scene.2.camera"},
                 nodes=({"kind": "scene", "instance": 2}, {"kind": "camera", "instance": 2}))
    loaded = {"graph": graph, "values": {"camera.2.yaw": 0.5}, "routes": [
        {"source": "lfo.1", "target": "camera.2.yaw", "op": "add", "depth": 0.2}]}
    doc, refused = patches.lift(*parts(loaded), ["render:scene.2", "render:camera.2"])
    assert refused == [] and patches.check(doc) == []
    # (a lifted id-rule node is numbered from 1, as any: its camera is `camera.1`)
    assert [patches.entry_name(e) for e in doc["nodes"]] == ["camera.1", "scene.2"]
    assert doc["values"] == {"camera.1.yaw": 0.5}
    return doc


def _slots_round_trip() -> None:
    # "slots" is written only above one and read back the same; an effect landing as
    # `acid.3` lands `acid.slot.2` as `acid.3.slot.2`
    sec = {"frame": "wired", "nodes": [{"kind": "hands", "laid": "over"},
                                       {"kind": "effect", "file": "acid", "slots": 2}],
           "wires": [{"from": "scene", "to": "acid.1.slot.2.image"},
                     {"from": "acid.1.slot.2", "to": "output.all.image"}]}
    spec = G.read_graph(sec)
    assert spec.to_json() == sec and G.read_graph(spec.to_json()) == spec
    assert patches._family("acid.2.slot.3") == ("acid", 2, ".slot.3")
    assert patches._node_of("acid.1.slot.2") == "acid.1"
    rn = patches._Renamer(patches._Members(("acid.1",)))
    rn.render[("acid", 1)] = 3
    assert rn.src("acid.1.slot.2") == "acid.3.slot.2"
    assert rn.dst("acid.1.slot.2.image") == "acid.3.slot.2.image"
    # a key on a member effect's slot is read with its effect
    assert patches.read(_slot_patch()).keys == ("acid.1.slot.2",)


def _second_dream_selects() -> None:
    # any number of dreams: `dream.2` is selected like any effect, nothing said
    spec = G.read_graph({"frame": "wired",
                         "nodes": [{"kind": "effect", "file": "dream", "instance": 2}]})
    mem, said = patches.select(spec, Bindings([]), ["render:dream.2"])
    assert mem.render == ("dream.2",) and said == []


def _small(*nodes: dict, **more) -> dict:
    return {"schema": patches.SCHEMA, "name": "p", "nodes": list(nodes), **more}


# (the patch, the host's nodes, what the landing renames and holds there; then what it
#  renames and holds where the host has none)
@pytest.mark.parametrize("make, host, there, alone, also", [
    (lambda: _small({"kind": "effect", "file": "warp"}, values={"warp.1.amount": 0.3}),
     {"warp"}, {"renames": {"warp.1": "warp.2"}, "values": {"warp.2.amount": 0.3}},
     {"renames": {}, "values": {"warp.1.amount": 0.3}}, None),
    (lambda: _small({"kind": "composite"}, values={"composite.1.under_alpha": 0.3}),
     {"composite.1"}, {"renames": {"composite.1": "composite.2"},
                     "values": {"composite.2.under_alpha": 0.3}},
     {"renames": {}, "values": {"composite.1.under_alpha": 0.3}}, None),
    (_keyed_composite, {"composite.1", "scene"},
     {"renames": {"composite.1": "composite.2"}, "keys": ("composite.2",),
      "values": {"composite.2.key.keep": False, "composite.2.key.level": 0.25}},
     {"renames": {}, "keys": ("composite.1",),
      "values": {"composite.1.key.keep": False, "composite.1.key.level": 0.25}}, None),
    (_slot_patch, {"acid"},
     {"renames": {"acid.1": "acid.2"}, "keys": ("acid.2.slot.2",),
      "values": {"acid.2.slot.2.key.level": 0.7},
      "wires": ({"from": "acid.2", "to": "acid.2.slot.2.image"},)},
     {"renames": {}, "keys": ("acid.1.slot.2",), "values": {"acid.1.slot.2.key.level": 0.7},
      "wires": ({"from": "acid.1", "to": "acid.1.slot.2.image"},)}, _slots_round_trip),
    # a hands node is numbered as any node: the host's next where it has one
    (lambda: _small({"kind": "hands"}, values={"hands.1.alpha": 0.5}),
     {"hands.1"}, {"renames": {"hands.1": "hands.2"}, "values": {"hands.2.alpha": 0.5}},
     {"renames": {}, "values": {"hands.1.alpha": 0.5}}, None),
    (lambda: _small({"kind": "effect", "file": "dream", "instance": 2}),
     {"dream", "dream.2"}, {"renames": {"dream.2": "dream.3"}},
     {"renames": {"dream.2": "dream.1"}}, _second_dream_selects),
    (lambda: _small({"kind": "delay"}, values={"delay.1.depth": 0.5}),
     {"delay.1"}, {"renames": {"delay.1": "delay.2"}, "values": {"delay.2.depth": 0.5}},
     {"renames": {}, "values": {"delay.1.depth": 0.5}}, None),
    (_numbered_scene, {"scene", "scene.2", "camera.1"},
     {"renames": {"scene.2": "scene.3", "camera.1": "camera.2"}, "values": {"camera.2.yaw": 0.5}},
     {"renames": {}, "values": {"camera.1.yaw": 0.5}}, None),
    (lambda: _small({"kind": "scene"}), {"scene"}, {"renames": {"scene": "scene.2"}},
     {"renames": {}}, None),
])
def test_a_spawn_renames_its_nodes_by_the_hosts_rules(make, host, there, alone, also):
    assert "composite.1" not in patches.ONE_PER_FRAME and "scene" not in patches.ONE_PER_FRAME
    if also:
        also()
    doc = make()
    assert patches.check(doc) == []
    for names, want in ((host, there), (set(), alone)):
        landing = spawn(doc, Host(names=frozenset(names)))
        assert landing.taken == () and landing.refusal is None
        assert landing.renames == want["renames"]
        for field in ("values", "keys", "wires"):
            if field in want:
                assert getattr(landing, field) == want[field], field
        # the group says the landed nodes by their new names
        landed = {patches.entry_name(e) for e in landing.nodes}
        assert landed == {want["renames"].get(n, n)
                          for n in (patches.entry_name(e) for e in doc["nodes"])}
        assert {f"render:{n}" for n in landed} == set(landing.group["nodes"])


def test_a_spawn_renames_the_modulation_and_says_what_will_not_fit():
    # mod.1 -> one past the host's highest modifier; lfo.1 -> the bank's next id; an
    # envelope 6 or more; a macro the host uses moves to the lowest free one; every
    # reference follows
    doc = example()
    doc["lfos"], doc["envs"] = [1], [6]
    doc["routes"] += [{"source": "lfo:0", "target": "acid.1.twist", "op": "push"},
                      {"source": "env:5", "target": "wobble.1.freq", "op": "push"}]
    doc["macros"] = {"macro.2": {"subs": [{"base": "acid.1.reach", "from": 0, "to": 1}]}}
    doc["desk"].append({"source": "cc:0:49", "target": "macro.2", "op": "abs"})
    doc["layout"]["lfo.1"] = [0, 300]
    assert patches.check(doc) == []
    host = Host(names=frozenset({"acid", "acid.2", "scene"}), modifiers=("mod.2", "mod.6"),
                next_voice={"lfo": 6, "env": 3}, room={"lfo": 4, "env": 9},
                macros=frozenset({"macro.1", "macro.2"}))
    landing = spawn(doc, host, at=(100, 50))
    assert landing.renames == {"acid.1": "acid.3", "mod.1": "mod.7", "lfo.1": "lfo.6",
                               "macro.2": "macro.3"}
    assert landing.lfos == (6,) and landing.envs == (6,)
    assert {r["source"] for r in landing.routes} == {"mod:7", "lane:0", "lfo:5", "env:5"}
    assert {"acid.3.twist", "acid.3.speed"} <= {r["target"] for r in landing.routes}
    assert landing.macros == {"macro.3": {"subs": [
        {"base": "acid.3.reach", "from": 0, "to": 1}]}}
    assert {"source": "cc:0:49", "target": "macro.3", "op": "abs"} in landing.desk
    assert landing.modifiers[0]["id"] == "mod.7"
    assert landing.layout == {"render:acid.3": [100, 50], "render:wobble.1": [360, 50],
                              "render:delay.1": [620, 50], "mod.7": [100, 250],
                              "lfo.6": [100, 350]}
    assert landing.group["nodes"] == ["render:acid.3", "render:delay.1", "render:wobble.1",
                                      "mod.7", "lfo.6", "env.6", "macro.3"]
    assert landing.ports[0] == {"id": "in", "type": "image", "to": "acid.3.image",
                                "was": "scene"}

    # a macro with no free number is a note and the rest spawns
    doc = example()
    doc["macros"] = {"macro.2": {"label": "wash",
                                 "subs": [{"base": "acid.1.reach", "from": 0, "to": 1}]}}
    doc["values"]["macro.2"] = 0.25
    doc["desk"].append({"source": "cc:0:49", "target": "macro.2", "op": "abs"})
    host = Host(macros=frozenset(f"macro.{n}" for n in range(1, 9)))
    landing = spawn(doc, host)
    assert landing.notes == ("macro.2: no free macro — its subscribers not spawned",)
    assert landing.macros == {} and "macro.2" not in landing.values
    assert [r["target"] for r in landing.desk] == ["acid.1.speed"]
    assert "macro.2" not in landing.group["nodes"]
    assert [entry["kind"] for entry in landing.nodes] == ["effect", "delay", "effect"]
    assert len(landing.routes) == 2 and landing.modifiers

    # a full bank: the LFO does not spawn; its route, its depth subscriber and its base stay
    # out, the modifier's input on its lane is left empty and said, never `lfo:0`, which
    # would read the host's LFO 1
    landing = spawn(_with_an_lfo(), Host(next_voice={"lfo": 17}, room={"lfo": 0}))
    assert landing.notes == (
        "lfo.1: the lfo bank is full — not spawned, nor its routes",
        "mod.2: its input 2 read lfo.1, which did not spawn — left empty")
    assert landing.lfos == () and "lfo.1.rate" not in landing.values
    _no_lane(landing)
    assert landing.modifiers[1]["in"] == ["mod:1", None]
    assert landing.macros == {"macro.3": {"subs": [
        {"base": "acid.1.reach", "from": 0, "to": 1}]}}
    assert "lfo.1" not in landing.group["nodes"]

    # a bank whose next id is past `modbank.MAX_ID` has no room, however few voices it holds
    landing = spawn(_with_an_lfo(), Host(next_voice={"lfo": 65}, room={"lfo": 3}))
    assert landing.notes[0] == ("lfo.1: lfo ids are used up (64 is the highest) — not "
                                "spawned, nor its routes")
    _no_lane(landing)

    class Full:
        MAX = 16

        def next_id(self):
            return 65

        def __len__(self):
            return 2
    host = Host.of(None, Bindings(), banks={"lfo": Full()})
    assert host.room["lfo"] == 0 and host.next_voice["lfo"] == 65


def _with_an_lfo() -> dict:
    """The example with an LFO read everywhere a lane can be: a route, the second input of
    a modifier, a macro's depth subscriber, a base on its rate."""
    doc = example()
    doc["lfos"] = [1]
    doc["values"]["lfo.1.rate"] = 2.0
    doc["routes"].append({"source": "lfo:0", "target": "acid.1.twist", "op": "push"})
    doc["modifiers"].append({"id": "mod.2", "kind": "combine", "in": ["mod:1", "lfo:0"]})
    doc["macros"] = {"macro.3": {"subs": [
        {"depth": {"source": "lfo:0", "target": "acid.1.twist"}, "from": 0, "to": 1},
        {"base": "lfo.1.rate", "from": 0, "to": 4},
        {"base": "acid.1.reach", "from": 0, "to": 1}]}}
    assert patches.check(doc) == []
    return doc


def _no_lane(landing, lane: str = "lfo:0") -> None:
    assert all(r["source"] != lane for r in (*landing.routes, *landing.desk))
    assert all(lane not in (m.get("in") or ()) for m in landing.modifiers)
    for mac in landing.macros.values():
        for s in mac["subs"]:
            assert (s.get("depth") or {}).get("source") != lane, s
            assert not str(s.get("base", "")).startswith("lfo.1."), s


def test_a_spawn_lands_only_its_own_wires_and_values():
    # whatever the file says (a caller that skipped `check`), `Landing.wires` holds no wire
    # with an end outside the spawned members
    doc = example()
    doc["wires"] += [{"from": "scene", "to": "acid.1.image"},
                     {"from": "delay.1", "to": "output.all.image"}]
    landing = spawn(doc, Host(names=frozenset({"acid.1", "scene"})))
    mine = {G.instance_name(e["file"], e.get("instance", 1)) if e["kind"] == "effect"
            else patches.entry_name(e) for e in landing.nodes}
    assert mine == {"acid.2", "wobble.1", "delay.1"}
    assert landing.wires == ({"from": "acid.2", "to": "wobble.1.image"},
                             {"from": "wobble.1", "to": "delay.1.image"})
    for w in landing.wires:
        assert patches._node_of(w["from"]) in mine and w["to"].rpartition(".")[0] in mine
    # a host param's value in the file does not land
    doc = example()
    doc["values"]["shape.1.bright"] = 0.8
    landing = spawn(doc, Host())
    assert "shape.1.bright" not in landing.values and "acid.1.speed" in landing.values


def test_a_spawn_lists_every_conflict_with_the_host():
    doc = example()
    doc["routes"].append({"source": "mod:1", "target": "shape.1.bright", "op": "push"})
    host = Host(routes=(Binding("lfo:0", "shape.1.bright", "push"),))
    landing = spawn(doc, host)
    c = landing.conflicts[-1]
    assert (c.kind, c.control_or_source, c.host_target, c.patch_target) == (
        "target", "shape.1.bright", "lfo:0", "mod:1")


def test_a_wire_keeps_its_depth_through_lift_spawn_and_wire_as_saved(tmp_path):
    _, _, edit, _ = _edit_rig(tmp_path)
    assert edit.add_node("effect", "line") is None
    assert edit.add_node("effect", "wave") is None
    doc, _, _, refused = edit._saved_pins(
        [{"id": "out", "type": "field", "from": "line.1", "was": "wave.1.amount", G.WIRE_DEPTH: 0.25}])
    assert not refused, refused
    assert {"from": "line.1", "to": "wave.1.amount", "depth": 0.25} in doc["wires"]


SCENE_THREE = {"frame": "wired", "nodes": [{"kind": "hands", "instance": 2}],
               "wires": [{"from": "hands.2", "to": "scene.geometry"},
                         {"from": "shape.1", "to": "scene.geometry"},
                         {"from": "hands.1", "to": "scene.geometry"}]}


def test_scene_inlets_keep_their_draw_order():
    # the scene's geometry takes several wires; their order is the draw order, so a patch
    # holding the scene does not sort it away
    doc = {"schema": patches.SCHEMA, "name": "s",
           "nodes": [{"kind": "scene"}, {"kind": "shape"}, {"kind": "hands", "instance": 2}],
           "wires": [{"from": "shape.1", "to": "scene.geometry"},
                     {"from": "hands.2", "to": "scene.geometry"}]}
    assert [w["from"] for w in patches.read(doc).wires] == ["shape.1", "hands.2"]
    doc["wires"].reverse()
    assert [w["from"] for w in patches.read(doc).wires] == ["hands.2", "shape.1"]
    # the scene and two hands lifted without the shape between them: the shape's inlet says
    # which of the patch's own wires it drew before
    spec = G.read_graph(SCENE_THREE)
    doc, refused = patches.lift(spec, Bindings([]), {}, {},
                                ["render:scene", "render:hands.1", "render:hands.2"])
    assert refused == []
    port = next(p for p in doc["ports"] if p["was"] == "shape.1")
    assert port["before"] == "hands.1"                # (numbered from 1, as any node)
    landed = spawn({**doc, "name": "s"}, Host(names=frozenset({"hands.1"})))
    assert next(p for p in landed.ports if p["was"] == "shape.1")["before"] == "hands.2"


@pytest.fixture(scope="module")
def files():
    return FxState().files


def _linear(lo: float, hi: float, value: float) -> Param:
    box = {"v": value}
    return Param("old", "", Kind.CONTINUOUS, lambda: box["v"], lambda x: box.__setitem__("v", x),
                 lo=lo, hi=hi)


def _tapered(taper, lo: float, hi: float, value: float) -> Param:
    box = {"v": value}
    return Param("new", "", Kind.CONTINUOUS, lambda: box["v"], lambda x: box.__setitem__("v", x),
                 taper=taper, lo=lo, hi=hi)


def _reach(p: Param, offset: float) -> float:
    """What a performer's offset lands on `p`: modulate, apply, read."""
    p.modulate(offset)
    p.apply()
    v = float(p.value)
    p.apply()           # let go: the base comes back
    return v


def test_a_lifted_patch_carries_the_units_marker(tmp_path, files):
    assert (patches.UNITS_KEY, patches.UNITS) == (UNITS_KEY, {DEPTH_UNIT: DEPTH_TAPER})
    old = json.loads(OLD_PATCH.read_text())             # from before: no marker
    assert UNITS_KEY not in old
    row = next(r for r in old["routes"] if r["target"] == "fx.wobble.amount")
    assert row == {"source": "mod:1", "target": "fx.wobble.amount", "op": "push", "value": 0.3}
    home = tmp_path / "home"
    (home / "patches").mkdir(parents=True)
    (home / "patches" / "acid-wash.json").write_text(json.dumps(fragments.forward(old, files)))
    marked = {**old, UNITS_KEY: dict(patches.UNITS)}
    (home / "patches" / "marked.json").write_text(json.dumps(fragments.forward(marked, files)))
    app = headless.make_app(home)
    doc = app.lib.read_patch("acid-wash")
    got = next(r for r in doc["routes"] if r["target"] == "wobble.1.amount")
    lo, hi, _, taper = fx.retaper_of("wobble.1.amount", files)
    base = old["values"]["fx.wobble.amount"]
    assert _reach(_tapered(taper, lo, hi, base), got["value"]) == pytest.approx(
        _reach(_linear(lo, hi, base), 0.3))
    assert got["value"] != 0.3 and doc[UNITS_KEY] == {DEPTH_UNIT: DEPTH_TAPER}
    assert next(r for r in app.lib.read_patch("marked")["routes"]
                if r["target"] == "wobble.1.amount")["value"] == 0.3
    # the pure reader reads what it is given; a spawn of the door's document
    # lands the converted rows
    assert next(r for r in patches.read(old).routes
                if r["target"] == "fx.wobble.amount")["value"] == 0.3
    landing = patches.spawn(doc, patches.Host.of(None, Bindings([]), {}))
    assert next(r for r in landing.routes if r["target"].endswith("wobble.1.amount")
                )["value"] == got["value"]
    # the writer: a lift of nothing still says its units
    lifted, _refused = patches.lift(None, Bindings([]), {}, None, [])
    assert lifted[UNITS_KEY] == {DEPTH_UNIT: DEPTH_TAPER} and list(lifted) == list(patches.KEYS)
    assert patches.check({**lifted, "name": "x"}) == []
