"""The clock locked to what it follows (tempo.Clock.follow): it takes the tempo and the beat and keeps
its bar."""

from __future__ import annotations

import pytest

from hyperspace.tempo import Clock


class Session:
    """A tempo and a beat, as `tempo.Followed.poll` answers them."""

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
