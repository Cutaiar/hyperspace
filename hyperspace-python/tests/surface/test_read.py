"""What a client reads through the control API: a snapshot on request, the
descriptions in the parameter surface's schema, an event feed of what
changed (never values), and a fast feed of the ids it watches, latest-wins."""

from __future__ import annotations

import json

import pytest
from support.undo import DT, boot

from hyperspace import geometry, surface, undo
from hyperspace.routing import Binding
from hyperspace.surface import Batch, ClientsDevice, Command
from hyperspace.surface import read as reading
from hyperspace.surface.schema import named_tapers, param_record


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    r.table.set_routes([])
    r.api = surface.Surface(deck=r.deck)
    r.cd = ClientsDevice(r.api)
    yield r
    undo.install(None)


def _frame(r, n: int = 1) -> None:
    for _ in range(n):
        r.t += DT
        r.clock.tick(r.t)
        r.cd.poll(DT, r.t)
        r.reg.apply()


def _row(snap, pid):
    cols = snap["values"]["columns"]
    row = next(x for x in snap["values"]["rows"] if x[0] == pid)
    return dict(zip(cols, row, strict=True))


def _kinds(r, since=0):
    return [e["kind"] for e in r.api.events(since)["events"]]


# ---- the snapshot

def test_a_snapshot_is_the_clients_deck_as_it_stands_and_is_json(rig):
    t = rig.api.hello("telephone")
    rig.table.add(Binding("hand:0", "shape.1.bright", "push", 0.25))
    rig.reg["shape.1.bright"].set_norm(0.4)
    snap = json.loads(json.dumps(rig.api.snapshot(t)))
    assert snap["schema"] == "hyperspace.control/1+snapshot"
    assert snap["deck"] == "the deck" and snap["epoch"] == rig.api.epoch_of(rig.deck)
    assert snap["client"] == "telephone" and snap["role"] == "performer"
    bright = _row(snap, "shape.1.bright")
    assert bright["norm"] == pytest.approx(0.4) and bright["text"] == rig.reg["shape.1.bright"].text()
    assert bright["owner"] == "hand:0" and bright["owner_words"]
    assert bright["writable"] is True and _row(snap, "output.dim")["writable"] is False
    assert not any(x[0] == "shape.1.reset" for x in snap["values"]["rows"])     # a trigger has no value
    assert snap["graph"] == rig.loaded_patch.graph.doc
    assert {"source": "hand:0", "target": "shape.1.bright"}.items() <= snap["routes"][0].items()
    assert snap["clients"] == [{"id": "telephone", "role": "performer", "deck": "the deck",
                                "selected": None}]


def test_a_snapshot_says_an_armed_learn_and_a_running_ramp(rig):
    t = rig.api.hello("telephone")
    rig.deck.learn.arm("shape.1.speed")
    rig.cd.send(t, Batch(t.id, (Command("ramp", "shape.1.bright", {"norm": 1.0, "over": 4}),)))
    _frame(rig, 2)
    snap = rig.api.snapshot(t)
    assert _row(snap, "shape.1.speed")["learning"] is True
    assert [g["id"] for g in snap["ramps"]] == ["shape.1.bright"] and snap["ramps"][0]["unit"] == "s"


def test_an_idle_engine_builds_no_snapshot_and_says_nothing(rig, monkeypatch):
    t = rig.api.hello("telephone")
    _frame(rig)
    seq = rig.api.watched.seq

    def no(*a, **k):
        raise AssertionError("a snapshot built unasked")
    monkeypatch.setattr(reading, "snapshot", no)
    monkeypatch.setattr(rig.api, "snapshot", no)
    rig.api.subscribe(t, [])
    _frame(rig, 30)
    assert rig.api.watched.seq == seq


# ---- the descriptions

def test_the_descriptions_are_the_parameter_surfaces_records_less_the_values(rig):
    t = rig.api.hello("telephone")
    d = json.loads(json.dumps(rig.api.describe(t)))
    assert d["schema"] == "hyperspace.param-surface/1"
    rec = next(x for x in d["params"] if x["id"] == "shape.1.speed")
    same = param_record(rig.reg["shape.1.speed"], named_tapers())
    for k in ("default", "default_norm", "default_text"):
        same.pop(k, None)
        assert k not in rec
    assert {k: v for k, v in rec.items() if k != "writable"} == json.loads(json.dumps(same))
    assert rec["writable"] is True
    assert next(x for x in d["params"] if x["id"] == "output.dim")["writable"] is False


