"""The hands are plain nodes: the tool lifts an older file's hands layer to a
scene of its own, its depth-aware laying to a plain one, the hands node's
opacity to the composites that lay its hands over a picture, and the guide's
params to the guide's own and an entry's `draw` to the node's param
(`tools/migration/handsnodes.py`); the app reads
only today's form."""

from __future__ import annotations

import copy
import json

import pytest

from hyperspace import framewords, headless, patches, routing, schema
from hyperspace import graph as G
from hyperspace.library import LOADABLE, LibraryError
from tools.migration import bindings, fragments, handsnodes, loadables, machine

OLD = "hyperspace.loadable/27"
SCENE = [("camera.1", "scene.camera"), ("shape.1", "scene.geometry")]
# the hands over a picture as the hands-over starter laid them: the layer by
# composite 1, the guide by composite 2, one folded group
OVERLAY = [("hands.1", "hands.1.layer.hands"), ("hands.1", "hands.1.guide.hands"),
           ("scene", "composite.1.under"), ("hands.1.layer", "composite.1.over"),
           ("composite.1", "composite.2.under"), ("hands.1.guide", "composite.2.over"),
           ("composite.2", "output.all.image")]
GROUP = {"id": "group.1", "name": framewords.HANDS_GROUP, "open": False,
         "nodes": ["render:hands.1", "render:hands.1.layer", "render:composite.1",
                   "render:hands.1.guide", "render:composite.2"]}


def old(*pairs, nodes=(), values=None, **more) -> dict:
    """A `/27` loadable whose section is `pairs` and `nodes` over a scene."""
    return {"schema": OLD, "name": "old", "values": dict(values or {}), "routes": [],
            "desk": [], "macros": {},
            "graph": {"frame": "wired",
                      "nodes": [{"kind": "hands"}, {"kind": "camera"}, *nodes],
                      "wires": [{"from": a, "to": b} for a, b in (*SCENE, *pairs)]},
            **more}


def overlay(*, blend: str = "", values=None, **more) -> dict:
    comp = {"kind": "composite", **({"blend": blend} if blend else {})}
    pairs = [*OVERLAY, *([("scene.depth", "composite.1.depth")] if blend == "depth" else [])]
    return old(*pairs, nodes=[comp, {"kind": "composite", "instance": 2}], values=values,
               groups=[dict(GROUP)], **more)


def lifted(doc: dict) -> tuple[dict, list[str]]:
    got = loadables.migrate(copy.deepcopy(doc))
    assert got.doc["schema"] == schema.SAVE_SCHEMA == "hyperspace.loadable/28"
    assert loadables.migrate(copy.deepcopy(got.doc)).doc == got.doc        # a second run: nothing
    assert G.read_graph(got.doc["graph"]).notes == ()
    return got.doc, list(got.notes)


def wires(doc: dict) -> set[tuple[str, str]]:
    return {(w["from"], w["to"]) for w in doc["graph"]["wires"]} - set(SCENE)


def test_a_layer_is_a_scene_of_its_own_with_no_camera_and_its_group_follows():
    doc, notes = lifted(overlay(values={"hands.1.alpha": 0.3}))
    assert wires(doc) == {
        ("hands.1", "scene.2.geometry"), ("hands.1", "hands.1.guide.hands"),
        ("scene", "composite.1.under"), ("scene.2", "composite.1.over"),
        ("composite.1", "composite.2.under"), ("hands.1.guide", "composite.2.over"),
        ("composite.2", "output.all.image")}
    assert {"kind": "scene", "instance": 2} in doc["graph"]["nodes"]
    assert not any(e.get("kind") == "layer" for e in doc["graph"]["nodes"])
    # the hands' opacity is the opacity of each composite laying them
    assert doc["values"]["composite.1.over_alpha"] == doc["values"]["composite.2.over_alpha"] == 0.3
    assert "hands.1.alpha" not in doc["values"]
    (group,) = doc["groups"]
    assert group["nodes"] == ["render:hands.1", "render:scene.2", "render:composite.1",
                              "render:hands.1.guide", "render:composite.2"]
    assert G.overlay_composites(doc["groups"]) == {"composite.1", "composite.2"}
    assert any("scene.2" in n and "no camera" in n for n in notes)


def test_a_layer_laid_depth_aware_is_laid_over_and_its_depth_wire_goes_said():
    doc, notes = lifted(overlay(blend="depth"))
    blends = {c.name: c.blend for c in G.read_graph(doc["graph"]).composites()}
    assert blends == {"composite.1": "over", "composite.2": "over"}
    assert not any(dst.endswith(".depth") for _, dst in wires(doc))
    assert any("depth-aware" in n and "composite.1" in n for n in notes)


