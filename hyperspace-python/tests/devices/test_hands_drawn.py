"""The hands drawn in the scene or as a layer, the mirror and the flips.

Offscreen renders from synthetic hands; no window, screen or tracker.
With hands 1 drawn `into` the scene (`Wiring.hands`) the hands are solid geometry inside the scene,
drawn before the see-through shape, so the shape's depth puts a hand in
front of or behind it; as a layer they have their own colour and depth,
and a depth-aware composite hides the layer where the shape is nearer.
"""

from __future__ import annotations

import numpy as np
import pytest
from support.hands_node import BEHIND, FRONT, _draw, _rig
from support.outputs import H, W, _presented, fbo, history, rig, views
from wiredframe import Thru, wire_switches

from hyperspace import ghost as G
from hyperspace import outputs as O
from hyperspace.graph import HandsAt, Wiring
from tools.migration.graphmigrate import wired_wiring

moderngl = pytest.importorskip("moderngl")

S = O.Switches


def _interior(pic, ground) -> np.ndarray:
    """Where `pic` is not the ground in a pixel and its eight neighbours:
    the inside of what was drawn, no anti-aliased rim."""
    drawn = np.abs(pic - ground).sum(axis=2) > 0
    inner = drawn.copy()
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            inner &= np.roll(np.roll(drawn, dy, axis=0), dx, axis=1)
    return inner


@pytest.mark.slow
def test_hands_in_the_scene_are_solid_and_depth_tested(ctx):
    """In front of the shape a hand hides it: inside the hand the frame is
    the hands-alone frame exactly. Behind it, the shape's strokes and fills
    are laid over the hand. The hands are solid (`hands.1.alpha` not
    applied), an effect bends them with the shape and the history keeps
    them."""
    w = Wiring(hands=(HandsAt(1, "scene"),))
    ground = np.zeros((H, W, 4), int)
    ground[..., 3] = 255
    for z0, front in ((FRONT, True), (BEHIND, False)):
        alone = _draw(ctx, _rig(ctx, w, z0, shape=False, alpha=0.3), views(ctx, S()))[0]
        inner = _interior(alone, ground)
        assert inner.sum() > 200
        r = _rig(ctx, w, z0, alpha=0.3)
        got = _draw(ctx, r, views(ctx, S()))[0]
        assert r.stats["in_scene"] and not r.stats["layer"]
        same = np.all(got[inner] == alone[inner], axis=1)
        if front:
            assert same.all()
            front_alone, front_inner = alone, inner
        else:
            assert (~same).sum() > 0.3 * inner.sum()
    # solid: the hands alone in the scene are not at hands.1.alpha 0.3, the
    # palm is as bright as the layer's own opaque picture
    layer_alone = _draw(ctx, _rig(ctx, None, FRONT, shape=False, alpha=1.0),
                        views(ctx, S()))[0]
    assert abs(layer_alone[front_inner][..., :3].mean()
               - front_alone[front_inner][..., :3].mean()) < 6

    # the scene holds the hands: the echoes hold them, an effect bends them
    bare = _rig(ctx, hands=False, echoes=True)
    _draw(ctx, bare, views(ctx, S()), frames=6)
    want = history(bare)[1]
    r = _rig(ctx, Wiring(hands=(HandsAt(1, "scene"),)), echoes=True)
    _draw(ctx, r, views(ctx, S()), frames=6)
    assert history(r)[0] and not np.array_equal(history(r)[1], want)
    plain = _draw(ctx, _rig(ctx, Wiring(hands=(HandsAt(1, "scene"),))), views(ctx, S()))[0]
    bent = _draw(ctx, _rig(ctx, Wiring(hands=(HandsAt(1, "scene"),)), effects=("warp.1",)),
                 views(ctx, S()))[0]
    over = _draw(ctx, _rig(ctx, None, effects=("warp.1",)), views(ctx, S()))[0]
    assert not np.array_equal(plain, bent) and not np.array_equal(bent, over)


@pytest.mark.slow
def test_a_depth_aware_layer_goes_behind_a_nearer_shape(ctx):
    """`Wiring(blend="depth")`: the hands' layer is laid on over, except
    where the shape's visible surface is nearer: in front of the shape it is
    plain over, byte for byte; behind it, the hidden texels show the picture
    under them exactly. The depth resolves out of a 4x MSAA scene."""
    for z0, front in ((FRONT, True), (BEHIND, False)):
        over = _draw(ctx, _rig(ctx, None, z0), views(ctx, S()))[0]
        depth = _draw(ctx, _rig(ctx, Wiring(blend="depth"), z0), views(ctx, S()))[0]
        bare = _draw(ctx, _rig(ctx, None, z0, hands=False), views(ctx, S()))[0]
        if front:
            assert np.array_equal(depth, over)
            continue
        hidden = np.abs(depth - over).sum(axis=2) > 0
        assert hidden.sum() > 50
        assert np.array_equal(depth[hidden], bare[hidden])
    # through an effect too: the composite before the chain hides it
    ra = _rig(ctx, None, BEHIND, effects=("warp.1",))
    a = _draw(ctx, ra, views(ctx, *wire_switches(ra, Thru())))[0]
    rb = _rig(ctx, Wiring(blend="depth"), BEHIND, effects=("warp.1",))
    b = _draw(ctx, rb, views(ctx, *wire_switches(rb, Thru())))[0]
    assert not np.array_equal(a, b)

    # the scene drawn multisampled: the depth resolves, the shape nearer than
    # the far plane, the ground at it
    r = _rig(ctx, Wiring(blend="depth"), BEHIND)
    v = O.View(S(), (W, H), target=fbo(ctx, samples=4))
    _draw(ctx, r, [v], frames=2)
    d = np.frombuffer(r.scene_pass_of("scene").target.depth_texture().read(), dtype="f4")
    assert r.scene_pass_of("scene").target._msaa is not None and d.max() == 1.0 and d.min() < 0.999


