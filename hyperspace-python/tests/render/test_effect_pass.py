"""An effect's pass: off is bit-identical, on runs over its input, and what
the shipped effects draw."""

from __future__ import annotations

import math
import shutil
from functools import partial

import numpy as np
import pytest
from support.dream_effect import Fake

from hyperspace import graph as G
from hyperspace.fx import BLENDS, FX_DIR, FxChain, FxState
from hyperspace.view import SHAPE, ShapeState

from ._10 import (
    CONST,
    FH,
    FW,
    SECOND_INPUT,
    W,
    card_run,
    card_speckle,
    colour_run,
    colour_want,
    curve,
    distort_frames,
    distort_modes,
    distort_speckle,
    dream_draw,
    dream_rig,
    edges_run,
    flat,
    frame,
    hsv,
    in_arc,
    light_run,
    palette_run,
    ramp,
    render,
    state,
    vertical_edge,
    wavetable_noise,
    wavetable_run,
    white_line,
    write,
)

moderngl = pytest.importorskip("moderngl")


@pytest.fixture()
def fxdir(tmp_path):
    d = tmp_path / "fx"
    d.mkdir()
    shutil.copy(FX_DIR / "_lib.glsl", d / "_lib.glsl")
    return d


@pytest.mark.slow
def test_an_effect_that_is_off_is_the_frame_with_no_effect(ctx, tmp_path):
    base = render(ctx, FxState())
    dry = FxState()
    dry.values["warp.1"]["on"] = True
    dry.values["warp.1"]["mix"] = 0.0
    assert np.array_equal(render(ctx, dry), base)

    absent = frame(ctx, state(tmp_path, palette=False))
    off = frame(ctx, state(tmp_path))
    assert np.array_equal(off, absent)
    on = state(tmp_path)
    on.values["palette.1"]["on"] = True                     # switched on at its defaults: mix 0
    assert np.array_equal(frame(ctx, on), absent)
    # and on top of another effect, the picture is that effect's, untouched
    a, b = state(tmp_path, palette=False), state(tmp_path)
    for st in (a, b):
        st.values["acid.1"]["on"] = True
    b.values["palette.1"]["on"] = True
    assert np.array_equal(frame(ctx, b), frame(ctx, a))


@pytest.mark.slow
def test_a_raised_floor_does_not_light_a_see_through_ground(ctx, tmp_path):
    """On the overlay ground (u_opaque 0) a clear pixel stays clear when
    val_from / a ramp colour is above black; on an opaque ground it lifts."""
    from hyperspace.render import Renderer
    from hyperspace.view import ViewState

    def alpha(opaque: bool, **vals) -> int:
        st = state(tmp_path)
        st.values["palette.1"].update(on=True, mix=1.0, **vals)
        fbo = ctx.framebuffer(color_attachments=[ctx.renderbuffer((FW, FH))])
        r = Renderer(ctx, fx=st)
        r.bg_alpha = 1.0 if opaque else 0.0
        fbo.use()
        ctx.viewport = (0, 0, FW, FH)
        r.draw(ViewState(nodes={SHAPE: ShapeState(form=10, faces=False, points=False,
                                                  lines=False)}), FW, FH, t_now=4.0)
        px = np.frombuffer(fbo.read(components=4), dtype=np.uint8).reshape(FH, FW, 4)
        fbo.release()
        return int(px[..., 3].max())
    assert alpha(True, val_from=0.5) == 255
    assert alpha(False, val_from=0.5) == 0


@pytest.mark.slow
def test_a_generator_lights_a_transparent_ground(ctx):
    st = FxState()
    st.values["plasma.1"]["on"] = True
    chain = FxChain(ctx, st)
    fbo = ctx.framebuffer(color_attachments=[ctx.texture((64, 40), 4)])
    (src, src_fbo), _ = chain.pool((64, 40))
    src_fbo.use()
    ctx.clear(0.0, 0.0, 0.0, 0.0)
    chain.run_one("plasma.1", src, fbo, 1.0)
    px = np.frombuffer(fbo.read(components=4), dtype=np.uint8).reshape(40, 64, 4)
    assert px[..., 3].mean() > 20
    assert (px[..., :3].max(axis=2) <= px[..., 3].astype(int) + 1).all()   # premultiplied


