"""An output takes one picture: the tool lifts what an older file wired into
an output's `hands`, `guide` and `depth` ports, cut on their bus cables or
said by a hands entry's `laid` to composites into its `image`
(`tools/migration/outputports.py`), drops every mention of a window's hands
mute, and the app reads only today's form."""

from __future__ import annotations

import copy
import json
import tomllib

import pytest

from hyperspace import config, framewords, graphview, headless, patches, routing, schema
from hyperspace import graph as G
from hyperspace import outputs as O
from hyperspace.library import LOADABLE, LibraryError
from tools.migration import bindings, fragments, handsnodes, loadables, machine, outputports

OLD = "hyperspace.loadable/26"
SCENE = [("camera.1", "scene.camera"), ("shape.1", "scene.geometry")]
LAYER = ("hands.1", "hands.1.layer.hands")


def old(*pairs, nodes=(), **more) -> dict:
    """A `/26` loadable whose section is `pairs` and `nodes` over a scene."""
    return {"schema": OLD, "name": "old", "values": {}, "routes": [], "desk": [], "macros": {},
            "graph": {"frame": "wired", "nodes": [{"kind": "camera"}, *nodes],
                      "wires": [{"from": a, "to": b} for a, b in (*SCENE, *pairs)]},
            **more}


def lifted(doc: dict) -> tuple[dict, list[str]]:
    got = loadables.migrate(copy.deepcopy(doc))
    assert got.doc["schema"] == schema.SAVE_SCHEMA == "hyperspace.loadable/28"
    assert loadables.migrate(copy.deepcopy(got.doc)).doc == got.doc        # a second run: nothing
    spec = G.read_graph(got.doc["graph"])
    assert spec.notes == ()
    return got.doc, list(got.notes)


def wires(doc: dict) -> set[tuple[str, str]]:
    return {(w["from"], w["to"]) for w in doc["graph"]["wires"]} - set(SCENE)


def blends(doc: dict) -> dict[str, str]:
    return {c.name: c.blend for c in G.read_graph(doc["graph"]).composites()}


def test_a_layer_on_all_outputs_hands_and_guide_is_two_composites_in_one_folded_group():
    doc, notes = lifted(old(("scene", "output.all.image"), LAYER,
                            ("hands.1.layer", "output.all.hands"),
                            ("hands.1.layer", "output.all.guide"),
                            nodes=[{"kind": "hands", "laid": "over"}]))
    # (the layer is a scene of its own, `scene.2`, laid at the show's opacity)
    assert wires(doc) == {
        ("hands.1", "scene.2.geometry"), ("hands.1", "hands.1.guide.hands"),
        ("scene", "composite.1.under"), ("scene.2", "composite.1.over"),
        ("composite.1", "composite.2.under"), ("hands.1.guide", "composite.2.over"),
        ("composite.2", "output.all.image")}
    assert blends(doc) == {"composite.1": "over", "composite.2": "over"}
    assert {"kind": "hands"} in doc["graph"]["nodes"]          # (no `laid`)
    assert doc["groups"] == [{"id": "group.1", "name": framewords.HANDS_GROUP, "open": False,
                              "nodes": ["render:hands.1", "render:scene.2",
                                        "render:composite.1", "render:hands.1.guide",
                                        "render:composite.2"]}]
    assert doc["values"] == {"composite.1.over_alpha": handsnodes.SHOW_ALPHA,
                             "composite.2.over_alpha": handsnodes.SHOW_ALPHA}
    assert len(notes) == 3 and "output.all" in notes[0] and "output.all" in notes[1]
    assert notes[2] == handsnodes.LAYER.format(layer="hands.1.layer", scene="scene.2")


def test_a_layer_laid_depth_keeps_its_blend_and_its_depth_on_its_composite():
    src = old(("scene", "acid.1.slot.1.image"), ("acid.1.slot.1", "output.all.image"),
              LAYER, ("hands.1.layer", "output.all.hands"),
              ("scene.depth", "output.all.depth"),
              nodes=[{"kind": "hands", "laid": "depth"}, {"kind": "effect", "file": "acid"}])
    step = outputports.loadable(copy.deepcopy(src))
    assert blends(step) == {"composite.1": "depth"}
    assert {("acid.1.slot.1", "composite.1.under"), ("hands.1.layer", "composite.1.over"),
            ("scene.depth", "composite.1.depth"),
            ("composite.1", "output.all.image")} <= wires(step)
    # the layer as a scene of its own is laid over, its depth wire dropped and said
    doc, notes = lifted(src)
    assert blends(doc) == {"composite.1": "over"}
    got = wires(doc)
    assert {("acid.1.slot.1", "composite.1.under"), ("hands.1", "scene.2.geometry"),
            ("scene.2", "composite.1.over"), ("composite.1", "output.all.image")} <= got
    assert not any(dst == "composite.1.depth" for _, dst in got)
    assert any(n.startswith("composite.1 laid hands.1.layer depth-aware against scene.depth")
               for n in notes)


