"""Helpers the Mandelbrot render tests share: the effect's values, the numpy
oracles and float32 twins, a chain rig, and the drive measures."""

from __future__ import annotations

import numpy as np

from hyperspace import mandel as M
from hyperspace.fx import FxChain, FxState

SEAHORSE = complex(-0.743643887037151, 0.131825904205330)
SEA = SEAHORSE
W, H = 64, 48

JULIA = {"slice": 1.0, "centre_x": 0.0, "centre_y": 0.0, "zoom": 1.7, "c_x": -0.8, "c_y": 0.156,
         "iters": 300.0}


def values(**kw) -> dict:
    """The effect's defaults as FxState holds them, with `kw` over them."""
    v = dict(FxState().values["mandel.1"])
    v.update(kw)
    return v


def counts(n, inside) -> np.ndarray:
    return np.where(inside, -1.0, n)


def mismatch(a, b) -> float:
    """The share of pixels whose counts differ by more than one step."""
    return float(np.mean(np.abs(a - b) > 1.0))


def apart(a, b, rel=0.02) -> float:
    """The share of pixels whose counts differ by more than a step and more
    than `rel` of the count: a settle count is smooth and runs to thousands,
    so float32's last bits move it by a fraction of a step at 1474.87 and by
    a few steps at 6000 — neither is a different colour."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    return float(np.mean(np.abs(a - b) > np.maximum(1.0, rel * np.abs(a))))


class Tex:
    size = (M.REF_W, 1)


class Rig:
    """One chain, a source and a float target the effect paints into."""

    def __init__(self, ctx, w=W, h=H):
        self.ctx, self.w, self.h = ctx, w, h
        self.st = FxState()
        self.v = self.st.values["mandel.1"]
        self.v.update(on=True, cycle=4096.0)
        self.chain = FxChain(ctx, self.st)
        self.src = ctx.texture((w, h), 4)
        self.out = ctx.framebuffer(color_attachments=[ctx.texture((w, h), 4, dtype="f4")])

    def shot(self, **kw) -> np.ndarray:
        self.v.update(kw)
        self.chain.run_one("mandel.1", self.src, self.out, 0.0, opaque=1)
        assert self.ctx.error == "GL_NO_ERROR"
        assert not self.chain.errors, self.chain.errors
        return (np.frombuffer(self.out.read(components=4, dtype="f4"), np.float32)
                .reshape(self.h, self.w, 4).copy())

    def steps(self, **kw) -> np.ndarray:
        """The pass's counts back from Output steps (cycle above the cap, so
        brightness = count / cycle), the inside -1."""
        px = self.shot(**kw)
        n = px[..., 0].astype(np.float64) * self.v["cycle"]
        return np.where(n == 0, -1.0, n)

    @property
    def stats(self) -> dict:
        return self.chain.mandel.states["mandel.1"].stats

    def release(self):
        self.chain.release()
        self.src.release()
        self.out.release()


def twin_direct(v, w=W, h=H):
    """The shader's direct tier in numpy float32, periodicity and all."""
    zoom = float(v["zoom"])
    q = (complex(v["centre_x"], v["centre_y"]) + M.offsets(w, h, zoom)).astype(np.complex64)
    c, z0 = M.terms(q, v)
    n, ins = M.escape_counts(c.astype(np.complex64), np.complex64(z0) if np.isscalar(z0)
                             else z0.astype(np.complex64), int(v["power"]), M.steps(v),
                             periodic_eps=M.view_height(zoom) / h * M.PERIOD_EPS,
                             dtype=np.complex64)
    return counts(n, ins)


def oracle(v, w=W, h=H):
    q = complex(v["centre_x"], v["centre_y"]) + M.offsets(w, h, float(v["zoom"]))
    c, z0 = M.terms(q, v)
    return counts(*M.escape_counts(c, z0, int(v["power"]), M.steps(v)))


def brightness_change(v, key, delta, w=64, h=36, it=300):
    def pic(vv):
        q = complex(vv["centre_x"], vv["centre_y"]) + M.offsets(w, h, vv["zoom"])
        c, z = M.terms(q, vv)
        n, ins = M.escape_counts(c, z, int(vv["power"]), it)
        return np.where(ins, 0.0, 1 - np.abs(1 - np.mod(n / 64.0, 2.0)))
    return float(np.mean(np.abs(pic({**v, key: v[key] + delta}) - pic(v))))


def held(v, rate_key, seconds=1.0, fps=60):
    spec = FxState().specs["mandel.1"]
    v = dict(v, **{rate_key: 1.0})
    for _ in range(int(seconds * fps)):
        M.advance(spec, v, 1 / fps)
    return v
