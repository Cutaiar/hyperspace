"""Following CDJs (prolink.py): beat and on-air packets as Pioneer gear sends
them, the player chosen without asking the network, the port held only while
allowed, and a clock that takes a player's bar."""

from __future__ import annotations

import socket
import time

import pytest

from hyperspace import prolink as pl
from hyperspace.tempo import METERS, Clock, Either


def header(kind: int, device: int, name: str = "CDJ-3000", subtype: int = 0) -> bytearray:
    """The shared start: magic, kind, the name in twenty bytes, 01, subtype, device."""
    p = bytearray(pl.MAGIC) + bytes([kind])
    p += name.encode().ljust(20, b"\x00")
    p += bytes([1, subtype, device])
    return p


def beat_packet(device=2, bpm=128.0, pitch=0.0, in_bar=1, name="CDJ-3000") -> bytes:
    """A beat as a player sends it: the track's BPM × 100 and the pitch apart."""
    p = header(pl.BEAT, device, name)
    p += (0x3c).to_bytes(2, "big")                    # the bytes after this length
    p += bytes(0x54 - len(p))                         # the upcoming beats' times, unused here
    p += round(pl.NO_PITCH * (1 + pitch / 100)).to_bytes(4, "big")
    p += bytes(2)
    p += round(bpm * 100).to_bytes(2, "big")
    p += bytes([in_bar, 0, 0, device])
    assert len(p) == pl.BEAT_LEN
    return bytes(p)


def on_air_packet(on, six=False) -> bytes:
    p = header(pl.ON_AIR, 33, "DJM-V10", 3 if six else 0)
    p += (0x11 if six else 0x09).to_bytes(2, "big")
    p += bytes(1 if c in on else 0 for c in range(1, 5)) + bytes(5)
    if six:
        p += bytes(1 if c in on else 0 for c in (5, 6)) + bytes(6)
    assert len(p) == (pl.ON_AIR_SIX_LEN if six else pl.ON_AIR_LEN)
    return bytes(p)


class Time:
    def __init__(self, t=50.0):
        self.t = t

    def __call__(self):
        return self.t


class Quiet:
    closed = False

    def recv(self, n):
        raise BlockingIOError

    def close(self):
        self.closed = True


@pytest.fixture
def heard():
    now = Time()
    return now, pl.Listener(now, sock=Quiet(), threaded=False)


# ---------------------------------------------------------------- the packets

def test_a_beat_reads_as_its_player_its_tempo_with_the_pitch_and_its_place_in_the_bar():
    b = pl.parse_beat(beat_packet(device=3, bpm=125.0, pitch=4.0, in_bar=3))
    assert (b.device, b.name, b.in_bar, b.from_player) == (3, "CDJ-3000", 3, True)
    assert b.bpm == pytest.approx(130.0, abs=0.01)
    assert not pl.parse_beat(beat_packet(device=33)).from_player


@pytest.mark.parametrize("data", [
    pytest.param(b"", id="empty"),
    pytest.param(beat_packet()[:-1], id="short"),
    pytest.param(b"QsptXWmJOL" + beat_packet()[10:], id="no-magic"),
    pytest.param(on_air_packet({1}), id="another-kind"),
])
def test_anything_but_a_whole_beat_is_no_beat(data):
    assert pl.parse_beat(data) is None


def test_on_air_reads_four_channels_and_the_v10s_six():
    assert pl.parse_on_air(on_air_packet({1, 3})) == {1, 3}
    assert pl.parse_on_air(on_air_packet({2, 5, 6}, six=True)) == {2, 5, 6}
    assert pl.parse_on_air(beat_packet()) is None


# ---------------------------------------------------------------- which player

def test_a_playing_player_gives_its_tempo_and_its_beat_from_bar_one(heard):
    now, li = heard
    li.hear(beat_packet(device=2, bpm=120.0, in_bar=3))
    now.t += 0.25                                     # half a beat at 120
    bpm, beat, bar = li.poll(now.t)
    assert (bpm, bar) == (120.0, 4) and beat == pytest.approx(2.5)
    assert li.words() == "Following player 2" and li.linked


def test_a_mixers_beats_and_a_beat_out_of_the_bar_are_not_followed(heard):
    now, li = heard
    li.hear(beat_packet(device=33))
    li.hear(beat_packet(device=2, in_bar=0))
    assert li.poll(now.t) is None and li.words() == ""


def test_a_player_stops_counting_once_its_next_beat_is_late(heard):
    now, li = heard
    li.hear(beat_packet(device=1, bpm=120.0))
    now.t += pl.LATE_BEATS * 0.5 + 0.01
    assert li.poll(now.t) is None and li.words() == "CDJs found · none playing"


