"""The panel's settings on this Mac: its namespace of the machine store."""

from __future__ import annotations

import json

from imgui_bundle import imgui
from support.ui_pane import _click_view, _st

from hyperspace import machinestore, ui_graph, ui_nav, ui_pane

from ._3 import SLID, pane, pane_rig  # noqa: F401


def _put(machine, panel: dict) -> None:
    """The store with `panel` as the whole of the panel's namespace."""
    (machine / machinestore.FILE).write_text(json.dumps(
        {"schema": machinestore.SCHEMA, machinestore.PANEL: panel}))


def _panel(machine) -> dict:
    return json.loads((machine / machinestore.FILE).read_text())[machinestore.PANEL]


def test_no_settings_read_as_empty_and_a_failed_write_costs_only_the_memory(tmp_path, capsys):
    assert ui_pane.read_doc(tmp_path) == {}                            # no file
    (tmp_path / machinestore.FILE).write_text("[1, 2]")
    assert ui_pane.read_doc(tmp_path) == {}                            # not an object
    (tmp_path / "taken").write_text("")
    ui_pane.write_key(tmp_path / "taken", "x", 1)                      # no folder to write in: no raise
    assert "panel: machine.json not written" in capsys.readouterr().err


def test_the_grip_writes_its_width_keeping_the_other_keys(pane):  # noqa: F811
    """A view click writes nothing; the pane's column has no
    scroll range; a drag on the edge resizes it and persists the width beside the other keys."""
    r, d = pane
    machine = r.lib.machine
    old = {"other": {"kept": True}, "graph": {"side_w": 300}}
    _put(machine, old)
    d.run(d.click("pane.loadable"), d.park(), _click_view(d, "hands"), d.wait(3))
    assert _panel(machine) == old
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
    doc = _panel(machine)
    assert doc["graph"]["side_w"] == side + 40.0 and doc["other"] == old["other"]
    ui_graph.write_side(machine, 400.0)
    doc = _panel(machine)
    assert doc["graph"]["side_w"] == 400.0 and doc["other"] == old["other"]


def test_the_panes_button_shuts_and_opens_it_and_this_mac_keeps_which(pane):  # noqa: F811
    """A click on the pane's button shuts it: no body draws, the canvas is all the page's, the
    button stays where it was. The state is written beside the width, and a second click undoes
    both."""
    r, d = pane
    machine, st = r.lib.machine, _st(r)
    _put(machine, {"graph": {"side_w": 300}})
    assert ui_nav.value(r.panel, "ui.side") and st["pane_drawn"]
    (_x, _y), (w, h) = st["details_rect"]
    where = d.rect(ui_graph.TOGGLE_ID)
    d.run(d.click(ui_graph.TOGGLE_ID), d.park(), d.wait(SLID))
    assert not ui_nav.value(r.panel, "ui.side") and st["pane_drawn"] == []
    assert st["pane_takes"] == ("beside", 0.0)
    (_x, _y), (sw, sh) = st["details_rect"]
    assert sw < w and sh < h and d.rect(ui_graph.TOGGLE_ID) == where
    assert _panel(machine)["graph"] == {
        "side_w": 300, "side_open": False}
    d.run(d.click(ui_graph.TOGGLE_ID), d.park(), d.wait(SLID))
    assert ui_nav.value(r.panel, "ui.side") and st["pane_drawn"]
    assert st["details_rect"][1] == (w, h)
    assert ui_graph.read_open(machine) is True and ui_graph.read_side(machine) == 300


def test_a_pane_left_shut_opens_shut(tmp_path, monkeypatch):
    """`graph.side_open` false in this Mac's panel settings: the panel's first draws have the pane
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
        _put(machine, {"graph": {"side_open": "no"}})
        assert ui_graph.read_open(machine) is None
