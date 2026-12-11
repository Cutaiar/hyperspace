"""A wired section written by `GraphSpec.to_json` reads back as the same
spec, every node kind included, and a loadable patch saves and reloads its
graph as it stands."""

from __future__ import annotations

import json
from pathlib import Path

import frame_runs
import pytest
from built import patch
from support.graph_wired import wired
from support.loadable import boot
from support.modulator_wiring import make_app

from hyperspace import graph as G
from hyperspace import loadable

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures" / "presets"

FULL_NODES = [
    {"kind": "scene"}, {"kind": "shape"}, {"kind": "composite"},
    {"kind": "composite", "instance": 2}, {"kind": "composite", "instance": 3}, {"kind": "pattern"},
    {"kind": "scene", "instance": 2}, {"kind": "guide"},
    {"kind": "effect", "file": "acid", "slots": 2}, {"kind": "cut"}]
FULL_WIRES = [
    ("shape.1", "scene.geometry"), ("hands.1", "scene.geometry"), ("scene", "composite.1.over"),
    ("channel.a", "composite.1.under"), ("composite.1", "cut.1.image"),
    ("cut.1", "acid.1.slot.1.image"), ("acid.1.slot.1", "composite.2.under"),
    ("scene", "acid.1.slot.2.image"), ("acid.1.slot.2", "output.2.image"),
    ("scene.2", "composite.2.over"), ("composite.2", "composite.3.under"),
    ("hands.1.guide", "composite.3.over"), ("composite.3", "output.all.image"),
    ("pattern.1", "shape.1.faces"), ("scene.cover", "cut.1.mask"),
    ("hands.1", "scene.2.geometry"), ("hands.1", "hands.1.guide.hands")]

RUN = ("frame", "fx.image")


def section(*pairs, nodes=()):
    return {"nodes": list(nodes), "wires": [{"from": a, "to": b} for a, b in pairs]}


def test_every_frame_kind_and_its_wires_write_back_as_they_were_read():
    spec = G.read_graph(wired(*FULL_WIRES, nodes=FULL_NODES))
    assert spec.notes == ()
    assert G.read_graph(spec.to_json()) == spec
    assert spec.to_json()["frame"] == "wired" and next(iter(spec.to_json())) == "frame"
    assert spec.frame_nodes == (G.SceneAt(), G.ShapeAt(), G.PatternAt(),
                                G.SceneAt(2), G.GuideAt())
    assert spec.composites() == (G.CompositeAt(), G.CompositeAt(2), G.CompositeAt(3))
    assert spec.slots == (G.SlotAt("acid.1", 1), G.SlotAt("acid.1", 2))
    assert [w.to_json() for w in spec.wires] == [{"from": a, "to": b} for a, b in FULL_WIRES]
    for at, name, js in ((G.SceneAt(), "scene", {"kind": "scene"}),
                         (G.ShapeAt(), "shape.1", {"kind": "shape"}),
                         (G.PatternAt(), "pattern.1", {"kind": "pattern"}),
                         (G.SceneAt(3), "scene.3", {"kind": "scene", "instance": 3}),
                         (G.GuideAt(), "hands.1.guide", {"kind": "guide"}),
                         (G.GuideAt(2), "hands.2.guide", {"kind": "guide", "instance": 2})):
        assert at.name == name and at.to_json() == js
    # an effect's slot is named off its effect, declared by its entry
    assert G.SlotAt("acid.1", 2).name == "acid.1.slot.2"
    assert G.SlotAt("acid.2", 3).name == "acid.2.slot.3"
    assert G.SceneAt().n == 1
    assert set(G.FRAME_KINDS) <= set(G.DECLARED) and "copy" not in G.DECLARED
    # a hands layer is no frame kind: its entry is refused
    with pytest.raises(G.GraphError, match="is a hands layer"):
        G.read_graph(wired(nodes=[{"kind": "layer", "instance": 2}]))
    assert {"copy", "ground"} <= set(G.RESERVED)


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
        spec = G.read_graph(wired(("channel.a", f"{G.picture_of(name)}.image"), nodes=[e]))
        assert getattr(spec, spec_field) == (node_at(e.get("instance", 1)),)
        assert G.read_graph(spec.to_json()).to_json() == spec.to_json()
        assert e in spec.to_json()["nodes"]
    with pytest.raises(G.GraphError):
        G.read_graph(wired(nodes=[{"kind": kind, "instance": 0}]))
    with pytest.raises(G.GraphError):
        G.read_graph(wired(nodes=[{"kind": kind, **stray}]))


