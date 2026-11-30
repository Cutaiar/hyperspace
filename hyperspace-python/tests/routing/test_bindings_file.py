# ruff: noqa: F811 — the fixture `learn_rig` is support.pad_learn's, taken as an argument
"""bindings.json: the meta controller's rows only, backed up before any rewrite,
and older files brought forward."""

import json
import re
from pathlib import Path

import pytest
from support.pad_learn import rig as learn_rig  # noqa: F401
from support.routing import rig

from hyperspace import apc40, routing, tempo
from hyperspace.midi import MidiIO
from hyperspace.params import CHASE_PARAM, DEPTH_TAPER, DEPTH_UNIT, UNITS_KEY
from hyperspace.routing import (
    SCHEMA,
    Binding,
    Bindings,
    MetaTable,
    Router,
    bindings_path,
)
from hyperspace.routing_sources import Sources

from ._3 import meta_rows

ROOT = Path(__file__).resolve().parents[2]
OWNER_FILE = ROOT / "tests" / "fixtures" / "desk-findings" / "owner-bindings.json"
# the app's pad layouts, oldest first; a test names them by place, the app by key
FIRST, SECOND, NEWEST = sorted(routing.PAD_LAYOUTS)


def _older(rows, path):
    """`rows` as a file from before the layout stamp holds them."""
    Bindings(rows, path=path).write()
    doc = json.loads(path.read_text())
    doc.pop(routing.PAD_LAYOUT_KEY)
    path.write_text(json.dumps(doc))


THE_LAST_LAYOUT = [Binding("pad:VIEW", "tempo.tap", "fire"),     # as the factory wrote them
                   Binding("hat:W", "preset.list.prev", "hold"),
                   Binding("hat:E", "preset.list.next", "hold"),
                   Binding("pad:MENU", "preset.save_new", "hold"),
                   Binding("hat:N", "view.bright", "step", 3)]


# ---------------------------------------------------------------- the file holds the meta rows


def test_two_decks_share_the_meta_rows_by_reference():
    a = Bindings.factory()
    s = a.meta_table
    assert isinstance(s, MetaTable) and s.tables == [a]
    b = Bindings([Binding("hand:7", "view.speed", "push", 0.3)], meta_table=s)
    assert b.meta_table is s and s.tables == [a, b]
    shared = [x for x in a.bindings if x.op not in ("push", "position") and x.layer != "preset"]
    assert all(any(y is x for y in b.bindings) for x in shared)
    assert b.routes() and not a.routes()
    assert not [x for x in b.bindings if x.is_midi and x.layer == "preset"]
    key = Binding("key:F9", "view.lines", "toggle")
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
    fresh = Bindings.load(path, legacy_midi=None)
    assert isinstance(fresh.meta_table, MetaTable) and fresh.meta_table.path == path
    r = rig(tmp_path=tmp_path, full=True)
    t = Bindings.factory(path=path)
    assert t.meta_table.path == path
    n = len(t.bindings)
    meta = [b for b in t.bindings if routing.is_meta_row(b)]
    Router(r.reg, t)
    t.set_routes([Binding("hand:7", "view.bright", "position"),
                  Binding("lane:2", "view.bright", "push", 0.4)])
    t.set_macros({"macro.3": {"label": "Heat",
                              "subs": [{"base": "view.speed", "from": 0.2, "to": 0.8}]}})
    r.reg["macro.3"].set_value(0.25)
    t.bind(Binding("cc:0:99", "view.zoom", "abs"))               # a meta row: the file
    bound = json.loads(path.read_text())                          # the bind wrote it
    assert {"source": "cc:0:99", "target": "view.zoom", "op": "abs"} in bound["bindings"]
    assert set(bound) == {"schema", "profile", "bindings", "units", "pad_layout"}
    t.write()
    text = path.read_text()
    # one row per line, the meta controller's controls only
    assert text.count("\n  {") == len(meta) + 1 < n + 1
    doc = json.loads(text)
    assert doc["schema"] == SCHEMA
    assert set(doc) == {"schema", "profile", "bindings", "units", "pad_layout"}
    assert all(routing.is_meta_row(Binding.from_json(d)) for d in doc["bindings"])
    assert {"source": "cc:0:99", "target": "view.zoom", "op": "abs"} in doc["bindings"]
    assert all(d.get("op") not in ("push", "position") for d in doc["bindings"])
    assert not any(d.get("layer") == "preset" for d in doc["bindings"])
    # a reload is the same meta rows, and a restart lands nothing from the file
    r2 = rig(tmp_path=tmp_path, full=True)
    again = Bindings.load(path, legacy_midi=None)
    Router(r2.reg, again)
    assert again.to_json() == t.to_json() and again.profile == "apc40" and not again.error
    assert again.carried is None and again.routes() == [] and again.desk() == []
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


