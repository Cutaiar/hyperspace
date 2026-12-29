"""A shape node's morph: when it starts and ends, and what the frame
between two shapes holds."""

from __future__ import annotations

import numpy as np
import pytest

from hyperspace import fractal, morph, shapeframe
from hyperspace import geometry as G
from hyperspace.paramspec import POINTS_MORPH, VERTICES_MORPH
from hyperspace.view import SHAPE, ShapeState, ViewState

CUBE = G.shape_index("Cube")
OCTA = G.shape_index("Octahedron")
TESSERACT = G.shape_index("Tesseract")
COMPOUND = next(i for i, s in enumerate(G.SHAPES) if s.family == "Compound shapes")
FRACTAL = next(i for i in range(len(G.SHAPES)) if fractal.spec_of(i) is not None)
WD, HT = 480, 320


def _switched(src: int, dst: int, *, morph: bool = True, age: float = 0.0,
              mode: int = POINTS_MORPH) -> ShapeState:
    """A shape on `src` switched to `dst`, then run for `age` seconds."""
    s = ShapeState.at(form=src, morph=morph, morph_mode=mode, ang=[0.3, 0.1, 0.2, 0.4, 0.5, 0.6])
    s.integrate(1 / 60)
    s.form = dst
    s.integrate(1 / 60)
    if age:
        s.integrate(age)
    return s


def test_the_ease_lands_on_its_ends_and_goes_most_of_the_way_early():
    assert shapeframe.ease_out(0.0) == pytest.approx(0.0)
    assert shapeframe.ease_out(1.0) == pytest.approx(1.0)
    assert shapeframe.ease_out(0.1) > 0.45
    q = np.linspace(0.0, 1.0, 50)
    assert np.all(np.diff(shapeframe.ease_out(q)) > 0)


def test_a_change_of_shape_morphs_only_while_the_switch_is_on():
    assert _switched(CUBE, OCTA, morph=False).morph_progress() is None
    s = _switched(CUBE, OCTA)
    assert s.morph_from == CUBE and s.morph_progress() == pytest.approx(0.0)


def test_the_first_shape_seen_does_not_morph_in():
    s = ShapeState.at(form=CUBE, morph=True)
    s.integrate(1 / 60)
    assert s.morph_progress() is None and s.swarm is None


def test_a_morph_runs_its_time_and_ends():
    s = _switched(CUBE, OCTA, age=0.2)
    assert s.morph_progress() == pytest.approx(0.2 / s.morph_time)
    s.integrate(s.morph_time)
    assert s.morph_progress() is None


def test_a_morph_runs_while_the_spin_is_stopped():
    s = ShapeState.at(form=CUBE, morph=True, morph_mode=POINTS_MORPH, playing=False)
    s.integrate(1 / 60)
    s.form = OCTA
    s.integrate(1 / 60)
    s.integrate(0.1)
    assert s.morph_progress() == pytest.approx(0.1 / s.morph_time)


def test_turning_the_switch_off_ends_a_morph():
    s = _switched(CUBE, OCTA, age=0.1)
    s.morph = False
    s.integrate(1 / 60)
    assert s.morph_progress() is None


def test_a_change_mid_morph_starts_afresh_from_where_it_was_heading():
    s = _switched(CUBE, OCTA, age=0.1)
    s.form = TESSERACT
    s.integrate(1 / 60)
    assert s.morph_from == OCTA and s.morph_progress() == pytest.approx(0.0)


@pytest.mark.parametrize("src, dst", [(CUBE, FRACTAL), (FRACTAL, CUBE)])
@pytest.mark.parametrize("mode", [POINTS_MORPH, VERTICES_MORPH])
def test_a_fractal_never_morphs(src, dst, mode):
    s = _switched(src, dst, mode=mode)
    assert s.morph_progress() is None and s.swarm is None


