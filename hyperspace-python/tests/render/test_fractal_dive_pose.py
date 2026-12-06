"""A fractal's dive on its shape's pose: the space's own turn apart from the
orientation params a route holds, the place along z a climb out gives back,
and the coordinates a dive owns cleared when it is given up."""

from __future__ import annotations

import math
from types import SimpleNamespace

import numpy as np
import pytest
from support.undo import boot, frames, settle

from hyperspace import app, fractal, geometry, shapeframe
from hyperspace import world as W
from hyperspace.library import LOADABLE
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


def test_a_reloaded_dive_climbs_to_the_top_where_it_was_found(tmp_path):
    r = boot(tmp_path / "home")
    s = _dived_4d(r)
    assert s.dive.to_json("Sierpinski 5-cell")["home_z"] == pytest.approx(-1.0)
    r.loaded_patch.save_as("Deep")
    r.reg["shape.1.reset"].fire()
    r.lib.load(LOADABLE, "Deep")
    s = shape_of(r.view)
    assert s.dive.inside and s.depth != pytest.approx(-1.0)
    r.reg["shape.1.frac_top"].fire()
    assert s.depth == pytest.approx(-1.0)
    # a dive saved with no home along z climbs out with z where it stands
    d = fractal.Dive()
    doc = {"shape": "Sierpinski 5-cell", "path": [1], "w": 0.0, "shift": [0.0] * 3}
    assert d.from_json(doc, "Sierpinski 5-cell") == "" and d.home_z is None
    assert d.from_json({**doc, "home_z": "deep"}, "Sierpinski 5-cell") and not d.path


def test_climbing_out_keeps_the_spaces_turn_through_the_grips_homing():
    s = ShapeState.at(form=geometry.shape_index("Menger sponge"), zoom=1.3)
    s.playing = False
    R = W.rot3(W.qexp([0.2, -0.4, 0.3]))
    off = np.eye(4)
    off[:3, :3] = R
    fractal.go_inside(s, None, off)
    before = fractal.turn(s)
    out = fractal.go_outside(s, None)
    assert np.allclose(out[:3, :3], np.eye(3))          # the offset handed back a move alone
    assert np.allclose(fractal.dive_turn(s), R) and np.allclose(fractal.turn(s), before)
    # the grip off: its homing springs the object's offset to the identity,
    # and the space's turn is still drawn
    wd = W.World.default()
    wd.sync({"shape.1": s.pose})
    wd.to_object("shape.1", out, s.pose)
    wd.objects["shape.1"].offset = W.Pose()
    assert shapeframe.drawn_offset(s, wd, "shape.1") is None
    assert np.allclose(fractal.turn(s), before)


def test_undoing_a_load_puts_back_the_spaces_turn_and_an_edit_mid_dive_does_not(tmp_path):
    r = boot(tmp_path / "home")
    s = _inside(r)
    A, B = W.rot3(W.qexp([0.3, 0.0, 0.0])), W.rot3(W.qexp([0.0, 0.0, -0.5]))
    s.dive.path[:] = [2]
    s.dive_turn = A
    r.loaded_patch.save_as("AAA")
    s.dive_turn = B
    r.loaded_patch.save_as("BBB")
    settle(r)
    r.undo.clear()
    r.lib.load(LOADABLE, "AAA")
    settle(r)
    assert np.allclose(shape_of(r.view).dive_turn, A)
    r.lib.load(LOADABLE, "BBB")
    settle(r)
    assert np.allclose(shape_of(r.view).dive_turn, B)
    assert r.undo.undo()
    assert np.allclose(shape_of(r.view).dive_turn, A)
    assert r.undo.redo()
    assert np.allclose(shape_of(r.view).dive_turn, B)
    # mid-dive: the grip turns the space, then an unrelated edit is undone
    settle(r)
    r.reg["shape.1.bright"].set(0.5)
    settle(r)
    grip = W.rot3(W.qexp([0.0, 0.6, 0.0]))
    shape_of(r.view).dive_turn = grip
    assert r.undo.undo()
    assert np.allclose(shape_of(r.view).dive_turn, grip)
