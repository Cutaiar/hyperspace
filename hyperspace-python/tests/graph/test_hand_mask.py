"""The hand mask: the polygon a hands node's thumbs and index fingers make on
screen, as a mask (`graph.HandMaskNode`, `graph.hand_polygon`,
`masks.MaskPasses.polygon`).

Each hand's thumb tip and index tip go through the camera the mask's choice
names, the hands layer's or a camera node's, to the frame's pixels, and the
four are filled as one closed polygon. Synthetic hands; no tracker, window or
screen outside the GL tests.
"""

from __future__ import annotations

from types import SimpleNamespace as NS

import numpy as np
from support.ghost import both, tracker
from support.graph_resize import FACTORY_FRAME
from support.graph_wired import wired

from hyperspace import ghost, masks
from hyperspace import graph as G
from hyperspace.outputs import Switches, View
from hyperspace.view import DEFAULT_CAMERA, HANDMASK_CHOICES, SHAPE, HandMaskState, ShapeState

HANDMASK = {"kind": "handmask"}
CUT = {"kind": "cut"}


def _spec(*pairs, nodes=(HANDMASK,)):
    spec = G.read_graph(wired(*pairs, *FACTORY_FRAME, nodes=list(nodes)))
    assert not spec.notes, spec.notes
    return spec


def _pose(side, thumb, index, fade=1.0):
    j = np.zeros((5, 5, 3))
    j[0, 4], j[1, 4] = thumb, index
    return NS(side=side, joints=j, fade=fade)


# a flat camera: x, y straight through to NDC
FLAT = np.eye(4)


def test_the_polygon_is_the_four_fingertips_round_their_centre_through_the_chosen_camera():
    """Left thumb, left index, right index, right thumb through the camera to
    the frame's pixels (first row at the bottom), in order round their centre
    whatever order the hands came in, so the polygon never crosses itself.
    No camera (choice 0, the default) projects through the hands layer's
    camera, a camera through that camera, and a settle with no layer camera
    falls back to the camera it was settled through."""
    now = ghost.Settled([_pose("right", (0.5, -0.5, 0), (0.5, 0.5, 0)),
                         _pose("left", (-0.5, -0.5, 0), (-0.5, 0.5, 0))], FLAT, None)
    pts, strength, why = G.hand_polygon(now, DEFAULT_CAMERA, (200, 100))
    assert why == "" and strength == 1.0
    assert sorted(map(tuple, pts.round(6).tolist())) == [(50.0, 25.0), (50.0, 75.0),
                                                         (150.0, 25.0), (150.0, 75.0)]
    # round the centre: consecutive corners share an x or a y (no diagonal edge)
    for a, b in zip(pts, np.roll(pts, -1, axis=0), strict=True):
        assert a[0] == b[0] or a[1] == b[1]

    assert HANDMASK_CHOICES[:3] == ("layer", "camera.1", "camera.2")
    assert HandMaskState().camera == 0
    half = np.diag([0.5, 0.5, 1.0, 1.0])
    poses = [_pose("left", (-1, -1, 0), (-1, 1, 0)), _pose("right", (1, -1, 0), (1, 1, 0))]
    now = ghost.Settled(poses, FLAT, None, layer=(half, None))
    layer = G.hand_polygon(now, None, (100, 100))[0]
    scene = G.hand_polygon(now, DEFAULT_CAMERA, (100, 100))[0]
    assert layer.min() == 25.0 and layer.max() == 75.0
    assert scene.min() == 0.0 and scene.max() == 100.0
    alone = ghost.Settled(poses, FLAT, None)
    assert np.array_equal(G.hand_polygon(alone, None, (100, 100))[0], scene)


def frame_hands() -> dict:
    """Both hands open, each thumb's tip moved 120 mm below its index tip: the
    four fingertips a frame on screen, as a performer's two L-shapes make."""
    sk = both("open", "open")
    for side in sk.values():
        d = side["digits"]
        d[0][3]["next"] = tuple(np.asarray(d[1][3]["next"], float) + (0.0, -120.0, 0.0))
    return sk


SIZE = (96, 64)
OUT = [("hands.1", "handmask.1.hands"), ("handmask.1", "output.2.image")]


def _renderer(ctx, pairs=OUT, skel=None, nodes=(HANDMASK,)):
    from hyperspace.render import Renderer

    r = Renderer(ctx)
    spec = _spec(*pairs, nodes=nodes)
    r.wiring = spec.wiring()
    g = r.ghost_of("hands.1")
    g.state.on, g.state.alpha, g.state.guide = True, 1.0, 0
    r.hands_source = tracker(frame_hands() if skel is None else skel)
    return r


def _s(**kw):
    from hyperspace.view import ViewState

    return ViewState(nodes={SHAPE: ShapeState(lines=False, points=False, faces=False),
                            "handmask.1": HandMaskState(**kw)})


