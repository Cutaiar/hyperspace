"""An older bindings.json is lifted to today's schema by the migration
tool (tools/migration/bindings.py), never by the app: today's words, the
factory rows that moved, the pad layouts, a loadable patch's part dropped,
a copy of the file kept first, and a file the app then reads as it is."""

import json
import re
from pathlib import Path

import pytest

from hyperspace import apc40, navtable, routing
from hyperspace.params import CHASE_PARAM, DEPTH_TAPER, DEPTH_UNIT, UNITS_KEY
from hyperspace.routing import FILE, SCHEMA, Binding, Bindings
from tools.migration import bindings as M
from tools.migration.retaper import fx_files, retaper_depths

from ._3 import meta_rows
from ._carry1 import _layer_by_plan, _old_map

ROOT = Path(__file__).resolve().parents[2]
OWNER_FILE = ROOT / "tests" / "fixtures" / "desk-findings" / "owner-bindings.json"
# the pad layouts, oldest first; a test names them by place, the tool by key
FIRST, SECOND, NEWEST = sorted(M.PAD_LAYOUTS)

THE_LAST_LAYOUT = [Binding("pad:VIEW", "tempo.tap", "fire"),     # as the factory wrote them
                   Binding("hat:W", "preset.list.prev", "hold"),
                   Binding("hat:E", "preset.list.next", "hold"),
                   Binding("pad:MENU", "preset.save_new", "hold"),
                   Binding("hat:N", "view.bright", "step", 3)]


def _older(rows, path, **extra):
    """`rows` as a ``bindings/3`` file from before the pad layouts' stamp."""
    doc = {**Bindings(rows).to_json(), "schema": M.SCHEMA_V3, **extra}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc))
    return doc


def _lift(home: Path) -> M.Move:
    """The tool's run over `home`: what it wrote, checked to leave nothing owed."""
    move = M.plan(home)
    assert move is not None
    assert M.write(move) == []
    assert M.plan(home) is None                     # a second run finds nothing to do
    return move


def _app(path: Path) -> Bindings:
    """The app's read of `path`: no refusal, and the file left as it is."""
    before = path.read_bytes()
    t = Bindings.load(path)
    assert t.error == "" and not t.refused
    assert path.read_bytes() == before
    return t


# ---------------------------------------------------------------- a copy before the rewrite


def test_the_tool_keeps_the_file_before_it_writes_and_never_over_a_copy(tmp_path, monkeypatch):
    path = (Path(tmp_path) / FILE)
    hand = path.with_name("bindings.json.bak-mine")
    hand.write_text("mine")
    v3 = {**Bindings.factory().to_json(), "schema": M.SCHEMA_V3}
    path.write_text(json.dumps(v3))
    _lift(tmp_path)
    bak = path.with_name("bindings.json.bak-v3")
    assert json.loads(bak.read_text()) == v3 and hand.read_text() == "mine"
    assert json.loads(path.read_text())["schema"] == SCHEMA
    # the same schema lifted again: the first copy stands, the state about to
    # go is kept under a dated name
    v3b = dict(v3, bindings=[b for b in v3["bindings"] if b["target"] != "lfo.trigger"])
    path.write_text(json.dumps(v3b))
    _lift(tmp_path)
    assert json.loads(bak.read_text()) == v3
    dated = list(tmp_path.glob("bindings.json.bak-v3-*"))
    assert len(dated) == 1 and json.loads(dated[0].read_text()) == v3b
    assert hand.read_text() == "mine"
    # no copy, no rewrite
    path.write_text(json.dumps(v3))
    monkeypatch.setattr(M, "backup", lambda p, schema: None)
    move = M.plan(tmp_path)
    assert M.write(move) == [f"{path}: not migrated — no backup could be made"]
    assert json.loads(path.read_text()) == v3


def test_the_tool_leaves_a_current_file_and_one_it_cannot_read_alone(tmp_path):
    path = (Path(tmp_path) / FILE)
    Bindings.factory(path=path).write()
    assert M.plan(tmp_path) is None
    text = json.dumps({"schema": "hyperspace.bindings/19", "bindings": []})
    path.write_text(text)
    move, said, problems = M.survey(tmp_path)
    assert move is None and not said
    assert problems == [f"{path}: not migrated — unknown schema 'hyperspace.bindings/19'"]
    assert path.read_text() == text