def test_hands_in_the_scene_keep_their_guide_and_an_unread_layer_is_let_go():
    doc, notes = lifted(old(("hands.1", "scene.geometry"), ("scene", "output.all.image"), LAYER,
                            ("hands.1.layer", "output.all.guide"),
                            nodes=[{"kind": "hands", "laid": "over"}]))
    assert wires(doc) == {("hands.1", "scene.geometry"), ("hands.1", "hands.1.guide.hands"),
                          ("scene", "composite.1.under"), ("hands.1.guide", "composite.1.over"),
                          ("composite.1", "output.all.image"),
                          ("camera.1", "hands.1.guide.camera")}
    assert any("hands.1.layer carried the guide alone" in n for n in notes)


def test_a_window_that_showed_something_else_gets_its_own_picture():
    # window 2 lays a second hands node's layer; All outputs lays none
    doc, notes = lifted(old(
        ("hands.1", "scene.geometry"), ("scene", "output.all.image"),
        ("hands.1", "hands.1.guide.hands"), ("hands.1.guide", "output.all.guide"),
        ("hands.2", "hands.2.layer.hands"), ("hands.2.layer", "output.2.hands"),
        nodes=[{"kind": "hands"}, {"kind": "hands", "instance": 2}]))
    got = wires(doc)
    assert {("scene", "composite.1.under"), ("hands.1.guide", "composite.1.over"),
            ("composite.1", "output.all.image")} <= got
    assert {("hands.2", "scene.2.geometry"),
            ("scene", "composite.2.under"), ("scene.2", "composite.2.over"),
            ("composite.2", "composite.3.under"), ("hands.1.guide", "composite.3.over"),
            ("composite.3", "output.2.image")} <= got
    assert any(n.startswith("output.2 showed something else") for n in notes)
    # a window with no wire of its own and no cut shows All outputs: nothing is wired for it
    assert not any(dst.startswith("output.1.") for _, dst in got)


def test_a_window_with_its_hands_grounded_shows_the_picture_alone():
    doc, _ = lifted(old(("scene", "output.all.image"), LAYER,
                        ("hands.1.layer", "output.all.hands"),
                        ("ground", "output.2.hands")))
    assert ("scene", "output.2.image") in wires(doc)
    assert ("composite.1", "output.all.image") in wires(doc)


def test_a_bus_cut_on_a_gone_port_is_resolved_into_the_windows_picture_and_dropped():
    cut = {"cut": [{"from": "output.all.hands", "to": "output.2.hands"},
                   {"from": "output.all.image", "to": "output.3.image"}]}
    doc, _ = lifted(old(("scene", "output.all.image"), LAYER,
                        ("hands.1.layer", "output.all.hands"), bus=cut))
    got = wires(doc)
    assert ("scene", "output.2.image") in got                    # the picture, no hands
    # window 3 showed the hands over its ground: one overlay over nothing, its own
    assert ("composite.2", "output.3.image") in got
    assert ("scene.2", "composite.2.over") in got
    assert not any(dst == "composite.2.under" for _, dst in got)
    assert doc["bus"] == {"cut": [{"from": "output.all.image", "to": "output.3.image"}]}


def test_a_composite_that_lays_a_depth_laid_layer_takes_the_blend():
    src = old(("scene", "composite.1.under"), LAYER,
              ("hands.1.layer", "composite.1.over"),
              ("composite.1", "output.all.image"),
              nodes=[{"kind": "hands", "laid": "depth"}, {"kind": "composite"}])
    notes: list[str] = []
    assert blends(outputports.loadable(copy.deepcopy(src), notes)) == {"composite.1": "depth"}
    assert any("its blend is depth now" in n for n in notes)
    # the layer as a scene of its own: the composite lays it over, said
    doc, notes = lifted(src)
    assert blends(doc) == {"composite.1": "over"}
    assert ("scene.2", "composite.1.over") in wires(doc)
    assert any(n.startswith("composite.1 laid hands.1.layer depth-aware") for n in notes)


