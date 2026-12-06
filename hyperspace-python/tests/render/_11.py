"""Helpers the effect-clock render tests share: a face view, effects aimed at
the faces, a renderer wired for its values, frames on a stand-in window."""

from __future__ import annotations

import numpy as np
from support.faces_view import faces_view
from support.outputs import with_echoes

from hyperspace.view import SHAPE, ShapeState, ViewState, shape_of
from tools.migration.graphmigrate import wired_wiring

VIEW = {"ang": [0.3, 0.7, 1.1, 0.5, 0.9, 1.3], "yaw": 0.4, "pitch": 0.25}
FW, FH = 480, 320


def rgba(ctx, fbo, w, h, samples=0):
    """Pixels of `fbo`; a multisampled one is resolved by blit first, the
    way the window's is at swap."""
    if samples:
        flat = ctx.framebuffer(color_attachments=[ctx.renderbuffer((w, h))])
        ctx.copy_framebuffer(flat, fbo)
        data = flat.read(components=4)
        flat.release()
    else:
        data = fbo.read(components=4)
    return np.frombuffer(data, dtype=np.uint8).reshape(h, w, 4).copy()


def face_view(bitmap="", **kw) -> ViewState:
    """A tesseract's faces alone, big in the window: no lines, no points."""
    s = faces_view(media_scale=1.0, nodes={SHAPE: ShapeState.at(form=3, ang=list(VIEW["ang"]),
                                                               yaw=VIEW["yaw"], pitch=VIEW["pitch"],
                                                               faces=True, lines=False,
                                                               points=False, bright=2.0, zoom=1.6)})
    s.media = 1 if bitmap else 0
    shape = shape_of(s)
    for k, v in kw.items():
        setattr(shape if hasattr(shape, k) else s, k, v)
    return s


def aimed(*names, **values):
    """An FxState with `names` on, for the faces: `wire` wires them there,
    as a load of a patch aiming them at the faces (`target` 1) does."""
    from hyperspace.fx import FxState

    fx = FxState()
    for n in names:
        fx.values[n if "." in n else f"{n}.1"].update(on=True, **values)
    fx.aimed = tuple(n if "." in n else f"{n}.1" for n in names)
    return fx


def wire(r, s):
    """`r`'s wiring as a load lands it for these values: the effects `aimed`
    for the faces that are on, by order, wired `pattern -> ... -> shape.faces`;
    the view's channel wired into `pattern.1.media`; the others on in the run."""
    from tools.migration.graphmigrate import specs_of, state_values, wiring_for

    st = r.fx.state
    values = state_values(st)
    values.update({f"{n}.target": 1 for n in getattr(st, "aimed", ())})
    values["view.media"] = int(getattr(s, "media", 0) or 0)
    words = wiring_for(values, specs_of(st), wired=False)
    if getattr(r, "echoes", False):
        with_echoes(r, words)
    else:
        r.wiring = wired_wiring(words)
    return r


def fdraw(ctx, r, s, w=FW, h=FH, t=2.0, frames=1, spin=0.0, samples=0):
    """`frames` frames on a stand-in window; the last as (h, w, 4) ints,
    top row first. The renderer is wired for its values first (`wire`)."""
    wire(r, s)
    win = ctx.framebuffer(color_attachments=[ctx.renderbuffer((w, h), 4, samples=samples)])
    for k in range(frames):
        shape_of(s).ang = [a + spin for a in shape_of(s).ang]
        win.use()
        ctx.viewport = (0, 0, w, h)
        r.draw(s, w, h, t_now=t + k / 30)
        assert ctx.fbo is win and ctx.viewport == (0, 0, w, h)
    out = rgba(ctx, win, w, h, samples)[::-1].astype(int)
    win.release()
    assert ctx.error == "GL_NO_ERROR"
    return out