# ---------------------------------------------------------------- an older file moves forward


def _prepare_owners_file(path):
    path.write_bytes(OWNER_FILE.read_bytes())


def _prepare_the_last_layout(path):
    _older(THE_LAST_LAYOUT, path)


def _check_owners_file(move, t, path, before):
    doc = json.loads(path.read_text())
    assert doc["schema"] == SCHEMA == "hyperspace.bindings/18"
    assert "pad_layout" not in doc
    text = path.read_text()
    assert not re.search(r'"(pad|hat)(@\w+)?:(A|B|X|Y|UP|DOWN|LEFT|RIGHT)"', text)
    assert '"overlay.' not in text and '"output.overlay"' in text
    assert path.with_name("bindings.json.bak-v3").read_bytes() == before
    assert any(n.startswith("renamed ") for n in move.notes)


def _check_the_last_layout(move, t, path, before):
    rows = {b.source: (b.target, b.op) for b in t.of("pad", "hat")}
    assert rows["pad:VIEW"] == (CHASE_PARAM, "momentary")
    assert "hat:W" not in rows and "hat:E" not in rows and "pad:MENU" not in rows
    assert rows["hat:N"] == ("shape.1.bright", "step")
    assert (f"removed pad:MENU → preset.save_new (the pad layout of {NEWEST}: "
            "the button is free)") in move.notes
    assert f"remapped pad:VIEW: tempo.tap → deck.chase (the pad layout of {NEWEST})" in move.notes
    assert (f"removed hat:W → preset.list.prev (the pad layout of {NEWEST}: "
            "the button is free)") in move.notes
    written = json.loads(path.read_text())
    assert written["schema"] == SCHEMA
    assert {"source": "pad:VIEW", "target": CHASE_PARAM, "op": "momentary"} in written["bindings"]


@pytest.mark.parametrize(("prepare", "check"), [
    (_prepare_owners_file, _check_owners_file),
    (_prepare_the_last_layout, _check_the_last_layout),
], ids=["owners-file", "last-pad-layout"])
def test_a_bindings_3_file_is_refused_then_lifted_to_todays_words_once(tmp_path, prepare, check):
    path = tmp_path / "bindings.json"
    prepare(path)
    before = path.read_bytes()
    refused = Bindings.load(path)
    assert refused.refused and "run tools/migrate_library.py" in refused.error
    assert path.read_bytes() == before
    move = _lift(tmp_path)
    check(move, _app(path), path, before)
    baks = list(tmp_path.glob("bindings.json.bak-*"))
    assert len(baks) == 1 and baks[0].read_bytes() == before


@pytest.mark.parametrize(("old", "rows_after", "absent", "notes"), [
    pytest.param(
        [Binding("pad:S", "view.rotate", "toggle"), Binding("pad:W", "view.points", "toggle"),
         Binding("pad:N", "view.faces", "toggle"), Binding("pad:MENU", "ui.cheatsheet", "toggle"),
         Binding("pad:VIEW", "ui.panel", "toggle"),
         Binding("pad:LSTICK", "camera.reset", "fire"),
         Binding("pad:RSTICK", "camera.reset", "fire"),
         Binding("hat:N", "wobble.1.freq", "step")],          # the owner's own
        {"pad:S": ("shape.1.faces", "toggle"),
         "pad:W": ("shape.1.screen_strokes", "toggle"),           # straight to the newest
         "pad:N": ("shape.1.lines", "toggle"),
         "pad:VIEW": ("deck.chase", "momentary"),              # the panel's row moved
         "pad:LSTICK": ("shape.1.reset", "fire"),
         "pad:RSTICK": ("shape.1.reset_w", "fire"),
         "hat:N": ("wobble.1.freq", "step")},
        ("pad:MENU",),                                         # the sheet's row gone
        {FIRST: 4, SECOND: 1, NEWEST: 1},
        id="old-factory-rows"),
    pytest.param(
        [Binding("pad:E", "preset.list.next", "fire"),
         Binding("pad:W", "preset.list.prev", "fire"),
         Binding("hat:W", "view.speed", "step", -4),
         Binding("hat:E", "view.speed", "step", 2),            # the owner's
         Binding("pad:MENU", "preset.save_new", "hold")],
        {"pad:E": ("shape.1.points", "toggle", 1.0),
         "pad:W": ("shape.1.screen_strokes", "toggle", 1.0),
         "hat:E": ("shape.1.speed", "step", 2.0)},
        ("hat:W", "pad:MENU"),
        {SECOND: 2, NEWEST: 2},
        id="the-first-layout"),
])
def test_old_factory_pad_rows_move_to_todays_layout(tmp_path, old, rows_after, absent, notes):
    path = tmp_path / "bindings.json"
    _older(old, path)
    move = _lift(tmp_path)
    t = _app(path)
    rows = {b.source: (b.target, b.op, b.value) for b in t.of("pad", "hat")}
    for source, want in rows_after.items():
        assert rows[source][:len(want)] == want, source
    for source in absent:
        assert source not in rows
    for day, count in notes.items():
        assert sum(f"the pad layout of {day}" in n for n in move.notes) == count, day


