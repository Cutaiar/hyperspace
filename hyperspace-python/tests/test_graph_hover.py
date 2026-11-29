"""Plan 37 C2 (P1, D2, D3): a picture node's hover gives its details, and
the GRAPH head's **pictures · tint cables** switch.

Hovering a picture node's thumbnail says what its collapsed lines said
before it was a picture (`graphview.summary`), the size of the picture
its thumbnail was copied from, and its GPU time (`graphview.picture_hover`,
`ui_graph.thumb_tip`). The switch is off by default and page state only;
lit, a picture cable's red leans toward its maker's dominant hue
(`outputs.dominant_hue`, read from the thumbnail once a second;
`ui_graph.tint`, always a red)."""

from __future__ import annotations

import colorsys
import itertools

import moderngl
import pytest
from test_ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture

from hyperspace import graph as G
from hyperspace import graphview, ui_graph
from hyperspace.outputs import HUE_EVERY_S, HUE_GRID, PreviewTextures, dominant_hue
from hyperspace.view import RED as RED_RGB


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


@pytest.fixture()
def rig(shell_rig):  # noqa: F811
    return shell_rig


def _hue_deg(rgb) -> float:
    """An rgb's hue in signed degrees from red (−180…180)."""
    h = colorsys.rgb_to_hsv(*rgb)[0] * 360.0
    return h - 360.0 if h > 180.0 else h


def _solid(rgb, size=(32, 16)) -> bytes:
    px = bytes(round(v * 255) for v in rgb) + b"\xff"
    return px * (size[0] * size[1])


# ---------------------------------------------------------------- the hover


def test_a_switch_and_an_unreached_node_say_so_on_hover():
    """The lines a collapsed picture node lost to its thumbnail (C1) are
    its hover's: a switch's pick, "reaches nothing"."""
    port = graphview.VPort("p", "select", graphview.IN, param="switch.select",
                           live=2 / len(G.SWITCH_PORTS))
    sw = graphview.VNode("render:switch", "render", "Switch", ports=[port],
                         ref=G.SwitchNode("switch"))
    sw.faint = True
    tip = graphview.picture_hover(sw)
    assert graphview.REACHES_NOTHING in tip and "picks in2" in tip


# ---------------------------------------------------------------- the switch


# ---------------------------------------------------------------- the tint, a pure function

def test_the_tint_always_leaves_a_red():
    trigger = _hue_deg((1.0, 0.74, 0.28))
    mask = _hue_deg((0.72, 0.52, 1.0))
    span = ui_graph.TINT_SPAN * 360.0
    for k in range(360):
        rgb = ui_graph.tint(k / 360.0, 1.0)
        d = _hue_deg(rgb)
        assert abs(d) <= span + 1e-6, k
        assert rgb[0] == pytest.approx(1.0) and max(rgb) == pytest.approx(1.0)   # red leads
        assert abs(d - trigger) > 10.0 and abs(d - mask) > 60.0
    # no hue to give: red exactly
    assert ui_graph.tint(0.6, 0.0) == pytest.approx(RED_RGB)
    # the yellow-green half leans toward orange, the blue-violet half toward
    # rose, most at a quarter round; red and cyan (on the axis) not at all
    assert _hue_deg(ui_graph.tint(1 / 6, 1.0)) > 0 > _hue_deg(ui_graph.tint(2 / 3, 1.0))
    assert _hue_deg(ui_graph.tint(0.25, 1.0)) == pytest.approx(span, abs=0.01)
    assert _hue_deg(ui_graph.tint(0.75, 1.0)) == pytest.approx(-span, abs=0.01)
    assert _hue_deg(ui_graph.tint(0.5, 1.0)) == pytest.approx(0.0, abs=0.01)
    # continuous all the way round: no flip anywhere (cyan included)
    leans = [_hue_deg(ui_graph.tint(k / 720.0, 1.0)) for k in range(721)]
    assert max(abs(a - b) for a, b in itertools.pairwise(leans)) < 0.2
    # a faint hue leans less than a strong one
    assert abs(_hue_deg(ui_graph.tint(1 / 3, 0.05))) < abs(_hue_deg(ui_graph.tint(1 / 3, 0.5)))


