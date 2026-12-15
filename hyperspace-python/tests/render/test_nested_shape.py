"""A shape node's Nest: a 3D shape drawn as levels of itself, each as large
as fits its parent, through a dive and a spin that never jump."""

from __future__ import annotations

import itertools
import math

import numpy as np
import pytest

from hyperspace import nest, shapeframe
from hyperspace.geometry import shape_index as ix
from hyperspace.geometry import shape_model
from hyperspace.ladder import Ladder
from hyperspace.view import SHAPE, ShapeState, ViewState

I3 = np.eye(3)
UP = np.array([0.0, 1.0, 0.0])


def state(form: str, other: str | None = None, **fields) -> ShapeState:
    s = ShapeState(form=ix(form), nest=True, nest_fit=nest.TOUCHING, **fields)
    if other is not None:
        s.nest_with = ix(other) + 1
    return s


@pytest.mark.parametrize("parent,child,twist,want", [
    ("Cube", "Octahedron", 0.0, 1 / math.sqrt(3)),         # corners on the faces' middles
    ("Octahedron", "Cube", 0.0, 1 / math.sqrt(3)),
    ("Tetrahedron", "Tetrahedron", 90.0, 1 / 3),            # its dual
    ("Icosahedron", "Dodecahedron", 0.0, 0.7946544722917661),
    ("Dodecahedron", "Icosahedron", 90.0, 0.7946544722917661),
    ("Dodecahedron", "Cube", 0.0, 1.0),                      # eight of its own corners
    ("Octahedron", "Icosahedron", 0.0, 0.7265425280053609),  # corners on its edges
])
def test_touching_is_the_largest_copy_inside_the_parents_faces(parent, child, twist, want):
    turn = nest.about(UP, math.radians(twist))
    assert nest.ratio(ix(parent), ix(child), turn, nest.TOUCHING) == pytest.approx(want)


def test_insphere_is_one_size_whatever_the_turn():
    for deg in (0.0, 17.0, 90.0):
        got = nest.ratio(ix("Cube"), ix("Cube"), nest.about(UP, math.radians(deg)), nest.INSPHERE)
        assert got == pytest.approx(1 / math.sqrt(3))


def test_only_a_3d_shape_built_once_nests():
    assert nest.nests(ix("Cube")) and nest.nests(ix("Moravian star"))
    for name in ("Tesseract", "Menger sponge", "Mysterium Cosmographicum"):
        assert not nest.nests(ix(name))
    s = state("Cube", "Tesseract")
    assert nest.other_of(s, s.form) == s.form           # reads as itself


def test_with_the_nest_off_the_shape_is_drawn_as_it_always_was():
    s = ShapeState(form=ix("Cube"))
    assert not s.nest
    sf = shapeframe.frame(s, 400, 300)
    P, w4, _ = shape_model(s.form, s.spin_matrix, s.turn(), d4=s.depth4)
    assert np.array_equal(sf.P, P) and np.array_equal(sf.w4, w4)
    s.nest = True
    assert len(shapeframe.frame(s, 400, 300).P) > len(P)
    four = ShapeState(form=ix("Tesseract"), nest=True)      # a 4D shape has no nest
    assert len(shapeframe.frame(four, 400, 300).P) == 16


def test_at_rest_the_first_level_is_the_shape_and_each_level_in_is_the_ratio_smaller():
    s = state("Cube", "Octahedron")
    lv = nest.levels(s, s.form)
    assert lv[0].form == ix("Cube") and lv[0].size == 1.0 and lv[0].weight == 1.0
    assert np.array_equal(lv[0].turn, I3)
    assert [x.form for x in lv[:4]] == [ix("Cube"), ix("Octahedron")] * 2
    for a, b in itertools.pairwise(lv):
        assert b.size / a.size == pytest.approx(1 / math.sqrt(3))
    assert lv[-1].size >= nest.SIZE_IN and len(lv) < nest.LEVELS


def test_the_frames_geometry_is_every_level_in_order():
    s = state("Cube", "Octahedron", faces=True)
    lv, g = nest.levels(s, s.form), nest.geometry_of(s, s.form)
    assert g["n"] == sum(8 if x.form == ix("Cube") else 6 for x in lv) == len(g["V"])
    assert g["m"] == 12 * len(lv) == len(g["E"]) and g["E"].max() < g["n"]
    assert np.linalg.norm(g["V"][:8], axis=1) == pytest.approx(1.0)
    assert np.linalg.norm(g["V"][8:14], axis=1) == pytest.approx(1 / math.sqrt(3))
    assert len(g["tris"]) == len(g["tri_uv"]) == len(g["tri_alpha"])
    assert g["tris"][:, :3].max() < g["n"]
    for key in ("e_alpha", "e_width", "e_m"):
        assert len(g["style"][key]) == g["m"]


