"""Helpers of the hands-as-a-node render tests: the placement of the hands
in the world, the rig that wires them and the frame drawer."""

from __future__ import annotations

import frame_runs

from hyperspace import graph as G
from hyperspace.hands import core as hc
from hyperspace.view import shape_of
from support.outputs import GUIDES, H, W, frame_of, px, rig, scene_view, with_echoes

# the hands placed in the world by hand: 200 mm a shape unit, no tilt, the
# palms ~2 units toward the eye from the shape's centre (FRONT) or ~2 away
# from it (BEHIND); the shape's radius is about 1
FRONT, BEHIND = -400.0, 400.0

# the hands drawn inside the scene, ahead of the shape
IN_SCENE = {"scene_hands": (1,)}


def _rig(ctx, frame=None, z0=None, *, effects=(), shape=True, **kw):
    """`support.outputs.rig` with its run in `frame_runs.section`'s frame
    for `frame` (its words: `IN_SCENE`, `{"laid": "depth"}`), and
    `"hands_too"`: a composite laying hands 1's scene on the main one, which
    the echoes keep (`with_echoes`)."""
    r = rig(ctx, effects=effects, **kw)
    if frame is not None:
        frame = dict(frame)
        hands_too = frame.pop("hands_too", False)
        sec = frame_of(r, **frame)
        if kw.get("echoes"):
            with_echoes(r, sec, hands_too=hands_too)
        else:
            if hands_too:
                sec = frame_runs.over(sec, ("scene", "composite.1.under"),
                                      (frame_runs.HANDS_SCENE, "composite.1.over"),
                                      nodes=[{"kind": "composite"}])
            r.frame = sec
            r.wiring = frame_runs.wiring_of(G.read_graph(sec))
    if z0 is not None and r.hands_tracker() is not None:
        r.hands_tracker().units = hc.Units(mm=200.0, origin=(0.0, 205.0, z0), tilt=0.0)
    r._no_shape = not shape
    return r


def _draw(ctx, r, vs, frames=4, t0=2.0):
    """`frames` frames of `draw_outputs`; each target view's picture."""
    s = scene_view()
    if r in GUIDES:
        s.nodes["hands.1.guide"] = GUIDES[r]
    shape_of(s).lines, shape_of(s).bright = True, 1.6
    if getattr(r, "_no_shape", False):              # (no stroke and no face: nothing drawn)
        sh = shape_of(s)
        sh.lines = sh.points = sh.faces = False
    for k in range(frames):
        shape_of(s).ang = [a + 0.05 for a in shape_of(s).ang]
        r.draw_outputs(s, W, H, 1.0, vs, t_now=t0 + k / 30)
        assert ctx.fbo is vs[0].target and ctx.viewport == vs[0].rect
    assert ctx.error == "GL_NO_ERROR"
    return [px(ctx, v.target) if v.target is not None else None for v in vs]
