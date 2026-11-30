"""The global trigger and the per-LFO resets: landing on phase 0 at the
right step."""

import pytest

from hyperspace.lfo import RANDOM, SHAPES, SYNCS, LFOs, register
from hyperspace.params import Registry
from hyperspace.tempo import Clock
from hyperspace.tempo import register as register_tempo

from ._1 import DT, clock_at, run


def test_the_trigger_puts_beat_and_phase_at_zero_whatever_the_nudge():
    # the nudge is folded into where the downbeat goes, not zeroed
    c = Clock(now=lambda: 0.0)
    c.nudge = 0.2
    c.trigger(5.0)
    assert c.nudge == 0.2 and c.t0 == pytest.approx(5.0 + 0.2 * 0.5)
    assert c.beat(5.0) == pytest.approx(0.0, abs=1e-12)
    for ratio in (1 / 16, 0.25, 1.0, 4.0):
        assert c.phase(5.0, ratio) == pytest.approx(0.0, abs=1e-12)
    assert c.phase(5.5, 1.0) == pytest.approx(0.0)          # the next beat, on the grid
    c.nudge = 0.0                                             # turned later: the grid shifts
    assert c.beat(5.0) == pytest.approx(-0.2)
    c.nudge = 0.45
    assert c.beat(5.0) == pytest.approx(0.25)
    c.trigger(5.0)                                            # and re-triggering re-lands it
    assert c.beat(5.0) == pytest.approx(0.0, abs=1e-12)

    lfos, c = LFOs(), clock_at(120.0)
    c.nudge = 0.25
    for i in range(3):
        lfos[i].sync = SYNCS.index(("4 bars", "1 bar", "1/16")[i])
        lfos[i].shape = SHAPES.index("saw")
    lfos[3].sync, lfos[3].phase = SYNCS.index("1 bar"), 0.3
    run(lfos, c, 0.0, 2.7)
    c.tick(2.7)
    lfos.trigger(c)
    lfos.step(DT, 2.7, c)
    assert all(lf.x == pytest.approx(0.0, abs=1e-12) for lf in lfos.lfos[:3])
    assert lfos[3].x == pytest.approx(0.3)                    # + its own phase
    assert c.nudge == 0.25
    c.nudge = 0.35                                            # turned afterwards: it moves
    lfos.step(DT, 2.7, c)
    assert lfos[1].x == pytest.approx(0.1 / 4)                # a tenth of a beat, in bars
    assert lfos[2].x == pytest.approx((0.1 * 4) % 1.0)


def test_the_trigger_realigns_every_synced_lfo_together():
    lfos, c = LFOs(), clock_at(100.0)
    for i in range(4):
        lfos[i].sync = i + 1                    # 4 bars … 1/2
        lfos[i].shape = SHAPES.index("saw")
    run(lfos, c, 0.0, 5.37)
    assert len({round(lf.x, 6) for lf in lfos.lfos}) > 1
    lfos.reset(2, c, 5.37)                      # one of them restarted on its own
    lfos.step(DT, 5.37, c)
    assert lfos[2].x == pytest.approx(0.0, abs=1e-9)
    lfos.trigger(c, 6.0)
    lfos.step(DT, 6.0, c)
    assert all(lf.x == 0.0 for lf in lfos.lfos)
    assert c.t0 == 6.0


def rig():
    reg = Registry()
    c = Clock(now=lambda: 0.0)
    lfos = LFOs(seed=1)
    register_tempo(reg, c)
    register(reg, lfos, c)
    register(reg, lfos, c)                      # idempotent
    return reg, c, lfos


def test_the_trigger_and_reset_params_restart_synced_lfos_and_leave_hz_alone():
    reg, c, lfos = rig()
    reg["lfo.1.sync"].set(SYNCS.index("1 bar"))
    reg["lfo.2.rate"].set_value(0.5)
    c.tick(4.0)
    run(lfos, c, 0.0, 3.3)
    lfos.step(DT, 3.3, c)
    assert lfos[0].x > 0.1 and lfos[1].x > 0.1
    c.tick(3.3)
    reg["lfo.trigger"].fire()
    lfos.step(DT, 3.3, c)
    assert c.t0 == 3.3 and lfos[0].x == 0.0 and lfos[1].x > 0.1
    reg["lfo.2.reset"].fire()
    lfos.step(0.0, 3.3, c)
    assert lfos[1].x == 0.0