# ---------------------------------------------------------------- a backup before any rewrite


def test_no_backup_no_rewrite(tmp_path, capsys, monkeypatch):
    path = bindings_path(tmp_path)
    hand = path.with_name("bindings.json.bak-mine")
    hand.write_text("mine")
    v3 = Bindings.factory().to_json()
    v3["schema"] = routing.SCHEMA_V3
    path.write_text(json.dumps(v3))
    t = Bindings.load(path, legacy_midi=None)
    assert t.error == ""
    bak = path.with_name("bindings.json.bak-v3")
    assert json.loads(bak.read_text()) == v3 and hand.read_text() == "mine"
    assert json.loads(path.read_text())["schema"] == SCHEMA
    # the same schema rewritten again: the first copy stands, the state
    # about to go is kept under a dated name
    v3b = dict(v3, bindings=[b for b in v3["bindings"] if b["target"] != "lfo.trigger"])
    path.write_text(json.dumps(v3b))
    Bindings.load(path, legacy_midi=None)
    assert json.loads(bak.read_text()) == v3
    dated = list(tmp_path.glob("bindings.json.bak-v3-*"))
    assert len(dated) == 1 and json.loads(dated[0].read_text()) == v3b
    assert hand.read_text() == "mine"
    # a backup that cannot be made never stops the load, and the file is left as it was
    path.write_text(json.dumps(v3))
    capsys.readouterr()

    def refuse(p, data):
        raise OSError("read-only")

    monkeypatch.setattr(routing, "_write_new", refuse)
    t2 = Bindings.load(path, legacy_midi=None)
    assert t2.error == routing.NOT_REWRITTEN and "no backup of" in capsys.readouterr().err
    assert json.loads(path.read_text()) == v3           # no backup, no rewrite


def test_an_unknown_schema_is_reported_and_the_file_left_alone(tmp_path):
    path = bindings_path(tmp_path)
    text = json.dumps({"schema": "hyperspace.bindings/9", "bindings": [
        {"source": "lane:0", "target": "view.bright", "op": "mod"}]})
    path.write_text(text)
    t = Bindings.load(path, legacy_midi=None)
    assert t.error == "bindings: unknown schema 'hyperspace.bindings/9'"
    assert not t.migrated and path.read_text() == text                  # left alone
    assert t.to_json()["bindings"] == Bindings.factory().to_json()["bindings"]
    with pytest.raises(ValueError, match="unknown schema"):
        Bindings.from_json({"schema": "hyperspace.bindings/9", "bindings": []})


def test_a_saved_table_carries_the_units_marker_and_an_old_one_is_backed_up_and_written_once(
        tmp_path):
    row = {"source": "note:0:53", "target": "fx.warp.amount", "op": "set", "value": 0.5}
    data = {"schema": SCHEMA, "profile": "apc40", "bindings": [dict(row)]}
    t = Bindings.from_json(data)
    got = next(b for b in t.bindings if b.target == "fx.warp.amount")
    assert t.changed and any("fx.warp.amount" in n for n in t.notes)
    assert t.to_json()[UNITS_KEY] == {DEPTH_UNIT: DEPTH_TAPER}
    assert '"units": {"fx.depth": "taper"}' in t.dumps()
    again = Bindings.from_json(t.to_json())
    assert not again.changed
    assert next(b for b in again.bindings if b.target == "fx.warp.amount").value == got.value
    assert json.loads(routing.FACTORY_FILE.read_text())[UNITS_KEY] == {DEPTH_UNIT: DEPTH_TAPER}
    # through `load`: written back once, the old file kept beside it
    path = tmp_path / "bindings.json"
    path.write_text(routing.dumps_doc(data))
    loaded = Bindings.load(path)
    assert loaded.error == "" and json.loads(path.read_text())[UNITS_KEY] == {DEPTH_UNIT: DEPTH_TAPER}
    assert list(tmp_path.glob("bindings.json.bak-*"))
    assert not Bindings.load(path).changed


# ---------------------------------------------------------------- an older file moves forward


def _prepare_owners_file(path):
    path.write_bytes(OWNER_FILE.read_bytes())


def _prepare_the_last_layout(path):
    _older(THE_LAST_LAYOUT, path)


