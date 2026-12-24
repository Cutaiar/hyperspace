"""Many small copies' strokes are shown by a few drawings of the shape (`copystamps`): the picture
is the one every stroke makes, and only small copies of a heavy field are drawn so."""

from __future__ import annotations

from itertools import pairwise

import numpy as np
import pytest
from support.faces_view import faces_view

from hyperspace import copystamps as C
from hyperspace.geometry import eye_matrix
from hyperspace.render import Renderer
from hyperspace.view import SHAPE, InstancesState, ShapeState

W, H = 480, 300
HEAVY = 56      # a shape of 486 strokes


@pytest.fixture
def drawn(ctx, monkeypatch):
    """`go(...)`: the pixels of a field of copies, and the plans it made."""
    r = Renderer(ctx)
    plans: list = []
    real = C.plan

    def go(scale=0.02, count=900, spacing=4.0, full=False, faces=False, opacity=0.0, screen=False, spin=0.3, bg=1.0, weight=1.0):
        plans.clear()
        r.bg_alpha = bg
        with monkeypatch.context() as m:
            m.setattr(C, "plan", lambda *a: None if full else (plans.append(real(*a)) or plans[-1]))
            sh = ShapeState.at(form=HEAVY, ang=[spin, 0.7, 1.1, 0.5, 0.9, 1.3])
            sh.zoom, sh.bright, sh.screen_strokes, sh.faces, sh.faces_opacity = scale, 4.0, screen, faces, opacity
            sh.lines, sh.points, sh.lines_alpha = True, False, weight
            copies = InstancesState()
            copies.count, copies.fit, copies.layout, copies.spacing, copies.perspective = count, False, 8, spacing, 0.96
            tex, depth = ctx.texture((W, H), 4), ctx.depth_texture((W, H))
            fbo = ctx.framebuffer([tex], depth)
            fbo.use()
            ctx.viewport = (0, 0, W, H)
            r.draw_shape(faces_view(nodes={SHAPE: sh}), W, H, 1.0, 0.0, copies=copies)
            assert ctx.error == "GL_NO_ERROR" and ctx.fbo is fbo
            out = np.frombuffer(tex.read(), np.uint8).reshape(H, W, 4).astype(float)
            for x in (fbo, tex, depth):
                x.release()
            return out, list(plans)
    yield go
    r.on_reload()


def blocks(px: np.ndarray, n: int = 10) -> np.ndarray:
    """The mean of each n × n block: where the light is, whatever the sampling."""
    return px[..., :3].reshape(H // n, n, W // n, n, 3).mean((1, 3))


def test_the_stamps_make_the_picture_every_stroke_makes(drawn):
    got, plans = drawn()
    want, _ = drawn(full=True)
    assert plans[0] is not None and plans[0].small.sum() > 800
    assert want[..., :3].max() > 60
    assert got[..., :3].mean() == pytest.approx(want[..., :3].mean(), rel=0.12)
    near = np.abs(blocks(got) - blocks(want))
    assert near.max() < 0.15 * blocks(want).max()
    assert np.all(got[..., 3] == 255)


def test_it_takes_far_fewer_strokes(drawn):
    _, plans = drawn()
    assert len(plans[0].cells) * C.GAIN_MIN <= len(plans[0].copies)


def test_a_large_copy_among_small_ones_is_drawn_in_full(drawn):
    # (faint enough that no small copy's strokes write depth, which would draw every one)
    mixed = {"scale": 0.1, "count": 1800, "spacing": 1.0, "weight": 0.4}
    got, plans = drawn(**mixed)
    want, _ = drawn(full=True, **mixed)
    assert not np.array_equal(got, want)
    small = plans[0].small
    assert small.any() and not small.all()
    assert np.abs(blocks(got) - blocks(want)).max() < 0.2 * blocks(want).max()


@pytest.mark.parametrize("why", [{"count": 200}, {"scale": 0.6}, {"screen": True}, {"faces": True, "opacity": 1.0},
                                 {"bg": 0.0}],
                         ids=["few-strokes", "large-copies", "screen-strokes", "opaque-faces", "cut-through"])
def test_every_stroke_is_drawn_where_a_stamp_cannot_stand_in_or_saves_little(drawn, why):
    got, _ = drawn(**why)
    want, _ = drawn(full=True, **why)
    assert np.array_equal(got, want)


def test_a_turning_field_moves_no_more_than_it_does_with_every_stroke(drawn):
    spins = [0.3 + 0.01 * k for k in range(6)]
    got = [blocks(drawn(spin=x)[0], 5) for x in spins]
    want = [blocks(drawn(spin=x, full=True)[0], 5) for x in spins]

    def step(shots) -> float:
        return max(float(np.abs(b - a).max()) for a, b in pairwise(shots))
    assert step(got) < 1.5 * step(want) + 1.0


def test_large_copies_strokes_leave_the_depth_they_do_with_the_dots_off(ctx, monkeypatch):
    """The depth pass draws the strokes again after the dots were drawn, which are fewer."""
    counts: list[int] = []
    real = Renderer._depth_pass

    class Spy:
        def __init__(self, vao):
            self.vao = vao

        def render(self, mode, vertices=-1, instances=-1):
            counts.append(vertices)
            self.vao.render(mode, vertices=vertices, instances=instances)

    def depth_pass(self, fbo, draws, *a, **k):
        counts.clear()
        self._lvao = Spy(self._lvao)
        monkeypatch.setattr("hyperspace.render.DEPTH_ALPHA", 0.0)
        real(self, fbo, draws, *a, **k)

    r = Renderer(ctx)
    r.bg_alpha = 1.0
    monkeypatch.setattr(Renderer, "_depth_pass", depth_pass)
    sh = ShapeState.at(form=HEAVY, ang=[0.3, 0.7, 1.1, 0.5, 0.9, 1.3])
    sh.zoom, sh.bright, sh.faces, sh.lines, sh.points, sh.lines_alpha = 0.1, 4.0, False, True, True, 0.4
    copies = InstancesState()
    copies.count, copies.fit, copies.layout, copies.spacing, copies.perspective = 1800, False, 8, 1.0, 0.96
    tex, depth = ctx.texture((W, H), 4), ctx.depth_texture((W, H))
    fbo = ctx.framebuffer([tex], depth)
    fbo.use()
    ctx.viewport = (0, 0, W, H)
    r.draw_shape(faces_view(nodes={SHAPE: sh}), W, H, 1.0, 0.0, copies=copies)
    assert counts == [486 * 6]
    for x in (fbo, tex, depth):
        x.release()


@pytest.mark.parametrize("fov", [47.0, 90.0])
def test_a_stamp_stays_in_its_cell_however_obliquely_it_is_seen(fov):
    rng = np.random.default_rng(3)
    P = rng.normal(size=(400, 3))
    P /= np.linalg.norm(P, axis=1)[:, None]
    n = 1500
    inst = np.c_[rng.uniform(-6, 6, n), rng.uniform(-4, 4, n), rng.uniform(0.01, 0.06, n), np.ones(n)]
    p = C.plan(P, inst, eye_matrix(960, 540, None, fov), np.eye(4), 540, 500)
    assert p is not None
    seen = P @ p.turn.T
    for at_x, at_y, tx, ty, scale, _ in p.cells:
        reach = np.linalg.norm((seen[:, :2] + np.array([tx, ty]) * seen[:, 2:]) * scale, axis=1).max()
        half = C._CELL[int(np.searchsorted(C._ROW, at_y, side="right")) - 1] / 2
        assert reach <= half - C.PAD * C.TEXELS + 1e-3
