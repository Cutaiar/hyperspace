"""The step grid read off the clock: timing, swing, length, mute, gates, stalls and nudges."""

import itertools
import random

import pytest

from hyperspace.sequencer import SPANS, STEPS, Sequencer
from hyperspace.tempo import METERS, Clock

from ._3 import STEP_S, at_60fps, frames, rig


@pytest.mark.parametrize("span, spb", [("1/2 bar", 4.0), ("1 bar", 2.0),
                                        ("2 bars", 1.0), ("4 bars", 0.5)])
def test_steps_per_beat_for_every_span(span, spb):
    seq = Sequencer()
    seq.span = SPANS.index(span)
    assert seq.steps_per_beat() == spb


@pytest.mark.parametrize("meter, span, spb, columns", [
    ("4/4", "1 bar", 2.0, 8), ("4/4", "1/2 bar", 4.0, 8), ("4/4", "4 bars", 0.5, 8),
    ("3/4", "1 bar", 2.0, 6), ("3/4", "1/2 bar", 4.0, 6), ("2/4", "1 bar", 2.0, 4),
    ("5/4", "1 bar", 2.0, 10), ("5/4", "2 bars", 1.0, 10),
    ("6/8", "1 bar", 1.0, 6), ("7/8", "1 bar", 1.0, 7), ("7/8", "1/2 bar", 2.0, 7),
    ("9/8", "1 bar", 1.0, 9), ("12/8", "1 bar", 1.0, 12), ("12/8", "4 bars", 0.25, 12),
])
def test_a_step_keeps_its_note_value_and_the_span_holds_the_meters_steps(meter, span, spb,
                                                                         columns):
    clock = Clock()
    clock.set_meter(METERS.index(meter))
    seq = Sequencer()
    seq.span = SPANS.index(span)
    assert seq.steps_per_beat(clock) == pytest.approx(spb)
    assert seq.columns(clock) == columns <= STEPS
    assert seq.pattern(clock) == columns            # a new sequencer plays the whole span
    seq.length = 5
    assert seq.pattern(clock) == min(5, columns)


def test_every_meter_and_span_fits_the_grid_in_whole_steps():
    for meter in METERS:
        clock = Clock()
        clock.set_meter(METERS.index(meter))
        for span in SPANS:
            seq = Sequencer()
            seq.span = SPANS.index(span)
            cells = seq.columns(clock)
            exact = ({"1/2 bar": 0.5, "1 bar": 1, "2 bars": 2, "4 bars": 4}[span]
                     * clock.beats_per_bar * seq.steps_per_beat(clock))
            assert cells == exact <= STEPS, (meter, span)


def test_a_bar_of_7_8_plays_seven_steps_and_wraps_on_the_downbeat():
    clock = Clock(bpm=120.0, now=lambda: 0.0)
    clock.set_meter(METERS.index("7/8"))
    clock.trigger(0.0)
    seq = Sequencer()
    seq.run = True
    seq.lanes[0].steps[0] = 1.0
    seq.lanes[0].steps[6] = 1.0
    fired: list[tuple[int, float]] = []
    t = 0.0
    while t < 7.0:                                # two bars of 7/8 at 120: 3.5 s each
        seq.step(t, clock, lambda li, env, at, v: fired.append((li, round(at, 6))))
        t += 1 / 60
    assert [at for _, at in fired] == [0.0, 3.0, 3.5, 6.5]   # steps 1 and 7, each bar


def _sixty_fps():
    return at_60fps(0.0, 4.0)


def _irregular_dt():
    rng, t, ts = random.Random(3), 0.0, []
    while t < 5.0:
        ts.append(t)
        t += rng.uniform(0.001, 0.1)
    return ts


@pytest.mark.parametrize("make_times", [_sixty_fps, _irregular_dt], ids=["60fps", "irregular"])
def test_every_step_fires_exactly_once_at_its_exact_time_whatever_the_frame_rate(make_times):
    clock, seq, log = rig()
    ts = make_times()
    frames(seq, clock, log, ts)
    n = seq.k_last + 1
    assert n == int(ts[-1] / STEP_S) + 1
    assert len(log.calls) == n
    assert log.times() == pytest.approx([k * STEP_S for k in range(n)], abs=1e-12)
    assert log.indexes() == [k % 8 for k in range(n)]
    assert all(c[1] == 1 for c in log.calls)          # lane 1 fires envelope 1
    # a step is never stamped later than the frame that fired it
    assert all(c[2] <= ts[-1] for c in log.calls)


@pytest.mark.parametrize("length", [8, 2, 1])
def test_a_slow_frame_fires_every_crossed_step_in_order(length):
    clock, seq, log = rig()
    seq.length = length
    frames(seq, clock, log, [0.0, 1.1])
    assert log.indexes() == [k % length for k in range(5)]
    assert log.times() == pytest.approx([0.0, 0.25, 0.5, 0.75, 1.0])


def test_a_bpm_change_mid_step_neither_skips_nor_doubles():
    clock, seq, log = rig()
    ts = at_60fps(0.0, 1.1)
    frames(seq, clock, log, ts)
    clock.set_bpm(150.0, 1.1)                          # between steps 4 and 5
    frames(seq, clock, log, [1.1 + i / 60 for i in range(1, 90)])
    idx = log.indexes()
    assert idx == [k % 8 for k in range(len(idx))]     # consecutive, none twice
    times = log.times()
    assert times[:5] == pytest.approx([0.0, 0.25, 0.5, 0.75, 1.0])
    # step 5 is at beat 2.5: the 0.3 beat left at 1.1 s takes 0.12 s at 150
    assert times[5] == pytest.approx(1.22)
    assert [b - a for a, b in itertools.pairwise(times[5:])] == pytest.approx(
        [0.2] * (len(times) - 6))


