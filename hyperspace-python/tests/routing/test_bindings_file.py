# ruff: noqa: F811 — the fixture `learn_rig` is support.pad_learn's, taken as an argument
"""bindings.json: the meta controller's rows only, a ``hyperspace.bindings/6``
read as it is, and anything else refused in words and left untouched."""

import json
import re
from pathlib import Path

import pytest
from support.pad_learn import rig as learn_rig  # noqa: F401
from support.routing import rig

from hyperspace import apc40, routing, tempo
from hyperspace.midi import MidiIO
from hyperspace.params import DEPTH_TAPER, DEPTH_UNIT, UNITS_KEY
from hyperspace.routing import (
    SCHEMA,
    Binding,
    Bindings,
    MetaTable,
    Router,
    bindings_path,
)
from hyperspace.routing_sources import Sources
from tools.migration.retaper import fx_files, retaper_depths

from ._3 import meta_rows

# ---------------------------------------------------------------- the file holds the meta rows


def test_two_decks_share_the_meta_rows_by_reference():
    a = Bindings.factory()
    s = a.meta_table
    assert isinstance(s, MetaTable) and s.tables == [a]
    b = Bindings([Binding("hand:7", "shape.1.speed", "push", 0.3)], meta_table=s)
    assert b.meta_table is s and s.tables == [a, b]
    shared = [x for x in a.bindings if x.op not in ("push", "position") and x.layer != "preset"]
    assert all(any(y is x for y in b.bindings) for x in shared)
    assert b.routes() and not a.routes()
    assert not [x for x in b.bindings if x.is_midi and x.layer == "preset"]
    key = Binding("key:F9", "shape.1.lines", "toggle")
    a.bind(key, write=False)
    assert any(x is key for x in b.bindings)
    a.set_layer("global")
    assert b.layer == "global" and b.layer_serial == a.layer_serial
    b.slew = 0.1
    assert a.slew == 0.1 and s.slew == 0.1
    assert a.to_json() == s.to_json() == {**b.to_json()}
    src = Sources()
    src.follow(a)
    src.follow(b)
    assert src.tables == [s]
    a.remove(key)
    assert not any(x is key for x in b.bindings)


def test_bindings_json_holds_only_the_meta_controllers_rows_one_per_line(tmp_path):
    path = bindings_path(tmp_path)
    assert path == tmp_path / "bindings.json"
    assert bindings_path() == Path("bindings.json")
    # a load of a file not yet there is a meta table on that path
    fresh = Bindings.load(path)
    assert isinstance(fresh.meta_table, MetaTable) and fresh.meta_table.path == path
    r = rig(tmp_path=tmp_path, full=True)
    t = Bindings.factory(path=path)
    assert t.meta_table.path == path
    n = len(t.bindings)
    meta = [b for b in t.bindings if routing.is_meta_row(b)]
    Router(r.reg, t)
    t.set_routes([Binding("hand:7", "shape.1.bright", "position"),
                  Binding("lane@analyzer:2", "shape.1.bright", "push", 0.4)])
    t.set_macros({"macro.3": {"label": "Heat",
                              "subs": [{"base": "shape.1.speed", "from": 0.2, "to": 0.8}]}})
    r.reg["macro.3"].set_value(0.25)
    t.bind(Binding("cc:0:99", "view.zoom", "abs"))               # a meta row: the file
    bound = json.loads(path.read_text())                          # the bind wrote it
    assert {"source": "cc:0:99", "target": "view.zoom", "op": "abs"} in bound["bindings"]
    assert set(bound) == {"schema", "profile", "bindings", "units"}
    t.write()
    text = path.read_text()
    # one row per line, the meta controller's controls only
    assert text.count("\n  {") == len(meta) + 1 < n + 1
    doc = json.loads(text)
    assert doc["schema"] == SCHEMA
    assert set(doc) == {"schema", "profile", "bindings", "units"}
    assert all(routing.is_meta_row(Binding.from_json(d)) for d in doc["bindings"])
    assert {"source": "cc:0:99", "target": "view.zoom", "op": "abs"} in doc["bindings"]
    assert all(d.get("op") not in ("push", "position") for d in doc["bindings"])
    assert not any(d.get("layer") == "preset" for d in doc["bindings"])
    # a reload is the same meta rows, and a restart lands nothing from the file
    r2 = rig(tmp_path=tmp_path, full=True)
    again = Bindings.load(path)
    Router(r2.reg, again)
    assert again.to_json() == t.to_json() and again.profile == "apc40" and not again.error
    assert again.routes() == [] and again.desk() == []
    assert again.macros == {}
    assert r2.reg["macro.3"].value == 1.0
    # a file that won't parse falls back to the factory table, reported
    factory = Bindings.factory().to_json()
    path.write_text("{not json")
    broken = Bindings.load(path)
    assert broken.error.startswith("bindings:") and broken.to_json() == factory
    assert path.read_text() == "{not json"