def test_a_trigger_after_this_frames_step_lands_phase_zero_on_the_next_step():
    """A trigger fired after `lfos.step` is held and applied at the next
    step's own t, so the first frame the LFOs see it reads exactly 0."""
    lfos, c = LFOs(), clock_at(120.0)
    bar, hz = lfos[0], lfos[1]
    bar.sync, bar.shape = SYNCS.index("1/16"), SHAPES.index("saw")   # the coarsest phase
    hz.rate = 0.7
    run(lfos, c, 0.0, 3.3)
    c.tick(3.3)
    lfos.step(DT, 3.3, c)                        # this frame's step has run...
    x_hz = hz.x
    lfos.trigger(c)                              # ...then the chip fires (t defaults to clock.t)
    assert lfos.pending and c.t0 == 0.0          # held; the clock has not moved yet
    lfos.step(DT, 3.3 + DT, c)                   # next frame
    assert c.t0 == pytest.approx(3.3 + DT) and bar.x == 0.0 and not lfos.pending
    assert hz.x == pytest.approx((x_hz + DT * 0.7) % 1.0)          # Hz untouched
    # fired before the step (a key): applied at once, phase 0 that frame
    c.tick(4.0)
    lfos.trigger(c)
    assert not lfos.pending and c.t0 == 4.0
    lfos.step(DT, 4.0, c)
    assert bar.x == 0.0


@pytest.mark.parametrize("mode, held", [
    pytest.param("hz", True, id="hz-after-the-step"),
    pytest.param("division", True, id="division-after-the-step"),
    pytest.param("hz", False, id="hz-before-the-step"),
])
def test_a_per_lfo_reset_reads_exactly_phase_zero_on_its_landing_step(mode, held):
    lfos, c = LFOs(), clock_at(120.0)
    lf = lfos[0]
    lf.shape = SHAPES.index("saw")
    if mode == "hz":
        lf.rate = 3.0 if held else 20.0
    else:
        lf.sync = SYNCS.index("1/16")
    if held:
        run(lfos, c, 0.0, 0.7)
        c.tick(0.7)
        lfos.step(DT, 0.7, c)
        lfos.reset(0, c)                         # after the step: held
        assert lf.pending
        lfos.step(DT, 0.7 + DT, c)
        assert lf.x == pytest.approx(0.0, abs=1e-9)
        if mode == "hz":
            assert lf.x == 0.0
        assert not lf.pending and c.t0 == 0.0    # the clock never moved
    else:
        # a key-bound reset (before the step) agrees with the panel chip
        # (after it): the landing step begins the cycle, it is not rate*dt in
        run(lfos, c, 0.0, 0.5)
        lfos.reset(0, c, 0.9)                    # before the step at 0.9
        lfos.step(DT, 0.9, c)
        assert lf.x == 0.0 and not lf.fresh
        lfos.step(DT, 0.9 + DT, c)
        assert lf.x == pytest.approx(20.0 * DT % 1.0)
    if mode == "division" and held:
        # the global trigger supersedes a held reset on a synced LFO
        lfos.step(DT, 0.8, c)
        lfos.reset(0, c, 0.8)
        lfos.trigger(c, 0.8)
        assert lfos.pending
        lfos.step(DT, 0.8 + DT, c)
        assert c.t0 == pytest.approx(0.8 + DT) and lf.x == 0.0 and lf.shift == 0.0
        assert not lfos.pending and not lf.pending


def test_a_per_lfo_reset_zeroes_only_that_lfo_and_never_the_clock():
    lfos, c = LFOs(seed=3), clock_at()
    hz, bar = lfos[0], lfos[1]
    hz.rate, hz.shape = 1.0, SHAPES.index("saw")
    bar.sync, bar.shape = SYNCS.index("1 bar"), SHAPES.index("saw")
    run(lfos, c, 0.0, 0.7)
    assert hz.x > 0.5 and bar.x > 0.3
    lfos.reset(0, c, 0.7)
    lfos.step(0.0, 0.7, c)
    assert hz.x == pytest.approx(0.0) and bar.x > 0.3   # the other stays
    lfos.reset(1, c, 0.7)
    lfos.step(0.0, 0.7, c)
    assert bar.x == pytest.approx(0.0, abs=1e-9)
    assert c.t0 == 0.0                          # the clock never moved
    # a random LFO's reset draws a fresh value
    lfos[2].shape = RANDOM
    lfos.step(DT, 0.71, c)
    held = lfos[2].hold
    draws = set()
    for _ in range(8):
        lfos.reset(2, c)
        lfos.step(DT, 0.72, c)
        draws.add(lfos[2].hold)
    assert draws - {held}
