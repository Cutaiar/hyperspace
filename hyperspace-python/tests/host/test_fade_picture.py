"""What the outputs draw through a fade: the off-air deck's draw and mix, the panel's backdrop and the warm draw."""

from __future__ import annotations

from types import SimpleNamespace
from types import SimpleNamespace as NS

import numpy as np
import pytest
from support.app_boundary import _Ctx, _Pres, _Renderer, _rig_root, _rig_slots, _SwapGlfw

from hyperspace import app
from hyperspace.deck import REST_FRAMES, between_ends, draw_size, hand_over
from hyperspace.outputs import Preview, Switches, View

from ._7 import (
    _draw,
    _fade,
    _fading,
    _land,
    _read,
    _renderer,
    _solid,
    _target,
    _Tgt,
    _warming,
)


@pytest.mark.slow
def test_k_is_the_off_air_share_and_an_end_is_within_two_steps():
    f = _fading()
    f.mix.xfade = 0.25
    assert f.fade.k == 0.25
    f.pointer.deck = f.b
    assert f.fade.k == 0.75 and f.fade.on_air is f.b and f.fade.off_air is f.a
    f.mix.xfade = 1.0
    assert f.fade.k == 0.0
    # within 2/127 of an end counts as that end: nothing mixed, nothing barred
    f.mix.xfade = 1.0 - 1 / 127
    assert f.fade.k == 0.0 and not between_ends(f.mix.xfade)
    f.pointer.deck = f.a
    f.mix.xfade = 1 / 127
    assert f.fade.k == 0.0 and not between_ends(f.mix.xfade)
    f.mix.xfade = 3 / 127
    assert f.fade.k == pytest.approx(3 / 127) and between_ends(f.mix.xfade)


def test_at_the_on_air_end_the_off_air_deck_draws_nothing(monkeypatch):
    log: list[str] = []
    fade = _fade(log)
    _draw(monkeypatch, fade, log)
    assert "draw b" not in log and fade.off_air.renderer.calls == [] and fade.targets == []
    views = fade.on_air.renderer.calls[0]
    assert views[0].mix is None and views[0].mix_k == 0.0
    assert not fade.drew


def test_above_the_end_the_off_air_deck_draws_first_at_each_outputs_size(monkeypatch):
    assert draw_size((3840, 2160), (1920, 1080), True) == (3840, 2160)
    assert draw_size((3840, 2160), (1920, 1080), False) == (1280, 720)
    assert draw_size((3840, 2160), None, False) == (1280, 720)
    assert max(draw_size((5000, 1000), None, False)) == 1280
    assert draw_size((800, 600), None, False) == (800, 600)

    main = SimpleNamespace(cloud_source=None, poi_source=None, bands=(0.5,), bg_alpha=0.5,
                           max_frame=(1920, 1080), dim=0.3,
                           ghost=SimpleNamespace(source=None))
    r = SimpleNamespace(ghost=SimpleNamespace(source="hands"), wiring="its own", media="its own",
                        cloud_source="clouds", poi_source="poi")
    hand_over(main, r)
    assert r.max_frame == (1920, 1080) and r.dim == 1.0 and r.bg_alpha == 0.5
    assert r.bands == (0.5,)
    assert (r.cloud_source, r.poi_source, r.ghost.source) == ("clouds", "poi", "hands")
    assert r.wiring == "its own" and r.media == "its own"

    log: list[str] = []
    fade = _fade(log, 0.25)
    _draw(monkeypatch, fade, log)
    assert log.index("draw b") < log.index("draw a")
    assert log.index("bind frame", log.index("draw b")) < log.index("draw a")   # rebound
    view = fade.off_air.renderer.calls[0][0]
    # at the output's size, through its switches, at full dim: the dim is the on-air deck's
    assert view.size == (1600, 1000) and view.switches.flip_x and view.switches.dim == 1.0
    onair = fade.on_air.renderer.calls[0][0]
    assert onair.switches.dim == 0.4
    assert onair.mix is fade.targets[0].tex and onair.mix_k == 0.25
    assert fade.drew


def test_a_raise_in_the_off_air_draw_costs_the_on_air_picture_nothing(monkeypatch):
    log: list[str] = []
    fade = _fade(log, 0.5, boom=True)
    _draw(monkeypatch, fade, log)
    assert "draw a" in log
    view = fade.on_air.renderer.calls[0][0]
    assert view.mix is None
    assert "deck 2 is broken" in fade.error and not fade.drew


