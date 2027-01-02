"""Helpers the effect-pass tests share: one section per effect family, each
drawing through `FxChain.run_one` or the renderer as the app does."""

from __future__ import annotations

import colorsys
import os
import shutil
import time

import frame_runs
import numpy as np
from support.faces_view import faces_view

from hyperspace.fx import FX_DIR, FxChain, FxState
from hyperspace.view import SHAPE, ShapeState, shape_of

# ---------------------------------------------------------------- the frame

FW, FH = 320, 200
# effects that are their input, unchanged, until a second input is wired: an aux
# (Displace, Blend, Drape, the Style), or a stack and a field (Mosh)
SECOND_INPUT = {"displace.1", "blend.1", "mosh.1", "drape.1", "style.1", "transfer.1"}

CONST = """// @blend {blend}
uniform float u_level; // @param 0 1 0.25 "Level" the constant
vec4 effect(vec2 uv) {{ return vec4(u_level, u_level * 2.0, u_level * 4.0, u_level); }}
"""


def write(d, name, text):
    (d / f"{name}.glsl").write_text(text)
    # the folder is watched by mtime; make each write a distinct one
    t = time.time() + len(list(d.iterdir()))
    os.utime(d / f"{name}.glsl", (t, t))


def render(ctx, fx: FxState, frames: int = 3, dream=None) -> np.ndarray:
    from hyperspace.render import Renderer
    fbo = ctx.framebuffer(color_attachments=[ctx.renderbuffer((FW, FH))])
    r = Renderer(ctx, fx=fx)
    r.fx.dream_source = dream               # the dream's worker, a fake
    r.wiring = frame_runs.of_fx(fx)  # the run the effects on make, as a load
    s = faces_view(mode=2, nodes={SHAPE: ShapeState(form=10, faces=True, bright=1.3)})
    shape_of(s).ang = [0.3, 0.7, 1.1, 0.5, 0.9, 1.3]
    for k in range(frames):
        fbo.use()
        ctx.viewport = (0, 0, FW, FH)
        r.draw(s, FW, FH, t_now=4.0 + k / 30)
    out = np.frombuffer(fbo.read(components=4), dtype=np.uint8).reshape(FH, FW, 4).copy()
    fbo.release()
    return out


def state(tmp_path, *, palette: bool = True) -> FxState:
    """The factory effects, with or without the palette file."""
    d = tmp_path / f"fx{len(list(tmp_path.iterdir()))}"
    shutil.copytree(FX_DIR, d, ignore=None if palette else shutil.ignore_patterns("palette.glsl"))
    return FxState(d)


def frame(ctx, fx: FxState, frames: int = 3) -> np.ndarray:
    from hyperspace.render import Renderer
    fbo = ctx.framebuffer(color_attachments=[ctx.renderbuffer((FW, FH))])
    r = Renderer(ctx, fx=fx)
    r.wiring = frame_runs.of_fx(fx)        # its run, as a load lands it
    s = faces_view(mode=2, nodes={SHAPE: ShapeState(form=10, faces=True, bright=1.3)})
    shape_of(s).ang = [0.3, 0.7, 1.1, 0.5, 0.9, 1.3]
    for k in range(frames):
        fbo.use()
        ctx.viewport = (0, 0, FW, FH)
        r.draw(s, FW, FH, t_now=4.0 + k / 30)
    out = np.frombuffer(fbo.read(components=4), dtype=np.uint8).reshape(FH, FW, 4).copy()
    fbo.release()
    return out


# ---------------------------------------------------------------- single passes on 64 x 48

W, H = 64, 48


def flat(rgb, a=255) -> np.ndarray:
    pic = np.zeros((H, W, 4), np.uint8)
    pic[...] = (*rgb, a)
    return pic


