"""A delay is z^-1 at its own size: last frame's input, nothing after
nothing, its rate, its reset."""

from __future__ import annotations

import math
from itertools import pairwise
from types import SimpleNamespace

import frame_runs
import numpy as np
import pytest
from support.graph_delay import _frame
from support.graph_faces import (
    Still,
    _draw,
    _faces,
    _fbo,
    _media,
    _px,
    _renderer,
    _rgba,
    section,
)
from support.graph_frame import views
from support.graph_frame import wired as wired_frame

from hyperspace import graph as G
from hyperspace import media_tex
from hyperspace.fx import FxState
from hyperspace.media.frame import MediaFrame
from hyperspace.outputs import Switches, View

from ._3 import (
    RESIZE,
    WIDE,
    draw_frame,
    resize_state,
    resize_views,
    wired_renderer,
)

RED, BLUE, GREEN = (255, 0, 0), (0, 0, 255), (0, 255, 0)
DELAY = [{"kind": "delay"}]
moderngl = pytest.importorskip("moderngl")

STACK_NODES = ("colour", "read")


def _stack_wired(*pairs, nodes=STACK_NODES):
    return {"frame": "wired",
            "nodes": [{"kind": "effect", "file": n} for n in nodes] + [{"kind": "delay"}],
            "wires": [{"from": a, "to": b} for a, b in pairs]}


def _stack_rig(ctx, sec, depth=4, frames=1, values=None):
    from hyperspace.render import Renderer
    from hyperspace.view import DelayState

    r = Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    spec = G.read_graph(sec, effects=set(FxState().specs))
    assert not spec.notes, spec.notes
    r.wiring = spec.wiring()
    r.fx.state.values["colour.1"].update({"on": True, "saturation": 1.0, "value": 1.0})
    for name, v in (values or {}).items():
        r.fx.state.values[name if "." in name else f"{name}.1"].update({"on": True, **v})
    s = _faces()
    s.nodes["delay.1"] = DelayState(depth=depth, frames=frames)
    return r, s


STACKED = {"frame": "wired", "nodes": [{"kind": "delay"}, {"kind": "effect", "file": "trail"}],
           "wires": [{"from": "shape.1", "to": "scene.geometry"},
                     {"from": "scene", "to": "output.all.image"},
                     {"from": "scene", "to": "delay.1.image"},
                     {"from": "delay.1", "to": "trail.1.stack"},
                     {"from": "trail.1", "to": "output.2.image"}]}


def _stacked_graph(sec):
    spec = G.read_graph(sec, effects={"trail"})
    assert not spec.notes, spec.notes
    return G.build_graph([View(Switches(), (10, 10)), View(Switches(), (10, 10))],
                         spec.wiring(), effects=("trail.1",))


def _views(ctx, size, n=2):
    return [View(Switches(), size, target=_fbo(ctx, *size)) for _ in range(n)]