def test_the_dominant_hue_is_a_chroma_weighted_mean():
    size = (32, 16)
    h, s = dominant_hue(_solid((0.0, 1.0, 0.0), size), size)
    assert h == pytest.approx(1 / 3, abs=1e-3) and s > 0.8
    h, s = dominant_hue(_solid((0.1, 0.2, 0.9), size), size)
    assert h == pytest.approx(colorsys.rgb_to_hsv(0.1, 0.2, 0.9)[0], abs=0.03)
    assert dominant_hue(_solid((0.5, 0.5, 0.5), size), size)[1] < 1e-3   # grey: no hue
    assert dominant_hue(b"", size) == (0.0, 0.0)
    # half red, half grey: red, at half the strength of all red
    half = _solid((1.0, 0.0, 0.0), (32, 8)) + _solid((0.5, 0.5, 0.5), (32, 8))
    h, s = dominant_hue(half, size)
    assert min(h, 1 - h) < 1e-3
    assert s == pytest.approx(dominant_hue(_solid((1.0, 0.0, 0.0), size), size)[1] / 2, rel=0.1)


# ---------------------------------------------------------------- the hue read's cost

class FakeTex:
    """A thumbnail whose `read()` must never be called (a stall on the GPU)."""
    def __init__(self, rgb, size=(32, 16)):
        self.size, self.rgb, self.reads = size, rgb, 0

    def read(self):
        self.reads += 1
        return _solid(self.rgb, self.size)


class FakeBuf:
    def __init__(self, rgb):
        self.data = _solid(rgb, (HUE_GRID, HUE_GRID))

    def read(self):
        return self.data


def test_hues_are_read_a_frame_late_one_a_frame_each_once_a_second_only_while_asked():
    clock = Clock()
    th = PreviewTextures(None, clock)
    a, b = FakeTex((0.0, 1.0, 0.0)), FakeTex((0.0, 0.0, 1.0))
    th.tex = {"a": (a, None), "b": (b, None)}
    started: list[str] = []

    def start(name):                    # the downsample + read_into, as a stand-in
        started.append(name)
        th._hue_pending = (name, FakeBuf(th.tex[name][0].rgb))
    th._hue_start = start
    th.begin_frame()
    assert started == []                           # not asked: nothing started
    th.want_hues()
    th.begin_frame()
    assert len(started) == 1 and th.hues == {}     # one a frame, not yet arrived
    first = started[0]
    th.begin_frame()
    assert len(started) == 2 and set(th.hues) == {first}     # arrived a frame later
    th.begin_frame()
    assert len(started) == 2                       # each at most once a second
    assert th.hue("a")[0] == pytest.approx(1 / 3, abs=1e-3)
    assert th.hue("b")[0] == pytest.approx(2 / 3, abs=1e-3)
    assert th.hue_reads == 2
    clock.t += HUE_EVERY_S
    th.want_hues()
    th.begin_frame()
    assert len(started) == 3
    th.stop_hues()                                 # the switch went off: none started
    th.begin_frame()
    th.begin_frame()
    assert len(started) == 3 and th.hue_reads == 3     # (the one in flight collected)
    th.tex.pop("a")
    th.drop("a")                                   # dropped: its hue forgotten
    assert th.hue("a") is None and th.hue("b") is not None
    assert a.reads == b.reads == 0                 # never a texture's read()


def test_a_real_thumbnails_hue_is_its_pictures_a_frame_later_without_a_texture_read(
        ctx, monkeypatch):
    th = PreviewTextures(ctx)
    size = (96, 64)
    src = ctx.texture(size, 4, data=_solid((0.9, 0.6, 0.1), size))
    th.want({"orange": "picture"})
    th.take()
    th.begin_frame()
    assert th.put("orange", src)
    th.end_frame()
    th.want_hues()
    reads = []
    real = moderngl.Texture.read
    monkeypatch.setattr(moderngl.Texture, "read",
                        lambda self, *a, **k: (reads.append(self), real(self, *a, **k))[1])
    th.begin_frame()                               # started: downsample + read_into
    assert th.hue("orange") is None and th.hue_reads == 0
    th.begin_frame()                               # a frame later: from the buffer
    h, s = th.hue("orange")
    assert h == pytest.approx(colorsys.rgb_to_hsv(0.9, 0.6, 0.1)[0], abs=0.02) and s > 0.5
    assert th.hue_reads == 1 and ctx.error == "GL_NO_ERROR"
    assert reads == []                             # no texture read: no stall
    th.close()
    src.release()


# ------------------------------------------------- a menu swallows what is under it