@pytest.mark.slow
def test_the_presenter_shows_the_same_hands_as_the_target(ctx):
    """A second output in another context (`Presenter`) under each wiring
    shows its target view's picture byte for byte: the scene with the hands
    in it, the glass's layer, the hands added, the readout and the dim. A
    second hands node on the glass matches too, and a glass without the
    scene still gets the hands layer."""
    for wiring in (Wiring(hands=(HandsAt(1, "scene"),)), Wiring(history="scene+hands"), Wiring(blend="add")):
        r = _rig(ctx, wiring, alpha=0.7, dim=0.8, guide=1)
        pairs = [(S(dim=0.5), (W, H)), (S(picture=False), (W, H)),
                 (Thru(scene=False), (640, 300))]
        got = _presented(ctx, r, pairs)
        for (sw, size), (want, shown) in zip(pairs, got, strict=True):
            assert np.array_equal(want, shown), (wiring, sw, size)
        assert any(p[0][..., :3].max() > 100 for p in got)

    # a second hands node (its own state) laid on the glass
    r = rig(ctx, effects=(), guide=1, dim=0.8)
    r.ghost_states["hands.2"] = G.GhostState(on=True, alpha=0.25, guide=1)
    r.wiring = wired_wiring(Wiring(hands=(HandsAt(1, "scene"), HandsAt(2))))
    pairs = [(S(dim=0.5), (640, 400)), (S(picture=False), (640, 400)),
             (Thru(scene=False), (640, 300))]
    got = _presented(ctx, r, pairs)
    assert r.ghost_of("hands.2") is not r.ghost_of("hands.1")
    for (sw, size), (want, shown) in zip(pairs, got, strict=True):
        assert np.array_equal(want, shown), (sw, size)
    assert any(p[1][..., :3].max() > 50 for p in got[1:])     # the glass is lit

    # the hands in the scene on one output and a clean layer on another: the
    # glass (scene off) shows the hands' layer as the default graph's does
    ra, rb = _rig(ctx, Wiring(hands=(HandsAt(1, "scene"),))), _rig(ctx)
    a = _draw(ctx, ra, views(ctx, *wire_switches(ra, S(), S(picture=False))))
    b = _draw(ctx, rb, views(ctx, *wire_switches(rb, S(), S(picture=False))))
    assert np.array_equal(a[1], b[1]) and a[1][..., :3].max() > 100
    assert not np.array_equal(a[0], b[0])


@pytest.mark.slow
def test_a_raising_hand_draw_costs_the_scene_nothing(ctx, monkeypatch):
    want = _draw(ctx, _rig(ctx, Wiring(hands=(HandsAt(1, "scene"),)), hands=False), views(ctx, S()))[0]
    r = _rig(ctx, Wiring(hands=(HandsAt(1, "scene"),)))
    with monkeypatch.context() as m:
        def boom(self, *a, **k):
            raise RuntimeError("in the scene")
        m.setattr(G.Geometry, "draw", boom)
        got = _draw(ctx, r, views(ctx, S()))[0]
    assert np.array_equal(got, want)
    assert r.ghost_of("hands.1").error == "ghost hands in the scene: RuntimeError: in the scene"


@pytest.mark.slow
def test_the_mirror_and_an_output_flip_each_flip_the_hands_once(ctx):
    """`hands.mirror` mirrors the hands in the Leap basis (about the box's
    centre, the middle of the picture); an output's flip mirrors the
    whole picture. In the scene both apply once each: mirror and flip
    together put the hands back where neither does."""
    ground = np.zeros((H, W, 4), int)
    ground[..., 3] = 255
    w = Wiring(hands=(HandsAt(1, "scene"),))

    def mask(mirror=False, flip=False):
        r = _rig(ctx, w, shape=False)
        r.ghost_of("hands.1").state.mirror = mirror
        got = _draw(ctx, r, views(ctx, S(flip_x=flip)))[0]
        return np.abs(got - ground).sum(axis=2) > 0

    plain = mask()

    def iou(a, b):
        return (a & b).sum() / (a | b).sum()

    assert iou(mask(mirror=True), plain[:, ::-1]) > 0.9
    assert iou(mask(flip=True), plain[:, ::-1]) > 0.98
    assert iou(mask(mirror=True, flip=True), plain) > 0.9
    assert iou(mask(mirror=True), plain) < 0.5


@pytest.mark.slow
def test_the_guide_never_rides_the_scene(ctx):
    """With the hands in the scene and the guide on, the guide and its
    labels are the readout, laid on at the output: the scene texture is the
    same with the guide on or off; the output differs by the readout alone."""
    pics, scenes = [], []
    for guide in (0, 1):
        r = _rig(ctx, Wiring(hands=(HandsAt(1, "scene"),)), guide=guide)
        pics.append(_draw(ctx, r, views(ctx, S()))[0])
        scenes.append(np.frombuffer(r.scene_pass_of("scene").target.tex.read(), dtype=np.uint8).copy())
        assert r.stats["readout"] is bool(guide)
        assert "hands.1.guide" in r._graph.nodes
    assert np.array_equal(scenes[0], scenes[1])
    assert not np.array_equal(pics[0], pics[1])
