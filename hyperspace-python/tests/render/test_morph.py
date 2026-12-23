"""A shape node's morph: when it starts and ends, and what the frame
between two shapes holds."""

from __future__ import annotations

import numpy as np
import pytest

from hyperspace import fractal, shapeframe
from hyperspace import geometry as G
from hyperspace.view import SHAPE, ShapeState, ViewState

CUBE = G.shape_index("Cube")
OCTA = G.shape_index("Octahedron")
TESSERACT = G.shape_index("Tesseract")
COMPOUND = next(i for i, s in enumerate(G.SHAPES) if s.family == "Compound shapes")
FRACTAL = next(i for i in range(len(G.SHAPES)) if fractal.spec_of(i) is not None)
WD, HT = 480, 320


def _switched(src: int, dst: int, *, morph: bool = True, age: float = 0.0) -> ShapeState:
    """A shape on `src` switched to `dst`, then run for `age` seconds."""
    s = ShapeState.at(form=src, morph=morph, ang=[0.3, 0.1, 0.2, 0.4, 0.5, 0.6])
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
    assert s.morph_progress() is None


def test_a_morph_runs_its_time_and_ends():
    s = _switched(CUBE, OCTA, age=0.2)
    assert s.morph_progress() == pytest.approx(0.2 / s.morph_time)
    s.integrate(s.morph_time)
    assert s.morph_progress() is None


def test_a_morph_runs_while_the_spin_is_stopped():
    s = ShapeState.at(form=CUBE, morph=True, playing=False)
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
def test_a_fractal_never_morphs(src, dst):
    assert _switched(src, dst).morph_progress() is None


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


@pytest.mark.slow
def test_a_morph_draws(ctx):
    from hyperspace.render import render_offscreen

    s = ViewState(nodes={SHAPE: _switched(CUBE, TESSERACT, age=0.1)})
    s.nodes[SHAPE].faces = True
    img = render_offscreen(s, 600, 400, ctx=ctx)
    assert ctx.error == "GL_NO_ERROR"
    assert img.max() > 0
    assert (img[:, :, 0] > img[:, :, 1]).any(), "no red-dominant (point) pixels"



@pytest.mark.slow
@pytest.mark.parametrize("src, dst", [(CUBE, OCTA), (TESSERACT, G.shape_index("Icosahedron"))])
def test_a_morph_draws_as_the_old_shape_at_its_start_and_the_new_at_its_end(ctx, src, dst):
    from hyperspace.render import render_offscreen

    st = ShapeState.at(form=src, faces=True, ang=[0.3, 0.1, 0.2, 0.4, 0.5, 0.6], yaw=0.4,
                       pitch=0.25)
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
    assert st.morph_progress() is None
    # a pick after the load morphs as any change of shape does
    st.form = CUBE
    st.integrate(1 / 60)
    assert st.morph_from == OCTA