def test_a_learn_on_one_view_lands_in_bindings_json(tmp_path):
    class Quiet:                 # a port that never speaks
        def iter_pending(self):
            return iter(())

        def send(self, msg):
            pass

    t = Bindings.factory(path=bindings_path(tmp_path))
    m = MidiIO(rig(tmp_path=tmp_path, full=True).reg, t, inp=Quiet(), out=Quiet())
    assert m.bindings and all(b.is_midi for b in m.bindings)
    m.table.bind(Binding("cc:0:99", "view.zoom", "abs"))
    assert m.table.for_param("view.zoom").number == 99
    again = Bindings.load(bindings_path(tmp_path))
    assert again.for_param("view.zoom").source == "cc:0:99"
    assert again.of("key") and again.mods() == []
    # a meta row (no layer: invariant) is edited in bindings.json, not
    # unbound from the panel
    m.unbind("view.zoom")
    assert m.learner.refused and m.table.for_param("view.zoom").source == "cc:0:99"
    assert Bindings.load(bindings_path(tmp_path)).for_param("view.zoom").source == "cc:0:99"


# ---------------------------------------------------------------- anything else is refused


ROW = {"source": "key:F9", "target": "shape.1.lines", "op": "toggle"}


@pytest.mark.parametrize(("doc", "words"), [
    ({"schema": "hyperspace.bindings/15", "bindings": []}, "unknown schema"),
    ({"schema": "hyperspace.bindings/3", "bindings": [ROW]},
     ("is a hyperspace.bindings/3 file: this build reads hyperspace.bindings/14 only — run "
      "tools/migrate_library.py")),
    ({"bindings": [ROW]}, "is a schema-less file"),
    ({"schema": SCHEMA, "pad_layout": "newest", "bindings": [ROW]},
     "an earlier build wrote it"),
    ({"schema": SCHEMA, "macros": {}, "bindings": [ROW]}, "a loadable patch's macros"),
    ({"schema": SCHEMA, "bindings": [{"source": "lane@analyzer:0", "target": "shape.1.bright",
                                      "op": "push", "value": 0.3}]},
     "lane@analyzer:0 → shape.1.bright (push) is a loadable patch's row"),
    ({"schema": SCHEMA, "bindings": [{"source": "cc:0:7", "target": "view.zoom", "op": "abs",
                                      "layer": "preset"}]}, "a loadable patch's row"),
    ({"schema": SCHEMA, "bindings": [{"source": "key:S", "target": routing.SAVE_PARAM,
                                      "op": "toggle"}]}, "takes only a momentary row"),
    ({"schema": SCHEMA, "bindings": [{"source": "key:S", "target": "view.zoom", "op": "toggle",
                                      "scale": "macro.1"}]}, "which is no shared meta param"),
    ({"schema": SCHEMA, "bindings": [{"param": "view.zoom", "kind": "cc", "number": 7}]},
     "a row that is no source → target"),
], ids=["newer", "older", "unnumbered", "pad-layout", "macros", "performer", "patch-layer",
        "latch", "scale", "midi-map-row"])
