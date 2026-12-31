"""The path morphs (wythoff, compatible, progressive) and the optimal
match: which pairs each joins, that each path starts as one shape and ends
as the other with its edges joined all the way, and that a pair a path
cannot join morphs as vertices."""

from __future__ import annotations

import numpy as np
import pytest

from hyperspace import geometry as G
from hyperspace import morph, morphmesh, morphpath, morphwythoff, shapeframe
from hyperspace.paramspec import (
    COMPATIBLE_MORPH,
    OPTIMAL_MORPH,
    PATH_MORPHS,
    PROGRESSIVE_MORPH,
    WYTHOFF_MORPH,
)
from hyperspace.view import SHAPE, ShapeState, ViewState

I = G.shape_index
ANG = [0.3, 0.1, 0.2, 0.4, 0.5, 0.6]
PAIRS = {
    WYTHOFF_MORPH: [("Cube", "Octahedron"), ("Dodecahedron", "Icosahedron"),
                    ("Tesseract", "24-cell"), ("5-cell", "Omnitruncated 5-cell"),
                    ("Tetrahedron", "Truncated octahedron")],
    COMPATIBLE_MORPH: [("Cube", "Octahedron"), ("Dodecahedron", "Icosahedron"),
                       ("Tetrahedron", "Cube"), ("Snub cube", "Rhombic triacontahedron")],
    PROGRESSIVE_MORPH: [("Cube", "Octahedron"), ("Tesseract", "24-cell"),
                        ("Tetrahedron", "Cube"), ("120-cell", "600-cell")],
}
CASES = [(mode, a, b) for mode, pairs in PAIRS.items() for a, b in pairs]


def _same_points(X: np.ndarray, Y: np.ndarray) -> bool:
    D = np.linalg.norm(X[:, None] - Y[None], axis=2)
    return len(X) == len(Y) and D.min(axis=1).max() < 1e-4 and D.min(axis=0).max() < 1e-4


def _lines_are_the_shapes(shape, i: int) -> bool:
    """Whether the lines a path shape draws (weight above 0) are shape i's
    edges: as long in all, and each on one of them (a path may draw an
    edge in pieces)."""
    V, E, ea, _ = shape
    E = np.asarray(E).reshape(-1, 2)[np.asarray(ea) > 0]
    Vi = np.asarray(G.geom(i)["V"], dtype=np.float64)
    Ei = np.asarray(G.geom(i)["E"]).reshape(-1, 2)
    a, b = Vi[Ei[:, 0]], Vi[Ei[:, 1]]
    for p, q in V[E]:
        for x in (p, q, (p + q) / 2):
            t = np.clip(np.einsum("ij,ij->i", x - a, b - a)
                        / np.einsum("ij,ij->i", b - a, b - a), 0, 1)
            if np.linalg.norm(a + (b - a) * t[:, None] - x, axis=1).min() > 1e-4:
                return False
    drawn = np.linalg.norm(V[E[:, 0]] - V[E[:, 1]], axis=1).sum()
    return bool(abs(drawn - np.linalg.norm(b - a, axis=1).sum()) < 1e-4 * drawn)


@pytest.mark.parametrize("mode, a, b", CASES)
def test_a_path_starts_as_one_shape_and_ends_as_the_other(mode, a, b):
    p = morphpath.build(mode, I(a), I(b))
    assert p is not None
    for u, i in ((0.0, I(a)), (1.0, I(b))):
        V, _, _, pa = shape = p.at(u)
        assert _same_points(V[pa > 0], np.asarray(G.geom(i)["V"], dtype=np.float64))
        assert _lines_are_the_shapes(shape, i)


@pytest.mark.parametrize("mode, a, b", CASES)
def test_every_edge_of_a_path_joins_two_of_its_points_all_the_way(mode, a, b):
    p = morphpath.build(mode, I(a), I(b))
    for u in np.linspace(0.0, 1.0, 13):
        V, E, ea, pa = p.at(float(u))
        E = np.asarray(E).reshape(-1, 2)
        assert len(ea) == len(E) and len(pa) == len(V)
        assert E.min() >= 0 and E.max() < len(V)
        assert np.isfinite(V).all()


@pytest.mark.parametrize("mode, a, b", [
    (WYTHOFF_MORPH, "Tetrahedron", "Cube"),         # no family makes both
    (WYTHOFF_MORPH, "Cube", "Tesseract"),           # 3D and 4D
    (COMPATIBLE_MORPH, "Tesseract", "24-cell"),     # 4D
    (COMPATIBLE_MORPH, "Cube", "Stella octangula"),  # not one convex body
    (PROGRESSIVE_MORPH, "Cube", "Tesseract"),       # 3D and 4D
])
def test_a_pair_a_path_cannot_join_has_no_path(mode, a, b):
    assert morphpath.build(mode, I(a), I(b)) is None