def _mid(px):
    h, w = px.shape[:2]
    return tuple(int(c) for c in px[h // 2, w // 2, :3])


def test_a_delay_shows_last_frames_picture(ctx):
    size = (160, 120)
    still = Still(_rgba(16, 9, RED))
    r = _renderer(ctx, _media(a=still), [("channel.a", "delay.1.image"),
                                         ("delay.1", "output.2.image")], DELAY)
    vs = _views(ctx, size)
    s = _faces()
    got = []
    for k, colour in enumerate((RED, BLUE, GREEN)):
        still.f = MediaFrame(_rgba(16, 9, colour), 1.0, k)
        got.append(_mid(_frame(ctx, r, s, vs, size, k)[1]))
    assert got == [(0, 0, 0), RED, BLUE], got


def test_the_first_frame_and_a_frame_after_nothing_read_nothing(ctx):
    # scene -> delay -> faces: frame 1 shows the pattern (the faces-unwired
    # frame, pixel for pixel); frame 2 shows last frame's scene
    s = _faces()
    plain = _draw(ctx, _renderer(ctx), s)[0]
    r = _renderer(ctx, None, [("scene", "delay.1.image"), ("delay.1", "shape.1.faces")], DELAY)
    vs = [View(Switches(), (160, 120), target=_fbo(ctx, 160, 120))]
    (first,) = _frame(ctx, r, s, vs, (160, 120), 0)
    assert np.array_equal(first, plain)
    (second,) = _frame(ctx, r, s, vs, (160, 120), 0)
    assert r.face_error == "" and not np.array_equal(second, plain)

    # a feed lost: the delay writes nothing, so the faces fall back to the pattern
    size, s = (160, 120), _faces(mode=2)
    plain_r = _renderer(ctx, _media())
    plain_vs = [View(Switches(), size, target=_fbo(ctx, *size))]
    plain = [_frame(ctx, plain_r, s, plain_vs, size, k)[0] for k in range(4)]
    pairs = [("channel.a", "delay.1.image"), ("delay.1", "shape.1.faces")]
    still = Still(_rgba(16, 9))
    r = _renderer(ctx, _media(a=still), pairs, DELAY)
    vs = [View(Switches(), size, target=_fbo(ctx, *size))]
    got = []
    for k in range(4):
        if k == 2:
            still.gone = True                                 # the feed lost
        got.append(_frame(ctx, r, s, vs, size, k)[0])
    assert np.array_equal(got[0], plain[0])                    # nothing came in before
    assert not np.array_equal(got[1], plain[1])                # last frame's still
    assert not np.array_equal(got[2], plain[2])                # (still frame 1's)
    assert np.array_equal(got[3], plain[3]) and r.face_error == ""
    assert not r.delay_pair("delay.1").holds
    empty = _renderer(ctx, _media(), pairs, DELAY)
    for k in range(3):
        (px,) = _frame(ctx, empty, s, vs, size, k)
        assert np.array_equal(px, plain[k]), k


def test_the_delay_write_runs_once_after_its_readers_and_every_end():
    # after the delay and what reads it
    vs = [View(Switches(), (64, 48))]
    spec = G.read_graph(frame_runs.over(frame_runs.section(), ("scene", "delay.1.image"),
                                        ("delay.1", "shape.1.faces"), nodes=DELAY))
    assert not spec.notes, spec.notes
    g = G.build_graph(vs, spec.wiring())
    import _eq  # TEMP-EQ

    from tools.migration import oldsection as O  # TEMP-EQ
    from tools.migration.graphmigrate import wired_wiring  # TEMP-EQ
    _eq.same(wired_wiring(O.read(section(("frame", "fx.image"), ("scene", "delay.1.image"), ("delay.1", "shape.faces"), nodes=DELAY)).wiring()), spec.wiring())  # TEMP-EQ
    order = [n.name for n in g.order]
    write = g.nodes["delay.1(write)"]
    assert isinstance(write, G.DelayWrite) and write.delay == "delay.1"
    assert write.inputs["image"] is g.nodes["scene"]
    assert isinstance(g.nodes["delay.1"], G.Delay)
    assert g.nodes["shape.1"].inputs["faces"] is g.nodes["delay.1"]
    assert order.index("delay.1(write)") > max(order.index("delay.1"), order.index("shape.1"),
                                             order.index("scene"))
    assert "delay.1(write)" in g.timed and not g.dormant

    # once a frame, after every end
    sec = wired_frame(("shape.1", "scene.geometry"), ("scene", "output.all.image"),
                      ("channel.a", "output.2.image"), ("scene", "delay.1.image"),
                      ("delay.1", "output.3.image"), nodes=[{"kind": "delay"}])
    g = G.build_graph(views(3), G.read_graph(sec).wiring())
    writes = [n for n in g.order if isinstance(n, G.DelayWrite)]
    assert [n.name for n in writes] == ["delay.1(write)"]
    ends = [n for n in g.order if isinstance(n, G.Shown)]
    assert len(ends) == 3                         # three ends
    at = g.order.index(writes[0])
    assert all(g.order.index(n) < at for n in ends)
    assert writes[0].inputs == {"image": g.nodes["scene"]}

    # it asks for the stack though its reader is not drawn
    g = _stacked_graph(STACKED)
    asked: list[str] = []
    r = SimpleNamespace(delay_pair=lambda name: None,
                        delay_stack=lambda name: asked.append(name))
    frame = SimpleNamespace(r=r, graph=g)
    g.nodes["delay.1(write)"].run(frame)        # (no pair: the write stops after the ask)
    assert asked == ["delay.1"]


def _booked(st, frames, dt=1 / 60, bpm=120.0):
    """The frames (0-based) a delay at `st` takes a picture on, over `frames`
    frames at `dt`, booked the way `DelayWrite` and `DelayPair.turn` do."""
    from hyperspace.render import DelayPair

    pair, taken = DelayPair(), []
    for k in range(frames):
        t = 10.0 + k * dt
        if G.delay_due(pair, st, t, t * bpm / 60.0):
            taken.append(k)
            pair.wrote = pair.holds_any = True
        else:
            pair.kept = True
        pair.holds = pair.wrote or pair.kept        # (`turn`, without the textures)
        pair.wrote = pair.kept = False
    return taken


def _every_frame_and_nth():
    from hyperspace.view import DelayState

    assert _booked(DelayState(), 6) == [0, 1, 2, 3, 4, 5]
    assert _booked(DelayState(frames=3), 10) == [0, 3, 6, 9]
    assert _booked(DelayState(frames=5), 11) == [0, 5, 10]


def _hz_whatever_the_frame_rate():
    from hyperspace.view import DELAY_EVERY, DelayState

    hz = DELAY_EVERY.index("Hz")
    assert len(_booked(DelayState(every=hz, hz=10.0), 120)) in (20, 21)       # 2 s at 60 fps
    assert len(_booked(DelayState(every=hz, hz=10.0), 60, dt=1 / 30)) in (20, 21)
    assert _booked(DelayState(every=hz, hz=120.0), 6) == [0, 1, 2, 3, 4, 5]   # above the rate


def _tempo_units_one_a_cell():
    from hyperspace.view import DELAY_EVERY, DelayState

    quarter_st = DelayState(every=DELAY_EVERY.index("1/4"))
    # 120 bpm = 2 beats/s: a quarter every 0.5 s, a bar every 2 s; 4 s at 60 fps
    quarter = _booked(quarter_st, 240)
    bar = _booked(DelayState(every=DELAY_EVERY.index("1 bar")), 240)
    assert len(quarter) in (8, 9) and len(bar) in (2, 3)
    assert {b - a for a, b in pairwise(quarter)} == {30}
    assert len(_booked(quarter_st, 240, bpm=240.0)) > len(quarter)


def _modulated_hz_runs_faster_and_slower():
    from hyperspace.render import DelayPair
    from hyperspace.view import DELAY_EVERY, DelayState

    for uptime in (0.0, 60.0):
        pair, st, taken = DelayPair(), DelayState(every=DELAY_EVERY.index("Hz")), 0
        for k in range(120):                              # 2 s at 60 fps
            t = uptime + k / 60
            st.hz = 2.0 + math.sin(2 * math.pi * k / 60)
            if G.delay_due(pair, st, t, 0.0):
                taken += 1
                pair.holds_any = True
        assert 3 <= taken <= 6, (uptime, taken)


def _downbeat_in_the_first_cell():
    from hyperspace.render import DelayPair
    from hyperspace.view import DELAY_EVERY, DelayState

    pair, st = DelayPair(), DelayState(every=DELAY_EVERY.index("4 bars"))
    assert G.delay_due(pair, st, 1.0, 0.5, 0)
    pair.holds_any = True
    assert not G.delay_due(pair, st, 2.0, 4.0, 0)        # still cell 0, same grid
    assert G.delay_due(pair, st, 2.1, 0.0, 1)            # the downbeat placed: a new grid


def _read_nothing_takes_again_at_once():
    from hyperspace.render import DelayPair
    from hyperspace.view import DelayState

    pair, st = DelayPair(), DelayState(frames=8)
    assert G.delay_due(pair, st, 1.0, 2.0)
    pair.holds_any = True
    assert not G.delay_due(pair, st, 1.1, 2.2)
    pair.holds_any = False                               # `DelayPair.turn`: nothing written
    assert G.delay_due(pair, st, 1.2, 2.4)


@pytest.mark.parametrize("case", [
    _every_frame_and_nth, _hz_whatever_the_frame_rate, _tempo_units_one_a_cell,
    _modulated_hz_runs_faster_and_slower, _downbeat_in_the_first_cell,
    _read_nothing_takes_again_at_once,
], ids=lambda f: f.__name__.strip("_"))
def test_the_delay_takes_pictures_at_its_rate_and_never_stalls(case):
    case()


def test_every_third_frame_holds_the_taken_picture_between(ctx):
    from hyperspace.view import DelayState

    size = (160, 120)
    still = Still(_rgba(16, 9, RED))
    r = _renderer(ctx, _media(a=still), [("channel.a", "delay.1.image"),
                                         ("delay.1", "output.2.image")], DELAY)
    vs, s = _views(ctx, size), _faces()
    s.nodes["delay.1"] = DelayState(frames=3)
    colours = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0), (0, 255, 255),
               (255, 0, 255), (255, 128, 0), (128, 0, 255)]
    got = []
    for k, colour in enumerate(colours):
        still.f = MediaFrame(_rgba(16, 9, colour), 1.0, k)
        got.append(_mid(_frame(ctx, r, s, vs, size, k)[1]))
    assert got == [(0, 0, 0), colours[0], colours[0], colours[0], colours[3], colours[3],
                   colours[3], colours[6]], got