def test_swing_fires_odd_steps_late():
    clock, seq, log = rig()
    seq.swing = 0.25
    frames(seq, clock, log, at_60fps(0.0, 2.05))
    late = 0.25 * STEP_S
    assert log.times() == pytest.approx(
        [k * STEP_S + (late if k % 2 else 0.0) for k in range(9)])


def test_swing_leaves_every_downbeat_of_an_odd_bar_on_time():
    clock = Clock(bpm=120.0, now=lambda: 0.0)
    clock.set_meter(METERS.index("7/8"))
    clock.trigger(0.0)
    seq = Sequencer()
    seq.run, seq.swing = True, 0.5
    seq.lanes[0].steps[0] = 1.0
    fired: list[float] = []
    t = 0.0
    while t < 10.6:                               # three downbeats of 7/8 at 120
        seq.step(t, clock, lambda li, env, at, v: fired.append(round(at, 6)))
        t += 1 / 60
    assert fired == [0.0, 3.5, 7.0, 10.5]


def _meter_switch(first: str, then: str, at: float, until: float, length: int, on: int,
                  times=None) -> list[float]:
    """Fires of step `on` (from 0) of a `length`-step pattern at swing 0.5 and
    120 bpm, `first` switched to `then` after the call at `at`; the fires
    from the switch on."""
    clock = Clock(bpm=120.0, now=lambda: 0.0)
    clock.set_meter(METERS.index(first))
    clock.trigger(0.0)
    seq = Sequencer()
    seq.run, seq.swing, seq.length = True, 0.5, length
    seq.lanes[0].steps[on] = 1.0
    fired: list[float] = []
    for t in times or [k / 60 for k in range(int(until * 60) + 1)]:
        seq.step(t, clock, lambda li, env, a, v: fired.append(round(a, 6)))
        if t == at or (times is None and clock.meter_words == first and t >= at):
            clock.set_meter(METERS.index(then))
            fired.clear()
    return fired


def test_a_meter_change_fires_no_boundary_that_has_already_passed():
    # 6/8 → 7/8 after 3.5 s: 7/8 puts step 7, a downbeat, at 3.5 s, already past
    assert _meter_switch("6/8", "7/8", 3.6, 7.2, STEPS, 0) == [7.0]


def test_a_meter_change_keeps_a_boundary_it_leaves_where_it_was():
    # 3/4 → 5/4: both cycles even, so step 1 stays at 0.375 s, between two calls
    assert _meter_switch("3/4", "5/4", 0.366, 0.4, 4, 1, times=[0.35, 0.366, 0.383]) == [0.375]


def test_a_meter_change_never_fires_a_step_twice():
    # 7/8 → 6/8: step 7 (cell 4) fired at 3.5 s; 6/8 swings it to 3.75 s
    assert _meter_switch("7/8", "6/8", 3.6, 6.0, 4, 3) == [5.75]


def test_a_length_under_eight_wraps():
    clock, seq, log = rig()
    seq.length = 3
    frames(seq, clock, log, at_60fps(0.0, 2.05))
    assert log.indexes() == [0, 1, 2] * 3
    assert seq.playhead == 8 % 3


def test_a_muted_lane_fires_nothing():
    clock, seq, log = rig()
    seq.lanes[1].steps = [1.0] * STEPS
    seq.lanes[1].env = 7
    frames(seq, clock, log, [0.0, 0.3])
    assert [c[:2] for c in log.calls] == [(0, 1), (1, 7), (0, 1), (1, 7)]
    seq.lanes[1].mute = True
    frames(seq, clock, log, [0.55])
    assert [c[0] for c in log.calls[4:]] == [0]
    assert seq.pulses[1] == 0.0


@pytest.mark.parametrize("length", [8, 1])
def test_a_stall_fires_only_the_current_step(length):
    clock, seq, log = rig(span="1/2 bar")             # 16ths: a step is 0.125 s
    seq.length = length
    frames(seq, clock, log, [0.0, 2.1])                # 16 steps crossed, > length
    assert log.indexes() == [0, 0]                     # step 0, then only step 16 (≡ 0)
    assert log.times()[1] == pytest.approx(2.0)
    frames(seq, clock, log, [2.13])                    # and on from there
    assert log.indexes()[-1] == 1 % length and log.times()[-1] == pytest.approx(2.125)


def test_a_backward_nudge_never_fires_a_step_twice():
    clock, seq, log = rig()
    frames(seq, clock, log, at_60fps(0.0, 1.05))       # steps 0–4
    clock.nudge = -0.3                                 # back 0.6 of a step
    frames(seq, clock, log, [1.05 + i / 60 for i in range(60)])
    idx = log.indexes()
    assert idx == [k % 8 for k in range(len(idx))]
    # step 4 not again; s is 7.5 by the last frame, so 5–7 after
    assert idx[5] == 5 and len(idx) == 8


def test_a_span_change_starts_at_the_next_boundary():
    clock, seq, log = rig()
    frames(seq, clock, log, at_60fps(0.0, 1.1))
    n = len(log.calls)
    seq.span = SPANS.index("1/2 bar")                  # s doubles: no catch-up burst
    frames(seq, clock, log, [1.1])
    assert len(log.calls) == n
    frames(seq, clock, log, [1.1 + i / 60 for i in range(1, 10)])
    assert log.times()[n] == pytest.approx(1.125)
