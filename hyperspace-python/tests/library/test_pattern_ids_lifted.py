"""The faces pattern node is `pattern.1` and its params `pattern.1.<key>`: a
`/18` loadable patch, a `patch/9`, a `bindings/8` table, a device's send and an
install file's layout are lifted by the tool; the app reads only the lifted
form and refuses the older one in words."""

from __future__ import annotations

import pytest

from hyperspace import graph as G
from hyperspace import patches, routing, schema, view
from hyperspace.params import NODE_PARAMS, part_of_id
from tools.migration import bindings, fragments, loadables, machine, patternids, shows


def _eighteen(**over):
    doc = {"schema": "hyperspace.loadable/18", "name": "t",
           "values": {"view.pattern": 3, "view.pattern_mix": 0.5, "view.media_mode": 2,
                      "view.media_alpha": 0.4, "pattern.mod.3": 1.5, "shape.1.faces": True},
           "routes": [{"source": "lane:0", "target": "pattern.mod.0", "op": "push",
                       "value": 0.35},
                      {"source": "lfo:1", "target": "view.media_rate", "op": "push"}],
           "desk": [{"source": "cc:0:51", "target": "view.pattern_mix", "op": "abs"}],
           "macros": {"macro.1": {"label": "m", "subs": [
               {"base": "view.media_scale", "from": 0.1, "to": 1.0},
               {"depth": {"source": "lane:1", "target": "pattern.mod.1"},
                "from": 0.0, "to": 1.0}]}},
           "layout": {"render:pattern": [1, 2], "render:scene": [3, 4]},
           "graph": {"frame": "wired", "nodes": [{"kind": "channel", "channel": "a"}],
                     "wires": [{"from": "shape.1", "to": "scene.geometry"},
                               {"from": "pattern", "to": "shape.1.faces"},
                               {"from": "channel.a", "to": "pattern.media"},
                               {"from": "scene", "to": "output.all.image"}],
                     "keys": ["pattern"]}}
    return {**doc, **over}


def test_an_eighteen_names_the_pattern_and_its_params():
    got = loadables.migrate(_eighteen())
    out = got.doc
    assert out["schema"] == schema.SAVE_SCHEMA == "hyperspace.loadable/19"
    assert out["values"] == {"pattern.1.mode": 3, "pattern.1.mix": 0.5,
                             "pattern.1.media_path": 2, "pattern.1.media_alpha": 0.4,
                             "pattern.1.mod.3": 1.5, "shape.1.faces": True}
    assert [r["target"] for r in out["routes"]] == ["pattern.1.mod.0", "pattern.1.media_rate"]
    assert out["desk"][0]["target"] == "pattern.1.mix"
    subs = out["macros"]["macro.1"]["subs"]
    assert subs[0]["base"] == "pattern.1.media_scale"
    assert subs[1]["depth"]["target"] == "pattern.1.mod.1"
    assert out["layout"] == {"render:pattern.1": [1, 2], "render:scene": [3, 4]}
    pairs = [(w["from"], w["to"]) for w in out["graph"]["wires"]]
    assert ("pattern.1", "shape.1.faces") in pairs and ("channel.a", "pattern.1.media") in pairs
    assert out["graph"]["keys"] == ["pattern.1"]
    assert G.read_graph(out["graph"]).notes == ()
    assert got.notes == []
    # once lifted, the step changes nothing
    assert patternids.loadable(out) is out
    assert loadables.migrate(out).doc == out


def test_an_eighteen_with_no_pattern_node_drops_its_values_and_says_so():
    doc = _eighteen(graph={"frame": "wired", "nodes": [],
                           "wires": [{"from": "shape.1", "to": "scene.geometry"},
                                     {"from": "scene", "to": "output.all.image"}]})
    got = loadables.migrate(doc)
    assert got.doc["values"] == {"shape.1.faces": True}
    assert got.notes == [patternids.NO_PATTERN_DROPPED.format(
        ids="pattern.1.mode, pattern.1.mix, pattern.1.media_path, pattern.1.media_alpha, "
            "pattern.1.mod.3", node="pattern.1")]
    # (its rows stay, named as today: dormant while there is no pattern node)
    assert got.doc["desk"][0]["target"] == "pattern.1.mix"


