"""The intersection: where a plane cuts the shape wired into it, as a mask
(`graph.IntersectNode`, `intersect`, `masks.MaskPasses.parity`).

The shape's surface as it is drawn is moved into the plane's frame and filled
by parity, so a closed solid's cut is its cross-section: a cube's square face
on, its hexagon square to its long diagonal; a fractal shape is cut as its
cells, and touching cells' shared faces cancel.
"""

from __future__ import annotations

import math

import numpy as np
from support.graph_resize import FACTORY_FRAME
from support.graph_wired import wired

from hyperspace import geometry, intersect
from hyperspace import graph as G
from hyperspace.outputs import OutputDraw, Switches
from hyperspace.view import SHAPE, IntersectState, ShapeState, ViewState

INTERSECT = {"kind": "intersect"}
CUT = {"kind": "cut"}
SIZE = (120, 120)
OUT = [(SHAPE, "intersect.1.geometry"), ("intersect.1", "output.2.image")]
# the corner facing: the long diagonal (1, 1, 1) turned onto the eye
CORNER = {"tilt": math.degrees(math.atan(1 / math.sqrt(2))), "turn": -45.0}


def _form(name: str) -> int:
    return next(i for i, f in enumerate(geometry.SHAPES) if f.name == name)


def _spec(*pairs, nodes=(INTERSECT,)):
    spec = G.read_graph(wired(*pairs, *FACTORY_FRAME, nodes=list(nodes)))
    assert not spec.notes, spec.notes
    return spec


def _renderer(ctx, pairs=OUT, nodes=(INTERSECT,)):
    from hyperspace.render import Renderer

    r = Renderer(ctx)
    r.wiring = _spec(*pairs, nodes=nodes).wiring()
    return r


def _s(form="Cube", **kw):
    still = ShapeState(form=_form(form), playing=False, lines=False, points=False)
    return ViewState(nodes={SHAPE: still, "intersect.1": IntersectState(**kw)})


def _mask(ctx, s, pairs=OUT, nodes=(INTERSECT,)):
    r = _renderer(ctx, pairs, nodes)
    vs = [OutputDraw(Switches(), SIZE, target=ctx.framebuffer(
        color_attachments=[ctx.renderbuffer(SIZE, 4)])) for _ in range(2)]
    r.draw_outputs(s, *SIZE, 1.0, vs, t_now=2.0)
    assert ctx.error == "GL_NO_ERROR"
    keys = [k for k in r._frames if isinstance(k, tuple) and k[0] == "intersect.1#mask"]
    assert len(keys) == 1, keys
    tex = r._frames[keys[0]][0]
    w, h = tex.size
    m = np.frombuffer(tex.read(), np.uint8).reshape(h, w).astype(int)
    node = next(n for n in r._graph.order if isinstance(n, G.IntersectNode))
    return m, node


def _at(m, x, y):
    """The mask at (x, y), −1 … 1 from the middle, y up (first row bottom)."""
    h, w = m.shape
    return m[int((0.5 + 0.5 * y) * (h - 1) + 0.5), int((0.5 + 0.5 * x) * (w - 1) + 0.5)]


def test_a_cube_cut_through_its_middle_face_on_is_a_square(ctx):
    m, node = _mask(ctx, _s())
    assert node.refused == "" and node.said == "slice +0.00"
    # the cube's half side against its reach (half its long diagonal), × FILL
    side = intersect.FILL / math.sqrt(3)
    assert _at(m, 0, 0) == 255
    assert _at(m, 0.9 * side, 0.9 * side) == 255
    assert _at(m, 1.1 * side, 0) == 0 and _at(m, 0, -1.1 * side) == 0
    share = (m / 255).mean()
    assert abs(share - side * side) < 0.03


def test_square_to_its_long_diagonal_the_cubes_middle_cut_is_a_hexagon(ctx):
    square = (_mask(ctx, _s())[0] / 255).mean()
    m, _ = _mask(ctx, _s(**CORNER))
    hexagon = (m / 255).mean()
    # a cube's middle cut across its diagonal: 3√3/4 of a face
    assert abs(hexagon / square - 3 * math.sqrt(3) / 4) < 0.03
    r = 0.6 * intersect.FILL
    ring = [_at(m, r * math.cos(a), r * math.sin(a)) for a in np.radians(np.arange(0, 360, 60))]
    assert len(set(ring)) == 1


