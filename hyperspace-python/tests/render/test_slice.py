"""The Slice generator: a plane through a fractal solid. Its cuts are the
solid's own (a Menger sponge's middle cut square to the long diagonal is a
hexagon of six-pointed stars), they move with the plane as a solid's should,
and Depth fades each carving in."""

from __future__ import annotations

import numpy as np
import pytest

from hyperspace.fx import FxChain, FxState

moderngl = pytest.importorskip("moderngl")

W, H = 240, 180
MENGER, TETRA, MOSELY, VICSEK, MENGER_4D = range(5)
CORNER, EDGE, FACE = range(3)
FIT = 1.6       # solid units a frame height at zoom 1 (`slice.glsl`)


def render(ctx, **values) -> np.ndarray:
    """The red channel, top row first."""
    st = FxState()
    st.values["slice.1"].update(on=True, **values)
    chain = FxChain(ctx, st)
    src = ctx.texture((W, H), 4, bytes(W * H * 4))
    out = ctx.framebuffer(color_attachments=[ctx.texture((W, H), 4)])
    chain.run_one("slice.1", src, out, 0.0, opaque=1)
    assert ctx.error == "GL_NO_ERROR" and st.errors == {}
    px = np.frombuffer(out.read(components=4), dtype=np.uint8).reshape(H, W, 4)[::-1, :, 0].copy()
    for o in (src, out, *out.color_attachments):
        o.release()
    return px


def at(px: np.ndarray, x: float, y: float) -> int:
    """The pixel at (x, y) in solid units from the middle, y up, at zoom 1."""
    return int(px[int(H * 0.5 - H * y / FIT), int(W * 0.5 + H * x / FIT)])


def test_the_menger_sponges_middle_cut_across_its_diagonal_is_six_fold(ctx):
    px = render(ctx, solid=MENGER, facing=CORNER, slice=0.0, depth=3)
    assert at(px, 0.0, 0.0) == 0                         # the big star's hole
    assert px.mean() > 20                                # and a lace round it
    turned = [at(px, 0.6 * np.cos(a), 0.6 * np.sin(a)) for a in np.radians(np.arange(0, 360, 60) + 30)]
    assert len(set(turned)) == 1                         # the same at each of the six


def test_the_cut_shrinks_to_nothing_at_either_end(ctx):
    middle = render(ctx, solid=MENGER, slice=0.0).astype(float).sum()
    for end in (-0.995, 0.995):
        assert render(ctx, solid=MENGER, slice=end).astype(float).sum() < 0.01 * middle


def test_opposite_cuts_of_the_sponge_are_each_others_half_turn(ctx):
    a = render(ctx, solid=MENGER, slice=-0.3, depth=2).astype(int)
    b = render(ctx, solid=MENGER, slice=0.3, depth=2).astype(int)
    # the sponge is symmetric through its centre, the picture's middle a
    # corner between four pixels
    assert a.mean() > 10
    assert np.abs(a - b[::-1, ::-1]).max() <= 1


def test_a_face_cut_through_the_middle_keeps_the_four_corner_squares(ctx):
    px = render(ctx, solid=MENGER, facing=FACE, slice=0.0, depth=1)
    for sx in (-1, 1):
        for sy in (-1, 1):
            assert at(px, sx / 3, sy / 3) == 255         # a corner ninth kept
    assert at(px, 0.0, 1 / 3) == 0                       # an edge ninth gone
    assert at(px, 0.0, 0.0) == 0                         # the middle gone
    assert at(px, 0.7, 0.0) == 0                         # outside the cube


def test_the_tetrahedrons_base_is_a_sierpinski_triangle(ctx):
    px = render(ctx, solid=TETRA, facing=CORNER, slice=-0.999, depth=4)
    assert at(px, 0.0, 0.0) == 0                         # the middle triangle gone
    assert px.mean() > 10


def test_a_fractional_depth_fades_the_next_carving_in(ctx):
    # the middle ninth of a face cut through the middle is the first carving's
    whole = at(render(ctx, solid=MENGER, facing=FACE, slice=0.0, depth=0), 0.0, 0.0)
    half = at(render(ctx, solid=MENGER, facing=FACE, slice=0.0, depth=0.5), 0.0, 0.0)
    gone = at(render(ctx, solid=MENGER, facing=FACE, slice=0.0, depth=1), 0.0, 0.0)
    assert whole == 255 and gone == 0
    assert abs(half - 128) <= 2


def test_holes_is_solids_negative_inside_the_solid(ctx):
    solid = render(ctx, solid=MOSELY, facing=CORNER, slice=0.0, depth=3).astype(int)
    holes = render(ctx, solid=MOSELY, facing=CORNER, slice=0.0, depth=3, style=2).astype(int)
    whole = render(ctx, solid=MOSELY, facing=CORNER, slice=0.0, depth=0).astype(int)
    inside = whole == 255
    assert np.abs(solid[inside] + holes[inside] - 255).max() <= 1
    assert holes[whole == 0].max() == 0


@pytest.mark.parametrize("solid", [MENGER, TETRA, MOSELY, VICSEK, MENGER_4D])
def test_every_solid_draws_something_somewhere(ctx, solid):
    best = max(render(ctx, solid=solid, facing=f, slice=s, w=0.2).mean()
               for f in (CORNER, EDGE, FACE) for s in (-0.5, 0.0, 0.4))
    assert best > 2


@pytest.mark.parametrize("solid", [MOSELY, VICSEK])
def test_slice_runs_end_to_end_of_a_solid_whose_corners_are_carved(ctx, solid):
    """Mosely's and Vicsek's corners are carved away, so the plane's ends are
    where their carved limit reaches, not the cube's corners."""
    for depth in (1, 3):
        for end in (-0.9, 0.9):
            assert render(ctx, solid=solid, facing=CORNER, slice=end, depth=depth).max() > 0


@pytest.mark.parametrize("solid", [MOSELY, VICSEK])
def test_between_two_depths_nothing_shows_that_neither_shows(ctx, solid):
    """A fractional Depth only fades the next carving's holes in: the plane
    holds still, so no pixel lights that both whole depths leave dark."""
    for facing, at in ((EDGE, 0.9), (CORNER, 0.6)):
        a = render(ctx, solid=solid, facing=facing, slice=at, depth=0).astype(int)
        b = render(ctx, solid=solid, facing=facing, slice=at, depth=1).astype(int)
        mid = render(ctx, solid=solid, facing=facing, slice=at, depth=0.5).astype(int)
        assert (mid <= np.maximum(a, b) + 1).all()


def test_a_portrait_picture_fits_the_widest_cut_across_its_width(ctx):
    st = FxState()
    st.values["slice.1"].update(on=True, solid=MENGER, facing=CORNER, slice=0.0, depth=2)
    chain = FxChain(ctx, st)
    w, h = 90, 160
    src = ctx.texture((w, h), 4, bytes(w * h * 4))
    out = ctx.framebuffer(color_attachments=[ctx.texture((w, h), 4)])
    chain.run_one("slice.1", src, out, 0.0, opaque=1)
    px = np.frombuffer(out.read(components=4), dtype=np.uint8).reshape(h, w, 4)[:, :, 0]
    assert px.max() == 255
    assert px[:, 0].max() == 0 and px[:, -1].max() == 0       # nothing cut off at the sides
    for o in (src, out, *out.color_attachments):
        o.release()