@pytest.mark.slow
@pytest.mark.parametrize("colour", [0, 1])
def test_a_hard_vertical_edge_makes_a_bright_line_there_and_nothing_elsewhere(ctx, colour):
    px = edges_run(ctx, vertical_edge(), colour=colour)
    edge = [W // 2 - 1, W // 2]
    # the two columns either side of the step are the line, at full
    # strength: white in white mode; in source mode the picture's own colour
    # there: white on the right, black on the left, which still covers
    # (alpha is the line's strength x the picture's, premultiplied)
    lit = px[:, edge]
    if colour == 0:
        assert (lit == 255).all()
    else:
        assert (px[:, W // 2] == 255).all()
        assert not px[:, W // 2 - 1, :3].any() and (px[:, W // 2 - 1, 3] == 255).all()
    rest = np.delete(px, edge, axis=1)
    assert not rest.any(), rest.max()


_SLICE_FULL = {"sat_from": 1.0, "sat_to": 1.0, "val_from": 1.0, "val_to": 1.0}


@pytest.mark.slow
@pytest.mark.parametrize("name, vals, lo, hi", [
    ("red", {"hue_from": 350.0, "hue_to": 10.0, "sat_from": 0.6, "sat_to": 1.0,
             "val_from": 0.3, "val_to": 1.0}, 350.0, 10.0),
    ("wraps", {"hue_from": 300.0, "hue_to": 60.0, **_SLICE_FULL}, 300.0, 60.0),
    ("one_hue", {"hue_from": 200.0, "hue_to": 200.0, **_SLICE_FULL}, 200.0, 200.0),
    ("wide", {"hue_from": 0.0, "hue_to": 270.0, **_SLICE_FULL}, 0.0, 270.0),
])
def test_a_palette_slice_maps_every_hue_into_its_arc(ctx, name, vals, lo, hi):
    _, got = palette_run(ctx, **vals)
    h, s, v = hsv(got)
    if name == "one_hue":
        assert np.abs(h - 200.0).max() < 1.5               # from == to is one hue
        return
    assert in_arc(h, lo, hi, 1.5).all(), h[~in_arc(h, lo, hi, 1.5)][:5]
    if name == "red":
        assert s.min() >= 0.6 - 0.02 and v.min() >= 0.3 - 0.01 and v.max() <= 1.0
        # a map, not a clamp: the whole range is used, from end to end
        assert s.max() >= 0.98 and v.min() <= 0.31
    elif name == "wraps":
        assert (h > 180.0).any() and (h < 180.0).any()          # both sides of red
        assert not ((h > 62.0) & (h < 298.0)).any()             # nothing on the far side
    else:
        assert h.max() >= 250.0


@pytest.mark.slow
def test_a_pass_on_a_see_through_ground_never_forces_alpha(ctx, fxdir):
    """On the faces' picture alpha is a face's intensity: a pass told
    `opaque` 0 (a branch on the faces, a hands' layer) covers its own colour
    and no more, whatever the chain's `opaque`; on an opaque frame it
    writes alpha 1."""
    write(fxdir, "flat", CONST.format(blend="mix"))
    st = FxState(fxdir)
    st.values["flat.1"].update(on=True, level=0.1)
    chain = FxChain(ctx, st)
    chain.opaque = True
    out = ctx.framebuffer(color_attachments=[ctx.texture((8, 8), 4)])
    (src, src_fbo), _ = chain.pool((8, 8))
    for opaque, want in ((0, 102), (None, 255)):      # covers its 0.4; lifted to 1
        src_fbo.use()
        ctx.clear(0.0, 0.0, 0.0, 0.0)
        chain.run_one("flat.1", src, out, 0.0, opaque=opaque)
        px = np.frombuffer(out.read(components=4), dtype=np.uint8).reshape(8, 8, 4)
        assert px[4, 4, 3] == want, opaque


@pytest.mark.slow
def test_a_pass_reads_its_own_pixel_byte_for_byte(ctx, fxdir, monkeypatch):
    """The picture under an effect's pixel (FS_TAIL's `here`) and the copy
    an effect with no program makes are read 1:1 by texelFetch: a
    half-float picture comes back exactly, into a rect off the corner too.
    (Through a LINEAR sampler llvmpipe moves ~1 % of such pixels a step.)"""
    write(fxdir, "const", CONST.format(blend="mix"))
    st = FxState(fxdir)
    st.values["const.1"].update(on=True, mix=0.0)          # c = a: the read alone
    chain = FxChain(ctx, st)
    w, h = 64, 40
    rgb = np.random.default_rng(3).random((h, w, 3), dtype=np.float32)
    a = rgb.max(axis=2, keepdims=True)                  # premultiplied: alpha covers rgb
    want = np.concatenate([rgb, a], axis=2).astype(np.float16)
    (src, _), _ = chain.pool((w, h))
    src.write(want.tobytes())
    out = ctx.texture((w + 8, h + 4), 4, dtype="f2")
    fbo = ctx.framebuffer(color_attachments=[out])

    def through(name):
        fbo.clear(0.0, 0.0, 0.0, 0.0)
        fbo.viewport = (8, 4, w, h)
        chain.run_one(name, src, fbo, 0.0, opaque=0)
        got = np.frombuffer(out.read(), dtype=np.float16).reshape(h + 4, w + 8, 4)
        return got[4:, 8:]

    assert np.array_equal(through("const"), want)
    monkeypatch.setattr(chain, "_program", lambda name, knobs=(): None)
    assert np.array_equal(through("const"), want)


@pytest.mark.slow
def test_a_turned_up_mix_changes_the_picture(ctx, tmp_path):
    base = frame(ctx, state(tmp_path, palette=False))
    st = state(tmp_path)
    st.values["palette.1"].update(on=True, mix=1.0, hue_from=155.0, hue_to=245.0)
    img = frame(ctx, st)
    assert ctx.error == "GL_NO_ERROR"
    assert np.abs(img[..., :3].astype(int) - base[..., :3]).sum() > FW * FH * 0.05
    # one hue only: everything lit sits at the centre
    st.values["palette.1"].update(hue_from=200.0, hue_to=200.0, sat_from=1.0)
    narrow = frame(ctx, st).astype(float)[..., :3] / 255.0
    lit = narrow[narrow.max(axis=2) > 0.3]
    mx, mn = lit.max(axis=1), lit.min(axis=1)
    d = mx - mn + 1e-9
    hue = np.where(mx == lit[:, 2], 4 + (lit[:, 0] - lit[:, 1]) / d,
                   np.where(mx == lit[:, 1], 2 + (lit[:, 2] - lit[:, 0]) / d,
                            (lit[:, 1] - lit[:, 2]) / d)) * 60 % 360
    assert lit.shape[0] > 100 and np.abs(hue - 200.0).max() < 6.0


@pytest.mark.slow
def test_an_inverted_val_range_turns_dark_to_bright(ctx):
    inp, got = palette_run(ctx, val_from=1.0, val_to=0.2)
    _, _, vi = hsv(inp)
    _, _, vo = hsv(got)
    assert vo.min() >= 0.2 - 0.01 and vo.max() <= 1.0
    assert np.corrcoef(vi, vo)[0, 1] < -0.99               # the darkest is now the brightest
    black = vi < 0.01
    assert black.any() and vo[black].min() >= 0.99


@pytest.mark.slow
@pytest.mark.parametrize("blend", BLENDS)
@pytest.mark.parametrize("mix", [1.0, 0.5])
def test_blend_and_mix_match_numpy(ctx, fxdir, blend, mix):
    write(fxdir, "const", CONST.format(blend=blend))
    st = FxState(fxdir)
    st.values["const.1"].update(on=True, mix=mix)
    chain = FxChain(ctx, st)
    fbo = ctx.framebuffer(color_attachments=[ctx.texture((4, 4), 4)])
    a = np.array([0.4, 0.2, 0.1, 0.5])            # a premultiplied, half-covered pixel
    (src, src_fbo), _ = chain.pool((4, 4))
    src_fbo.use()
    ctx.clear(*a)
    chain.run_one("const.1", src, fbo, 0.0)
    got = np.frombuffer(fbo.read(components=4), dtype=np.uint8).reshape(4, 4, 4)[1, 1] / 255
    b = np.array([0.25, 0.5, 1.0, 0.25])
    c = {"mix": b, "add": a + b, "screen": a + b - a * b, "multiply": a * b}[blend]
    c = np.clip(a + (c - a) * mix, 0, 1)
    c[3] = max(c[3], c[:3].max())                  # a pass covers what it lights
    assert np.allclose(got, c, atol=2 / 255), (got, c)


@pytest.mark.slow
def test_bloom_only_ever_adds_light(ctx):
    """`@blend add`: every channel of every pixel comes back at least what it
    was. A bloom that darkened anything would be a bug in the blend."""
    pic = white_line()
    px = light_run(ctx, "bloom", pic, amount=2.0)
    assert (px[..., :3].astype(int) >= pic[..., :3].astype(int)).all()


@pytest.mark.slow
def test_curve_inverted_is_bright_for_dark_within_its_alpha(ctx):
    got = curve(ctx, 0.0, invert=1)
    np.testing.assert_allclose(got[0, :, 0], 255 - ramp()[0, :, 0], atol=1)


@pytest.mark.slow
@pytest.mark.parametrize("contrast", [0.5, 1.5, 2.0, 3.0])
def test_curve_is_the_old_contrast_at_shape_log4(ctx, contrast):
    """`pow(max(c, 1e-6), contrast)` is Shape log4(contrast)."""
    got = curve(ctx, math.log(contrast, 4.0))
    c = ramp()[..., :3] / 255.0
    want = np.round(np.power(np.maximum(c, 1e-6), contrast) * 255.0)
    assert np.abs(got[..., :3] - want).max() <= 1
    assert (got[..., 3] == 255).all()


@pytest.mark.slow
def test_curve_keeps_black_black_and_a_kept_glow(ctx):
    """Shape -1 on premultiplied colour: exact black stays black, and a
    quarter-covered white stays a quarter covered. A picture keyed with keep
    colour has colour above its coverage (a glow); a neutral Curve passes it
    through, and a bent one keeps its brightness relative to it, never
    cutting it to its alpha."""
    h, w = ramp().shape[:2]
    px = np.zeros((h, w, 4), np.uint8)
    px[..., 3] = 255                               # opaque black
    px[0, :, :] = (64, 64, 64, 64)                 # white at a quarter's coverage
    got = curve(ctx, -1.0, px=px)
    assert got[1:, :, :3].max() == 0
    assert got[0, :, 3].max() <= 65 and got[0, :, :3].max() <= got[0, :, 3].max()
    inv = curve(ctx, 0.0, invert=1, px=px)
    np.testing.assert_allclose(inv[0, 0], (0, 0, 0, 64), atol=1)    # white inverted: clear-black

    px = np.zeros((h, w, 4), np.uint8)
    px[..., :] = (128, 64, 0, 51)                  # colour above alpha: a kept glow
    px[1, :, :] = (100, 0, 0, 0)                   # a glow with no coverage at all
    got = curve(ctx, 0.0, px=px)
    np.testing.assert_allclose(got[..., :3], px[..., :3], atol=1)
    bent = curve(ctx, 0.5, px=px)
    assert bent[0, 0, 0] > 51 and bent[1, 0, 0] > 0


@pytest.mark.slow
@pytest.mark.parametrize("name", sorted(set(FxState().specs) - SECOND_INPUT))
def test_each_effect_changes_the_frame(ctx, name):
    base = render(ctx, FxState())
    st = FxState()
    st.values[name]["on"] = True
    if name == "glimmer.1":
        st.values[name]["density"] = 1.0
    if name == "palette.1":                  # it starts at mix 0 (today's picture): turn it up
        st.values[name if "." in name else f"{name}.1"].update(mix=1.0, hue_from=155.0, hue_to=245.0)
    if name == "fade.1":                     # its level starts at 1 (today's picture): turn it down
        st.values[name]["level"] = 0.5
    if name == "curve.1":                    # shape 0 is the picture as it was: bend it
        st.values[name]["shape"] = 0.8
    dream = None
    if name == "dream.1":                    # with no worker it passes through
        dream = Fake()
    img = render(ctx, st, dream=dream)
    assert ctx.error == "GL_NO_ERROR"
    diff = np.abs(img[..., :3].astype(int) - base[..., :3]).sum()
    assert diff > FW * FH * 0.05, f"{name} left the frame (almost) as it was"


def _rest_curve(ctx):
    np.testing.assert_array_equal(curve(ctx, 0.0), ramp())


def _rest_distort(ctx, name):
    pic = distort_speckle()
    for mode in [{}, *distort_modes(name)]:
        for extra in ({}, {"split": 1.0}, {"smear": 1.0} if name == "shake" else {"split": 0.5}):
            got = distort_frames(ctx, name, pic, [0.0, 0.31], amount=0.0, **mode, **extra)
            for px in got:
                assert np.abs(px.astype(int) - pic).max() <= 1, (name, mode, extra)


def _rest_grain(ctx):
    pic = flat((120, 130, 140))
    px = light_run(ctx, "grain", pic, amount=0.0, steps=0)
    assert np.array_equal(px[..., :3], pic[..., :3])


def _rest_prism(ctx, rgb):
    """Amount 0, Tilt 0: every wavelength samples the same pixel, so the
    weights summed per channel have to come back to 1. Fringe is up too: it
    deepens the colour the split made, and with no split there is none."""
    pic = flat(rgb)
    px = light_run(ctx, "prism", pic, amount=0.0, tilt=0.0, fringe=2.0)
    assert np.abs(px[..., :3].astype(int) - pic[..., :3]).max() <= 1, px[0, 0]


def _rest_oilslick(ctx):
    pic = flat((180, 180, 180))
    px = light_run(ctx, "oilslick", pic, amount=0.0, glow=0.0, ground=0.0)
    assert np.abs(px[..., :3].astype(int) - pic[..., :3]).max() <= 1


def _rest_bloom(ctx):
    """A frame no brighter than the threshold has no light to give, and a
    frame of nothing stays nothing, Amount as high as it goes."""
    dim = flat((90, 90, 90))                       # 0.35, under a 0.6 threshold
    assert np.array_equal(light_run(ctx, "bloom", dim, threshold=0.6, amount=4.0)[..., :3],
                          dim[..., :3])
    assert not light_run(ctx, "bloom", flat((0, 0, 0), a=0), amount=4.0).any()


def _rest_testcard(ctx):
    pic = card_speckle(3)
    assert np.abs(card_run(ctx, pic, mix=0.0).astype(int) - pic).max() <= 1


def _rest_wavetable(ctx, settings):
    want = wavetable_noise()
    assert np.array_equal(wavetable_run(ctx, want, pos=0.0, **settings), want)


def _rest_wavetable_uncovered(ctx):
    """Density 0 grows no path, wherever Position is: the whole frame is
    uncovered."""
    want = wavetable_noise()
    assert np.array_equal(wavetable_run(ctx, want, pos=1.0, density=0.0), want)


_AT_REST = [
    pytest.param(_rest_curve, id="curve"),
    *[pytest.param(partial(_rest_distort, name=n), id=n) for n in ("shake", "wave", "blocks")],
    pytest.param(_rest_grain, id="grain"),
    *[pytest.param(partial(_rest_prism, rgb=c), id=f"prism{c}")
      for c in [(0, 0, 0), (255, 255, 255), (200, 90, 40)]],
    pytest.param(_rest_oilslick, id="oilslick"),
    pytest.param(_rest_bloom, id="bloom"),
    pytest.param(_rest_testcard, id="testcard"),
    *[pytest.param(partial(_rest_wavetable, settings=s), id=f"wavetable-{i}")
      for i, s in [
          ("defaults", {}),
          ("noodles", {"mode": 1, "blades": 5, "stagger": 1.0, "profile": 3, "depth": 1.0}),
          ("curls", {"mode": 2, "brush": 0.5, "length": 1.5, "jitter": 1.0, "profile": 1}),
          ("fine", {"scale": 24.0, "density": 0.4, "offset_x": 0.3, "offset_y": -0.7,
                    "trail": 0.0})]],
    pytest.param(_rest_wavetable_uncovered, id="wavetable-uncovered"),
]


@pytest.mark.slow
@pytest.mark.parametrize("case", _AT_REST)
def test_each_shipped_effect_at_rest_is_its_input(ctx, case):
    case(ctx)


@pytest.mark.slow
@pytest.mark.parametrize("h, s, v", [(0.0, 1.0, 1.0), (1 / 3, 1.0, 1.0), (2 / 3, 1.0, 1.0),
                                     (0.1, 0.5, 0.8), (0.75, 0.0, 0.6), (0.5, 1.0, 0.0)])
def test_every_pixel_is_its_place_on_the_cylinder(ctx, h, s, v):
    px = colour_run(ctx, hue=h, saturation=s, value=v)
    assert (px[..., 3] == 255).all()
    flat_ = px[..., :3].reshape(-1, 3).astype(int)
    assert (flat_ == flat_[0]).all(), "not one flat colour"
    assert np.abs(flat_[0] - colour_want(h, s, v)).max() <= 2, (flat_[0], colour_want(h, s, v))


def test_live_follows_each_effects_own_switch_and_mix():
    """`FxState.live`: an effect draws where it is wired while it is on above mix 0, at its own
    settings alone: no order, no target, no switch or mix over every effect."""
    st = FxState()
    for n in ("warp.1", "acid.1", "hueturn.1"):
        st.values[n]["on"] = True
    assert {n for n in st.names() if st.live(n)} == {"warp.1", "acid.1", "hueturn.1"}
    st.values["warp.1"]["mix"] = 0.0
    assert not st.live("warp.1") and st.live("acid.1")              # a dry effect reads through
    st.values["acid.1"]["on"] = False
    assert not st.live("acid.1") and st.live("hueturn.1")
    assert not hasattr(st, "on") and not hasattr(st, "mix")
    assert not st.live("no_such_effect")


@pytest.mark.slow
def test_mix_lays_the_dreamed_picture_back_on_its_input(ctx):
    fake = Fake()
    r = dream_rig(ctx, source=fake, values={"dream": {"mix": 0.5}})
    dream_draw(ctx, r, 1.0)
    got = dream_draw(ctx, r, 1.1)
    np.testing.assert_allclose(got[:3], [128, 128, 128], atol=2)   # red and cyan, halved


@pytest.mark.slow
def test_the_defaults_are_the_whole_cylinder_and_the_identity(ctx):
    v = FxState().values["palette.1"]
    assert v["on"] is False and v["mix"] == 0.0           # off, and mix 0
    assert (v["mode"], v["hue_from"], v["hue_to"], v["hue_turn"], v["sat_from"], v["sat_to"],
            v["val_from"], v["val_to"]) == (0, 0.0, 360.0, 0.0, 0.0, 1.0, 0.0, 1.0)
    # on, mix 1, the defaults, on an opaque ground (alpha 1; on a see-through
    # one the colour is premultiplied and scaled by alpha once more)
    inp, got = palette_run(ctx)
    assert np.abs(got - inp).max() <= 1.5 / 255           # the picture as it was


@pytest.mark.slow
def test_the_gradient_mode_is_still_there(ctx):
    inp, got = palette_run(ctx, mode=1)                    # the grey ramp: a greyscale
    assert np.abs(got[..., 0] - got[..., 1]).max() <= 1.5 / 255
    assert np.abs(got - inp).sum() > 1.0


@pytest.mark.slow
def test_the_turn_moves_the_whole_slice_and_keeps_its_width(ctx):
    """`hue_turn` (it wraps) is added to both ends: through a full turn the
    arc stays 60 degrees wide, wherever it lands."""
    for turn in (0.0, 90.0, 200.0, 330.0):
        _, got = palette_run(ctx, hue_from=170.0, hue_to=230.0, hue_turn=turn, sat_from=1.0,
                             sat_to=1.0, val_from=1.0, val_to=1.0)
        h, _, _ = hsv(got)
        lo, hi = (170.0 + turn) % 360.0, (230.0 + turn) % 360.0
        assert in_arc(h, lo, hi, 1.5).all(), turn
        spread = (h - lo) % 360.0
        assert spread.max() >= 58.0, turn                 # still the arc's whole width


@pytest.mark.slow
def test_wired_straight_into_an_output_it_draws(ctx):
    """With nothing wired in, the wired frame builds it (the one rule) and
    the output is its colour; GRAPH and the FX pane do not call it fed by
    nothing."""
    from support.mandel import _drawn, _wired

    from hyperspace import graphview
    from hyperspace.surface import effects

    r, s, vs = _wired(ctx, [("colour.1.slot.1", "output.1.image")],
                      {"colour": {"on": True, "hue": 2 / 3, "saturation": 1.0, "value": 1.0}})
    px = _drawn(ctx, r, s, vs)
    g = r._graph
    assert "colour.1.slot.1" in g.nodes and "colour.1.slot.1" not in g.dormant
    assert np.abs(px.reshape(-1, 3) - colour_want(2 / 3, 1.0, 1.0)).max() <= 2
    spec_ = G.read_graph({"frame": "wired", "nodes": [{"kind": "effect", "file": "colour"}],
                          "wires": [{"from": "colour.1.slot.1", "to": "output.1.image"}]},
                         effects=set(FxState().specs))
    assert "colour.1" not in G.unfed(spec_) and "colour.1" not in graphview.unreached(spec_)
    assert dict(effects.groups(spec_)) == {"→ output 1": ["colour.1"]}


@pytest.mark.slow
@pytest.mark.parametrize("vals", [{}, {"mode": 1},
                                  {"hue_from": 200.0, "hue_to": 200.0, "sat_from": 0.5}],
                         ids=["whole_wheel", "gradient", "one_hue"])
def test_quantize_leaves_exactly_the_tones_asked_for(ctx, vals):
    for n in (2, 5):
        _, got = palette_run(ctx, quantize=1, tones=n, **vals)
        assert len(np.unique(got.reshape(-1, 3), axis=0)) == n


@pytest.mark.slow
def test_quantized_gradient_tones_are_equally_spaced_along_the_ramp(ctx):
    _, got = palette_run(ctx, mode=1, quantize=1, tones=4)     # the grey ramp
    np.testing.assert_allclose(np.unique(got[..., 0]), [0.0, 1 / 3, 2 / 3, 1.0], atol=2 / 255)
