"""A cable in GRAPH's side pane: every control in reach, and still while it is dragged."""

import pytest
from imgui_bundle import imgui
from support.ui_shell import CONTROL_SIZE, build_rig
from ui_driver import Driver

from hyperspace import ui_client, ui_graph, ui_routing
from hyperspace.motion import Motion
from hyperspace.routing import Binding
from panel._1 import open_set_up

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
        open_set_up(r, b)
        d = Driver(step=lambda: pane(r, b, width))
        d.record(monkeypatch.setattr)
        d.run(d.wait(3))
        rects = [d.rect(key) for key in ("depth", *KNOBS[mode], "rest")]
        assert all(x0 >= 10 and x1 <= 10 + width for x0, _y0, x1, _y1 in rects)
        assert all(y1 - y0 == x1 - x0 for x0, y0, x1, y1 in rects)        # knobs, not tracks
        for i, (ax0, ay0, ax1, ay1) in enumerate(rects):
            for bx0, by0, bx1, by1 in rects[i + 1:]:
                assert ax1 <= bx0 or bx1 <= ax0 or ay1 <= by0 or by1 <= ay0


def test_the_set_up_is_folded_and_says_what_is_set_in_it(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        imgui.get_io().display_size = imgui.ImVec2(*CONTROL_SIZE)
        b = r.router.table.add(Binding("lane@analyzer:1", "shape.1.bright", "push", 0.2, rest=0.4))
        d = Driver(step=lambda: pane(r, b, ui_graph.SIDE_W))
        d.record(monkeypatch.setattr)
        d.run(d.wait(3))
        assert "rest" not in d.rects and "depth" in d.rects
        row = next(x for x in ui_routing.table_read(r.panel)["routes"] if x["target"] == b.target)
        assert ui_routing._set_up_words(row) == "rest 0.40"
        d.run(d.click("section.cable.set-up"), d.wait(2))
        assert "rest" in d.rects


def type_over(d, key, text):
    """Ctrl+click the knob `key` and type `text`."""
    io = imgui.get_io()
    d.run(d.move(key))
    io.add_key_event(imgui.Key.mod_ctrl, True)
    d.run(d.wait(1), d.press(True), d.press(False))
    io.add_key_event(imgui.Key.mod_ctrl, False)
    d.run(d.wait(2), d.type(text), d.wait(2))
    io.add_key_event(imgui.Key.enter, True)
    d.run(d.wait(1))
    io.add_key_event(imgui.Key.enter, False)
    d.run(d.wait(2))


def test_a_rest_typed_past_its_range_lands_on_the_end(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        imgui.get_io().display_size = imgui.ImVec2(*CONTROL_SIZE)
        b = r.router.table.add(Binding("lane@analyzer:1", "shape.1.bright", "push", 0.2, rest=0.4))
        open_set_up(r, b)
        d = Driver(step=lambda: pane(r, b, ui_graph.SIDE_W))
        d.record(monkeypatch.setattr)
        d.run(d.wait(3))
        type_over(d, "rest", "1.2")
        assert b.rest == 1.0


def test_typing_over_the_amount_and_a_double_click_set_it(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        imgui.get_io().display_size = imgui.ImVec2(*CONTROL_SIZE)
        b = r.router.table.add(Binding("lane@analyzer:1", "shape.1.bright", "push", 0.2))
        d = Driver(step=lambda: pane(r, b, ui_graph.SIDE_W))
        d.record(monkeypatch.setattr)
        d.run(d.wait(3))
        type_over(d, "depth", "-1.5")
        assert b.value == pytest.approx(-1.5)        # past the turn's end: typed is as typed
        d.run(d.move("depth"), d.press(True), d.wait(1), d.press(False), d.wait(1), d.press(True),
              d.wait(1), d.press(False), d.wait(2))
        assert b.value == 0.0