# ---- the events

def test_a_batch_says_who_wrote_what_and_the_serial_moves(rig):
    t = rig.api.hello("telephone")
    _frame(rig)
    seq = rig.api.watched.seq
    rig.cd.send(t, Batch(t.id, (Command("set", "shape.1.bright", {"norm": 0.3}),)))
    _frame(rig)
    events = rig.api.events(seq)["events"]
    written = next(e for e in events if e["kind"] == "written")
    assert written["by"] == "telephone" and written["ids"] == ["shape.1.bright"]
    assert any(e["kind"] == "serial" for e in events)
    assert all("norm" not in e and "value" not in e for e in events)      # events, never values


def test_a_graph_landing_a_table_edit_and_a_load_are_each_said(rig):
    rig.api.hello("telephone")
    _frame(rig)
    seq = rig.api.watched.seq
    gs = rig.loaded_patch.graph
    gs.land(gs.spec, gs.doc)
    _frame(rig)
    graph = [e for e in rig.api.events(seq)["events"] if e["kind"] == "graph"]
    assert graph and graph[0]["epoch"] == rig.api.epoch_of(rig.deck)
    seq = rig.api.watched.seq
    rig.table.add(Binding("hand:0", "shape.1.bright", "push", 0.25))
    _frame(rig)
    assert "table" in _kinds(rig, seq)
    seq = rig.api.watched.seq
    rig.loaded_patch.landing = ("kinetic-tunnel", None, None)
    _frame(rig)
    patch = [e for e in rig.api.events(seq)["events"] if e["kind"] == "patch"]
    assert patch == [{"seq": patch[0]["seq"], "kind": "patch", "deck": "the deck", "name": "kinetic-tunnel"}]


def test_a_client_coming_and_going_and_a_ramp_ending_are_said(rig):
    t = rig.api.hello("telephone")
    rig.cd.send(t, Batch(t.id, (Command("ramp", "shape.1.bright", {"norm": 1.0, "over": 0.1}),)))
    _frame(rig, 10)
    rig.api.bye(t.id)
    events = rig.api.events(0)["events"]
    assert events[0]["kind"] == "client" and events[0]["here"] is True
    ramp = next(e for e in events if e["kind"] == "ramp")
    assert ramp["id"] == "shape.1.bright" and ramp["by"] == "telephone" and ramp["landed"] is True
    assert events[-1]["kind"] == "client" and events[-1]["here"] is False


def test_a_reader_that_fell_off_the_log_is_told_gap(rig):
    for i in range(reading.EVENTS + 10):
        rig.api.watched.say({"kind": "table", "deck": "the deck"})
    got = rig.api.events(3)
    assert got["events"] == [{"seq": got["seq"], "kind": "gap"}]
    latest = rig.api.events(got["seq"] - 2)["events"]
    assert [e["seq"] for e in latest] == [got["seq"] - 1, got["seq"]]


# ---- the fast feed

def test_a_fast_feed_sends_what_it_watches_once_then_only_what_changed(rig):
    t = rig.api.hello("telephone")
    said = rig.api.subscribe(t, ["shape.1.bright", "shape.1.speed", "nope.1.x"])
    assert said == {"ids": ["shape.1.bright", "shape.1.speed"], "unknown": ["nope.1.x"], "unwatched": []}
    _frame(rig)
    first = rig.api.take_feed(t)
    assert set(first) == {"shape.1.bright", "shape.1.speed"}
    _frame(rig)
    assert rig.api.take_feed(t) == {}
    rig.reg["shape.1.bright"].set_norm(0.2)
    _frame(rig)
    rig.reg["shape.1.bright"].set_norm(0.7)
    _frame(rig)
    got = rig.api.take_feed(t)
    assert list(got) == ["shape.1.bright"] and got["shape.1.bright"]["norm"] == pytest.approx(0.7)