def test_a_layout_moves_only_a_file_that_has_not_seen_it(tmp_path):
    seen = _older([Binding("hat:E", "preset.list.next", "hold")], tmp_path / "bindings.json",
                  pad_layout=NEWEST)
    doc, notes = M.migrate(seen)
    assert {"source": "hat:E", "target": "preset.list.next", "op": "hold"} in doc["bindings"]
    assert not [n for n in notes if "pad layout" in n]


def test_the_owners_changed_rows_stay_and_a_deleted_one_stays_deleted(tmp_path):
    path = tmp_path / "bindings.json"
    mine = [Binding("hat:W", "preset.list.prev", "fire", 0.0),
            Binding("hat:E", "camera.reset", "hold"),
            Binding("pad:MENU", "preset.save_new", "hold", 0.0),
            Binding("pad:LP", "preset.list.next", "hold"),
            Binding("hat:S", "preset.list.next", "hold"),
            Binding("hat:N", "preset.list.prev", "hold", 0.0)]      # value 0: not the old row
    _older(mine, path)
    _lift(tmp_path)
    rows = {b.source: (b.target, b.op) for b in _app(path).of("pad", "hat")}
    assert rows["hat:W"] == ("preset.list.prev", "fire")
    assert rows["hat:E"] == ("shape.1.reset", "hold")
    assert rows["pad:MENU"] == ("preset.save_new", "hold")
    assert rows["pad:LP"] == ("preset.list.next", "hold")
    assert rows["hat:S"] == ("preset.list.next", "hold")
    assert rows["hat:N"] == ("preset.list.prev", "hold")
    # the exact old row, by whatever hand, is the old row: the file can't say whose
    _older([Binding("hat:E", "preset.list.next", "hold"),
            Binding("hat:W", "preset.list.prev", "hold", 0.0)], path)
    _lift(tmp_path)
    rows = {b.source: b.target for b in _app(path).of("hat")}
    assert "hat:E" not in rows and rows["hat:W"] == "preset.list.prev"
    # the chase row the lift put on BACK, deleted, stays deleted
    _older(THE_LAST_LAYOUT, path)
    _lift(tmp_path)
    t = _app(path)
    t.remove(next(b for b in t.bindings if b.source == "pad:VIEW"))
    t.write()
    assert M.plan(tmp_path) is None
    assert not any(b.source in ("pad:VIEW", "pad:MENU") for b in _app(path).bindings)


