"""Helpers the field-of-copies render tests share: small frames of the scene
pass with the copies' offsets, the frozen grid, a renderer with effects and
hands, the faces' picture card."""

from __future__ import annotations

import math

import numpy as np
from support.faces_view import faces_view
from support.ghost import tracker
from support.outputs import ECHOES, with_echoes

from hyperspace.view import SHAPE, ShapeState, ViewState, shape_of
from tools.migration.graphmigrate import wired_wiring

VIEW = {"ang": [0.3, 0.7, 1.1, 0.5, 0.9, 1.3], "yaw": 0.4, "pitch": 0.25}
FW, FH = 480, 320
DW, DH = 480, 320
LW, LH = 160, 120


def _echo_view(s: ViewState) -> ViewState:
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


def _carded(r, card):
    """Renderer `r` with `card` (a `CardMedia`) as its channels."""
    r.media = card
    return r


def _hands():
    """Two synthetic hands."""
    return tracker()


def _rgba(ctx, fbo, w, h, samples=0):
    """Pixels of `fbo`; a multisampled one is resolved by blit first, the
    way the window's is at swap."""
    import numpy as np

    if samples:
        flat = ctx.framebuffer(color_attachments=[ctx.renderbuffer((w, h))])
        ctx.copy_framebuffer(flat, fbo)
        data = flat.read(components=4)
        flat.release()
    else:
        data = fbo.read(components=4)
    return np.frombuffer(data, dtype=np.uint8).reshape(h, w, 4).copy()


def _dim_renderer(ctx, *, effect=True, hands=True, bg_alpha=1.0, echoes=False):
    """A renderer with an effect on and the ghost hands over it."""
    from hyperspace.fx import FxState
    from hyperspace.render import Renderer
    from tools.migration.graphmigrate import wiring_of
    fx = FxState()
    fx.values["warp.1"]["on"] = effect
    r = Renderer(ctx, fx=fx)
    r.wiring = wired_wiring(wiring_of(fx))  # its run, as a load lands it
    r.bg_alpha = bg_alpha
    r.ghost_of("hands.1").state.on, r.ghost_of("hands.1").state.alpha = hands, 1.0
    r.hands_source = _hands() if hands else None
    if echoes:
        # a tracer from public parts
        from tools.migration.graphmigrate import specs_of, state_values, wiring_for
        with_echoes(r, wiring_for(state_values(fx), specs_of(fx), wired=False))
    return r


def _inst_view(n) -> ViewState:
    s = faces_view(mode=2, nodes={SHAPE: ShapeState.at(form=10, ang=list(VIEW["ang"]),
                                                         yaw=VIEW["yaw"], pitch=VIEW["pitch"],
                                                         faces=True, points=True, lines=True)})
    s.instances = n
    return s


def _inst_frames(ctx, r, counts, t0=2.0, spin=0.05):
    """One frame per entry of `counts` on a stand-in window, 30 fps apart;
    the last as RGBA ints. Every frame has to end on the window."""
    win = ctx.framebuffer(color_attachments=[ctx.renderbuffer((DW, DH), 4)])
    s = _echo_view(_inst_view(1))
    for k, n in enumerate(counts):
        s.instances = n
        shape_of(s).ang = [a + spin for a in shape_of(s).ang]
        win.use()
        ctx.viewport = (0, 0, DW, DH)
        r.draw(s, DW, DH, t_now=t0 + k / 30)
        assert ctx.fbo is win and ctx.viewport == (0, 0, DW, DH), f"frame {k} (count {n})"
    out = np.frombuffer(win.read(components=4), dtype=np.uint8).reshape(DH, DW, 4)[::-1]
    win.release()
    assert ctx.error == "GL_NO_ERROR"
    return out.astype(int)


def _card(kind="quarters"):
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


def _hue(px):
    """Each pixel of an (…, 3+) int array as 'r', 'g', 'b', 'y', or '' for
    too dark or mixed to call."""
    r, g, b = px[..., 0], px[..., 1], px[..., 2]
    out = np.full(px.shape[:-1], "", dtype="<U1")
    lit = np.maximum(np.maximum(r, g), b) >= 16
    out[lit & (r > 3 * g) & (r > 3 * b)] = "r"
    out[lit & (g > 3 * r) & (g > 3 * b)] = "g"
    out[lit & (b > 3 * r) & (b > 3 * g)] = "b"
    out[lit & (r > 3 * b) & (g > 3 * b) & (np.abs(r - g) * 4 <= r)] = "y"
    return out