def test_a_fast_feed_marks_a_performer_and_an_armed_learn(rig):
    t = rig.api.hello("telephone")
    rig.api.subscribe(t, ["shape.1.bright"])
    _frame(rig)
    assert rig.api.take_feed(t)["shape.1.bright"]["owned"] is False
    rig.table.add(Binding("hand:0", "shape.1.bright", "push", 0.25))
    rig.deck.learn.arm("shape.1.bright")
    _frame(rig)
    got = rig.api.take_feed(t)["shape.1.bright"]
    assert got["owned"] is True and got["learning"] is True


def test_a_client_that_watches_nothing_is_sent_nothing(rig):
    t = rig.api.hello("telephone")
    rig.api.subscribe(t, ["shape.1.bright"])
    rig.api.subscribe(t, [])
    rig.reg["shape.1.bright"].set_norm(0.1)
    _frame(rig)
    assert t.feed is None and rig.api.take_feed(t) == {}


def test_a_client_reads_one_snapshot_a_quarter_second_at_most(rig):
    t, other = rig.api.hello("telephone"), rig.api.hello("plugin", role=surface.PLUGIN)
    assert isinstance(rig.api.snapshot(t), dict)
    again = rig.api.snapshot(t)
    assert isinstance(again, surface.Refusal) and again.code == "busy"
    assert isinstance(rig.api.snapshot(other), dict)
    _frame(rig, 16)
    assert isinstance(rig.api.snapshot(t), dict)


def test_a_surface_from_before_a_hot_reload_still_reads(rig):
    t = rig.api.hello("telephone")
    del rig.api.__dict__["watch"]
    del t.__dict__["feed"]
    _frame(rig)
    assert rig.api.events(0)["seq"] == 0 and rig.api.take_feed(t) == {}


def test_the_descriptions_read_the_effect_files_once_and_are_paced(rig, monkeypatch):
    from hyperspace.surface import schema
    calls = []
    real = schema.amount_tapers
    monkeypatch.setattr(schema, "amount_tapers", lambda: calls.append(1) or real())
    t = rig.api.hello("telephone")
    assert isinstance(rig.api.describe(t), dict) and len(calls) == 1
    again = rig.api.describe(t)
    assert isinstance(again, surface.Refusal) and again.code == "busy"


def test_a_param_that_will_not_read_is_skipped_and_the_other_feeds_go_on(rig):
    t, other = rig.api.hello("telephone"), rig.api.hello("plugin", role=surface.PLUGIN)
    rig.api.subscribe(t, ["shape.1.bright"])
    rig.api.subscribe(other, ["shape.1.speed"])
    rig.reg["shape.1.bright"].fmt = lambda v: 1 / 0
    _frame(rig)
    assert rig.api.take_feed(t) == {} and "shape.1.speed" in rig.api.take_feed(other)
    assert rig.cd.error == ""


def test_a_batch_that_fails_partway_still_says_what_it_wrote(rig):
    t = rig.api.hello("telephone")
    rig.reg["shape.1.speed"].put = lambda v: 1 / 0
    seq = rig.api.watched.seq
    rig.cd.send(t, Batch(t.id, (Command("set", "shape.1.bright", {"norm": 0.3}),
                                Command("set", "shape.1.speed", {"norm": 0.3}))))
    _frame(rig)
    written = [e for e in rig.api.events(seq)["events"] if e["kind"] == "written"]
    assert written and written[0]["ids"] == ["shape.1.bright"]


def test_a_steady_writer_holds_one_serial_event_not_one_a_frame(rig):
    rig.api.hello("telephone")
    _frame(rig)
    for i in range(200):
        rig.reg["shape.1.bright"].set_norm((i % 10) / 10)
        _frame(rig)
    kinds = [e["kind"] for e in rig.api.watched.log]
    assert kinds.count("serial") == 1 and kinds[-1] == "serial"


@pytest.mark.parametrize("since", [10_000, -5, "3", None, True])
def test_a_place_the_log_does_not_hold_is_a_gap(rig, since):
    rig.api.hello("telephone")
    assert [e["kind"] for e in rig.api.events(since)["events"]] == ["gap"]


