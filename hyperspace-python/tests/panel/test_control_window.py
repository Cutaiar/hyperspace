"""CONTROLS pinned in the window beside the desk and pad; the imgui renderer."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest
from imgui_bundle import imgui
from support.local_client import local_client
from support.ui_shell import NARROW_CONTROL, build_rig, deck_of, frame, landed, rig  # noqa: F401
from support.wire import heard

from hyperspace import apc40, placement, ui, ui_client, ui_desk, ui_pad
from hyperspace.app import CONTROL_SIZE
from hyperspace.pads import layout
from hyperspace.ui import Panel

from ._5 import pad_frames

WINDOWS = [
    (placement.MIN_SIZE[0], 900),
    (400, 900),
    (ui.PANEL_W + 1, 900),
    NARROW_CONTROL,
    (1100, 900),
    CONTROL_SIZE,
    (1696, 900),
    (2932, 996),
    (1600, 400),
]
COLUMNS = [(True, False), (False, True), (True, True)]


def test_controls_fills_the_window_or_sits_right_of_the_column(tmp_path):
    with build_rig(tmp_path) as r:
        fresh = Panel(r.panel.control, r.panel.audio, registry=r.reg)
        local_client(fresh)
        fresh.view = r.view
        assert ui.PAGE_KEYS[fresh.page] == "graph" and not fresh.desk
        fresh.router = r.router
        imgui.new_frame()
        fresh.draw(1 / 60, 60.0)
        imgui.end_frame()
        win = imgui.internal.find_window_by_name("CONTROLS")
        assert (win.pos.x, win.pos.y, win.size.x, win.size.y) == (0, 0, 820, 820)
        assert win.window_rounding == 0 and win.window_border_size == 0
        fresh.close()

    for dw, dh in WINDOWS:
        display = (dw, dh)
        e = ui.EDGE
        # nothing in the column: the panel is the whole window, edge to edge
        assert ui.panel_rect(display) == (0, 0, dw, dh), display
        for desk, pad in COLUMNS:
            x, y, w, h = ui.panel_rect(display, desk, pad)
            assert x >= 0 and x + w == dw, (display, desk, pad, x, w)
            assert (y, h) == (0, dh), (display, desk, pad)
            assert w >= min(ui.PANEL_W, dw), (display, desk, pad, w)
            column = x - 2 * e
            assert column <= ui.COLUMN_MAX * (dw - 2 * e) + 1e-6, (display, desk, pad, column)
            if desk:
                assert ui_desk.room(display, x, None)[2] >= ui_desk.MIN_W
                assert ui_desk.room(display, None, None)[2] >= ui_desk.MIN_W
            if pad:
                px, py, pw, ph = ui_pad.room(display, x)
                assert (px, py) == (ui_pad.EDGE, ui_pad.EDGE) and pw >= ui_pad.MIN_W
                assert ph <= ui_pad.MAX_H * dh
    assert ui.panel_w((960, 900)) == ui.PANEL_W

    # the desk's room: left of the panel, never under MIN_W; the whole window with the panel
    # hidden; above the cheat sheet with the panel open, beside it with the panel hidden; a
    # layout unit never taller than it is wide
    room, E = ui_desk.room, ui_desk.EDGE
    display = tuple(float(v) for v in NARROW_CONTROL)
    panel_x = display[0] - ui.PANEL_W

    def unit(w, h):
        return ((w - 2 * ui_desk.PAD) / apc40.LAYOUT_W,
                (h - 2 * ui_desk.PAD - ui_desk.HEAD_H) / apc40.LAYOUT_H)
    x, y, w, h = room(display, panel_x, None)
    assert x == E and x + w == panel_x - E and w >= ui_desk.MIN_W
    assert y + h == display[1] - E and y >= E
    ux, uy = unit(w, h)
    assert uy <= ux + 1e-6 and ux < ui_desk.LABEL_UNIT
    x, y, w, h = room(display, None, None)
    assert (x, w) == (E, display[0] - 2 * E) and y == E and y + h == display[1] - E
    ux, uy = unit(w, h)
    assert uy <= ux + 1e-6 and ux >= ui_desk.LABEL_UNIT
    wide = (1512.0, 900.0)
    x, y, w, h = room(wide, wide[0] - ui.PANEL_W, None)
    assert unit(w, h)[0] >= ui_desk.LABEL_UNIT and x + w == wide[0] - ui.PANEL_W - E
    sheet = (372.0, 620.0)
    x, y, w, h = room(display, panel_x, sheet)
    assert x == E and y + h == display[1] - E - sheet[1] - ui_desk.GAP
    assert h >= ui_desk.MIN_H
    x, y, w, h = room(display, None, sheet)
    assert x == E + sheet[0] + ui_desk.GAP and x + w == display[0] - E
    assert y + h == display[1] - E
    ux, uy = unit(w, h)
    assert uy <= ux + 1e-6
    assert room(display, 100.0, None)[2] == ui_desk.MIN_W
    x, y, w, h = room((1600.0, 400.0), None, None)
    assert h == 400.0 - 2 * E and unit(w, h)[1] < unit(w, h)[0]

    # the pad's room: top-left, left of the panel, never over MAX_H of the display; the desk,
    # which grows up from the foot of the same column, starts under it
    panel_x = display[0] - ui.PANEL_W
    P = ui_pad.EDGE
    x, y, w, h = ui_pad.room(display, panel_x)
    assert (x, y) == (P, P) and x + w <= panel_x - P
    assert h <= ui_pad.MAX_H * display[1]
    _, _, w2, h2 = ui_pad.room(display, None)
    assert w2 > w and (w2 - 2 * ui_pad.PAD) / layout.LAYOUT_W >= ui_pad.LABEL_UNIT
    assert ui_pad.room(display, 100.0)[2] == ui_pad.MIN_W
    dy = ui_desk.room(display, None, None, h2)[1]
    assert dy >= P + h2 + ui_desk.GAP
    assert dy > ui_desk.room(display, None, None)[1]
    assert ui_desk.room(display, panel_x, None, h)[3] == ui_desk.room(display, panel_x, None)[3]


def test_closing_the_desk_or_pad_brings_a_hidden_panel_back(rig, monkeypatch):  # noqa: F811
    """The desk's × and the pad's × turn their diagram off; a hidden panel comes back with
    them unless the desk fills the window."""
    from ui_driver import Driver

    panel = rig.panel
    panel.open = False
    ui_desk._close(panel)
    assert not panel.desk
    assert panel.open

    panel.desk = False
    panel.pad_diagram = True
    imgui.get_io().display_size = imgui.ImVec2(*CONTROL_SIZE)
    d = Driver(step=lambda: frame(panel))
    d.record(monkeypatch.setattr)
    d.run(d.wait(2))
    _x0, y0, x1, _y1 = d.rect("pad.close")
    win = imgui.internal.find_window_by_name("##pad")
    assert win.pos.x + win.size.x - 40 < x1 <= win.pos.x + win.size.x and y0 < win.pos.y + 40
    d.run(d.click("pad.close"), d.park())
    assert not panel.pad_diagram
    assert panel.open
    # the panel hidden, no desk: closing the pad brings the panel back
    panel.pad_diagram = True
    panel.open = False
    ui_pad.close(panel)
    assert not panel.pad_diagram and panel.open
    # with the desk up, the desk fills the window: the panel stays hidden
    panel.pad_diagram = True
    panel.desk = True
    panel.open = False
    ui_pad.close(panel)
    assert not panel.pad_diagram and not panel.open


def test_the_desk_sits_under_the_pad(rig, monkeypatch):  # noqa: F811
    """Both up with the panel hidden: the desk is drawn under the pad,
    not over it."""
    imgui.get_io().display_size = imgui.ImVec2(*CONTROL_SIZE)
    rig.panel.pad_diagram = True
    rig.panel.open = False
    pad_rect = pad_frames(rig, monkeypatch)["rect"]
    desk = ui_desk._room(rig.panel)
    assert desk[1] >= pad_rect[1] + pad_rect[3] + ui_desk.GAP
    assert desk[1] + desk[3] <= CONTROL_SIZE[1] - ui_desk.EDGE
    assert {c.glyph for c in apc40.LAYOUT}      # the desk still has its own picture


@pytest.mark.parametrize("native", [True, False])
def test_the_renderer_draws_in_cpp_or_as_it_did(monkeypatch, native):
    from hyperspace import imgui_gl

    said = []
    monkeypatch.setattr(imgui_gl.imgui, "backends", NS(
        opengl3_new_frame=lambda: said.append("new"),
        opengl3_render_draw_data=lambda d: said.append("draw")))
    monkeypatch.setattr(imgui_gl.GlfwRenderer, "render", lambda self, d: said.append("python"))
    r = object.__new__(imgui_gl.ControlRenderer)
    r.native, r.io = native, NS(display_framebuffer_scale=(2.0, 2.0))
    r._update_textures = lambda: said.append("textures")
    r.render(NS(scale_clip_rects=lambda k: said.append(k)))
    # the clip rects are left in framebuffer pixels, after the draw: `replay.grab` reads them so
    assert said == (["textures", "new", "draw", (2.0, 2.0)] if native else ["python"])


def test_the_status_line_rates_are_whole_and_read_twice_a_second(rig):  # noqa: F811
    panel = rig.panel
    assert panel._rates(59.6, now=10.0) == ("60 FPS", "")
    assert panel._rates(71.2, now=10.0 + ui.FPS_HOLD_S - 0.01) == ("60 FPS", "")
    assert panel._rates(71.2, now=10.0 + ui.FPS_HOLD_S) == ("71 FPS", "")
    assert panel._rates(120.4, now=3.0) == ("120 FPS", "")      # a clock that went back reads again
    # the dream worker's own rate beside it, only while it is finishing steps
    worker = NS(stats=lambda: {"hz": 6.6})
    deck_of(panel).renderer = NS(fx=NS(dream_source=worker))
    landed(panel)       # a panel process reads the engine's rate a frame after it changes
    assert panel._rates(60.0, now=20.0) == ("60 FPS", "dream 7 FPS")
    worker.stats = lambda: {"hz": 0.0}
    landed(panel)
    assert panel._rates(60.0, now=30.0) == ("60 FPS", "")


def test_the_banner_says_the_render_watch_and_its_dismiss_lands_the_next_frame(rig):  # noqa: F811
    class Watch:
        def __init__(self):
            self.kept = ["output 2 is covered"]

        def alerts(self):
            return ["render stalled", *self.kept]

        @property
        def dismissible(self):
            return bool(self.kept)

        def dismiss(self):
            self.kept = []

    panel = rig.panel
    panel.render_watch, panel.dream_error = Watch(), "no dream worker"
    assert heard(ui_client.of(panel), panel.alerts) == ["render stalled", "output 2 is covered",
                                                        "no dream worker"]
    panel.dismiss_alerts()
    assert panel.alerts() == ["render stalled", "output 2 is covered"]   # the verb lands next frame
    frame(panel)
    assert panel.alerts() == ["render stalled"]                          # a live stall stays
