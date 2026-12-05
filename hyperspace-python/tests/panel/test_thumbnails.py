"""Pictures on GRAPH: a thumbnail is wanted only for a node drawn and on screen, and asking for
it moves no output pixel."""

from __future__ import annotations

import pytest
from support.ui_shell import rig as shell_rig  # noqa: F401

from hyperspace import graphview, ui_graph
from hyperspace.graphview import MASK_PIC
from hyperspace.view import SHAPE, ShapeState

from ._3 import segment_page


def test_only_drawn_on_screen_picture_nodes_want_a_thumbnail(shell_rig):  # noqa: F811
    st = segment_page(shell_rig)
    view = st["view"]
    n = view.node("render:segment.1")
    assert n.thumb == MASK_PIC and ui_graph.thumb_name(n) == "segment.1"

    def wants(where=lambda nid: ((0.0, 0.0), (10.0, 10.0))):
        st["seen_rect"] = ((0.0, 0.0), (1000.0, 1000.0))
        return ui_graph.thumb_wants(st, view, where)

    # every picture node the page draws wants one: a segment's mask under its render node's name
    drawn = {ui_graph.thumb_name(v) for v in view.nodes
             if v.thumb is not None and not ui_graph.by_preview(v) and ui_graph.drawn_node(st, v)}
    assert "segment.1" in drawn and wants() == {
        name: ui_graph.thumb_how(st, next(v for v in view.nodes if ui_graph.thumb_name(v) == name
                                          and v.thumb is not None))
        for name in drawn}
    assert wants()["segment.1"] == MASK_PIC
    st["seen_rect"] = None                                  # no screen yet: every drawn one
    want = ui_graph.thumb_wants(st, view, lambda nid: ((0.0, 0.0), (10.0, 10.0)))
    assert want["segment.1"] == MASK_PIC

    # collapsed or expanded, it is still drawn as a picture and still wanted
    for opened in (set(), {"render:segment.1"}):
        st["open"] = opened
        assert wants()["segment.1"] == MASK_PIC
    st["open"] = set()

    # a node off screen, or hidden by the preset-only view, is not wanted
    assert wants(lambda nid: ((5000.0, 5000.0), (10.0, 10.0))) == {}
    assert "segment.1" not in wants(lambda nid: ((5000.0, 5000.0), (10.0, 10.0)))
    st["hide"] = {"render:segment.1"}
    assert "segment.1" not in wants()
    st["hide"] = set()
    assert "segment.1" in wants()

    # on screen is any overlap; touching is none
    rect = ((0.0, 0.0), (100.0, 100.0))
    assert ui_graph.on_screen(rect, (90.0, 90.0), (50.0, 50.0))
    assert not ui_graph.on_screen(rect, (100.0, 0.0), (50.0, 50.0))
    assert not ui_graph.on_screen(rect, (-60.0, 10.0), (50.0, 50.0))
    assert not ui_graph.on_screen(rect, (-50.0, 10.0), (50.0, 50.0))
    assert not ui_graph.on_screen(rect, (10.0, 100.0), (50.0, 50.0))
    assert ui_graph.on_screen(rect, (-40.0, -40.0), (200.0, 200.0))


def test_a_pin_shows_its_own_picture(shell_rig):  # noqa: F811
    # a segment's fg and bg pins are pictures; its mask, a scene and a depth are not
    view = segment_page(shell_rig)["view"]
    assert graphview.pin_picture(view, "rout:segment.1.fg") == "segment.1.fg"
    assert graphview.pin_picture(view, "rout:segment.2.bg") == "segment.2.bg"
    assert graphview.pin_picture(view, "rout:segment.1.mask") is None    # a mask, not a picture
    assert graphview.pin_picture(view, "rout:scene") is None
    assert graphview.pin_picture(view, "rout:scene.depth") is None

    # a folded group's thumbnail is its last picture outlet's: `view.pins` gives
    # `segment.fg`'s owner, whose thumbnail is the matte; the pin's own node makes the picture
    st = segment_page(shell_rig, [{"id": "group.1", "name": "cut.1", "open": False,
                                   "nodes": ["render:segment.1"]}])
    view = st["view"]
    (g,) = view.groups
    assert g.thumb == "render:segment.1" and g.thumb_pin == "segment.1.fg"
    n = graphview.group_picture(view, g)
    assert ui_graph.thumb_name(n) == "segment.1.fg" and n.thumb == graphview.PICTURE
    st["seen_rect"] = None
    want = ui_graph.thumb_wants(st, view, lambda nid: ((0.0, 0.0), (10.0, 10.0)))
    assert want["segment.1.fg"] == graphview.PICTURE and "segment.1" not in want


@pytest.mark.slow
def test_drawing_swatches_moves_no_output_pixel():
    moderngl = pytest.importorskip("moderngl")
    import numpy as np

    from hyperspace.render import N_PATTERNS, SWATCH, SWATCH_HOLD, Renderer
    from hyperspace.view import ViewState
    try:
        ctx = moderngl.create_context(standalone=True)
    except Exception as e:  # noqa: BLE001 — any GL failure means skip
        pytest.skip(f"no standalone GL context available: {e}")
    try:
        r = Renderer(ctx)
        fbo = ctx.framebuffer(color_attachments=[ctx.renderbuffer((160, 120))])
        s = ViewState(pattern=1, nodes={SHAPE: ShapeState(form=3, faces=True)})

        def frame(t):
            fbo.use()
            ctx.viewport = (0, 0, 160, 120)
            r.draw(s, 160, 120, t_now=t)
            assert ctx.fbo.glo == fbo.glo and tuple(ctx.viewport) == (0, 0, 160, 120)
            return np.frombuffer(fbo.read(components=3), np.uint8).copy()

        before = [frame(1.0 + k / 60) for k in range(N_PATTERNS)]
        assert all(r.swatch(k) is None for k in range(N_PATTERNS))     # nobody asked
        r = Renderer(ctx)                               # a fresh clock: the same frames
        r.want_swatches()
        after = [frame(1.0 + k / 60) for k in range(N_PATTERNS)]
        assert [np.array_equal(a, b) for a, b in zip(before, after, strict=True)] == [True] * N_PATTERNS
        assert r.swatch_error == ""
        for k in range(N_PATTERNS):
            tex = r.swatch(k)
            assert tex is not None and tex.size == (SWATCH, SWATCH)
        hot = np.frombuffer(r.swatch(5).read(), np.uint8).reshape(SWATCH, SWATCH, 4)
        assert hot[..., 3].min() == 255 and hot[..., :3].max() > 40    # opaque, lit
        for k in range(SWATCH_HOLD + 1):                # the page went away: they stop
            frame(2.0 + k / 60)
        n = r._swatch_next
        frame(3.0)
        assert r._swatch_next == n
    finally:
        ctx.release()