@pytest.mark.parametrize("old", ["overlay.bg", "output.dim"])
def test_an_old_crossfader_row_moves_to_the_decks(tmp_path, old):
    xf = f"cc:0:{apc40.CC_XFADE}"

    def write(home, **change):
        rows = []
        for b in meta_rows():
            d = b.to_json()
            if d["source"] == xf:
                assert d == {"source": xf, "target": "output.xfade", "op": "abs", "ring": 0}
                d = {**d, "target": old, **change}
            rows.append(d)
        path = (Path(home) / FILE)
        path.parent.mkdir(parents=True, exist_ok=True)
        doc = {"schema": M.SCHEMA_V3, "profile": "apc40", "bindings": rows}
        path.write_text(json.dumps(doc))
        return path, doc

    path, doc = write(tmp_path / "old")
    move = _lift(path.parent)
    assert [n for n in move.notes if n.startswith("remapped")] == [
        (f"remapped {xf}: {old.replace('overlay.', 'output.')} → "
         "output.xfade (the APC40 map: crossfade)")]
    t = _app(path)
    row, = [b for b in t.bindings if b.source == xf]
    assert (row.target, row.op, row.layer, row.pickup, row.feedback) == (
        "output.xfade", "abs", None, True, None)
    assert [b.to_json() for b in t.bindings] == [
        b.to_json() for b in M.renamed_params(meta_rows())[0]]
    bak, = path.parent.glob("bindings.json.bak-*")
    assert json.loads(bak.read_text()) == doc                 # the file as it was
    # the owner's own rows on the crossfader: another target, or the ground
    # with a different op — neither is the factory row, neither is touched
    for k, (change, want) in enumerate((({"target": "view.bright"}, "shape.1.bright"),
                                         ({"op": "toggle"}, old.replace("overlay.", "output.")))):
        path, doc = write(tmp_path / f"mine{k}", **change)
        _lift(path.parent)
        row, = [b for b in _app(path).bindings if b.source == xf]
        assert (row.target, row.op) == (want, change.get("op", "abs"))


# ---------------------------------------------------------------- older forms of the rows


def test_a_schema_1_file_has_its_ops_renamed_and_its_patch_part_dropped():
    doc = {"profile": "apc40", "macros": {"macro.1": {"subs": []}}, "values": {"view.zoom": 1},
           "bindings": [{"source": "key:RIGHT", "target": "view.shape", "op": "step", "value": 1},
                        {"source": "lane:0", "target": "view.bright", "op": "mod", "value": 0.3},
                        {"source": "lane:1", "target": "view.speed", "op": "replace"},
                        {"source": "cc:0:7", "target": "view.zoom", "op": "abs"}]}
    out, notes = M.migrate(doc)
    assert out["schema"] == SCHEMA and set(out) <= {"schema", "profile", "bindings",
                                                    "sinks_seeded", "units"}
    assert {"source": "key:RIGHT", "target": "shape.1.form", "op": "step"} in out["bindings"]
    assert not any(d["source"].startswith("lane") for d in out["bindings"])
    assert any("lane:1 → view.speed (replace): no such op" in n for n in notes)
    assert any("lane@analyzer:0 → shape.1.bright (push): a loadable patch's row" in n
               for n in notes)
    assert "dropped the file's macros: a loadable patch's" in notes
    assert routing.refusal(out) is None


def test_a_midi_map_is_read_into_a_bindings_json_and_left_as_it_is(tmp_path):
    old = tmp_path / M.MIDI_MAP
    old.write_text(json.dumps({"profile": "apc40", "bindings": [
        {"param": "view.zoom", "kind": "cc", "number": 99, "channel": 0, "mode": "abs"},
        {"param": "view.lines", "kind": "note", "number": apc40.N_SCENE[1], "channel": 0,
         "mode": "trigger"}]}))
    text = old.read_text()
    move = _lift(tmp_path)
    assert move.source == old and move.path == (Path(tmp_path) / FILE)
    assert old.read_text() == text
    t = _app(Path(tmp_path) / FILE)
    assert t.of("key") and t.of("pad")
    # a knob off the factory's is a patch-layer row: the file keeps none
    assert t.for_param("view.zoom") is None
    assert any("cc:0:99 → view.zoom (abs): a loadable patch's row" in n for n in move.notes)


