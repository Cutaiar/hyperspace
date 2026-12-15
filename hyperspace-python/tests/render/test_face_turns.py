"""Upright faces (`shape.1.face_turn`): each face's uvs turned so its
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


def _held(*steps, settle=0.15):
    """A `FaceTurns` stepped through `steps`: (t, theta, mirror, vis) each,
    every face seen; the last step's (theta, mirror)."""
    from hyperspace.render import FaceTurns

    ft, out = FaceTurns(), None
    for t, theta, mirror, vis in steps:
        theta = np.asarray(theta, float)
        out = ft.step("shape", t, theta, np.asarray(mirror, bool), np.ones(len(theta), bool),
                      np.asarray(vis, float), settle)
    return out


def test_the_hand_off_starts_upright():
    theta, mirror = _held((0.0, [0.3, -1.2], [False, True], [1.0, 0.2]))
    np.testing.assert_allclose(theta, [0.3, -1.2])
    np.testing.assert_array_equal(mirror, [False, True])


def test_the_front_face_keeps_its_turn():
    """The face seen most keeps the turn it had however its upright moves:
    its picture stays fixed to it."""
    theta, _ = _held((0.0, [0.3, 0.0], [False, False], [1.0, 0.1]),
                     *((k / 30, [0.3 + 0.02 * k, 0.0], [False, False], [1.0, 0.1])
                       for k in range(1, 30)))
    assert theta[0] == pytest.approx(0.3)


def test_a_hidden_face_turns_to_match_the_front():
    """A face far behind the front comes to the front face's offset from
    upright, so it arrives showing the picture the front shows."""
    front, hidden = 0.3, -1.0
    steps = [(0.0, [front, hidden], [False, False], [1.0, 0.1])]
    for k in range(1, 91):         # the front's upright moves on, its offset to 0.6, then stops
        steps.append((k / 30, [front - 0.01 * min(k, 60), hidden], [False, False], [1.0, 0.1]))
    theta, _ = _held(*steps)
    offset_front = theta[0] - (front - 0.6)
    assert theta[1] - hidden == pytest.approx(offset_front, abs=0.02)


def test_a_second_pose_at_the_same_time_gets_the_same_turns():
    first = (0.0, [0.0, 0.0], [False, False], [1.0, 0.1])
    a = _held(first, (0.5, [0.0, 1.0], [False, False], [1.0, 0.1]))
    b = _held(first, (0.5, [0.0, 1.0], [False, False], [1.0, 0.1]),
              (0.5, [0.4, -1.0], [False, False], [1.0, 0.1]))
    np.testing.assert_allclose(a[0], b[0])


def test_a_hidden_face_takes_up_the_way_round_it_is_seen():
    _, mirror = _held((0.0, [0.0, 0.0], [False, False], [1.0, 0.1]),
                      (1 / 30, [0.0, 0.5], [False, True], [1.0, 0.1]))
    assert mirror[1]
    assert not mirror[0]


def test_new_faces_start_again():
    from hyperspace.render import FaceTurns

    ft = FaceTurns()
    seen = np.ones(2, bool)
    ft.step("a", 0.0, np.array([0.0, 0.0]), np.zeros(2, bool), seen, np.array([1.0, 0.1]), 0.15)
    theta, _ = ft.step("b", 1.0, np.array([0.7, -0.7]), np.zeros(2, bool), seen,
                       np.array([1.0, 0.1]), 0.15)
    np.testing.assert_allclose(theta, [0.7, -0.7])


def test_see_through_faces_are_seen_by_their_cue():
    from hyperspace.render import handoff_seen

    np.testing.assert_allclose(handoff_seen(np.array([0.2, 0.8]), np.array([50, 0]), 0.0),
                               [0.25, 1.0])
    np.testing.assert_allclose(handoff_seen(np.array([0.2, 0.8]), None, 1.0), [0.25, 1.0])


def test_opaque_faces_are_seen_by_what_they_cover():
    """Fully opaque: a face is held as fully seen from HANDOFF_COVER_SEEN of
    the most-covering face's pixels, and a face with none is not seen at
    all, whatever its cue."""
    from hyperspace.render import HANDOFF_COVER_SEEN, handoff_seen

    cover = np.array([1000, int(1000 * HANDOFF_COVER_SEEN), 0, int(500 * HANDOFF_COVER_SEEN)])
    np.testing.assert_allclose(handoff_seen(np.array([0.1, 0.1, 1.0, 0.1]), cover, 1.0),
                               [1.0, 1.0, 0.0, 0.5])


