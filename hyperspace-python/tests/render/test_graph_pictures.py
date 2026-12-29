"""GRAPH's node pictures cost the frame only what the page asks for.

A node's thumbnail is copied at the end of a frame, only for nodes the page
wants on screen, at `THUMB_HZ` each and spread over the frames by beat;
unwired effects at most `UNWIRED_PER_FRAME` a frame; dropped a second after
they stop being wanted; dimmed, then black, when a node made nothing. The
outputs are the same bytes with any of them wanted, a mask thumbnail shows
its matte, the canvas tap never shows a torn or freed picture, and the
effect picker's previews are made lazily within a per-frame budget on a
chain of their own."""

from __future__ import annotations

import shutil
import threading
from types import SimpleNamespace as NS

import frame_runs
import numpy as np
import pytest
from support.field_wire import _views as _field_views
from support.graph_faces import Still, _faces, _media, _rgba
from support.graph_faces import _px as _face_px
from support.graph_segment import COLOUR, FakeWorker, _s, _sources, _top
from support.graph_segment import SIZE as MASK_SIZE
from support.graph_segment import _draw as _mask_draw
from support.graph_segment import _renderer as _mask_renderer
from support.thumbnails import SIZE, S, _px, _renderer, _views, _wire
from support.unwired_thumbs import UNWIRED
from support.unwired_thumbs import _renderer as _unwired_renderer

from hyperspace import fx, graphview, masks, outputs, render
from hyperspace import graph as G
from hyperspace import previews as pv
from hyperspace.fx import FxState
from hyperspace.graphview import MASK_PIC
from hyperspace.outputs import (
    THUMB_BLACK_S,
    THUMB_DROP_S,
    THUMB_HZ,
    THUMB_LATE_S,
    THUMB_PX,
    PreviewTextures,
    thumb_size,
)
from hyperspace.view import SHAPE, MatteState, ShapeState, SwitchState, ViewState


@pytest.fixture
def every_frame(monkeypatch):
    """Each wish is copied at once: the tests using it are of what a
    thumbnail is, not how often it is made."""
    monkeypatch.setattr(PreviewTextures, "due", lambda self, name, how, now: True)


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def _frame(th: PreviewTextures, made: dict) -> None:
    """One renderer frame's end as `Renderer._thumbnails` runs it: what was
    wanted, `put` from `made` (name -> a picture's size, or absent: nothing)."""
    wanted = th.take()
    th.begin_frame()
    for name, how in wanted.items():
        th.tried(name, how)
        if name in made:
            th.put(name, NS(size=made[name]))
    th.end_frame()


PIC = NS(size=(64, 36))


class Run:
    """A renderer's frames at `fps`, the page wanting the same names in each."""

    def __init__(self, fps: float, names=("a",)):
        self.t, self.fps, self.names = 100.0, fps, names
        self.th = PreviewTextures(None, lambda: self.t)
        self.copies: list[list[str]] = []
        self.shades: list[float] = []

    def frame(self, made=None, want=True, how="picture") -> list[str]:
        """One frame's end; `made(name, copied)` whether the node made a picture."""
        self.t += 1.0 / self.fps
        if want:
            self.th.want(dict.fromkeys(self.names, how))
        due = self.th.take()
        self.th.begin_frame()
        copied: list[str] = []
        for name in sorted(due):
            self.th.tried(name, due[name])
            if made is None or made(name, copied):
                self.th.put(name, PIC)
                copied.append(name)
        self.th.end_frame()
        self.copies.append(copied)
        self.shades += [self.th.shade(n) for n in self.names]
        return copied

    def run(self, seconds: float, **kw) -> Run:
        for _ in range(round(seconds * self.fps)):
            self.frame(**kw)
        return self


def _card_thumb(r, name: str) -> np.ndarray:
    tex = r.thumbs.get(name)
    assert tex is not None
    w, h = tex.size
    return np.frombuffer(tex.read(), np.uint8).reshape(h, w, 4).copy()


def _unwired_thumb(r, name: str) -> np.ndarray:
    tex = r.thumbs.get(name)
    assert tex is not None, name
    w, h = tex.size
    return np.frombuffer(tex.read(), np.uint8).reshape(h, w, 4).astype(int)


MATTE = {"kind": "matte"}
SEG_WANT = {"segment.1": MASK_PIC}
FG_ONLY = [("channel.a", "segment.1.image"), ("segment.1.fg", "output.2.image")]


def _mask_thumb(r, name) -> np.ndarray:
    """`name`'s thumbnail, top row first, as the page draws it (GL's rows
    turned)."""
    tex = r.thumbs.get(name)
    w, h = tex.size
    return np.frombuffer(tex.read(), np.uint8).reshape(h, w, 4)[::-1].astype(int)


def _mask_wanted(ctx, r, s, name_how, n=2, frames=2):
    """Draw `frames` frames with the thumbnails in `name_how` wanted."""
    px = []
    for k in range(frames):
        r.thumbs.want(name_how)
        px = _mask_draw(ctx, r, s, n=n, t=2.0 + k / 60)
    return px


