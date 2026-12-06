"""Where the GPU and the cull put a fractal's cells."""

from __future__ import annotations

import numpy as np
import pytest

from hyperspace import fractal, fractal_gl, geometry, shapeframe
from hyperspace import world as W
from hyperspace.render import Renderer
from hyperspace.view import SHAPE, InstancesState, ShapeState, ViewState, shape_of

COPIES = "instances.1"     # the instancing node a test's copies are

EVERY = pytest.mark.parametrize("name", list(fractal.FRACTALS))
WD, HT = 480, 320


def _dived(name: str, steps: int = 40, **kw) -> ShapeState:
    """A view some levels into fractal `name`, re-rooted on the way."""
    s = ShapeState.at(form=geometry.shape_index(name), yaw=0.45, pitch=0.3, faces=True, lines=True,
                      points=True)
    s.ang = [0.3, 0.7, 1.1, 0.2, 0.0, 0.1]
    for k, v in kw.items():
        setattr(s, k, v)
    s.zoom = 1.3
    for _ in range(steps):
        s.zoom *= 1.1
        fractal.step(s)
    return s


def _offset():
    return W.Pose.turn3(W.qexp([0.2, -0.4, 0.3]), (0.3, -0.2, 0.5)).model3()


def _draw(ctx, s, world=None) -> bytes:
    """Draw shape `s` (a `ShapeState`, or a deck holding one) alone, the
    deck's copies its instancing node's (`COPIES`; one copy with none)."""
    s = s if isinstance(s, ViewState) else ViewState(nodes={SHAPE: s})
    r = Renderer(ctx)
    r.world = world
    tex = ctx.texture((WD, HT), 4)
    dep = ctx.depth_texture((WD, HT))
    fbo = ctx.framebuffer(color_attachments=[tex], depth_attachment=dep)
    fbo.use()
    ctx.viewport = (0, 0, WD, HT)
    try:
        r.draw_shape(s, WD, HT, t_now=0.0, copies=s.nodes.get(COPIES))
        assert ctx.error == "GL_NO_ERROR"
        out = fbo.read(components=4) + dep.read()
        if shape_of(s).faces:
            r.scene.ensure((WD, HT), 0)
            r._draw_cover(WD, HT)               # the look-back's cover, too
            assert ctx.error == "GL_NO_ERROR"
        return out
    finally:
        for res in (fbo, tex, dep):
            res.release()


def _lit(ctx, s) -> np.ndarray:
    img = np.frombuffer(_draw(ctx, s)[: WD * HT * 4], np.uint8).reshape(HT, WD, 4)
    return img[..., :3].max(axis=2) > 8


def _seen(wk) -> int:
    return len(wk.line_s) + len(wk.face_s)


@pytest.mark.slow
@pytest.mark.parametrize("name", ["Sierpinski tetrahedron", "Menger sponge", "Sierpinski 5-cell"])
@pytest.mark.parametrize("faces", [False, True])
def test_an_additive_frame_draws_every_cell_and_copy(ctx, name, faces):
    """The GPU path draws, with no GL error, where the sorted one does: the
    two frames light the same pixels, near enough (the additive one adds
    up; the shapes are the same). Copies a cell apart light as many pixels
    as there are copies."""
    shots = {}
    for add in (False, True):
        shots[add] = _lit(ctx, _dived(name, faces=faces, frac_additive=add))
    lit = shots[False].sum()
    assert lit > 500
    both = (shots[False] & shots[True]).sum()
    assert both > 0.85 * lit, (both, lit)

    # five copies a cell apart, none cut: five times one copy's pixels
    one = int(_lit(ctx, _spread(name, faces, 1)).sum())
    five = int(_lit(ctx, _spread(name, faces, 5)).sum())
    assert one > 200
    assert 4.5 * one < five < 5.5 * one, (one, five)

    # five copies fitted to the screen, deep in a dive: still drawn
    s = ViewState(nodes={SHAPE: _dived("Sierpinski tetrahedron", 20, frac_additive=True),
                         COPIES: InstancesState(count=5, fit=True)})
    assert np.frombuffer(_draw(ctx, s)[: WD * HT * 4], np.uint8).any()


