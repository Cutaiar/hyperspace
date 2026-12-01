"""The key's linear ramp is the smooth ramp by default."""

from __future__ import annotations

import numpy as np
import pytest
from support.black_is_clear import _passes

from hyperspace import media_tex

moderngl = pytest.importorskip("moderngl")

W, H = 16, 8


def _ramp():
    """A premultiplied, opaque grey ramp across, a colour per row."""
    x = np.linspace(0, 255, W).round().astype(np.uint8)
    px = np.zeros((H, W, 4), np.uint8)
    for row, tint in enumerate([(1, 1, 1), (1, 0, 0), (0, 1, 0), (0, 0, 1),
                                (1, 1, 0), (0, 1, 1), (1, 0, 1), (1, 0.5, 0.25)]):
        for c in range(3):
            px[row, :, c] = (x * tint[c]).round().astype(np.uint8)
    px[..., 3] = 255
    return px




def test_the_smooth_ramp_is_the_default(ctx):
    _, mp = _passes(ctx)
    px = _ramp()
    src = ctx.texture((W, H), 4, px.tobytes())
    a = mp.key(src, "a", (W, H), media_tex.Key(level=0.0, soft=1.0))
    b = mp.key(src, "b", (W, H), media_tex.Key(level=0.0, soft=1.0, ramp=0))
    assert a.read() == b.read()
    peak = px[0, :, 0] / 255.0
    got = np.frombuffer(a.read(), np.uint8).reshape(H, W, 4)[0, :, 3] / 255.0
    want = peak * peak * (3 - 2 * peak)                     # smoothstep(0, 1, peak)
    assert np.abs(got - want).max() <= 2 / 255