def test_back_at_the_end_the_fade_is_forgotten_and_its_targets_go():
    log: list[str] = []
    fade = _fade(log, 0.5)
    fade.draw([View(Switches(), (8, 8), target="t")], 8, 8, 1.0)
    fade.error = "stale"
    assert fade.drew and len(fade.targets) == 1
    tgt = fade.targets[0]
    fade.begin_frame()
    assert fade.drew and fade.resting == 0       # still up
    fade.mix.xfade = 0.0
    fade.begin_frame()
    assert not fade.drew and fade.error == ""
    assert fade.targets == [tgt]                 # a fader back up at once finds them
    for _ in range(REST_FRAMES):
        fade.begin_frame()
    assert fade.targets == [] and tgt.released == 1
    assert fade.off_air.renderer.released == 1   # once
    assert fade.resting == REST_FRAMES


@pytest.mark.slow
def test_the_mix_is_linear_ends_on_the_other_decks_bytes_and_comes_before_the_dim(ctx):
    from hyperspace.outputs import Handoff, Presenter

    r, size = _renderer(ctx), (8, 8)
    src = np.random.default_rng(1).integers(0, 256, (size[1], size[0], 4), dtype=np.uint8)
    src[..., 3] = 255
    tex = ctx.texture(size, 4, src.tobytes())
    _, fbo = _target(ctx, size, (200, 10, 90, 255))
    assert r.mix_pass(fbo, (0, 0, *size), tex, 1.0)
    assert (_read(fbo, size) == src).all()
    _, fbo = _target(ctx, size, (200, 200, 200, 255))
    w = _solid(ctx, size, (100, 100, 100, 255))
    assert r.mix_pass(fbo, (0, 0, *size), w, 0.25)
    assert abs(int(_read(fbo, size)[0, 0, 0]) - 175) <= 1

    # see-through ground: colour and alpha mix, the leaving deck gone at 1
    small = (4, 4)
    clear = _solid(ctx, small, (0, 0, 0, 0))
    _, fbo = _target(ctx, small, (200, 200, 200, 255))
    assert r.mix_pass(fbo, (0, 0, *small), clear, 1.0, opaque=False)
    assert (_read(fbo, small) == 0).all()

    # the mix comes before the dim: a fade under a half-dim fades under a half-dim
    white = _solid(ctx, size, (255, 255, 255, 255))
    pic = _solid(ctx, size, (0, 0, 0, 255))
    _, fbo = _target(ctx, size, (0, 0, 0, 255))
    v = View(Switches(dim=0.5), size, target=fbo, viewport=(0, 0, *size), mix=white, mix_k=1.0)
    r._compose(v, "k", False, {"k": pic}, set(), size)
    assert abs(int(_read(fbo, size)[0, 0, 0]) - 128) <= 1

    # a presenter mixes as the pass does: the same bytes at 1, half at 0.5, and before the dim
    pres = Presenter(ctx)
    black = _solid(ctx, size, (0, 0, 0, 255))
    _, fbo = _target(ctx, size, (0, 0, 0, 255))
    ho = Handoff(black, size, (0, 0, *size), mix=white, mix_k=1.0)
    pres.present(ho, size, target=fbo)
    assert (_read(fbo, size)[..., :3] == 255).all()
    pres.present(Handoff(black, size, (0, 0, *size), mix=white, mix_k=0.5), size, target=fbo)
    assert (np.abs(_read(fbo, size)[..., :3].astype(int) - 127.5) <= 1).all()
    pres.present(Handoff(black, size, (0, 0, *size), mix=white, mix_k=1.0, factor=0.5), size,
                 target=fbo)
    assert abs(int(_read(fbo, size)[0, 0, 0]) - 128) <= 1


@pytest.mark.slow
def test_a_mix_that_cannot_run_leaves_the_picture_and_says_so(ctx):
    """A bad texture is refused before anything is multiplied; a raise in the add is
    said, never raised; a dim that will not build is named; a reload builds the
    program again and clears the word."""
    r, size = _renderer(ctx), (8, 8)
    white = _solid(ctx, size, (255, 255, 255, 255))
    _, fbo = _target(ctx, size, (200, 200, 200, 255))
    vp = (0, 0, *size)

    def boom(*_a, **_k):
        raise RuntimeError("boom")

    assert not r.mix_pass(fbo, vp, SimpleNamespace(size=size, use=boom), 0.5)
    assert "boom" in r.mix_error
    assert (_read(fbo, size)[..., :3] == 200).all()      # the on-air picture as it was
    assert r.mix_pass(fbo, vp, white, 0.0) and r.mix_error == ""   # and it recovers
    vao, r._mix_vao = r._mix_vao, SimpleNamespace(render=boom)
    assert not r.mix_pass(fbo, vp, white, 0.5)
    assert "boom" in r.mix_error
    r._mix_vao = vao
    r._dim_prog, r.dim_error = None, "dim: refused"
    assert not r.mix_pass(fbo, vp, white, 0.5)
    assert "dim: refused" in r.mix_error
    r.on_reload()
    assert r._mix_prog is None and r.mix_error == "" and r.dim_error == ""
    assert r.mix_pass(fbo, vp, white, 1.0)
    assert (_read(fbo, size)[..., :3] == 255).all()