def test_a_delay_survives_a_rebuild_and_a_size_change_and_a_load_resets_it(ctx):
    # a size change loses no frame: the read side keeps its size
    still = Still(_rgba(16, 9, RED))
    r = _renderer(ctx, _media(a=still), [("channel.a", "delay.1.image"),
                                         ("delay.1", "output.2.image")], DELAY)
    s = _faces()
    vs = _views(ctx, (240, 150))
    for k in range(2):
        _frame(ctx, r, s, vs, (240, 150), k)
    still.f = MediaFrame(_rgba(16, 9, BLUE), 1.0, 5)
    vs = _views(ctx, (200, 200))
    out = _frame(ctx, r, s, vs, (200, 200), 2)[1]
    assert _mid(out) == RED                         # frame 2's picture, not the ground
    pair = r.delay_pair("delay.1")
    assert pair.write[0].size == (200, 200) and pair.read[0].size == (240, 150)
    out = _frame(ctx, r, s, vs, (200, 200), 3)[1]
    assert _mid(out) == BLUE

    # a rebuild for a rewire elsewhere keeps the held picture
    size = (160, 120)
    pairs = [("channel.a", "delay.1.image"), ("delay.1", "output.2.image")]
    r = _renderer(ctx, _media(a=Still(_rgba(16, 9)), b=Still(_rgba(16, 9, BLUE))), pairs,
                  DELAY)
    vs, s = _views(ctx, size, 3), _faces()
    for k in range(2):
        _frame(ctx, r, s, vs, size, k)
    old = r._graph
    r.wiring = G.read_graph(frame_runs.over(frame_runs.section(), *pairs,
                                            ("channel.b", "output.3.image"), nodes=DELAY)).wiring()
    got = _frame(ctx, r, s, vs, size, 2)
    assert r._graph is not old and r.delay_pair("delay.1").holds
    assert _mid(got[1]) == RED and _mid(got[2]) == BLUE

    # a reset (what a load asks) shows the ground once; a rebuild alone keeps red
    r = _renderer(ctx, _media(a=Still(_rgba(16, 9))), pairs, DELAY)
    vs = _views(ctx, size)
    for k in range(2):
        assert _mid(_frame(ctx, r, s, vs, size, k)[1]) == ((0, 0, 0) if k == 0 else RED)
    r.wiring = G.read_graph(frame_runs.over(frame_runs.section(), *pairs, nodes=DELAY)).wiring()
    assert _mid(_frame(ctx, r, s, vs, size, 2)[1]) == RED
    r.reset_delays()
    assert _mid(_frame(ctx, r, s, vs, size, 3)[1]) == (0, 0, 0)
    assert _mid(_frame(ctx, r, s, vs, size, 4)[1]) == RED


