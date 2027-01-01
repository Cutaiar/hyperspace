"""Following a Link session (linkfollow.py), what its program says of it (linksource.py, linkheard.py)
and the clock locked to it (tempo.Clock.follow): the wire format, the measured offset, peers that come
and go, and a lock that takes the tempo and the beat but leaves the bar."""

from __future__ import annotations

import os
import socket
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from devices._12 import until
from support.wire import Engine

from hyperspace import linkfollow as lf
from hyperspace import linkheard, linksource, sources
from hyperspace.tempo import Clock
from tools.local_source import LocalLink

NODE = b"peer0001"
SESS = b"session1"
OFFSET_US = 7_000_000.0          # the session's ghost time is this far ahead of ours


def entry(key: bytes, value: bytes) -> bytes:
    return struct.pack(">4sI", key, len(value)) + value


def announce(kind=lf.ALIVE, ttl=5, node=NODE, bpm=128.0, beat=0.0, origin_us=0,
             session=SESS, endpoint=("127.0.0.1", 40000)) -> bytes:
    """A discovery message as a Link peer sends it."""
    body = b""
    if bpm is not None:
        body += entry(b"tmln", struct.pack(">qqq", round(60e6 / bpm), round(beat * 1e6),
                                           origin_us))
    if session is not None:
        body += entry(b"sess", session)
    if endpoint is not None:
        addr = struct.unpack(">I", socket.inet_aton(endpoint[0]))[0]
        body += entry(b"mep4", struct.pack(">IH", addr, endpoint[1]))
    return lf.DISCOVERY + struct.pack(">BBH8s", kind, ttl, 0, node) + body


def pong(ping_bytes: bytes, ghost_us: int, session=SESS) -> bytes:
    """A peer's answer: its session, its ghost time, the ping's entries back."""
    echoed = ping_bytes[len(lf.MEASURE) + 1:]
    return (lf.MEASURE + bytes([lf.PONG]) + entry(b"sess", session)
            + entry(b"__gt", struct.pack(">q", ghost_us)) + echoed)


class Wire:
    """A unicast socket that keeps what is sent and has nothing to read."""

    def __init__(self):
        self.sent: list[tuple[bytes, tuple[str, int]]] = []

    def sendto(self, data, to):
        self.sent.append((data, to))

    def recv(self, n):
        raise BlockingIOError

    def close(self):
        pass


class Time:
    def __init__(self, t=100.0):
        self.t = t

    def __call__(self):
        return self.t


def measured(now: Time, wire: Wire, f: lf.Follower) -> None:
    """Answer every ping the follower sends, with no delay on the wire, until it
    has an offset."""
    for _ in range(4 * lf.SAMPLES):
        f.poll()
        while wire.sent:
            data, _to = wire.sent.pop(0)
            f.hear(pong(data, round(now.t * 1e6 + OFFSET_US)))
        now.t += 2 * lf.PING_GAP_S
        if f.offset_us is not None:
            return
    pytest.fail("never measured")


@pytest.fixture
def follower():
    now, wire = Time(), Wire()
    return now, wire, lf.Follower(now, sockets=(None, wire))


# ---------------------------------------------------------------- the wire

def test_a_discovery_message_reads_as_its_timeline_session_and_endpoint():
    a = lf.parse_discovery(announce(bpm=125.0, beat=3.5, origin_us=42,
                                    endpoint=("192.168.1.7", 51234)))
    assert (a.kind, a.ttl, a.node, a.session) == (lf.ALIVE, 5, NODE, SESS)
    assert a.timeline.bpm == pytest.approx(125.0)
    assert a.timeline.beat_origin == 3_500_000 and a.timeline.time_origin == 42
    assert a.endpoint == ("192.168.1.7", 51234)


@pytest.mark.parametrize("data", [
    pytest.param(b"", id="empty"),
    pytest.param(b"_asdp_v\x01\x01", id="short-header"),
    pytest.param(b"_asdp_v\x02" + bytes(12), id="another-version"),
    pytest.param(announce()[:-3], id="an-entry-runs-past-the-end"),
    pytest.param(b"/osc\x00\x00\x00\x00,f\x00\x00", id="foreign"),
])
def test_anything_but_a_whole_discovery_message_is_none(data):
    assert lf.parse_discovery(data) is None


def test_a_zero_tempo_is_no_timeline_and_unknown_entries_are_skipped():
    a = lf.parse_discovery(announce(bpm=None) + entry(b"stst", bytes(17))
                           + entry(b"tmln", struct.pack(">qqq", 0, 0, 0)))
    assert a.timeline is None and a.session == SESS