def test_a_patch_nine_names_the_pattern_in_its_wires_ports_and_rows():
    doc = {"schema": "hyperspace.patch/9", "name": "p", "nodes": [{"kind": "pattern"}],
           "wires": [{"from": "pattern", "to": "acid.1.image"}],
           "values": {"view.pattern": 2, "pattern.mod.7": 0.5},
           "routes": [{"source": "lfo:1", "target": "view.media_amp", "op": "push"}],
           "ports": [{"id": "out", "type": "image", "from": "pattern", "was": "shape.1.faces"},
                     {"id": "in", "type": "image", "to": "pattern.media", "was": "channel.a",
                      "before": "pattern"}],
           "layout": {"render:pattern": [0, 0]}}
    notes: list[str] = []
    out = fragments.forward(doc, None, notes)
    assert out["schema"] == patches.SCHEMA == "hyperspace.patch/10"
    assert out["nodes"] == [{"kind": "pattern"}]
    assert out["wires"] == [{"from": "pattern.1", "to": "acid.1.image"}]
    assert out["values"] == {"pattern.1.mode": 2, "pattern.1.mod.7": 0.5}
    assert out["routes"][0]["target"] == "pattern.1.media_amp"
    assert out["ports"] == [
        {"id": "out", "type": "image", "from": "pattern.1", "was": "shape.1.faces"},
        {"id": "in", "type": "image", "to": "pattern.1.media", "was": "channel.a",
         "before": "pattern.1"}]
    assert out["layout"] == {"render:pattern.1": [0, 0]}
    assert notes == []
    assert fragments.forward(out) == out


def test_a_group_patch_keeps_the_patterns_values_only_in_the_pattern_group():
    view_doc = {"schema": "hyperspace.patch/9", "name": "v", "group": "view",
                "values": {"view.pattern": 4, "view.instances": 3}}
    notes: list[str] = []
    out = fragments.forward(view_doc, None, notes)
    assert out["values"] == {"view.instances": 3}
    assert notes == [patternids.VIEW_GROUP_DROPPED.format(ids="pattern.1.mode")]
    pattern_doc = {"schema": "hyperspace.patch/9", "name": "q", "group": "pattern",
                   "values": {"pattern.mod.2": 1.2}}
    assert fragments.forward(pattern_doc)["values"] == {"pattern.1.mod.2": 1.2}


def test_a_bindings_eight_names_the_patterns_params_and_nothing_else():
    doc = {"schema": "hyperspace.bindings/8", "profile": "apc40",
           "bindings": [{"source": "cc:0:51", "target": "view.pattern_mix", "op": "abs"},
                        {"source": "param:pattern.mod.0", "target": "b:0", "op": "abs"},
                        {"source": "key:Z", "target": "shape.1.reset", "op": "fire"}]}
    out, notes = bindings.migrate(doc)
    assert out["schema"] == routing.SCHEMA == "hyperspace.bindings/9"
    rows = [(r["source"], r["target"]) for r in out["bindings"]]
    assert rows == [("cc:0:51", "pattern.1.mix"), ("param:pattern.1.mod.0", "b:0"),
                    ("key:Z", "shape.1.reset")]
    assert ("renamed cc:0:51 → view.pattern_mix to cc:0:51 → pattern.1.mix "
            "(the faces pattern's params)") in notes
    assert routing.refusal(out) is None
    assert bindings.migrate(out)[0] == out


def test_a_devices_send_and_an_install_layout_name_the_pattern_by_today_ids():
    new, notes = machine.config_text('[[devices]]\nkind = "bridge"\nrole = "b"\n'
                                     'send = ["param:view.pattern", "param:pattern.mod.4"]\n')
    assert '"param:pattern.1.mode", "param:pattern.1.mod.4"' in new
    assert len(notes) == 2
    doc = {"schema": "devices/1",
           "devices": [{"kind": "bridge", "role": "b", "send": "param:view.media_mode"}]}
    got = machine.devices_doc(doc)
    assert got is not None and got["devices"][0]["send"] == "param:pattern.1.media_path"
    install = {"schema": shows.INSTALL_SCHEMA, "layout": {"render:pattern": [5, 6]}}
    got = shows.install_tidy(install)
    assert got is not None and got["layout"] == {"render:pattern.1": [5, 6]}
    assert shows.install_tidy(got) is None


