"""A cable in GRAPH's side pane: every control in reach, and still while it is dragged."""

import pytest
from imgui_bundle import imgui
from support.ui_shell import CONTROL_SIZE, build_rig
from ui_driver import Driver

from hyperspace import ui_client, ui_graph
from hyperspace.motion import Motion
from hyperspace.routing import Binding

KNOBS = {"spring": ("dur", "bounce"), "follow": ("atk", "rel")}


def pane(r, b, width):
    """One frame of the cable's controls in a pane `width` px wide."""
    imgui.new_frame()
    ui_client.frame(r.panel)
    r.panel._fine_frame()
    imgui.set_next_window_pos(imgui.ImVec2(10, 10))
    imgui.set_next_window_size(imgui.ImVec2(width, 700))
    imgui.begin("pane")
    ui_graph.route_rows(r.panel, [b])
    imgui.end()
    imgui.end_frame()


@pytest.mark.parametrize("width", (ui_graph.SIDE_MIN, ui_graph.SIDE_W))
@pytest.mark.parametrize("mode", KNOBS)
def test_a_cables_controls_fit_the_pane_and_none_covers_another(tmp_path, monkeypatch, mode, width):
    with build_rig(tmp_path) as r:
        imgui.get_io().display_size = imgui.ImVec2(*CONTROL_SIZE)
        b = r.router.table.add(Binding("lane@analyzer:1", "shape.1.bright", "push", 0.2, rest=0.4,
                                       motion=Motion(mode)))
        d = Driver(step=lambda: pane(r, b, width))
        d.record(monkeypatch.setattr)
        d.run(d.wait(3))
        rects = [d.rect(key) for key in ("depth", *KNOBS[mode], "rest")]
        assert all(x0 >= 10 and x1 <= 10 + width for x0, _y0, x1, _y1 in rects)
        for i, (ax0, ay0, ax1, ay1) in enumerate(rects):
            for bx0, by0, bx1, by1 in rects[i + 1:]:
                assert ax1 <= bx0 or bx1 <= ax0 or ay1 <= by0 or by1 <= ay0


def test_the_rest_holds_still_when_it_becomes_the_rows_own(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        imgui.get_io().display_size = imgui.ImVec2(*CONTROL_SIZE)
        b = r.router.table.add(Binding("lane@analyzer:1", "shape.1.bright", "push", 0.2))
        d = Driver(step=lambda: pane(r, b, ui_graph.SIDE_W))
        d.record(monkeypatch.setattr)
        d.run(d.wait(3))
        before = d.rect("rest")
        b.rest = 0.4
        d.run(d.wait(3))
        assert d.rect("rest") == before