def vertical_edge() -> np.ndarray:
    """Black on the left half, white on the right: a hard vertical edge
    between columns W/2 - 1 and W/2."""
    pic = flat((0, 0, 0))
    pic[:, W // 2:, :3] = 255
    return pic


def white_line() -> np.ndarray:
    """A black frame with one white column down the middle, opaque."""
    pic = flat((0, 0, 0))
    pic[:, W // 2, :3] = 255
    return pic


def edges_run(ctx, picture: np.ndarray, **values) -> np.ndarray:
    """One `edges` pass over `picture` (H x W x 4, uint8, premultiplied) on a
    see-through ground: the pixels the tail leaves."""
    st = FxState()
    st.values["edges.1"].update(on=True, **values)
    chain = FxChain(ctx, st)
    src = ctx.texture((W, H), 4, np.ascontiguousarray(picture).tobytes())
    out = ctx.framebuffer(color_attachments=[ctx.texture((W, H), 4)])
    chain.run_one("edges.1", src, out, 0.0, opaque=0)
    assert ctx.error == "GL_NO_ERROR"
    px = np.frombuffer(out.read(components=4), dtype=np.uint8).reshape(H, W, 4).copy()
    for o in (src, out):
        o.release()
    return px


def light_run(ctx, name: str, picture: np.ndarray, t: float = 0.0, **values) -> np.ndarray:
    """One pass of `name` over `picture` on a see-through ground; the pixels
    the tail leaves."""
    name = name if "." in name else f"{name}.1"
    st = FxState()
    st.values[name].update(on=True, **values)
    chain = FxChain(ctx, st)
    src = ctx.texture((W, H), 4, np.ascontiguousarray(picture).tobytes())
    out = ctx.framebuffer(color_attachments=[ctx.texture((W, H), 4)])
    chain.run_one(name, src, out, t, opaque=0)
    assert ctx.error == "GL_NO_ERROR"
    px = np.frombuffer(out.read(components=4), dtype=np.uint8).reshape(H, W, 4).copy()
    for o in (src, out):
        o.release()
    return px


def distort_speckle() -> np.ndarray:
    rng = np.random.default_rng(7)
    pic = rng.integers(0, 256, (H, W, 4), dtype=np.uint8)
    pic[..., 3] = 255
    return pic


def distort_frames(ctx, name: str, picture: np.ndarray, times, **values) -> list[np.ndarray]:
    """One pass of `name` at each of `times` on one chain (the clocks run
    by the gap between calls; the first call sees phase 0)."""
    name = name if "." in name else f"{name}.1"
    st = FxState()
    st.values[name].update(on=True, **values)
    chain = FxChain(ctx, st)
    src = ctx.texture((W, H), 4, np.ascontiguousarray(picture).tobytes())
    out = ctx.framebuffer(color_attachments=[ctx.texture((W, H), 4)])
    shots = []
    for t in times:
        chain.run_one(name, src, out, t, opaque=1)
        assert ctx.error == "GL_NO_ERROR"
        shots.append(np.frombuffer(out.read(components=4), dtype=np.uint8)
                     .reshape(H, W, 4).copy())
    assert st.errors == {}
    for o in (src, out):
        o.release()
    return shots


def distort_modes(name: str) -> list[dict]:
    """Every value of every choice the effect has, one at a time."""
    from hyperspace.fx import parse
    file = name.split(".")[0]
    spec = parse(file, (FX_DIR / f"{file}.glsl").read_text())
    return [{p.key: k} for p in spec.params if p.choices for k in range(len(p.choices))]


# ---------------------------------------------------------------- the test card

CW, CH = 96, 64


def card_run(ctx, picture: np.ndarray, **values) -> np.ndarray:
    st = FxState()
    st.values["testcard.1"].update(on=True, **values)
    chain = FxChain(ctx, st)
    src = ctx.texture((CW, CH), 4, np.ascontiguousarray(picture).tobytes())
    out = ctx.framebuffer(color_attachments=[ctx.texture((CW, CH), 4)])
    chain.run_one("testcard.1", src, out, 0.0, opaque=0)
    assert ctx.error == "GL_NO_ERROR" and st.errors == {}
    px = np.frombuffer(out.read(components=4), dtype=np.uint8).reshape(CH, CW, 4).copy()
    for o in (src, out):
        o.release()
    return px


def card_speckle(seed: int) -> np.ndarray:
    pic = np.random.default_rng(seed).integers(0, 256, (CH, CW, 4), dtype=np.uint8)
    pic[..., 3] = 255
    return pic


# ---------------------------------------------------------------- wave table

WAVETABLE = "wavetable.1"


def wavetable_run(ctx, picture: np.ndarray, **values) -> np.ndarray:
    """`picture` (h, w, RGBA floats) through the effect on half floats, the
    pool's format, as the graph runs it."""
    st = FxState(FX_DIR)
    st.values[WAVETABLE].update(values)
    chain = FxChain(ctx, st)
    h, w = picture.shape[:2]
    (src, _), _ = chain.pool((w, h))
    src.write(picture.astype(np.float16).tobytes())
    out = ctx.texture((w, h), 4, dtype="f2")
    fbo = ctx.framebuffer(color_attachments=[out])
    chain.run_one(WAVETABLE, src, fbo, 0.0, opaque=0)
    assert chain.errors == {}
    got = np.frombuffer(out.read(), dtype=np.float16).reshape(h, w, 4).copy()
    fbo.release()
    out.release()
    return got


def wavetable_noise(w=192, h=120) -> np.ndarray:
    """Premultiplied half floats no two of which agree: a linear read that
    lands a step off shows (the alpha covers the colour, as a pass makes it)."""
    rgb = np.random.default_rng(3).random((h, w, 3), dtype=np.float32)
    return np.concatenate([rgb, rgb.max(axis=2, keepdims=True)], axis=2).astype(np.float16)


# ---------------------------------------------------------------- the palette

PW, PH = 180, 48          # every 2 degrees of hue across; saturation and brightness down


def rainbow() -> np.ndarray:
    """(PH, PW, 3) floats: hue across (0 -> 358 deg), saturation 0 -> 1 over the
    top half's rows, brightness 0 -> 1 over the bottom half's (the other at 1)."""
    img = np.zeros((PH, PW, 3))
    half = PH // 2
    for y in range(PH):
        s = y / (half - 1) if y < half else 1.0
        v = 1.0 if y < half else (y - half) / (PH - half - 1)
        for x in range(PW):
            img[y, x] = colorsys.hsv_to_rgb(x / PW, s, v)
    return img


def palette_run(ctx, **vals) -> tuple[np.ndarray, np.ndarray]:
    """The rainbow through the palette alone (on, mix 1, `vals`): (in, out), floats."""
    st = FxState()
    st.values["palette.1"].update(on=True, mix=1.0, **vals)
    chain = FxChain(ctx, st)
    src = rainbow()
    rgba = np.concatenate([src, np.ones((PH, PW, 1))], axis=2)
    tex = ctx.texture((PW, PH), 4, (rgba * 255 + 0.5).astype(np.uint8).tobytes())
    out = ctx.texture((PW, PH), 4)
    fbo = ctx.framebuffer(color_attachments=[out])
    ctx.viewport = (0, 0, PW, PH)
    chain.run_one("palette.1", tex, fbo, 0.0)
    assert ctx.error == "GL_NO_ERROR" and chain.error("palette") in ("", None)
    px = np.frombuffer(fbo.read(components=4), dtype=np.uint8).reshape(PH, PW, 4)
    got = px[..., :3].astype(float) / 255.0
    inp = np.frombuffer(tex.read(), dtype=np.uint8).reshape(PH, PW, 4)[..., :3] / 255.0
    for o in (fbo, out, tex):
        o.release()
    chain.release()
    return inp, got


def hsv(img: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Hue (degrees), saturation, value of every pixel."""
    flat_ = img.reshape(-1, 3)
    h, s, v = np.array([colorsys.rgb_to_hsv(*p) for p in flat_]).T
    return h * 360.0, s, v


def in_arc(h: np.ndarray, lo: float, hi: float, tol: float) -> np.ndarray:
    """Whether each hue sits on the arc lo -> hi (up the wheel), within tol degrees."""
    arc = (hi - lo) % 360.0
    return ((h - lo + tol) % 360.0) <= arc + 2 * tol


# ---------------------------------------------------------------- the curve

KW, KH = 16, 8


def ramp():
    """A premultiplied, opaque grey ramp across, a colour per row."""
    x = np.linspace(0, 255, KW).round().astype(np.uint8)
    px = np.zeros((KH, KW, 4), np.uint8)
    for row, tint in enumerate([(1, 1, 1), (1, 0, 0), (0, 1, 0), (0, 0, 1),
                                (1, 1, 0), (0, 1, 1), (1, 0, 1), (1, 0.5, 0.25)]):
        for c in range(3):
            px[row, :, c] = (x * tint[c]).round().astype(np.uint8)
    px[..., 3] = 255
    return px


def curve(ctx, shape, invert=0, px=None):
    st = FxState()
    st.values["curve.1"].update(on=True, mix=1.0, shape=shape, invert=invert)
    chain = FxChain(ctx, st)
    px = ramp() if px is None else px
    src = ctx.texture((KW, KH), 4, px.tobytes())
    out = ctx.framebuffer(color_attachments=[ctx.texture((KW, KH), 4)])
    chain.run_one("curve.1", src, out, 0.0, opaque=0, res=(KW, KH))
    assert chain.errors == {} and ctx.error == "GL_NO_ERROR"
    return np.frombuffer(out.read(components=4), np.uint8).reshape(KH, KW, 4).astype(int)


# ---------------------------------------------------------------- the colour generator

OW, OH = 32, 16


def colour_run(ctx, picture=None, t=0.0, **values) -> np.ndarray:
    st = FxState()
    st.values["colour.1"].update(on=True, **values)
    chain = FxChain(ctx, st)
    pic = picture if picture is not None else np.zeros((OH, OW, 4), np.uint8)
    src = ctx.texture((OW, OH), 4, np.ascontiguousarray(pic).tobytes())
    out = ctx.framebuffer(color_attachments=[ctx.texture((OW, OH), 4)])
    chain.run_one("colour.1", src, out, t, opaque=0)
    assert ctx.error == "GL_NO_ERROR" and st.errors == {}
    px = np.frombuffer(out.read(components=4), dtype=np.uint8).reshape(OH, OW, 4).copy()
    for o in (src, out):
        o.release()
    return px


def colour_want(h, s, v):
    return np.array([round(255 * c) for c in colorsys.hsv_to_rgb(h % 1.0, s, v)])


# ---------------------------------------------------------------- the dream through the renderer

def dream_rig(ctx, source=None, values=None):
    from hyperspace import graph as G
    from hyperspace.render import Renderer
    r = Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    section = {"frame": "wired",
               "nodes": [{"kind": "effect", "file": n} for n in ("colour", "dream")],
               "wires": [{"from": a, "to": b} for a, b in
                         (("colour.1.slot.1", "dream.1.slot.1.image"), ("dream.1.slot.1", "output.1.image"))]}
    spec = G.read_graph(section, effects=set(FxState().specs))
    assert not spec.notes, spec.notes
    r.wiring = spec.wiring()
    r.fx.dream_source = source
    r.fx.state.values["colour.1"].update({"on": True, "hue": 0.0, "saturation": 1.0,
                                       "value": 1.0})
    r.fx.state.values["dream.1"]["on"] = True
    for name, v in (values or {}).items():
        r.fx.state.values[name if "." in name else f"{name}.1"].update(v)
    return r


def dream_draw(ctx, r, t, size=(32, 24)):
    from support.graph_faces import _faces, _fbo, _px

    from hyperspace.outputs import OutputDraw, Switches
    v = OutputDraw(Switches(), size, target=_fbo(ctx, *size))
    r.draw_outputs(_faces(), *size, 1.0, [v], t_now=t)
    assert ctx.error == "GL_NO_ERROR"
    return _px(v.target)[size[1] // 2, size[0] // 2]
