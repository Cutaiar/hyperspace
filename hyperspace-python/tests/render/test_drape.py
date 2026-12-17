"""The faces' relief (`scene.relief`, `render.ReliefTarget`) and the Drape
effect that lays a picture over it: the pin's wiring, the relief's heights,
and the picture draped, bent, lit and cut to the shape."""

from __future__ import annotations

import frame_runs
import numpy as np
from support.black_is_clear import _built
from support.media_render import Still, _fbo, _media, _px

from hyperspace import fractal
from hyperspace import graph as G
from hyperspace.geometry import shape_index
from hyperspace.outputs import OutputDraw, Switches
from hyperspace.render import Renderer
from hyperspace.view import SHAPE, ShapeState, ViewState

W, H = 160, 120
ANG = [0.3, 0.7, 1.1, 0.5, 0.9, 1.3]
DRAPE = [{"kind": "effect", "file": "drape"}]
DRAPED = (("channel.a", "drape.1.slot.1.image"), ("scene.relief", "drape.1.slot.1.aux"),
          ("drape.1.slot.1", "output.1.image"))


def _wire_error(src: str, dst: str, nodes=()) -> str | None:
    spec = G.read_graph({"frame": "wired", "nodes": list(nodes),
                         "wires": [{"from": src, "to": dst}]})
    return next((n for n in spec.notes if src in n), None)


def test_the_relief_goes_into_a_picture_port_and_nowhere_else():
    assert _wire_error("scene.relief", "drape.1.slot.1.aux", DRAPE) is None
    assert _wire_error("scene.relief", "output.1.image") is None
    for dst, nodes in (("composite.1.depth", [{"kind": "composite"}]),
                       ("cut.1.mask", [{"kind": "cut"}])):
        why = _wire_error("scene.relief", dst, nodes)
        assert why is not None and "relief" in why, dst


def test_each_scene_builds_one_relief_from_its_own_faces():
    """`scene.relief` read twice builds one `Relief`, after its scene; a
    second scene's relief is its own; nothing reading it builds none."""
    wires = (("shape.1", "scene.geometry"), ("scene.relief", "drape.1.slot.1.aux"),
             ("scene.relief", "composite.1.over"), ("channel.a", "drape.1.slot.1.image"),
             ("drape.1.slot.1", "composite.1.under"), ("composite.1", "output.all.image"))
    g = _built(None, wires, [*DRAPE, {"kind": "composite"}], effects=("drape.1",))
    reliefs = [n for n in g.order if isinstance(n, G.Relief)]
    assert [n.name for n in reliefs] == [G.RELIEF]
    assert reliefs[0].of() == "scene" and reliefs[0].OUTPUT == G.IMAGE
    order = [n.name for n in g.order]
    assert order.index("scene") < order.index(G.RELIEF)
    assert G.relief_name("scene.2") == "scene.2(relief)"
    plain = _built(None, (("shape.1", "scene.geometry"), ("scene", "output.all.image")))
    assert not any(isinstance(n, G.Relief) for n in plain.order)


def _view(opacity: float = 1.0, faces: bool = True, form: int = 15) -> ViewState:
    sh = ShapeState.at(form=form, ang=list(ANG), yaw=0.4, pitch=0.25, faces=faces,
                       lines=False, points=False)
    sh.faces_opacity = opacity
    return ViewState(nodes={SHAPE: sh})


def _relief(ctx, s: ViewState) -> np.ndarray:
    """The relief `s`'s shape draws, (H, W, 4) floats, top row first."""
    fbo = ctx.framebuffer([ctx.renderbuffer((W, H), 4)], ctx.depth_renderbuffer((W, H)))
    fbo.use()
    ctx.viewport = (0, 0, W, H)
    r = Renderer(ctx)
    r.scene.ensure((W, H), 0)
    r.draw_shape(s, W, H, t_now=0.0)
    tex = r._draw_relief(W, H)
    assert ctx.error == "GL_NO_ERROR"
    assert ctx.fbo is fbo and tuple(ctx.viewport) == (0, 0, W, H)
    return np.frombuffer(tex.read(), dtype="f2").reshape(H, W, 4)[::-1].astype(np.float32)


