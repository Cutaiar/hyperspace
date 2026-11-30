"""<machine>/ui.json: read leniently, written atomically."""

from __future__ import annotations

import json

from imgui_bundle import imgui
from support.ui_pane import _click_view, _st

from hyperspace import ui_graph, ui_pane

from ._3 import pane  # noqa: F401


def test_a_bad_ui_json_reads_as_empty_and_a_failed_write_costs_only_the_memory(tmp_path):
    assert ui_pane.read_doc(tmp_path) == {}                            # no file
    (tmp_path / ui_pane.UI_FILE).write_text("[1, 2]")
    assert ui_pane.read_doc(tmp_path) == {}                            # not an object
    ui_pane.write_key(tmp_path / "missing" / "dir", "x", 1)            # no raise


def test_the_grip_writes_its_width_keeping_the_other_keys(pane):  # noqa: F811
    """A view click writes nothing and leaves an old fold file alone; the pane's column has no
    scroll range; a drag on the edge resizes it and persists the width beside the other keys."""
    r, d = pane
    machine = r.lib.machine
    old = {"pane": {"open": {"selection": True, "faces": True}}, "graph": {"side_w": 300}}
    (machine / ui_pane.UI_FILE).write_text(json.dumps(old))
    d.run(d.click("pane.loadable"), d.park(), _click_view(d, "analyzer"), d.wait(3))
    assert json.loads((machine / ui_pane.UI_FILE).read_text()) == old
    st = _st(r)
    d.run(d.click("pane.routing"), d.park(), d.wait(3))
    win = imgui.internal.find_window_by_name(st["pane_window"])
    assert win.scroll_max.y == 0
    (x, y), (_w, h) = st["details_rect"]
    io = imgui.get_io()
    side = st["side_w"]
    io.add_mouse_pos_event(x + ui_graph.GRIP_W / 2, y + h / 2)
    d.run(d.wait(1))
    io.add_mouse_button_event(0, True)
    d.run(d.wait(1))
    io.add_mouse_pos_event(x + ui_graph.GRIP_W / 2 - 40.0, y + h / 2)
    d.run(d.wait(1))
    assert st["side_drag"] and abs(st["side_w"] - (side + 40.0)) < 1e-6
    io.add_mouse_button_event(0, False)
    d.run(d.wait(2))
    assert not st["side_drag"] and ui_graph.read_side(machine) == side + 40.0
    doc = json.loads((machine / ui_pane.UI_FILE).read_text())
    assert doc["graph"]["side_w"] == side + 40.0 and doc["pane"] == old["pane"]
    ui_graph.write_side(machine, 400.0)
    doc = json.loads((machine / ui_pane.UI_FILE).read_text())
    assert doc["graph"]["side_w"] == 400.0 and doc["pane"] == old["pane"]