@pytest.mark.slow
def test_opaque_faces_on_the_gpu_hide_the_lines_behind_them(ctx):
    def img(**kw):
        s = _dived("Sierpinski tetrahedron", points=False, frac_additive=True, **kw)
        return np.frombuffer(_draw(ctx, s)[: WD * HT * 4], np.uint8).reshape(
            HT, WD, 4)[..., :3].astype(int)

    def edges_seen(k):
        fill, both = img(lines=False, faces_opacity=k), img(faces_opacity=k)
        return int((np.abs(both - fill).max(axis=2) > 8).sum())

    assert 0 < edges_seen(1.0) < 0.75 * edges_seen(0.0)


def _spread(name: str, faces: bool, copies: int) -> ViewState:
    s = _dived(name, 0, faces=faces, frac_additive=True)
    s.zoom = 0.3
    return ViewState(nodes={SHAPE: s, COPIES: InstancesState(count=copies)})


@pytest.mark.slow
def test_draw_shape_hands_the_offset_to_the_fractal(ctx, monkeypatch):
    """A grabbed fractal: the renderer passes the world's offset to the walk,
    the one `shapeframe.drawn_offset` reads, and draws it there (an offset
    that carries it well off to the side leaves nothing of it lit)."""
    s = _dived("Sierpinski tetrahedron", 30, faces=False)
    wd = W.World.default()
    wd.sync({"shape.1": W.Pose()})
    walked = []
    walk = fractal.walk

    def spy(spec, st, w, h, off=None, eye=None):
        walked.append(off)
        return walk(spec, st, w, h, off, eye)

    monkeypatch.setattr(fractal, "walk", spy)

    def lit() -> int:
        img = np.frombuffer(_draw(ctx, s, wd)[: WD * HT * 4], np.uint8).reshape(HT, WD, 4)
        return int((img[..., :3].max(axis=2) > 8).sum())

    plain = lit()
    assert plain > 0 and all(off is None for off in walked)
    walked.clear()
    wd.objects["shape.1"].offset = W.Pose.turn3(W.qexp([0.0, 0.0, 0.0]), (40.0, 0.0, 0.0))
    moved = lit()
    want = shapeframe.drawn_offset(s, wd, "shape.1")
    assert walked and all(off is not None and np.allclose(off, want) for off in walked)
    assert moved < 0.05 * plain


def test_the_additive_frame_hands_the_copies_cull_a_box_around_the_cells():
    s = _dived("Sierpinski tetrahedron", 30, frac_additive=True)
    sf = shapeframe.frame(s, WD, HT)
    assert sf.walk is not None and sf.g["m"] == 0
    cpu = shapeframe.frame(_dived("Sierpinski tetrahedron", 30), WD, HT)
    lo, hi = sf.P.min(axis=0), sf.P.max(axis=0)
    inside = ((cpu.P >= lo - 1e-9) & (cpu.P <= hi + 1e-9)).all(axis=1)
    assert inside.all()


@EVERY
def test_the_cull_reads_where_the_fractal_is_drawn(name):
    # an offset that carries the shape well off to the side: nothing of it
    # is split, where without the offset the frame is full
    s = _dived(name, 30, faces=True)
    spec = fractal.spec_of(s.form)
    assert _seen(fractal.walk(spec, s, WD, HT)) > 1
    away = W.Pose.turn3(W.qexp([0.0, 0.0, 0.0]), (40.0, 0.0, 0.0)).model3()
    wk = fractal.walk(spec, s, WD, HT, away)
    assert not len(wk.line_s) or (wk.line_s == wk.line_s.max()).all()   # the bare top at most

    # a turned fractal: every cell the walk keeps lands, through the
    # renderer's own model matrix (home ∘ offset), within reach of the
    # screen; and the cells it keeps differ from the unturned frame's
    s = _dived("Menger sponge", 35)
    spec = fractal.spec_of(s.form)
    off = W.Pose.turn3(W.qexp([0.0, 1.2, 0.0]), (0.4, 0.0, 0.0)).model3()
    plain = fractal.walk(spec, s, WD, HT)
    wk = fractal.walk(spec, s, WD, HT, off)
    assert len(wk.line_s) and not np.array_equal(plain.line_o, wk.line_o)
    P, _, _, _ = wk.place(wk.line_o)
    model = geometry.posed_model(s.pose, off)
    world = P @ model[:3, :3].T + model[:3, 3]
    vp = geometry.eye_matrix(WD, HT)
    c = np.c_[world, np.ones(len(world))] @ vp.T
    front = c[:, 3] > geometry.EYE_NEAR
    r = s.zoom * wk.line_s * 2.0                   # a generous reach: the cell's own radius
    ndc = np.abs(c[front, :2] / c[front, 3:4])
    reach = 1.0 + 4.0 * r[front][:, None] / c[front, 3:4]
    assert (ndc <= reach).all()