def test_a_hands_entry_is_written_as_read_and_takes_no_blend():
    spec = G.read_graph({"frame": "wired"})
    assert spec.notes == ()
    assert spec.to_json() == {"frame": "wired", "nodes": []}        # no hands node: none
    spec = G.read_graph({"frame": "wired", "nodes": [{"kind": "hands", "instance": 2}]})
    assert spec.to_json() == {"frame": "wired", "nodes": [{"kind": "hands", "instance": 2}]}
    # the tracker a node names is written as read; none named, none written
    named = {"frame": "wired", "nodes": [{"kind": "hands", "instance": 2, "device": "leap 2"}]}
    spec = G.read_graph(named)
    assert spec.to_json() == named and spec.wiring().device_of("hands.2") == "leap 2"
    assert spec.wiring().device_of("hands.1") is None
    with pytest.raises(G.GraphError, match="a hands device's role"):
        G.read_graph({"frame": "wired", "nodes": [{"kind": "hands", "device": ""}]})
    # the blend is the composite's that lays the hands' scene, never the hands entry's
    with pytest.raises(G.GraphError) as err:
        G.read_graph({"frame": "wired", "nodes": [{"kind": "hands", "laid": "over"}]})
    assert str(err.value) == "hands node: no key 'laid' (it takes instance, device)"
    # solid or lines is the node's param: an entry's `draw` is refused, naming the param
    with pytest.raises(G.GraphError) as err:
        G.read_graph({"frame": "wired", "nodes": [{"kind": "hands", "instance": 2,
                                                  "draw": "lines"}]})
    assert str(err.value) == G.DRAW_IS_A_PARAM.format(n=2)
    with pytest.raises(G.GraphError, match="wired frame"):
        G.read_graph({})
    with pytest.raises(G.GraphError) as err:
        G.read_graph({"frame": "yes"})
    assert str(err.value) == G.FRAME_VALUE.format(value="yes")


def test_standalone_switches_round_trip_and_a_second_of_one_instance_is_refused():
    spec = G.read_graph(wired(nodes=[{"kind": "switch"}, {"kind": "switch", "instance": 2}]))
    assert [s.name for s in spec.switches] == ["switch.1", "switch.2"]
    assert spec.to_json() == {"frame": "wired",
                              "nodes": [{"kind": "switch"}, {"kind": "switch", "instance": 2}]}
    assert G.read_graph(spec.to_json()) == spec
    assert G.reaches(spec) == frozenset()
    with pytest.raises(G.GraphError):
        G.read_graph(wired(nodes=[{"kind": "switch"}, {"kind": "switch"}]))


MISSING_RUN = (("shape.1", "scene.geometry"), ("scene", "foo.1.slot.1.image"), ("foo.1.slot.1", "acid.1.slot.1.image"),
               ("acid.1.slot.1", "output.all.image"))


def test_an_absent_effects_wires_survive_a_save(tmp_path):
    app = make_app(tmp_path)
    doc = {"schema": loadable.SAVE_SCHEMA, "name": "t", "graph": wired(*MISSING_RUN),
           "values": {"acid.1.on": True}}
    assert app.loaded_patch.load_doc(doc) == [] and app.loaded_patch.notes == []
    assert G.run_back(app.loaded_patch.graph.spec, "output.all.image") == ("foo.1.slot.1", "acid.1.slot.1")
    out = app.loaded_patch.document("t")
    assert G.run_back(G.read_graph(out["graph"]), "output.all.image") == ("foo.1.slot.1", "acid.1.slot.1")
    assert [w for w in out["graph"]["wires"] if "foo.1.slot.1" in (w["from"], w["to"].rpartition(".")[0])] == [
        {"from": "scene", "to": "foo.1.slot.1.image"}, {"from": "foo.1.slot.1", "to": "acid.1.slot.1.image"}]


FULL_FRAME = patch("full", graph=frame_runs.as_saved(wired(*FULL_WIRES, nodes=FULL_NODES)))




@pytest.mark.parametrize("slug, nodes, values, spec_fields", [
    ("full", [], {}, {"slots": (G.SlotAt("acid.1", 1), G.SlotAt("acid.1", 2))}),
    ("cut-out", [{"kind": "cut"}], {"cut.1.amount": 1.0, "cut.1.invert": False, "matte.1.key": 0.95},
     {"cuts": (G.CutAt(1),), "mattes": (G.MatteAt(1),)}),
    ("mask-as-picture", [{"kind": "matte"}], {"matte.1.key": 0.95, "matte.1.feather": 4.0},
     {"mattes": (G.MatteAt(1),)}),
    ("segment-motion", [{"kind": "segment"}],
     {"segment.1.mode": 1, "segment.1.feather": 2.0, "segment.1.learn": 3.0},
     {"segments": (G.SegmentAt(1),)}),
], ids=["every-kind", "cut-out", "mask-as-picture", "segment-motion"])
@pytest.mark.slow
def test_a_full_wired_frame_loads_saves_and_reloads_equal(
        tmp_path, slug, nodes, values, spec_fields):
    if slug == "full":
        first = json.dumps(FULL_FRAME)
        read = G.read_graph(wired(*FULL_WIRES, nodes=FULL_NODES))
        # (a save enters every channel the patch has, wired or not)
        want_graph = frame_runs.cameras(G.with_channels(read, read.channel_letters()).to_json())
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
        assert got is not None and not got.notes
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
            # (the camera the lift gives the scene stands among the entries as saved)
            assert _entries_sorted(doc["graph"]) == _entries_sorted(want_graph)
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


def _entries_sorted(section: dict) -> dict:
    """A section with its entries in one order, whatever order they were written in."""
    return {**section, "nodes": sorted(json.dumps(e, sort_keys=True) for e in section["nodes"])}