def test_a_row_on_a_band_scene_param_names_the_analyzer_preset(tmp_path):
    from hyperspace.library import slug
    library = tmp_path / "library"
    (library / "patches" / "band").mkdir(parents=True)
    for name in ("Glacial Drift", "Balanced", "Kick & Sizzle", "Air & Lace"):
        (library / "patches" / "band" / f"{slug(name)}.json").write_text(json.dumps({"name": name}))
    bands = M.band_presets(library)
    assert bands == ["Air & Lace", "Balanced", "Glacial Drift", "Kick & Sizzle"]   # alphabetical
    doc = {"schema": M.SCHEMA_V3, "profile": "apc40", "bindings": [
        {"source": "note:2:53", "target": "scene.select", "op": "set", "value": 1},  # Kick & Sizzle
        {"source": "note:3:53", "target": "scene.select", "op": "set", "value": 3},  # Strobe Cage
        {"source": "note:0:81", "target": "scene.reset_all", "op": "toggle"},
        {"source": "param:scene.select", "target": "bridge:3", "op": "send"},
        {"source": "param@two:scene.reset_all", "target": "bridge:4", "op": "send"},
        {"source": "key:F9", "target": "view.lines", "op": "toggle"}]}
    out, notes = M.migrate(doc, bands)
    rows = [(d["source"], d["target"], d["op"], d.get("value")) for d in out["bindings"]]
    assert ("note:2:53", "band.preset", "set", 3.0) in rows      # its place in the list
    assert not any(s == "note:3:53" for s, *_ in rows)
    assert "dropped note:3:53 → scene.select (3): the library has no band preset " \
           "'Strobe Cage'" in notes
    assert ("note:0:81", "band.reload", "toggle", None) in rows
    assert ("param:band.preset", "bridge:3", "send", None) in rows
    assert ("param@two:band.reload", "bridge:4", "send", None) in rows
    assert ("key:F9", "shape.1.lines", "toggle", None) in rows
    assert not any("scene." in s or "scene." in t for s, t, _, _ in rows)
    assert sum("the band scenes are the analyzer's presets" in n for n in notes) == 4
    # with no library, no place can be found: the row goes, said
    out, notes = M.migrate(doc)
    assert not any(d["target"] == "band.preset" and d["op"] == "set" for d in out["bindings"])
    assert "dropped note:2:53 → scene.select (1): no library to find it in" in notes


def test_a_route_scale_is_settled_and_a_latching_row_dropped():
    rows = [routing.Binding("key:S", routing.SAVE_PARAM, "toggle"),
            routing.Binding("lane@analyzer:0", "view.speed", "push", 0.5, scale="macro.2"),
            routing.Binding("lane@analyzer:1", "view.bright", "push", 0.5, scale="view.zoom"),
            routing.Binding("lane@analyzer:2", "view.zoom", "push", 0.5,
                            scale="band.analyzer.gain")]
    macros = {}
    notes = M.migrate_scales(rows, macros)
    assert [b.scale for b in rows] == [None, None, None, "band.analyzer.gain"]
    assert [s.depth for s in macros["macro.2"].subs] == [("lane@analyzer:0", "view.speed")]
    assert len(notes) == 2
    kept, dropped = M.drop_latches(rows)
    assert rows[0] not in kept and len(dropped) == 1


def test_the_configured_midi_map_and_profile_are_the_ones_read(tmp_path):
    (tmp_path / "config.toml").write_text('[midi]\nprofile = "apc40"\nmap = "stage-map.json"\n')
    (tmp_path / M.MIDI_MAP).write_text(json.dumps({"bindings": [
        {"param": "view.lines", "kind": "note", "number": 1, "channel": 0, "mode": "trigger"}]}))
    (tmp_path / "stage-map.json").write_text(json.dumps({"bindings": []}))
    assert M.midi_map_of(tmp_path) == (tmp_path / "stage-map.json", "apc40")
    move = _lift(tmp_path)
    assert move.source == tmp_path / "stage-map.json"


def test_a_blank_route_scale_is_settled_by_the_tool():
    from tools.migration.loadables import route_scales
    doc = {"routes": [{"source": "lane@analyzer:0", "target": "view.bright", "op": "push", "value": 0.3,
                       "scale": ""}], "macros": {}}
    out, notes = route_scales(doc)
    assert "scale" not in out["routes"][0] and len(notes) == 1