def test_anything_but_a_current_table_is_refused_in_words_and_left_untouched(tmp_path, doc,
                                                                             words):
    path = bindings_path(tmp_path)
    text = json.dumps(doc)
    path.write_text(text)
    t = Bindings.load(path)
    assert words in t.error and t.said == t.error and t.refused
    assert t.to_json()["bindings"] == Bindings.factory().to_json()["bindings"]
    with pytest.raises(ValueError, match=re.escape(words)):
        Bindings.from_json(doc)
    # nothing the session does writes over it
    t.bind(Binding("cc:0:99", "view.zoom", "abs"))
    t.write()
    assert path.read_text() == text


def test_a_saved_table_carries_the_units_marker_and_the_tool_converts_an_unmarked_one():
    row = {"source": "note:0:53", "target": "warp.1.amount", "op": "set", "value": 0.5}
    data = {"schema": SCHEMA, "profile": "apc40", "bindings": [dict(row)]}
    t = Bindings.from_json(data)
    got = next(b for b in t.bindings if b.target == "warp.1.amount")
    assert not t.notes and got.value == 0.5                 # read as it is
    assert t.to_json()[UNITS_KEY] == {DEPTH_UNIT: DEPTH_TAPER}
    assert '"units": {"fx.depth": "taper"}' in t.dumps()
    assert json.loads(routing.FACTORY_FILE.read_text())[UNITS_KEY] == {DEPTH_UNIT: DEPTH_TAPER}
    # an unmarked table is the migration tool's: its depth measured along the taper
    out, moved = retaper_depths(data, fx_files())
    assert out[UNITS_KEY] == {DEPTH_UNIT: DEPTH_TAPER} and len(moved) == 1
    assert out["bindings"][0]["value"] != 0.5
    assert retaper_depths(out, fx_files()) == (out, [])
    # an older table lifted by the tool has its depths measured along the tapers too
    from tools.migration import bindings as table_tool
    lifted, notes = table_tool.migrate({**data, "schema": "hyperspace.bindings/3"})
    assert lifted[UNITS_KEY] == {DEPTH_UNIT: DEPTH_TAPER}
    assert lifted["bindings"][0]["value"] == out["bindings"][0]["value"]
    assert any("warp.1.amount" in n for n in notes)


def test_a_kept_midi_map_row_is_retapered_and_a_seeded_factory_row_is_not(tmp_path,
                                                                          monkeypatch):
    from tools.migration import bindings as table_tool
    # a factory row on a retapered param, in today's units, that the lift seeds
    seeded = Binding("note:0:120", "warp.1.amount", "set", 0.5, layer="global")
    factory = routing.factory_desk("apc40")
    monkeypatch.setattr(table_tool, "factory_desk", lambda profile="apc40": [*factory, seeded])
    old = {"kind": "note", "channel": 0, "number": 53, "param": "warp.1.amount",
           "mode": "set", "value": 0.5}
    path = bindings_path(tmp_path)
    path.write_text(json.dumps({"bindings": [old]}))
    move = table_tool.plan(tmp_path)
    assert move is not None and not table_tool.write(move)
    t = Bindings.load(path)
    assert json.loads(path.read_text())[UNITS_KEY] == {DEPTH_UNIT: DEPTH_TAPER}
    assert t.to_json()[UNITS_KEY] == {DEPTH_UNIT: DEPTH_TAPER}
    got = {b.source: b.value for b in t.bindings if b.target == "warp.1.amount"}
    assert got["note:0:53"] == pytest.approx(0.9)
    assert got["note:0:120"] == 0.5


# ---------------------------------------------------------------- factory rows and the owner's


def _relearned_row_is_written_and_left(pid, source):
    def scenario(rig):
        tempo.register(rig.reg, tempo.Clock())
        rig.learn.arm(pid)
        assert rig.learn.learn_pad_button(source)
        t = Bindings.load(rig.path)
        assert [(b.target, b.op) for b in t.of("pad", "hat") if b.source == source] == [(pid, "fire")]
        assert not [n for n in t.notes if source in n]
    return scenario