def _halves(px) -> tuple[int, int]:
    """(the top half's mean, the bottom half's) at the middle column."""
    h, w = px.shape[:2]
    return int(px[h // 4, w // 2, 0]), int(px[3 * h // 4, w // 2, 0])


def _is_grey(px) -> bool:
    return bool((px[..., 0] == px[..., 1]).all() and (px[..., 1] == px[..., 2]).all()
                and (px[..., 3] == 255).all())


def _field_wired(*pairs, nodes=("rings", "displace")):
    return {"frame": "wired", "nodes": [{"kind": "effect", "file": n} for n in nodes],
            "wires": [{"from": "shape.1", "to": "scene.geometry"},
                      *({"from": a, "to": b} for a, b in pairs)]}


FIELD_BASIC = _field_wired(("scene", "displace.1.slot.1.image"), ("rings.1.slot.1", "displace.1.slot.1.field"),
                           ("displace.1.slot.1", "output.1.image"), ("rings.1.slot.1", "output.2.image"))
FIELD_ON = {"rings": {"on": True}, "displace": {"on": True, "mix": 1.0, "amount": 0.1}}


def _field_rig(ctx, section, values):
    r = render.Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    spec = G.read_graph(section, effects=set(FxState().specs))
    assert not spec.notes, spec.notes
    r.wiring = spec.wiring()
    for name, v in values.items():
        r.fx.state.values[name if "." in name else f"{name}.1"].update(v)
    return r


def _field_draw(ctx, r, n=2):
    vs = _field_views(ctx, n)
    r.draw_outputs(_faces(), 160, 120, 1.0, vs, t_now=2.0)
    assert ctx.error == "GL_NO_ERROR"
    return [_face_px(v.target) for v in vs]


def _cache(ctx, directory=None, budget=pv.PASSES_PER_FRAME):
    st = FxState(directory) if directory is not None else FxState()
    return pv.EffectPreviews(st, ctx, budget=budget), st


def _cell(cache, name, k=0) -> np.ndarray:
    tex = cache.atlas[name][0]
    a = np.frombuffer(tex.read(), np.uint8).reshape(pv.ATLAS_H, pv.ATLAS_W, 4)
    x, y, w, h = pv.cell_rect(k)
    return a[y:y + h, x:x + w].astype(int)


def _until_done(cache, names, loop=None, frames=400) -> int:
    """`make` once a frame, the page wanting `names`, until a frame makes
    nothing; the frames it took."""
    for k in range(frames):
        cache.want(names, loop=loop)
        if cache.make() == 0:
            return k
    raise AssertionError("never settled")


EVERY = {"shape.1": "scene", "scene": "picture", "kaleido.1.slot.1": "picture",
         "composite.1": "picture", "output.2": "window", "delay.1": "picture",
         "delay.2": "picture", "trail.1.slot.1": "picture", "switch.1": "picture"}


def _spec(name, label, tip="", order=50, family=""):
    return fx.parse(name, f"// @label {label}\n// @order {order}\n"
                    + (f"// @family {family}\n" if family else "")
                    + (f"// @tip {tip}\n" if tip else "")
                    + "vec4 effect(vec2 uv) { return src(uv); }\n")




def _ask_every_node(r):
    r.thumbs.want(EVERY)


def _ask_cards(r):
    r.thumbs.want({"kaleido.1.slot.1": graphview.CARD_PIC, "scene": "picture"})


def _ask_unwired(r):
    r.thumbs.want({"wave.1.slot.1": UNWIRED, "acid.1.slot.1": UNWIRED, "scene": "picture"})


def _ask_wireframe(r):
    r.want_wire(128)


def _after_every_node(plain, wanted):
    assert wanted.thumbs.count == len(EVERY) and plain.thumbs.count == 0
    assert 0 < wanted.thumbs.repainted < len(EVERY)     # some made, some painted again
    assert set(wanted.thumbs.tex) == set(EVERY) and not plain.thumbs.tex


def _after_cards(plain, wanted):
    assert wanted.thumbs.count == 2


def _after_unwired(plain, wanted):
    g = wanted._graph
    assert "wave.1.slot.1" not in g.nodes and "acid.1.slot.1" not in g.nodes          # never built
    assert "wave.1.slot.1" not in wanted.stats["effects"] and "acid.1.slot.1" not in wanted.stats["effects"]
    assert wanted.thumbs.count == 3


def _after_wireframe(plain, wanted):
    assert plain.wire_texture() is None and wanted.wire_texture() is not None
    assert not getattr(wanted, "wire_error", "")


@pytest.mark.slow
@pytest.mark.parametrize(("make", "ask", "after"), [
    pytest.param(_renderer, _ask_every_node, _after_every_node, id="every-node"),
    pytest.param(_renderer, _ask_cards, _after_cards, id="cards"),
    pytest.param(_unwired_renderer, _ask_unwired, _after_unwired, id="unwired"),
    pytest.param(_renderer, _ask_wireframe, _after_wireframe, id="wireframe"),
])
@pytest.mark.usefixtures("every_frame")
def test_the_outputs_are_the_same_bytes_whatever_the_graph_page_asks_for(ctx, make, ask, after):
    """Three frames drawn with the page asking give the same bytes, on both
    outputs, and the same counts, as three without; the show's Test card is
    untouched and the GPU timer took no query for the extra passes."""
    plain, wanted = make(ctx), make(ctx)
    pv_, wv = _views(ctx), _views(ctx)
    card_values = dict(wanted.fx.state.values["testcard.1"])
    for k in range(3):
        t = 2.0 + k / 60
        plain.draw_outputs(S, *SIZE, 1.0, pv_, t_now=t)
        ask(wanted)
        wanted.draw_outputs(S, *SIZE, 1.0, wv, t_now=t)
        assert ctx.error == "GL_NO_ERROR" and not wanted.thumbs.error
        for a, b in zip(pv_, wv, strict=True):
            assert np.array_equal(_px(a.target), _px(b.target)), k
        assert plain.stats["effects"] == wanted.stats["effects"]
        assert plain.stats["chain_runs"] == wanted.stats["chain_runs"]
    assert wanted.fx.state.values["testcard.1"] == card_values
    after(plain, wanted)
    timer = wanted.timer
    if timer is not None and timer.on:
        assert not timer._frame and not getattr(timer, "_active", False)



@pytest.mark.slow
def test_a_failed_frame_makes_no_thumbnail_and_the_next_lights_it(ctx):
    r, views = _unwired_renderer(ctx), _views(ctx)
    t = [10.0]
    r.thumbs.clock = lambda: t[0]
    r.thumbs.want({"scene": "picture"})
    r.draw_outputs(S, *SIZE, 1.0, views, t_now=2.0)
    assert r.thumbs.shade("scene") == 1.0
    t[0] += THUMB_LATE_S + 0.01
    r.thumbs.want({"scene": "picture"})
    r._thumb_frame = None                           # (a frame that failed before its graph)
    r._thumbnails()
    assert r.thumbs.shade("scene") == PreviewTextures.DIM
    r.thumbs.want({"scene": "picture"})
    r.draw_outputs(S, *SIZE, 1.0, views, t_now=2.1)
    assert r.thumbs.shade("scene") == 1.0


@pytest.mark.slow
@pytest.mark.usefixtures("every_frame")
def test_a_failing_flip_read_costs_one_thumbnail_not_the_frames_end(ctx, monkeypatch):
    """`_thumbnails` never raises: a mask's flag is read inside the per-node
    guard, so the others are copied and `end_frame` still runs."""
    r = _mask_renderer(ctx, _sources(), FG_ONLY, worker=FakeWorker(_top()))
    r.thumbs.clock = Clock()       # a slow frame must not age the wish out (`THUMB_DROP_S`)

    def boom(node, frame):
        raise RuntimeError("no flag")

    monkeypatch.setattr(render, "mask_flip", boom)
    ended: list[int] = []
    real_end = r.thumbs.end_frame
    monkeypatch.setattr(r.thumbs, "end_frame", lambda: (ended.append(1), real_end()))
    _mask_wanted(ctx, r, _s(), {**SEG_WANT, "channel.a": "picture"}, frames=1)
    assert r.thumbs.count == 1 and r.thumbs.get("channel.a") is not None
    assert "no flag" in r.thumbs.error and ended == [1]


@pytest.mark.slow
def test_a_file_that_does_not_compile_shows_the_plain_card_and_says_why(ctx, tmp_path):
    d = tmp_path / "fx"
    shutil.copytree(fx.FX_DIR, d)
    (d / "wave.glsl").write_text((d / "wave.glsl").read_text().replace(
        "vec4 effect(vec2 uv) {", "vec4 effect(vec2 uv) {\n    nonsense;", 1))
    cache, _ = _cache(ctx, d, budget=1000)
    _until_done(cache, ["wave", "testcard"])
    assert cache.failed("wave") and not cache.failed("testcard")
    assert np.abs(_cell(cache, "wave") - _cell(cache, "testcard")).mean() < 1



@pytest.mark.slow
@pytest.mark.usefixtures("every_frame")
def test_a_small_fields_thumbnail_fills_its_grey(ctx):
    """Rings at Scale 1/16 count to about 0.06 at the corners: shown as it
    is, a thumbnail of it would be mid-grey everywhere. The thumbnail scales
    the field to its own range, so its corners are white again, once the
    measure has been read (`FIELD_RANGE_LAG` frames after it is made)."""
    on = {**FIELD_ON, "rings": {"on": True, "scale": 0.0625}}
    r = _field_rig(ctx, FIELD_BASIC, on)
    _field_draw(ctx, r)
    for _ in range(render.FIELD_RANGE_LAG + 2):
        r.thumbs.want({"rings.1.slot.1": "picture"})
        _field_draw(ctx, r)
    tex = r.thumbs.get("rings.1.slot.1")
    assert tex is not None
    w, h = tex.size
    px = np.frombuffer(tex.read(), np.uint8).reshape(h, w, 4)
    assert abs(int(px[h // 2, w // 2, 0]) - 128) <= 6 and int(px[1, 1, 0]) > 230



@pytest.mark.slow
@pytest.mark.usefixtures("every_frame")
def test_a_mattes_thumbnail_is_what_its_promotion_shows_the_right_way_up(ctx):
    half = _rgba(*MASK_SIZE, (0, 0, 0))
    half[: MASK_SIZE[1] // 2, :, :3] = 255                     # (a media frame's rows: top first)
    pairs = [("channel.a", "matte.1.image"), ("matte.1", "output.2.image")]
    r = _mask_renderer(ctx, _media(a=Still(half)), pairs, nodes=(MATTE,))
    s = _s()
    s.nodes["matte.1"] = MatteState()
    out = _mask_wanted(ctx, r, s, {"matte.1": MASK_PIC})
    px = _mask_thumb(r, "matte.1")
    assert _is_grey(px)
    assert _halves(px) == _halves(out[1]) == (255, 0)


@pytest.mark.parametrize("start", [0.0, 0.037, 0.0385])
def test_a_copy_that_ends_past_a_beat_does_not_use_it_up(start):
    """A copy is made some ms after it is taken. Timed by its end, one taken
    just before a beat and done just after it used that beat up too: at 25 fps
    every other frame skipped."""
    r = Run(25.0)
    r.t += start
    for _ in range(50):
        if r.frame(made=lambda name, copied: setattr(r, "t", r.t + 0.004) or True):
            r.t -= 0.004                    # (the frame is 40 ms, its work in it)
    assert sum(map(len, r.copies)) == 50


@pytest.mark.slow
@pytest.mark.usefixtures("every_frame")
def test_a_mask_nothing_pulled_is_not_made_for_its_thumbnail(ctx):
    half = _rgba(*MASK_SIZE, COLOUR)
    pairs = [("channel.a", "matte.1.image"), ("matte.1", "switch.1.in2"),
             ("channel.c", "switch.1.in1"), ("switch.1", "output.2.image")]
    r = _mask_renderer(ctx, _media(a=Still(half), c=Still(half)), pairs,
                  nodes=(MATTE, {"kind": "switch"}))
    s = _s()
    s.nodes["switch.1"] = SwitchState(1)
    _mask_wanted(ctx, r, s, {"matte.1": MASK_PIC})
    assert r.thumbs.count == 0 and r.thumbs.get("matte.1") is None
    assert not any("matte.1#mask" in str(k) for k in r._frames)
    s.nodes["switch.1"] = SwitchState(2)
    _mask_wanted(ctx, r, s, {"matte.1": MASK_PIC})
    assert r.thumbs.count == 1 and r.thumbs.shade("matte.1") == 1.0


@pytest.mark.parametrize("fps", [27, 33, 48, 60, 120])
@pytest.mark.parametrize("names", [("cut.1", "mask"), ("mask", "cut.1")])
def test_a_mask_only_anothers_repaint_makes_is_never_dimmed(fps, names):
    """A matte the frame itself did not ask for is made when the cut's
    thumbnail paints the cut (masks are tried last): it is copied on the
    cut's beats, whatever its own."""
    r = Run(fps, names).run(4.0, made=lambda n, copied: n == "cut.1" or "cut.1" in copied)
    assert set(r.shades) == {1.0}
    assert sum("mask" in c for c in r.copies) > 4 * THUMB_HZ / 2 - 2



@pytest.mark.slow
@pytest.mark.parametrize("order", [("matte.1", "cut.1"), ("cut.1", "matte.1")])
@pytest.mark.usefixtures("every_frame")
def test_a_mask_thumbnail_shows_the_matte_whatever_the_order(ctx, monkeypatch, order):
    """A cut's thumbnail paints the cut, which asks its matte: the matte's
    thumbnail, wanted first or last, is the matte the frame made, and the
    matte is made once though two cuts and an output read it."""
    made: list[int] = []
    real = masks.MaskPasses.matte

    def counting(self, *a, **kw):
        made.append(1)
        return real(self, *a, **kw)

    monkeypatch.setattr(masks.MaskPasses, "matte", counting)
    half = _rgba(*MASK_SIZE, (0, 0, 0))
    half[: MASK_SIZE[1] // 2, :, :3] = 255
    pairs = [("scene", "cut.2.image"), ("channel.a", "matte.1.image"),
             ("matte.1", "cut.2.mask"), ("cut.2", "output.2.image"),
             ("channel.a", "cut.1.image"), ("matte.1", "cut.1.mask"), ("cut.1", "output.3.image"),
             ("matte.1", "output.4.image")]
    r = _mask_renderer(ctx, _media(a=Still(half)), pairs,
                       nodes=(MATTE, {"kind": "cut"}, {"kind": "cut", "instance": 2}))
    s = _s()
    s.nodes["matte.1"] = MatteState()
    wants = {"matte.1": MASK_PIC, "cut.1": "picture"}
    out = _mask_wanted(ctx, r, s, {name: wants[name] for name in order}, n=4, frames=1)
    assert r.thumbs.count == 2 and r.thumbs.get("cut.1") is not None
    assert len(made) == 1
    px = _mask_thumb(r, "matte.1")
    assert _is_grey(px)
    assert _halves(px) == _halves(out[3]) == (255, 0)



@pytest.mark.slow
@pytest.mark.usefixtures("every_frame")
def test_a_node_behind_an_unpicked_switch_input_is_not_made(ctx):
    """A composite only the switch's unpicked input reads made
    nothing this frame — its thumbnail is not copied, its
    channel is not read for it, and it dims, then goes black a second
    later; picked again, it is copied again."""
    m = _media(a=Still(_rgba(16, 9, (255, 0, 0))), b=Still(_rgba(16, 9, (0, 0, 255))))
    r = render.Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    r.media = m
    spec = G.read_graph(frame_runs.over(
        frame_runs.section(), ("channel.a", "composite.1.under"), ("scene", "composite.1.over"),
        ("composite.1", "switch.1.in2"), ("channel.b", "switch.1.in1"),
        ("switch.1", "output.1.image"), nodes=[{"kind": "composite"}, {"kind": "switch"}]))
    assert not spec.notes, spec.notes
    r.wiring = spec.wiring()

    clock = Clock()
    r.thumbs.clock = clock
    views = _views(ctx)[:1]
    s = ViewState(nodes={SHAPE: ShapeState(lines=False, points=False, faces=False)})
    s.nodes["switch.1"] = SwitchState(2)                    # picked: made, copied
    r.thumbs.want({"composite.1": "picture"})
    r.draw_outputs(s, *SIZE, 1.0, views, t_now=2.0)
    assert r.thumbs.count == 1 and r.thumbs.shade("composite.1") == 1.0
    s.nodes["switch.1"] = SwitchState(1)                    # unpicked: nothing made for it
    for k in range(2):
        clock.t += THUMB_LATE_S + 0.01
        r.thumbs.want({"composite.1": "picture"})
        r.draw_outputs(s, *SIZE, 1.0, views, t_now=2.1 + k / 60)
        assert r.thumbs.count == 0, k
        assert {key for key in r._media_now if key[0] == "raw"} == {("raw", "b")}
        assert "composite.1" not in r.stats.get("effects", [])
    assert r.thumbs.shade("composite.1") == PreviewTextures.DIM
    clock.t += THUMB_BLACK_S
    r.thumbs.want({"composite.1": "picture"})
    r.draw_outputs(s, *SIZE, 1.0, views, t_now=2.2)
    assert r.thumbs.count == 0 and r.thumbs.shade("composite.1") == 0.0
    s.nodes["switch.1"] = SwitchState(2)
    r.thumbs.want({"composite.1": "picture"})
    r.draw_outputs(s, *SIZE, 1.0, views, t_now=2.3)
    assert r.thumbs.count == 1 and r.thumbs.shade("composite.1") == 1.0


@pytest.mark.slow
@pytest.mark.usefixtures("every_frame")
def test_a_node_not_built_or_not_drawing_makes_nothing(ctx):
    r, views = _renderer(ctx), _views(ctx)
    r.thumbs.want({"acid.2": "picture", "hands": "layer", "output.1": "window",
                   "channel.a": "picture"})
    r.draw_outputs(S, *SIZE, 1.0, views, t_now=2.0)
    r.thumbs.want({"acid.2": "picture", "hands": "layer", "output.1": "window",
                   "channel.a": "picture"})
    r.draw_outputs(S, *SIZE, 1.0, views, t_now=2.1)
    assert r.thumbs.count == 0 and not r.thumbs.tex and not r.thumbs.error
    assert r.thumbs.shade("acid.2") == 0.0


@pytest.mark.slow
@pytest.mark.usefixtures("every_frame")
def test_a_node_that_is_no_effect_has_no_card(ctx):
    r, views = _renderer(ctx), _views(ctx)
    r.thumbs.want({"scene": graphview.CARD_PIC, "composite.1": graphview.CARD_PIC})
    r.draw_outputs(S, *SIZE, 1.0, views, t_now=2.0)
    assert r.thumbs.count == 0 and not r.thumbs.error


@pytest.mark.usefixtures("every_frame")
def test_a_node_that_made_nothing_is_dimmed_then_black_after_a_second():
    clock = Clock()
    th = PreviewTextures(None, clock)
    th.want({"acid": "picture"})
    _frame(th, {"acid": (64, 64)})
    assert th.shade("acid") == 1.0
    th.want({"acid": "picture"})
    clock.t += THUMB_LATE_S + 0.01
    _frame(th, {})                                   # wanted, made nothing
    assert th.count == 0 and th.kept == 1
    assert th.shade("acid") == PreviewTextures.DIM   # a flag the page reads, not a copy
    clock.t += THUMB_BLACK_S
    th.want({"acid": "picture"})
    _frame(th, {})
    assert th.shade("acid") == 0.0
    th.want({"acid": "picture"})                     # it makes one again: lit again
    _frame(th, {"acid": (64, 64)})
    assert th.shade("acid") == 1.0


@pytest.mark.slow
@pytest.mark.usefixtures("every_frame")
def test_a_picture_after_a_mask_is_still_in_colour(ctx):
    """The pass's two switches are uniforms of one program: a mask's copy
    leaves nothing set for the next node's."""
    pairs = [("channel.a", "segment.1.image"), ("segment.1.fg", "output.2.image")]
    r = _mask_renderer(ctx, _sources(), pairs, worker=FakeWorker(_top()))
    _mask_wanted(ctx, r, _s(), {**SEG_WANT, "channel.a": "picture"})
    px = _mask_thumb(r, "channel.a")
    assert tuple(px[px.shape[0] // 2, px.shape[1] // 2][:3]) == COLOUR



@pytest.mark.slow
@pytest.mark.usefixtures("every_frame")
def test_a_thumbnail_is_the_pictures_aspect_and_shows_it(ctx):
    assert THUMB_PX == 192
    assert thumb_size((1920, 1080)) == (192, 108)
    assert thumb_size((600, 800)) == (144, 192)
    assert thumb_size((1920, 1)) == (192, 1)
    assert thumb_size((96, 64)) == (96, 64)          # never above the picture
    r, views = _renderer(ctx), _views(ctx)
    r.draw_outputs(S, *SIZE, 1.0, views, t_now=2.0)
    r.thumbs.want(EVERY)
    r.draw_outputs(S, *SIZE, 1.0, views, t_now=2.1)
    tex = r.thumbs.get("composite.1")
    assert tex is not None and tuple(tex.size) == thumb_size(SIZE)
    assert r.thumbs.size_of("composite.1") == SIZE
    # output 2's thumbnail is what output 2 shows, made small
    out = np.frombuffer(views[1].target.color_attachments[0].read(), np.uint8).reshape(
        SIZE[1], SIZE[0], 4)[..., :3].astype(float)
    th = np.frombuffer(r.thumbs.get("output.2").read(), np.uint8).reshape(
        SIZE[1], SIZE[0], 4)
    assert (th[..., 3] == 255).all()            # opaque: the picture over black
    assert abs(th[..., :3].mean() - out.mean()) < 4.0
    assert out.mean() > 1.0                     # (the frame draws something)



def test_a_wish_between_two_beats_is_kept_until_its_beat():
    r = Run(1000.0, ("a",))
    r.frame()
    while not r.frame():
        pass
    assert not r.frame()                            # wanted, its beat just gone …
    waits = 0
    while not r.frame(want=False):                  # … and not again
        waits += 1
        assert waits < 41
    assert r.th.wanted == {}
    for _ in range(100):
        assert not r.frame(want=False)              # copied once, not for ever


@pytest.mark.slow
@pytest.mark.usefixtures("every_frame")
def test_an_input_the_frame_did_not_make_gives_the_card(ctx):
    """`acid → wave` with acid itself unreached: acid made nothing, so wave
    shows the card through it, not black."""
    r = _unwired_renderer(ctx)
    r.wiring = _wire(("shape.1", "scene.geometry"), ("scene", "kaleido.1.slot.1.image"),
                     ("kaleido.1.slot.1", "output.1.image"), ("acid.1.slot.1", "wave.1.slot.1.image"),
                     nodes=({"kind": "effect", "file": "kaleido"},
                            {"kind": "effect", "file": "wave"},
                            {"kind": "effect", "file": "acid"}))
    r.thumbs.want({"wave.1.slot.1": UNWIRED})
    r.draw_outputs(S, *SIZE, 1.0, _views(ctx), t_now=2.0)
    wave = _unwired_thumb(r, "wave.1.slot.1")
    assert wave[..., :3].max() > 200 and (wave[..., 3] == 255).all()



@pytest.mark.slow
@pytest.mark.parametrize("fps", [30, 60, 100, 119.5, 240, "renderer"])
def test_each_node_is_copied_25_times_a_second_and_never_dimmed_between(fps, request):
    assert THUMB_HZ == 25.0
    if fps == "renderer":
        ctx = request.getfixturevalue("ctx")
        r, views = _unwired_renderer(ctx), _views(ctx)
        t = [10.0]
        r.thumbs.clock = lambda: t[0]
        n = 0
        for k in range(60):
            t[0] += 1 / 60
            r.thumbs.want({"scene": "picture", "kaleido.1.slot.1": "picture"})
            r.draw_outputs(S, *SIZE, 1.0, views, t_now=2.0 + k / 60)
            n += r.thumbs.count
            assert r.thumbs.shade("scene") == r.thumbs.shade("kaleido.1.slot.1") == 1.0
        assert 2 * 24 <= n <= 2 * 27
        return
    r = Run(fps, tuple("abcdefg")).run(4.0)
    for n in r.names:
        got = sum(n in c for c in r.copies)
        assert 4 * 25 - 2 <= got <= 4 * 25 + 2, (n, got)
    assert set(r.shades) == {1.0} and r.th.kept == len(r.names)



@pytest.mark.slow
def test_field_thumbnails_measure_their_range_per_frame_not_per_thumbnail(ctx, monkeypatch):
    """`_thumb_gain` measures a field every `FIELD_RANGE_EVERY` frames. Counted per thumbnail, two field nodes measured each other every
    15 frames, seven every four: a stall nearly every frame (field-wave-slow).
    Counted per frame, each field is measured once per `FIELD_RANGE_EVERY`."""
    section = _field_wired(("scene", "displace.1.slot.1.image"), ("rings.1.slot.1", "displace.1.slot.1.field"),
                    ("displace.1.slot.1", "output.1.image"), ("spokes.1.slot.1", "output.2.image"),
                    nodes=("rings", "spokes", "displace"))
    r = _field_rig(ctx, section, {**FIELD_ON, "spokes": {"on": True}})
    # (the frames are counted here, not the thumbnails' own 25 Hz: tests/render/test_graph_pictures.py)
    monkeypatch.setattr(PreviewTextures, "due", lambda self, name, how, now: True)
    calls = []
    real = r.fx.field_range_begin
    monkeypatch.setattr(r.fx, "field_range_begin", lambda tex, buf: calls.append(1) or real(tex, buf))
    frames = render.FIELD_RANGE_EVERY + 1
    for _ in range(frames):
        r.thumbs.want({"rings.1.slot.1": "picture", "spokes.1.slot.1": "picture"})
        _field_draw(ctx, r)
    assert set(r._field_gains) == {"rings.1.slot.1", "spokes.1.slot.1"}
    assert len(calls) == 2 * 2      # each: first seen, then once FIELD_RANGE_EVERY on


@pytest.mark.slow
def test_a_field_thumbnails_range_is_read_frames_after_it_is_measured(ctx, monkeypatch):
    """The measure is copied into a buffer by the GPU and read `FIELD_RANGE_LAG`
    frames later, never in the frame that asked: a read straight after waits
    for the GPU's whole queue. Until it is read the gain is 1."""
    section = _field_wired(("scene", "displace.1.slot.1.image"), ("rings.1.slot.1", "displace.1.slot.1.field"),
                           ("displace.1.slot.1", "output.1.image"), nodes=("rings", "displace"))
    r = _field_rig(ctx, section, FIELD_ON)
    monkeypatch.setattr(PreviewTextures, "due", lambda self, name, how, now: True)
    reads = []
    real = r.fx.field_range_end
    monkeypatch.setattr(r.fx, "field_range_end", lambda buf: reads.append(len(reads)) or real(buf))
    for k in range(render.FIELD_RANGE_LAG + 2):
        r.thumbs.want({"rings.1.slot.1": "picture"})
        _field_draw(ctx, r)
        if k < render.FIELD_RANGE_LAG:
            assert not reads and r._field_gains["rings.1.slot.1"]["gain"] == 1.0
    assert reads == [0] and r._field_gains["rings.1.slot.1"]["issued"] is None


@pytest.mark.slow
@pytest.mark.usefixtures("every_frame")
def test_graph_picture_is_asked_only_for_the_wanted_nodes(ctx, monkeypatch):
    asked: list[str] = []
    real = render.picture

    def counting(frame, node, *a, **kw):
        asked.append(node.name)
        return real(frame, node, *a, **kw)

    monkeypatch.setattr(render, "picture", counting)
    r, views = _renderer(ctx), _views(ctx)
    r.draw_outputs(S, *SIZE, 1.0, views, t_now=2.0)
    assert asked == []                          # nothing wanted: nothing asked
    r.thumbs.want({"kaleido.1.slot.1": "picture"})
    r.draw_outputs(S, *SIZE, 1.0, views, t_now=2.1)
    assert asked == ["kaleido.1.slot.1"]
    asked.clear()
    r.thumbs.want({"shape.1": "scene"})         # a geometry: its scene's picture
    r.draw_outputs(S, *SIZE, 1.0, views, t_now=2.2)
    assert asked == ["scene"]
    asked.clear()
    r.draw_outputs(S, *SIZE, 1.0, views, t_now=2.3)
    assert asked == []


@pytest.mark.slow
@pytest.mark.usefixtures("every_frame")
def test_its_input_through_it_when_the_frame_made_the_input_else_the_card(ctx):
    r, views = _unwired_renderer(ctx), _views(ctx)
    r.thumbs.want({"wave.1.slot.1": UNWIRED, "acid.1.slot.1": UNWIRED, "scene": "picture"})
    r.draw_outputs(S, *SIZE, 1.0, views, t_now=2.0)
    scene, wave, acid = _unwired_thumb(r, "scene"), _unwired_thumb(r, "wave.1.slot.1"), _unwired_thumb(r, "acid.1.slot.1")
    # wave: the scene through the wave (the scene's own colours, moved)
    r.fx.state.values["wave.1"]["on"] = False
    r.thumbs.want({"wave.1.slot.1": UNWIRED})
    r.draw_outputs(S, *SIZE, 1.0, views, t_now=2.0)
    off = _unwired_thumb(r, "wave.1.slot.1")
    assert off.shape[:2] == wave.shape[:2]
    small = scene[:: max(1, scene.shape[0] // off.shape[0])][: off.shape[0]]
    assert np.abs(off[..., :3].mean() - small[..., :3].mean()) < 25    # the scene, as it is
    assert np.abs(off - wave).mean() > 1                               # … and the wave moved it
    # acid: no input — the test card through it (the card's colour bars at its foot)
    foot = acid[2, :, :3]
    assert (foot.max(-1) - foot.min(-1)).max() > 80


@pytest.mark.slow
@pytest.mark.usefixtures("every_frame")
def test_the_card_is_drawn_again_only_when_it_changed(ctx, monkeypatch):
    r, views = _renderer(ctx), _views(ctx)
    ran: list[str] = []
    real = render.FxChain.run_one

    def counting(self, name, *a, **kw):
        ran.append(name)
        return real(self, name, *a, **kw)

    monkeypatch.setattr(render.FxChain, "run_one", counting)
    for k in range(3):
        r.thumbs.want({"kaleido.1.slot.1": graphview.CARD_PIC})
        r.draw_outputs(S, *SIZE, 1.0, views, t_now=2.0 + k / 60)
    assert ran.count("testcard.1") == 1
    r.fx.state.values["testcard.1"]["grid"] = 6.0                  # a knob of the Test card's
    r.thumbs.want({"kaleido.1.slot.1": graphview.CARD_PIC})
    r.draw_outputs(S, *SIZE, 1.0, views, t_now=2.1)
    assert ran.count("testcard.1") == 2
    r.draw_outputs(S, *SIZE, 1.0, views, t_now=2.2)              # not wanted: not run
    assert ran.count("testcard.1") == 2


@pytest.mark.slow
@pytest.mark.usefixtures("every_frame")
def test_the_card_needs_no_test_card_in_the_graph(ctx):
    """A landed graph's state holds only the effects it names
    (`FxState.hold`): the card is drawn from the file all the same, at the
    file's defaults, and a Test card the graph does hold sets its knobs."""
    r, views = _renderer(ctx), _views(ctx)
    r.fx.state.hold({"kaleido.1"})
    assert "testcard.1" not in r.fx.state.specs
    r.fx.state.values["kaleido.1"]["on"] = False                   # the card as it is
    r.thumbs.want({"kaleido.1.slot.1": graphview.CARD_PIC})
    r.draw_outputs(S, *SIZE, 1.0, views, t_now=2.0)
    assert not r.thumbs.error and r.thumbs.count == 1
    default = _card_thumb(r, "kaleido.1.slot.1").astype(int)
    assert default[..., :3].max() > 200 and "testcard.1" not in r.fx.state.specs
    r.fx.state.hold({"kaleido.1", "testcard.1"})
    r.fx.state.values["testcard.1"].update(grid=3.0, ground=0.5)
    r.thumbs.want({"kaleido.1.slot.1": graphview.CARD_PIC})
    r.draw_outputs(S, *SIZE, 1.0, views, t_now=2.1)
    held = _card_thumb(r, "kaleido.1.slot.1").astype(int)
    assert held[..., 1].mean() > default[..., 1].mean() + 15     # the grey ground came up


@pytest.mark.slow
@pytest.mark.usefixtures("every_frame")
def test_the_card_thumbnail_is_the_card_through_the_effect_not_its_picture(ctx):
    r, views = _renderer(ctx), _views(ctx)
    r.draw_outputs(S, *SIZE, 1.0, views, t_now=2.0)
    r.thumbs.want({"kaleido.1.slot.1": "picture"})
    r.draw_outputs(S, *SIZE, 1.0, views, t_now=2.1)
    picture = _card_thumb(r, "kaleido.1.slot.1")
    r.thumbs.want({"kaleido.1.slot.1": graphview.CARD_PIC})
    r.draw_outputs(S, *SIZE, 1.0, views, t_now=2.2)
    through = _card_thumb(r, "kaleido.1.slot.1")
    assert not r.thumbs.error
    assert (through[..., 3] == 255).all()
    assert np.abs(through.astype(int) - picture).mean() > 8      # another picture altogether
    # switched off, the effect passes its picture through: the card as it is,
    # its heavy cross through the centre and its colour bars at the foot
    r.fx.state.values["kaleido.1"]["on"] = False
    r.thumbs.want({"kaleido.1.slot.1": graphview.CARD_PIC})
    r.draw_outputs(S, *SIZE, 1.0, views, t_now=2.3)
    card = _card_thumb(r, "kaleido.1.slot.1").astype(int)
    assert np.abs(card - through).mean() > 4                     # the kaleidoscope did something
    h, w = card.shape[:2]
    assert card[h * 3 // 4, w // 2 - 1:w // 2 + 1, :3].max() > 200      # the cross
    foot = card[2, :, :3]                                        # row 2: the frame's foot (y up)
    assert (foot.max(-1) - foot.min(-1)).min() > 80              # every bar a colour


@pytest.mark.parametrize("n", [2, 8, 15, 40])
def test_the_copies_are_spread_over_the_frames(n):
    r = Run(120.0, tuple(f"n{i}" for i in range(n))).run(2.0)
    assert len(r.copies[0]) == n                    # never copied: at once
    share = n * THUMB_HZ / 120.0
    assert max(len(c) for c in r.copies[1:]) <= share + 2.0     # never the lot at once


@pytest.mark.slow
def test_the_unwired_budget_goes_round_and_loses_no_wish(ctx):
    extra = ("grain", "bloom", "glimmer", "prism")
    r, views = _unwired_renderer(ctx, extra), _views(ctx)
    t = [10.0]
    r.thumbs.clock = lambda: t[0]
    names = [f"{n}.1" for n in ("wave", "acid", *extra)]
    count = dict.fromkeys(names, 0)
    for k in range(60):
        t[0] += 1 / 60
        r.thumbs.want(dict.fromkeys(names, UNWIRED))
        r.draw_outputs(S, *SIZE, 1.0, views, t_now=2.0 + k / 60)
        assert r.thumbs.count <= render.UNWIRED_PER_FRAME
        for n in names:
            count[n] += r.thumbs.made_in.get(n) == r.thumbs.frame
        if k >= 2:                                  # (the first two frames fill in)
            assert {r.thumbs.shade(n) for n in names} == {1.0}
    assert all(24 <= c <= 27 for c in count.values()), count


def test_wanted_for_the_first_time_or_found_another_way_is_copied_at_once():
    r = Run(1000.0, ("a",))
    assert r.frame() == ["a"]
    while r.frame():                                # (between two beats)
        pass
    r.names = ("a", "b")
    assert r.frame() == ["b"]
    r.names = ("a",)
    assert r.frame(how="card") == ["a"]
    r.th.drop("a")                                  # dropped, wanted again
    assert r.frame(how="card") == ["a"]


@pytest.mark.usefixtures("every_frame")
def test_wanted_is_made_next_frame_and_dropped_after_a_second_unwanted():
    clock = Clock()
    th = PreviewTextures(None, clock)
    _frame(th, {"acid": (1920, 1080)})
    assert th.kept == 0 and th.count == 0           # nothing wanted: nothing made
    th.want({"acid": "picture"})
    assert th.wanted == {"acid": "picture"}
    _frame(th, {"acid": (1920, 1080)})
    assert th.count == 1 and th.kept == 1 and th.shade("acid") == 1.0
    assert th.size_of("acid") == (1920, 1080)
    clock.t += THUMB_DROP_S - 0.1                    # unwanted, not yet a second
    _frame(th, {"acid": (1920, 1080)})
    assert th.kept == 1 and th.count == 0           # kept, not copied: not wanted
    clock.t += 0.2
    _frame(th, {"acid": (1920, 1080)})
    assert th.kept == 0 and th.size_of("acid") is None and th.shade("acid") == 0.0
    th.want(["acid"])                                # wanted again: made again
    _frame(th, {"acid": (960, 540)})
    assert th.count == 1 and th.size_of("acid") == (960, 540) and th.shade("acid") == 1.0



def test_the_canvas_tap_never_shows_a_torn_or_freed_picture(ctx):
    tap = outputs.CanvasTap(ctx)

    def grab(size, colour):
        fbo = tap.begin(size)
        fbo.clear(*colour)
        tap.end(float(tap.frame_no))

    grab((64, 48), (1.0, 0.0, 0.0, 1.0))
    box = [tap.lease()]
    held = box[0]
    red = tap.tex
    assert held.size == (64, 48) and held.texture == red.glo

    def is_red():
        px = np.frombuffer(red.read(), np.uint8).reshape(48, 64, 4)
        return bool((px == (255, 0, 0, 255)).all())

    assert is_red()
    for k in range(3):                          # later grabs write other textures
        grab((64, 48), (0.0, k / 4, 1.0, 1.0))
        assert tap.tex.glo != held.texture and held.size == (64, 48)
    for k in range(3):                          # and a resize frees none that is held
        grab((128, 96), (0.0, 1.0, k / 4, 1.0))
        assert tap.tex.glo != held.texture and held.size == (64, 48)
        assert held.generation != tap.lease().generation
    assert is_red()                             # the held picture neither written nor freed
    assert tap.textures == 3                    # the pool grew by the one held
    del held

    def drop():
        box.clear()                             # the frame's last reference, on another thread

    thread = threading.Thread(target=drop)
    thread.start()
    thread.join()
    assert tap.textures == 3                    # handed back, not yet counted off
    for _ in range(3):
        grab((128, 96), (0.0, 0.0, 1.0, 1.0))
    assert tap.textures == 2                    # counted on the frame thread: freed

    standing, n = tap.tex, tap.frame_no
    tap.begin((128, 96))
    tap.abort()
    assert tap.tex is standing and tap.frame_no == n    # a failed grab leaves the last frame

    w, h = outputs.fit_size((2000.0, 1000.0), (1.0, 1.0))
    assert max(w, h) == outputs.CanvasTap.CAP and w == 2 * h
    assert outputs.fit_size((100.0, 50.0), (2.0, 2.0)) == (200, 100)
    tap.close()



@pytest.mark.slow
def test_a_file_changed_on_disk_is_made_again_and_only_it(ctx, tmp_path):
    d = tmp_path / "fx"
    shutil.copytree(fx.FX_DIR, d)
    cache, st = _cache(ctx, d, budget=1000)
    _until_done(cache, ["wave", "acid"])
    before = _cell(cache, "wave")
    acid = _cell(cache, "acid")
    src = (d / "wave.glsl").read_text()
    # (the picture turned over: the same file, another picture)
    edited = src.replace("vec4 effect(vec2 uv) {", "vec4 effect(vec2 uv) {\n    uv = 1.0 - uv;", 1)
    assert edited != src
    (d / "wave.glsl").write_text(edited)
    st.load()                           # what the show's chain polls (ENGINEERING §15)
    ran = []
    real = fx.FxChain.run_one
    try:
        fx.FxChain.run_one = lambda self, name, *a, **k: (ran.append(name),
                                                          real(self, name, *a, **k))[1]
        _until_done(cache, ["wave", "acid"])
    finally:
        fx.FxChain.run_one = real
    assert "wave" in ran and "acid" not in ran
    assert np.abs(_cell(cache, "wave") - before).mean() > 4
    assert np.array_equal(_cell(cache, "acid"), acid)
    # a file gone: its atlas freed
    (d / "acid.glsl").unlink()
    st.load()
    _until_done(cache, ["wave"])
    assert "acid" not in cache.atlas and cache.picture("acid") is None


@pytest.mark.slow
def test_a_loop_is_made_only_for_the_tile_asked(ctx):
    cache, _ = _cache(ctx, budget=1000)
    cache.want(["acid", "wave"])
    cache.make()
    assert cache.made["acid"] == cache.made["wave"] == {0}
    assert cache.picture("wave", t=0.3) is not None        # the still, the loop not made
    assert not cache.looped("wave")
    cache.want(["acid", "wave"], loop="wave")
    cache.make()
    assert cache.looped("wave") and not cache.looped("acid")


def test_a_no_op_mix_is_shown_at_full_mix():
    st = FxState()
    assert st.files["palette"].mix == 0.0
    assert pv.preview_values(st.files["palette"])["mix"] == 1.0
    assert pv.preview_values(st.files["wave"])["mix"] == st.files["wave"].mix


@pytest.mark.slow
def test_an_aux_effects_preview_has_the_known_aux_and_shows_it(ctx):
    cache, _ = _cache(ctx, budget=1000)
    _until_done(cache, ["blend", "displace", "testcard", "wave"])
    card = _cell(cache, "testcard")
    # blend lays the aux disc over the card: its warm centre in the middle
    blend = _cell(cache, "blend")
    h, w = blend.shape[:2]
    r, _, b = blend[h // 2, w // 2 + 8, :3]
    assert r > 180 and r > b + 80
    # displace bends the card's lines inside the disc
    assert np.abs(_cell(cache, "displace") - card).mean() > 4
    assert cache._aux is not None


@pytest.mark.slow
def test_never_more_than_the_budget_a_frame_and_the_stills_first(ctx):
    cache, st = _cache(ctx)
    names = sorted(st.files)
    runs = []
    for _ in range(40):
        cache.want(names, loop="wave")
        runs.append(cache.make())
        assert not cache.error
    assert max(runs) == pv.PASSES_PER_FRAME
    # the card (1) and every still (27) before any of the loop's cells
    stills = -(-(1 + len(names)) // pv.PASSES_PER_FRAME)
    assert all(r == pv.PASSES_PER_FRAME for r in runs[:stills - 1])
    loop_done = stills + -(-pv.LOOP_FRAMES // pv.PASSES_PER_FRAME) + 1
    assert all(r == 0 for r in runs[loop_done:])
    assert all(cache.made[n] == {0} for n in names if n != "wave")
    assert cache.looped("wave") and cache.made["wave"] == set(range(pv.LOOP_FRAMES + 1))


@pytest.mark.slow
def test_nothing_is_made_until_asked_and_no_gl_object_before(ctx):
    cache, _ = _cache(ctx)
    assert cache.make() == 0 and cache.atlas == {} and cache._chain is None
    assert cache.picture("wave") is None


@pytest.mark.slow
def test_the_outputs_are_the_same_bytes_and_the_shows_values_untouched(ctx):
    plain, shown = _renderer(ctx), _renderer(ctx)
    pv_, sv = _views(ctx), _views(ctx)
    values = {n: dict(v) for n, v in shown.fx.state.values.items()}
    phase = dict(shown.fx.state.phase)
    for k in range(4):
        t = 2.0 + k / 60
        plain.draw_outputs(S, *SIZE, 1.0, pv_, t_now=t)
        shown.effect_previews().want(["kaleido", "wave", "acid"], loop="kaleido")
        shown.draw_outputs(S, *SIZE, 1.0, sv, t_now=t)
        assert ctx.error == "GL_NO_ERROR"
        for a, b in zip(pv_, sv, strict=True):
            assert np.array_equal(_px(a.target), _px(b.target)), k
        assert plain.stats["effects"] == shown.stats["effects"]
    cache = shown.previews
    assert cache.passes and not cache.error and cache.made["kaleido"]
    assert shown.fx.state.values == values
    # the show's clocks ran on the frame's time alone, as the plain renderer's
    assert {n: shown.fx.state.phase[n] for n in phase} == {
        n: plain.fx.state.phase[n] for n in phase}


@pytest.mark.parametrize(("query", "want"), [
    ("", {"w", "wt", "g", "k"}),
    ("wave", {"w", "wt"}),
    ("WAVE", {"w", "wt"}),
    ("table", {"wt"}),
    ("film", {"g"}),                    # a word of the tip
    ("mirror segments", {"k"}),         # every word, anywhere
    ("mirror wave", set()),
    ("colour", {"g"}),                  # the family's word
])
def test_the_search_filters_on_label_and_tip(query, want):
    specs = [_spec("w", "Wave", "Ripples run across the frame.", order=27),
             _spec("wt", "Wave Table", "Shapes from a table.", order=24),
             _spec("g", "Grain", "Film grain over the picture.", order=93),
             _spec("k", "Kaleidoscope", "Mirror segments about the centre.", order=15)]
    assert {s.name for s in specs if pv.matches(s, query)} == want
    assert {s.name for _, g in pv.families(specs, query) for s in g} == want


@pytest.mark.slow
def test_the_shared_lib_changing_makes_every_file_again(ctx, tmp_path):
    d = tmp_path / "fx"
    shutil.copytree(fx.FX_DIR, d)
    cache, st = _cache(ctx, d, budget=1000)
    _until_done(cache, ["wave", "acid"])
    (d / fx.LIB_FILE).write_text((d / fx.LIB_FILE).read_text() + "\n// an edit\n")
    st.load()
    ran = []
    real = fx.FxChain.run_one
    try:
        fx.FxChain.run_one = lambda self, name, *a, **k: (ran.append(name),
                                                          real(self, name, *a, **k))[1]
        cache.want(["wave", "acid"])
        cache.make()
    finally:
        fx.FxChain.run_one = real
    assert {"wave", "acid", pv.CARD_EFFECT} <= set(ran)
    assert cache.made["wave"] == cache.made["acid"] == {0}
