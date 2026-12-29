"""A cut passes its picture where the mask passes, premultiplied clear
elsewhere, and is its picture untouched with no mask."""

from __future__ import annotations

import numpy as np
import pytest
from support.graph_faces import Still, _fbo, _px, _rgba
from support.graph_masks import _mask
from support.graph_masks import _renderer as matte_renderer
from support.graph_resize import FACTORY_FRAME
from support.graph_wired import wired

from hyperspace import graph as G
from hyperspace.outputs import OutputDraw, Switches
from hyperspace.view import CutState, ResizeState

from ._3 import (
    BLUE,
    COLOUR,
    COMPOSITE,
    CUT,
    MASKED,
    MATTE,
    RESIZE,
    cut_draw,
    cut_px,
    cut_renderer,
    cut_sources,
    cut_state,
    halves,
    left_right,
    matte_state,
)

moderngl = pytest.importorskip("moderngl")


def _spec(*pairs, nodes=(CUT, MATTE)):
    spec = G.read_graph(wired(*pairs, *FACTORY_FRAME, nodes=list(nodes)))
    assert not spec.notes, spec.notes
    return spec


def _chain(n):
    """An output's picture past its end (`Shown`)."""
    while isinstance(n, G.Shown):
        n = n.inputs["image"]
    return n


def test_a_cut_reads_its_mask_and_picture_with_the_maker_first():
    spec = _spec(("channel.a", "cut.1.image"), ("channel.b", "matte.1.image"),
                 ("matte.1", "cut.1.mask"), ("cut.1", "output.2.image"))
    g = G.build_graph([OutputDraw(Switches(), (64, 48)) for _ in range(2)], spec.wiring())
    cut, matte = g.nodes["cut.1"], g.nodes["matte.1"]
    assert isinstance(cut, G.CutNode) and isinstance(matte, G.MatteNode)
    assert cut.inputs["image"] is g.nodes["channel.a"]
    assert cut.inputs["mask"] is matte                   # the mask, not its picture
    assert not [n for n in g.nodes.values() if isinstance(n, G.MaskPicture)]
    assert _chain(g.outputs[1].inputs["image"]) is cut
    order = [n.name for n in g.order]
    assert order.index("matte.1") < order.index("cut.1") and "cut.1" in g.timed


@pytest.mark.parametrize(("sources", "pairs", "said"), [
    pytest.param({}, [("channel.b", "cut.1.image"), ("cut.1", "output.2.image")],
                 "no mask wired: its picture through, whole", id="no_mask"),
    pytest.param({"a": None}, [*MASKED, ("cut.1", "output.2.image")],
                 "matte.1 makes nothing: its picture through, whole", id="empty_matte"),
])
def test_with_no_mask_or_one_making_nothing_a_cut_is_its_picture_untouched(
        ctx, sources, pairs, said):
    want = cut_draw(ctx, cut_renderer(ctx, cut_sources(**sources),
                                      [("channel.b", "output.2.image")]), cut_state())
    r = cut_renderer(ctx, cut_sources(**sources), pairs)
    got = cut_draw(ctx, r, cut_state())
    assert (got == want).all()
    assert "cut.1#cut" not in r._frames                    # no pass, no texture of its own
    assert r._graph.nodes["cut.1"].said == said


