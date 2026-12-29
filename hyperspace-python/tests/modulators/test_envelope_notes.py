"""Envelope fires as timed events and the notes they open: stamps, gates, legato, owners, modes."""

import pytest

from hyperspace import envelope as E
from hyperspace.params import Registry

from ._2 import env

approx = pytest.approx


def run(e, ts, clock=None):
    return [e.step(t, clock) for t in ts]


def test_the_level_is_a_closed_form_of_time():
    a, b = env(), env()
    for x in (a, b):
        x.fire(at=0.0)
        x.release(at=4.0)
    run(a, [k / 60 for k in range(300)])
    assert a.step(5.0) == approx(b.step(5.0))


def test_a_fire_stamped_between_frames_renders_as_the_closed_form():
    at = 0.0123                                # between frames 0 and 1
    e2 = env()
    e2.step(0.0)
    e2.fire(at=at)
    t = 3 / 60
    for k in range(1, 4):
        e2.step(k / 60)
    assert e2.out == approx((t - at) / 1.0)
    for k in range(4, 120):
        e2.step(k / 60)
    t = 119 / 60                               # in decay: 1 -> 0.5 from at + 1.5
    assert e2.out == approx(1.0 - 0.5 * (t - (at + 1.5)))


def test_an_unstamped_fire_lands_at_level_zero_on_the_next_step():
    e = env()
    e.step(1.0)
    e.fire()                                   # after the step: the panel, Registry.apply
    t = 1.0 + 1 / 60
    assert e.step(t) == 0.0 and e.stage == E.ATTACK
    assert e.step(t + 1 / 60) == approx(1 / 60)
    reg, e = Registry(), env()
    E.declare(reg, 1, e)
    e.step(1.0)
    reg["env.1.fire"].fire()
    assert e.step(1.5) == 0.0 and e.stage == E.ATTACK
    assert e.step(2.0) == approx(0.5)


def test_a_stamp_before_the_last_step_is_clamped_to_it():
    e = env()
    e.step(1.0)
    e.fire(at=0.5)
    assert e.step(1.5) == approx(0.5)          # began at 1.0, not 0.5


def test_several_fires_in_one_step_apply_in_time_order():
    e = env(retrig=E.RESET, velocity=1.0)
    e.step(0.0)
    e.fire(at=0.1, velocity=1.0)               # queued first, but the later of the two
    e.fire(at=0.05, velocity=0.5)
    assert e.step(0.2) == approx(0.1)          # the 0.1 fire won: p = 0.1, peak 1
    assert e.vel == 1.0 and e.note == 2


def test_fire_release_fire_in_one_step_is_continuous():
    e = env(rel=1.0)
    e.step(0.0)
    e.fire(at=0.01)
    e.release(at=0.02)
    e.fire(at=0.03)
    y = 0.01 * (1 - 0.01)                      # the release's 0.01 s from 0.01
    assert e.step(0.04) == approx(y + (1 - y) * 0.01)
    assert e.stage == E.ATTACK


def test_time_never_runs_backward():
    e = env()
    e.fire(at=0.0)
    e.step(0.5)
    assert e.step(0.25) == approx(0.5)


@pytest.mark.parametrize("gate, probes", [
    (3.0, [(2.9, 0.5, None), (3.5, 0.25, E.RELEASE)]),
    (0.5, [(1.0, 0.25, None)]),   # released mid-attack, at 0.5
])
def test_a_gate_length_releases_its_own_note(gate, probes):
    e = env(rel=1.0)
    e.fire(at=0.0, gate=gate)
    for t, level, stage in probes:
        assert e.step(t) == approx(level)
        if stage is not None:
            assert e.stage == stage


def test_a_later_fire_outlives_the_earlier_notes_gate():
    e = env()
    e.fire(at=0.0, gate=0.5)
    e.fire(at=0.4)                            # open gate: the 0.5 release was note 1's
    assert e.step(3.5) == approx(0.5) and e.stage == E.SUSTAIN


@pytest.mark.parametrize("retrig, level", [(E.LEGATO, 0.75), (E.RESET, 0.5)])
def test_legato_reattacks_from_the_level_showing_and_reset_from_zero(retrig, level):
    e = env(retrig=retrig, hold=0.0)
    e.fire(at=0.0)
    assert e.step(2.0) == approx(0.5)
    e.fire(at=2.0)
    assert e.step(2.5) == approx(level)
    # mid-release, legato is continuous
    e = env(hold=0.0, retrig=retrig)
    e.fire(at=0.0)
    e.release(at=2.0)
    before = e.step(3.0)                       # 0.25
    e.fire(at=3.0)
    if retrig == E.LEGATO:
        assert e.step(3.0 + 1e-9) == approx(before, abs=1e-6)
    else:
        assert e.step(3.0 + 1e-9) == approx(0.0, abs=1e-6)
