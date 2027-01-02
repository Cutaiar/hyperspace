"""Rekordbox as a source (rekordboxsource.py) and the clock's link to it (rekordboxlink.py)."""

from __future__ import annotations

import math
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from devices._12 import until
from support.wire import Engine

from hyperspace import rekordboxfollow, rekordboxlink, rekordboxsource, sources
from hyperspace.tempo import Clock
from tools.local_source import LocalLink


class Made:
    """A follower of a deck at 124 whose beat 0 was when this was made."""

    def __init__(self):
        self.zero, self.bpm, self.playing, self.beat, self.found, self.closed = time.perf_counter(), 124.0, True, True, True, 0

    def poll(self, _t=0.0):
        if not self.playing:
            return None
        return self.bpm, (time.perf_counter() - self.zero) * self.bpm / 60 if self.beat else None

    def words(self):
        return "Deck 1" if self.playing else "Play a deck" if self.found else "Rekordbox isn't running"

    def close(self):
        self.closed += 1


class Computers(sources.Hub):
    """A Rekordbox's source on each of `machines` ("" this one), and the followers each started."""

    def __init__(self, *machines: str):
        super().__init__()
        self.made: dict[str, list[Made]] = {m: [] for m in machines}
        for m in machines:
            def make(m=m):
                self.made[m].append(Made())
                return self.made[m][-1]
            link = LocalLink(sources.unit_name("rekordbox:0", m),
                             lambda wire, make=make: rekordboxsource.RekordboxSource(wire, make))
            link.machine = m
            self.links[link.name] = link


def heard(session: rekordboxlink.Session):
    session.poll(0.0)           # (asks it to read)
    return session.poll(0.0)


def test_nothing_is_read_until_a_clock_is_linked_and_a_deck_stopped_is_nothing_to_follow():
    hub = Computers("")
    c = Clock(now=lambda: 0.0)
    hub.links["rekordbox:0"].take()
    assert not hub.made[""]
    s = rekordboxlink.connect(c, hub)
    assert c.link is s and s.words() == "Reading Rekordbox…" and not s.linked
    bpm, beat = heard(s)
    follower = hub.made[""][0]
    assert bpm == 124.0 and s.linked and s.words() == "Deck 1"
    assert beat == pytest.approx(follower.poll()[1], abs=0.01)
    follower.playing = False
    assert s.poll(0.0) is None and not s.linked and s.words() == "Play a deck"
    rekordboxlink.disconnect(c)
    assert follower.closed == 1 and c.link is None
    rekordboxlink.disconnect(c)                       # unlinked: nothing to do


def test_a_deck_whose_beat_is_not_known_gives_the_tempo_alone():
    hub = Computers("")
    s = rekordboxlink.Session(hub)
    heard(s)
    hub.made[""][0].beat = False
    assert s.poll(0.0) == (124.0, None) and s.linked


@pytest.mark.parametrize("bpm, beat", [(0.0, None), (-3.0, 1.0), (math.inf, 1.0), (math.nan, 1.0), (124.0, math.nan)])
def test_a_reading_that_is_no_tempo_is_passed_over(bpm, beat):
    hub = Computers("")
    s = rekordboxlink.Session(hub)
    heard(s)
    follower = hub.made[""][0]
    follower.poll = lambda _t: (bpm, beat)
    got = s.poll(0.0)
    assert got[0] == 124.0 and math.isfinite(got[1])


def test_a_program_that_stops_saying_is_followed_no_longer():
    t = [0]
    hub = Computers("")
    s = rekordboxlink.Session(hub, clock=lambda: t[0])
    heard(s)
    h = s.heard["rekordbox:0"]
    bpm, beat, at = h.at
    h.take = lambda: None
    t[0] = at + 500_000
    assert s.poll(0.0) == (bpm, pytest.approx(beat + 0.5 * 124 / 60))
    t[0] = at + rekordboxlink.STALE_US + 1
    assert s.poll(0.0) is None and not s.linked


def test_rekordbox_on_another_computer_is_followed_and_the_one_followed_stays_so():
    hub = Computers("", "booth")
    s = rekordboxlink.Session(hub)
    heard(s)
    here, booth = hub.made[""][0], hub.made["booth"][0]
    here.playing = here.found = False
    booth.bpm = 90.0
    assert s.poll(0.0)[0] == 90.0 and s.words() == "Deck 1 (booth)"
    here.playing = here.found = True
    assert s.poll(0.0)[0] == 90.0, "it plays on"
    booth.playing = False
    assert s.poll(0.0)[0] == 124.0 and s.words() == "Deck 1"
    here.playing = here.found = False
    assert s.poll(0.0) is None and s.words() == "Play a deck (booth)", "the one that is running says why"


def test_away_from_a_mac_it_says_so(monkeypatch):
    monkeypatch.setattr(rekordboxfollow.sys, "platform", "linux")
    f = rekordboxfollow.Follower(start=False)
    f.step()
    assert f.words() == "Rekordbox is read on a Mac" and not f.found and f.poll(0.0) is None


def test_the_beat_is_the_decks_by_way_of_the_real_program(tmp_path):
    e = Engine(tmp_path, patch=None, hub=sources.Hub()).start(hz=60)
    tests = Path(__file__).parents[1]
    p = subprocess.Popen([sys.executable, "-c", "from support import hardware; hardware.rekordbox()", "--dir", str(e.dir),
                          "--supervised"], stdin=subprocess.PIPE,
                         env={**os.environ, "PYTHONPATH": f"{tests}{os.pathsep}{tests.parent}"})
    s = rekordboxlink.Session(e.devices.ctx.sources)
    try:
        assert until(lambda: s.poll(0.0) is not None, 20)
        off = []
        for _ in range(40):
            time.sleep(0.013)
            off.append(s.poll(0.0)[1] - time.perf_counter() * 2)     # (hardware.rekordbox's: 120, its beat 0 at the clock's)
        assert max(map(abs, off)) < 0.02, "within 10 ms of the deck's own"
        p.stdin.close()
        assert p.wait(10) == 0
        assert until(lambda: s.poll(0.0) is None and not s.linked, 5)
    finally:
        p.kill()
        p.wait()
        e.close()