def test_the_cut_pass_keeps_the_picture_where_the_mask_passes_and_clear_elsewhere(ctx):
    r = cut_renderer(ctx, cut_sources(), [*MASKED, ("cut.1", "output.2.image")])
    cut_draw(ctx, r, cut_state())
    left, right = left_right(cut_px(r))
    assert tuple(left) == (0, 0, 0, 0)                   # the mask fails: cut away
    assert tuple(right) == (*COLOUR, 255)                # the mask passes: the picture
    assert r._graph.nodes["cut.1"].said == "cut by matte.1"

    # CUT_FS: where the mask passes the picture, elsewhere transparent black
    # at amount 1, half at 0.5; invert keeps the hole
    from hyperspace.render import Renderer

    passes = Renderer(ctx).mask_passes()
    src = ctx.texture((4, 1), 4, data=bytes([200, 100, 50, 255] * 4))
    mask = ctx.texture((4, 1), 1, data=bytes([255, 255, 0, 0]))
    for invert, amount, want in ((False, 1.0, [255, 255, 0, 0]),
                                 (False, 0.5, [255, 255, 128, 128]),
                                 (True, 1.0, [0, 0, 255, 255])):
        out = ctx.texture((4, 1), 4)
        fbo = ctx.framebuffer(color_attachments=[out])
        fbo.viewport = (0, 0, 4, 1)
        passes.cut(src, mask, fbo, invert=invert, amount=amount)
        got = np.frombuffer(out.read(), np.uint8).reshape(4, 4)
        assert np.allclose(got[:, 3], want, atol=1), (invert, amount, got)
        assert np.allclose(got[:, 0], np.array(want) * 200 / 255, atol=2), got

    # CUT_FS reads its picture 1:1 by texelFetch: a varied half-float picture
    # under a mask that passes everything comes back exactly, into a rect off
    # the corner too
    w, h = 64, 40
    want = np.random.default_rng(3).random((h, w, 4), dtype=np.float32).astype(np.float16)
    src = ctx.texture((w, h), 4, data=want.tobytes(), dtype="f2")
    mask = ctx.texture((w, h), 1, data=bytes([255] * (w * h)))
    out = ctx.texture((w + 8, h + 4), 4, dtype="f2")
    fbo = ctx.framebuffer(color_attachments=[out])
    fbo.viewport = (8, 4, w, h)
    passes.cut(src, mask, fbo)
    got = np.frombuffer(out.read(), dtype=np.float16).reshape(h + 4, w + 8, 4)[4:, 8:]
    assert np.array_equal(got, want)

    # CUT_FS fits the mask into the picture by cover, as the promotion does: a
    # 16x4 mask passing its right quarter, over an 8x8 picture, has that
    # quarter cropped off (all cut); stretched, the last two columns would stay
    src = ctx.texture((8, 8), 4, data=bytes([255, 255, 255, 255] * 64))
    m = np.zeros((4, 16), np.uint8)
    m[:, 12:] = 255
    mask = ctx.texture((16, 4), 1, data=m.tobytes())
    out = ctx.texture((8, 8), 4)
    fbo = ctx.framebuffer(color_attachments=[out])
    fbo.viewport = (0, 0, 8, 8)
    passes.cut(src, mask, fbo)
    alpha = np.frombuffer(out.read(), np.uint8).reshape(8, 8, 4)[..., 3]
    assert (alpha == 0).all(), alpha


def test_amount_and_invert_scale_and_swap_the_cut(ctx):
    r = cut_renderer(ctx, cut_sources(), [*MASKED, ("cut.1", "output.2.image")])
    cut_draw(ctx, r, cut_state(cut=CutState(amount=0.5)))
    left, right = left_right(cut_px(r))
    want = [c * 0.5 for c in (*COLOUR, 255)]
    assert np.allclose(left, want, atol=1.5), left       # colour and alpha both halved
    assert tuple(right) == (*COLOUR, 255)
    assert r._graph.nodes["cut.1"].said == "cut by matte.1 · amount 0.50"
    # ... and on a composite, half of each
    pairs = [*MASKED, ("cut.1", "composite.1.over"), ("channel.c", "composite.1.under"),
             ("composite.1", "output.2.image")]
    r = cut_renderer(ctx, cut_sources(), pairs, (CUT, MATTE, COMPOSITE))
    left, _ = left_right(cut_draw(ctx, r, cut_state(cut=CutState(amount=0.5))))
    assert np.allclose(left[:3], [100, 50, 25 + 127.5], atol=2), left

    r = cut_renderer(ctx, cut_sources(), [*MASKED, ("cut.1", "output.2.image")])
    cut_draw(ctx, r, cut_state(cut=CutState(amount=0.0)))
    px = cut_px(r)
    assert (px == np.array([*COLOUR, 255])).all()

    r = cut_renderer(ctx, cut_sources(), [*MASKED, ("cut.1", "output.2.image")])
    cut_draw(ctx, r, cut_state(cut=CutState(invert=True)))
    left, right = left_right(cut_px(r))
    assert tuple(left) == (*COLOUR, 255) and tuple(right) == (0, 0, 0, 0)
    assert r._graph.nodes["cut.1"].said == "cut by matte.1 · inverted"


