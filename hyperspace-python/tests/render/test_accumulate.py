"""Accumulate: a field that adds what comes in to what it holds, every 1/60 s.

Held to a steady push building up alike at 30 and 60 frames a second, Keep
settling at the push over its decay, a scalar staying a scalar, Limit, Mode
freeze and empty, one step a chain frame, a new size starting empty, and
Carry moving what it holds along itself."""

from __future__ import annotations

import math

import numpy as np
import pytest

from hyperspace import accumhook
from hyperspace.fx import FxChain, FxState

moderngl = pytest.importorskip("moderngl")

W, H = 64, 36


def field_tex(ctx, x: float, y: float, vector: bool = True, w: int = W, h: int = H):
    f = np.zeros((h, w, 4), np.float32)
    f[..., 0], f[..., 1], f[..., 3] = x, y, float(vector)
    return ctx.texture((w, h), 4, f.tobytes(), dtype="f4")


class Rig:
    """One Accumulate on its own chain, its output read back as float32."""

    def __init__(self, ctx, **values):
        self.ctx = ctx
        st = FxState()
        st.values["accumulate.1"].update(on=True, **values)
        self.chain = FxChain(ctx, st)
        self.out = ctx.framebuffer(color_attachments=[ctx.texture((W, H), 4, dtype="f4")])
        self.t = 0.0

    @property
    def values(self):
        return self.chain.state.values["accumulate.1"]

    def frame(self, src, dt: float = 1 / 60, tick: bool = True) -> np.ndarray:
        if tick:
            self.chain.tick()
            self.t += dt
        self.chain.run_one("accumulate.1", src, self.out, self.t, opaque=0)
        assert self.chain.errors == {} and self.ctx.error == "GL_NO_ERROR", self.chain.errors
        w, h = self.out.size
        return np.frombuffer(self.out.read(components=4, dtype="f4"), np.float32).reshape(h, w, 4)

    def run(self, src, seconds: float, fps: int) -> np.ndarray:
        """A first frame (a chain's first counts 1/60 s), then `seconds` of
        frames at `fps`."""
        got = self.frame(src, 1 / fps)
        for _ in range(round(seconds * fps)):
            got = self.frame(src, 1 / fps)
        return got


@pytest.mark.parametrize("fps", [30, 60, 120])
def test_a_steady_push_builds_up_alike_at_any_frame_rate_with_keep_1(ctx, fps):
    # 0.001 a sixtieth, kept whole: 0.06 a second, after the first frame's 0.001
    got = Rig(ctx, keep=1.0).run(field_tex(ctx, 0.0, -0.001), 1.0, fps)
    assert np.allclose(got[..., 1], -0.061, rtol=1e-4) and np.allclose(got[..., 0], 0.0)
    assert np.all(got[..., 3] == 1.0)


@pytest.mark.parametrize("fps", [30, 60])
def test_keep_under_1_settles_at_the_push_over_its_decay(ctx, fps):
    keep, push = 0.9, 0.002
    got = Rig(ctx, keep=keep).run(field_tex(ctx, push, 0.0), 3.0, fps)
    assert np.allclose(got[..., 0], push / -math.log(keep), rtol=1e-3)


def test_one_frame_adds_the_exact_decays_share_of_the_push(ctx):
    assert accumhook.gain(1.0, 2.0) == 2.0 and accumhook.gain(0.0, 2.0) == 0.0
    # two sixtieths in one frame are two in a row
    k = 0.8
    assert accumhook.gain(k, 2.0) == pytest.approx(accumhook.gain(k, 1.0) * (1 + k))


def test_a_scalar_field_is_held_as_a_scalar(ctx):
    got = Rig(ctx, keep=1.0).run(field_tex(ctx, 0.01, 0.7, vector=False), 0.5, 60)
    assert np.allclose(got[..., 0], 0.31, rtol=1e-4)
    assert np.all(got[..., 1:] == 0.0)


def test_limit_caps_the_length_it_holds(ctx):
    got = Rig(ctx, keep=1.0, limit=0.05).run(field_tex(ctx, 0.003, 0.004), 0.5, 60)
    assert np.allclose(np.hypot(got[..., 0], got[..., 1]), 0.05, rtol=1e-4)
    assert np.allclose(got[..., 0] / got[..., 1], 0.75, rtol=1e-4)     # the way kept


def test_freeze_holds_what_it_has_and_empty_clears_it(ctx):
    rig = Rig(ctx, keep=1.0)
    push = field_tex(ctx, 0.001, 0.0)
    held = rig.run(push, 0.5, 60)
    rig.values.update(mode=accumhook.MODES.index("freeze"))
    assert np.array_equal(rig.run(push, 0.5, 60), held)
    rig.values.update(mode=accumhook.MODES.index("empty"))
    assert np.all(rig.frame(push)[..., :2] == 0.0)
    rig.values.update(mode=accumhook.MODES.index("build"))
    assert np.allclose(rig.frame(push)[..., 0], 0.001, rtol=1e-4)


def test_a_second_pass_in_one_frame_draws_what_it_holds_and_steps_nothing(ctx):
    rig = Rig(ctx, keep=1.0)
    push = field_tex(ctx, 0.001, 0.0)
    a = rig.frame(push).copy()
    steps = rig.chain.accum.steps
    b = rig.frame(push, tick=False)
    assert rig.chain.accum.steps == steps and np.array_equal(a, b)


def test_a_new_size_starts_empty(ctx):
    rig = Rig(ctx, keep=1.0)
    rig.run(field_tex(ctx, 0.001, 0.0), 0.5, 60)
    rig.out = ctx.framebuffer(color_attachments=[ctx.texture((W // 2, H // 2), 4, dtype="f4")])
    got = rig.frame(field_tex(ctx, 0.001, 0.0, w=W // 2, h=H // 2))
    assert np.allclose(got[..., 0], 0.001, rtol=1e-4)


def test_carry_moves_what_it_holds_along_the_flow_it_holds(ctx):
    """A bump in y riding a steady flow right, a pixel a sixtieth: with Carry 1
    it travels a pixel a frame, with Carry 0 it stays where it was put."""
    px = 1.0 / H                    # one pixel, in frame heights
    f = np.zeros((H, W, 4), np.float32)
    f[..., 3] = 1.0
    f[..., 0] = px
    f[..., 1] = 1e-4 * np.exp(-((np.arange(W) - 12.0) / 2.0) ** 2)
    kick = ctx.texture((W, H), 4, f.tobytes(), dtype="f4")
    still = field_tex(ctx, 0.0, 0.0)
    for carry, at in ((0.0, 12), (1.0, 12 + 8)):
        rig = Rig(ctx, keep=1.0, carry=carry)
        rig.frame(kick)                         # the flow put in, as a push
        for _ in range(8):
            got = rig.frame(still)
        row = got[H // 2, :, 1]
        assert abs(float(np.average(np.arange(W), weights=row)) - at) < 0.5, (carry, row)
        assert np.allclose(got[..., 0], px, rtol=1e-4)      # the flow itself unchanged


def test_its_objects_go_with_its_node_and_with_the_chain(ctx):
    rig = Rig(ctx)
    rig.frame(field_tex(ctx, 0.001, 0.0))
    assert "accumulate.1" in rig.chain.accum.states
    rig.chain.state.hold({"flow.1"})
    rig.chain.tick()
    assert rig.chain.accum.states == {}
    rig.chain.release()
    assert rig.chain.accum is None
