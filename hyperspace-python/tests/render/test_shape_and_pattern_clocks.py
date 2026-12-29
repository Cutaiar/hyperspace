"""A shape's spin and a faces pattern run free at their speed, or on the tempo
or an LFO: synced, a plane at rate 1 comes round once a cycle and the pattern
goes a second of its own a cycle."""

from __future__ import annotations

import math

import pytest

from hyperspace.lfo import LFOs
from hyperspace.modspec import CLOCK_DIVISIONS, CLOCK_FREE, CLOCK_LFO, CLOCK_TEMPO
from hyperspace.params import Registry, _pattern_params, _shape_look
from hyperspace.patterns import SPEED
from hyperspace.render import Renderer
from hyperspace.tempo import Clock
from hyperspace.view import PatternState, ShapeState, ViewState

XY = 0


def rig(bpm=120.0):
    clock = Clock(bpm, now=lambda: 0.0)
    view = ViewState()
    view.follow(clock, LFOs(n=1))
    st = view.nodes["shape.1"]
    st.planes = [True, False, False, False, False, False]
    st.clock = CLOCK_TEMPO
    return view, st, clock


def at(view, clock, t):
    clock.tick(t)
    view.integrate(0.01)
    return view.nodes["shape.1"].phases[XY]


@pytest.mark.parametrize("division, seconds", [("1 bar", 2.0), ("1/4", 0.5)])
def test_a_synced_spin_turns_once_in_its_division(division, seconds):
    view, st, clock = rig()
    st.division = CLOCK_DIVISIONS.index(division)
    start = at(view, clock, 1.0)
    assert at(view, clock, 1.0 + seconds) - start == pytest.approx(math.tau)


def test_syncing_the_spin_leaves_it_where_it_is():
    view, st, clock = rig()
    st.clock = CLOCK_FREE
    was = at(view, clock, 7.0)
    st.clock = CLOCK_TEMPO
    assert at(view, clock, 7.0) == was
    clock.trigger(7.3)
    assert at(view, clock, 7.3) == was


def test_a_plane_rate_scales_the_synced_turn():
    view, st, clock = rig()
    st.rate[XY] = -0.5
    start = at(view, clock, 0.0)
    assert at(view, clock, 2.0) - start == pytest.approx(-math.pi)


def test_a_spin_on_a_removed_lfo_holds():
    view, st, clock = rig()
    st.clock, st.lfo = CLOCK_LFO, 9
    start = at(view, clock, 0.0)
    assert at(view, clock, 5.0) == start


@pytest.mark.parametrize("declare, state, key", [
    (_shape_look, ShapeState, "shape.1"), (_pattern_params, PatternState, "pattern.1")])
def test_each_declares_the_clock_params(declare, state, key):
    reg, st = Registry(), state()
    declare(reg, st, key) if declare is _shape_look else declare(reg, key, st)
    for k in ("clock", "division", "lfo"):
        assert f"{key}.{k}" in reg
    assert reg[f"{key}.division"].text() == "1 bar"


def test_a_synced_pattern_goes_a_second_a_cycle_whatever_its_speed():
    view, _, clock = rig()
    pat = view.nodes["pattern.1"] = PatternState(clock=CLOCK_TEMPO)
    pat.mod[SPEED] = 2.0
    r = Renderer.__new__(Renderer)
    r._ptime = {}
    clock.tick(0.0)
    start = r._pattern_clock(view, 0.0, "pattern.1")
    clock.tick(2.0)         # one bar at 120 bpm
    assert r._pattern_clock(view, 2.0, "pattern.1") - start == pytest.approx(1.0)