@pytest.mark.parametrize("scenario", [
    *(_relearned_row_is_written_and_left(pid, source) for pid, source in (
        ("preset.list.next", "hat:E"), ("preset.list.prev", "hat:W"),
        ("tempo.tap", "pad:VIEW"), ("tempo.tap", "pad:LP"))),
], ids=["relearned-next", "relearned-prev", "relearned-back", "relearned-left-pad"])
def test_a_relearned_pad_row_stays_as_it_is(learn_rig, scenario):
    scenario(learn_rig)


def test_missing_factory_rows_are_added_only_where_free_and_never_written(tmp_path, capsys):
    over, key = f"note:0:{apc40.N_OVERDUB}", "key:HOME"
    assert (over, "preset.home", "toggle", 1.0, "clip row") in routing.APC_NEW_ROWS
    assert (key, "preset.home", "fire", 1.0) in routing.KEY_NEW_ROWS

    def write(home, *mine):
        rows = [b for b in meta_rows() if b.source not in (over, key)]
        path = bindings_path(home)
        home.mkdir()
        Bindings([*rows, *mine], path=path).write()
        return path

    path = write(tmp_path / "a")
    before = path.read_text()
    assert "preset.home" not in before
    t = Bindings.load(path)
    assert t.notes == [f"added {over} → preset.home (the APC40 map: clip row)",
                       f"added {key} → preset.home (the factory keys)"]
    assert capsys.readouterr().err == "" and path.read_text() == before
    (row,) = [b for b in t.midi() if b.source == over]
    assert (row.target, row.op, row.layer, row.feedback, row.on) \
        == ("preset.home", "toggle", None, "led", 1)
    assert t.is_invariant(Binding(over, "shape.1.points", "toggle", layer="preset"))
    (krow,) = [b for b in t.of("key") if b.source == key]
    assert (krow.target, krow.op) == ("preset.home", "fire")
    assert not list((tmp_path / "a").glob("bindings.json.bak-*"))
    # the next write holds them: the file is the factory's again, row for row
    t.write()
    after = json.loads(path.read_text())["bindings"]
    assert after.count(row.to_json()) == 1
    assert sorted(json.dumps(b, sort_keys=True) for b in after) \
        == sorted(json.dumps(b.to_json(), sort_keys=True) for b in meta_rows())
    assert Bindings.load(path).notes == []
    # the owner's own rows on OVERDUB and on Home stay, and nothing is added
    path = write(tmp_path / "b",
                 Binding(over, "shape.1.plane.ZW", "toggle", feedback="led"),
                 Binding(key, "shape.1.reset", "fire"))
    t = Bindings.load(path)
    assert t.notes == []
    assert not [b for b in t.bindings if b.target == "preset.home"]
    assert t.for_param("shape.1.plane.ZW").source == over


def test_the_tool_drops_the_number_rows_old_plane_rows_and_the_sections_take_the_keys(
        tmp_path):
    from tools.migration import bindings as lift

    old = [Binding(s, t, op) for s, t, op, _v in sorted(lift.PLANE_KEY_ROWS)]
    assert [b.source for b in old] == [f"key:{k}" for k in range(1, 7)]
    mine = Binding("key:7", "shape.1.plane.XY", "toggle")     # a plane row on another key
    tabs = {f"key:{k}": pid for k, pid, _op in routing.TAB_KEY_ROWS}
    rows = [b for b in meta_rows() if b.source not in tabs]
    doc = {"schema": "hyperspace.bindings/13", "profile": "apc40",
           "bindings": [b.to_json() for b in (*rows, *old, mine)], "units": {"depth": "taper"}}
    out, notes = lift.migrate(doc)
    assert [n for n in notes if n.startswith("removed")] == [
        f"removed {b.source} → {b.target} (the number row shows the side pane's sections)"
        for b in old]
    path = bindings_path(tmp_path)
    path.write_text(json.dumps(out))
    t = Bindings.load(path)
    got = {b.source: b.target for b in t.of("key") if b.source in tabs}
    assert got == {**tabs, "key:7": "shape.1.plane.XY"}
    assert "added key:7" not in " ".join(t.notes) and "added key:0 → ui.tab.9" in " ".join(t.notes)


