"""Upright faces (`shape.1.face_upright`): each face's uvs turned so its
picture reads upright on screen, whichever way the face lies."""

from __future__ import annotations

import numpy as np
import pytest

from hyperspace.render import upright_uv

# a square face, two triangles, inside the unit circle about (0.5, 0.5)
SQUARE = np.array([[[0, 0], [1, 0], [1, 1]], [[0, 0], [1, 1], [0, 1]]], float) * 0.7 + 0.15


def _turn(th: float) -> np.ndarray:
    return np.array([[np.cos(th), -np.sin(th)], [np.sin(th), np.cos(th)]])


def _uv_to_screen(uv: np.ndarray, px: np.ndarray) -> np.ndarray:
    U = (uv[0, 1:] - uv[0, :1]).T
    S = (px[0, 1:] - px[0, :1]).T
    return S @ np.linalg.inv(U)


@pytest.mark.parametrize("mirror", [False, True])
@pytest.mark.parametrize("th", [-2.9, -1.4, 0.0, 0.9, 2.0, 3.1])
def test_a_turned_or_mirrored_face_reads_upright(th, mirror):
    """Whatever turn and mirror carry a face to the screen, the map from its
    new uvs to the screen has no turn and no mirror left: symmetric with a
    positive determinant."""
    M = _turn(th) @ np.diag([2.0, 1.3]) @ (np.diag([1.0, -1.0]) if mirror else np.eye(2))
    px = np.einsum("ij,tkj->tki", M, SQUARE) + 5.0
    J = _uv_to_screen(upright_uv(SQUARE, np.array([0, 0]), px), px)
    assert J[0, 1] == pytest.approx(J[1, 0], abs=1e-9)
    assert np.linalg.det(J) > 0
    assert J[0, 0] > 0 and J[1, 1] > 0


def test_faces_turn_on_their_own_and_stay_in_their_circle():
    """Two faces seen at different turns each come out upright, and every
    corner stays as far from (0.5, 0.5) as it was."""
    uv = np.concatenate([SQUARE, SQUARE])
    fid = np.array([0, 0, 1, 1])
    px = np.concatenate([np.einsum("ij,tkj->tki", _turn(0.7), SQUARE),
                         np.einsum("ij,tkj->tki", _turn(-2.2), SQUARE)])
    got = upright_uv(uv, fid, px)
    for f in (0, 1):
        J = _uv_to_screen(got[2 * f:2 * f + 2], px[2 * f:2 * f + 2])
        np.testing.assert_allclose(J, np.eye(2), atol=1e-9)
    np.testing.assert_allclose(np.linalg.norm(got - 0.5, axis=-1),
                               np.linalg.norm(uv - 0.5, axis=-1), atol=1e-12)


def test_a_face_behind_the_eye_keeps_its_uvs():
    px = np.full((2, 3, 2), np.nan)
    np.testing.assert_array_equal(upright_uv(SQUARE, np.array([0, 0]), px), SQUARE)
