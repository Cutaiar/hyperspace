"""The faces pattern node is `pattern.1` and its params `pattern.1.<key>`: a
`/18` loadable patch, a `patch/9`, a `bindings/8` table, a device's send and an
install file's layout are lifted by the tool; the app reads only the lifted
form and refuses the older one in words."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from hyperspace import graph as G
from hyperspace import patches, routing, schema, view
from hyperspace.library import Library
from hyperspace.params import NODE_PARAMS, part_of_id
from tools.migration import (
    analyzerids,
    analyzernodes,
    bindings,
    fragments,
    loadables,
    machine,
    patternids,
    shows,
)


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


# the later steps' notes: the two rows' bare lanes as the `analyzer`'s, and
# the analyzer node they read added
LANES_MOVED = [*(analyzerids.MOVED.format(old=f"lane:{i}", new=f"lane@analyzer:{i}",
                                          who=analyzerids.DEFAULT) for i in (0, 1)),
               analyzernodes.ADDED.format(who="analyzer", source="audio", taps=[[1, 1.0]])]


def test_an_eighteen_names_the_pattern_and_its_params():
    got = loadables.migrate(_eighteen())
    out = got.doc
    assert out["schema"] == schema.SAVE_SCHEMA == "hyperspace.loadable/27"
    assert out["values"] == {"pattern.1.mode": 3, "pattern.1.mix": 0.5,
                             "pattern.1.media_path": 2, "pattern.1.media_alpha": 0.4,
                             "pattern.1.mod.3": 1.5, "shape.1.faces": True}
    assert [r["target"] for r in out["routes"]] == ["pattern.1.mod.0", "pattern.1.media_rate"]
    assert out["desk"][0]["target"] == "pattern.1.mix"
    subs = out["macros"]["macro.1"]["subs"]
    assert subs[0]["base"] == "pattern.1.media_scale"
    assert subs[1]["depth"]["target"] == "pattern.1.mod.1"
    assert {k: v for k, v in out["layout"].items() if k != "analyzer:analyzer"} == {
        "render:pattern.1": [1, 2], "render:scene": [3, 4]}
    pairs = [(w["from"], w["to"]) for w in out["graph"]["wires"]]
    assert ("pattern.1", "shape.1.faces") in pairs and ("channel.a", "pattern.1.media") in pairs
    assert out["graph"]["keys"] == ["pattern.1"]
    assert G.read_graph(out["graph"]).notes == ()
    assert got.notes == LANES_MOVED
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
            "pattern.1.mod.3", node="pattern.1"), *LANES_MOVED]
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
    assert out["schema"] == patches.SCHEMA == "hyperspace.patch/17"
    assert out["nodes"] == [{"kind": "pattern"}]
    assert out["wires"] == [{"from": "pattern.1", "to": "acid.1.slot.1.image"}]
    assert out["values"] == {"pattern.1.mode": 2, "pattern.1.mod.7": 0.5}
    assert out["routes"][0]["target"] == "pattern.1.media_amp"
    assert out["ports"] == [
        {"id": "out", "type": "image", "from": "pattern.1", "was": "shape.1.faces"},
        {"id": "in", "type": "image", "to": "pattern.1.media", "was": "channel.a",
         "before": "pattern.1"}]
    assert out["layout"] == {"render:pattern.1": [0, 0]}
    assert notes == []
    assert fragments.forward(out) == out


def test_a_group_patch_moves_the_values_another_group_holds_into_that_groups_patch():
    view_doc = {"schema": "hyperspace.patch/9", "name": "v", "note": "n", "group": "view",
                "values": {"view.pattern": 4, "view.bright": 0.7}}
    notes: list[str] = []
    out, moved = fragments.split(view_doc, None, notes)
    assert out["values"] == {"shape.1.bright": 0.7}
    said = ("pattern.1.mode from the view group's patch 'v'. Recalling it sets pattern.1.mode "
            "and puts the pattern group's other settings back to their defaults.")
    assert moved == [{"schema": patches.SCHEMA, "name": "v", "note": f"{said} n",
                      "group": "pattern", "values": {"pattern.1.mode": 4}}]
    # (a group patch replaces its group: the tool says what recalling it does)
    assert notes == [patternids.GROUP_MOVED.format(ids="pattern.1.mode", src="view",
                                                   dst="pattern", name="v")]
    assert notes[0].endswith("Recalling it sets pattern.1.mode and puts the pattern group's "
                             "other settings back to their defaults.")
    assert fragments.split(out) == (out, [])
    # the faces map was the fx group's before the shape's ids, the view group's now
    fx_doc = {"schema": "hyperspace.patch/9", "name": "m", "group": "fx",
              "values": {"shape.1.face_map": 1}}
    out, moved = fragments.split(fx_doc)
    assert out["values"] == {} and moved[0]["group"] == "view"
    assert moved[0]["values"] == {"shape.1.face_map": 1}
    assert moved[0]["note"] == fragments.moved_note("fx", "view", "m", {"shape.1.face_map": 1})
    assert "the view group's other settings back to their defaults" in moved[0]["note"]
    pattern_doc = {"schema": "hyperspace.patch/9", "name": "q", "group": "pattern",
                   "values": {"pattern.mod.2": 1.2}}
    assert fragments.split(pattern_doc) == (
        {**pattern_doc, "schema": patches.SCHEMA, "values": {"pattern.1.mod.2": 1.2}}, [])


def _tool():
    tools = Path(__file__).resolve().parents[2] / "tools"
    spec = importlib.util.spec_from_file_location("migrate_library_patterns",
                                                  tools / "migrate_library.py")
    tool = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = tool
    spec.loader.exec_module(tool)
    return tool


def test_a_librarys_view_and_fx_presets_recall_their_moved_values_from_their_new_groups(
        tmp_path):
    """The tool over a library: a view module preset and a view patch lose
    the faces pattern's values to pattern group patches of their names (the
    pattern group's own patch of that name kept, the moved one beside it
    under a free name, said), an fx patch loses its faces map to a view
    patch; each of them recalls what the old file stored."""
    from support.params import make

    (tmp_path / "view").mkdir()
    (tmp_path / "view" / "look.json").write_text(json.dumps({
        "schema": "hyperspace.preset/1", "name": "look", "group": "view",
        "values": {"view.pattern": 4, "view.pattern_mix": 0.3, "view.media_mode": 2,
                   "view.bright": 0.7}}))
    for group, name, values in (("view", "glow", {"view.pattern": 6, "view.bright": 0.6}),
                                ("fx", "map", {"shape.1.face_map": 1})):
        (tmp_path / "patches" / group).mkdir(parents=True, exist_ok=True)
        (tmp_path / "patches" / group / f"{name}.json").write_text(json.dumps({
            "schema": "hyperspace.patch/9", "name": name, "group": group, "values": values}))
    (tmp_path / "patches" / "pattern").mkdir()
    (tmp_path / "patches" / "pattern" / "glow.json").write_text(json.dumps({
        "schema": patches.SCHEMA, "name": "glow", "group": "pattern",
        "values": {"pattern.1.mode": 9}}))
    tool = _tool()
    try:
        todo, said = tool.group_plan(tmp_path)
        assert tool.group_write(todo) == []
    finally:
        del sys.modules["migrate_library_patterns"]
    assert any("'glow (from view)'" in w for w in said), said
    reg = make(tmp_path)[0]              # (the faces pattern node declared, as a graph holding it)
    lib = Library(tmp_path, period=0.0)
    lib.attach(reg)
    lib.load("view", "look")
    lib.load("pattern", "look")
    assert reg["shape.1.bright"].value == pytest.approx(0.7)
    assert (reg["pattern.1.mode"].value, reg["pattern.1.mix"].value,
            reg["pattern.1.media_path"].value) == (4, pytest.approx(0.3), 2)
    lib.load("pattern", "glow")                        # the pattern group's own, kept
    assert reg["pattern.1.mode"].value == 9
    lib.load("pattern", "glow (from view)")
    assert reg["pattern.1.mode"].value == 6
    lib.load("view", "map")
    assert reg["shape.1.face_map"].value == 1


def _view_preset(root: Path, stem: str, name: str, values: dict) -> Path:
    (root / "view").mkdir(exist_ok=True)
    path = root / "view" / f"{stem}.json"
    path.write_text(json.dumps({"schema": "hyperspace.preset/1", "name": name,
                                "group": "view", "values": values}))
    return path


def test_a_companion_that_is_not_written_leaves_its_source_unmigrated_and_says_where(
        tmp_path, monkeypatch):
    """A write failure on a file the migration makes is said by that file's
    path, its source preset is neither moved nor rewritten, and the run says
    something is left (so the tool's status is a failure)."""
    src = _view_preset(tmp_path, "look", "look", {"view.pattern": 4, "view.bright": 0.7})
    before = src.read_bytes()
    tool = _tool()
    try:
        todo, _said = tool.group_plan(tmp_path)
        made = [(s, d) for s, d, _ in todo if isinstance(s, tool.Made)]
        assert [(s.of, d.parent.name) for s, d in made] == [(src, "pattern")]
        real = tool.write

        def refuse(path, data):
            if path.parent.name == "pattern":
                raise OSError("disk full")
            real(path, data)
        monkeypatch.setattr(tool, "write", refuse)
        said = tool.group_write(todo)
    finally:
        del sys.modules["migrate_library_patterns"]
    dest = made[0][1]
    assert said == [f"{dest}: not written — disk full; {src} left as it is"]
    assert src.read_bytes() == before and not dest.exists()
    assert not (tmp_path / "patches" / "view" / "look.json").exists()
    assert not list((tmp_path / "patches").rglob(".migrate-*"))


def test_a_companion_is_never_named_by_a_name_its_group_lists_already(tmp_path):
    """A preset's listed name is its document's: a pattern patch filed as
    `look-v2.json` but named `look` takes the name, so the companion of a
    view preset named `look` (filed under another stem) is `look (from
    view)`, and that name recalls the moved values."""
    from support.params import make

    _view_preset(tmp_path, "My Look Final", "look", {"view.pattern": 4, "view.bright": 0.7})
    (tmp_path / "patches" / "pattern").mkdir(parents=True)
    (tmp_path / "patches" / "pattern" / "look-v2.json").write_text(json.dumps({
        "schema": patches.SCHEMA, "name": "look", "group": "pattern",
        "values": {"pattern.1.mode": 9}}))
    tool = _tool()
    try:
        todo, said = tool.group_plan(tmp_path)
        assert tool.group_write(todo) == []
    finally:
        del sys.modules["migrate_library_patterns"]
    assert any("'look (from view)'" in w for w in said), said
    reg = make(tmp_path)[0]
    lib = Library(tmp_path, period=0.0)
    lib.attach(reg)
    lib.load("pattern", "look")
    assert reg["pattern.1.mode"].value == 9
    lib.load("pattern", "look (from view)")
    assert reg["pattern.1.mode"].value == 4
    lib.load("view", "look")
    assert reg["shape.1.bright"].value == pytest.approx(0.7)


def test_a_companion_never_writes_over_anything_at_its_path_or_a_patch_of_any_case(tmp_path):
    """Whatever stands at a candidate path is kept, though no scan lists it
    (a dangling link here; a case alias on a case-blind volume), and a
    patch whose extension is `.JSON` reserves its name."""
    _view_preset(tmp_path, "look", "look", {"view.pattern": 4})
    _view_preset(tmp_path, "glow", "glow", {"view.pattern": 5})
    folder = tmp_path / "patches" / "pattern"
    folder.mkdir(parents=True)
    (folder / "look.json").symlink_to(tmp_path / "nowhere.json")
    (folder / "Glow.JSON").write_text(json.dumps({
        "schema": patches.SCHEMA, "name": "glow", "group": "pattern",
        "values": {"pattern.1.mode": 9}}))
    tool = _tool()
    try:
        todo, said = tool.group_plan(tmp_path)
        assert tool.group_write(todo) == []
    finally:
        del sys.modules["migrate_library_patterns"]
    made = sorted(d.name for s, d, _ in todo if isinstance(s, tool.Made))
    assert made == ["glow-from-view.json", "look-from-view.json"]
    assert (folder / "look.json").is_symlink() and not (folder / "look.json").exists()
    assert json.loads((folder / "Glow.JSON").read_text())["values"] == {"pattern.1.mode": 9}
    assert any("'look (from view)'" in w for w in said) and any(
        "'glow (from view)'" in w for w in said), said


def test_a_keyed_patterns_black_is_clear_keeps_its_values_rows_and_sources(tmp_path):
    from hyperspace import headless

    doc = _eighteen(values={"pattern.key.level": 0.8, "pattern.key.invert": True},
                    routes=[], macros={},
                    desk=[{"source": "cc:0:52", "target": "pattern.key.level", "op": "abs"}])
    got = loadables.migrate(doc)
    assert got.doc["graph"]["keys"] == ["pattern.1"]
    assert got.doc["values"] == {"pattern.1.key.level": 0.8, "pattern.1.key.invert": True}
    assert got.doc["desk"][0]["target"] == "pattern.1.key.level"
    app = headless.make_app(tmp_path)
    assert app.loaded_patch.load_doc(got.doc) == []
    assert app.reg["pattern.1.key.level"].value == pytest.approx(0.8)
    assert app.reg["pattern.1.key.invert"].value is True
    assert any(b.target == "pattern.1.key.level" for b in app.router.table.desk())
    rows, _ = bindings.migrate({"schema": "hyperspace.bindings/8", "profile": "apc40",
                                "bindings": [{"source": "param:pattern.key.soft",
                                              "target": "b:0", "op": "abs"}]})
    assert rows["bindings"][0]["source"] == "param:pattern.1.key.soft"
    assert view.before_id_rule("pattern.key.level")
    assert patternids.rename("pattern.key") == "pattern.1.key"


def test_a_bindings_eight_names_the_patterns_params_and_nothing_else():
    doc = {"schema": "hyperspace.bindings/8", "profile": "apc40",
           "bindings": [{"source": "cc:0:51", "target": "view.pattern_mix", "op": "abs"},
                        {"source": "param:pattern.mod.0", "target": "b:0", "op": "abs"},
                        {"source": "key:Z", "target": "shape.1.reset", "op": "fire"}]}
    out, notes = bindings.migrate(doc)
    assert out["schema"] == routing.SCHEMA == "hyperspace.bindings/15"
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
    assert "hyperspace.bindings/15" in routing.refusal({"schema": "hyperspace.bindings/8",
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


def test_a_frame_holds_any_number_of_faces_patterns():
    spec = G.read_graph({"frame": "wired",
                         "wires": [{"from": "pattern.2", "to": "shape.1.faces"}]})
    assert spec.notes == ()
    spec = G.read_graph({"frame": "wired", "nodes": [{"kind": "pattern"},
                                                     {"kind": "pattern", "instance": 3}]})
    assert spec.notes == () and spec.frame_nodes == (G.PatternAt(), G.PatternAt(3))
    assert G.PatternAt().name == view.PATTERN == "pattern.1"
    assert G.PatternAt(3).name == "pattern.3"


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
    assert ("pattern.1", "acid.1.slot.1.image") in pairs and ("acid.1.slot.1", "shape.1.faces") in pairs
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
