"""A matte makes a one-channel mask at the maker's size by alpha, luma or
chroma, with key, soft, feather and invert."""

from __future__ import annotations

import numpy as np
import pytest
from support.graph_faces import Still, _media, _rgba
from support.graph_masks import SIZE, _draw, _mask, _mask_px, _ramp, _renderer
from support.graph_segment import SEGMENT as SEGMENT_NODE
from support.graph_segment import FakeWorker, _top
from support.graph_segment import _draw as segment_draw
from support.graph_segment import _renderer as segment_renderer
from support.graph_segment import _s as segment_state
from support.graph_segment import _sources as segment_sources

from ._3 import (
    BLACK,
    COLOUR,
    CUT,
    MASKED,
    WHITE,
    cut_draw,
    cut_px,
    cut_renderer,
    cut_sources,
    cut_state,
    halves,
    matte_state,
    passes,
    top_bottom,
)

moderngl = pytest.importorskip("moderngl")


@pytest.mark.parametrize(("left", "right", "alpha", "state", "want", "said"), [
    pytest.param((20, 20, 20), (230, 230, 230), (255, 255), {}, (False, True),
                 "64×48 mask · luma at 0.50", id="luma"),
    # a bright picture whose left half is see-through: luma would pass both
    pytest.param(WHITE, WHITE, (0, 255), {"source": 1}, (False, True), None,
                 id="alpha_left_clear"),
    pytest.param(WHITE, WHITE, (255, 0), {"source": 1}, (True, False), None,
                 id="alpha_right_clear"),
    pytest.param((0, 200, 0), (200, 0, 0), (255, 255), {"source": 2, "hue": 1 / 3},
                 (True, False), None, id="chroma_green"),
    pytest.param((0, 200, 0), (200, 0, 0), (255, 255), {"source": 2, "hue": 0.0},
                 (False, True), None, id="chroma_red"),
    # a grey keys nothing at full saturation
    pytest.param((128, 128, 128), (128, 128, 128), (255, 255), {"source": 2, "hue": 0.0},
                 (False, False), None, id="chroma_grey"),
])
def test_a_matte_passes_by_its_mode(ctx, left, right, alpha, state, want, said):
    r = _renderer(ctx, _media(a=Still(halves(left, right, alpha=alpha))))
    assert passes(_draw(ctx, r, matte_state(**state))) == want
    if said is not None:
        assert r._graph.nodes["matte.1"].said == said


def test_the_key_soft_feather_and_invert_move_the_edge_in_one_channel(ctx):
    # the key moves where a pixel passes
    media = _media(a=Still(_ramp()))
    got = {}
    for key in (0.25, 0.75):
        r = _renderer(ctx, media)
        _draw(ctx, r, matte_state(key=key))
        m = _mask_px(_mask(r))
        assert set(np.unique(m)) <= {0, 255}
        got[key] = (m[24] == 255).mean()
    assert got[0.25] == pytest.approx(0.75, abs=0.05)
    assert got[0.75] == pytest.approx(0.25, abs=0.05)

    # soft widens the edge and invert flips it
    r = _renderer(ctx, media)
    _draw(ctx, r, matte_state(soft=0.2))
    row = _mask_px(_mask(r))[24]
    between = ((row > 0) & (row < 255)).sum()
    assert between >= 20, row             # ±0.2 of a 64-px ramp: about 26 px
    assert row[0] == 0 and row[-1] == 255 and (np.diff(row) >= 0).all()
    r = _renderer(ctx, media)
    _draw(ctx, r, matte_state(soft=0.2, invert=True))
    assert (_mask_px(_mask(r))[24] == 255 - row).all()
    r = _renderer(ctx, _media(a=Still(halves((20, 20, 20), (230, 230, 230)))))
    assert passes(_draw(ctx, r, matte_state(invert=True))) == (True, False)

    # the feather widens the edge in one channel
    media = _media(a=Still(halves((20, 20, 20), (230, 230, 230))))
    rows = {}
    for feather in (0.0, 8.0):
        r = _renderer(ctx, media)
        _draw(ctx, r, matte_state(feather=feather))
        tex = _mask(r)
        assert tex.components == 1 and tex.dtype == "f1" and tex.size == SIZE
        rows[feather] = _mask_px(tex)[24]
    hard, soft = rows[0.0], rows[8.0]
    assert ((hard > 0) & (hard < 255)).sum() == 0
    assert ((soft > 0) & (soft < 255)).sum() >= 8
    assert (soft > 0).sum() > (hard > 0).sum()       # the passing side reaches further
    assert soft[0] == 0 and soft[-1] == 255
    assert r._graph.nodes["matte.1"].said == "64×48 mask · luma at 0.50 · feather 8 px"
    # the half-way texture is the matte's own too, one channel
    blur = [k for k in r._frames if isinstance(k, tuple) and k[0] == "matte.1#mask/blur"]
    assert len(blur) == 1 and r._frames[blur[0]][0].components == 1