def _check_owners_file(t, path, before):
    doc = json.loads(path.read_text())
    assert doc["schema"] == SCHEMA == "hyperspace.bindings/4"
    assert doc[routing.PAD_LAYOUT_KEY] == routing.PAD_LAYOUT_NEWEST
    text = path.read_text()
    assert not re.search(r'"(pad|hat)(@\w+)?:(A|B|X|Y|UP|DOWN|LEFT|RIGHT)"', text)
    assert '"overlay.' not in text and '"output.overlay"' in text
    assert path.with_name("bindings.json.bak-v3").read_bytes() == before
    assert any(n.startswith("renamed ") for n in t.notes)


def _check_the_last_layout(t, path, before):
    schema = json.loads(before.decode())["schema"]
    rows = {b.source: (b.target, b.op) for b in t.of("pad", "hat")}
    assert rows["pad:VIEW"] == (CHASE_PARAM, "momentary")
    assert "hat:W" not in rows and "hat:E" not in rows and "pad:MENU" not in rows
    assert rows["hat:N"] == ("view.bright", "step")
    assert (f"removed pad:MENU → preset.save_new (the pad layout of {NEWEST}: "
            "the button is free)") in t.notes
    assert f"remapped pad:VIEW: tempo.tap → deck.chase (the pad layout of {NEWEST})" in t.notes
    assert (f"removed hat:W → preset.list.prev (the pad layout of {NEWEST}: "
            "the button is free)") in t.notes
    written = json.loads(path.read_text())
    assert written["schema"] == schema
    assert {"source": "pad:VIEW", "target": CHASE_PARAM, "op": "momentary"} in written["bindings"]


@pytest.mark.parametrize(("prepare", "check"), [
    (_prepare_owners_file, _check_owners_file),
    (_prepare_the_last_layout, _check_the_last_layout),
], ids=["owners-file", "last-pad-layout"])
def test_a_bindings_3_file_moves_to_todays_words_once_with_a_backup(tmp_path, capsys, prepare,
                                                                    check):
    path = tmp_path / "bindings.json"
    prepare(path)
    before = path.read_bytes()
    t = Bindings.load(path, legacy_midi=None)
    check(t, path, before)
    baks = list(tmp_path.glob("bindings.json.bak-*"))
    assert len(baks) == 1 and baks[0].read_bytes() == before
    capsys.readouterr()
    after = path.read_text()
    again = Bindings.load(path, legacy_midi=None)
    assert again.notes == [] and path.read_text() == after
    assert list(tmp_path.glob("bindings.json.bak-*")) == baks
    assert capsys.readouterr().err == ""


@pytest.mark.parametrize(("old", "rows_after", "absent", "notes"), [
    pytest.param(
        [Binding("pad:S", "view.rotate", "toggle"), Binding("pad:W", "view.points", "toggle"),
         Binding("pad:N", "view.faces", "toggle"), Binding("pad:MENU", "ui.cheatsheet", "toggle"),
         Binding("pad:VIEW", "ui.panel", "toggle"),
         Binding("pad:LSTICK", "camera.reset", "fire"),
         Binding("pad:RSTICK", "camera.reset", "fire"),
         Binding("hat:N", "fx.wobble.freq", "step")],          # the owner's own
        {"pad:S": ("view.faces", "toggle"),
         "pad:W": ("view.screen_strokes", "toggle"),           # straight to the newest
         "pad:N": ("view.lines", "toggle"),
         "pad:VIEW": ("deck.chase", "momentary"),              # the panel's row moved
         "pad:LSTICK": ("camera.reset", "fire"),
         "pad:RSTICK": ("rot.reset_w", "fire"),
         "hat:N": ("fx.wobble.freq", "step")},
        ("pad:MENU",),                                         # the sheet's row gone
        {FIRST: 4, SECOND: 1, NEWEST: 1},
        id="old-factory-rows"),
    pytest.param(
        [Binding("pad:E", "preset.list.next", "fire"),
         Binding("pad:W", "preset.list.prev", "fire"),
         Binding("hat:W", "view.speed", "step", -4),
         Binding("hat:E", "view.speed", "step", 2),            # the owner's
         Binding("pad:MENU", "preset.save_new", "hold")],
        {"pad:E": ("view.points", "toggle", 1.0),
         "pad:W": ("view.screen_strokes", "toggle", 1.0),
         "hat:E": ("view.speed", "step", 2.0)},
        ("hat:W", "pad:MENU"),
        {SECOND: 2, NEWEST: 2},
        id="the-first-layout"),
])
def test_old_factory_pad_rows_move_to_todays_layout(tmp_path, old, rows_after, absent, notes):
    path = tmp_path / "bindings.json"
    _older(old, path)
    t = Bindings.load(path, legacy_midi=None)
    rows = {b.source: (b.target, b.op, b.value) for b in t.of("pad", "hat")}
    for source, want in rows_after.items():
        assert rows[source][:len(want)] == want, source
    for source in absent:
        assert source not in rows
    for day, count in notes.items():
        assert sum(f"the pad layout of {day}" in n for n in t.notes) == count, day
    after = path.read_text()
    again = Bindings.load(path, legacy_midi=None)
    assert not again.notes and path.read_text() == after


