"""The loaded patch as one blob, and what a DAW plugin reads of it: a client
takes the patch out as its file's text, hands it back in as one undo step
its own undo takes back, and is refused in words, with nothing written, a
blob from a newer or an older build, one that is no patch, and a load on
air it did not ask for. The snapshot says the patch's name, whether it is
dirty and the lanes' labels and routes; the event feed says ``edited`` when
another client edits the patch, at most once a second, and again when a
save makes it clean."""

from __future__ import annotations

import json

import pytest
from support.undo import DT, SETTLE, boot
from support.wire import ROOT

from hyperspace import routing, schema, surface, undo
from hyperspace.library import LOADABLE
from hyperspace.routing import Binding
from hyperspace.surface import Batch, ClientsDevice, Command, blob
from hyperspace.surface.read import EDITED_IDLE_S, EDITED_S
from hyperspace.surface.refusal import BAD_COMMAND, BAD_VALUE, REFUSED, ROLE

PID = "shape.1.bright"


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    r.table.set_routes([])
    undo.install(r.undo)
    r.api = surface.Surface(deck=r.deck)
    r.cd = ClientsDevice(r.api)
    r.panel = r.api.hello("panel", role=surface.PANEL)
    _frame(r, SETTLE)
    assert r.lib.save_as(LOADABLE, "kept")
    _frame(r, SETTLE)
    yield r
    undo.install(None)


def _frame(r, n: int = 1) -> None:
    for _ in range(n):
        r.t += DT
        r.clock.tick(r.t)
        r.cd.poll(DT, r.t)
        r.undo.tick(r.t)
        r.meta_undo.tick(r.t)
        r.reg.apply()


def _send(r, *cmds, c=None):
    got = []
    who = c or r.panel
    r.cd.send(who, Batch(who.id, tuple(cmds)), got.append)
    _frame(r)
    return got[0]


def _plugin(r):
    return r.api.hello("daw", role=surface.PLUGIN)


def _out(r, c) -> dict:
    got = _send(r, Command("patch_out"), c=c)
    assert got.ok, got.refusal
    return got.results[0]


def _in(r, c, text, **args):
    return _send(r, Command("patch_in", "", {"patch": text, **args}), c=c)


def _edited(r, since: int) -> list[dict]:
    return [e for e in r.api.events(since)["events"] if e["kind"] == "edited"]


# ---- out ----


def test_patch_out_is_the_text_a_save_of_the_loaded_patch_writes(rig):
    got = _out(rig, _plugin(rig))
    assert got["schema"] == schema.SAVE_SCHEMA and got["name"] == "kept"
    assert got["dirty"] is False and got["unsaved"] is False
    assert got["patch"] == rig.lib.path_of(LOADABLE, "kept").read_text()
    assert json.loads(got["patch"])["schema"] == schema.SAVE_SCHEMA


def test_patch_out_writes_nothing_and_is_no_undo_step(rig):
    steps = len(rig.undo.stack)
    _out(rig, _plugin(rig))
    _frame(rig, SETTLE)
    assert len(rig.undo.stack) == steps


def test_the_number_of_a_load_stays_through_edits_and_saves_and_an_undo_puts_it_back(rig):
    c = _plugin(rig)
    was = _out(rig, c)["load"]
    rig.reg[PID].set_norm(0.9)
    _frame(rig, SETTLE)
    rig.loaded_patch.save_as("kept")
    assert rig.undo.undo()
    _frame(rig)
    assert _out(rig, c)["load"] == was
    rig.loaded_patch.load("kept")
    again = _out(rig, c)
    assert again["load"] != was
    third = _in(rig, c, again["patch"], air=True).results[0]["load"]
    assert third not in (was, again["load"]) and _out(rig, c)["load"] == third
    assert rig.undo.undo()
    _frame(rig)
    assert _out(rig, c)["load"] == again["load"]
    assert rig.undo.redo()
    _frame(rig)
    assert _out(rig, c)["load"] == third


def test_patch_out_says_the_patch_is_dirty_once_it_moved(rig):
    rig.reg[PID].set_norm(0.9)
    got = _out(rig, _plugin(rig))
    assert got["dirty"] is True
    assert json.loads(got["patch"])["values"][PID] == pytest.approx(rig.reg[PID].base)


# ---- in ----


