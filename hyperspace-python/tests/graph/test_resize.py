"""A resize makes its picture once a frame at its own size, cropped and
filtered."""

from __future__ import annotations

import numpy as np
import pytest
from support.graph_faces import Still, _media, _rgba

from hyperspace import graph as G

from ._3 import (
    RESIZE,
    WIDE,
    draw_frame,
    half_floats,
    own,
    resize_state,
    resize_views,
    wired_renderer,
)

RED, GREEN, BLUE, WHITE = (255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255)
ACID2 = {"kind": "effect", "file": "acid", "instance": 2}
CHANNEL_OUT = [("channel.a", "resize.1.image"), ("resize.1", "output.2.image")]
moderngl = pytest.importorskip("moderngl")


def _quadrants(n=64) -> np.ndarray:
    px = _rgba(n, n, RED)
    h = n // 2
    px[:h, h:, :3] = GREEN
    px[h:, :h, :3] = BLUE
    px[h:, h:, :3] = WHITE
    return px


def _stripes(n=512) -> np.ndarray:
    px = _rgba(n, n, (0, 0, 0))
    px[:, ::2, 0] = 255
    return px


def test_the_resize_size_model():
    assert G.resize_size(256, "input", (1920, 1080)) == (256, 144)
    assert G.resize_size(256, "input", (1080, 1920)) == (144, 256)
    assert G.resize_size(16, "input", (1920, 1080)) == (16, 9)
    assert G.resize_size(64, "square", (1920, 1080)) == (64, 64)
    assert G.resize_size(256, "input", (1024, 1024)) == (256, 256)


def test_a_resize_makes_its_own_size_once_a_frame_and_effects_after_run_at_it(ctx):
    r = wired_renderer(ctx, _media(a=Still(_rgba(16, 9))), CHANNEL_OUT, [RESIZE])
    draw_frame(ctx, r, resize_state(size=2), resize_views(ctx, WIDE), WIDE)
    assert own(r) == [("resize.1#own", (64, 36))]
    assert own(r, (64, 36)).dtype == "f2"
    assert "resize.1" in r._graph.timed
    assert r._graph.nodes["resize.1"].said == "64×36 · cover · linear"

    # acid.2 after the resize runs in the 64x36 pool, every pass into a 64x36 target
    r = wired_renderer(ctx, _media(a=Still(_rgba(16, 9))),
                       [("channel.a", "resize.1.image"), ("resize.1", "acid.2.slot.1.image"),
                        ("acid.2.slot.1", "output.2.image")], [RESIZE, ACID2],
                       {"acid": 2}, {"acid.2": {"on": True, "mix": 1.0}})
    sizes = []
    real = r.fx.run_one

    def spy(name, src, dst, *a, **k):
        if name == "acid.2":
            sizes.append(tuple(dst.color_attachments[0].size))
        return real(name, src, dst, *a, **k)

    r.fx.run_one = spy
    draw_frame(ctx, r, resize_state(size=2), resize_views(ctx, WIDE), WIDE)
    assert "acid.2.slot.1" in r.stats["effects"]
    assert (64, 36) in r._pools
    assert sizes and set(sizes) == {(64, 36)}, sizes

    # two consumers refit from the one small picture; in steady state no
    # frame target is made
    r = wired_renderer(ctx, _media(a=Still(_rgba(16, 9))),
                       [("channel.a", "resize.1.image"), ("resize.1", "output.2.image"),
                        ("resize.1", "shape.1.faces")], [RESIZE])
    calls: list[tuple[int, tuple[int, int]]] = []
    real = r._refit

    def refit_spy(tex, dst, *a, **k):
        calls.append((tex.glo, tuple(dst.viewport[2:])))
        return real(tex, dst, *a, **k)

    r._refit = refit_spy
    s, vs = resize_state(size=2), resize_views(ctx, WIDE)
    keys = None
    for k in range(4):
        calls.clear()
        draw_frame(ctx, r, s, vs, WIDE, k)
        small = own(r, (64, 36)).glo
        made = [c for c in calls if c[1] == (64, 36)]
        fitted = [c for c in calls if c[0] == small]
        assert len(made) == 1 and made[0][0] != small, calls
        assert len(fitted) == 2, calls
        assert {c[1] for c in fitted} == {WIDE, (G.FACE_PIC, G.FACE_PIC)}, calls
        if k >= 1:
            if keys is not None:
                assert set(r._frames) == keys
            keys = set(r._frames)


def test_the_crop_takes_the_rect_and_is_transparent_past_the_edge(ctx):
    size = (64, 64)
    r = wired_renderer(ctx, _media(a=Still(_quadrants())), CHANNEL_OUT, [RESIZE])
    out = draw_frame(ctx, r, resize_state(size=2, crop_x=0.25, crop_y=0.25, crop_w=0.5,
                                          crop_h=0.5), resize_views(ctx, size), size)[1]
    for y, x in ((32, 32), (4, 4), (4, 59), (59, 4), (59, 59)):
        assert tuple(out[y, x, :3]) == RED, (y, x, out[y, x])

    r = wired_renderer(ctx, _media(a=Still(_rgba(16, 9))), CHANNEL_OUT, [RESIZE])
    draw_frame(ctx, r, resize_state(size=2, crop_x=0.9, crop_w=0.5), resize_views(ctx, WIDE),
               WIDE)
    made = half_floats(own(r, (64, 36)))
    w = made.shape[1]
    right = made[:, int(w * 0.75):]
    left = made[:, :int(w * 0.6)]
    assert (right == 0.0).all(), right[0, :, :]
    assert (np.abs(left - (1.0, 0.0, 0.0, 1.0)) < 0.01).all(), left[0, :4]


def test_linear_averages_a_big_reduction_and_nearest_keeps_hard_edges(ctx):
    size = (512, 512)
    for filt in (0, 1):
        r = wired_renderer(ctx, _media(a=Still(_stripes())), CHANNEL_OUT, [RESIZE])
        draw_frame(ctx, r, resize_state(size=0, filter=filt), resize_views(ctx, size), size)
        red = half_floats(own(r, (16, 16)))[..., 0]
        if filt == 0:
            assert (np.abs(red - 0.5) <= 0.1).all(), red
        else:
            assert np.isin(red, (0.0, 1.0)).all(), red