def _deleted_chase_row_stays_deleted(rig):
    path = rig.path
    _older(THE_LAST_LAYOUT, path)
    t = Bindings.load(path, legacy_midi=None)
    t.remove(next(b for b in t.bindings if b.source == "pad:VIEW"))
    t.write()
    for _ in range(2):
        again = Bindings.load(path, legacy_midi=None)
        assert not any(b.source in ("pad:VIEW", "pad:MENU") for b in again.bindings)
        assert not again.notes


def _changed_d_pad_row_stays(rig):
    path = rig.path
    mine = [Binding("hat:W", "preset.list.prev", "fire", 0.0),
            Binding("hat:E", "camera.reset", "hold"),
            Binding("pad:MENU", "preset.save_new", "hold", 0.0),
            Binding("pad:LP", "preset.list.next", "hold"),
            Binding("hat:S", "preset.list.next", "hold"),
            Binding("hat:N", "preset.list.prev", "hold", 0.0)]      # value 0: not the old row
    _older(mine, path)
    for _ in range(2):
        t = Bindings.load(path, legacy_midi=None)
        rows = {b.source: (b.target, b.op) for b in t.of("pad", "hat")}
        assert rows["hat:W"] == ("preset.list.prev", "fire")
        assert rows["hat:E"] == ("camera.reset", "hold")
        assert rows["pad:MENU"] == ("preset.save_new", "hold")
        assert rows["pad:LP"] == ("preset.list.next", "hold")
        assert rows["hat:S"] == ("preset.list.next", "hold")
        assert rows["hat:N"] == ("preset.list.prev", "hold")
    # and the exact old row, by whatever hand, is the old row: the file can't say whose
    _older([Binding("hat:E", "preset.list.next", "hold"),
            Binding("hat:W", "preset.list.prev", "hold", 0.0)], path)
    rows = {b.source: b.target for b in Bindings.load(path, legacy_midi=None).of("hat")}
    assert "hat:E" not in rows and rows["hat:W"] == "preset.list.prev"
    # a file this build wrote says which layouts it has seen, so the same
    # row written by hand since then is the owner's, and stays
    Bindings([Binding("hat:E", "preset.list.next", "hold")], path=path).write()
    rows = {b.source: b.target for b in Bindings.load(path, legacy_midi=None).of("hat")}
    assert rows["hat:E"] == "preset.list.next"


def _relearned_row_is_written_and_left(pid, source):
    def scenario(rig):
        tempo.register(rig.reg, tempo.Clock())
        rig.learn.arm(pid)
        assert rig.learn.learn_pad_button(source)
        t = Bindings.load(rig.path, legacy_midi=None)
        assert [(b.target, b.op) for b in t.of("pad", "hat") if b.source == source] == [(pid, "fire")]
        assert not [n for n in t.notes if source in n]
    return scenario


@pytest.mark.parametrize("scenario", [
    _deleted_chase_row_stays_deleted,
    _changed_d_pad_row_stays,
    *(_relearned_row_is_written_and_left(pid, source) for pid, source in (
        ("preset.list.next", "hat:E"), ("preset.list.prev", "hat:W"),
        ("tempo.tap", "pad:VIEW"), ("tempo.tap", "pad:LP"))),
], ids=["deleted", "changed", "relearned-next", "relearned-prev", "relearned-back",
        "relearned-left-pad"])
def test_an_owners_changed_deleted_or_relearned_row_stays_as_it_is(learn_rig, scenario):
    scenario(learn_rig)


