"""An instancing node's motion and dive run free, or on the tempo or an LFO:
synced, the motion turns once a cycle and the dive goes `dive` levels a
cycle."""

from __future__ import annotations

import math

import pytest

from hyperspace.lfo import LFOs
from hyperspace.modspec import CLOCK_FREE, CLOCK_LFO, CLOCK_TEMPO
from hyperspace.params import Registry, _instances_params
from hyperspace.tempo import Clock
from hyperspace.view import InstancesState, ViewState

NODE = "instances.1"


def rig(**values):
    clock = Clock(120.0, now=lambda: 0.0)     # a bar is 2 s
    view = ViewState()
    view.follow(clock, LFOs(n=1))
    st = view.nodes[NODE] = InstancesState(**{"clock": CLOCK_TEMPO, **values})
    return view, st, clock


def at(view, clock, t):
    clock.tick(t)
    view.integrate(0.01)


def test_synced_the_motion_turns_once_a_cycle_whatever_its_rate():
    view, st, clock = rig(rate=5.0)
    at(view, clock, 1.0)
    start = st.phase
    at(view, clock, 2.0)        # half a bar
    assert st.phase - start == pytest.approx(math.pi)


def test_synced_the_dive_is_levels_a_cycle():
    view, st, clock = rig(dive=-0.5)
    at(view, clock, 0.0)
    at(view, clock, 2.0)
    assert st.depth == pytest.approx(0.5)     # half a level out, wrapped


def test_syncing_leaves_the_field_where_it_is():
    view, st, clock = rig(clock=CLOCK_FREE, rate=1.0, dive=1.0)
    at(view, clock, 7.0)
    was = st.phase, st.depth
    st.clock = CLOCK_TEMPO
    at(view, clock, 7.0)
    assert (st.phase, st.depth) == was


def test_a_removed_lfo_holds_the_field():
    view, st, clock = rig(clock=CLOCK_LFO, lfo=9, dive=1.0)
    at(view, clock, 0.0)
    at(view, clock, 5.0)
    assert (st.phase, st.depth) == (0.0, 0.0)


def test_free_it_goes_by_the_frame():
    view, st, clock = rig(clock=CLOCK_FREE, rate=2.0, dive=3.0)
    at(view, clock, 1.0)
    assert (st.phase, st.depth) == (pytest.approx(0.02), pytest.approx(0.03))


def test_the_node_declares_the_clock_and_says_the_dives_unit():
    reg, st = Registry(), InstancesState(dive=1.0)
    _instances_params(reg, NODE, st)
    for key in ("clock", "division", "lfo"):
        assert f"{NODE}.{key}" in reg
    assert reg[f"{NODE}.dive"].text().endswith("/s")
    st.clock = CLOCK_TEMPO
    assert reg[f"{NODE}.dive"].text().endswith("/cyc")
