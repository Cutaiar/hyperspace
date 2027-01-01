"""The control API over ZeroMQ: a client reads the token, says hello, reads
the snapshot, follows the events and sends batches to a running engine over
the real socket, and the engine lands them in the scene-setter slot. The
values are a language controller's sentences on `kinetic-tunnel`: each
param's base before and after, its readout, and the performer that rides on
it."""

from __future__ import annotations

import enum
import json
import math
import os
import stat
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import zmq
from support.wire import Engine as Rig

from hyperspace import surface, tempo
from hyperspace.learn import centred_target
from hyperspace.media import shared
from hyperspace.params import part_of
from hyperspace.surface import PROTOCOL, Batch, Command, Refusal, Reply
from hyperspace.surface import device as client_device
from hyperspace.surface.wire import client as wire_client
from hyperspace.surface.wire import server as wire_server
from hyperspace.surface.wire.client import Engine, EngineError, command


@pytest.fixture()
def rig(tmp_path):
    r = Rig(tmp_path / "home").start()
    yield r
    r.close()


@pytest.fixture()
def eng(rig):
    e = Engine.connect(rig.dir, name="telephone")
    yield e
    e.close()


def _until(eng, want, wait: float = 5.0):
    """The first event `want` accepts, polling for up to `wait` s."""
    end = time.monotonic() + wait
    while time.monotonic() < end:
        for e in eng.poll(0.02):
            if want(e):
                return e
    raise AssertionError("no such event")


def _value(rig, pid):
    with rig.held() as r:
        return r.reg[pid].base


# ---- who may connect ----


def test_the_token_file_is_the_users_alone_and_names_the_endpoints(rig):
    found = json.loads((rig.dir / wire_server.DISCOVERY).read_text())
    assert found["proto"] == PROTOCOL and found["pid"] == os.getpid()
    assert found["cmd"].startswith("ipc://") and found["events"] != found["feed"]
    assert len(found["token"]) == 32
    assert stat.S_IMODE((rig.dir / wire_server.DISCOVERY).stat().st_mode) == 0o600
    assert stat.S_IMODE(rig.dir.stat().st_mode) == 0o700


def test_a_hello_needs_the_protocol_the_token_and_a_role_the_wire_admits(rig):
    with pytest.raises(EngineError) as e:
        Engine.connect(rig.dir, token="0" * 32)
    assert e.value.code == "token" and str(rig.dir / wire_server.DISCOVERY) in e.value.words
    with pytest.raises(EngineError) as e:
        Engine.connect(rig.dir, role="panel")
    assert e.value.code == "role"
    assert e.value.words == "this engine admits performer, plugin over the wire, not 'panel'"
    found = wire_client.discovery(rig.dir)
    sock = zmq.Context.instance().socket(zmq.DEALER)
    sock.setsockopt(zmq.LINGER, 0)
    sock.connect(found["cmd"])
    try:
        sock.send(json.dumps({"op": "snapshot", "ask": 1}).encode())
        assert sock.poll(5000)
        got = json.loads(sock.recv())
        assert got == {"op": "refusal", "ask": 1, "refusal": {"code": "no-client", "words": "say hello first"}}
        sock.send(json.dumps({"op": "hello", "ask": 2, "proto": "hyperspace.control/2",
                              "token": found["token"], "name": "t"}).encode())
        assert sock.poll(5000)
        got = json.loads(sock.recv())["refusal"]
        assert got == {"code": "protocol", "words": "this engine speaks hyperspace.control/1, not "
                                                     "'hyperspace.control/2'; update the client"}
    finally:
        sock.close()
    assert rig.api.clients == {}


def test_a_client_says_hello_and_reads_the_snapshot(rig, eng):
    assert eng.id == "telephone" and eng.role == "performer"
    assert eng.welcome["proto"] == PROTOCOL
    s = eng.state
    assert s["client"] == "telephone" and s["patch"] == "kinetic/kinetic-tunnel"
    with rig.held():
        assert s["epoch"] == rig.api.epoch_of(rig.r.deck) > 0
    rows = {row[0]: dict(zip(s["values"]["columns"], row, strict=True)) for row in s["values"]["rows"]}
    assert rows["hueturn.1.speed"]["text"] == "+0.10×" and rows["hueturn.1.speed"]["writable"]
    assert rows["output.dim"]["writable"] is False
    assert list(rig.api.clients) == ["telephone"]


def test_the_welcome_names_the_ops_and_the_verbs_the_role_may_send(rig, eng):
    w = eng.welcome
    assert w["ops"] == [o for o in wire_server.OPS if o not in ("quit", *wire_server.PANEL_OPS)]  # the owner's, a panel's
    assert "set" in w["verbs"] and "load" not in w["verbs"] and w["verbs"] == sorted(w["verbs"])
    assert w["max_commands"] == wire_server.MAX_COMMANDS and w["max_bytes"] == wire_server.MAX_REQUEST


# ---- the owner ----


@pytest.fixture()
def owned(tmp_path):
    asked = []
    r = Rig(tmp_path / "home", entry={"owner": True}, quit=lambda: asked.append("quit")).start()
    r.asked = asked
    yield r
    r.close()


def _owner(rig) -> dict:
    return json.loads((rig.dir / wire_server.OWNER).read_text())


def test_the_owners_token_is_in_a_file_of_its_own_and_goes_with_the_server(owned):
    found, mine = wire_client.discovery(owned.dir), _owner(owned)
    assert stat.S_IMODE((owned.dir / wire_server.OWNER).stat().st_mode) == 0o600
    assert mine["pid"] == os.getpid() and mine["cmd"] == found["cmd"]
    assert mine["proto"] == PROTOCOL and len(mine["token"]) == 32 and mine["token"] != found["token"]
    assert "owner" not in found and mine["token"] not in json.dumps(found)
    owned.close()
    assert not (owned.dir / wire_server.OWNER).exists()


def test_no_owner_file_without_the_entry_asking(rig):
    assert not (rig.dir / wire_server.OWNER).exists()


def test_the_owners_token_admits_the_panel_role_and_control_jsons_does_not(owned):
    with pytest.raises(EngineError) as e:
        Engine.connect(owned.dir, role="panel")
    assert e.value.code == "role"
    with Engine(_owner(owned), name="cli", role="panel", read=False) as eng:
        assert eng.role == "panel" and eng.welcome["ops"] == list(wire_server.OPS)
        r = eng.batch([command("set", "output.dim", value=0.5)], epoch=None)    # the meta controller's
        assert r.ok, r.refusal


def test_quit_is_the_owners_alone_and_asks_the_hosts_door(owned):
    with Engine.connect(owned.dir, name="telephone", read=False) as eng:
        assert "quit" not in eng.welcome["ops"]
        with pytest.raises(EngineError) as e:
            eng.ask({"op": "quit"})
        assert e.value.code == "role" and e.value.words == wire_server.QUIT_OWNER
    assert owned.asked == []
    with Engine(_owner(owned), name="cli", role="panel", read=False) as eng:
        got = eng.ask({"op": "quit"})
        assert got["op"] == "quitting" and got["pid"] == os.getpid()
    assert owned.asked == ["quit"]


def test_a_server_from_before_a_hot_reload_has_no_owner_and_still_serves(rig):
    io = rig.control.io
    with rig.held():
        for name in ("owner_token", "owner_path", "quit"):
            io.__dict__.pop(name)
    with Engine.connect(rig.dir, name="telephone", read=False) as eng:
        with pytest.raises(EngineError) as e:
            eng.ask({"op": "quit"})
        assert e.value.code == "role"
        assert eng.set("shape.1.speed", value=0.25).ok
    with rig.held():
        rig.control.close()
    assert not (rig.dir / wire_server.DISCOVERY).exists()


def test_an_owner_with_no_door_out_is_refused_in_words(tmp_path):
    r = Rig(tmp_path / "home", entry={"owner": True}).start()
    try:
        with Engine(_owner(r), name="cli", role="panel", read=False) as eng:
            with pytest.raises(EngineError) as e:
                eng.ask({"op": "quit"})
            assert e.value.code == "refused" and e.value.words == wire_server.QUIT_NONE
    finally:
        r.close()


# ---- a language controller's values, over the socket ----


def test_a_set_by_norm_or_value_lands_and_says_the_performer_riding_on_it(rig, eng):
    r = eng.set("hueturn.1.speed", norm=0.55, label="slow the colour cycling right down")
    assert r.ok and r.results[0]["text"] == "+0.016×"
    assert _value(rig, "hueturn.1.speed") == pytest.approx(0.015625)

    r = eng.set("kaleido.1.segments", value=8)
    assert r.ok and _value(rig, "kaleido.1.segments") == 8
    assert r.results[0]["norm"] == pytest.approx(0.428571)
    assert r.results[0]["owner"] == ("hand left.y positions while hand:left.pinch.index: the base is 8; "
                                     "the performer rides on it")

    r = eng.set("fade.1.level", value=0.85)
    assert r.ok and _value(rig, "fade.1.level") == pytest.approx(0.85)
    assert r.results[0]["owner"] == "hands gap pushes +0.28: the base is 0.85; the performer rides on it"

    r = eng.set("hueturn.1.paint", value=0.8)
    assert r.ok and _value(rig, "hueturn.1.paint") == pytest.approx(0.8)
    assert r.results[0]["owner"].startswith("axis RT pushes +0.75")

    r = eng.set("hueturn.1.turn", value=90)
    assert r.ok and _value(rig, "hueturn.1.turn") == pytest.approx(90)
    assert r.results[0]["norm"] == pytest.approx(0.25)

    r = eng.set("shape.1.bright", value=2.0)
    assert r.ok and _value(rig, "shape.1.bright") == pytest.approx(2.0)
    assert r.results[0]["norm"] == pytest.approx(0.8)


