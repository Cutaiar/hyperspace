"""The grip on a deck: its params, how the host sets it on the world, its clutch
addresses and the grip:* lanes."""

from __future__ import annotations

import math
from types import SimpleNamespace as NS

import numpy as np
import pytest

from hyperspace import app
from hyperspace import grip as R
from hyperspace import world as W
from hyperspace.params import Registry, part_of
from hyperspace.routing import Bindings
from hyperspace.routing import Router as RealRouter
from hyperspace.routing_sources import ROW_SCHEMES
from hyperspace.view import SHAPE, ShapeState
from world._2 import Router, frame, palm, placed, rigged


def test_the_grip_params_are_a_patchs_own_registered_once_and_off(tmp_path):
    """Per preset, not shared across both decks."""
    reg = Registry()
    st = R.GripState()
    R.register(reg, st)
    ids = [p.id for p in reg if p.group == R.GROUP]
    assert ids == ["grip.on", "grip.hand", "grip.coupling", "grip.drag", "grip.inertia",
                   "grip.shape", "grip.skater", "grip.clutch", "grip.shape_clutch",
                   "grip.target"]
    for pid in ids:
        p = reg[pid]
        assert part_of(p) == "patch" and p.persist
    # a patch param: a route may drive the continuous ones (a hand onto the coupling)
    assert all(reg[f"grip.{k}"].modulatable for k in ("coupling", "drag", "shape"))
    reg["grip.coupling"].set(0.25)
    reg["grip.hand"].set(0)
    reg["grip.clutch"].set("pad:A")
    assert (st.coupling, st.side, st.clutch) == (0.25, "left", "pad:A")
    R.register(reg, st)                           # twice: once
    assert not st.on                              # off by default

    from hyperspace import headless

    app_ = headless.make_app(tmp_path)
    hreg = app_.reg if hasattr(app_, "reg") else app_[0]
    assert "grip.on" in hreg and hreg["grip.on"].value is False


def test_the_clutches_default_to_the_grabs_and_follow_the_hand():
    st = R.GripState()
    assert (R.clutch_of(st), R.shape_clutch_of(st)) == ("hand:right.grab", "hand:left.grab")
    st.hand = 0
    assert (R.clutch_of(st), R.shape_clutch_of(st)) == ("hand:left.grab", "hand:right.grab")
    st.clutch, st.shape_clutch = " hand:left.pinch.index ", "pad:A"
    assert (R.clutch_of(st), R.shape_clutch_of(st)) == ("hand:left.pinch.index", "pad:A")


def test_the_host_sets_the_grip_onto_the_world_before_its_frame():
    w = placed()
    st = R.GripState(on=True)
    h = NS(world=w, reg=NS(grip=st), view=NS(nodes={SHAPE: ShapeState()}),
           router=Router(np.array([1.0, 0.0])), renderer=NS(hands_devices=None))
    app._step_world(h, 1 / 60)
    assert w.joints["shape.1"].closed and not w.joints["shape.1"].shaping
    assert w.bodies["shape.1"].boxed


@pytest.mark.parametrize(("router", "address", "closed"), [
    (lambda: Router(np.array([0.5, math.nan])), "hand:right.grab", True),
    (lambda: Router(np.array([0.5, math.nan])), "hand:left.grab", False),     # NaN: hand away
    (lambda: Router(np.array([0.5, math.nan])), "hand:right.pinch.index", False),  # no such lane
    (lambda: None, "hand:right.grab", False),
    (lambda: Router(None), "hand:right.grab", False),
    (lambda: RealRouter(Registry(), Bindings([])), "pad:S", False),
], ids=["half", "nan", "unknown", "no_router", "no_feed", "pad"])
def test_a_clutch_address_is_closed_only_by_a_live_lane_at_half_or_more(
        router, address, closed):
    """`pad` is a row scheme (`routing_sources.ROW_SCHEMES`), never a
    lane, so `grip.clutch = "pad:S"` reads open; the tip offers lanes only."""
    assert bool(R.lane_closed(router(), address)) is closed
    assert "pad" in ROW_SCHEMES
    reg = Registry()
    R.register(reg, R.GripState())
    assert "pad:" not in reg["grip.clutch"].tip


def test_the_grip_lanes_say_held_flying_and_the_shapes_own_speed():
    w, st, gates = rigged(1.0, zoom=1.0, pan=(0.0, 0.0), drag=2.0)
    assert R.lanes(w, R.GripState()) is None               # grip off: dormant
    frame(w, st, gates, 1 / 60, {"right": palm([0, 0, 0, 1], (0, 0, 0))})
    assert R.lanes(w, st) == [0.0, 0.0, 0.0, 0.0]          # on, open, still: shut, not NaN
    gates["hand:right.grab"] = True
    for k in range(10):
        frame(w, st, gates, 1 / 60, {"right": palm(W.qexp([0, 0, k / 30]), (0.02 * k, 0, 0))})
    held, flying, speed, spin = R.lanes(w, st)
    assert (held, flying) == (1.0, 0.0)
    assert speed == pytest.approx(1.2 / R.SPEED_FULL) and spin == pytest.approx(2.0 / R.SPIN_FULL)
    gates["hand:right.grab"] = False
    frame(w, st, gates, 1 / 60, {"right": palm([0, 0, 0, 1], (0.2, 0, 0))})
    held, flying, speed, _ = R.lanes(w, st)
    assert (held, flying) == (0.0, 1.0) and speed > 0.0    # thrown: still reading
    for _ in range(600):
        frame(w, st, gates, 1 / 60, {})
    assert R.lanes(w, st)[:2] == [0.0, 0.0]                 # landed


def test_the_grip_lanes_reach_a_router_by_name_and_gate_a_row():
    reg = Registry()
    router = RealRouter(reg, Bindings([]))
    w, st, gates = rigged(1.0, zoom=1.0, pan=(0.0, 0.0))
    gates["hand:right.grab"] = True
    frame(w, st, gates, 1 / 60, {"right": palm([0, 0, 0, 1], (0, 0, 0))})
    R.publish(router, w, st)
    assert R.lane_closed(router, "grip:held") and not R.lane_closed(router, "grip:flying")
    assert router.gates["grip"] == R.GATES
    R.publish(router, w, R.GripState())                     # the grip off: not live
    assert router.feeds.get("grip") is None and not R.lane_closed(router, "grip:held")
