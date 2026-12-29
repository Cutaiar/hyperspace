"""What an LFO outputs: shapes, depth, rate, divisions, phase and sync
switching."""

import pytest

from hyperspace.lfo import DIVISIONS, RANDOM, REST, SHAPES, SYNCS, LFOs, wave

from ._1 import DT, clock_at, run


@pytest.mark.parametrize("shape", range(4))
def test_every_shape_swings_the_whole_range(shape):
    xs = [k / 400 for k in range(400)]
    ys = [wave(shape, x) for x in xs]
    assert min(ys) == pytest.approx(-1.0, abs=0.02) and max(ys) == pytest.approx(1.0, abs=0.02)
    assert all(-1.0 <= y <= 1.0 for y in ys)


def test_the_output_rests_at_half_and_swings_with_depth():
    lfos, c = LFOs(), clock_at()
    lf = lfos[0]
    lf.depth = 0.0
    assert all(lfos.step(DT, k * DT, c)[0] == REST for k in range(1, 121))
    lf.depth = 1.0
    lf.rate = 1.0
    us = [lfos.step(DT, k * DT, c)[0] for k in range(1, 61)]
    assert min(us) == pytest.approx(0.0, abs=0.01) and max(us) == pytest.approx(1.0, abs=0.01)
    lf.depth = 0.5
    us = [lfos.step(DT, k * DT, c)[0] for k in range(61, 121)]
    assert min(us) == pytest.approx(0.25, abs=0.01) and max(us) == pytest.approx(0.75, abs=0.01)


def test_hz_mode_integrates_rate_times_dt():
    lfos, c = LFOs(), clock_at()
    lf = lfos[0]
    lf.depth = 1.0                              # the full swing (an LFO's depth defaults to 0.5)
    lf.shape, lf.rate = SHAPES.index("saw"), 2.0
    lfos.step(0.125, 0.125, c)                  # a quarter cycle in: saw at -0.5
    assert lf.x == pytest.approx(0.25) and lf.out == pytest.approx(REST - 0.25)
    c.set_bpm(300.0)                            # the clock means nothing to it
    lfos.step(0.125, 0.25, c)
    assert lf.x == pytest.approx(0.5)


def test_random_holds_one_value_per_cycle():
    lfos, c = LFOs(seed=7), clock_at()
    lf = lfos[0]
    lf.shape, lf.rate = RANDOM, 1.0
    # in Hz the phase integrates rate * dt, so cycles are counted in steps
    first = [lfos.step(DT, k * DT, c)[0] for k in range(1, 58)]   # steps 1-57: cycle 0
    assert len(set(first)) == 1 and 0.0 <= first[0] <= 1.0
    for k in range(58, 62):                                     # across the boundary
        lfos.step(DT, k * DT, c)
    second = [lfos.step(DT, k * DT, c)[0] for k in range(62, 118)]  # steps 62-117: cycle 1
    assert len(set(second)) == 1 and second[0] != first[0]


def test_a_division_reads_the_clocks_beat_times_its_ratio():
    lfos, c = LFOs(), clock_at(120.0)
    for i, name in enumerate(("1 bar", "1/4", "1/16", "4 bars")):
        lfos[i].sync = SYNCS.index(name)
        lfos[i].shape = SHAPES.index("saw")
    lfos.step(DT, 0.0, c)
    assert all(lf.x == 0.0 for lf in lfos.lfos)
    lfos.step(DT, 1.0, c)                      # two beats at 120: half a bar
    assert lfos[0].x == pytest.approx(0.5)
    assert lfos[1].x == pytest.approx(0.0)      # a quarter: whole cycles
    assert lfos[2].x == pytest.approx(0.0)
    assert lfos[3].x == pytest.approx(2 / 16)   # 2 of 16 beats
    lfos.step(DT, 2.0, c)                      # a bar: the bar wave is back at 0
    assert lfos[0].x == pytest.approx(0.0)
    assert DIVISIONS["1/4"] == 1.0              # a quarter is a cycle a beat


def test_the_phase_knob_rides_on_top_in_both_modes():
    lfos, c = LFOs(), clock_at()
    lfos[0].sync, lfos[0].phase = SYNCS.index("1 bar"), 0.25
    lfos[1].phase = 0.25
    lfos.trigger(c, 0.0)
    lfos.step(DT, 0.0, c)
    assert lfos[0].x == pytest.approx(0.25)
    lfos.reset(1, c, 0.0)
    lfos.step(0.0, 0.0, c)
    assert lfos[1].x == pytest.approx(0.25)


def test_switching_sync_continues_into_hz_and_lands_on_the_clock_into_a_division():
    """Leaving a division for Hz continues from the wave's position (no
    stale accumulator); choosing a division lands on the clock's beat,
    whether a knob or a loadable patch set it."""
    lfos, c = LFOs(), clock_at(120.0)
    lf = lfos[0]
    lf.shape, lf.rate, lf.phase = SHAPES.index("saw"), 0.9, 0.2
    run(lfos, c, 0.0, 1.3)                       # Hz: mid-cycle somewhere
    assert 0.05 < lf.x < 0.95
    lf.sync = SYNCS.index("1 bar")               # to a division: on the bar, not carried
    t = 1.3 + DT
    lfos.step(DT, t, c)
    assert lf.x == pytest.approx((c.beat(t) / 4 + 0.2) % 1.0, abs=1e-9)
    run(lfos, c, t, 2.9)
    x = lf.x
    lf.sync = 0                                  # back to Hz: continuous, at the rate
    lfos.step(DT, 2.9 + DT, c)
    assert lf.x == pytest.approx((x + DT * 0.9) % 1.0, abs=1e-9)
    assert lf.x != pytest.approx(0.2 + DT * 0.9, abs=0.05)   # not the stale accumulator
    # a random LFO keeps its held value across the switch to Hz
    rnd = lfos[1]
    rnd.shape, rnd.rate, rnd.sync = RANDOM, 0.2, SYNCS.index("4 bars")
    run(lfos, c, 2.9 + DT, 3.5)
    held = rnd.hold
    rnd.sync = 0
    lfos.step(DT, 3.5 + DT, c)
    assert rnd.hold == held


def test_a_division_chosen_after_a_reset_drops_the_reset_offset():
    lfos, c = LFOs(), clock_at(120.0)
    lf = lfos[0]
    lf.sync, lf.shape = SYNCS.index("1/4"), SHAPES.index("saw")
    run(lfos, c, 0.0, 1.65)                      # beat ~ 3.3
    lfos.reset(0, c, 1.65)                       # an offset for the quarter
    lfos.step(0.0, 1.65, c)
    lf.sync = SYNCS.index("1 bar")               # the offset must not follow
    t = 1.65 + DT
    lfos.step(DT, t, c)
    assert lf.x == pytest.approx((c.beat(t) / 4) % 1.0, abs=1e-9)


def test_a_reset_and_a_switch_to_hz_in_one_frame_reads_phase_zero():
    lfos, c = LFOs(), clock_at(120.0)
    lf = lfos[0]
    lf.sync, lf.shape = SYNCS.index("1 bar"), SHAPES.index("saw")
    run(lfos, c, 0.0, 1.3)
    lfos.reset(0, c, 1.3 + DT)                   # a key, before the step...
    lf.sync = 0                                  # ...and the sync knob, same frame
    lfos.step(DT, 1.3 + DT, c)
    assert lf.x == 0.0