def test_the_wythoff_families_hold_the_catalogs_uniform_shapes():
    found = {G.SHAPES[i].name for i in range(len(G.SHAPES))
             if morphpath._plain(i) and morphwythoff.place(i)}
    assert {"Cube", "Octahedron", "Cuboctahedron", "Truncated octahedron",
            "Rhombicuboctahedron", "Tetrahedron", "Dodecahedron", "Icosahedron",
            "Icosidodecahedron", "Truncated icosahedron", "24-cell",
            "Truncated 24-cell", "Omnitruncated tesseract", "Omnitruncated 5-cell"} <= found
    assert "Stella octangula" not in found


def test_the_compatible_mesh_of_the_cube_and_octahedron_is_both():
    V = lambda n: np.asarray(G.geom(I(n))["V"], dtype=np.float64)[:, :3]
    E = lambda n: np.asarray(G.geom(I(n))["E"]).reshape(-1, 2)
    U, sub, kind = morphmesh.merged(V("Cube"), E("Cube"), V("Octahedron"), E("Octahedron"))
    assert (len(U), len(sub)) == (26, 48)
    assert (kind == 2).sum() == 12 and np.allclose(np.linalg.norm(U, axis=1), 1.0)


def test_the_least_travel_match_is_no_longer_than_the_greedy_one():
    rng = np.random.default_rng(3)
    for n, m in ((12, 12), (9, 20), (30, 7)):
        A, B = rng.normal(size=(n, 3)), rng.normal(size=(m, 3))
        D = morph.distances(A, B)
        ia, ib = morph.least_travel(A, B)
        ga, gb = morph.match(A, B)
        assert len(ia) == min(n, m) and len(set(ia)) == len(ia) and len(set(ib)) == len(ib)
        assert (D[ia, ib] ** 2).sum() <= (D[ga, gb] ** 2).sum() + 1e-9


def test_the_least_travel_match_is_the_optimal_one():
    rng = np.random.default_rng(5)
    A, B = rng.normal(size=(6, 3)), rng.normal(size=(6, 3))
    import itertools
    C = morph.distances(A, B) ** 2
    best = min(sum(C[i, p[i]] for i in range(6)) for p in itertools.permutations(range(6)))
    ia, ib = morph.least_travel(A, B)
    assert C[ia, ib].sum() == pytest.approx(best)


def _switched(src: int, dst: int, mode: int, age: float = 0.0) -> ShapeState:
    s = ShapeState.at(form=src, morph=True, morph_mode=mode, ang=ANG)
    s.integrate(1 / 60)
    s.form = dst
    s.integrate(1 / 60)
    if age:
        s.integrate(age)
    return s


@pytest.mark.parametrize("mode", PATH_MORPHS)
def test_a_path_morph_runs_its_span_and_ends(mode):
    s = _switched(I("Cube"), I("Octahedron"), mode)
    assert s.path is not None and s.swarm is None
    assert 0.0 < s.morph_path_u() < 1.0
    s.integrate(s.morph_time * s.path.span)
    assert s.path is None


def test_a_pair_a_path_cannot_join_morphs_as_vertices():
    s = _switched(I("Tetrahedron"), I("Cube"), WYTHOFF_MORPH)
    assert s.path is None and s.swarm is not None


def test_the_optimal_mode_runs_the_swarm():
    s = _switched(I("Cube"), I("Octahedron"), OPTIMAL_MORPH)
    assert s.path is None and s.swarm is not None


@pytest.mark.parametrize("mode", PATH_MORPHS)
def test_the_frame_is_the_path_while_one_runs(mode):
    s = _switched(I("Cube"), I("Octahedron"), mode, age=0.05)
    f = shapeframe.frame(s, 480, 320)
    V, E, _ea, _pa = s.path.at(s.morph_path_u())
    assert f.g["n"] == len(V) and f.g["m"] == len(np.asarray(E).reshape(-1, 2))
    assert len(f.faces()[0]) == 0


@pytest.mark.slow
@pytest.mark.parametrize("mode", PATH_MORPHS)
def test_a_path_morph_draws(ctx, mode):
    from hyperspace.render import render_offscreen

    st = _switched(I("Cube"), I("Octahedron"), mode, age=0.1)
    img = render_offscreen(ViewState(nodes={SHAPE: st}), 480, 320, ctx=ctx)
    assert ctx.error == "GL_NO_ERROR"
    assert img.max() > 0