def test_a_ping_carries_the_host_time_and_a_pong_gives_it_back_with_the_ghost_time():
    p = lf.ping(123_456)
    assert p == lf.MEASURE + b"\x01" + b"__ht" + struct.pack(">Iq", 8, 123_456)
    assert lf.parse_pong(pong(p, 999)) == (SESS, 999, 123_456)
    assert lf.parse_pong(p) is None                   # a ping is no pong
    assert lf.parse_pong(pong(p, 999)[:-4]) is None


# ---------------------------------------------------------------- the follower

def test_the_offset_is_measured_from_pongs_and_the_beat_follows_the_timeline(follower):
    now, wire, f = follower
    f.hear(announce(bpm=120.0, beat=10.0, origin_us=0))
    assert f.poll() is None and f.words() == "Linking…"
    assert wire.sent[0][1] == ("127.0.0.1", 40000)    # the pings go to its endpoint
    measured(now, wire, f)
    assert f.offset_us == pytest.approx(OFFSET_US)
    bpm, beat = f.poll()
    assert bpm == pytest.approx(120.0)
    # ghost time is ours plus the offset; 120 BPM is two beats a second
    assert beat == pytest.approx(10.0 + 2 * (now.t + OFFSET_US / 1e6))
    assert f.linked and f.words() == "Linked · 1 Link peer"


def test_a_pong_on_the_wire_halves_its_round_trip(follower):
    now, wire, f = follower
    f.hear(announce())
    for _ in range(lf.SAMPLES):
        f.poll()
        data, _ = wire.sent.pop()
        # 4 ms out and 4 ms back: the peer stamps the middle
        f.hear(pong(data, round((now.t + 0.004) * 1e6 + OFFSET_US)), at=now.t + 0.008)
        now.t += 2 * lf.PING_GAP_S
    assert f.offset_us == pytest.approx(OFFSET_US, abs=1.0)


def test_a_pong_from_another_session_is_not_a_sample(follower):
    _now, wire, f = follower
    f.hear(announce())
    f.poll()
    data, _ = wire.sent.pop()
    f.hear(pong(data, 5, session=b"other..."))
    assert f._measuring is not None and f._measuring.samples == []


def test_a_peer_is_gone_after_its_ttl_or_at_its_byebye(follower):
    now, wire, f = follower
    f.hear(announce(ttl=5))
    measured(now, wire, f)
    now.t += 6.0
    assert f.poll() is None and not f.peers
    f.hear(announce())
    assert f.poll() is not None                  # back, the offset still good
    f.hear(announce(kind=lf.BYEBYE, bpm=None, session=None, endpoint=None))
    assert f.poll() is None and not f.peers


def test_it_measures_again_when_due_and_when_the_session_changes(follower):
    now, wire, f = follower
    f.hear(announce())
    measured(now, wire, f)
    f.poll()
    assert not wire.sent                              # measured: no pings
    now.t += lf.REMEASURE_S + 0.1
    f.hear(announce())
    f.poll()
    assert wire.sent                                  # due again
    wire.sent.clear()
    f.hear(announce(session=b"session2"))
    f.poll()
    assert lf.parse_pong(pong(wire.sent[-1][0], 0, b"session2"))[0] == b"session2"
    assert f._measuring.session == b"session2"


def test_a_ping_with_no_answer_is_sent_again_after_the_timeout(follower):
    now, wire, f = follower
    f.hear(announce(ttl=60))
    f.poll()
    wire.sent.clear()
    now.t += lf.PING_TIMEOUT_S + 0.01
    f.poll()
    assert len(wire.sent) == 1 and f._measuring.samples == []


def test_the_words_say_whether_rekordbox_runs_and_its_link_is_on(follower):
    _now, _wire, f = follower

    class Watch:
        running = None

        def stop(self):
            pass

    f.watch = Watch()
    assert f.words() == "Listening for Link…"
    f.watch.running = False
    assert f.words() == "Rekordbox isn't running"
    f.watch.running = True
    assert f.words() == "Turn on LINK in Rekordbox"


def test_a_follower_that_cannot_open_its_socket_says_so():
    f = lf.Follower(sockets=(None, None))
    f.error = "Address already in use"
    assert f.words() == "Link failed: Address already in use"
    assert f.poll() is None


# ---------------------------------------------------------------- over the wire

