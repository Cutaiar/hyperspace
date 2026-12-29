"""Pose and quaternion maths: compose, invert, apply, the 3D and 4D turns and the
quaternion helpers."""

from __future__ import annotations

import numpy as np
import pytest

from hyperspace import world as W

from ._1 import _rot3

RNG = np.random.default_rng(59)


def _unit_quat() -> np.ndarray:
    q = RNG.normal(size=4)
    return q / np.linalg.norm(q)


def _pose(general: bool = True) -> W.Pose:
    ql = _unit_quat()
    return W.Pose(RNG.normal(size=4) if general else np.r_[RNG.normal(size=3), 0.0],
                  ql, _unit_quat() if general else ql, float(RNG.uniform(0.3, 3.0)))


def test_a_pair_of_equal_quaternions_is_the_3d_turn_and_keeps_w():
    for _ in range(20):
        q = _unit_quat()
        p = W.Pose.turn3(q)
        pts = RNG.normal(size=(16, 4))
        out = p.turn(pts)
        assert np.allclose(out[:, :3], pts[:, :3] @ _rot3(q).T)
        assert np.allclose(out[:, 3], pts[:, 3])              # w stays where it was
        assert p.is_3d()
    assert not W.Pose(ql=_unit_quat(), qr=_unit_quat()).is_3d()


def test_the_4d_turn_is_orthonormal_and_agrees_with_ql_v_qr_bar():
    for _ in range(20):
        p = _pose()
        r = p.rotation4()
        assert np.allclose(r @ r.T, np.eye(4))
        assert np.linalg.det(r) == pytest.approx(1.0)
        for v in RNG.normal(size=(8, 4)):
            direct = W.qmul(W.qmul(p.ql, v), W.qconj(p.qr))
            assert np.allclose(p.rotation4() @ v, direct)
            assert np.allclose(p.apply(v), p.position + p.scale * direct)


def test_compose_and_inverse_round_trip():
    for _ in range(20):
        a, b = _pose(), _pose()
        pts = RNG.normal(size=(8, 4))
        assert np.allclose(a.compose(b).apply(pts), a.apply(b.apply(pts)))
        ident = a.compose(a.inverse())
        assert np.allclose(ident.apply(pts), pts)
        assert np.allclose(a.inverse().apply(a.apply(pts)), pts)


def test_the_3d_model_matrix_is_the_pose_on_x_y_z():
    for _ in range(10):
        p = _pose(general=False)
        pts = RNG.normal(size=(8, 3))
        hom = np.c_[pts, np.ones(8)] @ p.model3().T
        assert np.allclose(hom[:, :3], p.apply(pts)[:, :3])


def test_a_rotation_matrix_and_its_quaternion_round_trip():
    for _ in range(20):
        q = _unit_quat()
        back = W.quat_of(_rot3(q))
        assert np.allclose(back, q) or np.allclose(back, -q)