def test_half_opaque_faces_mix_the_two():
    from hyperspace.render import handoff_seen

    np.testing.assert_allclose(handoff_seen(np.array([1.0, 0.0]), np.array([0, 100]), 0.5),
                               [0.5, 0.5])


def _quad(fid: float, half: float, z: float) -> list[list[float]]:
    """A square of face `fid`, `half` wide each way, at clip depth `z`, as
    two triangles of face-buffer rows (render.FACE_FORMAT)."""
    c = [(-half, -half), (half, -half), (half, half), (-half, half)]
    return [[x, y, z, 1.0, 0.5, 0.5, 1.0, fid, 1.0] for k in (0, 1, 2, 0, 2, 3)
            for x, y in [c[k]]]


def test_the_id_pass_counts_what_each_face_covers():
    """Face 1 in front of the middle of face 0: face 1 is all its own
    square, face 0 the rest of the target."""
    moderngl = pytest.importorskip("moderngl")
    from hyperspace.render import FACE_ID_LAG, FACE_ID_PX, FaceIds

    ctx = moderngl.create_context(standalone=True)
    rows = np.array(_quad(0.0, 1.0, 0.5) + _quad(1.0, 0.5, -0.5), dtype="f4")
    fbuf = ctx.buffer(rows.tobytes())
    ibuf = ctx.buffer(np.array([0, 0, 1, 1], dtype="f4").tobytes())
    eye = np.eye(4, dtype="f4").tobytes()
    ids = FaceIds(ctx, fbuf, ibuf)
    for _ in range(FACE_ID_LAG):
        ids.draw("shape.1", 2, (eye, eye), len(rows), 1)
    got = ids.counts("shape.1", 2)
    n = FACE_ID_PX * FACE_ID_PX
    assert got.sum() == n
    assert got[1] == pytest.approx(n / 4, rel=0.05)
    ids.release()
    ctx.release()


def test_the_id_pass_is_read_lag_draws_late_and_once():
    """A fill is read once FACE_ID_LAG fills wait, oldest first, each once;
    a fill drawn for another shape is dropped unread; a ring kept full
    without reading never grows past its buffers."""
    moderngl = pytest.importorskip("moderngl")
    from hyperspace.render import FACE_ID_LAG, FACE_ID_RING, FaceIds

    ctx = moderngl.create_context(standalone=True)
    rows = np.array(_quad(0.0, 1.0, 0.5), dtype="f4")
    fbuf = ctx.buffer(rows.tobytes())
    ibuf = ctx.buffer(np.array([0, 0, 1, 1], dtype="f4").tobytes())
    eye = np.eye(4, dtype="f4").tobytes()
    ids = FaceIds(ctx, fbuf, ibuf)

    def draw(whose="a"):
        ids.draw(whose, 1, (eye, eye), len(rows), 1)

    for _ in range(FACE_ID_LAG - 1):
        draw()
    assert ids.counts("a", 1) is None              # not yet LAG fills
    draw()
    assert ids.counts("a", 1) is not None
    assert ids.counts("a", 1) is None              # one left waiting
    draw("b")
    assert ids.counts("a", 1) is not None          # the older "a" fill
    draw()
    assert ids.counts("a", 1) is None              # the "b" fill, dropped
    for _ in range(3 * FACE_ID_RING):
        draw()
    assert len(ids.pending) == FACE_ID_RING
    ids.release()
    ctx.release()


def test_an_opaque_hand_off_draws_its_id_pass_and_leaves_the_frame_as_it_was():
    """Opaque faces in hand-off: each frame's pose reads the last frame's
    coverage and draws its own; the window and viewport are bound again
    after (`_fdraw` checks). See-through faces draw no id pass."""
    pytest.importorskip("moderngl")
    import moderngl as mgl

    from hyperspace.paramspec import HANDOFF_TURN
    from hyperspace.render import Renderer
    from hyperspace.view import SHAPE, shape_of
    from render._8 import _face_view, _fdraw

    ctx = mgl.create_context(standalone=True)
    for opacity, wants in ((1.0, True), (0.0, False)):
        s = _face_view()
        shape_of(s).face_turn = HANDOFF_TURN
        shape_of(s).faces_opacity = opacity
        r = Renderer(ctx)
        _fdraw(ctx, r, s, frames=3, spin=0.05)
        ids = r.__dict__.get("_face_ids")
        assert (ids is not None) == wants
        if wants:
            assert ids.pending and ids.pending[-1][0] == SHAPE
    ctx.release()