@pytest.mark.parametrize("src, dst", [(CUBE, OCTA), (CUBE, TESSERACT), (TESSERACT, COMPOUND)])
def test_the_morph_frame_starts_as_the_old_shape_and_ends_as_the_new(src, dst):
    s = _switched(src, dst)
    n = shapeframe.MORPH_POINTS
    sa, sb, _ = shapeframe._pairing(src, dst)
    fa = shapeframe.Fixed(src).frame(s, WD, HT)
    fb = shapeframe.Fixed(dst).frame(s, WD, HT)
    nb = len(fb.P)
    for p, on, off, home, cloud_lit in ((0.0, slice(n + nb, None), slice(n, n + nb), (fa, sa), 0.0),
                                        (1.0, slice(n, n + nb), slice(n + nb, None), (fb, sb), 0.0)):
        sf = shapeframe.Morph(src, dst, p).frame(s, WD, HT)
        st = sf.style
        assert len(sf.P) == len(sf.w4) == len(sf.pd) == len(st["p_alpha"]) == sf.g["n"]
        assert len(sf.g["E"]) == len(st["e_alpha"]) == sf.g["m"]
        assert np.all(st["p_alpha"][:n] == cloud_lit)
        assert not st["p_alpha"][off].any()
        assert st["p_alpha"][on].any()
        # every cloud point sits on its sample of the shape it is at
        assert np.allclose(sf.P[:n], shapeframe._at(*home)[0])
        tris, uv, _ = sf.faces()
        assert len(tris) == len(uv) and tris[:, :3].max() < len(sf.P)
        assert tris[:, 3].max() < len(st["f_alpha"])


def test_the_cloud_is_lit_and_on_its_way_mid_morph():
    s = _switched(CUBE, OCTA)
    n = shapeframe.MORPH_POINTS
    sa, sb, _ = shapeframe._pairing(CUBE, OCTA)
    a = shapeframe._at(shapeframe.Fixed(CUBE).frame(s, WD, HT), sa)[0]
    b = shapeframe._at(shapeframe.Fixed(OCTA).frame(s, WD, HT), sb)[0]
    sf = shapeframe.Morph(CUBE, OCTA, 0.4).frame(s, WD, HT)
    assert np.all(sf.style["p_alpha"][:n] > 0.5 * shapeframe.MORPH_WEIGHT)
    way = np.linalg.norm(sf.P[:n] - a, axis=1) / np.maximum(np.linalg.norm(b - a, axis=1), 1e-9)
    moved = np.linalg.norm(b - a, axis=1) > 1e-6
    assert np.all(way[moved] > 0.5) and np.all(way[moved] <= 1.0 + 1e-9)


def test_the_frame_is_the_morph_while_one_runs_and_the_shape_after():
    s = _switched(CUBE, OCTA, age=0.1)
    assert len(shapeframe.frame(s, WD, HT).P) > len(G.geom(OCTA)["V"])
    s.integrate(s.morph_time)
    assert shapeframe.frame(s, WD, HT).g is G.geom(OCTA)


def test_a_greedy_match_pairs_every_row_of_the_smaller_side_once():
    rng = np.random.default_rng(3)
    A, B = rng.normal(size=(7, 3)), rng.normal(size=(12, 3))
    for X, Y in ((A, B), (B, A)):
        ia, ib = morph.match(X, Y)
        assert len(ia) == len(ib) == 7
        assert len(set(ia)) == len(set(ib)) == 7
    # a set matched with itself pairs each row with itself
    ia, ib = morph.match(A, A)
    assert np.array_equal(ia, ib)


