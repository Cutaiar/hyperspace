"""Each output's picture and its last steps: fit, cap, hands, mix, flips, dim."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest
from support.ghost import hand_mask, tracker
from support.outputs import (
    H,
    W,
    _presented,
    _src,
    fbo,
    px,
    rig,
    run,
    same_bytes,
    scene_view,
    views,
    wviews,
)
from wiredframe import Thru

from hyperspace import outputs as O
from hyperspace.outputs import Switches, fit, preview_size
from hyperspace.view import shape_of
from render._18 import (
    DH,
    DW,
    EIGHT,
    FakeBackend,
    Stage,
    dim_frames,
    dim_renderer,
    lay,
    mirror,
    registry,
    today,
)


@pytest.fixture
def stage(gl_window_ok):
    moderngl = pytest.importorskip("moderngl")
    pytest.importorskip("glfw")
    import glfw

    if not glfw.init():
        pytest.skip("glfw.init failed")
    st = Stage(moderngl)
    try:
        yield st
    finally:
        st.close()


@pytest.fixture
def output_rig():
    from hyperspace.overlay import Output

    reg = registry()
    b = FakeBackend()
    out = Output("win", b, allowed=True)
    out.register(reg)
    return SimpleNamespace(reg=reg, out=out, b=b)


def test_fit_and_capped_keep_the_aspect_inside_the_box():
    assert O.capped((3840, 2160), (1920, 1080)) == (1920, 1080)        # 2× HiDPI 1080p
    assert O.capped((3840, 2400), (1920, 1080)) == (1728, 1080)        # 16:10: height binds
    assert O.capped((3456, 1956), (1920, 1080)) == (1908, 1080)
    assert O.capped((1280, 800), (1920, 1080)) == (1280, 800)          # inside: unchanged
    assert O.capped((3840, 2160), None) == (3840, 2160)                # full: no cap
    assert O.capped((0, 0), (1920, 1080)) == (1, 1)
    assert fit((640, 400), (640, 400)) == (0, 0, 640, 400)
    assert fit((1920, 1080), (1280, 720)) == (0, 0, 1280, 720)          # same aspect: scaled
    assert fit((1600, 900), (1600, 1200)) == (0, 150, 1600, 900)        # letterbox: bars top/bottom
    assert fit((1600, 900), (800, 900)) == (0, 225, 800, 450)
    assert fit((900, 1600), (1600, 900)) == (547, 0, 506, 900)          # pillarbox
    x, y, w, h = fit((1920, 1080), (1024, 768))
    assert (w, h) == (1024, 576) and (x, y) == (0, 96)
    assert abs(w / h - 1920 / 1080) < 0.01
    assert fit((0, 0), (300, 200)) == (0, 0, 300, 200)                  # degenerate: the whole
    for src, dst in (((7, 3), (5, 11)), ((1, 1000), (1000, 1))):        # always inside dst
        x, y, w, h = fit(src, dst)
        assert x >= 0 and y >= 0 and w >= 1 and h >= 1 and x + w <= dst[0] and y + h <= dst[1]


def test_preview_size_keeps_the_aspect_under_both_caps():
    assert preview_size((1920, 1080), None) == (1280, 720)
    assert preview_size((1920, 1080), (960, 540)) == (960, 540)
    assert preview_size((640, 360), None) == (640, 360)


def test_the_render_cap_is_an_output_param_read_from_the_config(output_rig, tmp_path):
    from hyperspace import config
    from hyperspace.overlay import RENDER_NAMES, render_index
    from hyperspace.params import Kind

    rig = output_rig

    p = rig.reg["output.render"]
    assert p.kind is Kind.ENUM and p.choices == RENDER_NAMES and not p.persist
    assert RENDER_NAMES[p.value] == "1080p" and rig.out.max_frame == (1920, 1080)
    p.set(RENDER_NAMES.index("full"))
    assert rig.out.max_frame is None
    p.set(RENDER_NAMES.index("720p"))
    assert rig.out.max_frame == (1280, 720)
    assert render_index("4k") == render_index("1080p")         # not a cap: the default

    p = tmp_path / "config.toml"
    assert config.load(p)["output"]["render"] == "1080p"
    p.write_text('[output]\nrender = "full"\n')
    assert config.load(p)["output"]["render"] == "full"
    p.write_text('[output]\nrender = "4k"\n')
    cfg = config.load(p)
    assert cfg["output"]["render"] == "1080p" and any("render" in n for n in cfg["notes"])


def test_the_mouse_is_mirrored_on_a_flipped_output_one():
    from hyperspace.app import flipped

    S = O.Switches
    assert flipped(None, 10, 20, 100, 50) == (10, 20)
    assert flipped(S(), 10, 20, 100, 50) == (10, 20)
    assert flipped(S(flip_x=True), 10, 20, 100, 50) == (90, 20)
    assert flipped(S(flip_y=True), 10, 20, 100, 50) == (10, 30)
    assert flipped(S(flip_x=True, flip_y=True), 10, 20, 100, 50) == (90, 30)


@pytest.mark.slow
def test_overlay_adds_the_hands_coverage_before_or_after(ctx):
    """Overlay's see-through ground (the first output only, in the environment):
    the hands add their coverage to the alpha whether they are laid over
    the effects or put through them; the ground with no hands stays
    see-through; the dim fades both."""

    S = O.Switches
    mask = hand_mask(ctx, _src(), solid=True)
    r = rig(ctx, bg=0.0)
    with_scene, alone, scene_thru, alone_thru = run(ctx, r, wviews(
        ctx, r, S(), S(picture=False), Thru(), Thru(picture=False), bg=0.0))
    for img in (with_scene, alone):
        assert img[..., 3][mask].min() == 255
    outside = ~hand_mask(ctx, _src())
    assert alone[..., 3][outside].max() == 0
    assert with_scene[..., 3].min() < 255
    # through the warp the hands move a little, but their coverage comes with them
    assert alone_thru[..., 3].sum() > 0.7 * alone[..., 3].sum()
    assert scene_thru[..., 3].sum() > with_scene[..., 3].sum() - 0.3 * alone[..., 3].sum()
    for img in (scene_thru, alone_thru):                        # premultiplied: a ≥ colour
        assert (img[..., 3] + 2 >= img[..., :3].max(axis=2)).all()
    dark = alone_thru[..., :3].max(axis=2) == 0                # the ground stays see-through
    assert dark.sum() > 0.5 * dark.size and alone_thru[..., 3][dark].max() <= 2
    assert not np.array_equal(alone_thru, alone)
    faded = run(ctx, rig(ctx, bg=0.0, dim=0.5), views(ctx, S(picture=False), bg=0.0))[0]
    assert abs(faded[..., 3][mask].mean() - 127.5) <= 1


@pytest.mark.slow
def test_through_with_no_effect_on_is_hands_over(ctx):
    """With no effect on, a through window draws what the hands over draws,
    and with no guide there is no readout layer."""
    S = O.Switches
    r = rig(ctx, effects=())
    a, b, c, d = run(ctx, r, wviews(ctx, r, S(), Thru(), S(picture=False), Thru(picture=False)))
    assert np.array_equal(a, b) and np.array_equal(c, d)
    assert r.stats["readout"] is False


@pytest.mark.slow
def test_each_of_the_eight_states_shows_its_picture(ctx):
    """Warp + kaleido on, all eight on one frame:
    3 = 4 and 7 = 8 byte for byte (six pictures); 1 is today's frame and
    holds the hands undistorted; 2 and 6 differ from 1 and 5 where the
    hands are (the effects bend them); 5 is the hands alone on the
    ground; 6 is the hands alone through the chain, with no scene; 7 is
    black. Three pictures through the effects (the run, and
    the copies of the two through outputs that show a hand), three chain
    runs."""

    fx = ("warp.1", "kaleido.1")
    r = rig(ctx, effects=fx)
    p = run(ctx, r, wviews(ctx, r, *EIGHT))
    assert len(r.stats["ends"]) == r.stats["chain_runs"] == 3
    s1, s2, s3, s4, s5, s6, s7, s8 = p
    assert np.array_equal(s3, s4) and np.array_equal(s7, s8)
    assert len({a.tobytes() for a in p}) == 6
    assert np.array_equal(s1, today(ctx, rig(ctx, effects=fx)))          # the default
    solid, cover = hand_mask(ctx, _src(), solid=True), hand_mask(ctx, _src())
    assert np.array_equal(s1[solid], s5[solid])                         # unbent, over the scene
    assert s5[~cover][..., :3].max() == 0                               # the hands alone
    for through, over in ((s2, s1), (s6, s5)):
        assert np.abs(through[cover] - over[cover])[..., :3].sum() > 50_000
    assert s6[..., :3].max() > 100 and s6[..., 3].min() == 255          # hands, bent, on black
    assert s7[..., :3].max() == 0
    # the scene through the effects is the same in 1, 2 and 3 away from the hands
    # (2: up to rounding where a bent hand's faint edge lands)
    far = ~cover & ~(s6[..., :3].max(axis=2) > 0)
    assert np.array_equal(s1[far], s3[far])
    assert np.abs(s2[far] - s3[far]).mean() < 0.5


@pytest.mark.slow
def test_a_capped_frame_is_drawn_smaller_and_shown_whole_on_output_one(ctx):
    """The render cap (output.render): output 1 a 2× HiDPI framebuffer
    (2W×2H at dpr 2) under a W×H cap draws the scene at W×H — the strokes
    at their on-screen width, dpr scaled alike — and shows it scaled over
    the whole framebuffer: box-filtered back down it is the uncapped W×H
    frame at dpr 1."""
    S = O.Switches
    ref = run(ctx, rig(ctx), views(ctx, S()))[0]
    r = rig(ctx)
    r.max_frame = (W, H)
    vs = views(ctx, S(), sizes={0: (2 * W, 2 * H)})
    s = scene_view()
    for k in range(4):
        shape_of(s).ang = [a + 0.05 for a in shape_of(s).ang]
        r.draw_outputs(s, W, H, 2.0, vs, t_now=2.0 + k / 30)
    assert ctx.error == "GL_NO_ERROR"
    assert r.scene_pass_of("scene").target.size == (W, H) and r.stats["direct"] is False
    big = px(ctx, vs[0].target)
    assert big.shape == (2 * H, 2 * W, 4)
    down = big.reshape(H, 2, W, 2, 4).mean(axis=(1, 3))
    err = np.abs(down - ref)[..., :3].mean()
    assert err < 3.0, err
    # uncapped, the same framebuffer draws at its own size, direct
    r.max_frame = None
    r.draw_outputs(s, W, H, 2.0, vs, t_now=3.0)
    assert r.scene_pass_of("scene").target.size == (2 * W, 2 * H) and r.stats["direct"] is True


@pytest.mark.slow
def test_a_crossfade_lines_up_on_a_further_display_of_another_shape(stage):
    """The other deck's picture is at the first display's shape; laid on a window of
    another shape it must not be stretched. Both decks the same picture at k 0.5 add up to that
    picture, wherever it's laid, if and only if they line up."""
    from hyperspace import app
    from hyperspace.outputs import Slot

    glfw = stage.glfw
    moderngl = stage.moderngl
    w, h = 160, 90
    ctx = stage.ctx
    frame = ctx.texture((w, h), 4)
    px = np.zeros((h, w, 4), dtype=np.uint8)
    px[..., 3] = 255
    px[20:40, 30:50, 0] = 255                  # marks to miss
    px[50:70, 100:140, 1] = 255
    frame.write(px.tobytes())
    # the other deck's whole picture, at a first display's 16:10 shape: the frame in its bars
    mw, mh = 320, 200
    inner = app.fit((w, h), (mw, mh))
    mix_tex = ctx.texture((mw, mh), 4)
    tmp = np.zeros((mh, mw, 4), dtype=np.uint8)
    tmp[..., 3] = 255
    big = np.repeat(np.repeat(px, inner[2] // w, axis=1), inner[3] // h, axis=0)
    tmp[inner[1]:inner[1] + big.shape[0], inner[0]:inner[0] + big.shape[1]] = big
    mix_tex.write(tmp.tobytes())
    slot = Slot(2, switches=Switches())
    view = SimpleNamespace(handoff=app.Handoff(frame, (w, h), (0, 0, 10, 10), mix=mix_tex, mix_k=0.5))
    also = app.Also("B", size=(200, 200))     # square, not 16:10
    ho = app._also_handoff(slot, view, also, Slot(1), None, (w, h))
    plain = app.Handoff(frame, (w, h), ho.rect)
    stage.hints()
    win = glfw.create_window(*also.size, "x", None, stage.root_win)
    stage.wins.append(win)
    ctx.finish()
    glfw.make_context_current(win)
    pres = app.Presenter(moderngl.create_context())

    def shot(handoff):
        pres.present(handoff, also.size)
        raw = pres.ctx.screen.read(viewport=(0, 0, *also.size), components=3)
        return np.frombuffer(raw, dtype=np.uint8).reshape(also.size[1], also.size[0], 3).astype(int)

    mixed, alone = shot(ho), shot(plain)
    stretched = shot(replace(ho, mix_viewport=None))
    glfw.make_context_current(stage.root_win)
    assert alone.max() > 200
    near = np.abs(mixed - alone)
    # (scaled edges differ by a texel; everywhere inside the marks and the ground they agree)
    assert np.mean(near > 40) < 0.02, np.mean(near > 40)
    assert np.mean(np.abs(stretched - alone) > 40) > 2 * np.mean(near > 40), "and stretched, it doesn't"


@pytest.mark.slow
@pytest.mark.parametrize("effects", [(), ("warp.1", "kaleido.1")])
def test_a_presenter_output_flips_like_a_target_view(ctx, effects):
    """Output 2+ (the Presenter's own shader, the Handoff carrying the
    flags): the same picture a flipped target view gets, at the frame's
    size and letterboxed, and the unflipped picture mirrored."""
    S = O.Switches
    r = rig(ctx, effects=effects, guide=1, dim=0.8, alpha=0.7)
    got = _presented(ctx, r, [(S(flip_x=True), (W, H)), (S(flip_y=True, dim=0.5), (300, 300)),
                              (S(), (W, H))])
    for target, presented in got:
        assert np.array_equal(target, presented)
    (fx_t, _), _, (plain, _) = got
    assert np.array_equal(fx_t, mirror(plain, True, False))


@pytest.mark.slow
@pytest.mark.parametrize("alpha", [0.25, 1.0])
def test_a_presented_guide_goes_on_at_its_hands_nodes_opacity(ctx, alpha):
    """The scene on an output's hands port and hands 1's layer on its
    guide port: a presenter lays the guide at hands 1's opacity, as a
    target view does, not at the laid picture's."""
    from hyperspace import graph as G

    r = rig(ctx, effects=(), guide=1, alpha=alpha)
    section = {"frame": "wired", "nodes": [{"kind": "hands"}],
               "wires": [{"from": "shape.1", "to": "scene.geometry"},
                         {"from": "scene", "to": "output.all.image"},
                         {"from": "scene", "to": "output.all.hands"},
                         {"from": "hands.1.layer", "to": "output.all.guide"},
                         {"from": "pattern.1", "to": "shape.1.faces"},
                         {"from": "hands.1", "to": "scene.geometry"},
                         {"from": "hands.1", "to": "hands.1.layer.hands"}]}
    spec = G.read_graph(section)
    assert not spec.notes, spec.notes
    r.wiring = spec.wiring()
    pres = O.Presenter(ctx)
    vs = [O.OutputDraw(Switches(), (W, H), target=fbo(ctx)),
          O.OutputDraw(Switches(), (W, H), presenter=pres)]
    target, _ = run(ctx, r, vs)
    assert vs[1].handoff.readout is not None
    assert vs[1].handoff.readout_alpha == pytest.approx(alpha)
    dst = fbo(ctx)
    pres.present(vs[1].handoff, (W, H), target=dst)
    presented = px(ctx, dst)
    vs[0].target.use()
    pres.release()
    assert np.array_equal(target, presented)

@pytest.mark.slow
def test_a_presenter_shows_a_handoff_made_before_a_reload_of_outputs(ctx):
    """A Handoff of the shape before `readout_alpha` (the app's, built by a
    module the reload left alone) with no readout presents as today's."""
    from dataclasses import fields

    frame = ctx.texture((W, H), 4)
    pic = np.zeros((H, W, 4), dtype=np.uint8)
    pic[..., 3] = 255
    pic[40:80, 60:120, 0] = 255
    frame.write(pic.tobytes())
    hands = ctx.texture((W, H), 4)
    lay = np.zeros((H, W, 4), dtype=np.uint8)
    lay[100:160, 200:260] = (0, 255, 0, 255)
    hands.write(lay.tobytes())
    new = O.Handoff(frame, (W, H), (0, 0, W, H), hands=hands, alpha=0.5)
    old = SimpleNamespace(**{f.name: getattr(new, f.name) for f in fields(new)
                             if f.name != "readout_alpha"})
    pres = O.Presenter(ctx)
    got = []
    for ho in (new, old):
        dst = fbo(ctx)
        pres.present(ho, (W, H), target=dst)
        got.append(px(ctx, dst))
    pres.release()
    assert got[0][..., 1].max() > 100
    assert np.array_equal(got[0], got[1])

@pytest.mark.slow
def test_an_output_of_another_aspect_is_letterboxed_and_the_hands_stay_registered(ctx):
    """A square output half the frame's width shows the whole frame
    centred, scaled, with black bars; the hands are laid in the same rect,
    so they sit on the same part of the shape as on the first output."""
    S = O.Switches
    r = rig(ctx)
    big, small = run(ctx, r, views(ctx, S(), S(), sizes={1: (240, 240)}))
    x, y, w, h = fit((W, H), (240, 240))
    assert (x, y, w, h) == (0, 40, 240, 160)
    bars = np.concatenate([small[:y], small[y + h:]])
    assert bars[..., :3].max() == 0 and bars[..., 3].min() == 255
    inner = small[y:y + h, x:x + w]
    half = big.reshape(h, 2, w, 2, 4).mean(axis=(1, 3))         # the frame, box-filtered
    err = np.abs(inner - half)[..., :3].mean()
    assert err < 2.0, err
    for dx, dy in ((2, 0), (0, 2)):                              # off by two pixels is far worse
        shifted = np.abs(np.roll(inner, (dy, dx), axis=(0, 1)) - half)[..., :3].mean()
        assert shifted > 3 * err + 1, (dx, dy, shifted, err)
    # the hands alone, letterboxed: they land where the frame's hands land
    hands, small_hands = run(ctx, rig(ctx), views(ctx, S(picture=False), S(picture=False),
                                                 sizes={1: (240, 240)}))
    lit_big = hands[..., :3].max(axis=2).reshape(h, 2, w, 2).max(axis=(1, 3)) > 40
    lit_small = small_hands[y:y + h, x:x + w][..., :3].max(axis=2) > 40
    assert lit_small.sum() > 200
    assert (lit_small & lit_big).sum() > 0.85 * lit_small.sum()


@pytest.mark.slow
def test_the_frame_through_a_texture_is_the_same_bytes(ctx):
    """Two outputs with the same switches share one pipeline, which ends in
    a frame texture; each output's copy is the direct frame's bytes, with
    the effects on and off, at 0 and 4 samples."""
    from hyperspace.render import Renderer

    for effects in ((), ("warp.1",)):
        want = today(ctx, rig(ctx, effects=effects))
        r = rig(ctx, effects=effects)
        vs = views(ctx, O.Switches(), O.Switches())
        got = run(ctx, r, vs)
        for g in got:
            assert np.array_equal(g, want)
    # MSAA on the first output: the scene samples follow it, the copy too
    want = today(ctx, rig(ctx), samples=4)
    r = rig(ctx)
    a, b = fbo(ctx, samples=4), fbo(ctx)
    vs = [O.OutputDraw(O.Switches(), (W, H), target=a), O.OutputDraw(O.Switches(), (W, H), target=b)]
    run(ctx, r, vs)
    assert same_bytes(ctx, px(ctx, a, 4), want) and same_bytes(ctx, px(ctx, b), want)
    assert isinstance(r, Renderer)


@pytest.mark.slow
@pytest.mark.parametrize("effects", [(), ("warp.1", "kaleido.1")])
def test_the_presenter_shows_what_a_target_view_shows(ctx, effects):
    """The presenter follows the `Handoff`'s five steps with its own
    programs: for every switch state, at the frame's size and letterboxed
    into another shape, with hands.1.alpha, the guide's readout layer and
    master × own dim, its picture is the target view's, byte for byte."""
    S = O.Switches
    r = rig(ctx, effects=effects, alpha=0.7, dim=0.8, guide=1)
    pairs = [(sw, (W, H)) for sw in EIGHT]
    pairs += [(S(dim=0.5), (300, 300)), (Thru(dim=0.6), (W, H)),
              (S(picture=False), (640, 300))]
    got = _presented(ctx, r, pairs)
    for (sw, size), (want, shown) in zip(pairs, got, strict=True):
        assert np.array_equal(want, shown), (sw, size)
        assert shown[..., 3].min() == 255                    # a later output is opaque
    assert any(p[0][..., :3].max() > 100 for p in got)       # something was drawn


@pytest.mark.slow
@pytest.mark.parametrize("fx, fy", [(True, False), (False, True), (True, True)])
def test_a_flipped_output_is_its_picture_mirrored_once(ctx, fx, fy):
    """Each flag mirrors that output's whole picture (the frame, the hands laid
    after and the guide's readout) inside its fit rect, once, and nothing on
    another output."""
    S = O.Switches
    # output 2 sends the hands through the effect, so the guide's readout
    # is a layer of its own and output 1 lays frame, hands and readout
    r0 = rig(ctx, guide=1)
    plain, other = run(ctx, r0, wviews(ctx, r0, S(), Thru()))
    r = rig(ctx, guide=1)
    flipped, still = run(ctx, r, wviews(ctx, r, S(flip_x=fx, flip_y=fy), Thru()))
    assert r.ghost_of("hands.1").readout is not None and r.stats["layer"] and r.stats["readout"]
    assert np.array_equal(flipped, mirror(plain, fx, fy))
    assert np.array_equal(still, other)                       # output 2 untouched
    assert not np.array_equal(flipped, plain)
    # letterboxed: the flip is inside the fit rect, the bars stay where they are
    _, plain = run(ctx, rig(ctx), views(ctx, S(), S(), sizes={1: (240, 240)}))
    _, flipped = run(ctx, rig(ctx), views(ctx, S(), S(flip_x=fx, flip_y=fy),
                                          sizes={1: (240, 240)}))
    x, y, w, h = fit((W, H), (240, 240))
    assert np.array_equal(flipped[:y], plain[:y]) and np.array_equal(flipped[y + h:], plain[y + h:])
    assert np.array_equal(flipped[y:y + h, x:x + w], mirror(plain[y:y + h, x:x + w], fx, fy))
    # hands through an effect: flipped once, never twice
    r0 = rig(ctx, effects=("warp.1",))
    plain = run(ctx, r0, wviews(ctx, r0, Thru()))[0]
    r = rig(ctx, effects=("warp.1",))
    flipped = run(ctx, r, wviews(ctx, r, Thru(flip_x=fx, flip_y=fy)))[0]
    assert r.stats["chain_runs"] == 1
    assert np.array_equal(flipped, mirror(plain, fx, fy))


@pytest.mark.slow
def test_a_screen_lay_is_premultiplied_screen(ctx):
    """`src + dst·(1 − src)` per colour channel; alpha as over on a see-through
    ground, left as it is on an opaque one. Black adds nothing; white stays
    white; nothing passes 255."""
    under = [(100, 150, 200, 255), (100, 150, 200, 255), (255, 255, 255, 255), (60, 0, 0, 128)]
    over = [(0, 0, 0, 0), (128, 64, 255, 255), (255, 255, 255, 255), (100, 100, 100, 128)]
    for opaque in (False, True):
        got = lay(ctx, "screen", under, over, opaque)
        u, o = np.array(under, float) / 255, np.array(over, float) / 255
        rgb = o[:, :3] + u[:, :3] * (1 - o[:, :3])
        a = u[:, 3] if opaque else o[:, 3] + u[:, 3] * (1 - o[:, 3])
        want = np.concatenate([rgb, a[:, None]], -1) * 255
        assert np.abs(got - want).max() <= 1.5, opaque
    added = lay(ctx, "add", under, over, True)
    assert added[1, 2] == 255 and lay(ctx, "screen", under, over, True)[1, 2] == 255
    assert lay(ctx, "screen", under, over, True)[1, 0] < added[1, 0]


@pytest.mark.slow
def test_an_opaque_grounds_alpha_is_untouched_in_every_state(ctx):
    S = O.Switches
    for effects in ((), ("warp.1",), ("warp.1", "kaleido.1")):
        r = rig(ctx, effects=effects, alpha=0.6, dim=0.7)
        for img in run(ctx, r, wviews(ctx, r, *EIGHT, S(dim=0.2), sizes={4: (300, 300)})):
            assert img[..., 3].min() == 255


@pytest.mark.slow
def test_dim_fades_a_see_through_ground(ctx):
    """Overlay mode: the frame is premultiplied, so colour and alpha both
    scale — the render fades off the desktop instead of leaving a dark
    ground over it."""
    for bg in (0.0, 0.6):
        base = dim_frames(ctx, dim_renderer(ctx, bg_alpha=bg), 1.0)
        half = dim_frames(ctx, dim_renderer(ctx, bg_alpha=bg), 0.5)
        assert base[..., 3].max() == 255 and base[..., 3].min() < 255  # see-through in places
        assert base[0, 0, 3] == round(bg * 255)                       # the ground, as asked
        assert np.abs(half - base * 0.5).max() <= 1                   # all four channels
        gone = dim_frames(ctx, dim_renderer(ctx, bg_alpha=bg), 0.0)
        assert gone.max() == 0                                        # nothing left over it


@pytest.mark.slow
def test_dim_is_after_the_effects_and_the_ghost_hands(ctx):
    """Hands on over an effect: the effect's pixels and the hands' pixels
    are both there at full, and both come out at the factor — the dim is
    not under either."""
    assert (W, H) == (DW, DH)
    hands = hand_mask(ctx, tracker(), solid=True)
    assert hands.sum() > 500
    plain = dim_frames(ctx, dim_renderer(ctx, effect=False), 1.0)
    base = dim_frames(ctx, dim_renderer(ctx), 1.0)
    bare = dim_frames(ctx, dim_renderer(ctx, hands=False), 1.0)
    assert np.abs(base[~hands] - plain[~hands]).sum() > 1000          # the effect ran
    assert np.abs(base[hands] - bare[hands]).sum() > 1000             # the hands are drawn
    assert base[hands][:, :3].mean() > 60
    dimmed = dim_frames(ctx, dim_renderer(ctx), 0.4)
    for where in (hands, ~hands):
        assert np.abs(dimmed[where][:, :3] - base[where][:, :3] * 0.4).max() <= 1
    assert dimmed[hands][:, :3].mean() == pytest.approx(0.4 * base[hands][:, :3].mean(), abs=1)


@pytest.mark.slow
@pytest.mark.parametrize("dim", [-0.5, 0.0, 0.15, 0.5, 1.0])
def test_dim_scales_the_colour_from_black_to_the_frame_and_keeps_an_opaque_alpha(ctx, dim):
    """The colour is the frame times the factor clamped to 0..1, within a step;
    alpha stays opaque; at 1 the frame is byte-identical to a renderer whose
    dim is never set, no dim program is built, and a dim leaves the GL state
    as it found it."""
    base = dim_frames(ctx, dim_renderer(ctx), 1.0)
    r = dim_renderer(ctx)
    got = dim_frames(ctx, r, dim)
    assert base[..., :3].max() > 100
    factor = min(max(dim, 0.0), 1.0)
    if factor == 0.0:
        assert got[..., :3].max() == 0
    else:
        assert np.abs(got[..., :3] - base[..., :3] * factor).max() <= 1     # within a step
    assert got[..., 3].min() == 255                                        # opaque everywhere
    if dim == 1.0:
        plain = dim_renderer(ctx)
        want = dim_frames(ctx, plain, None)
        assert want[..., :3].max() > 100 and r.stats["fx_on"]
        assert np.array_equal(got, want)
        assert r._dim_prog is None and r.dim_error == ""
        # after dimmed frames, full again is what the renderer that never
        # dimmed draws next
        later = dim_frames(ctx, plain, None, t0=3.0)
        again = dim_frames(ctx, plain, None, t0=4.0)
        assert not np.array_equal(dim_frames(ctx, r, 0.3, t0=3.0), later)
        assert r._dim_prog is not None
        assert np.array_equal(dim_frames(ctx, r, 1.0, t0=4.0), again)
        assert plain._dim_prog is None


@pytest.mark.slow
def test_each_output_dims_by_master_times_its_own(ctx):
    S = O.Switches
    base = run(ctx, rig(ctx), views(ctx, S()))[0]
    a, b, c = run(ctx, rig(ctx, dim=0.5), views(ctx, S(), S(dim=0.5), S(dim=0.0)))
    assert base[..., :3].max() > 100
    assert np.abs(a[..., :3] - base[..., :3] * 0.5).max() <= 1
    assert np.abs(b[..., :3] - base[..., :3] * 0.25).max() <= 1
    assert c[..., :3].max() == 0
    for img in (a, b, c):
        assert img[..., 3].min() == 255                        # an opaque ground stays opaque
    # the master at 1, an output's own dim alone
    a, b = run(ctx, rig(ctx), views(ctx, S(), S(dim=0.3)))
    assert np.array_equal(a, base)
    assert np.abs(b[..., :3] - base[..., :3] * 0.3).max() <= 1
