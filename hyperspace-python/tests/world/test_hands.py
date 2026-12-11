"""The hands: palms seen by the tracker become hand objects with home, presence,
velocity and spin."""

from __future__ import annotations

import math

import numpy as np
import pytest
from fake_hands import hand

from hyperspace import app
from hyperspace import ghost as GH
from hyperspace import world as W
from hyperspace.hands import HandSettings, HandsIO, features, skeleton
from hyperspace.hands import tape as T
from hyperspace.hands.room import palm_axes
from world._2 import placed

from ._1 import _rot3


def _frame(t: float, sides: dict) -> dict:
    return {"t": t, "hands": {
        side: {"features": features(h), "confidence": 1.0, "skeleton": skeleton(h)}
        for side, h in sides.items()}}


def _tape() -> dict:
    """Both hands moving and turning for six frames, then the left gone."""
    frames = []
    for k in range(9):
        sides = {"right": hand("right", "open", (60.0 + 4 * k, 210.0, 10.0 - k), roll=6.0 * k)}
        if k < 6:
            sides["left"] = hand("left", "fist", (-70.0, 190.0 + 3 * k, 0.0), roll=-5.0 * k)
        frames.append(_frame(k / 90, sides))
    return {"schema": T.TAPE_SCHEMA, "mode": "desktop", "frames": frames}


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


@pytest.mark.parametrize("mirror", [False, True])
def test_a_tape_puts_each_hand_object_where_the_ghost_puts_its_palm(mirror):
    clock = Clock()
    io = HandsIO(HandSettings.from_config({}), {"out": ""},
                 source=T.TapeSource(_tape(), clock), clock=clock)
    gh = GH.Ghost(ctx=None, state=GH.GhostState(on=True, mirror=mirror))
    gh.source = io
    w = placed()
    seen = 0
    for k in range(9):
        clock.t = k / 90 + 1e-4
        io.poll(1 / 90)
        w.frame(1 / 90, app.palms_in_world(io, mirror))
        m = GH.basis("desktop", mirror)
        cal = gh.calibrated(GH.box_of(io), m, io.units)
        stage_to_world = cal.model3()                   # the hands' pose: what the ghost draws through
        leap = GH.leap_to_world(cal, m)
        turn = leap[:3, :3] / np.linalg.norm(leap[:3, 0])
        for side, oid in W.PALM_IDS.items():
            obj = w[oid]
            sk = io.skeleton.get(side)
            if sk is None:
                assert not obj.present
                continue
            seen += 1
            p = GH.pose(side, sk, m)                    # the ghost hand's palm, in the stage
            want = (stage_to_world @ np.r_[p.palm, 1.0])[:3]
            assert obj.present
            assert np.allclose(obj.pose.position[:3], want) and obj.pose.position[3] == 0.0
            axes = np.array(palm_axes(sk["normal"], sk["direction"], turn))
            got = obj.pose.turn(np.c_[np.eye(3), np.zeros(3)])[:, :3]   # its x, y, z
            assert np.allclose(got, axes, atol=1e-9)
            assert obj.pose.is_3d()
    assert seen == 9 + 6


def test_a_lost_hand_stays_where_it_was_and_reappears_with_zero_velocity():
    w = placed()
    rot = np.eye(3)
    w.frame(1 / 60, {"left": ((0.1, 0.2, 0.3), rot)})
    w.frame(1 / 60, {"left": ((0.4, 0.2, 0.3), rot)})
    left = w["hand.left"]
    assert left.present and w.puppets["hand.left"].velocity[0] == pytest.approx(0.3 * 60)
    assert not w["hand.right"].present
    w.frame(1 / 60, {})
    assert "hand.left" in w and not left.present
    assert np.allclose(left.home.position[:3], (0.4, 0.2, 0.3))   # where it was last seen
    assert not w.puppets["hand.left"].velocity.any()
    w.frame(1 / 60, {"left": ((0.5, 0.2, 0.3), rot)})
    assert left.present and not w.puppets["hand.left"].velocity.any()   # arriving: no jump


def _z_turn(deg: float) -> np.ndarray:
    th = math.radians(deg)
    return np.array([[math.cos(th), -math.sin(th), 0], [math.sin(th), math.cos(th), 0],
                     [0, 0, 1]])


@pytest.mark.parametrize(("first", "second", "spin"), [
    # a 0.05 rad turn a frame is 3 rad/s
    (_rot3(W.qexp([0.0, 0.0, 0.0])), _rot3(W.qexp([0.0, 0.05, 0.0])), (0.0, 3.0, 0.0)),
    # 240 then 241 degrees about z: quat_of hands back opposite signs, and the spin is the
    # one degree's, not nearly a whole turn's
    (_z_turn(240.0), _z_turn(241.0), (0.0, 0.0, math.radians(1.0) * 60)),
])
def test_a_palms_spin_is_read_frame_to_frame_the_short_way(first, second, spin):
    w = placed()
    w.frame(1 / 60, {"right": ((0, 0, 0), first)})
    w.frame(1 / 60, {"right": ((0, 0, 0), second)})
    assert np.allclose(w.puppets["hand.right"].spin, spin)


def test_no_tracker_reads_no_palm():
    assert app.palms_in_world(None) == {}
    assert app.palms_in_world(GH.Ghost(ctx=None)) == {}