def test_the_cut_shrinks_to_nothing_at_either_end_and_inverts(ctx):
    whole = _mask(ctx, _s(**CORNER))[0].sum()
    for end in (-0.99, 0.99):
        assert _mask(ctx, _s(slice=end, **CORNER))[0].sum() < 0.01 * whole
    m, node = _mask(ctx, _s(invert=True))
    assert _at(m, 0, 0) == 0 and _at(m, 0.95, 0.95) == 255 and "inverted" in node.said


def test_at_either_end_a_cube_face_on_is_its_whole_face(ctx):
    """The plane at ±1 lies on a face; it is kept just inside, so both ends
    show the whole square alike."""
    middle = (_mask(ctx, _s())[0] / 255).mean()
    for end in (-1.0, 1.0):
        assert abs((_mask(ctx, _s(slice=end))[0] / 255).mean() - middle) < 0.01


def test_a_fractals_surface_is_made_only_for_its_mask(ctx, monkeypatch):
    """Saying what the node does costs a fractal nothing: its cells are made
    once a frame, for the mask a consumer pulls."""
    made = []
    real = intersect.surface
    monkeypatch.setattr(intersect, "surface", lambda *a, **k: made.append(1) or real(*a, **k))
    _mask(ctx, _s("Menger sponge", depth=2))
    assert len(made) == 1


def test_a_menger_sponge_is_cut_as_its_cells(ctx):
    """Face on through its middle, one carving deep: the four corner ninths
    of the face's square pass, the cross between them does not (its middle
    and edge cubes are gone; shared faces of the cubes left cancel)."""
    m, _ = _mask(ctx, _s("Menger sponge", depth=1))
    third = intersect.FILL / math.sqrt(3) * 2 / 3
    for sx in (-1, 1):
        for sy in (-1, 1):
            assert _at(m, sx * third, sy * third) == 255
    assert _at(m, 0, 0) == 0 and _at(m, third, 0) == 0
    star, _ = _mask(ctx, _s("Menger sponge", depth=3, **CORNER))
    assert _at(star, 0, 0) == 0 and 0.1 < (star / 255).mean() < 0.5


def test_with_no_shape_or_no_faces_it_passes_nothing_and_says_why(ctx):
    m, node = _mask(ctx, _s(), pairs=[("intersect.1", "output.2.image")])
    assert m.max() == 0 and node.said == G.INTERSECT_UNWIRED
    curve = next(f.name for f in geometry.SHAPES if not len(intersect.surface(
        ShapeState(form=_form(f.name), playing=False), 1)[1]))
    m, node = _mask(ctx, _s(curve))
    assert m.max() == 0 and node.said == G.INTERSECT_NO_FACES.format(shape=SHAPE)


def test_an_intersection_round_trips_and_takes_only_a_shape():
    spec = _spec((SHAPE, "intersect.1.geometry"), ("channel.a", "cut.1.image"),
                 ("intersect.1", "cut.1.mask"), ("cut.1", "output.2.image"),
                 nodes=(INTERSECT, CUT))
    assert spec.intersects == (G.IntersectAt(1),)
    assert {"kind": "intersect"} in spec.to_json()["nodes"]
    assert G.IntersectAt(2).to_json() == {"kind": "intersect", "instance": 2}
    assert G.read_graph(spec.to_json()).intersects == spec.intersects
    bad = G.read_graph(wired(("hands.1", "intersect.1.geometry"),
                             ("intersect.1", "output.2.image"), *FACTORY_FRAME,
                             nodes=[INTERSECT]))
    took = G.INTERSECT_TAKES_SHAPE.format(dst="intersect.1.geometry")
    assert bad.notes == (f"wire hands.1 → intersect.1.geometry — {took}",)


def test_the_plane_spans_only_the_corners_on_a_face(ctx):
    """A compound shape's wire-only layers reach past its faces; the plane's
    ends and the fit are the faces' alone, so slice 0.75 still cuts it."""
    name = "Mysterium Cosmographicum"
    sh = ShapeState(form=_form(name), playing=False)
    P, tris = intersect.surface(sh, 1)
    assert len(P) == len(np.unique(tris)) and tris.max() == len(P) - 1
    assert _mask(ctx, _s(name, slice=0.75))[0].max() == 255


def test_a_fractals_cells_are_cut_fewer_carvings_deep_past_the_triangle_budget():
    sponge = ShapeState(form=_form("Menger sponge"), playing=False)
    one = intersect.surface(sponge, 1)[1]
    assert len(one) == 20 * 12
    deep = intersect.surface(sponge, 5)[1]
    assert len(deep) <= intersect.MOST_TRIANGLES
    assert len(deep) == 20 ** 3 * 12             # four carvings pass the budget; three do not