def test_laid_hands_with_no_saved_opacity_take_the_shows_and_an_opacity_of_0_turns_them_off():
    doc, _ = lifted(overlay())
    assert doc["values"]["composite.1.over_alpha"] == handsnodes.SHOW_ALPHA == 0.5
    off, notes = lifted(overlay(values={"hands.1.alpha": 0.0}))
    assert off["values"]["hands.1.on"] is False
    assert any("hands.1.on" in n for n in notes)


def test_an_opacity_with_nothing_laying_its_hands_is_dropped_and_said():
    doc, notes = lifted(old(("hands.1", "scene.geometry"), ("scene", "output.all.image"),
                            values={"hands.1.alpha": 0.4}))
    assert not any(k.endswith("alpha") for k in doc["values"])
    assert any("hands.1.alpha" in n and n.startswith("dropped") for n in notes)


def test_a_route_on_the_hands_opacity_follows_to_each_composite_laying_them():
    route = {"source": "lfo:1", "target": "hands.1.alpha", "op": "push"}
    doc, notes = lifted(overlay(routes=[route]))
    assert sorted(r["target"] for r in doc["routes"]) == [
        "composite.1.over_alpha", "composite.2.over_alpha"]
    assert all(r["source"] == "lfo:1" and r["op"] == "push" for r in doc["routes"])
    assert any("over_alpha" in n for n in notes)
    # a route naming several targets names each composite in the alpha's place
    many = {"source": "lfo:1", "target": ["hands.1.alpha", "shape.1.scale"], "op": "push"}
    doc, _ = lifted(overlay(routes=[many]))
    assert [r["target"] for r in doc["routes"]] == [
        ["composite.1.over_alpha", "composite.2.over_alpha", "shape.1.scale"]]


def test_the_guides_params_are_its_own():
    doc, _ = lifted(overlay(values={"hands.1.guide": 2, "hands.1.tethers": True}))
    assert doc["values"]["hands.1.guide.show"] == 2
    assert doc["values"]["hands.1.guide.tethers"] is True
    assert not {"hands.1.guide", "hands.1.tethers"} & set(doc["values"])


def test_a_hands_entrys_draw_is_its_nodes_param_and_said(tmp_path):
    """An entry drawn as lines gives the node's `hands.<n>.draw` 1; one drawn
    solid writes nothing (the param's default); either way the entry loses
    its `draw` and a note names the param. The lifted file loads with it."""
    doc = old(("hands.1", "scene.geometry"), ("hands.2", "scene.geometry"),
              ("scene", "output.all.image"),
              nodes=[{"kind": "hands", "instance": 2, "draw": "lines"},
                     {"kind": "hands", "instance": 3, "draw": "solid"}])
    got, notes = lifted(doc)
    assert got["values"] == {"hands.2.draw": 1}
    assert not [e for e in got["graph"]["nodes"] if "draw" in e]
    assert [e for e in got["graph"]["nodes"] if e["kind"] == "hands"] == [
        {"kind": "hands"}, {"kind": "hands", "instance": 2}, {"kind": "hands", "instance": 3}]
    for n, how in ((2, "lines"), (3, "solid")):
        assert any(x.startswith(f"hands {n} drawn {how}: hands.{n}.draw") for x in notes), notes
    app = headless.make_app(tmp_path)
    path = tmp_path / LOADABLE / "lines.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(got))
    assert app.lib.load(LOADABLE, "lines") == []
    assert app.reg["hands.2.draw"].value == 1 and app.reg["hands.3.draw"].value == 0


def test_a_lifted_file_loads_and_the_old_one_is_refused_in_words(tmp_path):
    app = headless.make_app(tmp_path)
    doc = overlay(values={"hands.1.alpha": 0.3})
    path = tmp_path / LOADABLE / "old.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc))
    was = path.read_bytes()
    with pytest.raises(LibraryError, match="run tools/migrate_library.py"):
        app.lib.load(LOADABLE, "old")
    assert path.read_bytes() == was
    path.write_text(json.dumps(lifted(doc)[0]))
    assert app.lib.load(LOADABLE, "old") == []
    assert app.reg["composite.1.over_alpha"].value == pytest.approx(0.3)
    assert "hands.1.alpha" not in app.reg
    assert G.overlay_composites(app.lib.loaded_patch) == {"composite.1", "composite.2"}


def test_the_app_reads_no_hands_layer():
    sec = {"frame": "wired", "wires": [{"from": "hands.1", "to": "hands.1.layer.hands"},
                                       {"from": "hands.1.layer", "to": "output.all.image"}]}
    notes = G.read_graph(sec).notes
    assert len(notes) == 2 and all("hands layer" in n and "migrate_library" in n for n in notes)
    with pytest.raises(G.GraphError, match="hands layer"):
        G.read_graph({"frame": "wired", "nodes": [{"kind": "layer"}]})
    assert not hasattr(G, "HandsLayer") and "layer" not in G.FRAME_KINDS