class Peer:
    """A Link peer on this computer as far as a follower can tell: its alive
    messages on Link's multicast group by the loopback, and a ping responder
    that answers with its ghost time."""

    def __init__(self, bpm=124.0):
        self.ucast = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.ucast.bind(("127.0.0.1", 0))
        self.ucast.settimeout(0.05)
        self.endpoint = self.ucast.getsockname()
        self.bpm = bpm
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._answer, daemon=True)
        self.thread.start()
        self.mcast = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.mcast.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF,
                              socket.inet_aton("127.0.0.1"))
        self.mcast.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_LOOP, 1)

    def ghost_us(self) -> int:
        return round(time.perf_counter() * 1e6 + OFFSET_US)

    def say_alive(self) -> None:
        self.mcast.sendto(announce(bpm=self.bpm, endpoint=self.endpoint), (lf.GROUP, lf.PORT))

    def _answer(self):
        while not self.stop.is_set():
            try:
                data, frm = self.ucast.recvfrom(512)
            except (TimeoutError, OSError):
                continue
            if data.startswith(lf.MEASURE) and data[len(lf.MEASURE)] == lf.PING:
                self.ucast.sendto(pong(data, self.ghost_us()), frm)

    def close(self):
        self.stop.set()
        self.thread.join(1.0)
        self.ucast.close()
        self.mcast.close()


POLL_S = 0.05
TOLERANCE_S = 0.01      # well inside the ~25 ms a pong stamped at the poll would cost


@pytest.mark.live
def test_a_follower_on_this_computer_hears_a_peer_by_multicast_and_locks_to_it():
    try:
        f = lf.Follower(watch=None)
    except OSError as e:                              # pragma: no cover - a host without it
        pytest.skip(f"no multicast here: {e}")
    if f.mcast is None:
        pytest.skip(f"no multicast here: {f.error}")
    peer = Peer(bpm=124.0)
    try:
        got = None
        deadline = time.perf_counter() + 3.0
        while got is None and time.perf_counter() < deadline:
            peer.say_alive()
            # polled as seldom as this, a pong stamped when the poll reads it
            # would put the beat some 25 ms out
            time.sleep(POLL_S)
            got = f.poll()
        assert got is not None, f.words()
        before = time.perf_counter()
        bpm, beat = f.poll()
        after = time.perf_counter()
        assert bpm == pytest.approx(124.0, abs=1e-3)
        expect = ((before + after) / 2 + OFFSET_US / 1e6) * 124.0 / 60.0
        assert beat == pytest.approx(expect, abs=TOLERANCE_S * 124.0 / 60.0)
        assert f.words() == "Linked · 1 Link peer"
    finally:
        peer.close()
        f.close()


# ---------------------------------------------------------------- the clock, locked

class Session:
    """A session's tempo and beat, as `Follower.poll` answers them."""

    def __init__(self, bpm=128.0, beat_at_0=0.3):
        self.bpm, self.beat_at_0 = bpm, beat_at_0
        self.on = True

    def poll(self, t):
        return (self.bpm, self.beat_at_0 + t * self.bpm / 60.0) if self.on else None


def frac(x):
    return x % 1.0


def test_a_linked_clock_takes_the_tempo_and_the_beats_phase_and_keeps_its_bar():
    c = Clock(bpm=120.0, now=lambda: 0.0)
    c.trigger(0.0)                                    # bar 1 here: beat(0) == 0
    s = Session(bpm=128.0, beat_at_0=0.3)
    c.link = s
    c.tick(10.0)
    assert c.bpm == 128.0
    assert frac(c.beat()) == pytest.approx(frac(s.poll(10.0)[1]))
    # beat 20 (the clock's) moved the shorter way onto the session's phase,
    # 0.633: 19.633, not the session's count, 21.633
    assert c.beat() == pytest.approx(19.0 + frac(0.3 + 128 * 10 / 60))
    epoch = c.epoch
    c.tick(30.0)
    assert frac(c.beat()) == pytest.approx(frac(s.poll(30.0)[1]))
    assert c.epoch == epoch                           # following is no trigger


def test_one_pressed_while_linked_lands_on_the_sessions_nearest_beat():
    c = Clock(bpm=120.0, now=lambda: 0.0)
    s = Session(bpm=120.0, beat_at_0=0.0)
    c.link = s
    c.tick(5.0)
    c.trigger(5.2)                                    # 0.4 of a beat late
    c.tick(5.2)
    # bar 1 is the session's beat at 5.0, the nearest to the press
    assert c.beat(5.2) == pytest.approx(0.4)
    assert c.beat(5.0) == pytest.approx(0.0) and c.bar(6.0) == pytest.approx(2.0)


def test_a_nudge_shifts_the_grid_against_the_sessions_beat():
    c = Clock(bpm=120.0, now=lambda: 0.0)
    c.link = Session(bpm=120.0, beat_at_0=0.0)
    c.nudge = 0.1
    c.tick(3.0)
    assert frac(c.beat()) == pytest.approx(0.1)


