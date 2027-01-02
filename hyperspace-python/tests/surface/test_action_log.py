"""The action log: what a panel's batches and keys did, with what each value
was, is logged while it runs; refused, dry and another client's are not. The
log cuts into stretches, and a described stretch exports as `set` commands."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace

import glfw
import pytest
from support.presses import press_keys
from support.undo import boot, labels

from hyperspace import actionlog, devices, surface, ui_client, undo, writes
from hyperspace.surface import Batch, Command
from hyperspace.surface import actions as action_log
from hyperspace.surface.clients import CONTROLLER
from tools import action_pairs, action_review

SPEED, BRIGHT, FORM = "shape.1.speed", "shape.1.bright", "shape.1.form"


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    r.api = surface.Surface(deck=r.deck)
    r.panel = r.api.hello("panel", surface.PANEL)
    yield r
    action_log.stop(r.api)
    undo.install(None)


def land(r, *commands, by=None, **batch):
    c = by or r.panel
    return r.api.land(Batch(c.id, tuple(Command(*x) for x in commands), **batch), c)


def logged(r) -> tuple[Path, list[dict]]:
    """Stop the log and read it whole."""
    rec = action_log.of(r.api)
    assert land(r, ("actions", "", {"do": "stop"})).ok
    rec.log.close()
    assert rec.log.error == ""
    return rec.log.path, actionlog.read(rec.log.path)


def start(r):
    assert land(r, ("actions", "", {"do": "start"})).ok


def dos(records):
    return [x for x in records if x["t"] == "do"]


def test_the_log_is_in_the_machine_folder_and_says_each_value_before_and_after(rig):
    rig.reg[SPEED].set_norm(0.5)
    was = rig.reg[SPEED].norm
    start(rig)
    land(rig, ("set", SPEED, {"norm": 0.2}))
    path, records = logged(rig)
    assert path.parent == rig.lib.machine / "actions"
    assert [x["t"] for x in records] == ["start", "context", "do", "stop"]
    context, (do,) = records[1], dos(records)
    assert context["values"][SPEED][0] == pytest.approx(was, abs=1e-5)
    assert context["params"][FORM]["kind"] == "enum" and context["params"][FORM]["choices"]
    before, after = do["changes"][SPEED]
    assert before[0] == pytest.approx(was, abs=1e-5)
    assert after[0] == pytest.approx(rig.reg[SPEED].norm, abs=1e-5)
    assert do["commands"] == [{"verb": "set", "id": SPEED, "args": {"norm": 0.2}}]


def test_refused_dry_and_other_clients_batches_are_not_logged(rig):
    start(rig)
    other = rig.api.hello("telephone")
    assert land(rig, ("set", SPEED, {"norm": 0.1}), by=other).ok
    assert not land(rig, ("set", "no.such", {"norm": 0.1})).ok
    assert land(rig, ("set", BRIGHT, {"norm": 0.1}), dry=True).ok
    assert land(rig, ("claim", "note:0:59", {"words": "x"})).ok
    assert dos(logged(rig)[1]) == []


def test_only_the_panel_starts_or_reads_it(rig):
    other = rig.api.hello("telephone")
    assert not land(rig, ("actions", "", {"do": "start"}), by=other).ok
    assert not isinstance(rig.api.actions(other), dict)
    assert rig.api.actions(rig.panel)["on"] is False
    assert not land(rig, ("actions", "", {"do": "mark"})).ok


def test_starting_and_marking_make_no_undo_step(rig):
    steps = labels(rig)
    start(rig)
    assert land(rig, ("actions", "", {"do": "mark"})).ok
    assert labels(rig) == steps
    assert rig.api.actions(rig.panel)["marks"] == 1


def test_a_drag_is_one_change_in_one_stretch(rig):
    rig.reg[SPEED].set_norm(0.5)
    was = round(rig.reg[SPEED].norm * 100)
    start(rig)
    for i, (u, phase) in enumerate([(0.4, "begin"), (0.3, "perform"), (0.2, "perform")]):
        assert land(rig, ("set", SPEED, {"norm": u}), gesture="g", phase=phase).ok, i
    assert land(rig, gesture="g", phase="end").ok
    _, records = logged(rig)
    assert len(dos(records)) == 3                      # the raw stream stays
    us = action_pairs.units(records)
    assert len(us) == 1
    (s,) = action_pairs.stretches(us, {"starts": [1]})
    now = round(rig.reg[SPEED].norm * 100)
    assert s["commands"] == f"set {SPEED} {now}"
    (moved,) = action_pairs.stretches(
        us, {"starts": [1], "stretches": {"1": {"relative": [SPEED]}}})
    assert moved["commands"] == f"set {SPEED} {now - was:+d}"


def test_what_was_put_back_is_no_command_and_an_undo_is_said_by_its_values(rig):
    start(rig)
    land(rig, ("set", BRIGHT, {"norm": 0.2}))
    land(rig, ("set", FORM, {"choice": rig.reg[FORM].names[2]}))
    land(rig, ("undo", "", {}))
    us = action_pairs.units(logged(rig)[1])
    (s,) = action_pairs.stretches(us, {"starts": [1]})
    assert s["blockers"] == []
    assert s["commands"] == f"set {BRIGHT} 20"


def test_a_button_the_language_cannot_say_keeps_its_stretch_out_of_the_export(rig):
    start(rig)
    land(rig, ("set", BRIGHT, {"norm": 0.2}))
    land(rig, ("press", "shape.1.reset", {}))
    path, _ = logged(rig)
    got, left = action_pairs.pairs(path, {"starts": [1], "stretches": {"1": {"text": "x"}}})
    assert got == [] and left["not sayable"] == 1


def test_marks_and_pauses_cut_stretches_and_only_described_ones_export(rig):
    start(rig)
    land(rig, ("set", BRIGHT, {"norm": 0.2}))
    land(rig, ("actions", "", {"do": "mark"}))
    land(rig, ("select", "shape.1", {}))
    land(rig, ("set", SPEED, {"norm": 0.9}))
    path, records = logged(rig)
    us = action_pairs.units(records)
    assert action_pairs.starts(us) == [1, 2]
    us[2]["at"] = us[1]["end"] + 10
    assert action_pairs.starts(us, idle=3.0) == [1, 2]      # a selection stays with what follows
    us[1]["selects"] = False
    assert action_pairs.starts(us, idle=3.0) == [1, 2, 3]
    got, left = action_pairs.pairs(path, {"starts": [1, 2], "stretches": {
        "1": {"text": "dim it", "discard": True}, "2": {"text": "faster\nspeed it up"}}})
    assert [g["request"] for g in got] == ["faster", "speed it up"]
    assert got[0]["commands"].startswith(f"set {SPEED} ") and got[0]["selected"] == "shape.1"
    assert not any(left.values())


def _keys(rig, code):
    edges = SimpleNamespace(pressed=lambda c: c == code)
    watch = action_log.watcher(rig.api)
    with watch("key", "keys", rig.router):
        press_keys(rig.router, edges)


def test_a_key_that_writes_and_a_button_that_fires_are_logged(rig):
    start(rig)
    _keys(rig, glfw.KEY_PERIOD)
    _keys(rig, glfw.KEY_R)
    _keys(rig, glfw.KEY_F12)                    # no row: nothing to say
    step, press = dos(logged(rig)[1])
    assert step["via"] == "key" and step["commands"][0]["verb"] == "set" and SPEED in step["changes"]
    assert press["commands"] == [{"verb": "press", "id": "shape.1.reset", "args": {}}]
    assert press["gesture"] is None


def test_what_a_controller_writes_in_its_turn_is_logged_and_still_one_move(rig):
    class Stick(devices.Base):
        kind = "stick"

        def act(self, router):
            rig.reg[BRIGHT].nudge(-0.1)

    devs = devices.DeviceRegistry(devices=[Stick("pad", io=SimpleNamespace())])
    start(rig)
    was = rig.reg[BRIGHT].norm
    for k in range(3):
        devs.poll(1 / 60, k / 60, router=rig.router, watch=action_log.watcher(rig.api))
    rig.reg[SPEED].set_norm(0.9)                # outside any turn: nobody's move
    records = logged(rig)[1]
    assert [d["via"] for d in dos(records)] == ["device"] * 3
    assert {i for d in dos(records) for i in d["changes"]} == {BRIGHT}
    (unit,) = action_pairs.units(records)
    assert action_pairs.net([unit])[BRIGHT][0][0] == pytest.approx(was, abs=1e-5)


def test_a_desks_commands_are_logged_once_as_the_controllers_and_not_by_the_tap_too(rig):
    desk = rig.api.hello("apc40", CONTROLLER)

    class Desk(devices.Base):
        kind = "midi"

        def poll(self, dt, now):
            for verb, pid, args in self.entry["does"].pop(0):
                assert land(rig, (verb, pid, args), by=desk).ok

    does = [[("set", BRIGHT, {"norm": 0.2})], [("set", BRIGHT, {"norm": 0.2})],
            [("set", BRIGHT, {"norm": 0.6}), ("press", "shape.1.reset", {})]]
    devs = devices.DeviceRegistry(devices=[Desk("apc40", {"does": does}, io=SimpleNamespace())])
    start(rig)
    for k in range(3):
        devs.poll(1 / 60, k / 60, router=rig.router, watch=action_log.watcher(rig.api))
    assert not devs.error and writes.tap is None
    first, second, press = dos(logged(rig)[1])                  # (what moved nothing is no action)
    assert [r["seq"] for r in (first, second, press)] == [1, 2, 3]
    assert {r["via"] for r in (first, second, press)} == {"device"}
    assert first["commands"] == [{"verb": "set", "id": BRIGHT, "args": {"norm": 0.2}}]
    assert first["gesture"] == second["gesture"] == "device:apc40" and press["gesture"] is None
    assert list(second["changes"]) == [BRIGHT] and press["commands"][0]["verb"] == "press"


def test_a_log_that_raises_stops_and_neither_key_nor_batch_does(rig):
    start(rig)
    action_log.of(rig.api).context = lambda *a: 1 / 0
    before = rig.reg[SPEED].norm
    _keys(rig, glfw.KEY_PERIOD)
    assert rig.reg[SPEED].norm != before
    assert action_log.of(rig.api) is None and writes.tap is None
    assert "ZeroDivisionError" in rig.api.actions(rig.panel)["error"]
    start(rig)
    action_log.of(rig.api).context = lambda *a: 1 / 0
    assert land(rig, ("set", BRIGHT, {"norm": 0.3})).ok
    assert rig.reg[BRIGHT].norm == pytest.approx(0.3, abs=0.02)


def test_a_log_cut_off_mid_line_reads_to_its_last_whole_record(rig, tmp_path):
    start(rig)
    land(rig, ("set", BRIGHT, {"norm": 0.2}))
    path, records = logged(rig)
    path.write_text(path.read_text() + '{"t":"do","se')
    assert actionlog.read(path) == records
    other = tmp_path / "other.jsonl"
    other.write_text('{"a":1}\n')
    with pytest.raises(ValueError):
        actionlog.read(other)


def test_the_review_page_saves_and_exports_and_answers_this_address_alone(rig):
    start(rig)
    land(rig, ("set", BRIGHT, {"norm": 0.2}))
    path, _ = logged(rig)
    server = ThreadingHTTPServer(("127.0.0.1", 0), action_review.handler(path.parent, "k3y"))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}"

    def ask(route, body=None, **headers):
        req = urllib.request.Request(url + route, data=body, headers={"X-Key": "k3y", **headers})
        with urllib.request.urlopen(req, timeout=5) as got:
            return got.read().decode()

    try:
        assert "Action review" in ask("/?key=k3y", **{"X-Key": ""})
        seen = json.loads(ask(f"/api/log?name={path.name}"))
        review = seen["review"]
        review["stretches"] = {"1": {"text": "dim it"}}
        body = json.dumps({"review": review}).encode()
        ask(f"/api/log?name={path.name}", body, **{"Content-Type": "application/json"})
        assert json.loads(ask("/api/export"))["pairs"] == 1
        for route, extra, sent in (("/api/logs", {"Host": "elsewhere.example"}, None),
                                   ("/", {"X-Key": ""}, None),
                                   (f"/api/log?name={path.name}", {"X-Key": "guess"}, None),
                                   ("/api/log?name=../x.jsonl", {}, None),
                                   (f"/api/log?name={path.name}", {"Content-Type": "text/plain"}, body)):
            with pytest.raises(urllib.error.HTTPError):
                ask(route, sent, **extra)
    finally:
        server.shutdown()
        server.server_close()


def test_a_log_that_cannot_be_written_ends_and_says_why_until_it_is_read(rig):
    folder = rig.lib.machine / "actions"
    folder.write_text("a file where the folder goes")
    start(rig)
    log = rig.api.__dict__["recorder_of_actions"].log
    log._thread.join(5)
    assert land(rig, ("set", BRIGHT, {"norm": 0.2})).ok
    got = rig.api.actions(rig.panel)
    assert got["on"] is False and "FileExistsError" in got["error"]
    assert log._queue.empty()
    assert land(rig, ("actions", "", {"do": "stop"})).ok       # sent before the failure was seen
    assert "FileExistsError" in rig.api.actions(rig.panel)["error"]
    assert land(rig, ("actions", "", {"do": "read"})).ok
    assert rig.api.actions(rig.panel)["error"] == ""
    folder.unlink()
    start(rig)
    assert logged(rig)[1][0]["t"] == "start"


def test_a_panel_on_an_engine_with_no_log_shows_none(rig):
    client = ui_client.PanelClient.__new__(ui_client.PanelClient)
    client.api, client.me = SimpleNamespace(), rig.panel
    assert client.action_log() is None


def _do(seq, deck, pid, before, after, at=0.0, via="device", kind="set"):
    return {"t": "do", "seq": seq, "via": via, "deck_n": deck, "gesture": f"{via}:x", "at": at,
            "commands": [{"verb": kind, "id": pid, "args": {}}],
            "changes": {pid: [[before, before], [after, after]]}, "reshaped": False, "failed": False}


def _context(deck, patch):
    return {"t": "context", "deck_n": deck, "patch": patch, "at": 0.0,
            "params": {SPEED: {"label": "Speed", "kind": "continuous"},
                       "preset.select": {"label": "Patch", "kind": "enum"}}}


def test_two_decks_are_two_stretches_and_joined_by_hand_are_not_exported():
    us = action_pairs.units([_context(1, "one"), _context(2, "two"),
                             _do(1, 1, SPEED, 0.2, 0.5), _do(2, 2, SPEED, 0.5, 0.2)])
    assert action_pairs.starts(us) == [1, 2]
    first, second = action_pairs.stretches(us, {"starts": [1, 2]})
    assert (first["patch"], first["commands"]) == ("one", f"set {SPEED} 50")
    assert (second["patch"], second["commands"]) == ("two", f"set {SPEED} 20")
    (joined,) = action_pairs.stretches(us, {"starts": [1]})
    assert joined["blockers"] == ["two decks in one stretch"]


def test_a_bank_pad_is_a_load_and_no_choice_to_export():
    us = action_pairs.units([_context(1, "one"), _do(1, 1, SPEED, 0.2, 0.5),
                             _do(2, 1, "preset.select", 0.0, 0.5, at=2.0)])
    assert action_pairs.starts(us) == [1, 2]
    assert action_pairs.stretches(us, {"starts": [1, 2]})[1]["blockers"] == [
        "loads a patch from the bank"]


def test_a_load_is_a_unit_of_its_own_between_moves_of_one_controller():
    us = action_pairs.units([_context(1, "one"), _do(1, 1, SPEED, 0.2, 0.5),
                             _do(2, 1, "preset.select", 0.0, 0.5, at=0.2),
                             _do(3, 1, SPEED, 0.5, 0.7, at=0.4)])
    assert [u["seq"] for u in us] == action_pairs.starts(us) == [1, 2, 3]
    first, load, last = action_pairs.stretches(us, {"starts": [1, 2, 3]})
    assert (first["blockers"], last["blockers"]) == ([], []) and load["blockers"]
    assert (first["commands"], last["commands"]) == (f"set {SPEED} 50", f"set {SPEED} 70")


def test_a_write_that_fails_after_stop_is_still_said(rig):
    start(rig)
    log = action_log.of(rig.api).log
    assert land(rig, ("actions", "", {"do": "stop"})).ok
    log._thread.join(5)
    log.error = "disk full"                     # as the writer says it, after the stop landed
    assert rig.api.actions(rig.panel)["error"] == "disk full"
    start(rig)
    logged(rig)
    assert rig.api.actions(rig.panel)["error"] == ""


def test_each_decks_context_is_said_once_however_the_hands_alternate(tmp_path):
    rec = action_log.Recorder(tmp_path)
    decks = []
    for name in ("one", "two"):
        r = boot(tmp_path / name)
        decks.append(r.deck)
    room = SimpleNamespace(meta=SimpleNamespace(decks=decks), words=lambda d: "a deck")
    for _ in range(3):
        for d in decks:
            rec.context(room, d)
    rec.log.close()
    undo.install(None)
    assert [x["deck_n"] for x in actionlog.read(rec.log.path) if x["t"] == "context"] == [1, 2]