def test_of_two_playing_the_one_on_air_is_followed_and_kept_while_it_plays(heard):
    now, li = heard
    li.hear(on_air_packet({2}))
    li.hear(beat_packet(device=2, bpm=124.0))
    li.hear(beat_packet(device=1, bpm=124.0))
    li.poll(now.t)
    assert li.following == 2 and li.words() == "Following player 2 · on air"
    li.hear(on_air_packet({1}))                       # the mix moves to deck 1
    li.hear(beat_packet(device=2, bpm=124.0, in_bar=2))
    li.poll(now.t)
    assert li.following == 2                          # no jump while 2 still plays
    now.t += 0.3
    li.hear(beat_packet(device=1, bpm=124.0, in_bar=2))
    now.t += 0.5                                      # 2 has stopped beating
    li.poll(now.t)
    assert li.following == 1


def test_with_no_mixer_the_player_that_beat_last_is_followed(heard):
    now, li = heard
    li.hear(beat_packet(device=1, bpm=124.0), at=now.t - 0.1)
    li.hear(beat_packet(device=3, bpm=124.0))
    li.poll(now.t)
    assert li.following == 3


def test_the_port_is_let_go_while_not_allowed_and_opened_again_after():
    now, opened = Time(), []
    allow = [False]

    def opener():
        opened.append(Quiet())
        return opened[-1]

    li = pl.Listener(now, allowed=lambda: allow[0], opener=opener, threaded=False)
    li.poll(now.t)
    assert li.sock is None and li.held_back and not opened
    allow[0] = True
    li.poll(now.t)
    assert li.sock is opened[0] and not li.held_back
    allow[0] = False
    li.poll(now.t)
    assert li.sock is None and opened[0].closed


def test_a_port_that_will_not_open_is_tried_again_later():
    now, tries = Time(), []

    def opener():
        tries.append(now.t)
        raise OSError("Address already in use")

    li = pl.Listener(now, opener=opener, threaded=False)
    li.poll(now.t)
    li.poll(now.t + 0.1)
    assert len(tries) == 1 and li.error == "Address already in use"
    now.t += pl.OPEN_EVERY_S
    li.poll(now.t)
    assert len(tries) == 2


@pytest.mark.live
def test_a_listener_on_the_port_hears_a_players_beats_as_they_land():
    li = pl.Listener()
    tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        deadline = time.perf_counter() + 3.0
        while li.sock is None and time.perf_counter() < deadline:
            time.sleep(0.01)
        if li.sock is None:
            pytest.skip(f"port {pl.PORT} not free here: {li.error}")
        sent = time.perf_counter()
        tx.sendto(beat_packet(device=4, bpm=126.0, in_bar=1), ("127.0.0.1", pl.PORT))
        got = None
        while got is None and time.perf_counter() < deadline:
            time.sleep(0.02)
            got = li.poll(time.perf_counter())
        assert got is not None
        bpm, beat, _bar = got
        # stamped as it landed, not when the frame read it
        assert li.heard[4].at - sent < 0.005
        assert bpm == pytest.approx(126.0)
        assert beat == pytest.approx((time.perf_counter() - sent) * 126 / 60, abs=0.02)
    finally:
        tx.close()
        li.close()


# ---------------------------------------------------------------- the clock, on a player's bar

class Player:
    def __init__(self, bpm=120.0, beat_at_0=0.0, bar=4):
        self.bpm, self.beat_at_0, self.bar = bpm, beat_at_0, bar

    def poll(self, t):
        return self.bpm, self.beat_at_0 + t * self.bpm / 60.0, self.bar

    def close(self):
        pass


def test_in_four_four_a_players_bar_one_is_the_clocks():
    c = Clock(bpm=120.0, now=lambda: 0.0)
    c.trigger(0.0)
    c.link = Player(bpm=120.0, beat_at_0=1.25)        # the player is 1¼ beats into its bar
    c.tick(10.0)
    assert c.bar() == pytest.approx((1.25 + 20.0) % 4)
    c.trigger(10.0)                                   # one is overruled at the next frame
    c.tick(10.0)
    assert c.bar() == pytest.approx(1.25)


@pytest.mark.parametrize("meter", ["3/4", "6/8", "7/8"])
def test_in_another_meter_only_the_players_phase_is_taken(meter):
    c = Clock(bpm=120.0, now=lambda: 0.0)
    c.set_meter(METERS.index(meter))
    c.trigger(0.0)
    c.link = Player(bpm=120.0, beat_at_0=2.25)
    c.tick(10.0)
    assert c.beat() == pytest.approx(20.25)           # the clock's beat 20, at the player's phase


def test_either_follows_the_first_source_that_answers_and_closes_them_all():
    class Silent:
        closed = False

        def poll(self, t):
            return None

        def close(self):
            self.closed = True

    cdjs, session = Silent(), Player(bar=1)
    e = Either(cdjs, session)
    assert e.poll(1.0)[2] == 1 and e.answered is session and e.linked
    cdjs.poll = lambda t: (128.0, 0.0, 4)
    assert e.poll(1.0)[2] == 4 and e.answered is cdjs
    session.close = lambda: setattr(session, "closed", True)
    e.close()
    assert cdjs.closed and session.closed
