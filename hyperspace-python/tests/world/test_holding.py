"""Holding the shape: the clutch captures without a jump, the weld, the springs
below coupling 1, and letting go."""

from __future__ import annotations

import math

import numpy as np
import pytest
from fake_hands import hand

from hyperspace import app
from hyperspace import ghost as GH
from hyperspace import grip as R
from hyperspace import world as W
from hyperspace.hands import HandSettings, HandsIO, features, skeleton
from hyperspace.hands import tape as T
from world._2 import RNG, frame, palm, quat, rigged, same_pose


@pytest.mark.parametrize("coupling", [1.0, 0.6, 0.0])
def test_closing_the_clutch_at_any_pose_moves_nothing_on_that_frame(coupling):
    for _ in range(10):
        w, st, gates = rigged(coupling)
        w["shape"].offset = W.Pose.turn3(quat(), RNG.uniform(-0.3, 0.3, 3))
        hand_palm = palm(quat(), RNG.uniform(-0.5, 0.5, 3))
        frame(w, st, gates, 1 / 60, {"right": hand_palm})
        before = w["shape"].pose
        gates["hand:right.grab"] = True
        frame(w, st, gates, 1 / 60, {"right": hand_palm})
        assert w.joints["shape"].rel is not None
        assert same_pose(w["shape"].pose, before, 1e-12)


def test_welded_the_shape_follows_the_hand_with_the_hands_velocity():
    w, st, gates = rigged(1.0)
    w["shape"].offset = W.Pose.turn3(quat(), (0.1, -0.2, 0.3))
    gates["hand:right.grab"] = True
    for k in range(40):
        q = W.qnorm(W.qmul(W.qexp([0.05 * k, 0.03 * k, -0.02 * k]), [0.1, 0.2, 0.3, 0.9]))
        frame(w, st, gates, 1 / 60, {"right": palm(q, (0.3 + 0.01 * k, 0.1 * math.sin(k), 0.0))})
        want = w["hand.right"].home.compose(w.joints["shape"].rel)
        assert same_pose(w["shape"].pose, want, 1e-9)
    # unzoomed and at home, the hand carried right at 0.6 units/s, then let go
    w, st, gates = rigged(1.0, zoom=1.0, pan=(0.0, 0.0))
    gates["hand:right.grab"] = True
    for k in range(10):
        frame(w, st, gates, 1 / 60, {"right": palm([0, 0, 0, 1], (0.01 * k, 0.0, 0.0))})
    b = w.bodies["shape"]
    assert b.velocity[:3] == pytest.approx((0.6, 0.0, 0.0))
    gates["hand:right.grab"] = False
    x0 = w["shape"].pose.position[0]
    for _ in range(6):
        frame(w, st, gates, 1 / 60, {"right": palm([0, 0, 0, 1], (0.09, 0.0, 0.0))})
    assert w.joints["shape"].rel is None
    assert w["shape"].pose.position[0] - x0 == pytest.approx(0.6 * 0.1, rel=1e-6)   # no drag


def test_a_turning_hand_swings_the_shape_round_it():
    """A hand turning about its own centre carries a shape held out from it
    round that centre: the target's velocity is ω × r, so a throw at the end
    of a swing flies off along the swing."""
    w, st, gates = rigged(1.0, zoom=1.0, pan=(0.0, 0.0))
    w["shape"].offset = W.Pose((1.0, 0.0, 0.0))
    gates["hand:right.grab"] = True
    for k in range(10):                          # 1 rad/s about z, the shape 1 unit out on x
        frame(w, st, gates, 1 / 60, {"right": palm(W.qexp([0, 0, k / 60]), (0, 0, 0))})
    b = w.bodies["shape"]
    r = w["shape"].pose.position[:3]
    assert b.velocity[:3] == pytest.approx(np.cross((0, 0, 1.0), r), abs=1e-9)
    assert b.spin_l == pytest.approx((0, 0, 1.0))


def test_a_lost_hand_lets_go_and_the_body_keeps_its_velocity():
    w, st, gates = rigged(1.0, zoom=1.0, pan=(0.0, 0.0))
    gates["hand:right.grab"] = True
    for k in range(5):
        frame(w, st, gates, 1 / 60, {"right": palm([0, 0, 0, 1], (0.0, 0.02 * k, 0.0))})
    frame(w, st, gates, 1 / 60, {})
    assert w.joints["shape"].rel is None
    assert w.bodies["shape"].velocity[1] == pytest.approx(1.2)


def test_changing_hands_lets_go():
    w, st, gates = rigged(1.0)
    gates["hand:right.grab"] = True
    frame(w, st, gates, 1 / 60, {"right": palm([0, 0, 0, 1], (0, 0, 0))})
    assert w.joints["shape"].rel is not None
    st.hand = 0
    frame(w, st, gates, 1 / 60, {"right": palm([0, 0, 0, 1], (0, 0, 0))})
    assert w.joints["shape"].hand == "hand.left" and w.joints["shape"].rel is None