def test_the_app_keeps_a_plane_row_a_current_file_holds_on_a_number_key(tmp_path):
    mine = Binding("key:1", "shape.1.plane.XY", "toggle")
    tabs = {f"key:{k}": pid for k, pid, _op in routing.TAB_KEY_ROWS}
    rows = [b for b in meta_rows() if b.source not in tabs]
    path = bindings_path(tmp_path)
    Bindings([*rows, mine], path=path).write()
    t = Bindings.load(path)
    assert [b.target for b in t.bindings if b.source == "key:1"] == ["shape.1.plane.XY"]
    assert "added key:1" not in " ".join(t.notes)


def test_a_refused_file_takes_no_learned_row_and_says_so(tmp_path):
    from support.routing import rig as registry_rig

    from hyperspace.learn import Learn
    path = bindings_path(tmp_path)
    text = json.dumps({"schema": "hyperspace.bindings/3", "bindings": []})
    path.write_text(text)
    t = Bindings.load(path)
    reg = registry_rig(tmp_path=tmp_path, full=True).reg
    learn = Learn(reg, t)
    before = [b.to_json() for b in t.bindings]
    learn.arm("shape.1.lines", "pad")
    assert not learn.learn_pad_button("pad:S")
    assert learn.refused and "bindings.json was refused at launch" in learn.last
    assert learn.learn_sink("shape.1.bright", "bridge:3") is None and learn.refused
    assert [b.to_json() for b in t.bindings] == before and path.read_text() == text


def test_no_file_but_an_old_midi_map_is_refused_and_nothing_written(tmp_path):
    path = bindings_path(tmp_path)
    (tmp_path / routing.MIDI_MAP).write_text(json.dumps({"bindings": []}))
    t = Bindings.load(path)
    assert t.refused and "run tools/migrate_library.py to read it" in t.said
    t.bind(Binding("cc:0:99", "view.zoom", "abs"))
    assert not path.exists()


def test_no_file_but_a_map_the_config_still_names_is_refused_and_nothing_written(tmp_path):
    path = bindings_path(tmp_path)
    (tmp_path / "config.toml").write_text('[midi]\nmap = "stage-map.json"\n')
    t = Bindings.load(path)
    assert not t.refused                                  # the file it names isn't there
    (tmp_path / "stage-map.json").write_text("not even json")
    t = Bindings.load(path)
    assert t.refused and "stage-map.json" in t.said and "run tools/migrate_library.py" in t.said
    t.bind(Binding("cc:0:99", "view.zoom", "abs"))
    assert not path.exists()


def test_a_map_the_config_names_that_cannot_be_looked_at_refuses_the_launch(tmp_path,
                                                                          monkeypatch):
    path = bindings_path(tmp_path)
    (tmp_path / "config.toml").write_text('[midi]\nmap = "~no-such-user-here/map.json"\n')
    t = Bindings.load(path)
    assert t.refused and "~no-such-user-here/map.json" in t.said and "can't be looked at" in t.said
    (tmp_path / "config.toml").write_text('[midi]\nmap = "stage-map.json"\n')

    def denied(self):
        raise PermissionError(13, "Permission denied", str(self))

    monkeypatch.setattr(Path, "is_file", denied)
    t = Bindings.load(path)
    assert t.refused and "stage-map.json" in t.said and "Permission denied" in t.said
    monkeypatch.undo()
    t.bind(Binding("cc:0:99", "view.zoom", "abs"))
    assert not path.exists()


def test_a_devices_key_that_is_no_list_is_no_map(tmp_path):
    path = bindings_path(tmp_path)
    (tmp_path / "config.toml").write_text("devices = true\n")
    t = Bindings.load(path)
    assert not t.refused and t.error == ""
    (tmp_path / routing.MIDI_MAP).write_text("{}")
    assert Bindings.load(path).refused                     # the default name still counts