def test_the_app_reads_no_eighteen_and_no_old_pattern_id():
    assert "tools/migrate_library.py" in schema.refusal({"schema": "hyperspace.loadable/18"},
                                                        where="t")
    with pytest.raises(ValueError, match="run tools/migrate_library.py"):
        patches.forward({"schema": "hyperspace.patch/9", "name": "p"})
    assert "hyperspace.bindings/9" in routing.refusal({"schema": "hyperspace.bindings/8",
                                                       "bindings": []})
    spec = G.read_graph({"frame": "wired",
                         "wires": [{"from": "pattern", "to": "shape.1.faces"}]})
    assert any("no node 'pattern'" in n for n in spec.notes), spec.notes
    for old in ("view.pattern", "view.pattern_mix", "view.media_alpha", "view.media_mode",
                "pattern.mod.0", "pattern.mod.7"):
        assert view.before_id_rule(old), old
    for new in ("pattern.1.mode", "pattern.1.mix", "pattern.1.media_path", "pattern.1.mod.0"):
        assert not view.before_id_rule(new), new
    b = routing.Binding("param:view.pattern", "b:0", "abs")
    assert "old id" in routing.sink_refusal(b)


def test_a_frame_holds_one_faces_pattern():
    spec = G.read_graph({"frame": "wired",
                         "wires": [{"from": "pattern.2", "to": "shape.1.faces"}]})
    assert G.ONE_PATTERN.format(name="pattern.2") in " ".join(spec.notes), spec.notes
    spec = G.read_graph({"frame": "wired", "nodes": [{"kind": "pattern"}]})
    assert spec.notes == () and spec.frame_nodes == (G.PatternAt(),)
    assert G.PatternAt().name == view.PATTERN == "pattern.1"


def test_the_patterns_params_are_the_patchs_read_off_their_id():
    assert view.node_owner("pattern.1.mod.3") == view.PATTERN
    assert view.node_owner("pattern.1.media_alpha") == view.PATTERN
    assert part_of_id("pattern.1.mode") == part_of_id("pattern.1.mod.0") == "patch"
    assert NODE_PARAMS["pattern"].keys[:2] == ("mode", "mix")


def test_an_old_wired_frame_lifts_its_pattern_through_the_older_steps():
    """A `/7` wired frame names the pattern bare: the older steps read it as
    the pattern node (the legacy wired reader), and the lift names it
    `pattern.1`, its media port `pattern.1.media`."""
    doc = {"schema": "hyperspace.preset/7", "name": "t", "values": {"view.pattern": 1},
           "graph": {"frame": "wired", "nodes": [],
                     "wires": [{"from": "shape", "to": "scene.geometry"},
                               {"from": "pattern", "to": "acid.1.image"},
                               {"from": "acid.1", "to": "shape.faces"},
                               {"from": "channel.a", "to": "pattern.media"},
                               {"from": "scene", "to": "output.all.image"}]}}
    got = loadables.migrate(doc)
    pairs = [(w["from"], w["to"]) for w in got.doc["graph"]["wires"]]
    assert ("pattern.1", "acid.1.image") in pairs and ("acid.1", "shape.1.faces") in pairs
    assert ("channel.a", "pattern.1.media") in pairs
    assert G.read_graph(got.doc["graph"]).notes == ()
    assert got.doc["values"] == {"pattern.1.mode": 1}


def test_an_old_sections_loop_through_the_patterns_media_is_found_under_one_name():
    """An unwired section's wire from the scene into the pattern's media
    makes a loop through the faces once the frame draws the pattern on them:
    the lift leaves it out and says so in today's names."""
    doc = {"schema": "hyperspace.preset/5", "name": "t", "values": {},
           "graph": {"wires": [{"from": "frame", "to": "fx.image"},
                               {"from": "scene", "to": "pattern.media"}]}}
    got = loadables.migrate(doc)
    pairs = [(w["from"], w["to"]) for w in got.doc["graph"]["wires"]]
    assert ("pattern.1", "shape.1.faces") in pairs
    assert ("scene", "pattern.1.media") not in pairs
    assert any(n.startswith("wire scene → pattern.1.media — ") and "loop" in n
               for n in got.notes), got.notes
    assert G.read_graph(got.doc["graph"]).notes == ()