# ------------------------------------------------------- the panel's backdrop and the warm draw

def _draws(monkeypatch, log, size=None):
    g = _SwapGlfw(log, {"w1": size} if size else None or {})
    monkeypatch.setattr(app, "glfw", g)
    return _Ctx(log), _rig_slots("x"), _rig_root(log, (), g)


class _Tap:
    tex = "tap-tex"

    def fit(self, size):
        return "fbo"


def _fade_stub(log, off):
    return NS(off_air=off, k=0.0, warm_deck=None, begin_frame=lambda: None,
              warm=lambda *a: False, draw=lambda *a: False,
              preview=lambda pv, *a: (log.append("preview"), pv.publish("deck-tex", 0.0), True)[-1])


def test_off_air_the_panel_shows_the_off_air_deck_with_the_on_air_inset(monkeypatch):
    """Every output from the on-air renderer, output 1 riding the inset (`monitor`),
    the page's backdrop the deck off air's own picture, one flush."""
    log: list[str] = []
    ctx, slots, root = _draws(monkeypatch, log, (1600, 1000))
    calls = []
    main = NS(bg_alpha=1.0, max_frame=None,
              draw_outputs=lambda s, w, h, dpr, views, t_now=None: calls.append(views))
    off = object()
    preview, monitor = Preview(), Preview()
    preview.tap, monitor.tap = _Tap(), object()
    preview.want()
    monitor.want()
    app._draw_render(main, ctx, object(), slots, root, flush=lambda: log.append("flush"),
                     preview=preview, monitor=monitor, fade=_fade_stub(log, off), panel_deck=off)
    assert len(calls) == 1 and calls[0][0].publish == [monitor]
    assert calls[0][0].tap is monitor.tap
    assert "preview" in log and preview.tex == "deck-tex"
    assert not preview.wanted and not monitor.wanted and log.count("flush") == 1


def test_on_the_on_air_deck_the_backdrop_is_output_1_and_no_inset(monkeypatch):
    log: list[str] = []
    ctx, slots, root = _draws(monkeypatch, log)
    calls = []
    on, off = object(), object()
    main = NS(bg_alpha=1.0, draw_outputs=lambda s, w, h, dpr, views, t_now=None: calls.append(views))
    preview, monitor = Preview(), Preview()
    preview.tap = object()
    preview.want()
    monitor.want()
    app._draw_render(main, ctx, object(), slots, root, flush=lambda: None, preview=preview,
                     monitor=monitor, fade=_fade_stub(log, off), panel_deck=on)
    assert calls[0][0].publish == [preview] and monitor.wanted


def test_with_the_page_closed_the_off_air_deck_draws_nothing(monkeypatch):
    log: list[str] = []
    ctx, slots, root = _draws(monkeypatch, log)
    off = object()
    main = NS(bg_alpha=1.0, draw_outputs=lambda *a, **k: log.append("draw"))
    app._draw_render(main, ctx, object(), slots, root, flush=lambda: log.append("flush"),
                     preview=Preview(), monitor=Preview(), fade=_fade_stub(log, off), panel_deck=off)
    assert log.count("draw") == 1 and "preview" not in log and "flush" not in log


def test_the_graph_preview_rides_on_output_1_only_when_asked():
    """The GRAPH page's backdrop, an `outputs.Preview` the page `want`ed, joins output
    1's view as a publisher, through its own tap (output 1 publishes nothing),
    flushed for the control window; not asked for, output 1's view is as ever."""
    log: list[str] = []
    g = _SwapGlfw(log, {"w1": (800, 500)})
    app_glfw, app.glfw = app.glfw, g
    pv = Preview()
    pv.tap = object()
    try:
        r = _Renderer(log)
        slots = _rig_slots("x", presenter=lambda sl: _Pres(log, sl.name))
        root = _rig_root(log, slots, g)
        app._draw_render(r, _Ctx(log), object(), slots, root,
                         flush=lambda: log.append("flush"), preview=pv)
        pv.want()
        app._draw_render(r, _Ctx(log), object(), slots, root,
                         flush=lambda: log.append("flush"), preview=pv)
    finally:
        app.glfw = app_glfw
    (quiet,), (asked,) = r.calls
    assert not quiet.publish and quiet.tap is None
    assert asked.publish == [pv] and asked.tap is pv.tap
    assert not pv.wanted


