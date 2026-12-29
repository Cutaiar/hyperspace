"""Crossing into a fractal and back out without moving what is drawn."""

from __future__ import annotations

import numpy as np
import pytest

from hyperspace import world as W
from world._2 import home, placed

ZOOM, PAN = 1.6, (0.3, -0.2)


def _same_pose(a: W.Pose, b: W.Pose) -> None:
    pts = np.random.default_rng(3).normal(size=(8, 4))
    assert np.allclose(a.apply(pts), b.apply(pts), atol=1e-9)


def _drawn_velocity(w: W.World, x) -> np.ndarray:
    """The velocity of the drawn point `x` (world axes) under the body's motion:
    its drawn centre moves at the home's scale times the velocity, and the spin
    turns `x` about that centre."""
    obj, b = w["shape.1"], w.bodies["shape.1"]
    centre = obj.pose.position[:3]
    return obj.home.scale * b.velocity[:3] + np.cross(b.spin_l, np.asarray(x) - centre)


def _held_world() -> tuple[W.World, W.Joint]:
    w = placed()
    w.home("shape.1", home(ZOOM, PAN))
    w["shape.1"].offset = W.Pose.turn3(W.qexp([0.2, -0.3, 0.4]), (0.3, -0.1, 0.2))
    b = w.body("shape.1", W.Body(velocity=np.array([0.5, -0.2, 0.1, 0.0]), boxed=True,
                               inertia=np.diag([1.0, 2.0, 3.0]), place=np.zeros(4)))
    b.spin3([0.3, -0.7, 0.5])
    w["hand.left"].home = W.Pose(np.array([0.4, 0.1, 0.0, 0.0]),
                                 W.qexp([0.1, 0.2, 0.3]), W.qexp([0.1, 0.2, 0.3]))
    j = w.joint("shape.1", W.Joint("hand.left", "shape", closed=True))
    j.rel = w["hand.left"].home.inverse().compose(w["shape.1"].pose)
    return w, j


def test_crossing_into_a_fractal_and_back_moves_nothing_drawn_and_keeps_hold():
    w, j = _held_world()
    b, obj = w.bodies["shape.1"], w["shape.1"]
    hand = w["hand.left"]
    drawn = obj.pose
    offset = obj.offset.model3()
    probes = np.random.default_rng(4).normal(size=(5, 3))
    before = [_drawn_velocity(w, x) for x in probes]
    v0, spin0 = b.velocity.copy(), b.spin_l.copy()

    w.to_space("shape.1", home(ZOOM, PAN))
    assert obj.home.is_identity() and obj.offset.is_identity() and not obj.bounded
    assert not b.boxed and b.place is None and b.even()
    # the same rigid motion of what is drawn, now taken about the world's origin
    assert np.allclose(b.spin_l, spin0) and np.allclose(b.spin_r, spin0)
    for x, want in zip(probes, before):
        got = b.velocity[:3] + np.cross(b.spin_l, x - obj.pose.position[:3])
        assert np.allclose(got, want, atol=1e-9)
    # the joint holds the same point: hand ∘ rel is what is drawn
    _same_pose(hand.home.compose(j.rel), obj.pose)

    w.to_object("shape.1", offset, home(ZOOM, PAN))
    assert obj.bounded and b.even()
    _same_pose(obj.pose, drawn)
    assert np.allclose(b.velocity, v0, atol=1e-9)
    for x, want in zip(probes, before):
        assert np.allclose(_drawn_velocity(w, x), want, atol=1e-9)
    _same_pose(hand.home.compose(j.rel), drawn)
    assert pytest.approx(ZOOM) == obj.home.scale