def _face_view(bitmap="", **kw) -> ViewState:
    """A tesseract's faces alone, big in the window: no lines, no points.
    `bitmap` (a card) puts channel a on the faces — the wire `media.a →
    pattern.1.media` `_wire` makes of this view's `media` (an old loadable patch's
    `view.media`): the renderer drawing it holds the card as its channels
    (`_carded`)."""
    s = faces_view(media_scale=1.0, nodes={SHAPE: ShapeState.at(
        form=3, ang=list(VIEW["ang"]), yaw=VIEW["yaw"], pitch=VIEW["pitch"], faces=True,
        lines=False, points=False, bright=2.0, zoom=1.6)})
    s.media = 1 if bitmap else 0
    shape = shape_of(s)
    for k, v in kw.items():
        setattr(shape if hasattr(shape, k) else s, k, v)
    return s

def _aimed(*names, **values):
    """An FxState with `names` on, for the faces: `_wire` wires them there,
    as a load of an old loadable patch aiming them at the faces (`target` 1) does —
    `aimed`, this file's own note of them (there is no target param)."""
    from hyperspace.fx import FxState

    fx = FxState()
    for n in names:
        fx.values[n if "." in n else f"{n}.1"].update(on=True, **values)
    fx.aimed = tuple(n if "." in n else f"{n}.1" for n in names)
    return fx


def _shown():
    """The picture as seeded, on the faces: a pass that changes nothing
    (Hue cycle at a mix of one in a million, its clock stopped)."""
    return _aimed("hueturn", mix=1e-6, speed=0.0)


def _wire(r, s):
    """`r`'s wiring as a load lands it for these values (`graphmigrate.wiring_for`): the effects `_aimed` for the faces that are
    on, by order, wired `pattern → … → shape.faces`; the view's channel
    (`_face_view`) wired into `pattern.1.media`; the others on in the run."""
    from tools.migration.graphmigrate import specs_of, state_values, wiring_for

    st = r.fx.state
    values = state_values(st)
    values.update({f"{n}.target": 1 for n in getattr(st, "aimed", ())})
    values["view.media"] = int(getattr(s, "media", 0) or 0)
    # a tracer where `r.echoes` asks (`support.outputs.with_echoes`)
    words = wiring_for(values, specs_of(st), wired=False)
    if getattr(r, "echoes", False):
        with_echoes(r, words)
    else:
        r.wiring = wired_wiring(words)
    return r


def _fdraw(ctx, r, s, w=FW, h=FH, t=2.0, frames=1, spin=0.0, samples=0):
    """`frames` frames on a stand-in window; the last as (h, w, 4) ints,
    top row first. Every frame has to end on the window. The renderer is
    wired for its values first (`_wire`)."""
    _wire(r, s)
    win = ctx.framebuffer(color_attachments=[ctx.renderbuffer((w, h), 4, samples=samples)])
    for k in range(frames):
        shape_of(s).ang = [a + spin for a in shape_of(s).ang]
        win.use()
        ctx.viewport = (0, 0, w, h)
        r.draw(s, w, h, t_now=t + k / 30)
        assert ctx.fbo is win and ctx.viewport == (0, 0, w, h)
    out = _rgba(ctx, win, w, h, samples)[::-1].astype(int)
    win.release()
    assert ctx.error == "GL_NO_ERROR"
    return out


def _cover(ctx, r, w=FW, h=FH):
    """Where the last scene pass drew a face: (h, w) bools, top row first.
    (`_draw_cover` binds again what was bound before — a live
    framebuffer here, `_fdraw`'s window being released.)"""
    bound = ctx.framebuffer(color_attachments=[ctx.renderbuffer((1, 1), 4)])
    bound.use()
    tex = r._draw_cover(w, h)
    got = np.frombuffer(tex.read(), dtype=np.uint8).reshape(h, w)[::-1] > 0
    return got