def test_patch_in_restores_the_patch_and_one_undo_of_the_plugins_takes_it_back(rig):
    daw = _plugin(rig)
    blob = _out(rig, daw)["patch"]
    was = rig.reg[PID].base
    rig.reg[PID].set_norm(0.95)
    _frame(rig, SETTLE)
    moved = rig.reg[PID].base
    assert moved != pytest.approx(was)
    metas = len(rig.meta_undo.stack)
    got = _in(rig, daw, blob, air=True)
    assert got.ok, got.refusal
    assert got.results[0]["name"] == "kept" and got.results[0]["current"] == "kept"
    assert len(rig.meta_undo.stack) == metas          # the patch's side alone
    assert rig.reg[PID].base == pytest.approx(was)
    assert rig.undo.stack[-1].label == "daw: patch_in kept"
    assert rig.loaded_patch.is_dirty() is False
    back = _send(rig, Command("undo"), c=daw)
    assert back.ok, back.refusal
    assert rig.reg[PID].base == pytest.approx(moved)


def test_a_patch_handed_in_is_unsaved_so_a_save_never_writes_over_the_librarys_file(rig):
    daw = _plugin(rig)
    blob = _out(rig, daw)["patch"]
    on_disk = rig.lib.path_of(LOADABLE, "kept").read_text()
    assert _in(rig, daw, blob, air=True).ok
    assert rig.lib.unsaved(LOADABLE)
    got = _send(rig, Command("save", LOADABLE))
    assert not got.ok and got.refusal.code == REFUSED
    assert rig.lib.path_of(LOADABLE, "kept").read_text() == on_disk


def test_patch_in_lands_off_air_unless_it_says_air(rig):
    daw = _plugin(rig)
    blob = _out(rig, daw)["patch"]
    got = _in(rig, daw, blob)
    assert not got.ok and got.refusal.code == REFUSED
    assert got.refusal.words == ("the deck is on air: a loadable patch loads off air; "
                                 "say air to load it on air")


def _refused_whole(r, daw, text) -> object:
    rig_steps, base = len(r.undo.stack), r.reg[PID].base
    got = _in(r, daw, text, air=True)
    assert not got.ok
    assert len(r.undo.stack) == rig_steps and r.reg[PID].base == base
    return got.refusal


def test_a_blob_from_a_newer_build_is_refused_whole_saying_to_update(rig):
    daw = _plugin(rig)
    doc = json.loads(_out(rig, daw)["patch"])
    doc["schema"] = f"{schema.LOADABLE_KIND}/{schema.SAVE_VERSION + 1}"
    doc["values"][PID] = 0.0
    why = _refused_whole(rig, daw, json.dumps(doc))
    assert why.code == REFUSED and "saved by a newer build" in why.words


def test_a_blob_from_an_older_build_is_refused_naming_the_tool_that_lifts_it(rig):
    daw = _plugin(rig)
    doc = json.loads(_out(rig, daw)["patch"])
    doc["schema"] = f"{schema.LOADABLE_KIND}/{schema.SAVE_VERSION - 1}"
    why = _refused_whole(rig, daw, json.dumps(doc))
    assert why.code == REFUSED and schema.MIGRATE_TOOL in why.words


@pytest.mark.parametrize("text, words", [
    ("{not json", "is not a loadable patch's text"),
    ("[1, 2]", "a list, not an object"),
    (json.dumps({"schema": schema.SAVE_SCHEMA, "values": {}}), "names no patch"),
])
def test_a_blob_that_is_no_patch_is_refused_in_words(rig, text, words):
    why = _refused_whole(rig, _plugin(rig), text)
    assert why.code == BAD_VALUE and words in why.words


def test_a_blob_that_is_not_text_is_refused(rig):
    why = _refused_whole(rig, _plugin(rig), {"schema": schema.SAVE_SCHEMA})
    assert why.code == BAD_VALUE and why.words == "patch_in takes patch as the text patch_out gave, not dict"


def test_the_blob_verbs_are_a_batch_of_their_own(rig):
    daw = _plugin(rig)
    got = _send(rig, Command("patch_out"), Command("set", PID, {"norm": 0.5}), c=daw)
    assert not got.ok and got.refusal.code == BAD_COMMAND


def test_a_performer_may_not_take_the_patch_out_or_hand_one_in(rig):
    tel = rig.api.hello("telephone")
    got = _send(rig, Command("patch_out"), c=tel)
    assert not got.ok and got.refusal.code == ROLE
    assert got.refusal.words == "a performer client may not patch_out"


# ---- what the plugin reads: the snapshot ----


def test_the_snapshot_says_the_loaded_patch_its_dirt_and_the_lanes(rig):
    daw = _plugin(rig)
    snap = rig.api.snapshot(daw)
    assert snap["loaded"] == {"name": "kept", "dirty": False, "unsaved": False, "on_air": True,
                              "status": rig.lib.status, "warning": rig.lib.warning,
                              "said": {k: int(v) for k, v in rig.lib.said.items()}}
    rig.router.labels["host"] = ["Hyperspace 1", "Hyperspace 2"]
    rig.table.set_routes([Binding("host:1", PID, "push", 0.5)])
    rig.api.now += 1.0
    snap = rig.api.snapshot(daw)
    assert snap["loaded"]["dirty"] is True        # a route is part of the patch
    assert snap["lanes"]["host"] == [
        {"label": "Hyperspace 1", "to": []},
        {"label": "Hyperspace 2", "to": [{"id": PID, "op": "push", "enabled": True}]}]