def test_two_sets_are_one_batch_and_undo_that_undoes_it_whole(rig, eng):
    r = eng.batch([command("set", "shape.1.speed", value=0.25),
                   command("set", "shape.1.depth4", value=1.8)], label="slower spin, deeper 4D")
    assert r.ok
    assert _value(rig, "shape.1.speed") == pytest.approx(0.25)
    assert _value(rig, "shape.1.depth4") == pytest.approx(1.8)
    with rig.held() as h:
        assert [s.label for s in h.undo.stack] == ["telephone: slower spin, deeper 4D"]
    r = eng.undo()
    assert r.ok, r.refusal
    assert _value(rig, "shape.1.speed") == pytest.approx(0.35)
    assert _value(rig, "shape.1.depth4") == pytest.approx(2.6)


def test_fading_the_output_is_refused_in_the_engines_words(rig, eng):
    r = eng.ramp("output.dim", value=0, over=16, unit="bars")
    assert not r.ok and r.refusal.code == "meta" and r.refusal.at == 0
    assert r.refusal.words == ("output.dim is the meta controller's, set by a person at the desk or "
                               "before the show; a performer's command may not write it")
    assert _value(rig, "output.dim") == pytest.approx(1.0)


def test_a_choice_by_name_and_a_choice_it_lacks(rig, eng):
    r = eng.set("shape.1.form", choice="24-cell")
    assert r.ok and r.results[0]["choice"] == "24-cell"
    r = eng.set("shape.1.form", choice="Hypercube")
    assert not r.ok and r.refusal.code == "no-choice"
    assert r.refusal.words.startswith("shape.1.form has no choice 'Hypercube': its choices are 5-cell,")
    with rig.held() as h:
        assert h.reg["shape.1.form"].names[h.reg["shape.1.form"].base] == "24-cell"


# ---- ramp, cancel, dry, if, the epoch ----


def test_a_ramp_glides_over_seconds_in_the_engine_and_lands_its_goal(rig, eng):
    r = eng.ramp("shape.1.bright", value=2.0, over=2, label="brighter, slowly")
    assert r.ok and r.results[0]["ramp"] == {"over": 2.0, "unit": "s"}
    mid = rig.frames(10, lambda h: h.reg["shape.1.bright"].base)
    assert 1.6 < mid < 2.0
    rig.frames(130)
    assert _value(rig, "shape.1.bright") == pytest.approx(2.0)
    ended = _until(eng, lambda e: e["kind"] == "ramp")
    assert ended["id"] == "shape.1.bright" and ended["landed"] is True


def test_a_ramp_in_bars_and_cancel_ends_it_where_it_is(rig, eng):
    r = eng.ramp("shape.1.speed", value=0.1, over=32, unit="bars")
    assert r.ok and r.results[0]["ramp"] == {"over": 32.0, "unit": "bars"}
    rig.frames(200)
    r = eng.cancel("shape.1.speed")
    assert r.ok and r.results[0]["cancelled"] == 1
    there = _value(rig, "shape.1.speed")
    assert 0.1 < there < 0.35
    rig.frames(20)
    assert _value(rig, "shape.1.speed") == there


def test_undo_mid_ramp_cancels_it_at_once_and_redo_lands_its_target(rig, eng):
    was = _value(rig, "shape.1.bright")
    assert eng.ramp("shape.1.bright", value=2.0, over=30, label="slowly").ok
    rig.frames(10)
    r = eng.undo()
    assert r.ok and r.results[0]["step"] == "telephone: slowly"
    assert _value(rig, "shape.1.bright") == pytest.approx(was)
    r = eng.redo()
    assert r.ok and _value(rig, "shape.1.bright") == pytest.approx(2.0)


def test_a_dry_batch_says_it_would_land_and_writes_nothing(rig, eng):
    r = eng.set("hueturn.1.speed", norm=0.55, dry=True)
    assert r.ok and r.dry and r.results == [{"id": "hueturn.1.speed", "verb": "set"}]
    assert _value(rig, "hueturn.1.speed") == pytest.approx(0.1)
    r = eng.set("output.dim", value=0, dry=True)
    assert not r.ok and r.refusal.code == "meta"


def test_compare_and_set_refuses_a_base_that_moved_since_it_was_read(rig, eng):
    r = eng.set("shape.1.bright", value=2.0, if_=0.736)
    assert r.ok
    r = eng.set("shape.1.bright", value=1.0, if_=0.736)
    assert not r.ok and r.refusal.code == "moved"
    assert r.refusal.words.startswith("shape.1.bright has moved since it was read: its base is 0.800")
    assert _value(rig, "shape.1.bright") == pytest.approx(2.0)


def test_a_batch_read_under_another_epoch_is_refused(rig, eng):
    r = eng.batch([command("set", "shape.1.bright", value=2.0)], epoch=eng.epoch - 1)
    assert not r.ok and r.refusal.code == "stale-epoch"
    assert r.refusal.words == "the graph changed since you read it; read again"
    assert eng.set("shape.1.bright", value=2.0).ok      # the snapshot's epoch, sent by default


def test_a_batch_the_protocol_cannot_read_is_refused_in_words(rig, eng):
    r = eng.batch([{"verb": "spin", "id": "shape.1.speed"}])
    assert not r.ok and r.refusal.code == "bad-command" and r.refusal.at == 0
    assert r.refusal.words.startswith("no verb 'spin'")


# ---- the events ----


def test_the_events_say_what_a_batch_wrote_and_who_wrote_it(rig, eng):
    other = Engine.connect(rig.dir, name="telephone")
    try:
        assert other.id == "telephone.2"
        assert other.set("shape.1.bright", value=2.0).ok
        got = []
        end = time.monotonic() + 5
        while time.monotonic() < end and not any(e["kind"] == "written" for e in got):
            got += eng.poll(0.02)
        written = [e for e in got if e["kind"] == "written"]
        assert written[0]["by"] == "telephone.2" and written[0]["ids"] == ["shape.1.bright"]
        seqs = [e["seq"] for e in got if e["kind"] != "gap"]
        assert seqs == list(range(seqs[0], seqs[0] + len(seqs)))
    finally:
        other.close()


def test_a_gap_in_the_events_reads_the_snapshot_again(rig, eng):
    eng.events_sock.setsockopt(zmq.UNSUBSCRIBE, wire_client.EVENT_TOPIC)
    with rig.held() as h:
        h.reg["shape.1.bright"].set(2.0)            # said while the client hears nothing
    rig.frames(3)
    eng.events_sock.setsockopt(zmq.SUBSCRIBE, wire_client.EVENT_TOPIC)
    time.sleep(0.05)
    before = eng.state
    got = []
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and (not got or eng.stale or eng.state is before):
        with rig.held() as h:
            h.reg["shape.1.speed"].set(h.reg["shape.1.speed"].base + 0.01)
        got += eng.poll(0.05)
    assert got[0]["kind"] == "gap"
    assert not eng.stale and eng.state is not before
    rows = {row[0]: row for row in eng.state["values"]["rows"]}
    assert rows["shape.1.bright"][1] == pytest.approx(2.0)


# ---- the fast feed ----


def _fed(eng, want, wait: float = 30.0):
    """The client's feed once `want` accepts it. The feed is the signal;
    `wait` only bounds a feed that never comes."""
    end = time.monotonic() + wait
    while not want(eng.feed):
        assert time.monotonic() < end, f"the feed never said it: {eng.feed}"
        eng.poll(0.02)
    return eng.feed


def _session(rig, eng):
    return next(s for s in rig.control.io.sessions.values() if s.client.id == eng.id)


def _joined(rig, eng, joined: bool, wait: float = 30.0) -> None:
    """Once the server has seen `eng`'s feed subscriber join (or leave);
    `wait` only bounds one it never sees."""
    end = time.monotonic() + wait
    while True:
        with rig.held():
            if _session(rig, eng).joined is joined:
                return
        assert time.monotonic() < end, f"the server never saw the subscriber {'join' if joined else 'leave'}"
        time.sleep(0.001)


def test_the_fast_feed_holds_the_newest_of_each_watched_id(rig, eng):
    got = eng.subscribe(["shape.1.bright", "no.such.param"])
    assert got == {"ids": ["shape.1.bright"], "unknown": ["no.such.param"], "unwatched": []}
    feed = _fed(eng, lambda f: "shape.1.bright" in f)
    assert list(feed) == ["shape.1.bright"]
    assert feed["shape.1.bright"]["norm"] == pytest.approx(0.736, abs=1e-3)
    assert eng.set("shape.1.bright", value=2.0).ok
    feed = _fed(eng, lambda f: f["shape.1.bright"]["norm"] == pytest.approx(0.8))
    assert feed["shape.1.bright"]["text"] == "2.00×"


def test_a_feed_is_held_until_its_subscriber_joins_and_then_sent_whole(rig, eng):
    """A PUB drops what it sends before a subscription reaches it; the feed
    waits for its subscriber, and a subscriber that leaves and comes back
    is told it whole again."""
    topic = eng.topic
    _joined(rig, eng, True)
    eng.feed_sock.setsockopt(zmq.UNSUBSCRIBE, topic)
    _joined(rig, eng, False)
    eng.subscribe(["shape.1.bright"])
    rig.frames(5)
    with rig.held():
        s = _session(rig, eng)
        assert s.feed and not s.told            # read, and held
    eng.feed_sock.setsockopt(zmq.SUBSCRIBE, topic)
    feed = _fed(eng, lambda f: "shape.1.bright" in f)
    assert feed["shape.1.bright"]["norm"] == pytest.approx(0.736, abs=1e-3)
    eng.feed = {}
    eng.feed_sock.setsockopt(zmq.UNSUBSCRIBE, topic)
    eng.feed_sock.setsockopt(zmq.SUBSCRIBE, topic)
    feed = _fed(eng, lambda f: "shape.1.bright" in f)       # nothing changed, yet it is told again
    assert feed["shape.1.bright"]["norm"] == pytest.approx(0.736, abs=1e-3)