def test_a_delay_is_read_fitted_by_cover_into_another_size(ctx):
    assert G.OWN_FIT == media_tex.COVER
    assert media_tex.FITS[G.OWN_FIT] == "cover"

    # `Renderer._refit`: a 200x100 texture, left half red and right half
    # blue, into 64x64
    from hyperspace.render import Renderer

    r = Renderer(ctx)
    px = np.zeros((100, 200, 4), np.uint8)
    px[..., 3] = 255
    px[:, :100, 0] = 255
    px[:, 100:, 2] = 255
    tex = ctx.texture((200, 100), 4, px.tobytes())
    tex.filter = (moderngl.NEAREST, moderngl.NEAREST)
    out = ctx.texture((64, 64), 4)
    fbo = ctx.framebuffer(color_attachments=[out])

    def refit(fit, **kw):
        fbo.use()
        fbo.clear(0.5, 0.5, 0.5, 0.5)
        r._refit(tex, fbo, fit=fit, **kw)
        assert ctx.error == "GL_NO_ERROR"
        return np.frombuffer(out.read(), np.uint8).reshape(64, 64, 4).astype(int)

    red, blue, none = [255, 0, 0, 255], [0, 0, 255, 255], [0, 0, 0, 0]
    got = refit(media_tex.COVER)
    assert (got[:, :32] == red).all() and (got[:, 32:] == blue).all()
    got = refit(media_tex.CONTAIN)
    assert (got[:16] == none).all() and (got[48:] == none).all()
    assert (got[16:48, :32] == red).all() and (got[16:48, 32:] == blue).all()
    got = refit(media_tex.STRETCH)
    assert (got[:, :32] == red).all() and (got[:, 32:] == blue).all()
    got = refit(media_tex.COVER, mip=True)            # (trilinear: the seam blends)
    assert (got[:, :28] == red).all() and (got[:, 36:] == blue).all()
    assert tex.filter == (moderngl.NEAREST, moderngl.NEAREST)

    # a square stack read into a wide frame is cropped, never stretched: a
    # ramp across the frame through a square resize reads the same column
    # for column through Read at 0 as through the delay itself
    from hyperspace.view import ResizeState

    sec = _stack_wired(("line.1", "resize.1.image"), ("resize.1", "delay.1.image"),
                       ("delay.1", "read.1.stack"), ("read.1", "output.1.image"),
                       ("delay.1", "output.2.image"), nodes=("colour", "line", "read"))
    sec["nodes"].append({"kind": "resize"})
    r, s = _stack_rig(ctx, sec, depth=2,
                      values={"read": {"at": 0.0}, "line": {"angle": 1.5708}})
    s.nodes["resize.1"] = ResizeState(size=2, aspect=1)            # square
    for i in range(3):
        vs = [View(Switches(), (64, 16), target=_fbo(ctx, 64, 16)) for _ in range(2)]
        r.draw_outputs(s, 64, 16, 1.0, vs, t_now=1.0 + i / 60)
    read, own = (_px(v.target) for v in vs)
    assert own[0, 32, 0] != own[15, 32, 0]                        # a ramp, not flat
    assert np.abs(read[:, 32, :3] - own[:, 32, :3]).max() <= 4


def test_a_delay_behind_a_resize_holds_a_small_buffer(ctx):
    r = wired_renderer(ctx, None, [("scene", "resize.1.image"), ("resize.1", "delay.1.image"),
                                   ("delay.1", "shape.1.faces")], [RESIZE, {"kind": "delay"}])
    s, vs = resize_state(size=2, aspect=1), resize_views(ctx, WIDE, 1)
    for k in range(2):
        draw_frame(ctx, r, s, vs, WIDE, k)
    assert r.delay_pair("delay.1").read[0].size == (64, 64)
    order = [n.name for n in r._graph.order]
    # (no look-back is drawn in this frame — the write before the outputs)
    assert order.index("resize.1") < order.index("delay.1(write)") < order.index("output.1")