def test_a_lifted_file_loads_and_the_old_one_is_refused_in_words(tmp_path):
    app = headless.make_app(tmp_path)
    doc = old(("scene", "output.all.image"), LAYER, ("hands.1.layer", "output.all.hands"),
              ("hands.1.layer", "output.all.guide"), nodes=[{"kind": "hands", "laid": "over"}])
    path = tmp_path / LOADABLE / "old.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc))
    was = path.read_bytes()
    with pytest.raises(LibraryError, match="run tools/migrate_library.py"):
        app.lib.load(LOADABLE, "old")
    assert path.read_bytes() == was
    path.write_text(json.dumps(lifted(doc)[0]))
    assert app.lib.load(LOADABLE, "old") == []
    spec = app.lib.loaded_patch.graph.spec
    assert ("composite.2", "output.all.image") in {(w.src, w.dst) for w in spec.wires}
    assert [g["name"] for g in app.lib.loaded_patch.groups] == [framewords.HANDS_GROUP]


def test_the_app_reads_no_wire_into_a_gone_port_and_no_laid():
    sec = {"frame": "wired", "nodes": [{"kind": "scene", "instance": 2}],
           "wires": [{"from": "shape.1", "to": "scene.geometry"},
                     {"from": "scene", "to": "output.all.image"},
                     {"from": "hands.1", "to": "scene.2.geometry"},
                     {"from": "scene.2", "to": "output.1.hands"}]}
    assert G.read_graph(sec).notes == (
        "wire scene.2 → output.1.hands — output.1 has no port 'hands' (it takes image)",)
    # nor a hands layer
    sec["wires"][-1] = {"from": "hands.1.layer", "to": "output.1.image"}
    assert G.read_graph(sec).notes == (
        "wire hands.1.layer → output.1.image — " + G.LAYER_GONE.format(name="hands.1.layer"),)
    with pytest.raises(G.GraphError, match="hands node: no key 'laid'"):
        G.read_graph({"frame": "wired", "nodes": [{"kind": "hands", "laid": "over"}]})
    assert G.BUS_PORTS == ("image",) and G.Output.INPUTS == {"image": G.IMAGE}
    assert not {"hands", "guide", "alpha", "blend"} & set(O.Handoff.__dataclass_fields__)
    assert "hands" not in O.Switches.__dataclass_fields__


def test_a_new_patch_draws_one_bus_cable_a_window(tmp_path):
    app = headless.make_app(tmp_path)
    app.lib.loaded_patch.new((0.0, 0.0))
    spec = app.lib.loaded_patch.graph.spec
    views = [O.OutputDraw(O.Switches(), (8, 8)) for _ in range(2)]
    view = graphview.build(app.router.table, app.reg, app.router, spec=spec,
                           render_graph=G.build_graph(views, spec.wiring()))
    bus = [c.id for c in view.cables if c.id.startswith("bus:")]
    assert len(bus) == 2 and all(c.endswith("/image") for c in bus)
    ports = {n.id: [p.name for p in n.ports if p.id.startswith("rin:")] for n in view.nodes
             if n.id in ("render:output.1", "render:output.all")}
    assert ports == {"render:output.1": ["image"], "render:output.all": ["image"]}


def test_a_patch_loses_laid_and_an_outlet_that_fed_a_gone_port_feeds_the_picture():
    doc = {"schema": "hyperspace.patch/16", "name": "p", "note": "",
           "nodes": [{"kind": "hands", "laid": "add"}, {"kind": "layer"}],
           "wires": [{"from": "hands.1", "to": "hands.1.layer.hands"}],
           "ports": [{"id": "out", "from": "hands.1.layer", "was": "output.all.hands"}],
           "values": {}, "modifiers": [], "routes": [], "desk": [], "macros": {}, "lfos": [],
           "envs": [], "layout": {}}
    with pytest.raises(ValueError, match="run tools/migrate_library.py"):
        patches.forward(doc)
    notes: list[str] = []
    out = fragments.forward(copy.deepcopy(doc), notes=notes)
    assert out["schema"] == patches.SCHEMA == "hyperspace.patch/18"
    assert out["nodes"][0] == {"kind": "hands"}
    # (the layer the outlet left is a scene of its own)
    assert out["ports"] == [{"id": "out", "from": "scene.2", "was": "output.all.image"}]
    assert any("laid add" in n for n in notes) and any("output.all.image" in n for n in notes)
    assert fragments.forward(out) == out