def test_a_feed_that_lands_before_the_subscribe_answer_is_kept(rig, eng):
    """The answer and the feed travel on different sockets: the client
    reads the feed's first message while it waits for the answer, and
    keeps it; a later subscription keeps none of the ids it dropped."""
    read, first = eng._read, [True]

    def feed_first(wait):
        if first[0]:
            first[0] = False
            assert eng.feed_sock.poll(30_000)       # the feed has landed; the answer may not have
        read(wait)

    eng._read = feed_first
    try:
        eng.subscribe(["shape.1.bright"])
    finally:
        eng._read = read
    assert eng.feed["shape.1.bright"]["norm"] == pytest.approx(0.736, abs=1e-3)
    eng.subscribe(["shape.1.speed"])
    assert "shape.1.bright" not in eng.feed
    feed = _fed(eng, lambda f: "shape.1.speed" in f)
    assert list(feed) == ["shape.1.speed"]


def test_a_subscriber_that_stopped_reading_is_told_the_last_values_once_it_reads_again(rig, eng):
    """Its pipe full, the feed is held, not dropped unsaid: a value that then
    stays as it is would never be said again."""
    eng.feed_sock.setsockopt(zmq.UNSUBSCRIBE, eng.topic)
    _joined(rig, eng, False)
    with rig.held() as r:
        ids = [p.id for p in r.reg]
    eng.subscribe(ids)
    ctx = zmq.Context()
    try:
        sub = ctx.socket(zmq.SUB)                       # not conflating, so unread messages back up
        sub.setsockopt(zmq.RCVHWM, 1)
        sub.connect(eng.welcome["feed"])
        sub.setsockopt(zmq.SUBSCRIBE, eng.topic)
        _joined(rig, eng, True)
        with rig.held() as r:
            p, sent = r.reg["shape.1.bright"], 0
            rig.frame()
            size = len(wire_server.encode({"ids": _session(rig, eng).feed}))
            while sent < 8 * wire_server.MAX_BYTES:     # more than the sockets between them hold
                p.set(1.0 + (sent // size) % 2 * 0.5)
                rig.frame()
                sent += size
            p.set(2.0)
            rig.frame()
            rig.frame()                                 # published the frame after it is read
        last, end = None, time.monotonic() + 10
        while last != pytest.approx(2.0):
            assert time.monotonic() < end, f"the last value heard is {last}"
            if sub.poll(100):
                last = json.loads(sub.recv()[len(eng.topic):])["ids"]["shape.1.bright"]["value"]
        assert not rig.errors
    finally:
        ctx.destroy(linger=0)


# ---- what a client costs the frame ----


def _raw(rig, name: str, *, rcvhwm: int = 1000):
    """A DEALER that has said hello as `name`, and its context."""
    found = wire_client.discovery(rig.dir)
    ctx = zmq.Context()
    sock = ctx.socket(zmq.DEALER)
    sock.setsockopt(zmq.LINGER, 0)
    sock.setsockopt(zmq.RCVHWM, rcvhwm)
    sock.connect(found["cmd"])
    sock.send(json.dumps({"op": "hello", "ask": 0, "proto": PROTOCOL, "token": found["token"],
                          "name": name}).encode())
    return ctx, sock


def test_a_stalled_client_costs_the_frame_nothing_and_holds_up_no_other(rig, eng):
    """A client that watches ids and hears the events, then stops reading
    anything: what the engine sends it is dropped at its queues' bounds,
    never waited on, and the frame costs what it did."""
    stalled = Engine.connect(rig.dir, name="stalled")
    try:
        stalled.subscribe(["shape.1.speed", "shape.1.bright", "hueturn.1.speed"])
        assert eng.ramp("shape.1.speed", value=0.1, over=8).ok      # a feed and events every frame
        before = sorted(rig.frames(60, lambda _h: rig.costs[-60:]))
        for i in range(2000):                   # and then it sends and never reads again
            stalled.dealer.send(json.dumps({"op": "ping", "ask": 10_000 + i}).encode())
        rig.frames(60)
        during = sorted(rig.frames(60, lambda _h: rig.costs[-60:]))
        assert eng.set("shape.1.bright", value=2.0).ok
        assert _value(rig, "shape.1.bright") == pytest.approx(2.0)
        with rig.held():
            assert len(rig.control.io.sessions) == 2
        assert during[30] < before[30] + 1.0, (before, during)     # the median frame, ms
        assert not rig.errors
    finally:
        stalled.ctx.destroy(linger=0)


def test_a_flood_is_read_at_most_max_messages_a_frame_and_refused_busy(rig, eng):
    ctx, sock = _raw(rig, "flood", rcvhwm=1)
    try:
        cmd = {"client": "flood", "commands": [{"verb": "set", "id": "shape.1.speed", "norm": 0.5}]}
        # five times the answers the ROUTER's queue to one peer holds (ZeroMQ's
        # SNDHWM, 1000) on top of what the socket buffers take: some are dropped
        for i in range(5000):
            sock.send(json.dumps({"op": "batch", "ask": i + 1, "batch": cmd}).encode())
        rig.frames(200)
        assert eng.set("shape.1.bright", value=2.0).ok
        with rig.held():
            assert max(rig.reads) == wire_server.MAX_MESSAGES
            assert rig.control.io.drops > 0             # the answers it never took
        assert not rig.errors
    finally:
        ctx.destroy(linger=0)


def test_a_batch_over_the_wire_holds_at_most_max_commands_and_more_is_refused_whole(rig, eng):
    before = _value(rig, "shape.1.speed")
    n = wire_server.MAX_COMMANDS + 1
    r = eng.batch([command("set", "shape.1.speed", norm=0.5)] * n)
    assert not r.ok and r.refusal.code == "bad-command"
    assert r.refusal.words == (f"a batch holds at most {wire_server.MAX_COMMANDS} commands over the "
                               f"wire, not {n}; send them as more batches")
    assert _value(rig, "shape.1.speed") == before
    assert eng.batch([command("set", "shape.1.speed", norm=0.5)] * (n - 1)).ok


def test_a_request_over_max_request_is_refused_in_words_unread_and_the_session_goes_on(rig, eng):
    ctx, sock = _raw(rig, "big")
    try:
        assert sock.poll(5000)
        sock.recv()                                      # its welcome
        msg = json.dumps({"op": "ping", "ask": 7, "pad": "x" * wire_server.MAX_REQUEST}).encode()
        sock.send(msg)
        sock.send(json.dumps({"op": "ping", "ask": 8}).encode())
        got = []
        end = time.monotonic() + 5
        while len(got) < 2 and time.monotonic() < end:
            if sock.poll(100):
                m = json.loads(sock.recv())
                if m["op"] in ("refusal", "pong"):
                    got.append(m)
        assert got[0] == {"op": "refusal", "ask": 7, "refusal": {
            "code": "bad-command", "words": f"a request holds at most {wire_server.MAX_REQUEST} "
                                           f"bytes over the wire, not {len(msg)}; send less in each"}}
        assert got[1] == {"op": "pong", "ask": 8}
        assert eng.set("shape.1.bright", value=2.0).ok
        assert not rig.errors
    finally:
        ctx.destroy(linger=0)


def test_a_client_asking_too_much_is_told_so_in_the_engines_words_not_timed_out(rig, eng):
    with pytest.raises(EngineError) as e:
        eng.ask({"op": "ping", "pad": "x" * wire_server.MAX_REQUEST}, timeout=5)
    assert e.value.code == "bad-command" and "bytes over the wire" in e.value.words
    assert wire_server._ask_of(b'{"ask": "a-1", "pad": "' + b"x" * 1000 + b'"}') == "a-1"
    assert wire_server._ask_of(b"x" * 1000) is None


def test_the_reading_stops_once_it_has_spent_its_time_a_frame(rig, eng, monkeypatch):
    ticks = iter(range(10**9))
    step = wire_server.READ_MS * 0.6 / 1000.0
    monkeypatch.setattr(wire_server, "_clock", lambda: next(ticks) * step)   # 0.6 READ_MS a look
    k = rig.frames(1, lambda _r: len(rig.reads))
    ctx, sock = _raw(rig, "pings")
    try:
        for i in range(200):
            sock.send(json.dumps({"op": "ping", "ask": 100 + i}).encode())
        answered = set()
        end = time.monotonic() + 10
        while len(answered) < 200 and time.monotonic() < end:
            if sock.poll(100):
                got = json.loads(sock.recv())
                if got.get("op") == "pong":
                    answered.add(got["ask"])
        assert set(range(100, 300)) <= answered
        with rig.held():
            assert max(rig.reads[k:]) == 2                # one, and one more inside READ_MS
    finally:
        ctx.destroy(linger=0)


def test_a_flood_of_the_largest_batches_lands_within_the_budget_and_holds_no_one_up(
        rig, eng, monkeypatch):
    """A client that sends the largest batch the wire takes as fast as it can:
    the landing stops each frame once its budget is spent, here two batches
    a frame, and another client's batch still lands within a few frames."""
    spent = {"t": 0.0}
    land = rig.api.land

    def landing(batch, by):                     # each batch spends 0.6 of the budget
        spent["t"] += client_device.BUDGET_MS * 0.6 / 1000.0
        return land(batch, by)

    monkeypatch.setattr(rig.api, "land", landing)
    monkeypatch.setattr(client_device, "_clock", lambda: spent["t"])
    big = [command("set", "shape.1.speed", norm=(i % 50) / 100) for i in range(wire_server.MAX_COMMANDS)]
    ctx, sock = _raw(rig, "flood", rcvhwm=1)
    try:
        doc = {"client": "flood", "commands": big}
        for i in range(400):
            sock.send(json.dumps({"op": "batch", "ask": i + 1, "batch": doc}).encode())
        rig.frames(5)

        def count(_r):
            return len(rig.landing), rig.clients.__dict__.get("landings", 0)

        f0, n0 = rig.frames(1, count)
        assert eng.set("shape.1.bright", value=2.0).ok
        f1, _ = rig.frames(1, count)
        f2, n2 = rig.frames(10, count)
        assert f1 - f0 <= 6, f1 - f0
        assert _value(rig, "shape.1.bright") == pytest.approx(2.0)
        # the flood still waiting, and each frame lands what fits in the budget, two
        assert f2 - f0 < n2 - n0 <= 2 * (f2 - f0), (n2 - n0, f2 - f0)
        assert not rig.errors
    finally:
        ctx.destroy(linger=0)


def test_a_client_that_goes_without_bye_ends_its_session(rig):
    """Its peer gone, the next probe cannot reach it, and the session ends."""
    e = Engine.connect(rig.dir, name="gone")
    with rig.held():
        assert "gone" in rig.api.clients
    e.ctx.destroy(linger=0)                         # no bye: the peer is simply gone
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        with rig.held():
            if "gone" not in rig.api.clients:
                break
        time.sleep(0.01)
    with rig.held():
        assert "gone" not in rig.api.clients and not rig.control.io.sessions


def test_an_idle_client_keeps_its_session_however_long_it_says_nothing(rig, eng):
    with rig.held() as h:
        h.t += 600.0                                # ten minutes of frame time, nothing said
    rig.frames(5)
    with rig.held():
        assert list(rig.api.clients) == ["telephone"]
    assert eng.set("shape.1.bright", value=2.0).ok


def test_a_feed_that_cannot_be_json_never_stops_the_server_reading(rig, eng):
    assert eng.subscribe(["shape.1.bright"])["ids"] == ["shape.1.bright"]
    with rig.held():
        s = next(iter(rig.control.io.sessions.values()))
        s.feed["shape.1.bright"] = {"norm": float("nan"), "eff": float("inf")}
        rig.control.io.send(s.ident, {"op": "here", "nan": float("nan")})
    assert eng.set("shape.1.bright", value=2.0).ok
    assert not rig.errors


def test_a_refused_subscription_keeps_the_feed_it_had(rig, eng):
    eng.subscribe(["shape.1.bright", "shape.1.speed"])
    with pytest.raises(EngineError) as e:
        eng.ask({"op": "subscribe", "ids": "shape.1.bright"})     # a string, not a list of ids
    assert e.value.code == "bad-command"
    with rig.held():
        s = next(iter(rig.control.io.sessions.values()))
        assert s.client.feed is not None and set(s.client.feed.ids) == {"shape.1.bright", "shape.1.speed"}


# ---- pictures for another process ----


class _Pub:
    """A stand-in publisher: what it was handed, and whether it was closed."""

    kind = "stand-in"

    def __init__(self, name, ctx):
        self.name, self.status, self.frames, self.closed = name, "waiting", 0, False

    def publish(self, tex, t):
        self.frames += 1

    def close(self):
        self.closed = True


def _sharing(rig):
    made: list[_Pub] = []
    with rig.held():
        rig.api.shared = shared.Shared(lambda name, ctx: made.append(_Pub(name, ctx)) or made[-1],
                                       kind="stand-in")
    return made


def _render_frame(rig, frames: int = 1):
    """What the render frame does with the shared pictures: output 1's rider
    handed a picture, then the atlases and the letting go."""
    with rig.held():
        for _ in range(frames):
            rider = rig.api.shared.onair(None, lambda ctx: None)
            if rider is not None:
                rider.publish(SimpleNamespace(size=(1920, 1080)), 0.0)
            rig.api.shared.frame(None)


def test_a_client_is_told_which_server_to_read_output_1_from_and_a_second_adds_no_server(rig, eng):
    made = _sharing(rig)
    got = eng.picture("output", "1")
    assert got == {"transport": "stand-in", "server": "hyperspace onair", "size": None,
                   "frame": 0, "hold": shared.HOLD_S}
    _render_frame(rig, 3)
    assert [p.name for p in made] == ["hyperspace onair"]
    got = eng.picture("output", "1")
    assert got["size"] == [1920, 1080] and got["frame"] == 3
    other = Engine.connect(rig.dir, name="plugin", role="plugin")
    try:
        assert other.picture("output", "1")["server"] == "hyperspace onair"
        _render_frame(rig)
        assert len(made) == 1 and made[0].frames == 4
    finally:
        other.close()


class _Thumbs:
    """The deck's thumbnails: shape.1's and kaleido.1's (kept under its slot 1) copied."""

    def __init__(self):
        self.wants: list[dict] = []

    def want(self, how):
        self.wants.append(dict(how))

    def get(self, name):
        return SimpleNamespace(size=(192, 108), glo=1) if name in ("shape.1", "kaleido.1.slot.1") else None

    def shade(self, name):
        return 1.0


def test_the_node_atlas_holds_the_nodes_that_have_pictures_and_says_their_cells(rig, eng):
    _sharing(rig)
    th = _Thumbs()
    with rig.held():
        rig.r.deck.renderer = SimpleNamespace(thumbs=th)
    ids = ["shape.1", "kaleido.1", "lfo.1", "effect.42"]
    got = eng.picture("node", ids=ids)
    assert got["server"] == "hyperspace nodes 1" and got["rate"] == shared.NODES_HZ
    with rig.held():
        assert rig.api.shared.named["nodes 1"]["telephone"] == {
            "shape.1": ("shape.1", "scene"), "kaleido.1": ("kaleido.1.slot.1", "picture"),
            "effect.42": ("effect.42.slot.1", "picture")}
    _render_frame(rig)
    assert th.wants[-1] == {"shape.1": "scene", "kaleido.1.slot.1": "picture", "effect.42.slot.1": "picture"}
    got = eng.picture("node", ids=ids)
    assert set(got["cells"]) == {"shape.1", "kaleido.1"}
    assert got["cells"]["shape.1"]["rect"] == [0, 0, 192, 108]
    assert got["cells"]["kaleido.1"]["rect"] == [192, 0, 192, 108]


def test_publishing_stops_when_the_client_says_bye(rig):
    made = _sharing(rig)
    e = Engine.connect(rig.dir, name="telephone")
    e.picture("output", "1")
    _render_frame(rig)
    e.close()
    _render_frame(rig)
    assert made[0].closed
    with rig.held():
        assert rig.api.shared.pics == {} and rig.api.shared.onair(None, lambda ctx: None) is None


def test_a_picture_that_cannot_be_shared_is_refused_in_words(rig, eng):
    with pytest.raises(EngineError) as e:
        eng.picture("output", "1")
    assert e.value.code == "refused" and "Syphon" in e.value.words
    _sharing(rig)
    for args, code in ((("glyph", "3"), "bad-command"), (("output", "2"), "bad-command")):
        with pytest.raises(EngineError) as e:
            eng.picture(*args)
        assert e.value.code == code
    with pytest.raises(EngineError) as e:
        eng.ask({"op": "picture", "kind": "node", "ids": "shape.1"})
    assert e.value.words == "a node picture's ids are a list of node names"
    with pytest.raises(EngineError) as e:
        eng.picture("node", ids=[f"effect.{k}" for k in range(shared.CELLS + 1)])
    assert e.value.words == "a node picture names at most 40 nodes a page, the atlas's cells"
    with pytest.raises(EngineError) as e:
        eng.picture("node", ids=["shape.1"], page=shared.PAGES)
    assert e.value.code == "bad-command"
    assert eng.picture("node", ids=["shape.1"], page=1)["server"] == "hyperspace nodes 1 page 2"


def test_closing_the_device_ends_every_session_and_removes_its_files(tmp_path):
    rig = Rig(tmp_path / "home").start()
    try:
        e = Engine.connect(rig.dir)
        e.ctx.destroy(linger=0)
        assert (rig.dir / "cmd.sock").exists()
    finally:
        rig.close()
    assert rig.api.clients == {}
    assert not (rig.dir / wire_server.DISCOVERY).exists()


def test_a_folder_another_engine_serves_from_is_refused(tmp_path):
    folder = tmp_path / "c"
    folder.mkdir(mode=0o700)
    (folder / wire_server.DISCOVERY).write_text(json.dumps({"pid": os.getppid()}))
    other = wire_server.ControlDevice("control", {"dir": str(folder)})
    with pytest.raises(ValueError) as e:
        other.open()
    assert str(e.value).startswith(f"another engine (pid {os.getppid()}) serves control from {folder}")
    assert other.io is None


def test_a_folder_this_engine_serves_from_is_refused_and_left_as_it_is(rig, eng):
    other = wire_server.ControlDevice("control", {"dir": str(rig.dir), "transport": "tcp"})
    with pytest.raises(ValueError, match="this engine already serves control from"):
        other.open()
    assert (rig.dir / "cmd.sock").exists() and eng.set("shape.1.bright", value=2.0).ok


def test_the_lanes_are_control_whatever_the_control_entry_is_called_and_no_osc_device_takes_it():
    from hyperspace import osc
    from hyperspace.ingest import SCHEME

    assert SCHEME == "control"
    for role in ("control", "server", "lfo"):
        assert wire_server.ControlDevice.publishes(role) == (("control",), ("control",), ())
    with pytest.raises(ValueError, match="is a scheme the app already reads"):
        osc.OscDevice("control", {"port": 0, "axes": ["/x"]}).open()


def test_a_folder_others_can_read_is_refused(tmp_path):
    folder = tmp_path / "c"
    folder.mkdir(mode=0o755)
    folder.chmod(0o755)
    with pytest.raises(ValueError, match="can be read by other users"):
        wire_server.ControlDevice("control", {"dir": str(folder)}).open()


# ---- ingest: a performer's input into a lane ----


def _lanes(r):
    """The lanes clients feed as the deck's router reads them: name → value."""
    vec, names = r.router.feeds.get("control"), r.router.names.get("control") or {}
    return {} if vec is None else {n: float(vec[i]) for n, i in names.items()}


def _arrived(rig, wait: float = 5.0) -> None:
    """Until the server's ingest socket holds a message, the frames held
    meanwhile, so the next frame reads it."""
    sock = rig.control.io.pull
    end = time.monotonic() + wait
    while time.monotonic() < end and not sock.poll(10):
        pass


def _pusher(rig):
    """A raw PUSH on the ingest socket, and its context: what any process
    on this machine may send there."""
    found = wire_client.discovery(rig.dir)
    ctx = zmq.Context()
    sock = ctx.socket(zmq.PUSH)
    sock.setsockopt(zmq.LINGER, 0)
    sock.connect(found["ingest"])
    return ctx, sock


def _send(sock, key: str, lanes: dict) -> None:
    sock.send(key.encode() + json.dumps({"lanes": lanes}).encode())


@pytest.fixture()
def daw(rig):
    e = Engine.connect(rig.dir, name="daw", role="plugin")
    yield e
    e.close()


def test_the_welcome_hands_a_performer_and_a_plugin_their_ingest_and_the_discovery_file_names_it(
        rig, eng, daw):
    found = wire_client.discovery(rig.dir)
    for e in (eng, daw):
        w = e.welcome
        assert w["ingest"] == found["ingest"] and w["scheme"] == "control"
        assert len(w["ingest_key"]) == wire_server.KEY_LEN and w["max_lanes"] == wire_server.MAX_LANES
    assert eng.welcome["ingest_key"] != daw.welcome["ingest_key"]
    assert eng.welcome["ingest_key"] not in json.dumps(found)


def test_a_value_fed_lands_in_its_lane_by_the_next_frame(rig, daw):
    with rig.held() as r:
        assert _lanes(r) == {}
        daw.ingest("cutoff", 0.25)
        _arrived(rig)
    assert rig.frames(1, _lanes) == {"daw.cutoff": pytest.approx(0.25)}
    with rig.held():
        assert [p.address for p in rig.control.sources] == ["control:daw.cutoff"]


def test_a_row_on_a_lane_moves_the_params_effective_value_and_never_its_base(rig, daw):
    from hyperspace.routing import Binding

    with rig.held() as r:
        r.table.add(Binding("control:daw.x", "shape.1.bright", "push"))
    base, steps = rig.frames(1, lambda r: (r.reg["shape.1.bright"].base, len(r.undo.stack)))
    seen = []
    for v in (0.1, 0.9):
        with rig.held():
            daw.ingest("x", v)
            _arrived(rig)
        seen.append(rig.frames(2, lambda r: (r.reg["shape.1.bright"].base, r.reg["shape.1.bright"].value)))
    assert [b for b, _ in seen] == [pytest.approx(base, rel=1e-9)] * 2     # a base under a lane is kept as its norm
    lo, hi = (v for _, v in seen)
    assert hi > lo
    assert rig.frames(30, lambda r: len(r.undo.stack)) == steps      # a lane's value is never an undo step


def test_a_lane_is_stale_past_stale_s_without_a_value_and_once_gone():
    from hyperspace import ingest

    lanes = ingest.Lanes()
    assert lanes.stale("daw.x", now=0.0)                                 # never fed
    lanes.put("a", "daw", "x", 0.5, None, now=10.0)
    assert not lanes.stale("daw.x", now=10.0 + ingest.STALE_S)
    assert lanes.stale("daw.x", now=10.0 + ingest.STALE_S + 0.01)
    lanes.put("a", "daw", "x", 0.6, None, now=20.0)
    assert not lanes.stale("daw.x", now=20.5)
    lanes.drop("a")
    assert lanes.stale("daw.x", now=20.5)


def test_a_route_on_a_lane_its_client_stopped_feeding_or_left_reads_stale(rig, daw, monkeypatch):
    """The routing read the panel draws marks the route: fresh while its
    client feeds, stale once no value has reached the lane for STALE_S, and
    stale once the client has gone."""
    from hyperspace import ingest, surface
    from hyperspace.routing import Binding

    monkeypatch.setattr(ingest, "STALE_S", 0.2)
    with rig.held() as r:
        r.table.add(Binding("control:daw.x", "shape.1.bright", "push"))
        rig.api.devices = rig.devices                         # as the app hands its registry over
        panel = rig.api.hello("panel", role=surface.PANEL)

    def stale() -> dict[str, bool]:
        with rig.held():
            return {x["source"]: x["stale"] for x in rig.api.routing(panel)["routes"]}
    with rig.held():
        daw.ingest("x", 0.5)
        _arrived(rig)
    rig.frames(1)
    assert stale()["control:daw.x"] is False and not any(stale().values())
    time.sleep(0.3)
    assert stale()["control:daw.x"] is True                  # stopped sending
    with rig.held():
        daw.ingest("x", 0.6)
        _arrived(rig)
    rig.frames(2)
    assert stale()["control:daw.x"] is False
    daw.close()
    deadline = time.monotonic() + 5.0
    while not stale()["control:daw.x"] and time.monotonic() < deadline:
        rig.frames(1)
    assert stale()["control:daw.x"] is True                  # gone


def test_a_lane_moved_while_a_learn_is_armed_lands_a_route_on_it(rig, daw):
    with rig.held():
        daw.ingest("x", 0.1)
        _arrived(rig)
    rig.frames(2)
    with rig.held() as r:
        r.learn.arm("shape.1.bright")
    daw.ingest("x", 0.2)                        # not far enough
    rig.frames(5)
    with rig.held() as r:
        assert r.learn.learning == "shape.1.bright"
    daw.ingest("x", 0.8)
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        with rig.held() as r:
            if r.learn.learning is None:
                break
        time.sleep(0.01)
    with rig.held() as r:
        assert [b.source for b in r.table.routes() if b.target == "shape.1.bright"] == ["control:daw.x"]
        assert "control:daw.x" not in json.dumps(r.table.to_json())    # the patch's row, not the meta controller's desk


FLOOD = """
import json, sys, time, zmq
endpoint, key, n = sys.argv[1], sys.argv[2].encode(), int(sys.argv[3])
ctx = zmq.Context()
sock = ctx.socket(zmq.PUSH)
sock.connect(endpoint)
for i in [*range(n), None]:
    lanes = {"x": i / n} if i is not None else {"x": 0.5, "y": 0.75}
    while True:
        try:
            sock.send(key + json.dumps({"lanes": lanes}).encode(), zmq.NOBLOCK)
            break
        except zmq.Again:
            time.sleep(0.0002)
sys.stdin.read()
ctx.destroy(linger=0)
"""


def test_latest_wins_per_lane_and_a_flood_costs_the_frame_a_bounded_amount(rig, daw, monkeypatch):
    """10k values on one lane from another process that never conflates:
    the frame stops reading once it has spent `INGEST_MS`, at least one
    message a frame, and the lane ends at the last value sent. The clock
    here moves 0.3 of `INGEST_MS` with each look, so the bound is the count
    it allows, four a frame."""
    ticks = iter(range(10**9))
    step = wire_server.INGEST_MS * 0.3 / 1000.0
    monkeypatch.setattr(wire_server, "_clock", lambda: next(ticks) * step)
    with rig.held():
        t0 = len(rig.costs)
    sender = subprocess.Popen([sys.executable, "-c", FLOOD, daw.welcome["ingest"],
                               daw.welcome["ingest_key"], "10000"], stdin=subprocess.PIPE)
    try:
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline and rig.frames(1, _lanes) != {"daw.x": 0.5, "daw.y": 0.75}:
            pass
    finally:
        sender.communicate(timeout=10)                  # its stdin closed: it ends
    assert sender.returncode == 0
    with rig.held() as r:
        assert _lanes(r) == {"daw.x": 0.5, "daw.y": 0.75}
        read = rig.ingested[t0:]
        assert sum(read) > 1000
    assert max(read) == 4, max(read)                 # one, then three more inside INGEST_MS
    assert not rig.errors


def test_an_older_host_time_never_replaces_a_newer_one(rig, daw):
    ctx, sock = _pusher(rig)
    key = daw.welcome["ingest_key"]
    try:
        with rig.held():
            _send(sock, key, {"x": [0.8, 10.0]})
            _send(sock, key, {"x": [0.2, 5.0]})      # read later, said earlier
            time.sleep(0.1)
        assert rig.frames(1, _lanes) == {"daw.x": pytest.approx(0.8)}
        with rig.held():
            assert rig.control.io.lanes.late == 1
            _send(sock, key, {"x": [0.4, 11.0]})
            time.sleep(0.1)
        assert rig.frames(1, _lanes) == {"daw.x": pytest.approx(0.4)}
        with rig.held():
            _send(sock, key, {"x": 0.3})             # no host time: it stands, the lane's stays 11
            _send(sock, key, {"x": [0.2, 5.0]})
            time.sleep(0.1)
        assert rig.frames(1, _lanes) == {"daw.x": pytest.approx(0.3)}
        with rig.held():
            assert rig.control.io.lanes.late == 2
    finally:
        ctx.destroy(linger=0)


def test_a_value_read_before_its_lane_was_let_go_does_not_make_the_lane():
    from hyperspace import ingest

    lanes = ingest.Lanes()
    assert lanes.put("a", "daw", "x", None, 3.0) and lanes.order == []
    assert lanes.put("a", "daw", "x", 1.0, 2.0) and lanes.order == [] and lanes.late == 1
    lanes.put("b", "other", "x", 1.0, 2.0)                                # another client's own
    assert lanes.order == ["other.x"]
    lanes.put("a", "daw", "x", 0.5, 4.0)
    assert lanes.values[lanes.names["daw.x"]] == 0.5
    for i in range(ingest.MAX_LANES + 5):
        lanes.put("c", "third", f"n{i}", None, 9.0)
    assert len(lanes.unmade["c"]) == ingest.MAX_LANES
    lanes.drop("c")
    assert lanes.put("c", "third", "n0", 1.0, 1.0) and "third.n0" in lanes.names


def test_a_wrong_or_stale_key_is_dropped_and_counted(rig, eng, daw):
    stale = Engine.connect(rig.dir, name="stale")
    key = stale.welcome["ingest_key"]
    stale.close()
    ctx, sock = _pusher(rig)
    try:
        with rig.held():
            _send(sock, key, {"x": 0.5})
            _send(sock, "0" * wire_server.KEY_LEN, {"x": 0.5})
            _send(sock, daw.welcome["ingest_key"][:-1], {"x": 0.5})     # a key one byte short
            time.sleep(0.1)
        assert rig.frames(1, _lanes) == {}
        with rig.held():
            assert rig.control.io.unkeyed == 3
    finally:
        ctx.destroy(linger=0)


def test_a_client_feeds_only_lanes_of_its_own(rig, eng, daw):
    """A lane's name has no dot, so ``telephone`` cannot reach ``daw``'s
    lanes nor another client's by a dotted name; past `MAX_LANES` no lane
    is made, and a message naming more than that is dropped whole."""
    ctx, sock = _pusher(rig)
    try:
        with rig.held():
            daw.ingest("x", 0.5)
            _send(sock, eng.welcome["ingest_key"],
                  {"x": 0.1, "../daw.x": 0.9, "daw.x": 0.9, "a:b": 0.9, "": 0.9, "y": "loud",
                   "z": None})
            time.sleep(0.1)
        assert rig.frames(1, _lanes) == {"daw.x": 0.5, "telephone.x": pytest.approx(0.1)}
        with rig.held():
            assert rig.control.io.unread == 6
            key, most = eng.welcome["ingest_key"], wire_server.MAX_LANES
            _send(sock, key, {f"l{i}": 0.5 for i in range(most + 1)})
            time.sleep(0.1)
        assert rig.frames(1, _lanes) == {"daw.x": 0.5, "telephone.x": pytest.approx(0.1)}
        with rig.held():
            assert rig.control.io.unread == 7
            _send(sock, key, {f"l{i}": 0.5 for i in range(most - 1)})
            _send(sock, key, {f"m{i}": 0.5 for i in range(4)})
            time.sleep(0.1)
        got = rig.frames(1, _lanes)
        assert len([n for n in got if n.startswith("telephone.")]) == most
        assert "telephone.m0" not in got and "telephone.l0" in got
    finally:
        ctx.destroy(linger=0)


def test_the_client_refuses_a_lane_the_engine_would_drop_and_keeps_feeding_the_rest(rig, daw):
    """A bad name, or one lane past the welcome's ``max_lanes``, is refused in
    words at the client, so the lanes it already feeds keep landing."""
    from hyperspace import ingest

    assert wire_client.LANE.pattern == ingest.LANE.pattern
    with pytest.raises(EngineError) as bad:
        daw.ingest("x.y", 0.5)
    assert bad.value.code == "bad-value"
    most = daw.welcome["max_lanes"]
    for i in range(most):
        daw.ingest(f"a{i}", 0.25)
    with pytest.raises(EngineError) as more:
        daw.ingest("one-more", 0.5)
    assert more.value.code == "refused" and str(most) in str(more.value)
    daw.ingest("a0", 0.75)
    end = time.monotonic() + 5.0                  # the messages before it may still be on their way
    while (got := rig.frames(1, _lanes)).get("daw.a0") != pytest.approx(0.75) and time.monotonic() < end:
        pass
    assert len([n for n in got if n.startswith("daw.")]) == most
    assert got["daw.a0"] == pytest.approx(0.75)


def test_a_clients_lanes_go_when_its_session_ends_and_the_others_stay(rig, eng, daw):
    with rig.held():
        eng.ingest("a", 0.25)
        daw.ingest("b", 0.75)
        time.sleep(0.1)
    assert rig.frames(1, _lanes) == {"telephone.a": 0.25, "daw.b": 0.75}
    eng.close()
    assert rig.frames(1, _lanes) == {"daw.b": 0.75}
    daw.ctx.destroy(linger=0)                       # gone without bye: the probe ends it
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and rig.frames(1, _lanes):
        time.sleep(0.01)
    with rig.held() as r:
        assert _lanes(r) == {} and "control" not in r.router.names


def test_a_message_too_deep_to_read_is_counted_and_the_frame_goes_on(rig, daw):
    ctx, sock = _pusher(rig)
    try:
        with rig.held():
            sock.send(daw.welcome["ingest_key"].encode() + b"[" * 60_000)
            daw.ingest("x", 0.5)
            time.sleep(0.1)
        assert rig.frames(2, _lanes) == {"daw.x": 0.5}
        with rig.held():
            assert rig.control.io.unread == 1
        assert not rig.errors
    finally:
        ctx.destroy(linger=0)


def test_a_client_that_connects_again_feeds_the_lanes_its_name_gave_it(rig, daw):
    """Its lanes are named by the name it says hello with, so a row on them
    reads it again; a second live session of that name feeds its id's."""
    daw.ingest("x", 0.25)
    first = daw.welcome["client"]
    daw.close()
    with Engine.connect(rig.dir, name="daw", role="plugin") as again:
        assert again.welcome["client"] != first
        with Engine.connect(rig.dir, name="daw", role="plugin") as twin:
            with rig.held():
                again.ingest("x", 0.5)
                twin.ingest("x", 0.75)
                time.sleep(0.1)
            got = rig.frames(1, _lanes)
            assert got == {"daw.x": 0.5, f"{twin.welcome['client']}.x": 0.75}


def test_two_plugins_named_alike_keep_their_instances_lanes_whatever_the_order(rig):
    """With an ``instance`` the lanes are named by it, not by who said hello
    first; the same instance again ends the session it had."""
    def feed(order):
        got = {}
        engines = [Engine.connect(rig.dir, name="daw", role="plugin", instance=i) for i in order]
        try:
            with rig.held():
                for e, i in zip(engines, order, strict=True):
                    e.ingest("x", 0.25 if i == "aa" else 0.75)
                time.sleep(0.1)
            got = rig.frames(1, _lanes)
            assert [e.welcome["prefix"] for e in engines] == [f"daw-{i}" for i in order]
        finally:
            for e in engines:
                e.close()
        return got
    want = {"daw-aa.x": 0.25, "daw-bb.x": 0.75}
    assert feed(["aa", "bb"]) == want and feed(["bb", "aa"]) == want


def test_the_same_instance_again_takes_its_lanes_over_and_a_bad_one_is_refused(rig):
    with Engine.connect(rig.dir, name="daw", role="plugin", instance="aa") as old:
        old.ingest("x", 0.25)
        rig.frames(1, _lanes)
        with Engine.connect(rig.dir, name="daw", role="plugin", instance="aa") as new:
            with rig.held():
                new.ingest("x", 0.5)
                time.sleep(0.1)
            assert rig.frames(1, _lanes) == {"daw-aa.x": 0.5}
            with rig.held():
                held = [x.client.id for x in rig.control.io.sessions.values()]
            assert new.welcome["client"] in held and old.welcome["client"] not in held
    with pytest.raises(EngineError) as bad:
        Engine.connect(rig.dir, name="daw", role="plugin", instance="a.b")
    assert bad.value.code == "bad-value"


def _host(rig):
    return Engine.connect(rig.dir, name="daw", role="plugin", instance="main")


def _route(eng, slot: int, pid: str, verb: str = "route", **args):
    return eng.batch([command(verb, pid, source=f"control:daw-main.{slot}", **args)], epoch=None)


def test_a_lane_let_go_puts_its_param_back_on_its_base_until_its_next_value(rig):
    pid = "shape.1.bright"
    with _host(rig) as daw:
        assert _route(daw, 1, pid, op="position", depth=1.0).ok
        base = _value(rig, pid)

        def said(v):
            daw.ingest("1", v)
            time.sleep(0.1)
            return rig.frames(200, lambda r: r.reg[pid].value)

        full = 4.0                                      # the top of Brightness's taper
        assert said(1.0) == pytest.approx(full, rel=1e-3)
        assert said(None) == pytest.approx(base, rel=1e-3)
        assert said(1.0) == pytest.approx(full, rel=1e-3)
        assert _value(rig, pid) == pytest.approx(base)
        with rig.held():
            assert rig.control.io.unread == 0
    assert not rig.errors


def test_a_plugin_makes_and_takes_out_routes_from_its_own_lanes_alone(rig):
    pid = "shape.1.bright"
    with _host(rig) as daw:
        for source in ("lfo:0", "control:daw-other.1", "control:daw-mainly.1", None):
            got = daw.batch([command("route", pid, **({} if source is None else {"source": source}))], epoch=None)
            assert not got.ok and got.refusal.code == "role"
        with rig.held() as r:
            other = r.table.routes()[0]
        got = daw.batch([command("unroute", other.target, source=other.source)], epoch=None)
        assert not got.ok and got.refusal.code == "role"
        assert _route(daw, 1, "shape.1.frac_detail", op="position").ok     # a cost knob, as from the panel
        assert not _route(daw, 2, "output.dim", op="position").ok          # the meta controller's
        assert _route(daw, 3, other.target, op="position").refusal.code == "would-ask"   # it has a performer
        assert _route(daw, 1, "shape.1.frac_detail", verb="unroute").ok
        with rig.held() as r:
            assert not [b for b in r.table.routes() if b.source.startswith("control:")]


def test_a_learn_passes_over_a_lane_let_go_and_measures_it_from_its_next_value(rig, daw):
    daw.ingest("x", 0.1)
    rig.frames(5)
    daw.ingest("x", None)
    rig.frames(5)
    with rig.held() as r:
        r.learn.arm("shape.1.bright")
    for v in (0.9, 0.8):                            # back at 0.9: 0.1 from its first value
        daw.ingest("x", v)
        time.sleep(0.05)
    with rig.held() as r:
        assert r.learn.learning == "shape.1.bright"
    daw.ingest("x", 0.6)
    time.sleep(0.05)
    with rig.held() as r:
        assert r.learn.learning is None
        assert [b.target for b in r.table.routes() if b.source == "control:daw.x"] == ["shape.1.bright"]


def test_a_hello_that_waits_is_refused_while_its_instance_is_held_and_ends_nobody(rig):
    def hello(**said):
        return Engine.connect(rig.dir, name="daw", role="plugin", instance="main", **said)

    first = hello(wait=True)
    with pytest.raises(EngineError) as held:
        hello(wait=True)
    assert held.value.code == "held"
    assert first.set("shape.1.speed", value=0.25).ok       # its session stands
    first.close()
    second = hello(wait=True)                              # free again
    second.ctx.destroy(linger=0)                           # gone with no goodbye
    time.sleep(0.05)
    third = hello(wait=True)
    with hello() as taker:                                 # one that does not wait takes it over
        assert taker.set("shape.1.speed", value=0.5).ok
        with pytest.raises(EngineError) as gone:
            third.set("shape.1.speed", value=0.25)
        assert gone.value.code == "no-client"
    third.ctx.destroy(linger=0)


def test_the_lanes_a_batch_carries_are_read_before_it_lands_and_outlast_an_older_message(rig):
    pid = "shape.1.bright"
    with _host(rig) as daw:
        assert _route(daw, 1, pid, op="position", depth=1.0).ok
        blob = daw.patch_out().results[0]["patch"]
        daw.ingest("1", 1.0, at=1.0)
        time.sleep(0.1)
        with rig.held():
            daw.ingest("1", 1.0, at=2.0)                   # waiting beside the request, and older
            _arrived(rig)
            ask = {"op": "batch", "ask": 9000, "lanes": {"1": [None, 3.0]},
                   "batch": {"client": daw.id, "label": "", "commands": [
                       command("patch_in", "", patch=blob, air=True)]}}
            daw.dealer.send(wire_server.encode(ask))
            time.sleep(0.05)
        rig.frames(3)
        with rig.held() as r:
            lanes = rig.control.io.lanes
            assert math.isnan(lanes.values[lanes.names["daw-main.1"]])
            assert r.table.owner(pid).source == "control:daw-main.1"
    assert not rig.errors


def test_a_plugin_moves_a_param_between_its_own_lanes_unasked(rig):
    pid = "shape.1.bright"
    with _host(rig) as daw:
        assert _route(daw, 1, pid, op="position").ok
        assert _route(daw, 2, pid, op="position").ok
        with rig.held() as r:
            assert [b.source for b in r.table.routes_to(pid)] == ["control:daw-main.2"]


def test_a_plugins_lane_learned_on_a_param_centred_on_zero_is_its_fader_and_a_performers_a_push(rig, eng):
    with rig.held() as r:
        taken = {b.target for b in r.table.routes()}
        free = [p.id for p in r.reg if p.modulatable and centred_target(p) and not p.alias
                and part_of(p) == "patch" and p.id not in taken][:2]
    with _host(rig) as daw:
        for client, lane, pid, op in ((daw, "daw-main.1", free[0], "position"),
                                      (eng, "telephone.1", free[1], "push")):
            client.ingest("1", 0.1)
            time.sleep(0.05)
            rig.frames(3)
            with rig.held() as r:
                r.learn.arm(pid)
            rig.frames(2)
            client.ingest("1", 0.9)
            time.sleep(0.05)
            rig.frames(3)
            with rig.held() as r:
                assert [(b.source, b.op) for b in r.table.routes_to(pid)] == [(f"control:{lane}", op)]


def test_a_learn_armed_again_reads_where_the_lanes_are_afresh(rig, daw):
    with rig.held():
        daw.ingest("x", 0.1)
        _arrived(rig)
    rig.frames(2)
    with rig.held() as r:
        r.learn.arm("shape.1.bright")
    daw.ingest("x", 0.3)
    rig.frames(5)
    with rig.held() as r:
        r.learn.arm("shape.1.speed")                # armed again with the lane at 0.3
    daw.ingest("x", 0.4)                            # 0.3 from where the first arm read it
    rig.frames(5)
    with rig.held() as r:
        assert r.learn.learning == "shape.1.speed"
        assert not [b for b in r.table.routes() if b.source == "control:daw.x"]


def test_a_session_gone_mid_frame_keeps_what_the_other_lanes_did_this_frame(rig, eng, daw):
    with rig.held():
        eng.ingest("a", 0.25)
        daw.ingest("b", 0.75)
        time.sleep(0.1)
    rig.frames(1)
    with rig.held():
        io = rig.control.io
        lanes = io.lanes
        lanes.moved = {lanes.names["daw.b"]}
        gone = next(s for s in io.sessions.values() if s.client.id == "telephone")
        io._forget(gone)
        assert lanes.moved == {lanes.names["daw.b"]} == {0}


def test_a_server_from_a_build_without_ingest_serves_on_after_a_reload(rig, eng):
    """A live `Server` re-classed by a hot reload keeps its own fields and
    lacks the new ones: it reads the class's, takes no ingest, and serves."""
    with rig.held():
        io = rig.control.io
        for name in ("pull", "keys", "lanes", "ingested", "ingest_cost", "unkeyed", "unread"):
            io.__dict__.pop(name)
        for s in io.sessions.values():
            del s.key, s.prefix
    eng.ingest("x", 0.5)
    rig.frames(3)
    assert eng.set("shape.1.bright", value=2.0).ok
    with Engine.connect(rig.dir, name="later") as later:
        assert "ingest_key" not in later.welcome
    eng.close()
    with rig.held() as r:
        assert _lanes(r) == {} and not rig.errors and list(rig.api.clients) == []


def test_an_osc_device_whose_role_is_client_keeps_its_scheme_and_its_rows(tmp_path):
    """The lanes clients feed are under the control entry's own role, so a
    device another entry names (an OSC role ``client``, ``host``) opens as
    it always did and a row saved on its scheme reads it, not an ingest lane."""
    from pythonosc.udp_client import SimpleUDPClient

    from hyperspace.routing import Binding

    osc = {"role": "client", "kind": "osc", "enabled": True, "host": "127.0.0.1", "port": 0, "axes": ["/x"]}
    rig = Rig(tmp_path / "home", more=[osc]).start()
    try:
        phone = rig.devices.get("client")
        assert phone.error == "" and phone.io is not None and phone.feeds == ("client",)
        assert rig.control.feeds == ("control",)
        with rig.held() as r:
            r.table.add(Binding("client:x", "shape.1.bright", "position"))
        with Engine.connect(rig.dir, name="x", role="plugin") as daw:
            assert daw.welcome["scheme"] == "control"
            daw.ingest("x", 0.9)
            SimpleUDPClient("127.0.0.1", phone.io.port).send_message("/x", 0.25)
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                got = rig.frames(1, lambda r: (_lanes(r), r.router.feeds.get("client"),
                                               r.reg["shape.1.bright"].eff_norm))
                if got[0] and got[1] is not None:
                    break
        lanes, fed, eff = got
        assert lanes == {"x.x": pytest.approx(0.9)}
        assert list(fed) == [pytest.approx(0.25)] and eff == pytest.approx(0.25, abs=1e-6)
        assert not rig.errors
    finally:
        rig.close()


def test_a_panel_over_the_wire_is_given_no_ingest(tmp_path):
    rig = Rig(tmp_path / "home", entry={"roles": ["performer", "panel"]}).start()
    try:
        with Engine.connect(rig.dir, name="desk", role="panel") as e:
            assert "ingest" not in e.welcome and "ingest_key" not in e.welcome
            with pytest.raises(EngineError):
                e.ingest("x", 0.5)
    finally:
        rig.close()


def test_closing_the_device_takes_its_lanes_away(tmp_path):
    rig = Rig(tmp_path / "home").start()
    try:
        e = Engine.connect(rig.dir, name="daw", role="plugin")
        e.ingest("x", 0.5)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not rig.frames(1, _lanes):
            time.sleep(0.01)
        e.ctx.destroy(linger=0)
    finally:
        rig.close()
    assert "control" not in rig.r.router.feeds and "control" not in rig.r.router.names


@pytest.mark.slow
def test_an_engine_without_the_entry_opens_no_socket_and_imports_no_zmq():
    script = """
import sys
from hyperspace import devices
reg = devices.DeviceRegistry([{"role": "control", "kind": "control", "enabled": False}])
reg.open_all()
print([d.status for d in reg], "zmq" in sys.modules)
"""
    out = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, check=False,
                         cwd=str(Path(__file__).parents[2]), timeout=120)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "['off'] False"


def test_the_client_and_the_server_agree_on_the_protocol_and_the_folder():
    assert wire_client.PROTOCOL == PROTOCOL
    assert (wire_client.DIR, wire_client.DISCOVERY) == (wire_server.DIR, wire_server.DISCOVERY)
    assert wire_client.EVENT_TOPIC == wire_server.EVENT_TOPIC


def test_the_client_imports_nothing_of_the_engines():
    import ast
    tree = ast.parse(Path(wire_client.__file__).read_text())
    heads = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            heads |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            assert n.level == 0, "a relative import"
            heads.add((n.module or "").split(".")[0])
    assert "hyperspace" not in heads and heads <= set(sys.stdlib_module_names) | {"zmq"}


# ---- the wire's JSON: what it carries, what it changes on the way, what it has no form for ----


class _Mode(enum.Enum):
    ON = "on"


@dataclass
class _Spot:
    x: int


def test_a_message_reads_back_with_tuples_as_lists_and_keys_as_words():
    got = wire_server.decode(wire_server.encode({"size": (160, 90), "cells": {"a": [1, 2.5, None, True]}}))
    assert got == {"size": [160, 90], "cells": {"a": [1, 2.5, None, True]}}


def test_what_json_cannot_hold_is_made_so_and_never_raises():
    doc = {"nan": math.nan, "inf": -math.inf, "spectrum": np.arange(3, dtype=np.float32),
           "mode": _Mode.ON, 3: "three"}
    got = wire_server.decode(wire_server.encode(doc))
    assert got == {"nan": None, "inf": None, "spectrum": [0.0, 1.0, 2.0], "mode": "on", "3": "three"}


@pytest.mark.parametrize(("doc", "named"), [
    ({"held": frozenset({"SUPER"})}, "held: frozenset"),
    ({"rows": [{"kind": _Mode.ON}]}, "rows[0].kind: _Mode"),
    ([_Spot(1)], "[0]: _Spot"),
    ({"by": {1: "one"}}, "by[1]: a int key"),
    ({"bytes": b"x"}, "bytes: bytes"),
    ({"call": len}, "call: builtin_function_or_method"),
    (Refusal("busy", "later"), "the value: Refusal"),
])
def test_unfit_names_where_json_has_no_form_for_what_is_there(doc, named):
    assert wire_server.unfit(doc) == named


def test_unfit_passes_what_encode_carries_as_it_says():
    assert wire_server.unfit({"a": (1, 2), "b": math.nan, "c": np.zeros(2), "d": np.float32(1.5),
                        "e": [None, True, "x", 3]}) is None


def test_a_reply_reads_back_as_the_engine_wrote_it():
    r = Reply(False, Refusal("stale", "the graph moved", at=1), [{"id": "x"}], "deck 1", 4, 9, True)
    assert Reply.from_json(wire_server.decode(wire_server.encode(r.to_json()))) == r
    ok = Reply(True, results=[{"id": "shape.1.bright", "norm": 0.4}], deck="deck 2", epoch=2, serial=3)
    assert Reply.from_json(wire_server.decode(wire_server.encode(ok.to_json()))) == ok


def test_a_batch_reads_back_as_it_was_sent():
    b = Batch("panel", (Command("set", "shape.1.bright", {"norm": 0.4}),), "bright", 3,
              gesture="knob#1", phase="begin")
    assert Batch.from_json(wire_server.decode(wire_server.encode(b.to_json()))) == b


# ---- the DAW plugin ----


def test_a_plugin_reads_the_patch_hears_an_edit_and_hands_its_blob_back_as_one_undo_step(rig):
    with Engine.connect(rig.dir, name="daw", role="plugin") as daw:
        loaded = daw.state["loaded"]
        assert loaded["name"] == "kinetic/kinetic-tunnel" and loaded["dirty"] is False
        assert isinstance(daw.state["lanes"], dict)
        shown = daw.describe(["shape.1.bright"])["shape.1.bright"]
        assert shown["kind"] == "continuous" and shown["writable"] is True and "ends" in shown
        out = daw.patch_out()
        assert out.ok, out.refusal
        blob = out.results[0]["patch"]
        assert out.results[0]["name"] == "kinetic/kinetic-tunnel"
        was = _value(rig, "shape.1.bright")
        with rig.held():
            panel = rig.api.hello("panel", role=surface.PANEL)
            rig.clients.send(panel, surface.Batch(panel.id, (surface.Command(
                "set", "shape.1.bright", {"value": 2.0}),)), lambda reply: None)
        e = _until(daw, lambda e: e["kind"] == "edited")
        assert e["dirty"] is True and e["name"] == "kinetic/kinetic-tunnel"
        assert _value(rig, "shape.1.bright") == pytest.approx(2.0)
        back = daw.patch_in(blob, air=True)
        assert back.ok, back.refusal
        assert _value(rig, "shape.1.bright") == pytest.approx(was)
        undone = daw.undo()
        assert undone.ok and undone.results[0]["step"] == "daw: patch_in kinetic/kinetic-tunnel"
        assert _value(rig, "shape.1.bright") == pytest.approx(2.0)


# ---- two outside clients and the panel ----


def test_two_outside_clients_drive_the_engine_while_the_panel_reads_their_writes(rig, eng, daw):
    """A language controller sets a value, a DAW plugin sets another, keeps
    its patch as a blob and plays a lane a route makes a performer of a third,
    and the panel in the engine's process reads every write and who made it."""
    from support.undo import DT

    from hyperspace.routing import Binding
    from hyperspace.surface.engine import SNAPSHOT_S

    with rig.held() as r:
        panel = rig.api.hello("panel", role=surface.PANEL)
        r.table.add(Binding(f"{daw.welcome['scheme']}:daw.x", "shape.1.bright", "push"))

    def rows(_r):
        s = rig.api.snapshot(panel)
        cols = s["values"]["columns"]
        return {row[0]: dict(zip(cols, row, strict=True)) for row in s["values"]["rows"]}

    before = rig.frames(1, rows)
    assert eng.set("shape.1.speed", value=0.25).ok
    assert daw.set("hueturn.1.speed", norm=0.8).ok
    blob = daw.patch_out()
    assert blob.ok and blob.results[0]["patch"]
    for v in (0.1, 0.9):
        with rig.held():
            daw.ingest("x", v)
            _arrived(rig)
        rig.frames(2)
    rig.frames(int(SNAPSHOT_S / DT) + 1)        # the panel's snapshots are paced
    after = rig.frames(1, rows)
    assert after["shape.1.speed"]["text"] != before["shape.1.speed"]["text"]
    assert after["hueturn.1.speed"]["text"] != before["hueturn.1.speed"]["text"]
    with rig.held() as r:
        assert r.reg["shape.1.speed"].base == pytest.approx(0.25)
        assert r.reg["shape.1.bright"].value != pytest.approx(r.reg["shape.1.bright"].base)
        writers = {e.get("by") for e in rig.api.watched.log if e.get("kind") == "written"}
        assert {"telephone", "daw"} <= writers, writers
    assert not rig.errors


# ---- the Rekordbox source ----


def _frames_until(rig, want, wait: float = 20.0):
    end = time.monotonic() + wait
    while time.monotonic() < end:
        rig.frames(1)
        with rig.held() as r:
            if want(r.deck.clock):
                return
        time.sleep(0.02)
    raise AssertionError("never")


def test_a_linked_clock_starts_the_source_and_reads_what_it_says(rig):
    with rig.held() as r:
        r.deck.clock.link = tempo.Linked("Rekordbox")
    # the real program, which finds no Rekordbox here
    _frames_until(rig, lambda c: c.link.words() == "Rekordbox isn't running")
    source = rig.control.__dict__["_source"]
    proc = source.proc
    with rig.held() as r:
        r.deck.clock.link = None
    rig.frames(2)
    assert source.proc is None and proc.wait(timeout=10) == 0


def test_a_linked_clock_takes_a_tempo_from_the_source_alone(rig, monkeypatch):
    monkeypatch.setattr(wire_server, "Source", lambda *a: SimpleNamespace(tick=lambda w: None, close=lambda: None))
    with rig.held() as r:
        r.deck.clock.link = tempo.Linked("Rekordbox")
    said = {"bpm": 141.0, "beat": None, "words": "Deck 1 · 141.00"}
    other = Engine.connect(rig.dir, name="telephone")
    mine = Engine.connect(rig.dir, name="rekordbox")
    try:
        for _ in range(5):
            other.tempo({**said, "bpm": 99.0, "at": time.monotonic()})
            rig.frames(2)
        with rig.held() as r:
            assert r.deck.clock.bpm != 99.0

        def heard(clock):
            mine.tempo({**said, "at": time.monotonic()})
            return clock.bpm == 141.0

        _frames_until(rig, heard)
    finally:
        other.close()
        mine.close()