def test_missing_factory_rows_are_added_only_where_free(tmp_path, capsys):
    over, key = f"note:0:{apc40.N_OVERDUB}", "key:HOME"
    assert (over, "preset.home", "toggle", 1.0, False) in routing.APC_NEW_ROWS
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
    t = Bindings.load(path, legacy_midi=None)
    assert t.notes == [f"added {over} → preset.home (the APC40 map: clip row)",
                       f"added {key} → preset.home (the factory keys)"]
    err = capsys.readouterr().err
    assert f"updated {path} (2 rows changed)" in err
    (row,) = [b for b in t.midi() if b.source == over]
    assert (row.target, row.op, row.layer, row.feedback, row.on) \
        == ("preset.home", "toggle", None, "led", 1)
    assert t.is_invariant(Binding(over, "view.points", "toggle", layer="preset"))
    (krow,) = [b for b in t.of("key") if b.source == key]
    assert (krow.target, krow.op) == ("preset.home", "fire")
    (bak,) = (tmp_path / "a").glob("bindings.json.bak-*")
    assert bak.name == "bindings.json.bak-v4" and bak.read_text() == before
    after = path.read_text()
    assert json.loads(after)["bindings"].count(row.to_json()) == 1
    # the file is the factory's again, row for row
    assert sorted(json.dumps(b, sort_keys=True) for b in json.loads(after)["bindings"]) \
        == sorted(json.dumps(b.to_json(), sort_keys=True) for b in meta_rows())
    again = Bindings.load(path, legacy_midi=None)
    assert again.notes == [] and path.read_text() == after
    assert len(list((tmp_path / "a").glob("bindings.json.bak-*"))) == 1
    assert capsys.readouterr().err == ""
    # the owner's own rows on OVERDUB and on Home stay, and nothing is added or written
    path = write(tmp_path / "b",
                 Binding(over, "view.plane.ZW", "toggle", feedback="led"),
                 Binding(key, "camera.reset", "fire"))
    before = path.read_text()
    t = Bindings.load(path, legacy_midi=None)
    assert t.notes == [] and path.read_text() == before
    assert not list((tmp_path / "b").glob("bindings.json.bak-*"))
    assert not [b for b in t.bindings if b.target == "preset.home"]
    assert t.for_param("view.plane.ZW").source == over


@pytest.mark.parametrize("old", ["overlay.bg", "output.dim"])
def test_an_old_crossfader_row_moves_to_the_decks_with_a_backup(tmp_path, capsys, old):
    xf = f"cc:0:{apc40.CC_XFADE}"

    def write(home, **change):
        rows = []
        for b in meta_rows():
            d = b.to_json()
            if d["source"] == xf:
                assert d == {"source": xf, "target": "output.xfade", "op": "abs", "ring": 0}
                d = {**d, "target": old, **change}
            rows.append(d)
        path = bindings_path(home)
        path.parent.mkdir(parents=True, exist_ok=True)
        # (an old file: `overlay.bg` went with `bindings/4`)
        doc = {"schema": routing.SCHEMA_V3 if old.startswith("overlay.") else SCHEMA,
               "profile": "apc40", "bindings": rows}
        path.write_text(json.dumps(doc))
        return path, doc

    path, doc = write(tmp_path / "old")
    t = Bindings.load(path, legacy_midi=None)
    err = capsys.readouterr().err
    assert t.error == ""
    assert t.notes[-1:] == [(f"remapped {xf}: {old.replace('overlay.', 'output.')} → output.xfade "
                             "(the APC40 map: crossfade)")]
    assert t.notes[-1] in err and "kept as bindings.json.bak-v" in err
    row, = [b for b in t.bindings if b.source == xf]
    assert (row.target, row.op, row.layer, row.pickup, row.feedback) == (
        "output.xfade", "abs", None, True, None)
    assert [b.to_json() for b in t.bindings] == [b.to_json() for b in meta_rows()]
    bak, = path.parent.glob("bindings.json.bak-*")
    assert json.loads(bak.read_text()) == doc                 # the file as it was
    assert json.loads(path.read_text()) == t.to_json()        # written back once
    again = Bindings.load(path, legacy_midi=None)
    assert again.notes == [] and not again.changed and capsys.readouterr().err == ""
    assert len(list(path.parent.glob("bindings.json.bak-*"))) == 1
    # the owner's own rows on the crossfader: another target, or the ground
    # with a different op — neither is the factory row, neither is touched
    for k, change in enumerate(({"target": "view.bright"}, {"op": "toggle"})):
        path, doc = write(tmp_path / f"mine{k}", **change)
        t = Bindings.load(path, legacy_midi=None)
        row, = [b for b in t.bindings if b.source == xf]
        assert (row.target, row.op) == (change.get("target", old.replace("overlay.", "output.")),
                                        change.get("op", "abs"))
        assert not any(b.target == "output.xfade" for b in t.bindings)
        if old.startswith("overlay."):       # (the old file moves to `bindings/4`, once)
            continue
        assert t.notes == [] and json.loads(path.read_text()) == doc
        assert not list(path.parent.glob("bindings.json.bak-*"))
