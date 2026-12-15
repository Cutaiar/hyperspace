"""<machine>/ui.json: read leniently, written atomically."""

from __future__ import annotations

import json

from imgui_bundle import imgui
from support.ui_pane import _click_view, _st

from hyperspace import ui_graph, ui_nav, ui_pane

from ._3 import SLID, pane, pane_rig  # noqa: F401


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
    d.run(d.click("pane.loadable"), d.park(), _click_view(d, "hands"), d.wait(3))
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


def test_the_panes_button_shuts_and_opens_it_and_this_mac_keeps_which(pane):  # noqa: F811
    """A click on the pane's button shuts it: no body draws, the canvas is all the page's, the
    button stays where it was. The state is written beside the width, and a second click undoes
    both."""
    r, d = pane
    machine, st = r.lib.machine, _st(r)
    (machine / ui_pane.UI_FILE).write_text(json.dumps({"graph": {"side_w": 300}}))
    assert ui_nav.value(r.panel, "ui.side") and st["pane_drawn"]
    (_x, _y), (w, h) = st["details_rect"]
    where = d.rect(ui_graph.TOGGLE_ID)
    d.run(d.click(ui_graph.TOGGLE_ID), d.park(), d.wait(SLID))
    assert not ui_nav.value(r.panel, "ui.side") and st["pane_drawn"] == []
    assert st["pane_takes"] == ("beside", 0.0)
    (_x, _y), (sw, sh) = st["details_rect"]
    assert sw < w and sh < h and d.rect(ui_graph.TOGGLE_ID) == where
    assert json.loads((machine / ui_pane.UI_FILE).read_text())["graph"] == {
        "side_w": 300, "side_open": False}
    d.run(d.click(ui_graph.TOGGLE_ID), d.park(), d.wait(SLID))
    assert ui_nav.value(r.panel, "ui.side") and st["pane_drawn"]
    assert st["details_rect"][1] == (w, h)
    assert ui_graph.read_open(machine) is True and ui_graph.read_side(machine) == 300


def test_a_pane_left_shut_opens_shut(tmp_path, monkeypatch):
    """`graph.side_open` false in this Mac's ui.json: the panel's first draws have the pane
    shut; a value that is no true or false reads as none kept."""
    with pane_rig(tmp_path, monkeypatch) as (r, d):
        machine = r.lib.machine
        ui_graph.write_open(machine, False)
        ui_graph.write_side(machine, 280.0)
        st = _st(r)
        st["side_w"] = st["side_read"] = None          # as a launch reads it
        d.run(d.wait(2))
        assert not ui_nav.value(r.panel, "ui.side") and st["side_w"] == 280.0
        assert st["pane_drawn"] == []
        (machine / ui_pane.UI_FILE).write_text(json.dumps({"graph": {"side_open": "no"}}))
        assert ui_graph.read_open(machine) is None