def _count_pictures(r, calls: list) -> None:
    """Every faces' picture `r` makes from now on, appended to `calls`."""
    real = r._face_picture

    def spy(*a, **k):
        got = real(*a, **k)
        if got is not None:
            calls.append(got)
        return got

    r._face_picture = spy


def _unused(r) -> bool:
    """Nothing of the face target is allocated (no picture, no
    texture at FACE_PIC², no faces chain)."""
    return (r.face_pic.tex is None and r.face_pic.fbo is None and not hasattr(r, "face_fx")
            and not getattr(r, "_pools", {}) and r._pic is None)


def _frozen_grid(n: int, layout: int = 0):
    """The four lines `draw_scene` had before layouts, frozen: what
    "the frame it was" means below. The layout is ignored."""
    cols = math.ceil(math.sqrt(n))
    rows = math.ceil(n / cols)
    k = np.arange(n, dtype=np.float32)
    gx = k % cols - (cols - 1) / 2      # grid position about the centre
    gy = k // cols - (rows - 1) / 2
    return gx, gy


def _layout_view(n, layout=0, motion=0, **kw) -> ViewState:
    """`n` copies of the tesseract in `layout`; `kw` the deck's fields or
    its shape's (its placement among them)."""
    s = faces_view(mode=2, instances=n, inst_layout=layout, inst_motion=motion, inst_amp=0.4,
                  nodes={SHAPE: ShapeState.at(form=3, ang=list(VIEW["ang"]), yaw=VIEW["yaw"],
                                              pitch=VIEW["pitch"], faces=True, points=True,
                                              lines=True, zoom=0.3)})
    shape = shape_of(s)
    for k, v in kw.items():
        setattr(shape if hasattr(shape, k) else s, k, v)
    return s


def _offsets(s, w, h, place=None):
    """Every copy's centre from the camera's (the viewport's centre plus the
    pan), as `field.field` places them before the cull: what the pre-field
    renderer called the copies' offsets. `place` the shape's state (None:
    the deck's shape)."""
    from hyperspace import field

    place = shape_of(s) if place is None else place
    rows = field.field(s, w, h, place=place)
    pan = place.pan
    return rows[:, :2] - np.array([w / 2 + pan[0], h / 2 + pan[1]], dtype=np.float32)


def _legacy_offsets(s, rows, w, h):
    """`Renderer._legacy_field`'s world rows as on-screen px from the
    camera's centre, y down: × the zoom, through the default eye."""
    from hyperspace.render import SCALE

    k = SCALE * min(w, h) * max(float(shape_of(s).zoom), 1e-3)
    return np.stack([rows[:, 0] * k, -rows[:, 1] * k], axis=1).astype(np.float32)


def _scene(ctx, r, s, t=2.0):
    """One `draw_scene` into a small framebuffer: (pixels as RGBA ints, the
    copies' offsets in px from the camera's centre for each time the pass
    asked for the field — once a pass that draws anything, never one with
    no copies). The field is field.py's (Fit, a lattice) or the flat
    field as it always was (`_legacy_field`), whichever the pass asked.
    The motion's phase is the one `t` seconds at `inst_rate` give (the
    host integrates it, `ViewState.integrate`)."""
    s.inst_phase = t * s.inst_rate
    seen = []
    real = r._field
    r._field = lambda s_, w, h, place=None: (seen.append(_offsets(s_, w, h, place)),
                                             real(s_, w, h, place))[1]
    real_legacy = r._legacy_field
    r._legacy_field = lambda s_: (seen.append(_legacy_offsets(s_, real_legacy(s_), LW, LH)),
                                  real_legacy(s_))[1]
    fbo = ctx.framebuffer(color_attachments=[ctx.renderbuffer((LW, LH), 4)])
    fbo.use()
    ctx.viewport = (0, 0, LW, LH)
    try:
        r.draw_scene(s, LW, LH, t_now=t)
        out = np.frombuffer(fbo.read(components=4), dtype=np.uint8).reshape(LH, LW, 4)
    finally:
        del r._field, r._legacy_field
        fbo.release()
    assert ctx.error == "GL_NO_ERROR"
    return out.astype(int), seen
