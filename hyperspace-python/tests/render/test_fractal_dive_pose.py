"""A fractal's dive on its shape's pose: the space's own turn apart from the
orientation params a route holds, the place along z a climb out gives back,
and the coordinates a dive owns cleared when it is given up."""

from __future__ import annotations

import math
from types import SimpleNamespace

import numpy as np
import pytest
from support.undo import boot, frames

from hyperspace import app, fractal, geometry
from hyperspace import world as W
from hyperspace.routing import Binding
from hyperspace.view import ShapeState, shape_of

TURN_Y = "shape.1.orientation.y"


def _ry(a: float) -> np.ndarray:
    return W.rot3(W.qexp([0.0, a, 0.0]))


def _drawn(s) -> np.ndarray:
    """The view's turn as the walk draws it, 3×3 (column vectors), spin taken off."""
    S = s.spin_matrix(1.0, geometry.is_3d(s.form))
    M = fractal.turn(s).T @ np.linalg.inv(S)
    return M[:3, :3]


def _route(r, value: float) -> Binding:
    """A held hand on a position route: `TURN_Y` re-landed at `value` each frame."""
    b = Binding("hand:0", TURN_Y, "position", 1.0)
    r.table.add(b)
    r.hand = (value + math.pi) / (2.0 * math.pi)
    return b


def _frames(r, n: int) -> None:
    frames(r, n, hand=lambda t: [getattr(r, "hand", 0.5)] * 8)


def _inside(r, name="Menger sponge") -> ShapeState:
    r.reg["shape.1.form"].set(geometry.shape_index(name))
    s = shape_of(r.view)
    s.playing = False
    s.dive.inside = True
    return s


def test_a_grip_turn_inside_rides_on_a_routed_orientation(tmp_path):
    r = boot(tmp_path / "home")
    s = _inside(r)
    b = _route(r, 0.4)
    _frames(r, 2)
    fractal.fold_flight(s, r.reg, np.eye(4), 1, "shape.1")
    fractal.fold_flight(s, r.reg, W.Pose.turn3(W.qexp([0.0, 0.3, 0.0])).model3(), 1, "shape.1")
    for _ in range(5):
        _frames(r, 1)
        assert r.reg[TURN_Y].value == pytest.approx(0.4)
        assert np.allclose(_drawn(s), _ry(0.7), atol=1e-9)
    # the route let go: the orientation back at its base, the grip's turn kept
    r.table.remove(b)
    _frames(r, 2)
    assert r.reg[TURN_Y].value == pytest.approx(0.0)
    assert np.allclose(_drawn(s), _ry(0.3), atol=1e-9)


def test_a_whole_fractal_zoomed_back_keeps_its_place_along_z():
    s = ShapeState.at(form=geometry.shape_index("Menger sponge"), zoom=2.0)
    s.depth = -2.0
    while s.zoom > 1.0:
        s.zoom /= 1.05
        s.reroot()
    assert not s.dive.path and s.depth == -2.0
    # a dive and the climb back out: z comes home to where the dive found it
    for _ in range(80):
        s.zoom *= 1.1
        s.reroot()
    assert s.dive.path and s.depth != -2.0
    for _ in range(400):
        s.zoom /= 1.05
        s.reroot()
    assert not s.dive.path and s.depth == pytest.approx(-2.0)


def _dived_4d(r) -> ShapeState:
    r.reg["shape.1.form"].set(geometry.shape_index("Sierpinski 5-cell"))
    s = shape_of(r.view)
    s.playing = False
    r.reg["shape.1.position.z"].set(-1.0)
    s.zoom = 1.3
    for _ in range(80):
        s.zoom *= 1.12
        app._space(SimpleNamespace(view=r.view, world=None), r.reg)
        fractal.step(s, r.reg, None, sid="shape.1")
    assert s.dive.path and s.pose.position[3] != 0.0 and s.depth != -1.0
    return s


def test_reset_view_clears_the_dives_place(tmp_path):
    r = boot(tmp_path / "home")
    s = _dived_4d(r)
    r.reg["shape.1.reset"].fire()
    assert s.pose.position[3] == 0.0 and s.depth == 0.0 and not s.dive.path
    assert np.array_equal(fractal.dive_turn(s), np.eye(3))


def test_to_the_top_gives_back_the_place_the_dive_found(tmp_path):
    r = boot(tmp_path / "home")
    s = _dived_4d(r)
    r.reg["shape.1.frac_top"].fire()
    assert s.pose.position[3] == 0.0 and s.depth == pytest.approx(-1.0)
    assert not s.dive.path and s.zoom == 1.0


def test_another_shape_on_air_clears_the_place_along_w(tmp_path):
    r = boot(tmp_path / "home")
    s = _dived_4d(r)
    s.dive.inside = True
    r.reg["shape.1.form"].set(geometry.shape_index("Tesseract"))
    app._space(SimpleNamespace(view=r.view, world=None), r.reg)
    assert s.pose.position[3] == 0.0 and s.depth == pytest.approx(-1.0)
    assert not s.dive.inside and not s.dive.path