def test_the_band_list_is_read_as_the_library_lists_it_and_nothing_is_made(tmp_path):
    from hyperspace.library import Library
    library = tmp_path / "library"
    band = library / "patches" / "band"
    band.mkdir(parents=True)
    for stem, name in (("zed", "zed"), ("Alpha", "alpha"), ("beta", "Beta"),
                       ("beta-copy", "Beta"), ("no-name", None)):
        (band / f"{stem}.json").write_text(json.dumps({"name": name} if name else {}))
    tree = sorted(str(p) for p in tmp_path.rglob("*"))
    listed = M.band_presets(library)
    assert sorted(str(p) for p in tmp_path.rglob("*")) == tree        # nothing made
    assert listed == Library(library, period=0.0).list("band")
    assert M.band_presets(tmp_path / "away") is None


def test_names_differing_only_in_case_list_by_their_files_whatever_the_folder_order(
        tmp_path, monkeypatch):
    from hyperspace.library import Library
    library = tmp_path / "library"
    band = library / "patches" / "band"
    band.mkdir(parents=True)
    (band / "b-file.json").write_text(json.dumps({"name": "kick"}))
    (band / "a-file.json").write_text(json.dumps({"name": "Kick"}))
    real = Path.glob

    def backwards(self, pattern):                       # a folder listing b before a
        return sorted(real(self, pattern), reverse=True)

    monkeypatch.setattr(Path, "glob", backwards)
    lib = Library(library, period=0.0).list("band")
    assert lib == ["Kick", "kick"]                      # a-file.json before b-file.json
    assert M.band_presets(library) == lib
    (tmp_path / "config.toml").write_text("devices = 3\n")
    assert M.midi_map_of(tmp_path) == (tmp_path / M.MIDI_MAP, "apc40")


def test_every_old_apc40_row_is_in_the_default_map_by_the_tools_aliases():
    rows = [Binding.from_json(d) for d in apc40.DEFAULT_MAP]
    have = {(b.source, b.target): b.layer for b in rows}
    old = _old_map()
    assert len(old) == 113
    # the sixteen shape pads of clip rows 4 and 5 are gone —
    # those pads are the bank's slots 9–24, invariant (the cue knob keeps
    # shape selection); the other 97 old rows are sorted by the layer tables
    far = [f"note:{ch}:{n}" for n, ch in apc40.BANK_PADS[8:]]
    gone = [(s, "shape.1.form") for s in far]
    assert len(gone) == 16 and set(gone) < set(old) and not set(gone) & set(have)
    # DEVICE ON/OFF and DETAIL VIEW move the panel: the panel's own factory rows
    panels = {(r.source, r.target) for r in navtable.factory("apc40")}
    for pair in old:                                       # every old row left, sorted
        if pair in gone:
            continue
        if pair[1] in navtable.TARGETS:
            assert pair in panels, pair
            continue
        pair = (pair[0], M.OVERLAY_ALIASES.get(pair[1], pair[1]))
        assert pair in have, pair
        assert have[pair] == _layer_by_plan(pair[0]), pair
    assert {p for p in old if p[1] in navtable.TARGETS} == {p for p in panels if p[0][:4] == "note"}
    renamed = {(s, M.OVERLAY_ALIASES.get(t, t)) for s, t in old}
    new = [b for b in rows if (b.source, b.target) not in set(old) | renamed]
    # the new rows: SHIFT, invariant, and the global track knobs — which
    # are data, rows in the map: hand feel and BPM on 1–5, 6–8 free
    assert [(b.source, b.target, b.layer) for b in new] == [
        # device knobs 1–4 on the patch layer: SCENE
        *[(f"cc:*:{cc}", t, "preset") for t, cc in zip(apc40.SCENE, apc40.DEVICE_KNOBS)],
        ("cc:0:48", "hands.smooth", "global"), ("cc:0:49", "hands.response", "global"),
        ("cc:0:50", "hands.catch", "global"), ("cc:0:51", "hands.sel.return", "global"),
        ("cc:0:52", "tempo.bpm", "global"),
        (routing.SHIFT_SOURCE, routing.SHIFT_PARAM, None),
        # clip rows 4 and 5: the bank's slots 9–24, invariant
        *[(s, "preset.select", None) for s in far],
        # SAVE on track 8's clip stop, invariant
        (f"note:7:{apc40.N_CLIPSTOP}", routing.SAVE_PARAM, None),
        (f"note:0:{apc40.N_OVERDUB}", "preset.home", None),   # home
        (routing.SEQ_PAGE_SOURCE, routing.SEQ_PAGE_PARAM, None)]  # SEND A