def test_a_patch_lifts_its_layer_and_its_opacity():
    doc = {"schema": "hyperspace.patch/17", "name": "p", "note": "",
           "nodes": [{"kind": "hands"}, {"kind": "composite"}],
           "wires": [{"from": "hands.1", "to": "hands.1.layer.hands"},
                     {"from": "hands.1.layer", "to": "composite.1.over"}],
           "ports": [{"id": "in", "to": "composite.1.under"}],
           "values": {"hands.1.alpha": 0.25}, "modifiers": [], "routes": [], "desk": [],
           "macros": {}, "lfos": [], "envs": [], "layout": {}}
    with pytest.raises(ValueError, match="run tools/migrate_library.py"):
        patches.forward(copy.deepcopy(doc))
    notes: list[str] = []
    out = fragments.forward(copy.deepcopy(doc), notes=notes)
    assert out["schema"] == patches.SCHEMA == "hyperspace.patch/18"
    assert {(w["from"], w["to"]) for w in out["wires"]} == {
        ("hands.1", "scene.2.geometry"), ("scene.2", "composite.1.over")}
    assert out["values"] == {"composite.1.over_alpha": 0.25}
    assert notes
    assert fragments.forward(copy.deepcopy(out)) == out


def test_hands_laid_through_a_switch_keep_their_opacity_on_the_composite_past_it():
    # a switch passed its pick's opacity on: the composite past it laid the hands at it
    pairs = [("hands.1", "hands.1.layer.hands"), ("hands.1.layer", "switch.1.in1"),
             ("scene", "composite.1.under"), ("switch.1", "composite.1.over"),
             ("composite.1", "output.all.image")]
    nodes = [{"kind": "switch"}, {"kind": "composite"}]
    doc, _ = lifted(old(*pairs, nodes=nodes, values={"hands.1.alpha": 0.3}))
    assert doc["values"]["composite.1.over_alpha"] == 0.3
    unsaved, _ = lifted(old(*pairs, nodes=nodes))
    assert unsaved["values"]["composite.1.over_alpha"] == handsnodes.SHOW_ALPHA


def test_hands_laid_through_an_effect_lose_their_opacity_and_the_note_says_why():
    # an effect laid its picture at full opacity, so the hands' alpha reached nothing
    pairs = [("hands.1", "hands.1.layer.hands"), ("hands.1.layer", "warp.1.slot.1.image"),
             ("scene", "composite.1.under"), ("warp.1.slot.1", "composite.1.over"),
             ("composite.1", "output.all.image")]
    nodes = [{"kind": "effect", "file": "warp"}, {"kind": "composite"}]
    doc, notes = lifted(old(*pairs, nodes=nodes, values={"hands.1.alpha": 0.3}))
    assert "composite.1.over_alpha" not in doc["values"]
    said = next(n for n in notes if "hands.1.alpha" in n)
    assert "through an effect" in said and "none does" not in said


def test_a_machines_rows_on_a_guide_are_renamed_and_on_the_hands_opacity_dropped_and_said():
    doc = {"schema": "hyperspace.bindings/16", "profile": "apc40",
           "bindings": [{"source": "note:0:53", "target": "hands.1.guide", "op": "toggle"},
                        {"source": "note:0:55", "target": "hands.2.tethers", "op": "toggle"},
                        {"source": "cc:0:48", "target": "hands.1.alpha", "op": "abs"},
                        {"source": "note:0:54", "target": "output.1.picture", "op": "toggle"}],
           "units": {"depth": "taper"}}
    assert "run tools/migrate_library.py" in routing.refusal(doc)
    out, notes = bindings.migrate(copy.deepcopy(doc))
    assert out["schema"] == routing.SCHEMA == "hyperspace.bindings/17"
    assert [(r["source"], r["target"]) for r in out["bindings"]] == [
        ("note:0:53", "hands.1.guide.show"), ("note:0:55", "hands.2.guide.tethers"),
        ("note:0:54", "output.1.picture")]
    assert sum("guide's own param" in n for n in notes) == 2
    assert any("hands.1.alpha" in n and n.startswith("dropped") for n in notes)
    assert routing.refusal(out) is None and bindings.migrate(out)[0] == out


def test_a_devices_send_of_a_guide_is_renamed_and_of_the_hands_opacity_dropped():
    doc = {"schema": "devices/1", "devices": [
        {"role": "desk", "kind": "midi",
         "send": ["param:hands.1.guide", "param:hands.1.alpha", "param:output.dim"]},
        {"role": "out", "kind": "midi-out", "send": "param:hands.2.alpha"}]}
    out = machine.devices_doc(copy.deepcopy(doc))
    sends = {d["role"]: d.get("send") for d in out["devices"]}
    assert sends["desk"] == ["param:hands.1.guide.show", "param:output.dim"]
    assert sends["out"] is None
    text = '[[devices]]\nrole = "desk"\nkind = "midi"\nsend = ["param:hands.2.tethers"]\n'
    got, notes = machine.sends_text(text)
    assert '"param:hands.2.guide.tethers"' in got and notes