def test_no_row_of_the_meta_controllers_desk_reads_a_lane(rig):
    with pytest.raises(ValueError, match="is not an op for a host source"):
        rig.table.add(Binding("host:0", "output.dim", "set", 0.5))
    assert not routing.is_meta_row(Binding("host:0", PID, "push", 0.5))


def test_the_description_of_a_shown_param_says_its_widget_range_and_readout(rig):
    got = rig.api.describe(_plugin(rig), [PID, "shape.1.form", "shape.1.points", "nope"])
    assert set(got) == {PID, "shape.1.form", "shape.1.points"}
    assert got["shape.1.form"]["kind"] == "enum" and got["shape.1.form"]["choices"]
    assert got["shape.1.points"]["kind"] == "toggle"
    rec = got[PID]
    assert rec["kind"] == "continuous" and rec["widget"] in ("slider", "knob")
    assert {"lo", "hi", "label", "group", "readout", "ends", "marks", "writable"} <= set(rec)
    assert rec["writable"] is True


# ---- the edited event ----


def _tracked(r):
    """A plugin connected and its first look taken."""
    daw = _plugin(r)
    _frame(r)
    return daw


def test_an_edit_by_another_client_is_said_edited_and_dirty(rig):
    _tracked(rig)
    seq = rig.api.watched.seq
    assert _send(rig, Command("set", PID, {"norm": 0.9})).ok
    _frame(rig, round(EDITED_S / DT) + 1)
    got = _edited(rig, seq)
    assert got == [{"seq": got[0]["seq"], "kind": "edited", "deck": "the deck", "dirty": True,
                    "name": "kept"}]


def test_an_editing_session_is_said_at_most_once_a_second(rig):
    _tracked(rig)
    seq, heard = rig.api.watched.seq, []
    frames = round(EDITED_S / DT)
    for k in range(2 * frames + 2):
        rig.reg[PID].set_norm(0.3 + 0.3 * k / (2 * frames))
        _frame(rig)
        heard += _edited(rig, seq)          # read each frame, as a client follows the feed
        seq = rig.api.watched.seq
    assert len(heard) == 2


def test_a_steady_editor_holds_one_edited_event_in_the_log(rig):
    _tracked(rig)
    for k in range(round(3 * EDITED_S / DT)):
        rig.reg[PID].set_norm(0.3 + 0.001 * k)
        _frame(rig)
    kinds = [e["kind"] for e in rig.api.watched.log]
    assert kinds.count("edited") == 1 and kinds.count("serial") == 1


def test_a_save_that_makes_the_patch_clean_is_said_edited(rig):
    _tracked(rig)
    rig.reg[PID].set_norm(0.9)
    _frame(rig, round(EDITED_S / DT) + 1)
    seq = rig.api.watched.seq
    assert _send(rig, Command("save", LOADABLE)).ok
    _frame(rig)
    got = _edited(rig, seq)
    assert [e["dirty"] for e in got] == [False]


def test_a_load_of_a_clean_patch_onto_a_clean_one_is_said_by_its_patch_event_alone(rig):
    _tracked(rig)
    seq = rig.api.watched.seq
    assert _send(rig, Command("load", LOADABLE, {"name": "kept", "air": True})).ok
    _frame(rig)
    kinds = [e["kind"] for e in rig.api.events(seq)["events"]]
    assert "patch" in kinds and "edited" not in kinds


def test_nothing_is_compared_while_only_a_panel_is_connected(rig, monkeypatch):
    calls = []
    sign = rig.loaded_patch.signature
    monkeypatch.setattr(rig.loaded_patch, "signature", lambda: calls.append(1) or sign())
    seq = rig.api.watched.seq
    rig.reg[PID].set_norm(0.9)
    _frame(rig, round(EDITED_IDLE_S / DT) + 2)
    assert calls == [] and _edited(rig, seq) == []


def test_an_idle_engine_compares_the_patch_only_every_few_seconds(rig, monkeypatch):
    _tracked(rig)
    calls = []
    sign = rig.loaded_patch.signature
    monkeypatch.setattr(rig.loaded_patch, "signature", lambda: calls.append(1) or sign())
    _frame(rig, round(EDITED_IDLE_S / DT) + 2)
    assert len(calls) == 1


