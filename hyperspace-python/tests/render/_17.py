"""Helpers the ghost-hands render tests share: a synthetic tracker, the
frame rigs, the guide's routed rig and the camera measures."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace as NS

import frame_runs
import numpy as np
from support.ghost import H, W, both
from support.outputs import fbo, px, scene_view, views
from wiredframe import Thru

from hyperspace import ghost as G
from hyperspace import graph as rgraph
from hyperspace import outputs as O
from hyperspace.fx import FxState
from hyperspace.ghost import OneTracker
from hyperspace.hands import HandSettings, HandsIO
from hyperspace.hands.leapwire import features, skeleton
from hyperspace.render import Renderer
from hyperspace.view import (
    SHAPE,
    CameraState,
    CompositeState,
    ShapeState,
    ViewState,
    shape_of,
)

VIEW = {"ang": [0.3, 0.7, 1.1, 0.5, 0.9, 1.3], "yaw": 0.4, "pitch": 0.25}

BOX = ((-200.0, 200.0), (100.0, 350.0), (-120.0, 120.0))

RANGES = {"x": (-20.0, 220.0), "y": (100.0, 350.0), "z": (-100.0, 100.0),
          "roll": (-90.0, 90.0), "pitch": (-60.0, 60.0), "yaw": (-45.0, 45.0)}

# the eight states: each its output's wiring, `Thru`, every window's mutes on
EIGHT = [Thru(picture=a, hands=b, through=c)
         for a in (True, False) for b in (True, False) for c in (False, True)]


class Synth:
    """A tracker of synthetic hands with skeletons (`snapshot`), no camera."""

    status, on = "tracking", True

    def __init__(self):
        self.seq, self.now = 0, []

    def put(self, *hands_):
        self.seq, self.now = self.seq + 1, list(hands_)

    def snapshot(self):
        side = lambda h: h.type.name.lower()
        return (self.seq, 0.0, {side(h): (features(h), 1.0) for h in self.now},
                {side(h): skeleton(h) for h in self.now})


def boxed_io(box, dofs=("x", "y", "z", "roll", "pitch", "yaw")) -> HandsIO:
    io = HandsIO(HandSettings.from_config({"dofs": list(dofs)}), {}, source=Synth(),
                 out=NS(send=lambda m: None), clock=lambda: 0.0)
    io.box = box
    return io


def values(**ys) -> dict:
    """Every axis at ½ (a centred hand) unless given."""
    return {f: (ys.get(f, 0.5), *RANGES[f]) for f in RANGES}


def routed_rig(tmp_path, rows):
    """A real registry, routing table and HandsIO with `rows` (source
    addresses) as performer rows, the hand lanes published."""
    from support.params import make

    from hyperspace.routing import Binding, Bindings, Router

    reg = make(tmp_path)[0]
    router = Router(reg, Bindings([Binding(src, "shape.1.bright", "position") for src in rows]))
    io = HandsIO(HandSettings.from_config({}), {}, source=NS(latest=lambda: (0, 0.0, {})),
                 out=NS(send=print))
    io.poll(1 / 60, router=router)                  # publishes hand:<name> → lane
    return router, io


def io_index(name: str) -> int:
    return HandsIO(HandSettings.from_config({}), {}, source=NS(latest=lambda: (0, 0.0, {})),
                   out=NS(send=print)).layout.index[name]


def guided_src(skel=None):
    """A tracker over `skel` (both hands by default) whose guide rows are lit."""
    io = HandsIO(HandSettings.from_config({}), {}, source=NS(latest=lambda: (0, 0.0, {})),
                 out=NS(send=print))
    for st in io.state:
        st.follow.y = 0.7
    return NS(skeleton=both() if skel is None else skel, cfg={"mode": "desktop"}, axes=io.axes,
              state=io.state, gates=io.gates)


def frame(ctx, *, src=None, on=True, alpha=1.0, fx: FxState | None = None, frames=4,
          renderer: Renderer | None = None, t0: float = 2.0, guide: int = 0,
          tethers: bool = False):
    """(RGBA frame, renderer) after `frames` frames at 30 fps; `guide` and
    `tethers` the guide node's (`hands.1.guide.show`, `.tethers`); `alpha`
    the over alpha of the composites laying the hands' scene and their guide."""
    fbo = ctx.framebuffer(color_attachments=[ctx.renderbuffer((W, H), 4)])
    r = renderer or Renderer(ctx, fx=fx)
    if renderer is None and fx is not None:      # its run, as a load lands it
        r.wiring = frame_runs.of_fx(fx)
    r.ghost_of("hands.1").state.on = on
    r.hands_devices = OneTracker(src)
    s = ViewState(nodes={SHAPE: ShapeState.at(ang=list(VIEW["ang"]), yaw=VIEW["yaw"],
                                              pitch=VIEW["pitch"]),
                         "hands.1.guide": G.GuideState(show=guide, tethers=tethers),
                         **{c: CompositeState(over_alpha=alpha)
                            for c in (frame_runs.HANDS_OVER, frame_runs.GUIDE_OVER)}})
    for k in range(frames):
        fbo.use()
        ctx.viewport = (0, 0, W, H)
        r.draw(s, W, H, t_now=t0 + k / 30)
        assert ctx.fbo is fbo                       # the frame ends on its target
    out = np.frombuffer(fbo.read(components=4), dtype=np.uint8).reshape(H, W, 4)[::-1].copy()
    fbo.release()
    return out, r