def _greedy_by_rounds(A: np.ndarray, B: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The matching `morph.match` promises, worked the plain way: each round
    over the whole table of the free rows' distances."""
    D = np.linalg.norm(A[:, None, :] - B[None, :, :], axis=2)
    fa, fb = np.arange(len(A)), np.arange(len(B))
    ia, ib = [], []
    while len(fa) and len(fb):
        sub = D[np.ix_(fa, fb)]
        near = sub.argmin(axis=1)
        order = np.argsort(sub[np.arange(len(fa)), near], kind="stable")
        _, first = np.unique(near[order], return_index=True)
        won = order[first]
        ia.append(fa[won])
        ib.append(fb[near[won]])
        fa, fb = np.delete(fa, won), np.delete(fb, near[won])
    if not ia:
        return np.zeros(0, np.int64), np.zeros(0, np.int64)
    return np.concatenate(ia), np.concatenate(ib)


def test_the_greedy_match_is_the_round_by_round_one_ties_and_all():
    rng = np.random.default_rng(11)
    for k in range(60):
        n, m = rng.integers(0, 120, 2)
        A, B = rng.normal(size=(n, 3)), rng.normal(size=(m, 3))
        if k % 2:
            # on a coarse grid, so many distances tie
            A, B = np.round(A * 2) / 2, np.round(B * 2) / 2
        got, want = morph.match(A, B), _greedy_by_rounds(A, B)
        assert np.array_equal(got[0], want[0]) and np.array_equal(got[1], want[1]), k
    for src, dst in ((CUBE, OCTA), (TESSERACT, G.shape_index("24-cell")),
                     (G.shape_index("120-cell"), G.shape_index("600-cell"))):
        A, B = G.shape_model(src, shapeframe._rest)[0], G.shape_model(dst, shapeframe._rest)[0]
        for X, Y in ((A, B), (B, A)):
            got, want = morph.match(X, Y), _greedy_by_rounds(X, Y)
            assert np.array_equal(got[0], want[0]) and np.array_equal(got[1], want[1])


def test_the_distances_are_the_norms_bit_for_bit():
    rng = np.random.default_rng(5)
    for n, m in ((1, 1), (7, 300), (500, 90), (0, 4)):
        A, B = rng.normal(size=(n, 3)) * 3, rng.normal(size=(m, 3))
        assert np.array_equal(morph.distances(A, B),
                              np.linalg.norm(A[:, None, :] - B[None, :, :], axis=2))


def test_a_vertices_morph_makes_no_faces_until_they_are_drawn():
    big = G.shape_index("600-cell")
    G._face_cache.pop(big, None)
    G._tri_cache.pop(big, None)
    shapeframe._form_weights.cache_clear()
    s = _switched(TESSERACT, big, mode=VERTICES_MORPH, age=0.05)
    sf = shapeframe.frame(s, WD, HT)
    assert big not in G._face_cache and big not in G._tri_cache
    assert "f_alpha" not in sf.style
    tris, uv, _ = sf.faces()
    assert len(tris) == len(uv) == len(G.face_triangles(big))
    assert tris[:, :3].max() < len(sf.P)


def _posed(s: ShapeState, i: int):
    return G.shape_model(i, s.spin_matrix, s.turn(), d4=s.depth4)


def test_a_vertices_morph_reuses_every_point_and_splits_off_the_rest():
    s = _switched(CUBE, TESSERACT, mode=VERTICES_MORPH)
    sw = s.swarm
    assert sw is not None and sw.form == TESSERACT
    assert len(sw.X) == G.geom(TESSERACT)["n"] and sw.held.all()
    assert sorted(sw.own) == list(range(len(sw.X)))


def test_a_vertices_morph_fades_out_the_points_left_over():
    s = _switched(TESSERACT, CUBE, mode=VERTICES_MORPH)
    sw = s.swarm
    assert len(sw.X) == G.geom(TESSERACT)["n"]
    assert sw.held.sum() == G.geom(CUBE)["n"]
    s.integrate(s.morph_time)
    assert s.swarm is None or len(s.swarm.X) < G.geom(TESSERACT)["n"]


def test_a_vertices_morph_joins_the_new_shapes_edges_on_its_points():
    s = _switched(CUBE, OCTA, mode=VERTICES_MORPH, age=0.05)
    sw = s.swarm
    sf = shapeframe.frame(s, WD, HT)
    E = np.asarray(G.geom(OCTA)["E"])
    assert np.array_equal(sf.g["E"][:len(E)], sw.own[E])
    assert np.array_equal(sf.P, sw.X)
    # the cube's edges ride along as the fading ghost
    assert len(sf.g["E"]) == len(E) + len(G.geom(CUBE)["E"])
    assert 0.0 < sf.style["e_alpha"][-1] < 1.0


def test_the_shape_left_fades_in_its_own_look():
    s = _switched(COMPOUND, CUBE, mode=VERTICES_MORPH, age=0.05)
    sw = s.swarm
    sf = shapeframe.frame(s, WD, HT)
    m = len(G.geom(CUBE)["E"])
    st = G.geom(COMPOUND)["style"]
    ge = sw.ghost_edges
    assert np.allclose(sf.style["e_rgb"][m:], st["e_rgb"][ge])
    assert np.allclose(sf.style["e_width"][m:], st["e_width"][ge])
    assert np.allclose(sf.style["e_alpha"][m:], st["e_alpha"][ge] * sw.ghost_w)


def test_a_vertices_morph_cues_a_3d_shape_on_its_depth_toward_a_turned_offset():
    import hyperspace.world as W

    s = _switched(CUBE, OCTA, mode=VERTICES_MORPH, age=0.05)
    off = W.Pose.turn3(W.qexp([0.2, -0.4, 0.3]), (0.3, -0.2, 0.5)).model3()
    sf = shapeframe.frame(s, WD, HT, off)
    assert np.allclose(sf.pd, s.swarm.X @ np.asarray(off)[2, :3])


def test_a_vertices_morph_turned_mid_flight_carries_on_from_where_its_points_are():
    s = _switched(CUBE, OCTA, mode=VERTICES_MORPH, age=0.08)
    before = s.swarm.X.copy()
    s.form = TESSERACT
    s.integrate(1e-9)
    # every point kept its place: the swarm bent, it did not restart
    assert np.allclose(s.swarm.X[:len(before)], before, atol=1e-6)
    assert s.swarm.form == TESSERACT and s.swarm.held[s.swarm.own].all()


def test_a_vertices_morph_settles_into_the_shape():
    s = _switched(CUBE, OCTA, mode=VERTICES_MORPH)
    for _ in range(int(2 * s.morph_time * 60)):
        s.integrate(1 / 60)
        if s.swarm is None:
            break
    assert s.swarm is None
    assert shapeframe.frame(s, WD, HT).g is G.geom(OCTA)


def test_the_vertices_morph_chases_the_shape_as_it_turns():
    s = _switched(CUBE, OCTA, mode=VERTICES_MORPH)
    s.integrate(0.05)
    P, _, _ = _posed(s, OCTA)
    sw = s.swarm
    far = np.linalg.norm(sw.X - P[sw.aim], axis=1).max()
    s.integrate(0.05)
    P, _, _ = _posed(s, OCTA)
    assert np.linalg.norm(s.swarm.X - P[s.swarm.aim], axis=1).max() < far


@pytest.mark.slow
def test_a_morph_draws(ctx):
    from hyperspace.render import render_offscreen

    for mode in (POINTS_MORPH, VERTICES_MORPH):
        s = ViewState(nodes={SHAPE: _switched(CUBE, TESSERACT, age=0.1, mode=mode)})
        s.nodes[SHAPE].faces = True
        img = render_offscreen(s, 600, 400, ctx=ctx)
        assert ctx.error == "GL_NO_ERROR"
        assert img.max() > 0
        assert (img[:, :, 0] > img[:, :, 1]).any(), "no red-dominant (point) pixels"



@pytest.mark.slow
@pytest.mark.parametrize("src, dst", [(CUBE, OCTA), (TESSERACT, G.shape_index("Icosahedron"))])
def test_a_points_morph_draws_as_the_old_shape_at_its_start_and_the_new_at_its_end(ctx, src,
                                                                                   dst):
    from hyperspace.render import render_offscreen

    st = ShapeState.at(form=src, faces=True, ang=[0.3, 0.1, 0.2, 0.4, 0.5, 0.6], yaw=0.4,
                       pitch=0.25, morph_mode=POINTS_MORPH)
    s = ViewState(nodes={SHAPE: st})

    def shot(form, morph_from=None, age=0.0):
        st.form, st.morph_from, st.morph_age = form, morph_from, age
        return render_offscreen(s, WD, HT, ctx=ctx).astype(int)

    end = st.morph_time * (1 - 1e-6)
    assert np.abs(shot(src) - shot(dst, src)).mean() < 2.0
    assert np.abs(shot(dst) - shot(dst, src, end)).mean() < 2.0


def test_a_patch_load_shows_its_shape_at_once(tmp_path):
    from support.graph_wired import wired
    from support.modulator_wiring import make_app

    from hyperspace import loadable

    app = make_app(tmp_path)
    shapes = app.loaded_patch._shapes()
    st = shapes[SHAPE]
    st.form, st.morph = CUBE, True
    st.integrate(1 / 60)
    doc = {"schema": loadable.SAVE_SCHEMA, "name": "t",
           "graph": wired(("shape.1", "scene.geometry"), ("scene", "output.all.image")),
           "values": {"shape.1.form": OCTA, "shape.1.morph": True}}
    assert app.loaded_patch.load_doc(doc) == []
    st = app.loaded_patch._shapes()[SHAPE]
    assert st.form == OCTA and st.morph
    st.integrate(1 / 60)
    assert st.morph_progress() is None and st.swarm is None
    # a pick after the load morphs as any change of shape does
    st.form = CUBE
    st.integrate(1 / 60)
    assert st.swarm is not None and st.swarm.form == CUBE
