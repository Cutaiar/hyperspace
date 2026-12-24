"""The panel over the wire: its hello makes its session on the engine's side,
on the meta controller's panel pointer; a ``read`` answers the named
`Surface` reads a panel makes, together, refusing the rest in words, within
its time on the frame; and `PanelClient` over `remote.RemoteSurface` reads
through a mirror that costs one request a panel frame once warm, while its
batches land through the engine's frame and their replies reach it."""

from __future__ import annotations

import subprocess
import sys
import time
from collections import deque
from types import SimpleNamespace

import pytest
from support.wire import Engine as Served
from support.wire import Turns

from hyperspace import surface, ui_client
from hyperspace.surface import Batch, Command, Refusal, Reply
from hyperspace.surface.wire import remote
from hyperspace.surface.wire import server as wire_server
from hyperspace.surface.wire.client import Engine, EngineError
from hyperspace.surface.wire.remote import Connection, EngineGone, RemoteDevice, RemoteSurface

BRIGHT = "shape.1.bright"
SPEED = "shape.1.speed"


@pytest.fixture()
def served(tmp_path):
    r = Served(tmp_path / "home", entry={"owner": True}, meta=True).start()
    yield r
    r.close()


@pytest.fixture()
def conn(served):
    c = Connection.connect(served.dir)
    yield c
    c.close()


def _read(conn, *reads) -> list:
    got = conn.ask({"op": "read", "reads": [list(r) for r in reads]})
    assert got["op"] == "read", got
    return [remote.answer_of(a) for a in got["read"]]


# ---- the hello ----

def test_a_panel_says_hello_over_the_wire_on_the_meta_controllers_panel_pointer(served, conn):
    w = conn.welcome
    assert w["role"] == surface.PANEL and w["client"] == conn.id and w["topic"]
    assert w["reads"] == sorted(wire_server.READS) and w["max_reads"] == wire_server.MAX_READS
    assert "read" in w["ops"] and "quit" in w["ops"]        # the owner's token admitted it
    with served.held():
        session = served.api.clients[conn.id]
        assert session.role == surface.PANEL and session.pointer is served.meta.panel_pointer


def test_a_panel_is_admitted_by_control_jsons_token_only_when_the_entry_lists_it(tmp_path):
    closed = Served(tmp_path / "a", meta=True).start()
    try:
        with pytest.raises(EngineGone) as e:
            Connection.connect(closed.dir)
        assert e.value.code == "role" and "panel" in e.value.words
    finally:
        closed.close()
    listed = Served(tmp_path / "b", entry={"roles": ["panel"]}, meta=True).start()
    try:
        c = Connection.connect(listed.dir)
        assert c.role == surface.PANEL and "quit" not in c.welcome["ops"]
        c.close()
    finally:
        listed.close()


def test_a_performers_welcome_names_no_read_and_its_read_is_refused_in_words(served):
    with Engine.connect(served.dir, name="telephone") as eng:
        assert "read" not in eng.welcome["ops"] and "reads" not in eng.welcome
        with pytest.raises(EngineError) as e:
            eng.ask({"op": "read", "reads": [["tempo", [], {}]]})
        assert e.value.code == "role" and "only a panel reads by name" in e.value.words


# ---- the read op ----

def test_a_read_answers_every_read_it_names_together_in_order(served, conn):
    with served.held() as r:
        r.reg[BRIGHT].set(1.5)
        epoch = served.api.graph_epoch(served.api.clients[conn.id])
    got = _read(conn, ["graph_epoch", [], {}], ["values", [[BRIGHT]], {}], ["open_questions", [], {}],
                ["inlets", ["nope"], {}])
    assert got[0] == epoch
    assert got[1][BRIGHT]["value"] == pytest.approx(1.5)
    assert got[2] == [] and got[3] == []


def test_a_read_refuses_in_words_a_name_no_panel_reads(served, conn):
    for name in ("snapshot", "land", "hello", "bye", "__class__", "take_feed"):
        (got,) = _read(conn, [name, [], {}])
        assert isinstance(got, Refusal) and got.code == "bad-command", name
        assert got.words == wire_server.READ_NAME.format(name=name)
    (got,) = _read(conn, ["tempo"])               # not [name, args, kwargs]
    assert isinstance(got, Refusal) and got.code == "bad-command"
    many = conn.ask({"op": "read", "reads": [["tempo", [], {}]] * (wire_server.MAX_READS + 1)})
    assert many["op"] == "refusal" and many["refusal"]["code"] == "bad-command"


def test_an_answer_json_cannot_carry_is_refused_unfit_and_one_with_to_json_crosses_as_its_type(
        served, conn, monkeypatch):
    monkeypatch.setattr(type(served.api), "tempo", lambda self, by: SimpleNamespace(bpm=120.0))
    monkeypatch.setattr(type(served.api), "decks", lambda self, by: Reply(True, deck="deck 1", serial=7))
    tempo, decks = _read(conn, ["tempo", [], {}], ["decks", [], {}])
    assert isinstance(tempo, Refusal) and tempo.code == "unfit"
    assert tempo.words == wire_server.READ_UNFIT.format(name="tempo", what="SimpleNamespace")
    assert isinstance(decks, Reply) and decks.ok and decks.deck == "deck 1" and decks.serial == 7


