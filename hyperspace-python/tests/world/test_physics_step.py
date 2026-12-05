"""The fixed physics step and a free body: frame-rate independence, coasting under
drag, the spin ceiling and the non-finite guard."""

from __future__ import annotations

import math

import numpy as np
import pytest

from hyperspace import grip as R
from hyperspace import poi
from hyperspace import world as W
from world._2 import home, placed


def _rigged(coupling: float = 1.0, *, zoom: float = 0.7, pan=(0.2, 0.1), drag: float = 0.0,
            **state) -> tuple[W.World, R.GripState, dict]:
    """A world with the grip on, the holding clutch a dict entry the test flips."""
    w = placed()
    w.home("shape.1", home(zoom, pan))
    st = R.GripState(on=True, coupling=coupling, drag=drag, **state)
    gates: dict[str, bool] = {}
    R.apply(w, st, lambda a: gates.get(a, False))
    return w, st, gates


def _frame(w, st, gates, dt, palms):
    R.apply(w, st, lambda a: gates.get(a, False))
    w.frame(dt, palms)


def _palm(q, at) -> tuple:
    return np.asarray(at, dtype=float), W.rot3(q)


def _shaping(w, st, gates, spread: float, frames: int = 90):
    for _ in range(frames):
        _frame(w, st, gates, 1 / 60, {"right": _palm([0, 0, 0, 1], (0, 0, 0)),
                                      "left": _palm([0, 0, 0, 1], (spread, 0, 0))})


def test_the_step_is_the_pois():
    assert (W.STEP_S, W.MAX_STEPS) == (poi.STEP_S, poi.MAX_STEPS)


def test_the_same_second_at_any_frame_rate_lands_in_the_same_place():
    out = []
    for fps in (30, 60, 144):
        w = placed()
        w.body("shape.1", W.Body(velocity=np.array([1.0, -0.5, 0.25, 0]), drag=0.8))
        for _ in range(fps):
            w.step(1.0 / fps)
        out.append(w["shape.1"].offset.position.copy())
    assert np.allclose(out[0], out[1], atol=1e-3) and np.allclose(out[1], out[2], atol=1e-3)


def test_a_stall_runs_at_most_max_steps_and_drops_the_rest():
    w = placed()
    w.body("shape.1", W.Body(velocity=np.array([1.0, 0, 0, 0])))
    assert w.step(5.0) == W.MAX_STEPS
    assert w["shape.1"].offset.position[0] == pytest.approx(W.MAX_STEPS * W.STEP_S)
    assert w.left < W.STEP_S


@pytest.mark.parametrize("fps", [30, 60, 144])
def test_a_let_go_shape_coasts_down_at_the_drags_closed_form_rate_at_any_frame_rate(fps):
    # the drag set on the body
    c, v0, seconds = 1.7, 2.0, 1.0
    w = placed()
    b = w.body("shape.1", W.Body(velocity=np.array([v0, 0, 0, 0]), drag=c, angular_drag=c))
    b.spin3([0.0, 0.0, v0])
    for _ in range(round(seconds * fps)):
        w.step(1.0 / fps)
    t = seconds - w.left                     # the time stepped (to within one step)
    assert b.velocity[0] == pytest.approx(v0 * math.exp(-c * t), rel=1e-9)
    assert b.spin_l[2] == pytest.approx(v0 * math.exp(-c * t), rel=1e-9)
    x = w["shape.1"].offset.position[0]
    assert x == pytest.approx(v0 * (1.0 - math.exp(-c * t)) / c, rel=2e-3)
    # the turn: the same decay's integral, as an angle about z
    ang = W.qlog(w["shape.1"].offset.ql)[2]
    assert ang == pytest.approx(x, rel=1e-6)
    assert w["shape.1"].offset.is_3d()

    # the drag set by grip.drag on a released shape
    w, st, gates = _rigged(1.0, zoom=1.0, pan=(0.0, 0.0), drag=1.5)
    b = w.bodies["shape.1"]
    b.velocity = np.array([0.4, 0.0, 0.0, 0.0])
    b.spin3((0.0, 2.0, 0.0))
    for _ in range(fps):
        _frame(w, st, gates, 1 / fps, {})
    t = fps * (1 / fps) - w.left
    assert b.velocity[0] == pytest.approx(0.4 * math.exp(-1.5 * t), rel=1e-9)
    assert b.spin_l[1] == pytest.approx(2.0 * math.exp(-1.5 * t), rel=1e-9)
    want = 0.4 / 1.5 * (1 - math.exp(-1.5 * t))
    assert w["shape.1"].offset.position[0] == pytest.approx(want, rel=2e-3)


def test_a_turning_body_keeps_unit_quaternions():
    w = placed()
    w.body("shape.1").spin3([3.0, -2.0, 5.0])
    for _ in range(600):
        w.step(1 / 60)
    off = w["shape.1"].offset
    assert np.linalg.norm(off.ql) == pytest.approx(1.0, abs=1e-12)
    assert np.allclose(off.ql, off.qr)


def test_the_angular_speed_is_held_under_its_ceiling():
    w, st, gates = _rigged(1.0, zoom=1.0, pan=(0.0, 0.0), inertia=True, shape=3.0)
    gates["hand:left.grab"] = True
    _shaping(w, st, gates, W.SPAN)                # 4 along x
    b = w.bodies["shape.1"]
    b.spin3((0.9 * W.MAX_SPIN, 0.0, 0.0))
    _shaping(w, st, gates, 1e-12, 120)            # the skater would quadruple it
    assert np.linalg.norm(b.spin_l) <= W.MAX_SPIN + 1e-9


def test_a_nan_puts_the_body_home_and_says_so_once(capsys):
    w, st, gates = _rigged(1.0, zoom=1.0, pan=(0.0, 0.0))
    b = w.bodies["shape.1"]
    b.velocity = np.array([math.nan, 0.0, 0.0, 0.0])
    _frame(w, st, gates, 1 / 60, {})
    _frame(w, st, gates, 1 / 60, {})
    b.velocity = np.array([math.nan, 0.0, 0.0, 0.0])
    _frame(w, st, gates, 1 / 60, {})
    assert w["shape.1"].offset.is_identity() and not b.velocity.any()
    assert w.note and capsys.readouterr().err.count("non-finite") == 1
