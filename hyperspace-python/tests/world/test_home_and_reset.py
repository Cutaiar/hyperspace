"""Going home: the homing spring, the grip off, a new look, and world.reset."""

from __future__ import annotations

import numpy as np
import pytest

from hyperspace import grip as R
from hyperspace import world as W
from hyperspace.params import MetaRegistry, Registry, part_of
from world._2 import frame, palm, placed, rigged


def test_off_the_grip_springs_the_shape_home_then_leaves_the_registries():
    """The grip is a patch's own, so a look without it must
    not inherit a thrown shape. Off, it springs home (critically damped,
    `HOME_HZ`), lands on the exact identity, and its body and joint go."""
    w, st, gates = rigged(1.0, zoom=1.0, pan=(0.0, 0.0))
    b = w.bodies["shape.1"]
    b.velocity = np.array([2.0, 0.0, 0.0, 0.0])
    b.spin3((0.0, 3.0, 0.0))
    for _ in range(10):
        frame(w, st, gates, 1 / 60, {})
    away = abs(w["shape.1"].offset.position[0])
    st.on = False
    xs = []
    for _ in range(60):                             # a second: home, and gone
        frame(w, st, gates, 1 / 60, {})
        xs.append(w["shape.1"].offset.position[0])
    assert away > 0.2
    assert abs(xs[18]) < 0.1 * away                 # most of the way within 0.3 s
    assert w["shape.1"].offset.is_identity()
    assert "shape.1" not in w.bodies and "shape.1" not in w.joints


def test_off_from_home_and_still_steps_nothing():
    w, st, gates = rigged(1.0)
    st.on = False
    frame(w, st, gates, 1 / 60, {})
    assert "shape.1" not in w.bodies and w["shape.1"].offset.is_identity()


def _write_grip_on(reg_of, st):
    if "reg" not in reg_of:
        reg_of["reg"] = Registry()
        R.register(reg_of["reg"], st)
    reg_of["reg"]["grip.on"].set(True)               # the next look, grip on too
    return st


def _switch_deck(reg_of, st):
    return R.GripState(on=True)                      # the other deck's, on air now


@pytest.mark.parametrize("new_look", [_write_grip_on, _switch_deck],
                         ids=["grip_on_written", "deck_switched"])
def test_every_new_look_sends_the_shape_home_unless_a_clutch_takes_it(new_look):
    """A shape thrown in one grip look does not start the next one where it was
    left: any write of `grip.on` (a load writes it) or a switch to another deck's
    state sends it home before the grip acts, unless a hand takes it first."""
    w, st, gates = rigged(1.0, zoom=1.0, pan=(0.0, 0.0))
    b = w.bodies["shape.1"]
    b.velocity = np.array([2.0, 0.0, 0.0, 0.0])
    for _ in range(20):
        frame(w, st, gates, 1 / 60, {})
    assert abs(w["shape.1"].offset.position[0]) > 0.3
    memo: dict = {}
    now = new_look(memo, st)
    frame(w, now, gates, 1 / 60, {})
    assert w.joints["shape.1"].homing
    for _ in range(60):
        frame(w, now, gates, 1 / 60, {})
    assert w["shape.1"].offset.is_identity() and not w.joints["shape.1"].homing
    assert "shape.1" in w.bodies                     # still on: the body stays
    # a hand closing mid-way home takes the shape where it is
    b.velocity = np.array([2.0, 0.0, 0.0, 0.0])
    for _ in range(20):
        frame(w, now, gates, 1 / 60, {})
    now = new_look(memo, now)
    frame(w, now, gates, 1 / 60, {})
    assert w.joints["shape.1"].homing
    gates["hand:right.grab"] = True
    frame(w, now, gates, 1 / 60, {"right": palm([0, 0, 0, 1], (0, 0, 0))})
    assert not w.joints["shape.1"].homing and w.joints["shape.1"].rel is not None


def test_reset_puts_every_offset_home_stills_every_body_and_lets_go():
    w, st, gates = rigged(1.0, inertia=True)
    gates["hand:right.grab"] = True
    frame(w, st, gates, 1 / 60, {"right": palm([0, 0, 0, 1], (0.3, 0, 0))})
    b = w.bodies["shape.1"]
    b.inertia = np.diag([1.0, 1.0, 2.0])
    assert w.joints["shape.1"].rel is not None
    gates["hand:right.grab"] = False                 # let go, then it spins away
    b.spin3([0.0, 2.0, 0.0])
    for _ in range(3):
        frame(w, st, gates, 1 / 60, {"right": palm([0, 0, 0, 1], (0.3, 0, 0))})
    gates["hand:right.grab"] = True                  # held again when reset lands
    frame(w, st, gates, 1 / 60, {"right": palm([0, 0, 0, 1], (0.3, 0, 0))})
    b.spin3([0.0, 2.0, 0.0])
    b.inertia = np.diag([1.0, 1.0, 2.0])
    assert w.joints["shape.1"].rel is not None
    assert not w["shape.1"].offset.is_identity()
    assert not w.offset("shape.1").is_identity()
    w.reset()
    assert w["shape.1"].offset.is_identity() and w.offset("shape.1").is_identity()
    assert not w.bodies["shape.1"].spin_l.any()
    assert w.joints["shape.1"].rel is None and np.array_equal(w.bodies["shape.1"].inertia, np.eye(3))


def test_world_reset_is_one_shared_meta_trigger():
    w = placed()
    w.body("shape.1", W.Body(velocity=np.array([0.0, 1.0, 0, 0])))
    w.step(0.02)
    meta = MetaRegistry()
    W.register(meta, w)
    W.register(meta, w)                            # declared once
    p = meta["world.reset"]
    assert p.group == "world" and part_of(p) == "shared_meta"
    p.fire()
    assert w["shape.1"].offset.is_identity()