def test_a_row_on_a_windows_hands_mute_is_dropped_and_said():
    doc = {"schema": "hyperspace.bindings/15", "profile": "apc40",
           "bindings": [{"source": "note:0:53", "target": "output.1.hands", "op": "toggle"},
                        {"source": "param:output.2.hands", "target": "b:0", "op": "abs"},
                        {"source": "note:0:54", "target": "output.1.picture", "op": "toggle"}],
           "units": {"depth": "taper"}}
    assert "run tools/migrate_library.py" in routing.refusal(doc)
    out, notes = bindings.migrate(copy.deepcopy(doc))
    assert out["schema"] == routing.SCHEMA == "hyperspace.bindings/16"
    assert [(r["source"], r["target"]) for r in out["bindings"]] == [
        ("note:0:54", "output.1.picture")]
    assert len(notes) == 2 and all("hands mute" in n for n in notes)
    assert routing.refusal(out) is None and bindings.migrate(out)[0] == out
    # a route and a send in a loadable, and a device's send
    assert outputports.old("output.3.hands") and outputports.old("param:output.1.hands")
    assert not outputports.old("output.all.hands") and not outputports.old("hands.1.on")
    lifted_doc, said = lifted(old(("scene", "output.all.image"), desk=[
        {"source": "cc:0:48", "target": "output.1.hands", "op": "abs"},
        {"source": "cc:0:49", "target": "shape.1.bright", "op": "abs"}]))
    assert [r["target"] for r in lifted_doc["desk"]] == ["shape.1.bright"]
    assert any("output.1.hands" in n for n in said)


CONFIG = ('# the rig\r\n[output]\r\nmonitor = 1\r\n\r\n'
          '[[output.screens]]\r\nname = "glass"\r\npicture = false\r\n  hands = true   # the glass\r\n'
          '\r\n[[ "output".screens ]]\r\n"hands" = false\r\ndim = 0.5\r\n')


def test_the_screens_hands_key_is_removed_as_text_and_the_app_refuses_a_config_holding_it():
    assert config.older_form(tomllib.loads(CONFIG)) == "[[output.screens]] hands"
    text, notes = machine.config_text(CONFIG)
    assert text == ('# the rig\r\n[output]\r\nmonitor = 1\r\n\r\n'
                    '[[output.screens]]\r\nname = "glass"\r\npicture = false\r\n'
                    '\r\n[[ "output".screens ]]\r\ndim = 0.5\r\n')
    assert config.older_form(tomllib.loads(text)) == ""
    assert machine.config_text(text)[0] == text
    assert sum("hands is gone" in n for n in notes) == 2
    # the glass showed hands alone by its picture mute: said, since it shows its ground now
    assert any("output 1" in n and "picture = false" in n for n in notes)
    assert "hands" not in config.SCREEN


def test_a_devices_send_of_the_hands_mute_is_dropped():
    doc = {"schema": "devices/1", "devices": [
        {"role": "desk", "kind": "midi", "send": ["param:output.1.hands", "param:output.dim"]},
        {"role": "out", "kind": "midi-out", "send": "param:output.2.hands"}]}
    out = machine.devices_doc(copy.deepcopy(doc))
    sends = {d["role"]: d.get("send") for d in out["devices"]}
    assert sends["desk"] == ["param:output.dim"] and sends["out"] is None


def test_a_layer_no_port_named_keeps_its_wire_and_a_switch_is_seen_through_for_the_blend():
    src = old(
        ("scene", "output.all.image"), LAYER, ("hands.1.layer", "switch.1.in1"),
        ("switch.1", "output.all.hands"), ("hands.2", "hands.2.layer.hands"),
        nodes=[{"kind": "hands", "laid": "add"}, {"kind": "hands", "instance": 2},
               {"kind": "switch"}])
    notes: list[str] = []
    step = outputports.loadable(copy.deepcopy(src), notes)
    assert ("hands.2", "hands.2.layer.hands") in wires(step)
    assert not any("hands.2" in n for n in notes)
    assert blends(step) == {"composite.1": "add"}
    # each layer a scene of its own: hands 2's keeps its hands, the switch its scene
    doc, _ = lifted(src)
    assert {("hands.2", "scene.3.geometry"), ("scene.2", "switch.1.in1"),
            ("switch.1", "composite.1.over")} <= wires(doc)
    assert blends(doc) == {"composite.1": "add"}


def test_a_cut_on_a_gone_port_goes_from_a_file_with_no_graph():
    doc = {"schema": OLD, "name": "bare", "values": {},
           "bus": {"cut": [{"from": "output.all.hands", "to": "output.2.hands"}]}}
    got = loadables.migrate(copy.deepcopy(doc)).doc
    assert "bus" not in got and not outputports.owed(got)


def test_a_screen_that_showed_the_hands_alone_is_said_with_nothing_to_rewrite(tmp_path):
    (tmp_path / config.FILE).write_text("[[output.screens]]\npicture = false\n")
    said = machine.said_of_config(tmp_path)
    assert len(said) == 1 and "picture = false" in said[0]
    assert machine.said_of_config(tmp_path / "nowhere") == []