def _fbo(ctx, w, h):
    return ctx.framebuffer(color_attachments=[ctx.renderbuffer((w, h), 4)])


def _draw(ctx, r, s, frames=12):
    vs = [View(Switches(), SIZE, target=_fbo(ctx, *SIZE)) for _ in range(2)]
    for k in range(frames):                  # (the hands fade in over the first frames)
        r.draw_outputs(s, *SIZE, 1.0, vs, t_now=2.0 + k / 10)
    assert ctx.error == "GL_NO_ERROR"
    return vs


def _mask(r):
    keys = [k for k in r._frames if isinstance(k, tuple) and k[0] == "handmask.1#mask"]
    assert len(keys) == 1, keys
    tex = r._frames[keys[0]][0]
    w, h = tex.size
    return np.frombuffer(tex.read(), np.uint8).reshape(h, w).astype(int)   # first row bottom


def _inside(pts, x, y) -> bool:
    """Even-odd: is pixel centre (x, y) inside polygon `pts`?"""
    inside = False
    for (ax, ay), (bx, by) in zip(pts, np.roll(pts, 1, axis=0), strict=True):
        if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
            inside = not inside
    return inside


def _far_from_edge(pts, d):
    ys, xs = np.mgrid[0:SIZE[1], 0:SIZE[0]] + 0.5
    best = np.full(xs.shape, np.inf)
    for a, b in zip(pts, np.roll(pts, 1, axis=0), strict=True):
        e = b - a
        t = np.clip(((xs - a[0]) * e[0] + (ys - a[1]) * e[1]) / max(e @ e, 1e-9), 0, 1)
        best = np.minimum(best, np.hypot(xs - a[0] - t * e[0], ys - a[1] - t * e[1]))
    return best > d


def _px(f) -> np.ndarray:
    w, h = f.size
    return np.frombuffer(f.read(components=4), np.uint8).reshape(h, w, 4).astype(int)


def test_without_two_whole_hands_in_front_there_is_no_polygon_and_a_reason(ctx):
    poses = [_pose("left", (-1, -1, 0), (-1, 1, 0), fade=0.25),
             _pose("right", (1, -1, 0), (1, 1, 0), fade=0.8)]
    assert G.hand_polygon(ghost.Settled(poses, FLAT, None), DEFAULT_CAMERA, (10, 10))[1] == 0.25
    one = G.hand_polygon(ghost.Settled(poses[1:], FLAT, None), DEFAULT_CAMERA, (10, 10))
    assert one == (None, 0.0, G.HANDMASK_ONE_HAND)
    assert G.hand_polygon(None, DEFAULT_CAMERA, (10, 10)) == (None, 0.0, G.HANDMASK_NO_HANDS)
    # a palm-only skeleton has no fingertips: no hand for the polygon
    palm = NS(side="left", joints=np.zeros((0, 5, 3)), fade=1.0)
    got = G.hand_polygon(ghost.Settled([palm, poses[1]], FLAT, None), DEFAULT_CAMERA, (10, 10))
    assert got[2] == G.HANDMASK_ONE_HAND
    # a hand faded out is gone
    gone = [poses[0], _pose("right", (1, -1, 0), (1, 1, 0), fade=0.0)]
    assert G.hand_polygon(ghost.Settled(gone, FLAT, None), DEFAULT_CAMERA, (10, 10))[2] == G.HANDMASK_ONE_HAND

    behind = np.eye(4)
    behind[3] = (0.0, 0.0, -1.0, 0.0)            # w = -z: a point at z >= 0 is behind
    poses = [_pose("left", (-1, -1, 1), (-1, 1, -1)), _pose("right", (1, -1, -1), (1, 1, -1))]
    assert G.hand_polygon(ghost.Settled(poses, behind, None), DEFAULT_CAMERA, (10, 10))[2] == G.HANDMASK_BEHIND

    one = frame_hands()
    del one["right"]
    r = _renderer(ctx, skel=one)
    _draw(ctx, r, _s())
    assert _mask(r).max() == 0
    hm = next(n for n in r._graph.order if isinstance(n, G.HandMaskNode))
    assert hm.said == hm.refused == G.HANDMASK_ONE_HAND


