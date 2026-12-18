"""The control API over ZeroMQ: a client reads the token, says hello, reads
the snapshot, follows the events and sends batches to a running engine over
the real socket, and the engine lands them in the scene-setter slot. The
values are a language controller's sentences on `kinetic-tunnel`: each
param's base before and after, its readout, and the performer that rides on
it."""

from __future__ import annotations

import json
import os
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest
import zmq
from support.wire import Engine as Rig

from hyperspace.surface import PROTOCOL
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
    assert w["ops"] == [o for o in wire_server.OPS if o != "quit"]       # quit is the owner's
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


def test_a_folder_others_can_read_is_refused(tmp_path):
    folder = tmp_path / "c"
    folder.mkdir(mode=0o755)
    folder.chmod(0o755)
    with pytest.raises(ValueError, match="can be read by other users"):
        wire_server.ControlDevice("control", {"dir": str(folder)}).open()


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
