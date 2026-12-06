"""Helpers the render tests of this batch share: a card for the faces, a renderer
with the hands over an effect, frames on a stand-in window."""

from __future__ import annotations

import numpy as np
import pytest
from support.faces_view import faces_view
from support.ghost import tracker
from support.outputs import ECHOES, with_echoes

from hyperspace.view import SHAPE, ShapeState, ViewState, shape_of
from tools.migration.graphmigrate import wired_wiring

moderngl = pytest.importorskip("moderngl")

VIEW = {"ang": [0.3, 0.7, 1.1, 0.5, 0.9, 1.3], "yaw": 0.4, "pitch": 0.25}
FW, FH = 480, 320
DW, DH = 480, 320


def echo_view(s: ViewState) -> ViewState:
    """`s` with a delay keeping `ECHOES` frames, one every frame: harmless
    where none is wired."""
    from hyperspace.view import DelayState

    s.nodes["delay.1"] = DelayState(depth=ECHOES)
    return s


class CardMedia:
    """The renderer's media channels for a test: `pixels` (H×W×4 uint8, top
    row first) on channel a, nothing on the others."""

    def __init__(self, pixels):
        from hyperspace.media.frame import MediaFrame

        self.f = MediaFrame(np.ascontiguousarray(pixels), 0.0, 0)

    def frame(self, c: str):
        return self.f if c == "a" else None


def carded(r, card):
    """Renderer `r` with `card` (a `CardMedia`) as its channels."""
    r.media = card
    return r


def window(ctx, w=160, h=100):
    """A stand-in for the render window's default framebuffer."""
    win = ctx.framebuffer(color_attachments=[ctx.renderbuffer((w, h), 4)])
    win.use()
    ctx.viewport = (0, 0, w, h)
    return win


def pixels(win):
    return np.frombuffer(win.read(components=3), dtype=np.uint8).astype(int)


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


def hands():
    """Two synthetic hands."""
    return tracker()


def ragged():
    """Two hands whose right skeleton has a digit one bone short: `ghost.pose`
    raises on it."""
    src = hands()
    right = dict(src.skeleton["right"])
    right["digits"] = [list(d) for d in right["digits"]]
    right["digits"][2] = right["digits"][2][:3]
    src.skeleton["right"] = right
    return src


def dim_renderer(ctx, *, effect=True, with_hands=True, bg_alpha=1.0):
    """A renderer with an effect on and the ghost hands over it."""
    from hyperspace.fx import FxState
    from hyperspace.render import Renderer
    from tools.migration.graphmigrate import wiring_of
    fx = FxState()
    fx.values["warp.1"]["on"] = effect
    r = Renderer(ctx, fx=fx)
    r.wiring = wired_wiring(wiring_of(fx))  # its run, as a load lands it
    r.bg_alpha = bg_alpha
    r.ghost_of("hands.1").state.on, r.ghost_of("hands.1").state.alpha = with_hands, 1.0
    r.hands_source = hands() if with_hands else None
    return r


def dim_frames(ctx, r, dim, frames=4, t0=2.0, spin=0.0):
    """RGBA (as ints) after `frames` frames at 30 fps with the master at
    `dim` (None: left as the renderer has it)."""
    fbo = ctx.framebuffer(color_attachments=[ctx.renderbuffer((DW, DH), 4)])
    if dim is not None:
        r.dim = dim
    s = echo_view(faces_view(mode=2, nodes={SHAPE: ShapeState.at(form=10, ang=list(VIEW["ang"]),
                                                                   yaw=VIEW["yaw"],
                                                                   pitch=VIEW["pitch"],
                                                                   faces=True)}))
    for k in range(frames):
        shape_of(s).ang = [a + spin for a in shape_of(s).ang]
        fbo.use()
        ctx.viewport = (0, 0, DW, DH)
        r.draw(s, DW, DH, t_now=t0 + k / 30)
        assert ctx.fbo is fbo and ctx.viewport == (0, 0, DW, DH)   # ends on its target
    out = np.frombuffer(fbo.read(components=4), dtype=np.uint8).reshape(DH, DW, 4)[::-1]
    fbo.release()
    assert ctx.error == "GL_NO_ERROR"
    return out.astype(int)


def card(kind="quarters"):
    """A picture to recognise, on channel a (`CardMedia`): four pure
    quarters (red, green over blue, yellow) or four horizontal bands (red,
    green, blue, yellow from the top)."""
    n = 64
    img = np.zeros((n, n, 4), dtype=np.uint8)
    img[..., 3] = 255
    red, green, blue, yellow = (255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0)
    if kind == "quarters":
        img[: n // 2, : n // 2, :3], img[: n // 2, n // 2 :, :3] = red, green
        img[n // 2 :, : n // 2, :3], img[n // 2 :, n // 2 :, :3] = blue, yellow
    else:
        for k, c in enumerate((red, green, blue, yellow)):
            img[k * n // 4 : (k + 1) * n // 4, :, :3] = c
    return CardMedia(img)


def face_view(bitmap="", **kw) -> ViewState:
    """A tesseract's faces alone, big in the window: no lines, no points.
    `bitmap` (a card) puts channel a on the faces: the renderer drawing it
    holds the card as its channels (`carded`)."""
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
    """An FxState with `names` on, for the faces: `wire` wires them there."""
    from hyperspace.fx import FxState

    fx = FxState()
    for n in names:
        fx.values[n if "." in n else f"{n}.1"].update(on=True, **values)
    fx.aimed = tuple(n if "." in n else f"{n}.1" for n in names)
    return fx


def wire(r, s):
    """`r`'s wiring as a load lands it for these values: the effects `aimed`
    for the faces that are on, by order, wired `pattern → … → shape.faces`;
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
    top row first. Every frame has to end on the window. The renderer is
    wired for its values first (`wire`)."""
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


def unused(r) -> bool:
    """Nothing of the face target is allocated (no picture, no texture at
    FACE_PIC², no faces chain)."""
    return (r.face_pic.tex is None and r.face_pic.fbo is None and not hasattr(r, "face_fx")
            and not getattr(r, "_pools", {}) and r._pic is None)


class Raises:
    def __init__(self, what):
        self.what = what

    def render(self, *a, **k):
        raise RuntimeError(self.what)