@pytest.mark.parametrize("ids", ["shape.1.bright", [{"id": "x"}], None, [1]])
def test_a_subscription_that_is_not_a_list_of_ids_is_refused(rig, ids):
    t = rig.api.hello("telephone")
    got = rig.api.subscribe(t, ids)
    assert isinstance(got, surface.Refusal) and got.code == "bad-command"


def test_a_trigger_or_a_text_param_is_said_unwatched(rig):
    t = rig.api.hello("telephone")
    got = rig.api.subscribe(t, ["grip.target", "shape.1.reset", "shape.1.bright"])
    assert got == {"ids": ["shape.1.bright"], "unknown": [], "unwatched": ["grip.target", "shape.1.reset"]}


def test_a_panel_watches_a_text_param_by_its_words(rig):
    panel = rig.api.hello("panel", role=surface.PANEL)
    got = rig.api.subscribe(panel, ["grip.target", "shape.1.reset"])
    assert got == {"ids": ["grip.target"], "unknown": [], "unwatched": ["shape.1.reset"]}
    rig.reg["grip.target"].set("cloud.9")
    _frame(rig)
    said = rig.api.take_feed(panel)["grip.target"]
    assert (said["value"], said["text"], said["norm"]) == ("cloud.9", "cloud.9", 0.0)


def test_a_text_param_reads_unwritable_but_to_a_panel_and_a_trigger_writable_only_to_a_role_that_presses(rig):
    t = rig.api.hello("telephone")
    plug = rig.api.hello("plugin", role=surface.PLUGIN)
    rig.api.now = 10.0
    snap = rig.api.snapshot(t)
    assert _row(snap, "grip.target")["writable"] is False
    assert _row(snap, "shape.1.bright")["writable"] is True
    trig = rig.reg["shape.1.reset"]
    assert t.can_write(trig) == (t.may("press") is None)
    assert plug.can_write(trig) == (plug.may("press") is None)
    rec = next(r for r in rig.api.describe(t)["params"] if r["id"] == "grip.target")
    assert rec["writable"] is False
    panel = rig.api.hello("panel", role=surface.PANEL)
    assert panel.can_write(rig.reg["grip.target"])


def test_a_route_edited_in_place_is_said_as_a_table_change(rig):
    rig.api.hello("telephone")
    row = Binding("hand:0", "shape.1.bright", "push", 0.25)
    rig.table.add(row)
    _frame(rig)
    seq = rig.api.watched.seq
    row.value = 0.75
    _frame(rig)
    assert "table" in _kinds(rig, seq)


def test_a_param_added_or_removed_is_said_so_descriptions_are_read_again(rig):
    rig.api.hello("telephone")
    _frame(rig)
    seq = rig.api.watched.seq
    rig.reg.trigger("test.new", "new", lambda: None)
    _frame(rig)
    assert "params" in _kinds(rig, seq)
    seq = rig.api.watched.seq
    rig.reg.remove("test.new")
    _frame(rig)
    assert "params" in _kinds(rig, seq)


def test_a_place_read_from_another_engine_run_is_a_gap_whatever_its_number(rig):
    t = rig.api.hello("telephone")
    rig.api.now = 10.0
    snap = rig.api.snapshot(t)
    _frame(rig)
    assert "gap" not in [e["kind"] for e in rig.api.events(snap["seq"], snap["run"])["events"]]
    again = surface.Surface(deck=rig.deck)
    again.hello("telephone")
    got = again.events(snap["seq"], snap["run"])
    assert got["events"] == [{"seq": got["seq"], "kind": "gap"}] and got["run"] != snap["run"]


# ---- what a control drawing a param reads