def test_a_read_that_raises_is_refused_in_words_and_the_frame_goes_on(served, conn, monkeypatch):
    def broken(self, by):
        raise ValueError("no such thing")
    monkeypatch.setattr(type(served.api), "tempo", broken)
    tempo, epoch = _read(conn, ["tempo", [], {}], ["graph_epoch", [], {}])
    assert isinstance(tempo, Refusal) and "ValueError: no such thing" in tempo.words
    assert isinstance(epoch, int) and not served.errors


def test_reads_past_the_requests_time_are_answered_busy(served, conn, monkeypatch):
    monkeypatch.setattr(wire_server, "READS_MS", 0.0)
    got = _read(conn, *[["graph_epoch", [], {}]] * 5)
    assert isinstance(got[0], int)                      # one read is always answered
    assert all(isinstance(g, Refusal) and g.code == "busy" for g in got[1:])


def test_a_read_whose_last_cost_will_not_fit_the_time_left_is_skipped_unless_it_is_first(
        served, conn, monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(wire_server, "_clock", lambda: clock[0])
    api = type(served.api)

    def costing(fn, ms):
        def read(self, *a, **k):
            clock[0] += ms / 1000.0
            return fn(self, *a, **k)
        return read
    monkeypatch.setattr(api, "tempo", costing(api.tempo, 3 * wire_server.READS_MS))
    monkeypatch.setattr(api, "decks", costing(api.decks, 0.5 * wire_server.READS_MS))
    assert not isinstance(_read(conn, ["tempo", [], {}])[0], Refusal)     # first: always read
    decks, tempo, epoch = _read(conn, ["decks", [], {}], ["tempo", [], {}], ["graph_epoch", [], {}])
    assert isinstance(tempo, Refusal) and tempo.code == "busy"          # its last cost won't fit
    assert not isinstance(decks, Refusal) and isinstance(epoch, int)    # the reads behind it still are
    tempo, decks = _read(conn, ["tempo", [], {}], ["decks", [], {}])
    assert not isinstance(tempo, Refusal) and isinstance(decks, Refusal)  # first; its time spent


def test_the_reads_cost_the_frame_within_their_time(served, conn):
    reads = [["values", [[BRIGHT]], {}], ["tempo", [], {}], ["decks", [], {}], ["sequencer", [], {}],
             ["routing", [], {}], ["status", [], {}], ["alerts", [], {}], ["wants", [], {}]] * 8
    costs = []
    for _ in range(30):
        conn.ask({"op": "read", "reads": reads})
        costs.append(served.frames(1, lambda r: served.control.io.read_cost))
    # reads stop at READS_MS, so a request costs about that and one read more
    assert max(costs) < wire_server.READS_MS + 25.0, costs


# ---- the panel's client over the wire ----

@pytest.fixture()
def over(served, conn):
    api = RemoteSurface(conn)
    pc = ui_client.PanelClient(api, RemoteDevice(conn), held=lambda: False)
    return SimpleNamespace(served=served, conn=conn, api=api, pc=pc)


def _panel_frame(o, read=(BRIGHT,)) -> None:
    """One panel frame: the surface's tick, the client's frame, the reads a
    page makes, and the frame's first asks sent."""
    o.api.tick()
    o.pc.frame()
    for pid in read:
        o.pc.view(pid)
    o.pc.tempo()
    o.pc.decks()
    o.api.flush()


def _settled(o) -> None:
    """What the mirror asked has come back: its requests answered."""
    end = time.monotonic() + 5
    while o.api.asking() and time.monotonic() < end:
        o.conn.pump(0.005)
    assert not o.api.asking()


def _warm(o, read=(BRIGHT,)) -> None:
    """Panel frames until the reads a page makes are answered from the mirror."""
    for _ in range(4):
        _panel_frame(o, read)
        _settled(o)


def _heard(o, ask):
    """`ask()`'s answer once the mirror holds it: asked, its first ask sent
    and answered, asked again."""
    got = ask()
    end = time.monotonic() + 5
    while remote.is_not_yet(got) and time.monotonic() < end:
        o.api.flush()
        _settled(o)
        got = ask()
    return got


def _waits(over, monkeypatch) -> list[str]:
    """Every wait for the engine's answer from here on, by its op."""
    waits: list[str] = []
    ask = over.conn.ask

    def counted(msg, *a, **k):
        waits.append(msg.get("op"))
        return ask(msg, *a, **k)

    monkeypatch.setattr(over.conn, "ask", counted)
    return waits


def test_a_first_read_answers_not_yet_at_once_then_the_mirror_sends_one_request_a_frame(
        over, monkeypatch):
    waits = _waits(over, monkeypatch)
    _panel_frame(over)
    assert over.api.misses > 0 and waits == []
    assert over.pc.view(BRIGHT).placeholder and over.pc.base(BRIGHT) is None
    _warm(over)
    assert not over.pc.view(BRIGHT).placeholder
    assert over.pc.base(BRIGHT) is not None and waits == []
    misses, sent = over.api.misses, over.conn.requests
    for _ in range(20):
        _panel_frame(over)
        time.sleep(0.005)
    assert over.api.misses == misses
    assert 1 <= over.conn.requests - sent <= 20          # at most one a frame, none waited on
    assert waits == []


def test_a_frames_first_asks_go_as_one_request_with_its_family_and_what_follows_them(over, monkeypatch):
    _warm(over, read=())
    sent: list[list] = []
    send = over.conn.send

    def counted(msg, *a, **k):
        if msg.get("op") == "read":
            sent.append([r[0] for r in msg["reads"]])
        return send(msg, *a, **k)

    monkeypatch.setattr(over.conn, "send", counted)
    over.pc.view("kaleido.1.segments")
    over.pc.view("fade.1.level")
    over.pc.status()
    over.api.flush()
    assert len(sent) == 1 and {"describe", "values", "status"} <= set(sent[0]), sent
    assert sent[0].count("describe") > 2                  # their families come along
    _settled(over)
    assert not over.pc.view("kaleido.1.segments").placeholder


def test_a_read_through_the_mirror_follows_the_engine_within_frames(over):
    for _ in range(3):
        _panel_frame(over)
    with over.served.held() as r:
        r.reg[BRIGHT].set(2.5)
    end = time.monotonic() + 5
    while time.monotonic() < end and over.pc.base(BRIGHT) != pytest.approx(2.5):
        _panel_frame(over)
        time.sleep(0.005)
    assert over.pc.base(BRIGHT) == pytest.approx(2.5)


def test_a_batch_lands_through_the_engines_frame_and_its_reply_reaches_the_client(over):
    heard: list[Reply] = []
    _panel_frame(over)
    assert over.pc.send(Command("set", BRIGHT, {"value": 2.0}), label="brighter", heard=heard.append)
    end = time.monotonic() + 5
    while time.monotonic() < end and not heard:
        _panel_frame(over)
        time.sleep(0.005)
    assert heard and heard[0].ok, heard
    with over.served.held() as r:
        assert r.reg[BRIGHT].base == pytest.approx(2.0)
    asked = over.pc.ask(Command("set", "nope.1.x", {"norm": 0.4}))     # queued, heard at a later frame
    end = time.monotonic() + 5
    while time.monotonic() < end and not asked.done:
        _panel_frame(over)
        time.sleep(0.005)
    refused = asked.value
    assert asked.done and not refused.ok and refused.refusal.code == "no-param"


def test_the_events_come_over_the_feed_and_a_gap_or_a_load_lets_go_of_descriptions(over):
    _panel_frame(over)
    _heard(over, lambda: over.api.describe(over.pc.me, [BRIGHT]))
    key = next(k for k, r in over.api.kept.items() if r.name == "describe")
    log = over.conn.log
    seq, run = over.pc.seq, over.pc.run
    log.extend([{"run": run, "seq": seq + 1, "kind": "serial"}, {"run": run, "seq": seq + 2, "kind": "x"}])
    got = over.api.events(seq, run)
    assert [e["seq"] for e in got["events"]] == [seq + 1, seq + 2] and got["seq"] == seq + 2
    assert not over.api.kept[key].pending
    log.append({"run": run, "seq": seq + 4, "kind": "serial"})          # one lost
    got = over.api.events(seq + 2, run)
    assert got["events"] == [{"seq": seq + 4, "kind": "gap"}]
    assert over.api.kept[key].pending                                   # asked again, the last meanwhile
    answer = over.api.describe(over.pc.me, [BRIGHT])
    assert answer[BRIGHT]["provisional"] is True
    over.conn.log = deque([{"run": "another", "seq": 1, "kind": "serial"}])
    got = over.api.events(seq + 4, run)
    assert got["run"] == "another" and got["events"][0]["kind"] == "gap"


def test_a_provisional_description_is_used_and_not_kept(over):
    _warm(over)
    over.api._forget_kept()
    over.pc.described.clear()
    got = over.pc.describe(BRIGHT)
    assert got is not None and BRIGHT not in over.pc.described


def test_an_engine_that_stops_answering_is_lost(over, monkeypatch):
    assert not over.conn.lost
    monkeypatch.setattr(remote, "LOST_S", 0.0)
    time.sleep(0.01)
    assert over.conn.lost


def test_an_engine_that_no_longer_knows_the_session_ends_it_and_its_refusals_are_no_sign_of_life(over):
    with over.served.held():
        io = over.served.control.io
        io._forget(next(iter(io.sessions.values())))      # as an engine started in its place knows none
    heard = over.conn.heard
    got = over.conn.ask({"op": "ping"})
    assert got["op"] == "refusal" and got["refusal"]["code"] == "no-client"
    assert over.conn.ended and over.conn.lost and over.conn.heard == heard


def test_an_engine_whose_process_has_ended_is_lost_and_never_waited_on(over, monkeypatch, tmp_path):
    done = subprocess.Popen([sys.executable, "-c", ""])
    done.wait()
    monkeypatch.setattr(remote, "ALIVE_S", 0.0)
    assert not over.conn.lost
    over.conn.pid = done.pid
    assert over.conn.lost and over.conn.ended
    folder = tmp_path / "ctl"
    folder.mkdir(mode=0o700)
    (folder / wire_server.DISCOVERY).write_text(
        f'{{"proto": "hyperspace.control/1", "token": "x", "pid": {done.pid}, "cmd": "ipc://{folder}/cmd.sock"}}')
    t0 = time.monotonic()
    with pytest.raises(EngineGone) as e:
        Connection.connect(folder)
    assert time.monotonic() - t0 < 1.0
    assert e.value.code == "no-engine" and f"pid {done.pid}" in e.value.words


def test_a_bye_the_engine_sends_unasked_is_heard(over):
    with over.served.held():
        s = next(iter(over.served.control.io.sessions.values()))
        over.served.control.io.send(s.ident, {"op": "bye"})
    end = time.monotonic() + 5
    while time.monotonic() < end and not over.conn.told_bye:
        over.conn.pump(0.01)
    assert over.conn.told_bye


def test_a_description_a_stale_answer_lacked_is_asked_afresh_not_kept_missing(over):
    _warm(over)
    assert _heard(over, lambda: over.api.describe(over.pc.me, ["nope.1.x"])) == {}   # the deck lacks it
    over.api._forget_kept()                                            # a load: it may be there now
    got = over.api.describe(over.pc.me, ["nope.1.x"])
    assert remote.is_not_yet(got)                                      # asked, not answered provisionally
    over.api._forget_kept()
    got = over.api.describe(over.pc.me, [BRIGHT])
    assert got[BRIGHT]["provisional"] is True


def test_a_request_that_waits_in_vain_is_a_timeout_and_the_connection_goes_on(over):
    got = over.conn.ask({"op": "ping"}, timeout=0.0)
    assert got["op"] == "refusal" and got["refusal"]["code"] == remote.TIMEOUT
    assert not over.conn.lost and over.conn.ask({"op": "ping"})["op"] == "pong"


def test_a_refresh_asks_at_most_max_reads_and_one_unanswered_is_asked_again(over, monkeypatch):
    for pid in ("shape.1.bright", "shape.1.speed", "kaleido.1.segments", "fade.1.level", "hueturn.1.turn"):
        over.api.values(over.pc.me, [pid])
    for r in over.api.kept.values():
        r.asked = True
    over.conn.welcome["max_reads"] = 2
    over.api.tick()
    assert len(over.api.inflight_reads) == 2
    first = over.api.inflight
    over.conn.waiting.pop(first)                                        # its answer lost on the way
    monkeypatch.setattr(remote, "ASK_S", 0.0)
    over.api.tick()
    assert over.api.inflight not in (None, first) and len(over.api.inflight_reads) == 2


def test_a_discovery_file_naming_no_endpoint_is_said_in_words(tmp_path):
    folder = tmp_path / "ctl"
    folder.mkdir(mode=0o700)
    (folder / wire_server.DISCOVERY).write_text('{"proto": "hyperspace.control/1", "token": "x"}')
    with pytest.raises(EngineGone) as e:
        Connection.connect(folder)
    assert e.value.code == "no-engine" and "names no endpoint" in e.value.words


def test_the_client_knows_it_is_a_panel_in_its_own_process(over, served):
    assert over.pc.remote is True
    with served.held():
        here = ui_client.PanelClient(served.api, served.clients)
    assert here.remote is False


def test_a_shared_picture_is_asked_over_the_picture_op_without_waiting(over, monkeypatch):
    waits = _waits(over, monkeypatch)
    assert remote.is_not_yet(over.api.share_picture(over.pc.me, "output", "1"))
    got = _heard(over, lambda: over.api.share_picture(over.pc.me, "output", "1"))
    assert isinstance(got, (dict, Refusal)) and not remote.is_not_yet(got)
    if isinstance(got, Refusal):                     # no publisher on this machine: refused in words
        assert got.words
    assert waits == []


def test_the_feed_is_subscribed_without_waiting_and_answered_once_for_the_ids_asked(over, monkeypatch):
    waits = _waits(over, monkeypatch)
    assert remote.is_not_yet(over.api.subscribe(over.pc.me, [BRIGHT]))
    sent = over.conn.requests
    assert remote.is_not_yet(over.api.subscribe(over.pc.me, [BRIGHT]))
    assert over.conn.requests == sent                # asked once for the same ids
    got = _heard(over, lambda: over.api.subscribe(over.pc.me, [BRIGHT]))
    assert got["ids"] == [BRIGHT] and over.api.watched == {BRIGHT}
    assert waits == []


@pytest.mark.parametrize("late", [0, 2])
def test_the_feeds_word_stands_over_an_older_read_when_the_subscribe_answer_comes_with_or_after_it(
        over, monkeypatch, late):
    """The feed says a value once. The read the panel stood in with until
    then is older, and is never put back over it: not as the `subscribe`
    answer is taken, nor in the `late` frames the answer is behind the word."""
    pc, api, conn = over.pc, over.api, over.conn
    old = _heard(over, lambda: api.values(pc.me, [BRIGHT]))[BRIGHT]["value"]
    api.tick()
    assert pc.base(BRIGHT) == old != pytest.approx(2.0)
    pc.frame()                                          # asks the feed to watch it
    assert pc.base(BRIGHT) == old
    _settled(over)                                      # the read's refresh is from before the change
    with over.served.held() as r:
        r.reg[BRIGHT].set(2.0)
    end = time.monotonic() + 30
    while api.asking() or conn.feed.get(BRIGHT, {}).get("value") != pytest.approx(2.0):
        assert time.monotonic() < end, "the feed or the answer never came"
        conn.pump(0.005)
    subscribe, behind = api.subscribe, iter(range(late))
    monkeypatch.setattr(api, "subscribe", lambda by, ids: (
        remote.not_yet() if next(behind, None) is not None else subscribe(by, ids)), raising=False)
    with over.served.held():                            # no refresh of the read is answered meanwhile
        for _ in range(late + 2):
            api.tick()
            pc.frame()
            assert pc.base(BRIGHT) == pytest.approx(2.0)
    assert pc.watching == (BRIGHT,)


def test_ids_asked_again_while_the_feed_is_moving_to_others_are_watched_again(over):
    """A page that reads other ids for one frame has asked the feed to watch
    those; back on the first before the answer, the panel asks for them
    again, since the engine watches what it was asked last."""
    _warm(over)
    assert over.pc.watching == (BRIGHT,)
    with over.served.held():                            # the engine answers nothing meanwhile
        for read in ((SPEED,), (BRIGHT,), (BRIGHT,)):
            over.api.tick()
            over.pc.frame()
            for pid in read:
                over.pc.base(pid)
    _warm(over)
    with over.served.held() as r:
        assert over.served.api.clients[over.conn.id].feed.ids == (BRIGHT,)
        r.reg[BRIGHT].set(2.0)
    end = time.monotonic() + 5
    while over.pc.base(BRIGHT) != pytest.approx(2.0):
        assert time.monotonic() < end, "the feed never said it"
        _panel_frame(over)
        time.sleep(0.002)


def test_graphs_first_view_is_not_yet_and_comes_without_waiting(over, monkeypatch):
    waits = _waits(over, monkeypatch)
    assert remote.is_not_yet(over.api.graph(over.pc.me, []))
    got = _heard(over, lambda: over.api.graph(over.pc.me, []))
    assert got is not None and not isinstance(got, Refusal)
    assert waits == []


def test_dropped_files_are_taken_without_waiting_and_handed_out_once(over, monkeypatch):
    waits = _waits(over, monkeypatch)
    with over.served.held():
        over.served.api.__dict__.setdefault("drops", {})[over.pc.me.id] = ["/tmp/a.png"]
    assert remote.is_not_yet(over.api.take_dropped(over.pc.me))
    assert _heard(over, lambda: over.api.take_dropped(over.pc.me)) == ["/tmp/a.png"]
    assert _heard(over, lambda: over.api.take_dropped(over.pc.me)) == []
    assert waits == []


def test_an_answer_waited_on_past_its_time_is_a_timeout_and_a_lost_graph_read_is_asked_again(over):
    heard: list[Reply] = []
    _panel_frame(over)
    device = RemoteDevice(over.conn)
    device.send(over.pc.me, Batch(over.pc.me.id, (Command("set", BRIGHT, {"value": 1.0}),)), heard.append)
    over.api.held.view, over.api.graph_opened = object(), []
    over.api.graph(over.pc.me, [])                       # a frame's read: asked at the next tick
    over.api.tick()
    assert over.api.graph_inflight and len(over.conn.due) == 2
    for ask in list(over.conn.due):
        over.conn.due[ask] = 0.0                         # their time is up before any answer is read
    over.conn.expire()
    assert heard and not heard[0].ok and heard[0].refusal.code == remote.TIMEOUT
    assert not over.api.graph_inflight and not over.conn.due


def test_a_take_answer_is_handed_out_once_and_never_overwritten_before_it_is(over):
    r = remote._Read("take_copy", ["take_copy", [], {}], {"id": "x", "to": "y"}, 0)
    over.api.kept["k"] = r
    over.api._refreshed([r], {"read": [{"v": None}]}, over.api.frames)    # a later refresh's None
    assert r.answer == {"id": "x", "to": "y"}
    over.api._refreshed([r], {"read": [{"v": {"id": "x", "running": True}}]}, over.api.frames)
    assert r.answer == {"id": "x", "running": True}


def test_a_read_a_replys_follow_up_makes_is_read_after_the_landing_not_from_the_mirror(over):
    _warm(over)
    me = over.pc.me
    assert over.api.values(me, [BRIGHT])[BRIGHT]["value"] != pytest.approx(2.0)   # kept now
    seen: list = []
    heard = lambda r: seen.append(over.api.values(me, [BRIGHT])[BRIGHT]["value"])
    assert over.pc.send(Command("set", BRIGHT, {"value": 2.0}), label="brighter", heard=heard)
    end = time.monotonic() + 5
    while time.monotonic() < end and not seen:
        _panel_frame(over)
        time.sleep(0.005)
    assert seen == [pytest.approx(2.0)]
    assert over.api.values(me, [BRIGHT])[BRIGHT]["value"] == pytest.approx(2.0)  # and kept so


def test_a_read_answered_for_the_first_time_is_refreshed_at_the_next_tick(over):
    over.api.tick()
    _heard(over, lambda: over.api.audio_source(over.pc.me))     # asked for the first time
    over.api.tick()                                      # the next frame's refresh asks it again
    assert "audio_source" in [r.name for r in over.api.inflight_reads]


def test_a_listing_the_panels_own_trash_changed_shows_it_gone_the_frame_the_trash_lands(
        over, monkeypatch):
    from hyperspace import ui_loadable
    from hyperspace.library import LOADABLE
    monkeypatch.setattr(ui_loadable.imgui, "get_time", lambda: 0.0)   # the listing's poll never comes
    with over.served.held() as r:
        r.loaded_patch.save_as("x/moo")
    panel = SimpleNamespace(client=over.pc)
    _warm(over)
    assert "x/moo" in _heard(over, lambda: ui_loadable.names(panel, LOADABLE) or remote.not_yet())
    heard: list = []
    assert ui_loadable._send(panel, Command("trash", LOADABLE, {"name": "x/moo"}), "trash",
                             (LOADABLE,), heard.append)
    end = time.monotonic() + 5
    while time.monotonic() < end and not heard:
        _panel_frame(over)
        time.sleep(0.005)
    assert heard and heard[0].ok, heard
    assert "x/moo" not in ui_loadable.names(panel, LOADABLE)
    assert "x/moo" in [t["name"] for t in ui_loadable.trashed(panel)]


def _changed_behind_a_read(over) -> float:
    """BRIGHT read until the mirror holds it, then changed in the engine: the value the mirror
    holds."""
    me = over.pc.me
    _warm(over, read=())
    _heard(over, lambda: over.api.values(me, [BRIGHT]))
    over.api.tick()                                       # its refresh, answered before the change
    end = time.monotonic() + 5
    while time.monotonic() < end and over.api.inflight is not None:
        over.conn.pump(0.005)
    held = over.api.values(me, [BRIGHT])[BRIGHT]["value"]
    over.api.tick()
    end = time.monotonic() + 5
    while time.monotonic() < end and over.api.inflight is not None:
        over.conn.pump(0.005)
    assert held != pytest.approx(2.5)
    with over.served.held() as r:
        r.reg[BRIGHT].set(2.5)
    return held


def test_a_read_asked_once_a_second_waits_for_no_answer_and_is_refreshed_beside_it(
        over, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(remote, "_clock", lambda: clock[0])
    held = _changed_behind_a_read(over)
    me, misses = over.pc.me, over.api.misses
    for _ in range(2 * remote.LAPSE_FRAMES):             # a second of frames, the read not asked
        over.api.tick()
    clock[0] += 1.0
    assert over.api.values(me, [BRIGHT])[BRIGHT]["value"] == pytest.approx(held)
    assert over.api.misses == misses
    over.api.tick()                                       # …and asked again beside the frame
    end = time.monotonic() + 5
    while time.monotonic() < end and over.api.inflight is not None:
        over.conn.pump(0.005)
    clock[0] += 1.0
    assert over.api.values(me, [BRIGHT])[BRIGHT]["value"] == pytest.approx(2.5)
    assert over.api.misses == misses


def test_a_read_whose_page_was_away_is_not_yet_then_the_engine_as_it_is_when_asked(over, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(remote, "_clock", lambda: clock[0])
    _changed_behind_a_read(over)
    for _ in range(remote.LAPSE_FRAMES + 1):
        over.api.tick()
    clock[0] += remote.LAPSE_S + 0.1
    assert remote.is_not_yet(over.api.values(over.pc.me, [BRIGHT]))     # never what it held
    got = _heard(over, lambda: over.api.values(over.pc.me, [BRIGHT]))
    assert got[BRIGHT]["value"] == pytest.approx(2.5)


def test_a_read_asked_now_answers_the_engine_as_it_is_and_the_mirror_keeps_that(
        over, monkeypatch):
    monkeypatch.setattr(remote, "_clock", lambda: 100.0)
    _changed_behind_a_read(over)
    for _ in range(remote.LAPSE_FRAMES + 1):              # lapsed by frames, not by time
        over.api.tick()
    me, misses = over.pc.me, over.api.misses
    assert over.api.read_now("values", me, [BRIGHT])[BRIGHT]["value"] == pytest.approx(2.5)
    assert over.api.values(me, [BRIGHT])[BRIGHT]["value"] == pytest.approx(2.5)
    assert over.api.misses == misses
    with pytest.raises(AttributeError):
        over.api.read_now("no_such_read", me)


def test_a_panel_that_is_going_gives_up_a_wait_at_once_and_asks_no_bye(served, conn):
    conn.ask({"op": "read", "reads": [["deck_id", [], {}]]})            # answered while the engine runs
    with served.held():                                                 # the engine stops answering
        conn.stopping = True
        t0 = time.monotonic()
        got = conn.ask({"op": "read", "reads": [["deck_id", [], {}]]})
        assert got["op"] == "refusal" and got["refusal"]["code"] == remote.TIMEOUT
        conn.close()                                                    # no bye waited on
        assert time.monotonic() - t0 < 2 * remote.STOP_LOOK_S + 0.2


# ---- every read gets its turn ----

PAGE = (BRIGHT, "shape.1.speed", "kaleido.1.segments", "fade.1.level", "hueturn.1.turn")


def _answered_frames(o, turns, frames, also=()) -> None:
    """`frames` panel frames, each refresh answered before the next and
    counted, once every read the page asks has had its first answer."""
    for _ in range(200):
        _panel_frame(o, read=PAGE)
        for name in also:
            getattr(o.api, name)(o.pc.me)
        _settled(o)
        if not any(r.first and not r.ahead for r in o.api.kept.values()):
            break
    for _ in range(frames):
        _panel_frame(o, read=PAGE)
        for name in also:
            getattr(o.api, name)(o.pc.me)
        end = time.monotonic() + 5
        while o.api.inflight is not None and time.monotonic() < end:
            o.conn.pump(0.005)
        turns.count()


def test_a_budget_that_reaches_one_read_a_request_refreshes_every_read_within_as_many_requests(
        over, monkeypatch):
    monkeypatch.setattr(wire_server, "READS_MS", 0.0)
    turns = Turns(over.api)
    _answered_frames(over, turns, 5, also=("status", "lines", "alerts"))
    turns.worst = 0
    _answered_frames(over, turns, 40, also=("status", "lines", "alerts"))
    assert turns.most >= 5
    assert turns.worst < turns.most, (turns.names, turns.most)


def test_a_read_dearer_than_the_whole_budget_blocks_no_other_and_is_never_added_to_one(
        over, monkeypatch):
    clock = [0.0]
    monkeypatch.setattr(wire_server, "_clock", lambda: clock[0])

    def costing(fn, ms):
        def read(self, *a, **k):
            clock[0] += ms / 1000.0
            return fn(self, *a, **k)
        return read

    api = type(over.served.api)
    monkeypatch.setattr(api, "tempo", costing(api.tempo, 3 * wire_server.READS_MS))
    monkeypatch.setattr(api, "decks", costing(api.decks, 0.6 * wire_server.READS_MS))
    monkeypatch.setattr(api, "status", costing(api.status, 0.6 * wire_server.READS_MS))
    io = over.served.control.io
    costs: list[float] = []
    read = io._read

    def timed(*a):
        before = io.read_cost
        read(*a)
        costs.append(io.read_cost - before)
    with over.served.held():
        io._read = timed
    turns = Turns(over.api)
    _answered_frames(over, turns, 5, also=("status",))
    turns.worst, costs[:] = 0, []
    _answered_frames(over, turns, 40, also=("status",))
    assert turns.worst < turns.most, (turns.names, turns.most)
    # its cost alone when it is first; skipped, the others read, when it is not
    assert max(costs) <= 3 * wire_server.READS_MS + 1e-6, costs


def test_a_description_is_not_asked_again_straight_after_its_first_answer(over):
    over.api.tick()
    assert remote.is_not_yet(over.api.describe(over.pc.me, [BRIGHT]))     # asked once, by the client
    over.api.flush()
    _settled(over)
    over.api.tick()
    assert "describe" not in [r.name for r in over.api.inflight_reads]


def test_a_read_the_page_no_longer_asks_is_not_refreshed_once_its_lapse_is_past(over, monkeypatch):
    monkeypatch.setattr(wire_server, "READS_MS", 0.0)
    _panel_frame(over, read=PAGE)
    over.api.status(over.pc.me)
    for _ in range(remote.LAPSE_FRAMES + 5):           # status no longer asked
        _panel_frame(over, read=PAGE)
        end = time.monotonic() + 5
        while over.api.inflight is not None and time.monotonic() < end:
            over.conn.pump(0.005)
    over.api.tick()
    assert "status" not in [r.name for r in over.api.inflight_reads]
    assert "status" not in over.api.ages() and "tempo" in over.api.ages()


def test_ages_list_only_the_reads_asked_now_and_no_description(over):
    _panel_frame(over)
    over.api.status(over.pc.me)
    over.api.describe(over.pc.me, [BRIGHT])
    assert "status" in over.api.ages() and "describe" not in over.api.ages()
    _panel_frame(over)
    _panel_frame(over)                                  # status no longer asked
    assert "status" not in over.api.ages() and "tempo" in over.api.ages()


def test_ages_say_how_long_each_read_in_use_has_gone_without_a_fresh_answer(over, monkeypatch):
    _panel_frame(over)
    over.api.graph(over.pc.me, [])
    ages = over.api.ages()
    assert {"tempo", "decks", "graph"} <= set(ages)
    assert all(0.0 <= a < 5.0 for a in ages.values())
    monkeypatch.setattr(wire_server, "READS_MS", 0.0)
    r = next(r for r in over.api.kept.values() if r.name == "tempo")
    r.fresh -= 60.0
    assert over.api.ages()["tempo"] >= 60.0


# ---- reading ahead ----

def _requests(over, monkeypatch) -> list[int]:
    """The reads each ``read`` request sent from here on names."""
    asks: list[int] = []
    send = over.conn.send

    def counted(msg, *a, **k):
        if msg.get("op") == "read":
            asks.append(len(msg["reads"]))
        return send(msg, *a, **k)

    monkeypatch.setattr(over.conn, "send", counted)
    return asks


def _family(over, first: str) -> list[str]:
    ids = [i for i in _heard(over, lambda: over.api.ids(over.pc.me)) if i.startswith(first)]
    assert len(ids) > 5
    return ids


def _one_a_frame(over, ids, read) -> dict:
    """`read(pid)` of each of `ids` on a frame of its own, the frame's first
    asks answered before the next: what each read answered."""
    got = {}
    for pid in ids:
        got[pid] = read(pid)
        over.api.flush()
        _settled(over)
    return got


def test_describing_a_family_one_param_a_frame_asks_far_fewer_times_than_it_has_params(over, monkeypatch):
    _warm(over, read=())
    ids = _family(over, "shape.1.")
    asks = _requests(over, monkeypatch)
    got = _one_a_frame(over, ids, lambda pid: over.api.describe(over.pc.me, [pid]))
    assert sum(1 for g in got.values() if remote.is_not_yet(g)) <= len(ids) // 3, got
    assert len(asks) <= len(ids) // 3, asks


def test_a_family_whose_page_was_away_is_read_afresh_in_few_requests(over, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(remote, "_clock", lambda: clock[0])
    _warm(over, read=())
    ids = _family(over, "shape.1.")
    for pid in ids:
        _heard(over, lambda pid=pid: over.api.values(over.pc.me, [pid]))
    with over.served.held() as r:
        r.reg[BRIGHT].set(2.5)
    for _ in range(remote.LAPSE_FRAMES + 2):
        over.api.tick()
    _settled(over)
    clock[0] += remote.LAPSE_S + 0.1
    asks = _requests(over, monkeypatch)
    got = _one_a_frame(over, ids, lambda pid: over.api.values(over.pc.me, [pid]))
    assert remote.is_not_yet(got[ids[0]])                 # never what it held
    assert _heard(over, lambda: over.api.values(over.pc.me, [BRIGHT]))[BRIGHT]["value"] == pytest.approx(2.5)
    assert len(asks) <= len(ids) // 3, asks


def test_a_value_read_ahead_and_left_unasked_is_read_again_however_soon(over, monkeypatch):
    monkeypatch.setattr(remote, "_clock", lambda: 100.0)
    _warm(over, read=())
    ids = _family(over, "shape.1.")
    _heard(over, lambda: over.api.values(over.pc.me, [next(i for i in ids if i != BRIGHT)]))  # BRIGHT comes along
    with over.served.held() as r:
        r.reg[BRIGHT].set(2.5)
    for _ in range(remote.LAPSE_FRAMES + 2):
        over.api.tick()
    _settled(over)
    assert remote.is_not_yet(over.api.values(over.pc.me, [BRIGHT]))
    assert _heard(over, lambda: over.api.values(over.pc.me, [BRIGHT]))[BRIGHT]["value"] == pytest.approx(2.5)


def test_a_page_returned_to_asks_what_it_read_in_one_request(over, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(remote, "_clock", lambda: clock[0])
    _warm(over, read=())
    me = over.pc.me

    def page():
        return [over.api.players(me), over.api.routing(me), over.api.desk_lines(me)]

    _heard(over, lambda: next((g for g in page() if remote.is_not_yet(g)), None))   # polled once early…
    for _ in range(60):
        over.api.tick()
    _settled(over)
    over.api.routing(me)                                  # …and the rest on the last frame
    for _ in range(20 * 60):                              # twenty seconds away
        over.api.tick()
    _settled(over)
    clock[0] += 20.0
    asks = _requests(over, monkeypatch)
    assert all(remote.is_not_yet(g) for g in page())
    over.api.flush()
    assert len(asks) == 1, asks
    _settled(over)
    assert not any(remote.is_not_yet(g) for g in page())