def test_a_tap_holds_a_frame_and_a_silent_session_leaves_the_clock_running_free():
    c = Clock(bpm=120.0, now=lambda: 0.0)
    s = Session(bpm=128.0)
    c.link = s
    c.tick(1.0)
    c.set_bpm(90.0)
    c.tick(1.01)
    assert c.bpm == 128.0
    s.on = False
    c.tick(2.0)
    b = c.beat()
    c.tick(3.0)
    assert c.bpm == 128.0 and c.beat() == pytest.approx(b + 128 / 60)


def test_a_tempo_past_the_clocks_range_is_clamped_and_its_phase_not_followed():
    c = Clock(bpm=120.0, now=lambda: 0.0)
    c.trigger(0.0)
    c.link = Session(bpm=400.0, beat_at_0=0.3)
    c.tick(1.0)
    assert c.bpm == 300.0 and c.beat() == pytest.approx(2.0 * 300 / 120 * 0 + 2.0)


def test_connect_and_disconnect_put_a_session_on_the_clock_and_close_it():
    c = Clock(now=lambda: 0.0)
    f = linkheard.connect(c, sources.Hub())
    assert c.link is f
    closed = []
    f.close = lambda: closed.append(True)
    linkheard.disconnect(c)
    assert c.link is None and closed == [True]
    linkheard.disconnect(c)                           # unlinked: nothing to do


# ---------------------------------------------------------------- by way of its program

class Made:
    """A follower in a session at 124 whose beat 0 was `zero`."""

    def __init__(self, zero: float = 0.0):
        self.zero, self.bpm, self.here, self.closed = zero, 124.0, True, 0

    def poll(self):
        return (self.bpm, (time.perf_counter() - self.zero) * self.bpm / 60) if self.here else None

    def words(self):
        return "Linked" if self.here else "Listening"

    def close(self):
        self.closed += 1


class OneLink(sources.Hub):
    def __init__(self, source_link):
        super().__init__()
        self.links[source_link.name] = source_link


def test_nothing_is_listened_to_until_a_clock_is_linked_and_a_session_gone_is_none():
    made: list[Made] = []

    def make():
        made.append(Made(time.perf_counter()))
        return made[-1]
    hub = OneLink(LocalLink("link:0", lambda wire: linksource.LinkSource(wire, make)))
    c = Clock(now=lambda: 0.0)
    hub.links["link:0"].take()
    assert not made
    s = linkheard.connect(c, hub)
    s.poll(0.0)
    bpm, beat = s.poll(0.0)
    assert bpm == 124.0 and s.linked and s.words() == "Linked"
    assert beat == pytest.approx(made[0].poll()[1], abs=0.01)
    made[0].here = False
    assert s.poll(0.0) is None and not s.linked and s.words() == "Listening"
    linkheard.disconnect(c)
    assert made[0].closed == 1


def test_a_program_that_stops_saying_is_a_session_no_longer_heard():
    t = [0]
    hub = OneLink(LocalLink("link:0", lambda wire: linksource.LinkSource(wire, lambda: Made(time.perf_counter()))))
    s = linkheard.Session(hub, clock=lambda: t[0])
    s.poll(0.0)
    s.poll(0.0)
    at = s._at[2]
    t[0] = at + 500_000
    s._take = lambda: None
    assert s.poll(0.0)[1] == pytest.approx(s._at[1] + 0.5 * 124 / 60)
    t[0] = at + linkheard.STALE_US + 1
    assert s.poll(0.0) is None


def test_the_beat_is_the_sessions_by_way_of_the_real_program(tmp_path):
    e = Engine(tmp_path, patch=None, hub=sources.Hub()).start(hz=60)
    tests = Path(__file__).parents[1]
    p = subprocess.Popen([sys.executable, "-c", "from support import hardware; hardware.link()", "--dir", str(e.dir),
                          "--supervised"], stdin=subprocess.PIPE,
                         env={**os.environ, "PYTHONPATH": f"{tests}{os.pathsep}{tests.parent}"})
    s = linkheard.Session(e.devices.ctx.sources)
    try:
        assert until(lambda: s.poll(0.0) is not None, 20)
        off = []
        for _ in range(40):
            time.sleep(0.013)
            got = s.poll(0.0)
            off.append(got[1] - time.perf_counter() * 2)          # (hardware.link's: 120, its beat 0 at the clock's)
        assert max(map(abs, off)) < 0.02, "within 10 ms of the session's own"
        p.stdin.close()
        assert p.wait(10) == 0
        assert until(lambda: s.poll(0.0) is None and not s.linked, 5)
    finally:
        p.kill()
        p.wait()
        e.close()