def test_a_description_by_id_says_what_a_control_needs_and_leaves_out_an_unknown_id(rig):
    p = rig.api.hello("panel", role=surface.PANEL)
    got = rig.api.describe(p, ["shape.1.speed", "band.ctl.gain", "nope.1.x"])
    assert set(got) == {"shape.1.speed", "band.ctl.gain"}
    speed, real = got["shape.1.speed"], rig.reg["shape.1.speed"]
    assert speed["detents"] == [pytest.approx(real.taper.map(i)) for i in range(real.taper.steps + 1)]
    assert speed["marks"]["notches"] == [real.taper.unity / real.taper.steps]
    assert speed["ends"] == [real.fmt(real.lo), real.fmt(real.hi)]
    # the longest readout anywhere on its detents, for the room a slider keeps
    assert speed["widest"] == max((real.fmt(real.taper.map(i)) for i in range(real.taper.steps + 1)),
                                  key=len)
    assert got["band.ctl.gain"]["alias"] and got["band.ctl.gain"]["target"] == "band.analyzer.gain"
    # whether the undo history keeps the base: an alias's never, a saved param's
    assert speed["watched"] == undo.watched(real) and speed["watched"]
    assert got["band.ctl.gain"]["watched"] is False
    assert json.loads(json.dumps(got)) == got


def test_descriptions_by_id_are_not_paced_but_must_be_a_list_of_ids(rig):
    p = rig.api.hello("panel", role=surface.PANEL)
    assert rig.api.describe(p, ["shape.1.bright"]) and rig.api.describe(p, ["shape.1.bright"])
    assert rig.api.describe(p, "shape.1.bright").code == "bad-command"


def test_a_bipolar_range_is_marked_with_its_detent_at_zero_and_comes_home_there(rig):
    p = rig.api.hello("panel", role=surface.PANEL)
    m = rig.api.describe(p, ["shape.1.rate.XY"])["shape.1.rate.XY"]["marks"]
    assert m["polarity"] == "bipolar" and m["detent"] == pytest.approx(0.5)
    assert m["origin"] == m["home"] == m["detent"]


def test_a_first_read_says_who_performs_and_a_feed_says_the_effective_readout(rig):
    t = rig.api.hello("telephone")
    rig.table.add(Binding("hand:0", "shape.1.bright", "push", 0.25))
    assert rig.api.values(t, ["shape.1.bright"])["shape.1.bright"]["owner"]
    assert rig.api.values(t, ["shape.1.speed"])["shape.1.speed"]["owner"] is None
    rig.api.subscribe(t, ["shape.1.bright"])
    bright = rig.reg["shape.1.bright"]
    bright.modulate(0.2)
    rig.reg.apply()                         # the feed reads the effective value as applied
    ridden = bright.fmt(bright.value)
    _frame(rig)
    got = rig.api.take_feed(t)["shape.1.bright"]
    assert got["modulated"] is True and got["eff_text"] == ridden != got["text"]


def test_an_alias_reads_and_writes_the_base_of_the_param_it_stands_for(rig):
    p = rig.api.hello("panel", role=surface.PANEL)
    real = rig.reg["band.analyzer.gain"]
    real.set_norm(0.3)
    assert rig.api.values(p, ["band.ctl.gain"])["band.ctl.gain"]["norm"] == pytest.approx(real.norm)
    reply = rig.api.land(Batch(p.id, (Command("set", "band.ctl.gain", {"norm": 0.7}),), "gain"), p)
    assert reply.ok and real.norm == pytest.approx(0.7)


def test_the_effect_files_read_again_are_said_so_descriptions_are_read_again(rig):
    _frame(rig)
    seq = rig.api.watched.seq
    fx = rig.reg.fx_state
    fx.files = dict(fx.files)                       # what a reload of the folder does
    _frame(rig)
    assert "params" in _kinds(rig, seq)


def test_a_shape_reads_as_the_catalog_and_its_built_geometry_say(rig):
    t = rig.api.hello("telephone")
    i = geometry.shape_index("Tesseract")
    got = json.loads(json.dumps(rig.api.shape(t, i)))
    sh, g = geometry.SHAPES[i], geometry.geom(i)
    assert got == {"index": i, "name": sh.name, "alias": sh.alias, "cells": 8, "dims": 4,
                   "family": sh.family, "sym": sh.sym, "corners": g["n"], "edges": g["m"],
                   "faces": 24, "fractal": False}
    assert rig.api.shape(t, geometry.shape_index("Menger sponge"))["fractal"] is True


@pytest.mark.parametrize("i", [-1, 10_000, "0", 1.0, True, None])
def test_an_index_no_shape_has_is_refused(rig, i):
    t = rig.api.hello("telephone")
    got = rig.api.shape(t, i)
    assert isinstance(got, surface.Refusal) and got.code == "bad-value"