def guided_poses(skel=None, guide=2, mirror=False, style=0):
    """(poses with their guide rows, view_proj, eye) from a Ghost with no
    GL drawn, the synthetic hands faded fully in."""
    gh = G.Ghost(None)
    gh.state.on, gh.state.mirror, gh.state.style = True, mirror, style
    gh.source = guided_src(skel)
    for k in range(4):
        got = gh.poses(1.0 + k / 30, W / H)
    poses = gh.guided(got[0], G.GuideState(show=guide)) if guide else got[0]
    return poses, got[1], got[2]


def palm_only() -> dict:
    sk = both()
    for v in sk.values():
        v["digits"] = []
    return sk


def ndc(vp, pts):
    q = np.concatenate([pts, np.ones((len(pts), 1))], axis=1) @ vp.T
    return q[:, :3] / q[:, 3:4]


def guide_alpha(r):
    tex = r.ghost_of("hands.1").guide_tex
    w, h = tex.size
    return np.frombuffer(tex.read(), dtype=np.uint8).reshape(h, w, 4)[::-1, :, 3]


def shot(ctx, r, eye_fov):
    """Four frames of `draw_outputs` with the first camera at `eye_fov`: output 1."""
    s = scene_view()
    shape_of(s).lines, shape_of(s).bright = True, 1.6
    if getattr(r, "_no_shape", False):              # (no stroke and no face: nothing drawn)
        sh = shape_of(s)
        sh.lines = sh.points = sh.faces = False
    s.nodes["camera.1"] = CameraState(fov=eye_fov)
    cam = rgraph.Wire("camera.1", "scene.camera")
    if cam not in r.wiring.wires:     # the scene seen through it
        r.wiring = replace(r.wiring, wires=(cam, *r.wiring.wires))
    vs = views(ctx, O.Switches())
    for k in range(4):
        shape_of(s).ang = [a + 0.05 for a in shape_of(s).ang]
        r.draw_outputs(s, W, H, 1.0, vs, t_now=2.0 + k / 30)
    assert ctx.error == "GL_NO_ERROR"
    return px(ctx, vs[0].target)


def span(pic) -> tuple[int, int]:
    """The width and height of what was drawn over the black ground."""
    ys, xs = np.nonzero(np.abs(pic[..., :3]).sum(axis=2) > 0)
    assert len(xs) > 50
    return int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)



def today(ctx, r, frames=4, t0=2.0, spin=0.05, size=(W, H)):
    """The same frames through `Renderer.draw` on a bound framebuffer."""
    s = scene_view()
    win = fbo(ctx, *size)
    for k in range(frames):
        shape_of(s).ang = [a + spin for a in shape_of(s).ang]
        win.use()
        ctx.viewport = (0, 0, *size)
        r.draw(s, W, H, t_now=t0 + k / 30)
        assert ctx.fbo is win
    # not released: a framebuffer released while bound makes the next
    # framebuffer made on this context raise GL_INVALID_OPERATION
    return px(ctx, win)


def drawn_solid(ctx, gh, size=(W, H), frames=4, t0=1.0):
    """Hands node `gh` settled `frames` frames at 30 fps (faded fully in)
    and drawn solid (`Ghost.draw_solid`) into a cleared framebuffer of its
    own with a depth buffer, as a scene's pass draws them: (colour, depth),
    the colour RGBA bytes and the depth floats, both bottom row first."""
    w, h = size
    tex, depth = ctx.texture(size, 4), ctx.depth_texture(size)
    fbo = ctx.framebuffer(color_attachments=[tex], depth_attachment=depth)
    for k in range(frames):
        fbo.use()
        ctx.viewport = (0, 0, w, h)
        ctx.clear(0.0, 0.0, 0.0, 0.0, depth=1.0)
        assert gh.draw_solid(gh.settle(t0 + k / 30, w / h))
    rgba = np.frombuffer(tex.read(), dtype=np.uint8).reshape(h, w, 4).astype(int)
    d = np.frombuffer(depth.read(), dtype="f4").reshape(h, w).copy()
    for res in (fbo, depth, tex):
        res.release()
    return rgba, d


def hand_mask(ctx, src, solid: bool = False) -> np.ndarray:
    """Where hands node 1 over `src` covers the frame, top row first: its
    hands alone over black, drawn solid as a scene with no camera wired
    draws them (the reference eye). `solid`: only where they cover it fully
    (the hands' own alpha 1)."""
    gh = Renderer(ctx).ghost_of("hands.1")
    gh.state.on, gh.source = True, src
    rgba, _ = drawn_solid(ctx, gh, (W, H), t0=0.0)
    rgba = rgba[::-1]
    return rgba[..., 3] == 255 if solid else rgba[..., :3].max(axis=2) > 0