@pytest.mark.slow
def test_the_gpu_places_a_cell_and_its_cue_with_the_worlds_offset(ctx):
    # with an offset the depth cue is each point's distance from the eye
    # where the model matrix puts it, not where it would be unmoved
    s = _dived("Sierpinski tetrahedron", 25)
    spec = fractal.spec_of(s.form)
    off = _offset()
    wk = fractal.walk(spec, s, WD, HT, off)
    X = (wk.line_s[:, None, None] * spec.new_V[None] + wk.line_o[:, None, :]).reshape(-1, 4)
    P, _, pd, _ = wk.place(X)
    m = geometry.posed_model(s.pose, off)
    world = P @ m[:3, :3].T + m[:3, 3]
    rng = np.sqrt(world[:, 0] ** 2 + world[:, 1] ** 2 + (geometry.EYE_DISTANCE - world[:, 2]) ** 2)
    want = np.clip(-np.log2(rng / geometry.EYE_DISTANCE), -spec.far, wk.top)
    assert np.allclose(pd, want)

    # the GPU reads the world's offset for the cue as the CPU does
    s = _dived("Menger sponge", 30)
    spec = fractal.spec_of(s.form)
    wk = fractal.walk(spec, s, WD, HT, _offset())
    rows = fractal.instances(wk)["lines"]
    got = fractal_gl.probe(ctx, wk, spec.new_V, rows)
    X = (wk.line_s[:, None, None] * spec.new_V[None] + wk.line_o[:, None, :]).reshape(-1, 4)
    _, _, pd, _ = wk.place(X)
    assert np.allclose(got[:, 4], pd, atol=2e-4)


@pytest.mark.slow
@EVERY
def test_the_gpu_places_every_corner_where_the_cpu_does(ctx, name):
    """`fractal_gl.FRAC_PLACE` (float32, from the instance rows) against
    `Walk.place` (float64, from the shape's own frame): P, the 4D divisor,
    the depth cue and the fade along w, for every new corner of every cell
    the frame draws, deep in a dive."""
    s = _dived(name, 160)                        # 1.1¹⁶⁰: about 22 halvings in
    spec = fractal.spec_of(s.form)
    assert len(s.dive.path) >= 6
    wk = fractal.walk(spec, s, WD, HT)
    assert len(wk.line_s), "the dive draws something"
    rows = fractal.instances(wk)["lines"]
    got = fractal_gl.probe(ctx, wk, spec.new_V, rows)
    X = (wk.line_s[:, None, None] * spec.new_V[None] + wk.line_o[:, None, :]).reshape(-1, 4)
    P, div4, pd, along = wk.place(X)
    # the cells span ~256× in size: the tolerance is each cell's own size
    # (through the 4D divide), float32's few parts in a million of it (3e-5:
    # a dive centres on the fractal, and the 5-cell's ends where its
    # smallest cells lie farthest out, 2.1e-5 of their size off)
    reach = np.repeat(wk.line_s * wk.d4 / np.maximum(div4.reshape(len(rows), -1).min(1), 1e-9),
                      len(spec.new_V))
    err = np.linalg.norm(got[:, 0:3] - P, axis=1)
    assert (err <= 3e-5 * reach + 1e-6).all(), (err / reach).max()
    assert np.allclose(got[:, 3], div4, rtol=1e-5, atol=1e-5)
    assert np.allclose(got[:, 4], pd, atol=2e-4)
    assert np.allclose(got[:, 5], along, atol=2e-4)
