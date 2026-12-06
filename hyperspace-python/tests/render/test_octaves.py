"""Octaves (`shaders/fx/octaves.glsl`): Perlin noise summed in octaves.

What is held:

- **It is a patch of Noises.** Octave k is Noise at Scale × 2^k, its field port
  the Point's field shifted by OFFSET × k of its own cells, weighted Roughness^k
  over the root of the weights' squares; the file equals that sum read back from real Noise
  passes, drifting, to float32 rounding.
- **One octave is Noise**, and so is Roughness 0, whatever the count.
- **The count changes the detail, not the height**: every count and Roughness
  keeps one octave's spread and stays about −1 … 1, and each octave added makes
  the field finer.
- **Out flow's x is Out value.**
- **Only Roughness takes a field**: Octaves counts, Out is a choice, Scale and
  Drift are the clock's rates."""

from __future__ import annotations

from itertools import pairwise

import numpy as np
import pytest

from hyperspace.fx import FxChain, FxState, knob_refusal

moderngl = pytest.importorskip("moderngl")

W, H = 96, 64
OFFSET = np.array([0.618034, 0.414214])      # octaves.glsl's OFFSET
TIMES = (0.0, 0.2, 0.45)                     # three frames: the drift moves twice


def _centred():
    x = (np.arange(W) + 0.5) / W
    y = (np.arange(H) + 0.5) / H
    xx, yy = np.meshgrid(x, y)
    return np.stack([(xx - 0.5) * W / H, yy - 0.5], -1)


class _Rig:
    def __init__(self, ctx):
        self.ctx = ctx
        self.src = ctx.texture((W, H), 4, bytes(W * H * 4))

    def target(self):
        return self.ctx.framebuffer(color_attachments=[self.ctx.texture((W, H), 4, dtype="f4")])

    def vector(self, v: np.ndarray):
        f = np.zeros((H, W, 4), np.float32)
        f[..., :2], f[..., 3] = v, 1.0
        return self.ctx.texture((W, H), 4, f.tobytes(), dtype="f4")

    @staticmethod
    def read(fbo) -> np.ndarray:
        # the texture itself: a float framebuffer's read may be clamped to 0–1
        return np.frombuffer(fbo.color_attachments[0].read(), np.float32).reshape(H, W, 4).copy()

    def chain(self, values: dict[str, dict], instances: dict[str, int] | None = None):
        st = FxState()
        if instances:
            st.set_node_counts(instances)
        for n, v in values.items():
            st.values[n if "." in n else f"{n}.1"].update(on=True, **v)
        return FxChain(self.ctx, st)

    def octaves(self, times=TIMES, field=None, **v) -> np.ndarray:
        c, fbo = self.chain({"octaves": v}), self.target()
        for t in times:
            c.run_one("octaves.1", self.src, fbo, t, opaque=1, res=(W, H), field=field)
        assert c.errors == {} and self.ctx.error == "GL_NO_ERROR", c.errors
        c.release()
        return self.read(fbo)

    def noises(self, n, scale, drift, times=TIMES) -> list[np.ndarray]:
        """Noise at Scale × 2^k for k < n, each read from the point shifted by
        OFFSET × k of its own cells, after the same frames."""
        names = ["noise.1"] + [f"noise.{k + 1}" for k in range(1, n)]
        c = self.chain({m: {"out": 0, "scale": scale * 2.0 ** k, "drift": drift}
                        for k, m in enumerate(names)}, {"noise": n} if n > 1 else None)
        fbos = [self.target() for _ in names]
        fields = [self.vector(_centred() + OFFSET * k / (scale * 2.0 ** k)) for k in range(n)]
        for t in times:
            for m, fbo, f in zip(names, fbos, fields):
                c.run_one(m, self.src, fbo, t, opaque=1, res=(W, H), field=f)
        assert c.errors == {} and self.ctx.error == "GL_NO_ERROR", c.errors
        c.release()
        return [self.read(f)[..., 0] for f in fbos]


@pytest.mark.parametrize("n,rough,scale,drift", [(2, 0.5, 2.0, 0.0), (5, 0.5, 2.0, 3.0),
                                                 (8, 0.7, 1.0, 1.5), (4, 1.0, 5.0, 0.5)])
def test_octaves_is_the_weighted_sum_of_noises(ctx, n, rough, scale, drift):
    rig = _Rig(ctx)
    got = rig.octaves(octaves=n, roughness=rough, scale=scale, drift=drift)
    w = rough ** np.arange(n)
    want = sum(wk * f for wk, f in zip(w, rig.noises(n, scale, drift))) / np.sqrt((w * w).sum())
    assert got[..., 3].max() == 0.0                      # a scalar field
    assert np.allclose(got[..., 0], want, atol=2e-4), float(np.abs(got[..., 0] - want).max())


def test_one_octave_and_roughness_zero_are_noise(ctx):
    rig = _Rig(ctx)
    noise = rig.noises(1, 2.0, 2.0)[0]
    for v in ({"octaves": 1}, {"octaves": 6, "roughness": 0.0}):
        got = rig.octaves(scale=2.0, drift=2.0, **v)[..., 0]
        assert np.allclose(got, noise, atol=1e-6), v


def test_the_count_adds_detail_not_height(ctx):
    rig = _Rig(ctx)
    one = rig.octaves(octaves=1, scale=2.0)[..., 0].std()
    for rough in (0.3, 0.5, 1.0):
        fineness = []
        for n in range(1, 9):
            f = rig.octaves(octaves=n, roughness=rough, scale=2.0)[..., 0]
            assert np.abs(f).max() <= 1.4 and abs(f.std() / one - 1.0) < 0.2, (n, rough, f.std())
            fineness.append(float(np.abs(np.diff(f, axis=1)).mean() / f.std()))
        if rough >= 0.5:
            # each octave makes the field finer against its own height
            assert all(b > a for a, b in pairwise(fineness)), (rough, fineness)


def test_flow_x_is_value_and_flow_is_a_vector(ctx):
    rig = _Rig(ctx)
    value = rig.octaves(octaves=5, out=0)
    flow = rig.octaves(octaves=5, out=1)
    assert np.all(flow[..., 3] == 1.0)
    assert np.allclose(flow[..., 0], value[..., 0], atol=1e-6)
    assert not np.allclose(flow[..., 1], flow[..., 0], atol=0.05)


def test_a_point_on_the_field_port_moves_it(ctx):
    rig = _Rig(ctx)
    here = rig.octaves(octaves=4, times=(0.0,))
    there = rig.octaves(octaves=4, times=(0.0,), field=rig.vector(_centred() - [0.3, 0.1]))
    assert np.abs(here - there).max() > 0.1
    same = rig.octaves(octaves=4, times=(0.0,), field=rig.vector(_centred()))
    assert np.allclose(here, same, atol=1e-4)


def test_only_roughness_takes_a_field():
    spec = FxState().specs["octaves.1"]
    assert knob_refusal(spec, "roughness") is None
    for key, word in (("octaves", "count"), ("out", "choice"), ("scale", "rate"), ("drift", "rate")):
        why = knob_refusal(spec, key)
        assert why is not None and word in why, (key, why)