def test_the_mask_passes_inside_the_polygon_and_grow_feather_invert_move_its_edge(ctx):
    """Wired from the hands, the mask passes inside the polygon the four
    fingertips make through the layer's camera and nowhere else, give or
    take the one-pixel anti-aliased edge."""
    r = _renderer(ctx)
    _draw(ctx, r, _s())
    pts, strength, why = G.hand_polygon(r.ghost_of("hands.1").now, None, SIZE)
    assert why == "" and strength == 1.0
    m = _mask(r)
    assert m.max() == 255 and m.min() == 0
    inside = np.array([[_inside(pts, x + 0.5, y + 0.5) for x in range(SIZE[0])]
                       for y in range(SIZE[1])])
    assert inside.sum() > 100
    # every pixel well inside passes and every one well outside does not
    far = _far_from_edge(pts, 1.5)
    assert (m[inside & far] == 255).all()
    assert (m[~inside & far] == 0).all()

    plain = (m > 127).sum()
    r2 = _renderer(ctx)
    _draw(ctx, r2, _s(grow=6.0))
    assert (_mask(r2) > 127).sum() > plain
    r3 = _renderer(ctx)
    _draw(ctx, r3, _s(grow=-4.0))
    assert (_mask(r3) > 127).sum() < plain
    r4 = _renderer(ctx)
    _draw(ctx, r4, _s(invert=True))
    assert (_mask(r4) > 127).sum() == SIZE[0] * SIZE[1] - plain

    store = {}

    def target(key, size, dtype="f1", components=4):
        if key not in store:
            t = ctx.texture(size, components, dtype=dtype)
            store[key] = (t, ctx.framebuffer([t]))
        return store[key]

    mp = masks.MaskPasses(ctx, target)
    tex = mp.polygon([(10, 10), (50, 10), (50, 40), (10, 40)], "m", (64, 48))
    a = np.frombuffer(tex.read(), np.uint8).reshape(48, 64)
    assert a[25, 30] == 255 and a[5, 5] == 0 and a[45, 60] == 0
    assert a[25, 9] == 0 and a[25, 10] == 255
    half = np.frombuffer(mp.polygon([(10.5, 10), (50, 10), (50, 40), (10.5, 40)], "m", (64, 48)
                                    ).read(), np.uint8).reshape(48, 64)
    assert half[25, 10] in (127, 128)            # (a pixel centred on the edge: half way)
    soft = np.frombuffer(mp.polygon([(10, 10), (50, 10), (50, 40), (10, 40)], "m", (64, 48),
                                    feather=10.0, strength=0.5).read(), np.uint8).reshape(48, 64)
    assert soft[25, 30] in range(126, 130) and 0 < soft[25, 12] < soft[25, 30]
    none = np.frombuffer(mp.polygon([], "m", (64, 48), invert=True).read(), np.uint8)
    assert (none == 255).all()
    mp.release()


def test_the_hand_mask_cuts_a_picture(ctx):
    """Into a cut's mask, the hands' polygon cuts the scene: outside it the
    output is the ground where, uncut, the shape draws."""
    from hyperspace.view import ViewState

    def shown(pairs, nodes):
        r = _renderer(ctx, pairs=pairs, nodes=nodes)
        s = ViewState(nodes={SHAPE: ShapeState(), "handmask.1": HandMaskState(grow=8.0)})
        vs = _draw(ctx, r, s)
        return r, _px(vs[1].target)

    _, whole = shown([("hands.1", "handmask.1.hands"), ("scene", "output.2.image")], (HANDMASK,))
    r, cut = shown([("hands.1", "handmask.1.hands"), ("scene", "cut.1.image"),
                    ("handmask.1", "cut.1.mask"), ("cut.1", "output.2.image")], (HANDMASK, CUT))
    m = _mask(r)
    out, inn = m == 0, m == 255
    assert out.any() and inn.any()
    assert whole[..., :3][out].any()                  # the shape draws outside the hands...
    assert not cut[..., :3][out].any()                # ...and the cut takes it away there
    assert np.array_equal(cut[inn], whole[inn])       # inside, the scene as it was


def test_a_hand_mask_round_trips_and_takes_only_hands():
    spec = _spec(("hands.1", "handmask.1.hands"), ("channel.a", "cut.1.image"),
                 ("handmask.1", "cut.1.mask"), ("cut.1", "output.2.image"), nodes=(HANDMASK, CUT))
    assert spec.handmasks == (G.HandMaskAt(1),)
    assert {"kind": "handmask"} in spec.to_json()["nodes"]
    assert G.HandMaskAt(2).to_json() == {"kind": "handmask", "instance": 2}
    assert G.read_graph(spec.to_json()).handmasks == spec.handmasks
    bad = G.read_graph(wired(("shape.1", "handmask.1.hands"), ("handmask.1", "output.2.image"),
                             *FACTORY_FRAME, nodes=[HANDMASK]))
    took = G.HANDMASK_TAKES_HANDS.format(dst="handmask.1.hands")
    assert bad.notes == (f"wire shape.1 → handmask.1.hands — {took}",)
    pic = G.read_graph(wired(("channel.a", "cut.1.mask"), ("cut.1", "output.2.image"),
                             ("channel.a", "cut.1.image"), *FACTORY_FRAME, nodes=[CUT]))
    assert pic.notes            # (a picture is never a mask: the rule stands)
    # a hand mask's name is reserved: no effect file is named for it
    assert not G._PLACE_EFFECT.fullmatch("handmask")