def test_a_picture_wired_into_the_canvas_is_the_backdrop_and_output_1_is_not_copied(
        monkeypatch):
    """With a wire into `canvas.image` the page's backdrop is the renderer's own
    canvas picture: output 1's view gets no publisher and no tap for it, and
    the renderer is asked only on a frame the page wanted it."""
    log: list[str] = []
    ctx, slots, root = _draws(monkeypatch, log)
    calls, asked = [], []

    def draw(s, w, h, dpr, views, t_now=None):
        calls.append(views)
        asked.append(main.canvas_wanted)
        main.canvas_tex = "canvas-tex" if main.canvas_wanted else None

    main = NS(bg_alpha=1.0, draw_outputs=draw, canvas_wired=lambda: True)
    preview = Preview()
    preview.tap = object()
    app._draw_render(main, ctx, object(), slots, root, flush=lambda: log.append("flush"),
                     preview=preview)
    preview.want()
    app._draw_render(main, ctx, object(), slots, root, flush=lambda: log.append("flush"),
                     preview=preview)
    assert asked == [False, True]
    assert all(not views[0].publish and views[0].tap is None for views in calls)
    assert preview.tex == "canvas-tex" and preview.own and log.count("flush") == 1
    # the page's Output 1 node then asks the other preview for output 1 itself
    monitor = Preview()
    monitor.tap = object()
    monitor.want()
    app._draw_render(main, ctx, object(), slots, root, flush=lambda: None,
                     preview=preview, monitor=monitor)
    assert calls[-1][0].publish == [monitor] and calls[-1][0].tap is monitor.tap
    # unwired again, the backdrop is output 1's and the other preview is left alone
    main.canvas_wired = lambda: False
    preview.want()
    monitor.want()
    app._draw_render(main, ctx, object(), slots, root, flush=lambda: None,
                     preview=preview, monitor=monitor)
    assert calls[-1][0].publish == [preview] and not preview.own and monitor.wanted


def test_a_new_graph_off_air_is_warm_drawn_once_and_a_save_is_not():
    f = _warming()
    f.fade.ask_warm(f.b)
    assert f.fade.warm_deck is None               # told, nothing new
    _land(f.b)
    f.fade.ask_warm(f.b)
    assert f.fade.warm_deck is f.b
    assert f.fade.warm(8, 8, 1.0, Switches())
    f.log.clear()
    f.fade.ask_warm(f.b)                          # the save
    assert f.fade.warm_deck is None
    assert not f.fade.warm(8, 8, 1.0, Switches()) and f.log == []

    # none is drawn during a fade or for a deck gone on air
    f = _warming()
    f.mix.xfade = 0.2
    _land(f.b)
    f.fade.ask_warm(f.b)
    assert not f.fade.warm(8, 8, 1.0, Switches())  # drawn by the fade anyway, and forgotten
    assert f.fade.warm_deck is None
    f.mix.xfade = 1.0
    f.pointer.deck = f.b
    assert not f.fade.warm(8, 8, 1.0, Switches()) and f.log == []
    f = _warming()
    _land(f.b)
    f.fade.ask_warm(f.b)
    f.mix.xfade = 1.0                              # a cut before the frame
    f.pointer.deck = f.b
    assert not f.fade.warm(8, 8, 1.0, Switches()) and f.log == []  # deck 1's trails stand


def test_a_failed_warm_draw_is_said_until_a_good_one():
    f = _warming()
    said = []
    f.fade.said = said.append

    def boom(*a):
        raise RuntimeError("no compile")

    f.b.renderer.draw_outputs = boom
    _land(f.b)
    f.fade.ask_warm(f.b)
    assert not f.fade.warm(8, 8, 1.0, Switches())
    assert "no compile" in said[0]
    f.fade.lend = lambda: None
    for _ in range(5):
        f.fade.begin_frame()
    assert "no compile" in f.fade.warm_error
    f.b.renderer.draw_outputs = lambda *a: None
    _land(f.b)
    f.fade.ask_warm(f.b)
    assert f.fade.warm(8, 8, 1.0, Switches()) and f.fade.warm_error == ""


def test_the_backdrop_takes_a_fades_texture_only_when_it_drew():
    f = _warming()
    f.fade.begin_frame = lambda: None
    pv = SimpleNamespace(tap=None, tex="last", publish=lambda tex, t: setattr(pv, "tex", tex))
    tgt = _Tgt()
    f.fade.targets, f.fade.drew, f.fade.first_ok = [tgt], True, False
    assert not f.fade.preview(pv, 8, 8, 1.0, (8, 8), Switches())   # a frame that failed
    assert pv.tex == "last"
    f.fade.first_ok = True
    assert f.fade.preview(pv, 8, 8, 1.0, (8, 8), Switches())
    assert pv.tex is tgt.tex
    f.fade.close()
    assert pv.tex is None and tgt.released
