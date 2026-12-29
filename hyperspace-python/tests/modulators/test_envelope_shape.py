"""What an envelope outputs: stages, curve, hold, one-shot, velocity, amount and beats mode."""

import pytest

from hyperspace import envelope as E
from hyperspace.envelope import Envelope
from hyperspace.tempo import Clock

from ._2 import env

approx = pytest.approx


def run(e, ts, clock=None):
    return [e.step(t, clock) for t in ts]


@pytest.mark.parametrize("t, level, stage", [
    (0.0, 0.0, E.ATTACK), (0.5, 0.5, E.ATTACK), (1.0, 1.0, E.HOLD), (1.25, 1.0, E.HOLD),
    (1.5, 1.0, E.DECAY), (2.0, 0.75, E.DECAY), (2.5, 0.5, E.SUSTAIN), (3.9, 0.5, E.SUSTAIN),
    (4.0, 0.5, E.RELEASE), (5.0, 0.25, E.RELEASE), (6.0, 0.0, E.IDLE), (9.0, 0.0, E.IDLE),
])
def test_the_stages_land_on_time(t, level, stage):
    e = env()
    e.fire(at=0.0)
    e.release(at=4.0)
    assert e.step(t) == approx(level)
    assert e.stage == stage


@pytest.mark.parametrize("hold", [0.0, E.T_LO])
def test_hold_at_its_bottom_is_an_adsr(hold):
    """The log range stops at 1 ms; on hold that bottom is 0, not 1 ms."""
    e = env(hold=hold)
    assert Envelope().hold == 0.0                  # the default reads as ADSR
    e.fire(at=0.0)
    if hold == 0.0:
        assert e.step(1.0) == approx(1.0) and e.stage == E.DECAY
        assert e.step(1.5) == approx(0.75)
        assert e.step(2.0) == approx(0.5) and e.stage == E.SUSTAIN
    else:
        assert e.step(1.0005) < 1.0 and e.stage == E.DECAY


def test_an_unfired_envelope_rests_at_zero():
    e = Envelope()
    assert run(e, [0.0, 1.0, 2.0]) == [E.REST] * 3 == [0.0] * 3


@pytest.mark.parametrize("bent, t, straight, snapped", [
    ("attack_curve", 0.5, 0.5, 0.5 ** 0.25),
    ("decay_curve", 2.0, 0.75, 1.0 - 0.5 * 0.5 ** 0.25),
    ("release_curve", 5.0, 0.25, 0.5 * (1.0 - 0.5 ** 0.25)),
])
def test_a_stages_bend_moves_that_stage_alone(bent, t, straight, snapped):
    for key in ("attack_curve", "decay_curve", "release_curve"):
        e = env(**{key: -1.0})
        e.fire(at=0.0)
        e.release(at=4.0)
        assert e.step(t) == approx(snapped if key == bent else straight)


@pytest.mark.parametrize("curve, g", [(-1.0, 0.5 ** 0.25), (0.0, 0.5), (1.0, 0.5 ** 4)])
def test_one_curve_shapes_every_stage(curve, g):
    e = env(curve=curve)
    e.fire(at=0.0)
    e.release(at=4.0)
    assert e.step(0.5) == approx(g)                       # attack, halfway
    assert e.step(2.0) == approx(1.0 - 0.5 * g)           # decay 1 -> 0.5, halfway
    assert e.step(5.0) == approx(0.5 * (1.0 - g))         # release 0.5 -> 0, halfway
    assert E.shape(0.0, curve) == 0.0 and E.shape(1.0, curve) == 1.0


def test_one_shot_releases_itself_at_decays_end_and_gate_holds_sustain():
    g, o = env(rel=1.0), env(rel=1.0, mode=E.ONE_SHOT)
    for x in (g, o):
        x.fire(at=0.0)
    assert g.step(3.0) == approx(0.5) and g.stage == E.SUSTAIN
    assert o.step(3.0) == approx(0.25) and o.stage == E.RELEASE   # released at 2.5
    assert o.step(3.5) == 0.0 and o.stage == E.IDLE


def test_one_shot_ignores_a_release_and_a_gate_length():
    o = env(mode=E.ONE_SHOT)
    o.fire(at=0.0, gate=0.1)
    o.release(at=0.2)
    assert o.step(1.25) == approx(1.0) and o.stage == E.HOLD


@pytest.mark.parametrize("vs, peak", [(0.0, 0.8), (0.5, 0.6), (1.0, 0.4)])
def test_velocity_sensitivity_scales_the_peak(vs, peak):
    e = env(amount=0.8, velocity=vs)
    e.fire(at=0.0, velocity=0.5)
    assert e.step(1.25) == approx(peak)
    assert e.step(3.0) == approx(peak * 0.5)   # sustain is a fraction of the peak


def test_amount_moved_mid_note_scales_the_level_live():
    e = env()
    e.fire(at=0.0)
    e.step(3.0)
    e.amount = 0.5
    assert e.step(3.1) == approx(0.25)


def test_a_release_mid_attack_falls_from_the_level_reached():
    e = env(rel=1.0)
    e.fire(at=0.0)
    e.release(at=0.5)
    assert e.step(1.0) == approx(0.25)
    assert e.step(1.5) == 0.0 and e.stage == E.IDLE


def test_beats_mode_follows_the_bpm_and_ignores_the_downbeat():
    # a bpm change mid-stage changes the rate from where it was, no jump
    clock = Clock(bpm=120.0, now=lambda: 0.0)
    e = env(sync=E.BEATS, attack=2.0)          # 2 beats: 1 s at 120
    e.fire(at=0.0)
    assert e.step(0.5, clock) == approx(0.5)
    clock.set_bpm(60.0, 0.5)                   # now 2 s a stage: the rate halves
    assert e.step(1.0, clock) == approx(0.75)
    assert e.step(1.5, clock) == approx(1.0) and e.stage == E.HOLD
    # a trigger or a nudge moves the downbeat, never an envelope mid-stage
    clock = Clock(bpm=120.0, now=lambda: 0.0)
    e = env(sync=E.BEATS, attack=2.0)
    e.fire(at=0.0)
    e.step(0.25, clock)
    clock.trigger(0.3)
    clock.nudge = 0.4
    assert e.step(0.5, clock) == approx(0.5)