def test_the_tool_measures_an_unmarked_tables_depths_along_the_tapers():
    row = {"source": "note:0:53", "target": "warp.1.amount", "op": "set", "value": 0.5}
    data = {"schema": SCHEMA, "profile": "apc40", "bindings": [dict(row)]}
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
    path = (Path(tmp_path) / FILE)
    path.write_text(json.dumps({"bindings": [old]}))
    move = table_tool.plan(tmp_path)
    assert move is not None and not table_tool.write(move)
    t = Bindings.load(path)
    assert json.loads(path.read_text())[UNITS_KEY] == {DEPTH_UNIT: DEPTH_TAPER}
    assert t.to_json()[UNITS_KEY] == {DEPTH_UNIT: DEPTH_TAPER}
    got = {b.source: b.value for b in t.bindings if b.target == "warp.1.amount"}
    assert got["note:0:53"] == pytest.approx(0.9)
    assert got["note:0:120"] == 0.5


def test_the_tool_drops_the_number_rows_old_plane_rows_and_the_sections_take_the_keys(
        tmp_path):
    old = [Binding(s, t, op) for s, t, op, _v in sorted(M.PLANE_KEY_ROWS)]
    assert [b.source for b in old] == [f"key:{k}" for k in range(1, 7)]
    mine = Binding("key:7", "shape.1.plane.XY", "toggle")     # a plane row on another key
    tabs = {r.source: r.target for r in navtable.factory() if r.target.startswith("ui.tab.")}
    rows = [b for b in meta_rows() if b.source not in tabs]
    doc = {"schema": "hyperspace.bindings/13", "profile": "apc40",
           "bindings": [b.to_json() for b in (*rows, *old, mine)], "units": {"depth": "taper"}}
    out, nav, notes = M.lift(doc)
    assert [n for n in notes if n.startswith("removed")] == [
        f"removed {b.source} → {b.target} (the number row shows the side pane's sections)"
        for b in old]
    path = (Path(tmp_path) / FILE)
    path.write_text(json.dumps(out))
    t = Bindings.load(path)
    got = {b.source: b.target for b in t.of("key") if b.source in tabs}
    assert got == {"key:7": "shape.1.plane.XY"}
    # the sections take the other keys, in the panel's own table, beside its factory [, ], Tab
    # and the command palette's two chords
    assert {r.source: r.target for r in nav} == {
        **{k: v for k, v in tabs.items() if k != "key:7"}, f"key:{navtable.SIDE_KEY}": "ui.side",
        f"key:{navtable.RAIL_KEY}": "ui.rail", "key:TAB": "ui.deck.other",
        f"key:SUPER+{navtable.COMMAND_KEY}": "ui.command",
        f"key:SUPER+{navtable.PATCHES_KEY}": "ui.command.patches"}
    said = " ".join(notes)
    assert "the panel has key:7" not in said and "the panel has key:0 → ui.tab.9" in said


def test_the_tool_drops_the_brackets_old_brightness_rows_and_keeps_one_on_another_key():
    old = [Binding(s, t, op, v) for s, t, op, v in sorted(M.BRACKET_KEY_ROWS)]
    assert [b.source for b in old] == ["key:LEFT_BRACKET", "key:RIGHT_BRACKET"]
    mine = Binding("key:J", "shape.1.bright", "step", -3)
    rows, notes = M.freed_keys([*old, mine])
    assert rows == [mine]
    assert notes == [
        "removed key:LEFT_BRACKET → shape.1.bright ([ shuts and opens the controls rail)",
        "removed key:RIGHT_BRACKET → shape.1.bright (] shuts and opens the side pane)"]