def test_a_matte_reading_nothing_makes_nothing(ctx):
    r = _renderer(ctx, _media())
    out = _draw(ctx, r, matte_state())
    assert r._graph.nodes["matte.1"].said == "its input reads nothing: no mask"
    assert not [k for k in r._frames if isinstance(k, tuple) and k[0] == "matte.1#mask"]
    assert (out[..., :3] == 0).all()


def test_a_mask_lands_the_right_way_up_on_every_consumer(ctx):
    # a still bright in its top-left quarter only (rows top first, as media
    # is): the matte promoted onto the window is white top-left only
    px = _rgba(64, 48, (20, 20, 20))
    px[:24, :32, :3] = 230
    r = _renderer(ctx, _media(a=Still(px)))
    out = _draw(ctx, r, matte_state())
    for (y, x), want in (((10, 10), WHITE), ((10, 50), BLACK), ((38, 10), BLACK),
                         ((38, 50), BLACK)):
        assert tuple(out[y, x, :3]) == want, (y, x, out[y, x])
    assert _mask_px(_mask(r))[10, 10] == 255 and _mask_px(_mask(r))[38, 10] == 0

    # the same still through a cut keeps the picture top-left only
    r = cut_renderer(ctx, cut_sources(a=Still(px)), [*MASKED, ("cut.1", "output.2.image")])
    cut_draw(ctx, r, cut_state())
    out = cut_px(r)
    for (y, x), alpha in (((10, 10), 255), ((10, 50), 0), ((38, 10), 0), ((38, 50), 0)):
        assert out[y, x, 3] == alpha, (y, x, out[y, x])

    # a mask uploaded as it is (rows top first, as a segment mask's are)
    # passing its top half: flipped, the picture's top half stays; unflipped
    # (read as a GL pass's mask), the bottom
    from hyperspace.render import Renderer

    mask_passes = Renderer(ctx).mask_passes()
    src = ctx.texture((8, 8), 4, data=bytes([255, 255, 255, 255] * 64))
    m = np.zeros((8, 8), np.uint8)
    m[:4] = 255                                          # the top rows, as the array has them
    mask = ctx.texture((8, 8), 1, data=m.tobytes())
    for flip, top in ((True, 255), (False, 0)):
        out = ctx.texture((8, 8), 4)
        fbo = ctx.framebuffer(color_attachments=[out])
        fbo.viewport = (0, 0, 8, 8)
        mask_passes.cut(src, mask, fbo, flip=flip)
        alpha = np.frombuffer(out.read(), np.uint8).reshape(8, 8, 4)[::-1, :, 3]
        assert (alpha[:4] == top).all() and (alpha[4:] == 255 - top).all(), (flip, alpha)

    # a worker's matte passing its top half keeps the top half of the picture
    # on a cut and shows white at the top on a window (the promotion)
    w = FakeWorker(_top())
    pairs = [("channel.a", "segment.1.image"), ("segment.1.fg", "output.2.image"),
             ("segment.1.mask", "output.3.image"), ("channel.a", "cut.1.image"),
             ("segment.1.mask", "cut.1.mask"), ("cut.1", "output.4.image")]
    r = segment_renderer(ctx, segment_sources(), pairs, nodes=(SEGMENT_NODE, CUT), worker=w)
    _, fg, mask_out, cut = segment_draw(ctx, r, segment_state(), n=4)
    top, bottom = top_bottom(fg)
    assert tuple(top[:3]) == COLOUR and tuple(bottom[:3]) == (0, 0, 0)
    top, bottom = top_bottom(mask_out)
    assert tuple(top[:3]) == (255, 255, 255) and tuple(bottom[:3]) == (0, 0, 0)
    top, bottom = top_bottom(cut)
    assert tuple(top[:3]) == COLOUR and tuple(bottom[:3]) == (0, 0, 0)