def test_a_level_larger_than_the_shape_fades_out_before_it_is_dropped():
    s = state("Cube", "Octahedron")
    s.nest_clock.depth = 0.5
    lv = nest.levels(s, s.form)
    assert 1.0 < lv[0].size < nest.SIZE_OUT and 0.0 < lv[0].weight < 1.0
    assert all(0.0 <= x.weight <= 1.0 for x in lv)
    s.nest_clock.depth = 0.999                             # the root itself past the fade
    s2 = state("Tetrahedron", nest_twist=90.0)
    s2.nest_clock.depth = 0.999
    assert nest.levels(s2, s2.form)[0].size < nest.SIZE_OUT


def seen(s) -> list[nest.Level]:
    return [x for x in nest.levels(s, s.form) if 0.05 <= x.size <= 1.0]


@pytest.mark.parametrize("spins", [nest.COUNTER, nest.INCREMENTED])
def test_two_levels_further_in_is_the_same_picture_turned_as_one(spins):
    """Each level then stands where the level two outside it stood: the same
    sizes, and every level turned from the first as before."""
    s = state("Cube", "Octahedron", nest_twist=23.0, nest_axis=2, nest_spins=spins)
    s.nest_clock.advance(0.37, 1.0, s.nest_twist, 0.21)
    before = seen(s)
    s.nest_clock.advance(1.0, 2.0, s.nest_twist, 0.0)
    after = seen(s)
    assert len(before) == len(after) > 3
    for a, b in zip(before, after, strict=True):
        assert a.form == b.form and a.size == pytest.approx(b.size)
        assert np.allclose(a.turn @ before[0].turn.T, b.turn @ after[0].turn.T, atol=1e-9)


@pytest.mark.parametrize("spins", [nest.COUNTER, nest.INCREMENTED])
@pytest.mark.parametrize("fit", [nest.TOUCHING, nest.INSPHERE])
def test_no_level_jumps_through_the_dive_passing_levels_and_the_spin_wrapping(spins, fit):
    """A frame on, every level the eye can see was there the frame before,
    all but the same size and turn."""
    s = state("Cube", "Octahedron", nest_twist=11.0, nest_axis=1, nest_spins=spins,
              nest_dive=2.0, nest_spin=0.9)
    s.nest_fit = fit
    # touching, a level's size follows the spin, the faster the deeper it is:
    # a finer step shows the same unbroken motion
    hz, frames = (2000.0, 3000) if fit == nest.TOUCHING else (240.0, 700)
    last = seen(s)
    for _ in range(frames):
        s.integrate(1.0 / hz)
        now = seen(s)
        for b in now:
            if b.size < 0.06 or b.size > 0.97:      # just come into the band
                continue
            assert any(a.form == b.form and abs(a.size / b.size - 1.0) < 0.03
                       and np.abs(a.turn - b.turn).max() < 0.12 for a in last)
        last = now
    assert s.nest_clock.depth < nest.PERIOD and s.nest_clock.spin < 1.0


def test_the_ladder_keeps_every_phase_in_its_period():
    c = Ladder()
    for _ in range(500):
        c.advance(0.05, -3.1, 170.0, -0.9)
        assert 0.0 <= c.depth < 2.0 and 0.0 <= c.turn < 360.0
        assert 0.0 <= c.spin < 1.0 and 0.0 <= c.carry < 1.0
    assert c.root in (0, 1) and 0.0 <= c.toward < 1.0


def test_the_nests_phases_move_only_while_it_is_on_and_whether_or_not_the_spin_plays():
    s = ShapeState(form=ix("Cube"), playing=False)
    s.integrate(1.0)
    assert s.nest_clock.depth == 0.0
    s.nest = True
    s.integrate(1.0)
    assert s.nest_clock.depth == pytest.approx(s.nest_dive)


def test_a_nested_shape_draws_through_the_renderer_with_its_faces(ctx):
    from hyperspace.render import render_offscreen
    v = ViewState()
    sh = v.nodes[SHAPE]
    sh.form = ix("Cube")
    plain = render_offscreen(v, 240, 180, ctx=ctx)
    sh.nest, sh.nest_with = True, ix("Octahedron") + 1
    nested = render_offscreen(v, 240, 180, ctx=ctx)
    assert ctx.error == "GL_NO_ERROR"
    assert (nested.astype(int) - plain).clip(0).sum() > 10_000     # the levels inside add light
    sh.faces = True
    with_faces = render_offscreen(v, 240, 180, ctx=ctx)
    assert ctx.error == "GL_NO_ERROR" and not np.array_equal(with_faces, nested)
