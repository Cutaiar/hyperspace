"""A segment shows the newest matte landed; before, off, on error or without
a worker fg is the input whole."""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from support.graph_faces import Still, _rgba
from support.graph_resize import FACTORY_FRAME
from support.graph_segment import (
    BLUE,
    COLOUR,
    SEGMENT,
    SIZE,
    FakeWorker,
    _draw,
    _renderer,
    _s,
    _sources,
)
from support.graph_wired import wired

from hyperspace import graph as G
from hyperspace import graphview, masks
from hyperspace.graphview import MASK_PIC
from hyperspace.media.frame import MediaFrame
from hyperspace.render import SIZED_KEEP_FRAMES
from hyperspace.view import SegmentState

from ._3 import left_half, left_right

moderngl = pytest.importorskip("moderngl")

SEGMENT2 = {"kind": "segment", "instance": 2}
COMPOSITE = {"kind": "composite"}
PINS3 = [("channel.a", "segment.1.image"), ("segment.1.fg", "output.2.image"),
         ("segment.1.bg", "output.3.image"), ("segment.1.mask", "output.4.image")]
FG_ONLY = [("channel.a", "segment.1.image"), ("segment.1.fg", "output.2.image")]


def _top_half(w=32, h=24) -> np.ndarray:
    """A matte passing the top half, rows top first."""
    m = np.zeros((h, w), np.uint8)
    m[: h // 2] = 255
    return m


def _before_the_first_matte(ctx):
    w = FakeWorker()
    r = _renderer(ctx, _sources(), PINS3, worker=w)
    _, fg, bg, mask = _draw(ctx, r, _s(), n=4)
    assert tuple(left_right(fg)[0][:3]) == COLOUR and tuple(left_right(fg)[1][:3]) == COLOUR
    assert tuple(bg[24, 32][:3]) == (0, 0, 0) and tuple(mask[24, 32][:3]) == (0, 0, 0)
    seg = r._graph.nodes["segment.1"]
    assert seg.said == "waiting for fake fast: its picture through, whole until the first matte"
    assert r.made == ["segment.1"] and len(w.submits) == 1


def _turned_off(ctx):
    w = FakeWorker(left_half())
    r = _renderer(ctx, _sources(), PINS3, worker=w)
    _, fg, bg, _ = _draw(ctx, r, _s(on=False), n=4)
    assert w.submits == []
    assert tuple(left_right(fg)[1][:3]) == COLOUR and tuple(bg[24, 32][:3]) == (0, 0, 0)
    assert r._graph.nodes["segment.1"].said == \
        "off: its picture through, whole, the worker idle"


def _subject_refused_in_words(ctx):
    w = FakeWorker(left_half())
    r = _renderer(ctx, _sources(), PINS3, worker=w)
    _, fg, _, _ = _draw(ctx, r, _s(mode=2), n=4)
    assert w.submits == [] and tuple(left_right(fg)[1][:3]) == COLOUR
    assert r._graph.nodes["segment.1"].said.startswith("subject is not in this build")


def _an_error_mid_show(ctx):
    w = FakeWorker(left_half())
    r = _renderer(ctx, _sources(), PINS3, worker=w)
    w.error = "Vision: RuntimeError: the Neural Engine is busy"
    _, fg, bg, _ = _draw(ctx, r, _s(), n=4)
    assert tuple(left_right(fg)[1][:3]) == COLOUR and tuple(bg[24, 48][:3]) == (0, 0, 0)
    assert r._graph.nodes["segment.1"].said.startswith("Vision: RuntimeError")
    w.error = ""
    _, fg, _, _ = _draw(ctx, r, _s(), n=4, t=2.1)
    assert tuple(left_right(fg)[1][:3]) == (0, 0, 0)    # cut again


def _a_channel_with_no_frame(ctx):
    w = FakeWorker(left_half())
    still = Still(_rgba(*SIZE, COLOUR))
    still.gone = True
    r = _renderer(ctx, _sources(a=still), PINS3, worker=w)
    _draw(ctx, r, _s(), n=4)
    assert r._graph.nodes["segment.1"].said == "no frame on channel a: its picture through, whole"
    assert w.submits == []


def _a_refusal_clears_with_a_mask(ctx):
    n = graphview.VNode("render:segment.1", "render", "Segment", thumb=MASK_PIC)
    w = FakeWorker(_top_half())
    r = _renderer(ctx, _sources(), FG_ONLY, worker=w)

    def seg():
        return r._graph.nodes["segment.1"]

    _draw(ctx, r, _s())
    n.ref = seg()
    assert graphview.mask_words(n) == ""                  # a matte: nothing to say
    _draw(ctx, r, _s(mode=2), t=2.1)
    assert "subject is not in this build" in graphview.mask_words(n)
    _draw(ctx, r, _s(on=False), t=2.2)
    assert graphview.mask_words(n).startswith("off")
    w.error = "the model would not load"
    _draw(ctx, r, _s(), t=2.3)
    assert "the model would not load" in graphview.mask_words(n)
    w.error = ""
    _draw(ctx, r, _s(), t=2.4)
    assert graphview.mask_words(n) == ""
    # a picture node never says it this way, whatever its ref holds
    assert graphview.mask_words(graphview.VNode("x", "render", "X", ref=seg())) == ""


@pytest.mark.parametrize("case", [
    _before_the_first_matte, _turned_off, _subject_refused_in_words, _an_error_mid_show,
    _a_channel_with_no_frame, _a_refusal_clears_with_a_mask,
], ids=lambda f: f.__name__.strip("_"))
def test_until_a_matte_lands_fg_is_the_picture_whole_and_the_node_says_why(ctx, case):
    case(ctx)


def test_fg_bg_and_mask_from_a_known_matte(ctx):
    w = FakeWorker(left_half())
    pairs = [*PINS3, ("segment.1.fg", "composite.1.over"), ("channel.c", "composite.1.under"),
             ("composite.1", "output.5.image")]
    r = _renderer(ctx, _sources(), pairs, nodes=(SEGMENT, COMPOSITE), worker=w)
    _, fg, bg, mask, comp = _draw(ctx, r, _s(), n=5)
    left, right = left_right(fg)
    assert tuple(left[:3]) == COLOUR and tuple(right[:3]) == (0, 0, 0)
    left, right = left_right(bg)
    assert tuple(left[:3]) == (0, 0, 0) and tuple(right[:3]) == COLOUR
    left, right = left_right(mask)              # the matte promoted: white where it passes
    assert tuple(left[:3]) == (255, 255, 255) and tuple(right[:3]) == (0, 0, 0)
    left, right = left_right(comp)              # the foreground over what is under
    assert tuple(left[:3]) == COLOUR and tuple(right[:3]) == BLUE
    assert r._graph.nodes["segment.1"].said == "fake fast"
    # the fg's own picture is cut to transparent where the matte does not pass
    tex = r._frames["segment.1.fg#cut"][0]
    alpha = np.frombuffer(tex.read(), np.uint8).reshape(SIZE[1], SIZE[0], 4)[::-1, :, 3]
    assert alpha[24, 10] == 255 and alpha[24, 54] == 0


def test_an_off_segment_under_a_scene_shows_the_under(ctx):
    w = FakeWorker(left_half())
    pairs = [("scene", "segment.1.image"), ("segment.1.fg", "composite.1.over"),
             ("channel.c", "composite.1.under"), ("composite.1", "output.2.image")]
    r = _renderer(ctx, _sources(), pairs, nodes=(SEGMENT, COMPOSITE), worker=w)
    _, out = _draw(ctx, r, _s(on=False))
    left, right = left_right(out)
    assert tuple(left[:3]) == BLUE and tuple(right[:3]) == BLUE


def test_the_worker_is_fed_what_moved_and_reached_only_through_the_renderer(ctx):
    # a channel fitted by cover whose frame has CPU pixels is handed over as
    # it is (no readback); one fitted otherwise, or any other picture, is
    # downsampled and read back once, rows turned top first
    px = _rgba(*SIZE, (20, 20, 20))
    px[:24, :32, :3] = 230                      # bright top-left quarter, rows top first
    w = FakeWorker()
    media = _sources(a=Still(px))
    r = _renderer(ctx, media, FG_ONLY, worker=w)
    _draw(ctx, r, _s())
    seg = r._graph.nodes["segment.1"]
    assert seg.taken == {"shortcut": 1, "readback": 0}
    frame, index, quality = w.submits[0]
    assert frame.shape == (48, 64, 4) and quality == "fast" and index == 1
    assert (frame == px).all()                  # the channel's own array
    # the same frame again: not moved, not fed
    _draw(ctx, r, _s(), t=2.1)
    assert len(w.submits) == 1
    # a new level is a new input for the model
    _draw(ctx, r, _s(quality=1), t=2.2)
    assert len(w.submits) == 2 and w.submits[1][2] == "balanced"
    # fitted by stretch: the readback, at the worker's input size, top first
    media.channels["a"].fit = 2
    w2 = FakeWorker()
    r2 = _renderer(ctx, media, FG_ONLY, worker=w2)
    _draw(ctx, r2, _s())
    assert r2._graph.nodes["segment.1"].taken == {"shortcut": 0, "readback": 1}
    frame = w2.submits[0][0]
    assert frame.shape == (24, 32, 4)
    assert frame[4, 4, 0] > 200 and frame[20, 4, 0] < 60 and frame[4, 28, 0] < 60
    # a picture that is no channel: read back every frame the worker would take
    w3 = FakeWorker()
    r3 = _renderer(ctx, media, [("scene", "segment.1.image"), ("segment.1.fg", "output.2.image")],
                   worker=w3)
    _draw(ctx, r3, _s())
    _draw(ctx, r3, _s(), t=2.1)
    assert r3._graph.nodes["segment.1"].taken == {"shortcut": 0, "readback": 2}
    assert len(w3.submits) == 2 and w3.submits[1][0].shape == (24, 32, 4)

    # a renderer with no `segment_cfg` (the hold's preview) builds the same
    # graph, its segment passing its picture through and saying why, with no
    # worker made; closing it leaves the program renderer's worker alive
    w = FakeWorker(left_half())
    media = _sources()
    program = _renderer(ctx, media, PINS3, worker=w)
    _draw(ctx, program, _s(), n=4)
    preview = _renderer(ctx, media, PINS3)
    assert preview.segment_cfg is None
    _, fg, bg, _ = _draw(ctx, preview, _s(), n=4)
    assert tuple(left_right(fg)[1][:3]) == COLOUR and tuple(bg[24, 32][:3]) == (0, 0, 0)
    assert preview._graph.nodes["segment.1"].said == \
        "no worker in the preview: its picture through, whole"
    assert preview._segmenters == {} and preview.segmenter("segment.1") is None
    preview.close()
    assert not w.closed and program._segmenters["segment.1"] is w
    program.close()
    assert w.closed and program._segmenters == {}

    # `masks.py` imports moderngl, numpy and `glsl` only (and the standard
    # library's typing): graph.py reaches it through the renderer, never by import
    tree = ast.parse(Path(masks.__file__).read_text())
    got = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            got.add(("." * node.level) + (node.module or ""))
        elif isinstance(node, ast.Import):
            got |= {a.name for a in node.names}
    assert got <= {"__future__", "collections.abc", "moderngl", "numpy", ".glsl"}, got
    graph_imports = {(n.module or "") for n in ast.walk(ast.parse(Path(G.__file__).read_text()))
                     if isinstance(n, ast.ImportFrom)}
    assert "masks" not in graph_imports


def test_each_result_goes_into_the_next_of_three_mask_textures(ctx):
    # a result is written into the next texture of a ring, never the one the
    # GPU may still be reading; a frame with no new result writes nothing
    w = FakeWorker(np.full((2, 2), 255, np.uint8))
    r = _renderer(ctx, _sources(), [("channel.a", "segment.1.image"),
                                    ("segment.1.mask", "output.2.image")], worker=w)
    s = _s()
    seen = []
    for k in range(G.SEGMENT_MASK_RING + 1):
        w.set(np.full((2, 2), 255 - k, np.uint8))
        _draw(ctx, r, s, size=(8, 8), t=k / 60)
        node = r._graph.nodes["segment.1"]
        seen.append(node._raw)
    assert len({id(t) for t in seen[:G.SEGMENT_MASK_RING]}) == G.SEGMENT_MASK_RING
    assert seen[G.SEGMENT_MASK_RING] is seen[0]
    _draw(ctx, r, s, size=(8, 8), t=1.0)
    assert node._raw is seen[0]


def test_smooth_near_one_still_reaches_the_new_matte(ctx):
    # `segment.smooth` keeps the smoothed matte in float: at 0.99 a region that
    # leaves (255 -> 0) decays all the way to 0, and one that arrives to 255,
    # never stalling short (a re-quantised 8-bit matte stalls at ~50)
    w = FakeWorker(np.full((2, 2), 255, np.uint8))
    r = _renderer(ctx, _sources(), [("channel.a", "segment.1.image"),
                                    ("segment.1.mask", "output.2.image")], worker=w)
    s = _s(smooth=0.99)
    size = (8, 8)

    def matte() -> bytes:
        return r._frames["segment.1#mask"][0].read()

    _draw(ctx, r, s, size=size)
    assert matte() == bytes([255] * 4)
    for k in range(1000):
        w.set(np.zeros((2, 2), np.uint8))
        _draw(ctx, r, s, size=size, t=3.0 + k / 60)
    assert matte() == bytes([0] * 4)
    for k in range(1000):
        w.set(np.full((2, 2), 255, np.uint8))
        _draw(ctx, r, s, size=size, t=100.0 + k / 60)
    assert matte() == bytes([255] * 4)


def test_motion_mode_learns_the_first_frame_then_shows_what_moved(ctx):
    first = _rgba(*SIZE, (40, 40, 40))
    still = Still(first)
    media = _sources(a=still)
    r = _renderer(ctx, media, [("channel.a", "segment.1.image"),
                               ("segment.1.fg", "output.2.image"),
                               ("segment.1.mask", "output.3.image")])
    _, fg, mask = _draw(ctx, r, _s(mode=1), n=3)
    assert (mask[..., :3] == 0).all() and (fg[..., :3] == 0).all()
    assert r.made == []                          # (no worker in motion mode)
    second = first.copy()
    second[8:20, 8:20, :3] = 220                 # a square appears top-left
    still.f = MediaFrame(second, 2.0, 1)
    _, fg, mask = _draw(ctx, r, _s(mode=1), n=3, t=2.0 + 1 / 60)
    assert tuple(fg[14, 14][:3]) == (220, 220, 220) and tuple(fg[36, 50][:3]) == (0, 0, 0)
    assert tuple(mask[14, 14][:3]) == (255, 255, 255) and tuple(mask[36, 50][:3]) == (0, 0, 0)
    seg = r._graph.nodes["segment.1"]
    assert seg.said == "64×48 · motion · sense 0.10 · learns in 3 s"
    # (motion's matte is a GL pass's, the right way up; a worker's is its array's)
    assert seg.rows_top_first(SimpleNamespace(state=lambda sid, d: SegmentState(mode=1))) \
        is False
    assert seg.rows_top_first(SimpleNamespace(state=lambda sid, d: SegmentState())) is True
    # a still that stays still fades into the background at the learn rate
    s = _s(mode=1, learn=0.1)
    for k in range(2, 40):
        _, fg, mask = _draw(ctx, r, s, n=3, t=2.0 + k * 0.05)
    assert tuple(mask[14, 14][:3]) == (0, 0, 0)


def test_each_segment_has_its_own_worker_closed_when_its_node_goes(ctx):
    # a removed node closes its worker, after SIZED_KEEP_FRAMES
    w = FakeWorker(left_half())
    media = _sources()
    r = _renderer(ctx, media, PINS3, worker=w)
    _draw(ctx, r, _s(), n=4)
    assert "segment.1" in r._segmenters and not w.closed
    spec = G.read_graph(wired(("channel.a", "output.2.image"), *FACTORY_FRAME),
                        effects=set(r.fx.state.specs))
    r.wiring = spec.wiring()
    for k in range(SIZED_KEEP_FRAMES):
        _draw(ctx, r, _s(), n=2, t=3.0 + k / 60)
    assert w.closed and "segment.1" not in r._segmenters

    # two segment nodes, two workers, each by its node's name, each fed its
    # own channel
    made: dict[str, FakeWorker] = {}
    media = _sources()
    from hyperspace.render import Renderer

    r = Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    r.media = media
    r.segment_cfg = {}
    r.segment_factory = lambda cfg, name: made.setdefault(name, FakeWorker())
    spec = G.read_graph(wired(("channel.a", "segment.1.image"), ("channel.c", "segment.2.image"),
                              ("segment.1.fg", "output.2.image"),
                              ("segment.2.fg", "output.3.image"), *FACTORY_FRAME,
                              nodes=[SEGMENT, SEGMENT2]), effects=set(r.fx.state.specs))
    assert not spec.notes, spec.notes
    r.wiring = spec.wiring()
    s = _s()
    s.nodes["segment.2"] = SegmentState()
    _draw(ctx, r, s, n=3)
    assert sorted(made) == ["segment.1", "segment.2"] and made["segment.1"] is not made["segment.2"]
    assert tuple(made["segment.1"].submits[0][0][0, 0, :3]) == COLOUR
    assert tuple(made["segment.2"].submits[0][0][0, 0, :3]) == BLUE
    r.close()
    assert all(w.closed for w in made.values())