def test_the_relief_is_each_faces_height_toward_the_eye(ctx):
    """Alpha 1 on the shape and 0 off it; grey heights in 0..1, highest
    near the middle of the shape (its nearest reach) and falling toward the
    outline; the same whatever the faces' opacity, as it is drawn solid."""
    a = _relief(ctx, _view())
    on = a[..., 3] > 0.5
    assert 0.15 < on.mean() < 0.8
    assert np.all(a[~on] == 0.0)
    h = a[..., 0][on]
    assert np.allclose(a[..., 0][on], a[..., 1][on]) and h.min() >= 0.0 and h.max() <= 1.0
    ys, xs = np.nonzero(on)
    cy, cx = int(ys.mean()), int(xs.mean())
    middle = a[cy - 3:cy + 4, cx - 3:cx + 4, 0].mean()
    rim = h[np.hypot(ys - cy, xs - cx) > 0.9 * np.hypot(ys - cy, xs - cx).max()].mean()
    assert middle > 0.6 and middle > rim + 0.3
    see_through = _relief(ctx, _view(opacity=0.0))
    np.testing.assert_allclose(see_through, a, atol=1e-3)


def test_no_faces_no_relief(ctx):
    a = _relief(ctx, _view(faces=False))
    assert not np.any(a)


def _draped(ctx, pairs=DRAPED, **knobs) -> tuple[np.ndarray, np.ndarray]:
    """Output 1 through `pairs` over the factory frame, the opaque 120-cell
    in the scene and a picture on channel a: (what it shows, the picture),
    both (H, W, 3) ints, top row first."""
    rng = np.random.default_rng(3)
    pic = np.dstack([rng.integers(40, 216, (H, W, 3)), np.full((H, W), 255)]).astype(np.uint8)
    r = Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    r.media = _media(a=Still(pic))
    spec = G.read_graph(frame_runs.over(frame_runs.section(), *pairs, nodes=DRAPE))
    assert not spec.notes, spec.notes
    r.wiring = spec.wiring()
    r.fx.state.values["drape.1"].update({"on": True, "mix": 1.0, **knobs})
    target = _fbo(ctx, W, H)
    r.draw_outputs(_view(), W, H, 1.0, [OutputDraw(Switches(), (W, H), target=target)],
                   t_now=2.0)
    assert ctx.error == "GL_NO_ERROR"
    return _px(target)[..., :3], pic[..., :3].astype(int)


def test_drape_with_nothing_on_its_relief_lets_the_picture_through(ctx):
    got, pic = _draped(ctx, pairs=(("channel.a", "drape.1.slot.1.image"),
                                   ("drape.1.slot.1", "output.1.image")))
    assert np.abs(got - pic).max() <= 2


def test_drape_unbent_and_unlit_is_the_picture_cut_to_the_shape(ctx):
    """Bend, shade and shine at 0: on the shape the picture as it is, off
    it nothing — the cut is the relief's outline."""
    got, pic = _draped(ctx, bend=0.0, shade=0.0, shine=0.0)
    s = _view()
    on = _relief(ctx, s)[..., 3] > 0.5
    inner = on & np.roll(on, 2, 0) & np.roll(on, -2, 0) & np.roll(on, 2, 1) & np.roll(on, -2, 1)
    outer = ~on & ~np.roll(on, 2, 0) & ~np.roll(on, -2, 0) & ~np.roll(on, 2, 1) & ~np.roll(on, -2, 1)
    assert np.abs(got[inner] - pic[inner]).max() <= 2
    assert got[outer].max() == 0


def test_drape_lights_the_picture_by_the_shape_and_bends_it(ctx):
    """With the light on, the shape's side toward it is brighter than the
    side away; with the bend on, the picture moves on the shape and only
    there."""
    flat, _ = _draped(ctx, bend=0.0, shade=0.0, shine=0.0)
    on = flat.sum(-1) > 0
    xs = np.nonzero(on)[1]
    cx = xs.mean()
    lit, _ = _draped(ctx, bend=0.0, shade=1.0, shine=0.0, light=np.pi)   # from the left
    ratio = lit / np.maximum(flat, 1)
    left = ratio[on & (np.arange(W)[None, :] < cx - 0.2 * (xs.max() - xs.min()))].mean()
    right = ratio[on & (np.arange(W)[None, :] > cx + 0.2 * (xs.max() - xs.min()))].mean()
    assert left > right + 0.1
    bent, _ = _draped(ctx, bend=0.2, shade=0.0, shine=0.0)
    assert np.abs(bent[on] - flat[on]).mean() > 3
    assert bent[~on].max() == 0


def test_a_fractal_draws_no_relief(ctx):
    """A shape drawn by its cells on the GPU (a fractal) puts nothing in
    the relief; a mesh shape (the tesseract) does."""
    assert _relief(ctx, _view(form=3))[..., 3].any()
    fractal_form = shape_index(next(iter(fractal.FRACTALS)))
    assert not _relief(ctx, _view(form=fractal_form)).any()