def test_a_patch_handed_in_is_not_replaced_when_the_librarys_file_of_its_name_changes(rig):
    daw = _plugin(rig)
    doc = json.loads(_out(rig, daw)["patch"])
    doc["values"][PID] = 3.0
    assert _in(rig, daw, json.dumps(doc), air=True).ok
    path = rig.lib.path_of(LOADABLE, "kept")
    path.write_text(path.read_text().replace('"schema"', ' "schema"', 1))
    rig.lib.poll(now=1e9)
    assert rig.reg[PID].base == pytest.approx(3.0) and rig.lib.current(LOADABLE) == "kept"


def test_a_load_that_fails_at_landing_is_said_in_words_and_leaves_no_step(rig):
    daw = _plugin(rig)
    doc = json.loads(_out(rig, daw)["patch"])
    doc["routes"] = [{"not": "a row"}]
    got = _refused_whole(rig, daw, json.dumps(doc))
    assert got.code == "failed" and got.words.startswith("patch_in raised RuntimeError: library: ")


def test_a_plugin_asks_a_bounded_description_at_most_four_times_a_second(rig):
    daw = _plugin(rig)
    assert PID in rig.api.describe(daw, [PID])
    busy = rig.api.describe(daw, [PID])
    assert busy.code == "busy"
    rig.api.now += 1.0
    many = rig.api.describe(daw, [f"x.{i}" for i in range(257)])
    assert many.code == BAD_VALUE and many.words.startswith("257 params asked to be described")
    for _ in range(3):
        assert PID in rig.api.describe(rig.panel, [PID])          # a panel's are unpaced


def test_a_patch_that_will_not_read_is_looked_at_only_when_next_due(rig, monkeypatch):
    calls = []

    def broken():
        calls.append(1)
        raise ValueError("half landed")
    monkeypatch.setattr(rig.loaded_patch, "signature", broken)
    _plugin(rig)
    rig.reg[PID].set_norm(0.9)
    _frame(rig, round(EDITED_S / DT) - 2)
    assert len(calls) == 1


def test_a_blob_over_the_largest_a_message_carries_is_refused_in_words(rig):
    daw = _plugin(rig)
    doc = json.loads(_out(rig, daw)["patch"])
    doc["note"] = "x" * blob.PATCH_MAX
    why = _refused_whole(rig, daw, json.dumps(doc))
    assert why.code == BAD_VALUE
    assert why.words.startswith("patch_in: the patch is ") and why.words.endswith(
        "KB as a request carries it; a blob is 60 KB at most, so it crosses the transport "
        "in one message")


def test_a_patch_too_large_to_come_back_in_is_not_taken_out(rig, monkeypatch):
    monkeypatch.setattr(blob, "PATCH_MAX", 100)
    got = _send(rig, Command("patch_out"), c=_plugin(rig))
    assert not got.ok and got.refusal.code == BAD_VALUE
    assert got.refusal.words.startswith("patch_out: the patch is ")


def test_the_largest_patch_in_the_library_fits_a_blob():
    largest = max(len(json.dumps(p.read_text())) for p in (ROOT / "loadable").rglob("*.json"))
    assert largest <= blob.PATCH_MAX


def test_a_patch_of_words_outside_ascii_is_measured_as_its_request_carries_it(rig):
    daw = _plugin(rig)
    doc = json.loads(_out(rig, daw)["patch"])
    doc["note"] = "é" * 12_000          # 24 KB as UTF-8, 72 KB escaped into a request
    rig.loaded_patch.note = doc["note"]
    got = _send(rig, Command("patch_out"), c=daw)
    assert not got.ok and got.refusal.words.startswith("patch_out: the patch is ")
    why = _refused_whole(rig, daw, json.dumps(doc, ensure_ascii=False))
    assert why.code == BAD_VALUE and why.words.startswith("patch_in: the patch is ")


def test_every_blob_patch_out_gives_fits_one_request_to_the_server(rig):
    daw = _plugin(rig)
    rig.loaded_patch.note = "é"
    one = len(json.dumps(_out(rig, daw)["patch"]))
    rig.loaded_patch.note = "é" * 2
    each = len(json.dumps(_out(rig, daw)["patch"])) - one
    rig.loaded_patch.note = "é" * (1 + (blob.PATCH_MAX - one) // each)       # at the limit
    text = _out(rig, daw)["patch"]
    assert len(json.dumps(text)) > blob.PATCH_MAX - each
    request = json.dumps({"op": "batch", "ask": 2**31, "batch": {
        "client": "d" * 64, "label": "", "epoch": 2**31,
        "commands": [{"verb": "patch_in", "id": "", "patch": text, "air": True}]}})
    assert len(request) <= 64 * 1024
