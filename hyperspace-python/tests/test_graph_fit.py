"""GRAPH opens with every node in view, and every load brings them into view
again: framed in what the side pane leaves of the canvas, centred there,
never closer than the display's start zoom (Dillon, 2026-11-07)."""


import pytest
from imgui_bundle import imgui
from imgui_bundle import imgui_node_editor as ed
from test_ui_shell import build_rig, frame

from hyperspace import ui_graph

WIDE = (1600, 900)


def _visible(box, canvas, pane):
    """The screen rect, from the canvas's left, that `box` lands on when the
    editor fits it to `canvas` (the box's aspect is the canvas's)."""
    x0, y0, x1, y1 = box
    k = canvas[0] / (x1 - x0)
    assert k == pytest.approx(canvas[1] / (y1 - y0))
    return k, (lambda x, y: ((x - x0) * k, (y - y0) * k))


@pytest.mark.parametrize("content", [(0, 0, 2000, 400), (0, 0, 300, 900), (-50, 10, 950, 610)])
def test_the_box_puts_the_content_in_the_middle_of_whats_left_beside_the_pane(content):
    canvas, pane = (1500.0, 800.0), ("beside", 300.0)
    box = ui_graph.fit_box(content, canvas, pane, 10.0)
    _k, at = _visible(box, canvas, pane)
    (a, b), (c, d) = at(content[0], content[1]), at(content[2], content[3])
    assert 0 <= a + 1e-6 and c <= 1200 + 1e-6 and 0 <= b + 1e-6 and d <= 800 + 1e-6
    assert (a + c) / 2 == pytest.approx(600)            # the middle of the 1200 px left
    assert (b + d) / 2 == pytest.approx(400)


def test_the_box_under_a_band_and_never_closer_than_the_start_zoom():
    canvas = (1000.0, 900.0)
    box = ui_graph.fit_box((0, 0, 400, 100), canvas, ("below", 300.0), 10.0)
    _k, at = _visible(box, canvas, None)
    (a, b), (c, d) = at(0, 0), at(400, 100)
    assert (a + c) / 2 == pytest.approx(500) and (b + d) / 2 == pytest.approx(300)
    assert d <= 600 + 1e-6
    small = ui_graph.fit_box((0, 0, 50, 20), canvas, ("beside", 200.0), 1.3)
    k, _at = _visible(small, canvas, None)
    assert k == pytest.approx(1.3)                     # three nodes: not blown up


def _rects(monkeypatch) -> dict:
    """Each frame: every drawn node's screen rect, read while the editor draws."""
    seen: dict = {}
    real = ui_graph._moved

    def moved(panel, st, view):
        seen.clear()
        for n in view.nodes:
            if not ui_graph.drawn_node(st, n):
                continue
            k = ed.NodeId(ui_graph._id(st, "n:" + n.id))
            p, z = ed.get_node_position(k), ed.get_node_size(k)
            a, b = ed.canvas_to_screen(p), ed.canvas_to_screen(imgui.ImVec2(p.x + z.x, p.y + z.y))
            seen[n.id] = (a.x, a.y, b.x, b.y)
        return real(panel, st, view)
    monkeypatch.setattr(ui_graph, "_moved", moved)
    return seen


def test_off_in_the_rig_the_canvas_opens_as_measured(tmp_path):
    """`Panel.graph_fit` off (the canvas tests' rig): no fit asked at all."""
    with build_rig(tmp_path) as r:
        r.panel.desk = False
        imgui.get_io().display_size = imgui.ImVec2(*WIDE)
        for _ in range(3):
            frame(r.panel, "graph")
        assert "fit" not in ui_graph._state(r.panel)