def test_a_cut_is_made_at_its_pictures_own_size(ctx):
    # a resize's 64x36 picture is cut at 64x36 (the mask fitted into it by
    # cover), then laid into the 160x90 window by cover: the right half kept,
    # the left half cut away
    pairs = [("channel.b", "resize.1.image"), ("resize.1", "cut.1.image"),
             ("channel.a", "matte.1.image"), ("matte.1", "cut.1.mask"),
             ("cut.1", "composite.1.over"), ("channel.c", "composite.1.under"),
             ("composite.1", "output.2.image")]
    size = (160, 90)
    media = cut_sources(a=Still(halves((20, 20, 20), (230, 230, 230), *size)),
                        b=Still(_rgba(*size, COLOUR)), c=Still(_rgba(*size, BLUE)))
    r = cut_renderer(ctx, media, pairs, (CUT, MATTE, COMPOSITE, RESIZE))
    out = cut_draw(ctx, r, cut_state(resize=ResizeState(size=2)), size=size)
    keys = [k for k in r._frames if isinstance(k, tuple) and k[0] == "cut.1#cut"]
    assert keys and r._frames[keys[0]][0].size == (64, 36), keys
    left, right = left_right(out)
    assert tuple(left[:3]) == BLUE
    assert np.allclose(right[:3], COLOUR, atol=2), right

    # a matte of a 64x36 resize cuts the 160x90 frame by cover (CUT_FS), so the
    # cut keeps the picture exactly where the promoted mask on output 1 is
    # white, and the native mask stays 64x36
    px = _rgba(160, 90, (20, 20, 20))
    px[:30, 100:, :3] = 230                  # bright in the top right only
    pairs = [("channel.a", "resize.1.image"), ("resize.1", "matte.1.image"),
             ("matte.1", "cut.1.mask"), ("channel.b", "cut.1.image"),
             ("cut.1", "output.2.image"), ("matte.1", "output.1.image")]
    r = matte_renderer(ctx, cut_sources(a=Still(px), b=Still(_rgba(160, 90, (255, 255, 255)))),
                       pairs, (MATTE, RESIZE, CUT))
    vs = [OutputDraw(Switches(), size, target=_fbo(ctx, *size)) for _ in range(2)]
    r.draw_outputs(matte_state(resize=ResizeState(size=2)), *size, 1.0, vs, t_now=2.0)
    assert ctx.error == "GL_NO_ERROR"
    assert _mask(r).size == (64, 36)
    shown, cut = _px(vs[0].target)[..., 0].astype(int), _px(vs[1].target)[..., 0].astype(int)
    assert np.abs(cut - shown).max() <= 1
    assert shown[10, 150] == 255 and shown[80, 10] == 0 and shown[10, 10] == 0


def test_the_under_shows_through_a_cut_laid_over_it(ctx):
    pairs = [*MASKED, ("cut.1", "composite.1.over"), ("channel.c", "composite.1.under"),
             ("composite.1", "output.2.image")]
    r = cut_renderer(ctx, cut_sources(), pairs, (CUT, MATTE, COMPOSITE))
    left, right = left_right(cut_draw(ctx, r, cut_state()))
    assert tuple(left) == (*BLUE, 255)
    assert tuple(right) == (*COLOUR, 255)

    # the scene (drawing nothing here: no lines, points or faces) cut and laid
    # over channel c: inside the area the mask passes the under shows, as it
    # would with no cut; outside, the hole shows it too
    pairs = [("channel.a", "matte.1.image"), ("matte.1", "cut.1.mask"), ("scene", "cut.1.image"),
             ("cut.1", "composite.1.over"), ("channel.c", "composite.1.under"),
             ("composite.1", "output.2.image")]
    r = cut_renderer(ctx, cut_sources(), pairs, (CUT, MATTE, COMPOSITE))
    left, right = left_right(cut_draw(ctx, r, cut_state()))
    assert tuple(right) == (*BLUE, 255)                  # passes: the scene's empty space
    assert tuple(left) == (*BLUE, 255)                   # cut away
    assert r._graph.nodes["scene"].ground == 0.0