def _hands_tape() -> dict:
    """The right hand closing to a fist, then carried and rolled, for 50 frames."""
    frames = []
    for k in range(50):
        grip = "open" if k < 3 else "fist"
        h = hand("right", grip, (40.0 + 2 * k, 200.0 + k, 5.0 - k), roll=3.0 * k)
        frames.append({"t": k / 90, "hands": {"right": {
            "features": features(h), "confidence": 1.0, "skeleton": skeleton(h)}}})
    return {"schema": T.TAPE_SCHEMA, "mode": "desktop", "frames": frames}


class _Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def test_a_tape_held_by_its_grab_welds_the_shape_to_the_palm():
    """Tape-driven, through the ghost hands' calibration and the grab's Gate:
    once the fist closes, every frame the shape is the palm times the pose
    captured as it closed."""
    clock = _Clock()
    io = HandsIO(HandSettings.from_config({}), {"out": ""},
                 source=T.TapeSource(_hands_tape(), clock), clock=clock)
    gh = GH.Ghost(ctx=None, state=GH.GhostState(on=True))
    gh.source = io
    w = W.World.default()
    w.home("shape", W.shape_home(0.8, (0.0, 0.0)))
    st = R.GripState(on=True, coupling=1.0)
    closed = lambda a: a == "hand:right.grab" and io.grab["right"].on   # the lane's Gate
    held = 0
    for k in range(50):
        clock.t = k / 90 + 1e-4
        io.poll(1 / 90)
        R.apply(w, st, closed)
        w.frame(1 / 90, app.palms_in_world(gh))
        j = w.joints["shape"]
        if j.rel is not None:
            held += 1
            assert same_pose(w["shape"].pose, w["hand.right"].home.compose(j.rel), 1e-9)
    assert held > 30


def test_the_coupling_sets_a_frequency_falling_to_a_floor_and_damping_with_it():
    lo, hi = W.spring_of(0.0), W.spring_of(0.999)
    assert lo[0] == pytest.approx(2 * math.pi * W.SPRING_HZ[0])
    assert hi[0] == pytest.approx(2 * math.pi * W.SPRING_HZ[1], rel=0.01)
    assert lo[1] < W.spring_of(0.5)[1] < hi[1] <= 1.0
    freqs = [W.spring_of(c)[0] for c in np.linspace(0, 0.99, 12)]
    assert all(np.diff(np.log(freqs)) > 0)                        # geometric: log-linear
    assert np.allclose(np.diff(np.log(freqs)), np.diff(np.log(freqs))[0])


def _step_response(t, wn, zeta):
    """x'' = ωn² (1 − x) + 2ζωn (v_hand − x'), x(0) = x'(0) = 0, the hand stepped
    by 1 at t = 0: its velocity an impulse of area 1, so the damper's pull adds
    2ζωn to x'(0) — the step response plus that velocity's free response."""
    wd = wn * math.sqrt(1 - zeta * zeta)
    decay = math.exp(-zeta * wn * t)
    step = 1 - decay * (math.cos(wd * t) + zeta / math.sqrt(1 - zeta * zeta) * math.sin(wd * t))
    return step + 2 * zeta * wn / wd * decay * math.sin(wd * t)


@pytest.mark.slow
@pytest.mark.parametrize("coupling", [0.2, 0.5])
def test_a_step_of_the_hand_settles_as_the_springs_frequency_and_damping_say(coupling):
    w, st, gates = rigged(coupling, zoom=1.0, pan=(0.0, 0.0))
    gates["hand:right.grab"] = True
    dt = W.STEP_S                                      # a frame a step: the step lands whole
    frame(w, st, gates, dt, {"right": palm([0, 0, 0, 1], (0, 0, 0))})
    wn, zeta = W.spring_of(coupling)
    worst = 0.0
    for k in range(1, int(3.0 / dt)):
        frame(w, st, gates, dt, {"right": palm([0, 0, 0, 1], (0.5, 0, 0))})
        got = w["shape"].pose.position[0] / 0.5
        worst = max(worst, abs(got - _step_response(k * dt, wn, zeta)))
    assert worst < 0.02
    settle = 4.0 / (zeta * wn)                         # 2% settling time
    if settle < 3.0:
        assert abs(w["shape"].pose.position[0] - 0.5) < 0.5 * 0.02


def test_the_rotation_spring_settles_through_a_90_degree_pitch():
    """A held shape follows a hand turned 2 rad about an axis through a pitch
    of 90° (gimbal lock for Euler angles) and settles exactly on it."""
    w, st, gates = rigged(0.5, zoom=1.0, pan=(0.0, 0.0))
    gates["hand:right.grab"] = True
    frame(w, st, gates, 1 / 60, {"right": palm([0, 0, 0, 1], (0, 0, 0))})
    q = W.qmul(W.qexp([0, math.pi / 2, 0]), W.qexp([2.0, 0, 0]))
    for _ in range(240):
        frame(w, st, gates, 1 / 60, {"right": palm(q, (0, 0, 0))})
    want = w["hand.right"].home.compose(w.joints["shape"].rel)
    assert same_pose(w["shape"].pose, want, 1e-6)
