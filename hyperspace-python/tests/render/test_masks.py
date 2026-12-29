"""The mask passes: the matte from luma, alpha, chroma or peak with key, soft
and invert, the key's ramps, the feather, and a cut by the cover, drawn through
the real passes on a standalone context and held to a numpy oracle where
there is one."""

from __future__ import annotations

import numpy as np
import pytest
from support.black_is_clear import Still as KeyStill
from support.black_is_clear import _media as key_media
from support.black_is_clear import _passes, _section
from support.black_is_clear import _renderer as key_renderer
from support.graph_faces import Still, _fbo, _media, _px
from support.graph_masks import _draw as mask_draw
from support.graph_masks import _mask, _mask_px, _ramp
from support.graph_masks import _renderer as matte_renderer
from support.media_render import _draw, _rgba, _shape

from hyperspace import graph as G
from hyperspace import media_tex, view
from hyperspace.outputs import OutputDraw, Switches
from hyperspace.view import SHAPE, MatteState, ShapeState, ViewState

moderngl = pytest.importorskip("moderngl")

W, H = 16, 8
CW, CH = 160, 100


def _still() -> np.ndarray:
    """A W×H still, top row first: a grey ramp across the top half (0 to
    255), a colour per column below it (pure blue, red, dark green …), and
    a PNG's own alpha falling across the bottom rows."""
    px = np.zeros((H, W, 4), np.uint8)
    px[..., 3] = 255
    ramp = np.array([0, 1, 3, 5, 8, 13, 20, 26, 31, 40, 64, 96, 128, 180, 230, 255], np.uint8)
    px[: H // 2, :, :3] = ramp[None, :, None]
    cols = np.array([(0, 0, 255), (255, 0, 0), (0, 20, 0), (10, 10, 40), (200, 180, 20),
                     (3, 2, 1), (0, 0, 0), (60, 0, 60)] * 2, np.uint8)
    px[H // 2:, :, :3] = cols[None, :, :]
    px[-2:, :, 3] = np.linspace(0, 255, W).astype(np.uint8)[None, :]
    return px


def _oracle(px: np.ndarray, *, measure=0, level=0.02, soft=0.1, keep=True, invert=False,
            alpha=1.0, premultiplied=False) -> np.ndarray:
    """What a key pass makes of `px`, as floats 0–255 (rows as given):
    straight in (a channel's texture) or premultiplied in (a picture node's)."""
    c = px.astype(np.float64) / 255.0
    a = c[..., 3:]
    rgb = (np.where(a > 0, c[..., :3] / np.maximum(a, 1e-9), 0.0).clip(0, 1)
           if premultiplied else c[..., :3])
    m = (rgb @ np.array([0.2126, 0.7152, 0.0722]) if measure == 1 else rgb.max(-1))[..., None]
    if soft > 0:
        t = np.clip((m - level) / soft, 0.0, 1.0)
        k = t * t * (3 - 2 * t)
    else:
        k = (m > level).astype(np.float64)
    if invert:
        k = 1.0 - k
    cover = a * k
    out_rgb = rgb * (a if keep and not invert else cover)
    return np.concatenate([out_rgb, cover], -1) * alpha * 255.0


def _fit(r, size=(W, H), alpha=1.0, key=None) -> np.ndarray:
    """Channel a fitted (stretch) at `size`, read back rows top first, as ints."""
    r._media_frame_now().clear()
    tex = r._media_fit("a", size, alpha, key=key)
    assert r.ctx.error == "GL_NO_ERROR"
    raw = np.frombuffer(tex.read(), np.uint8).reshape(size[1], size[0], 4)
    return raw[::-1].astype(int)


def _premultiplied(px: np.ndarray) -> np.ndarray:
    a = px[..., 3:].astype(np.float64) / 255.0
    out = px.copy()
    out[..., :3] = (px[..., :3] * a + 0.5).astype(np.uint8)
    return out


CASES = [
    {},                                                   # the ask's defaults
    {"measure": 1},                                       # luma: pure blue goes
    {"level": 0.2, "soft": 0.0},                          # a hard edge
    {"level": 0.0, "soft": 1.0},                          # the widest ramp
    {"keep": False},                                      # colour goes with alpha
    {"invert": True},                                     # white is clear
    {"invert": True, "keep": False},
]


def _s(**kw) -> ViewState:
    return ViewState(nodes={SHAPE: ShapeState(lines=False, points=False, faces=False),
                            "matte.1": MatteState(**kw)})


def _flat(rgb, w=64, h=48) -> np.ndarray:
    px = np.zeros((h, w, 4), np.uint8)
    px[..., :3] = rgb
    px[..., 3] = 255
    return px


def _cut_frame(ctx, wires, nodes, delay=False):
    """Three frames of a turning shape through `wires`, the first output's
    picture; `delay`: a delay and a Trail on."""
    from hyperspace.render import Renderer
    from hyperspace.view import CutState, DelayState

    r = Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    spec = G.read_graph({"frame": "wired", "nodes": nodes,
                         "wires": [{"from": "shape.1", "to": "scene.geometry"},
                                   {"from": "pattern.1", "to": "shape.1.faces"}, *wires]},
                        effects=set(r.fx.state.specs))
    assert not spec.notes, spec.notes
    r.wiring = spec.wiring()
    r.fx.state.values["plasma.1"].update(on=True, level=0.0)
    if delay:
        r.fx.state.values["trail.1"].update(on=True, level=1.0, fade=10.0)
    s = ViewState(nodes={SHAPE: ShapeState.at(form=3, ang=[0.3, 0.7, 1.1, 0.5, 0.9, 1.3], faces=True),
                         "cut.1": CutState(amount=1.0, invert=True)})
    if delay:
        s.nodes["delay.1"] = DelayState(depth=4)
    out = None
    for k in range(3):
        vs = [OutputDraw(Switches(), (CW, CH), target=_fbo(ctx, CW, CH)) for _ in range(2)]
        r.draw_outputs(s, CW, CH, 1.0, vs, t_now=2.0 + k / 60)
        out = _px(vs[0].target)
    return out


@pytest.mark.slow
def test_a_keyed_picture_keeps_its_alpha_through_an_effect(ctx):
    """A keyed Test card through Fade (level 1, which keeps
    alpha) laid over a red channel on an opaque window: the channel shows
    where the card is black — the key is not made opaque when the card is
    painted into Fade's input."""
    r = key_renderer(ctx, key_media(a=KeyStill(_rgba(16, 9))))
    r.media.channels["a"].fit = 2
    for f in ("testcard.1", "fade.1"):
        r.fx.state.values[f].update(on=True, mix=1.0)
    assert not r.fx.compile_all()
    nodes = [{"kind": "composite"}, {"kind": "effect", "file": "testcard"},
             {"kind": "effect", "file": "fade"}]
    wires = (("channel.a", "composite.1.under"), ("channel.a", "testcard.1.slot.1.image"),
             ("testcard.1.slot.1", "fade.1.slot.1.image"), ("fade.1.slot.1", "composite.1.over"),
             ("composite.1", "output.all.image"))

    def red(keys):
        r.wiring = G.read_graph(_section(keys, wires, nodes)).wiring()
        # (level 0.2: the card's dark-grey ground, ~0.08, all clear)
        s = view.ViewState(nodes={SHAPE: ShapeState(lines=False, points=False, faces=False),
                                  "testcard.1.slot.1.key": view.KeyState(level=0.2)})
        (pic,) = _draw(ctx, r, s, size=(96, 64), frames=2)
        return ((pic[..., 0] > 200) & (pic[..., 1] < 60) & (pic[..., 2] < 60)).mean()

    assert red(None) < 0.05                       # the card covers the channel
    assert red(["testcard.1.slot.1"]) > 0.3                # keyed: the channel shows through


@pytest.mark.slow
def test_a_trail_cut_by_the_cover_under_an_effect_is_drawn(ctx):
    """A delay's trail, cut by the faces' cover, added on the scene, an effect
    after (Plasma at level 0: the picture as it is)."""
    nodes = [{"kind": "effect", "file": "plasma"}, {"kind": "effect", "file": "trail"},
             {"kind": "delay"}, {"kind": "cut"}, {"kind": "composite", "blend": "add"}]
    base = [{"from": "scene", "to": "composite.1.under"}, {"from": "composite.1", "to": "plasma.1.slot.1.image"},
            {"from": "plasma.1.slot.1", "to": "output.all.image"}, {"from": "scene", "to": "delay.1.image"},
            {"from": "delay.1", "to": "trail.1.slot.1.stack"}, {"from": "trail.1.slot.1", "to": "cut.1.image"},
            {"from": "cut.1", "to": "composite.1.over"}]
    alone = _cut_frame(ctx, base, nodes, delay=True)
    with_cover = _cut_frame(ctx, [*base, {"from": "scene.cover", "to": "cut.1.mask"}], nodes,
                            delay=True)
    lit = (alone[..., :3].max(axis=2) > 8).mean()
    assert lit > 0.05
    assert (with_cover[..., :3].max(axis=2) > 8).mean() > 0.5 * lit, "drawn black"


@pytest.mark.slow
def test_a_cut_by_the_cover_leaves_the_frame_drawn(ctx):
    nodes = [{"kind": "effect", "file": "plasma"}, {"kind": "cut"},
             {"kind": "composite", "blend": "add"}]
    base = [{"from": "scene", "to": "composite.1.under"}, {"from": "composite.1", "to": "plasma.1.slot.1.image"},
            {"from": "plasma.1.slot.1", "to": "output.all.image"}]
    cut = [{"from": "scene", "to": "cut.1.image"}, {"from": "scene.cover", "to": "cut.1.mask"},
           {"from": "cut.1", "to": "composite.1.over"}]
    alone = _cut_frame(ctx, base, nodes)
    with_cut = _cut_frame(ctx, base + cut, nodes)
    lit = (alone[..., :3].max(axis=2) > 8).mean()
    assert lit > 0.05
    # (the cut adds on: never darker than the picture under it)
    assert (with_cut[..., :3] >= alone[..., :3] - 1).all()
    assert (with_cut[..., :3].max(axis=2) > 8).mean() >= lit
    assert np.isfinite(with_cut).all()


@pytest.mark.slow
def test_a_keyed_effect_lets_the_scene_through_its_black(ctx):
    """Not a channel: the test card (opaque, with black between its lines)
    composited over the scene. Unkeyed it covers the shape; keyed, the shape
    shows where the card is black — the whole draw, through `KeyNode`."""
    r = key_renderer(ctx, None)
    st = r.fx.state
    st.values["testcard.1"].update(on=True, mix=1.0)
    assert not r.fx.compile_all()
    nodes = [{"kind": "composite"}, {"kind": "effect", "file": "testcard"}]
    wires = (("shape.1", "scene.geometry"), ("scene", "composite.1.under"),
             ("scene", "testcard.1.slot.1.image"), ("testcard.1.slot.1", "composite.1.over"),
             ("composite.1", "output.all.image"))

    def drawn(keys):
        r.wiring = G.read_graph(_section(keys, wires, nodes)).wiring()
        (pic,) = _draw(ctx, r, _shape(), size=(96, 64), frames=2)
        return pic

    def shape_pixels(pic):        # the shape's white-ish edges and faces, not the card's
        return int(((pic[..., :3] > 40).all(-1) & (pic[..., :3].std(-1) < 30)).sum())

    covered = drawn(None)
    clear = drawn(["testcard.1.slot.1"])
    assert "testcard.1.slot.1(key)" in [n.name for n in r._graph.order]
    assert (clear != covered).any()
    assert shape_pixels(clear) > shape_pixels(covered), (shape_pixels(clear),
                                                         shape_pixels(covered))


@pytest.mark.slow
@pytest.mark.parametrize("kw", CASES)
def test_a_keyed_picture_or_channel_matches_its_oracle(ctx, kw):
    """A channel through the real fit pass, and a premultiplied picture through
    `MaskPasses.key`, within a step of 8-bit rounding — pure black always
    clear, the source's own alpha kept under the key."""
    m = key_media(a=KeyStill(_still()))
    m.channels["a"].fit = 2                               # stretch: 1:1 at W×H
    r = key_renderer(ctx, m)
    got = _fit(r, key=media_tex.Key(**kw))
    assert np.abs(got - _oracle(_still(), **kw)).max() <= 1.5
    if not kw.get("invert"):
        assert (got[: H // 2, 0] == 0).all()
    half = _fit(r, alpha=0.5, key=media_tex.Key(**kw))      # a composite's under alpha on top
    assert np.abs(half - _oracle(_still(), alpha=0.5, **kw)).max() <= 1.5

    _, mp = _passes(ctx)
    pre = _premultiplied(_still())
    src = ctx.texture((W, H), 4, pre.tobytes())
    out = mp.key(src, "t", (W, H), media_tex.Key(**kw))
    got = np.frombuffer(out.read(), np.uint8).reshape(H, W, 4).astype(int)
    want = _oracle(pre, premultiplied=True, **kw)
    assert np.abs(got - want).max() <= 2.5, np.abs(got - want).max()


@pytest.mark.slow
def test_a_narrow_smooth_matte_keeps_its_edges(ctx):
    """The smooth ramp's upper edge is the key plus the softness: an alpha
    Matte keyed at 1, softness 1.49e-7, gives an opaque pixel about 0.5."""
    opaque = _flat((255, 255, 255))
    r = matte_renderer(ctx, _media(a=Still(opaque)))
    mask_draw(ctx, r, _s(source=1, key=1.0, soft=1.4901161193847656e-7))
    got = _mask_px(_mask(r))
    assert np.abs(got.astype(int) - 128).max() <= 1, np.unique(got)


@pytest.mark.slow
def test_a_saved_matte_draws_as_it_did(ctx):
    """The defaults (luma, smooth) are the old pass's bytes: a matte saved
    without a ramp reads ramp 0."""
    media = _media(a=Still(_ramp()))
    r = matte_renderer(ctx, media)
    mask_draw(ctx, r, _s(soft=0.2))
    row = _mask_px(_mask(r))[24]
    v = np.linspace(0, 255, 64).round() / 255.0          # luma of a grey is its value
    t = np.clip((v - 0.3) / 0.4, 0.0, 1.0)
    want = t * t * (3.0 - 2.0 * t) * 255.0
    assert np.abs(row - want).max() <= 1.0


@pytest.mark.slow
def test_peak_passes_a_saturated_colour_luma_does_not(ctx):
    media = _media(a=Still(_flat((200, 0, 0))))
    r = matte_renderer(ctx, media)
    mask_draw(ctx, r, _s(source=3, key=0.5))
    assert (_mask_px(_mask(r)) == 255).all()
    r = matte_renderer(ctx, media)
    mask_draw(ctx, r, _s(source=0, key=0.5))
    assert (_mask_px(_mask(r)) == 0).all()


@pytest.mark.slow
def test_the_feather_softens_only_the_alpha_and_not_a_letterbox_edge(ctx):
    """Feather 0 runs no blur; above 0 the ramp is blurred and the clear edge
    is softer, the colour (kept) untouched — for a picture and a channel; a
    letterboxed channel keeps full alpha inside its picture."""
    px = np.zeros((32, 32, 4), np.uint8)
    px[..., 3] = 255
    px[:, 16:, :3] = 200                          # black left, grey right
    _, mp = _passes(ctx)
    calls = []
    real = mp.feather
    mp.feather = lambda *a, **k: calls.append(a) or real(*a, **k)
    src = ctx.texture((32, 32), 4, px.tobytes())

    def keyed(feather):
        out = mp.key(src, "t", (32, 32), media_tex.Key(feather=feather))
        return np.frombuffer(out.read(), np.uint8).reshape(32, 32, 4).astype(int)

    hard = keyed(0.0)
    assert calls == [] and hard[8, 15, 3] == 0 and hard[8, 16, 3] == 255
    soft = keyed(4.0)
    assert len(calls) == 1 and calls[0][2] == 4.0
    assert 0 < soft[8, 15, 3] < 255 and 0 < soft[8, 16, 3] < 255
    assert soft[8, 0, 3] == 0 and soft[8, 31, 3] == 255
    assert (soft[:, 16:, :3] == 200).all()
    m = key_media(a=KeyStill(px))
    m.channels["a"].fit = 2
    rr = key_renderer(ctx, m)
    ch = _fit(rr, (32, 32), key=media_tex.Key(feather=4.0))
    assert 0 < ch[8, 15, 3] < 255 and (ch[:, 16:, :3] == 200).all()

    lb = np.full((8, 32, 4), 200, np.uint8)
    lb[..., 3] = 255
    m = key_media(a=KeyStill(lb))
    m.channels["a"].fit = 1                       # contain: letterboxed
    got = _fit(key_renderer(ctx, m), (32, 32), key=media_tex.Key(feather=6.0))
    inside = got[got[..., 3] > 0]
    assert len(inside) and (inside[..., 3] == 255).all()


@pytest.mark.slow
def test_the_linear_ramp_is_a_straight_line_to_the_peak(ctx):
    """Linear is a straight line where smooth bends; peak linear at an eighth
    is min(4 · peak, 1) to a byte; at level 0, softness 1 a pixel's peak is its
    alpha, its colour kept."""
    media = _media(a=Still(_ramp()))
    rows = {}
    for ramp in (0, 1):
        r = matte_renderer(ctx, media)
        mask_draw(ctx, r, _s(source=3, key=0.5, soft=0.5, ramp=ramp))
        rows[ramp] = _mask_px(_mask(r))[24]
    x = np.linspace(0, 255, 64).round()
    assert np.abs(rows[1] - x).max() <= 1.0          # (v − 0) / 1: the ramp itself
    assert np.abs(rows[0] - x).max() > 10            # a smoothstep bends it

    px = _ramp()
    r = matte_renderer(ctx, _media(a=Still(px)))
    mask_draw(ctx, r, _s(source=3, key=0.125, soft=0.125, ramp=1))
    got = _mask_px(_mask(r))[24]
    peak = px[24, :, :3].max(axis=1) / 255.0
    want = np.minimum(4.0 * peak, 1.0) * 255.0
    assert np.abs(got - want).max() <= 1.0, (got, want.round())

    px = _tinted_ramp()
    _, mp = _passes(ctx)
    src = ctx.texture((W, H), 4, px.tobytes())
    out = mp.key(src, "t", (W, H), media_tex.Key(level=0.0, soft=1.0, keep=True, ramp=1))
    got = np.frombuffer(out.read(), np.uint8).reshape(H, W, 4).astype(int)
    peak = px[..., :3].max(axis=2).astype(int)
    assert np.abs(got[..., 3] - peak).max() <= 1
    np.testing.assert_array_equal(got[..., :3], px[..., :3])       # colour kept


def _tinted_ramp():
    """A premultiplied, opaque grey ramp across, a colour per row."""
    x = np.linspace(0, 255, W).round().astype(np.uint8)
    px = np.zeros((H, W, 4), np.uint8)
    for row, tint in enumerate([(1, 1, 1), (1, 0, 0), (0, 1, 0), (0, 0, 1),
                                (1, 1, 0), (0, 1, 1), (1, 0, 1), (1, 0.5, 0.25)]):
        for c in range(3):
            px[row, :, c] = (x * tint[c]).round().astype(np.uint8)
    px[..., 3] = 255
    return px
