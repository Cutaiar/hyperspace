"""The canvas node: the picture behind the GRAPH page's nodes is what is wired
into `canvas.image`, made only while the page asks for it."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest
from support.graph_faces import Still, _media, _rgba
from support.thumbnails import SIZE, _views, _wire

from hyperspace import graph as G
from hyperspace import render
from hyperspace.view import SHAPE, ShapeState, ViewState

RED, BLUE = (255, 0, 0), (0, 0, 255)
S = ViewState(nodes={SHAPE: ShapeState(lines=False, points=False, faces=False)})


def _renderer(ctx, *pairs):
    r = render.Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    r.media = _media(a=Still(_rgba(16, 9, RED)), b=Still(_rgba(16, 9, BLUE)))
    r.wiring = _wire(*pairs)
    return r


def _centre(tex_or_fbo, ctx=None) -> tuple[int, ...]:
    """The middle pixel's RGB."""
    if ctx is not None:                       # a texture: read it through a framebuffer
        tex_or_fbo = ctx.framebuffer(color_attachments=[tex_or_fbo])
    w, h = tex_or_fbo.size
    px = np.frombuffer(tex_or_fbo.read(components=4), np.uint8).reshape(h, w, 4)
    return tuple(int(v) for v in px[h // 2, w // 2, :3])


@pytest.mark.slow
def test_the_canvas_shows_what_is_wired_into_it_and_the_output_its_own(ctx):
    r = _renderer(ctx, ("channel.a", "output.1.image"), ("channel.b", "canvas.image"))
    assert r.canvas_wired()
    views = _views(ctx)[:1]
    r.canvas_wanted = True
    r.draw_outputs(S, *SIZE, 1.0, views, t_now=1.0)
    assert r.canvas_tex is not None
    assert _centre(r.canvas_tex, ctx) == BLUE
    assert _centre(views[0].target) == RED


@pytest.mark.slow
def test_unasked_the_canvas_makes_nothing_and_reads_no_channel(ctx):
    r = _renderer(ctx, ("channel.a", "output.1.image"), ("channel.b", "canvas.image"))
    views = _views(ctx)[:1]
    r.canvas_wanted = False
    r.draw_outputs(S, *SIZE, 1.0, views, t_now=1.0)
    assert r.canvas_tex is None
    assert "shown(channel.b)" not in r.stats["ends"]
    assert {k for k in r._media_now if k[0] == "raw"} == {("raw", "a")}
    assert _centre(views[0].target) == RED


@pytest.mark.slow
def test_the_canvas_shares_an_outputs_end_and_the_output_is_the_same_bytes(ctx):
    """Wired to the picture output 1 shows, the canvas takes that end's
    texture: one end runs, and the window's picture does not change."""
    r = _renderer(ctx, ("channel.a", "output.1.image"), ("channel.a", "canvas.image"))
    views = _views(ctx)[:1]
    r.canvas_wanted = False
    r.draw_outputs(S, *SIZE, 1.0, views, t_now=1.0)
    plain = views[0].target.read(components=4)
    r.canvas_wanted = True
    r.draw_outputs(S, *SIZE, 1.0, views, t_now=1.0)
    assert r.stats["ends"] == ["shown(channel.a)"]
    assert views[0].target.read(components=4) == plain
    assert _centre(r.canvas_tex, ctx) == RED


def test_no_wire_into_the_canvas_builds_no_canvas_node(ctx):
    r = _renderer(ctx, ("channel.a", "output.1.image"))
    assert not r.canvas_wired()
    g = G.build_graph(_views(ctx)[:1], r.wiring)
    assert g.canvas_end is None and "canvas" not in g.nodes


def test_the_canvas_makes_nothing_to_wire_on():
    spec = G.read_graph({"frame": "wired", "nodes": [],
                         "wires": [{"from": "canvas", "to": "output.1.image"}]})
    assert any(G.CANVAS_MAKES_NOTHING in n for n in spec.notes), spec.notes


def _asked(wanted: bool) -> SimpleNamespace:
    return SimpleNamespace(canvas_wanted=wanted)


def test_a_delay_only_the_canvas_reads_records_only_while_the_page_asks(ctx, monkeypatch):
    g = G.build_graph(_views(ctx)[:1], _wire(
        ("channel.a", "output.1.image"), ("channel.b", "delay.1.image"),
        ("delay.1", "canvas.image"), nodes=({"kind": "delay"},)))
    assert g.canvas_only() == {"delay.1(write)"}
    assert "delay.1(write)" not in g.pulled(_asked(False))
    assert "delay.1(write)" in g.pulled(_asked(True))

    monkeypatch.setattr(G, "_advance_fx", lambda frame: None)
    ran: list[str] = []
    g.nodes["delay.1(write)"].run = lambda frame: ran.append("write")
    for n in g.order:
        if n.name != "delay.1(write)":
            n.run = lambda frame: None
    for wanted in (False, True):
        frame = SimpleNamespace(canvas_wanted=wanted, graph=None)
        g.evaluate(frame)
    assert ran == ["write"]


def test_a_delay_an_output_reads_too_records_whatever_the_page_asks(ctx):
    g = G.build_graph(_views(ctx)[:1], _wire(
        ("channel.b", "delay.1.image"), ("delay.1", "output.1.image"),
        ("delay.1", "canvas.image"), nodes=({"kind": "delay"},)))
    assert g.canvas_only() == frozenset()
    assert "delay.1(write)" in g.pulled(_asked(False))


def test_a_delay_behind_a_canvas_only_delay_is_the_canvas_s_too(ctx):
    g = G.build_graph(_views(ctx)[:1], _wire(
        ("channel.a", "output.1.image"), ("channel.b", "delay.1.image"),
        ("delay.1", "delay.2.image"), ("delay.2", "canvas.image"),
        nodes=({"kind": "delay"}, {"kind": "delay", "instance": 2})))
    assert g.canvas_only() == {"delay.1(write)", "delay.2(write)"}
    assert not {"delay.1", "delay.1(write)", "delay.2(write)"} & g.pulled(_asked(False))


def test_the_canvas_shows_the_hands_composite_a_window_shows(ctx):
    """A composite laying the hands over output 1's picture and wired into the
    canvas as well is one node: the canvas shows the window's end, hands and all."""
    g = G.build_graph(_views(ctx)[:1], _wire(
        ("shape.1", "scene.geometry"), ("scene", "composite.1.under"),
        ("hands.1", "scene.2.geometry"), ("scene.2", "composite.1.over"),
        ("composite.1", "output.1.image"), ("composite.1", "canvas.image"),
        nodes=({"kind": "scene", "instance": 2}, {"kind": "composite"})))
    end = g.nodes["output.1"].inputs["image"]
    assert g.canvas_end is end and end.inputs["image"] is g.nodes["composite.1"]
    assert g.nodes["composite.1"].inputs["over"] is g.nodes["scene.2"]
