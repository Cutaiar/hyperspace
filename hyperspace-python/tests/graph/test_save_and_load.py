"""A wired section written by `GraphSpec.to_json` reads back as the same
spec, every node kind included, and a loadable patch saves and reloads its
graph as it stands."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from lifted import lifted
from support.graph_wired import wired
from support.loadable import boot
from support.modulator_wiring import make_app

from hyperspace import graph as G
from hyperspace import loadable
from tools.migration import graphmigrate as M
from tools.migration import oldsection as O

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "presets"

FULL_NODES = [
    {"kind": "scene"}, {"kind": "shape"}, {"kind": "backdrop"}, {"kind": "pattern"},
    {"kind": "layer", "instance": 2}, {"kind": "guide"},
    {"kind": "effect", "file": "acid", "slots": 2}, {"kind": "cut"}]
FULL_WIRES = [
    ("shape", "scene.geometry"), ("hands", "scene.geometry"), ("scene", "backdrop.scene"),
    ("channel.a", "backdrop.image"), ("backdrop", "cut.image"),
    ("cut", "acid.image"), ("acid", "output.all.image"),
    ("scene", "acid.slot.2.image"), ("acid.slot.2", "output.2.image"),
    ("hands.layer", "output.all.hands"), ("hands.layer", "output.all.guide"),
    ("pattern", "shape.faces"), ("scene.cover", "cut.mask"),
    ("hands", "hands.layer.hands"), ("hands", "hands.guide.hands")]

RUN = ("frame", "fx.image")


def section(*pairs, nodes=()):
    return {"nodes": list(nodes), "wires": [{"from": a, "to": b} for a, b in pairs]}


def _second_backdrop(b: str) -> dict:
    nodes = [] if b == "backdrop" else [{"kind": "backdrop", "instance": int(b.split(".")[1])}]
    return {"frame": "wired", "nodes": nodes, "wires": [
        {"from": "pattern", "to": "shape.faces"}, {"from": "shape", "to": "scene.geometry"},
        {"from": "scene", "to": f"{b}.scene"}, {"from": "pattern", "to": f"{b}.image"},
        {"from": b, "to": "output.all.image"}]}


def test_every_frame_kind_and_its_wires_write_back_as_they_were_read():
    spec = G.read_graph(wired(*FULL_WIRES, nodes=FULL_NODES))
    assert spec.notes == ()
    assert spec.wired
    assert G.read_graph(spec.to_json()) == spec
    assert spec.to_json()["frame"] == "wired" and next(iter(spec.to_json())) == "frame"
    assert spec.frame_nodes == (G.SceneAt(), G.ShapeAt(), G.BackdropAt(), G.PatternAt(),
                                G.LayerAt(2), G.GuideAt())
    assert spec.slots == (G.SlotAt("acid", 2),)
    assert [w.to_json() for w in spec.wires] == [{"from": a, "to": b} for a, b in FULL_WIRES]
    for at, name, js in ((G.SceneAt(), "scene", {"kind": "scene"}),
                         (G.ShapeAt(), "shape", {"kind": "shape"}),
                         (G.BackdropAt(), "backdrop", {"kind": "backdrop"}),
                         (G.PatternAt(), "pattern", {"kind": "pattern"}),
                         (G.LayerAt(), "hands.layer", {"kind": "layer"}),
                         (G.LayerAt(3), "hands.3.layer", {"kind": "layer", "instance": 3}),
                         (G.GuideAt(), "hands.guide", {"kind": "guide"}),
                         (G.GuideAt(2), "hands.2.guide", {"kind": "guide", "instance": 2})):
        assert at.name == name and at.to_json() == js
    # an effect's slot is named off its effect, declared by its entry
    assert G.SlotAt("acid", 2).name == "acid.slot.2"
    assert G.SlotAt("acid.2", 3).name == "acid.2.slot.3"
    assert G.SceneAt().n == 1
    assert set(G.FRAME_KINDS) <= set(G.DECLARED) and "copy" not in G.DECLARED
    assert {"copy", "ground"} <= set(G.RESERVED)

    # delay, resize, and the old words the migration's reader reads: an
    # echo, and the dream effect's old entry
    spec = O.read(section(
        RUN, ("scene", "delay.image"), ("delay", "shape.faces"), ("media.a", "resize.image"),
        ("resize", "output.2.image"), ("echo.3", "output.3.image"), ("dream", "acid.2.aux"),
        nodes=[{"kind": "delay"}, {"kind": "delay", "instance": 2}, {"kind": "resize"},
               {"kind": "echo", "index": 3}, {"kind": "dream"},
               {"kind": "effect", "file": "acid", "instance": 2}]))
    assert spec.notes == ()
    assert O.read(spec.to_json()) == spec
    assert spec.delays == (G.DelayAt(1), G.DelayAt(2))
    assert spec.resizes == (G.ResizeAt(1),)
    assert spec.echoes == (O.EchoAt(3),)
    # (an old `{"kind": "dream"}` reads as the dream effect's entry)
    assert G.EffectAt("dream", 1) in spec.effects
    assert {"kind": "effect", "file": "dream"} in spec.to_json()["nodes"]
    assert G.DelayAt(2).to_json() == {"kind": "delay", "instance": 2}
    assert O.EchoAt(3).to_json() == {"kind": "echo", "index": 3}
    assert O.legacy_dream({"kind": "dream"}) == {"kind": "effect", "file": "dream"}
    assert O.legacy_dream({"kind": "dream", "instance": 2}) == {
        "kind": "effect", "file": "dream", "instance": 2}

    # a second backdrop, declared by its entry
    spec = G.read_graph(_second_backdrop("backdrop.2"))
    assert spec.backdrops == (G.BackdropAt(2),) and spec.notes == ()
    assert G.BackdropAt(2).to_json() == {"kind": "backdrop", "instance": 2}
    assert G.BackdropAt(2).name == "backdrop.2" and G.backdrop_name(1) == "backdrop"
    assert G.wire_node_kind("backdrop.2", wired=True) == "backdrop"
    assert G.entry_declares("backdrop", 2) and not G.entry_declares("backdrop", 1)

    # an unplaced effect is written as {kind, file}, instance 1 or not
    for entry in ({"kind": "effect", "file": "acid"},
                  {"kind": "effect", "file": "acid", "instance": 1}):
        unplaced = {"nodes": [entry], "wires": [{"from": "frame", "to": "fx.image"}]}
        spec = O.read(unplaced, effects={"acid"})
        assert spec.notes == () and spec.effects == (G.EffectAt("acid", 1),)
        out = spec.to_json()
        assert out["nodes"] == [{"kind": "effect", "file": "acid"}]
        assert O.read(out, effects={"acid"}) == spec
        assert "acid" not in O.reaches(spec) and spec.effect_counts() == {}
    placed = {"nodes": [{"kind": "effect", "file": "palette", "after": "hands"}]}
    assert O.read(placed).to_json() == placed


@pytest.mark.parametrize("kind, instance_two, spec_field, node_at", [
    ("cut", {"kind": "cut", "instance": 2}, "cuts", G.CutAt),
    ("matte", {"kind": "matte", "instance": 2}, "mattes", G.MatteAt),
    ("segment", {"kind": "segment", "instance": 2}, "segments", G.SegmentAt),
])
def test_each_mask_node_entry_round_trips_and_a_bad_instance_or_key_is_refused(
        kind, instance_two, spec_field, node_at):
    stray = {"cut": {"amount": 0.5}, "matte": {"key": 0.5}, "segment": {"mode": "motion"}}[kind]
    for e in ({"kind": kind}, instance_two):
        name = node_at(e.get("instance", 1)).name
        spec = G.read_graph(wired(("channel.a", f"{name}.image"), nodes=[e]))
        assert getattr(spec, spec_field) == (node_at(e.get("instance", 1)),)
        assert G.read_graph(spec.to_json()).to_json() == spec.to_json()
        assert e in spec.to_json()["nodes"]
    with pytest.raises(G.GraphError):
        G.read_graph(wired(nodes=[{"kind": kind, "instance": 0}]))
    with pytest.raises(G.GraphError):
        G.read_graph(wired(nodes=[{"kind": kind, **stray}]))


def test_the_hands_entries_and_laid_are_always_written():
    spec = G.read_graph({"frame": "wired"})
    assert spec.notes == ()
    assert spec.wired
    assert spec.to_json() == {"frame": "wired", "nodes": [{"kind": "hands", "laid": "over"}]}
    with pytest.raises(G.GraphError, match="wired frame"):
        G.read_graph({})
    with pytest.raises(G.GraphError) as err:
        G.read_graph({"frame": "yes"})
    assert str(err.value) == G.FRAME_VALUE.format(value="yes")


def test_standalone_switches_round_trip_and_a_second_of_one_instance_is_refused():
    spec = G.read_graph(wired(nodes=[{"kind": "switch"}, {"kind": "switch", "instance": 2}]))
    assert [s.name for s in spec.switches] == ["switch", "switch.2"]
    assert spec.to_json() == {"frame": "wired",
                              "nodes": [{"kind": "hands", "laid": "over"}, {"kind": "switch"},
                                        {"kind": "switch", "instance": 2}]}
    assert G.read_graph(spec.to_json()) == spec
    assert G.reaches(spec) == frozenset()
    with pytest.raises(G.GraphError):
        G.read_graph(wired(nodes=[{"kind": "switch"}, {"kind": "switch"}]))


MISSING_RUN = (("shape", "scene.geometry"), ("scene", "foo.image"), ("foo", "acid.image"),
               ("acid", "output.all.image"))


def test_an_absent_effects_wires_survive_a_save(tmp_path):
    app = make_app(tmp_path)
    doc = {"schema": loadable.SAVE_SCHEMA, "name": "t", "graph": wired(*MISSING_RUN),
           "values": {"fx.acid.on": True}}
    assert app.loaded_patch.load_doc(doc) == [] and app.loaded_patch.notes == []
    assert G.run_back(app.loaded_patch.graph.spec, "output.all.image") == ("foo", "acid")
    out = app.loaded_patch.document("t")
    assert G.run_back(G.read_graph(out["graph"]), "output.all.image") == ("foo", "acid")
    assert [w for w in out["graph"]["wires"] if "foo" in (w["from"], w["to"].split(".")[0])] == [
        {"from": "scene", "to": "foo.image"}, {"from": "foo", "to": "acid.image"}]


FULL_FRAME = lifted({"schema": M.WIRED_SCHEMA, "name": "full", "values": {},
                     "graph": wired(*FULL_WIRES, nodes=FULL_NODES)})


@pytest.mark.parametrize("slug, nodes, values, spec_fields", [
    ("full", [], {}, {"slots": (G.SlotAt("acid", 2),)}),
    ("cut-out", [{"kind": "cut"}], {"cut.amount": 1.0, "cut.invert": False, "matte.key": 0.95},
     {"cuts": (G.CutAt(1),), "mattes": (G.MatteAt(1),)}),
    ("mask-as-picture", [{"kind": "matte"}], {"matte.key": 0.95, "matte.feather": 4.0},
     {"mattes": (G.MatteAt(1),)}),
    ("segment-motion", [{"kind": "segment"}],
     {"segment.mode": 1, "segment.feather": 2.0, "segment.learn": 3.0},
     {"segments": (G.SegmentAt(1),)}),
], ids=["every-kind", "cut-out", "mask-as-picture", "segment-motion"])
@pytest.mark.slow
def test_a_full_wired_frame_loads_saves_and_reloads_equal(
        tmp_path, slug, nodes, values, spec_fields):
    if slug == "full":
        first = json.dumps(FULL_FRAME)
        read = G.read_graph(wired(*FULL_WIRES, nodes=FULL_NODES))
        # (a save enters every channel the patch has, wired or not)
        want_graph = G.with_channels(read, read.channel_letters()).to_json()
    else:
        first = (FIXTURES / f"{slug}.json").read_text()
        want_graph = None
    spec, saved, first_save = None, None, None
    for home in (tmp_path / "a", tmp_path / "b"):
        (home / "loadable").mkdir(parents=True, exist_ok=True)
        (home / "loadable" / f"{slug}.json").write_text(saved or first)
        r = boot(home)
        r.loaded_patch.load(slug)
        got = r.loaded_patch.graph.spec
        assert got is not None and got.wired and not got.notes
        for field, want in spec_fields.items():
            assert getattr(got, field) == want
        assert [n for n in r.loaded_patch.notes if n.startswith("graph:")] == []
        for pid, want in values.items():
            assert _same(r.reg[pid].value, want), (pid, r.reg[pid].value)
        if spec is not None:
            assert got == spec
        spec = got
        saved = r.loaded_patch.save_as(slug).read_text()
        doc = json.loads(saved)
        for node in nodes:
            assert node in doc["graph"]["nodes"]
        for pid, want in values.items():
            assert _same(doc["values"][pid], want), (pid, doc["values"][pid])
        if want_graph is not None:
            assert doc["graph"] == want_graph
        assert G.read_graph(doc["graph"]) == got
        # a reload saves the same document: the save is a fixed point
        if first_save is not None:
            assert doc == first_save
        first_save = doc


def _same(got, want) -> bool:
    """A bool by identity, a whole number exactly, a float to pytest.approx."""
    if isinstance(want, bool):
        return got is want
    if isinstance(want, int):
        return got == want
    return got == pytest.approx(want)
