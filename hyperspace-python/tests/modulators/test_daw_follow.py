"""A clock following a DAW's transport (`tempo.Daw`): its tempo, meter and bar."""

from __future__ import annotations

import pytest

from hyperspace.sequencer import Sequencer
from hyperspace.tempo import Clock, Daw


class Time:
    def __init__(self) -> None:
        self.t = 100.0

    def __call__(self) -> float:
        return self.t


def said(**over):
    return {"bpm": 120.0, "ppq": 9.5, "bar": 8.0, "meter": [4, 4], "playing": True, "at": 100.0, **over}


def following(**over) -> tuple[Clock, Daw, Time]:
    now = Time()
    clock, daw = Clock(100.0, now=now), Daw(now=now)
    clock.daw = daw
    assert daw.hear(said(**over), "plugin")
    return clock, daw, now


def test_a_playing_daw_gives_the_tempo_and_the_place_in_the_bar():
    clock, _, now = following()
    for now.t in (100.0, 100.25, 101.5):
        clock.tick(now.t)
        assert clock.bpm == 120.0
        assert clock.bar() == pytest.approx((1.5 + (now.t - 100.0) * 2.0) % 4.0)


def test_a_reading_read_earlier_is_carried_forward():
    clock, _, _ = following(at=99.75)
    clock.tick(100.0)
    assert clock.bar() == pytest.approx(2.0)


def test_a_stopped_daw_gives_the_tempo_and_leaves_the_beat():
    clock, _, _ = following(playing=False)
    before = clock.beat(100.0)
    clock.tick(100.0)
    assert clock.bpm == 120.0
    assert clock.beat(100.0) == pytest.approx(before)


def test_the_meter_is_the_daws_and_its_beat_value_is_what_the_clock_counts():
    clock, _, _ = following(meter=[6, 8], ppq=9.0, bar=8.0)
    clock.tick(100.0)
    assert (clock.meter_words, clock.bpm) == ("6/8", 240.0)
    assert clock.bar() == pytest.approx(2.0)


def test_a_meter_the_clock_has_no_word_for_leaves_its_bar_alone():
    clock, _, _ = following(meter=[13, 16], ppq=9.5)
    clock.tick(100.0)
    assert clock.meter_words == "4/4"
    assert clock.beat(100.0) % 1.0 == pytest.approx(0.5)


def test_a_beat_value_past_the_clocks_range_is_followed_in_quarters():
    clock, _, _ = following(bpm=174.0, meter=[7, 8], ppq=9.0)
    clock.tick(100.0)
    assert (clock.meter_words, clock.bpm) == ("4/4", 174.0)
    assert clock.beat(100.0) % 1.0 == pytest.approx(0.0, abs=1e-9)


def test_a_trigger_mid_bar_fires_one_sequencer_step():
    clock, _, _ = following()
    seq = Sequencer()
    seq.run = True
    seq.lanes[0].steps = [1.0] * len(seq.lanes[0].steps)
    fired = []
    clock.tick(100.0)
    seq.step(100.0, clock, lambda *a: fired.append(a))
    fired.clear()
    clock.trigger(100.0)
    seq.step(100.0, clock, lambda *a: fired.append(a))
    assert len(fired) == 1


def test_a_trigger_just_before_the_daws_bar_stamps_no_hit_in_the_future():
    clock, _, _ = following(ppq=11.5)
    seq = Sequencer()
    seq.run = True
    seq.lanes[0].steps = [1.0] * len(seq.lanes[0].steps)
    fired = []
    clock.tick(100.0)
    seq.step(100.0, clock, lambda *a: fired.append(a))
    fired.clear()
    clock.trigger(100.0)
    seq.step(100.0, clock, lambda *a: fired.append(a))
    assert len(fired) == 1 and fired[0][2] == 100.0


@pytest.mark.parametrize("ppq, column", [(9.25, 2), (8.5 - 1e-9, 1)])
def test_a_seek_fires_the_step_it_lands_on_at_that_frame(ppq, column):
    clock, daw, now = following(ppq=10.75)
    seq = Sequencer()
    seq.run = True
    seq.lanes[0].steps = [(i + 1) / 16.0 for i in range(len(seq.lanes[0].steps))]
    fired = []
    clock.tick(now.t)
    seq.step(now.t, clock, lambda *a: fired.append(a))
    fired.clear()
    daw.hear(said(ppq=ppq), "plugin")
    clock.tick(now.t)
    seq.step(now.t, clock, lambda *a: fired.append(a))
    assert [(a[2], a[3]) for a in fired] == [(now.t, (column + 1) / 16.0)]


def test_a_loop_shorter_than_the_bar_plays_its_steps_every_pass():
    clock, daw, now = following(ppq=8.0)
    seq = Sequencer()
    seq.run = True
    seq.lanes[0].steps = [1.0] * len(seq.lanes[0].steps)
    fired = []
    for frame in range(150):                    # three passes of a one-beat loop
        now.t = 100.0 + frame * 0.01
        daw.hear(said(ppq=8.0 + (frame % 50) * 0.02, at=now.t), "plugin")
        clock.tick(now.t)
        seq.step(now.t, clock, lambda *a: fired.append(a))
    assert len(fired) == 6


def test_the_trigger_lands_on_the_daws_nearest_bar():
    clock, _, now = following()
    clock.tick(now.t)
    clock.trigger(now.t)
    assert clock.bar() == pytest.approx(1.5)
    assert clock.beat() == pytest.approx(1.5)


def test_a_link_is_followed_instead():
    class Link:
        def poll(self, t):
            return 90.0, 0.0

    clock, _, _ = following()
    clock.link = Link()
    clock.tick(100.0)
    assert clock.bpm == 90.0


def test_an_old_reading_or_a_gone_sender_lets_the_clock_run_free():
    _, daw, now = following()
    daw.drop("another")
    assert daw.poll(now.t) is not None
    now.t += Daw.STALE + 0.1
    assert daw.poll(now.t) is None
    now.t = 100.0
    daw.drop("plugin")
    assert daw.poll(now.t) is None


@pytest.mark.parametrize("bad", [None, [], {}, said(bpm=0), said(ppq=float("nan")), said(meter=[4]),
                                 said(ppq=1e308, bar=-1e308), said(bpm=1e308)])
def test_what_is_no_reading_is_refused(bad):
    assert not Daw().hear(bad)
