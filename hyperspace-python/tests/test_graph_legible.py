"""Plan 28 N7 — a legible graph: collapsed by default, one wire per node
pair, GRAPH takes the routes.

The owner's decisions of 2026-10-20: every node starts collapsed (its
title and at most five short lines, nothing per port); one wire between
two nodes while either end is collapsed, however many params are mapped
between them, the real cables appearing when both ends are expanded; and
the GRAPH page takes over the routes and the modifiers from ROUTING,
whose desk, macros, meta controller and sinks stay where they are.

Headless, on the harness N2 and N3 used: the shell's rig
(tests/test_ui_shell.py), a render graph built by
`graph.default_graph`, the APC40 as a real `devices.MidiDevice` over a
stand-in adapter (tests/test_graphview_devices.py), and the page drawn
for real on `imgui_node_editor`. No loadable patch is edited or added."""

import json

import pytest
from imgui_bundle import imgui_node_editor as ed
from test_graphview import _in_editor
from test_ui_shell import frame
from test_ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture

from hyperspace import graphview, ui_graph, ui_pane

DT = 1 / 60


@pytest.fixture()
def rig(shell_rig):  # noqa: F811
    return shell_rig


def link(st, name):
    """What a click on a drawn wire does: select it."""
    return lambda: ed.select_link(ed.LinkId(ui_graph._id(st, "c:" + name)))


# ---------------------------------------------------------------- collapsed by default


def test_t_has_no_row_so_it_changes_nothing_on_the_output(rig):
    """`app.Keys` polls the control window for every row whenever imgui is
    not typing: a key with a row would tidy and move the look in one press.
    T left the overlay for this (`routing.RETIRED_KEY_ROWS`)."""
    from hyperspace import routing

    taken = {b.source.removeprefix("key:") for b in routing.keymap()}
    for key in (ui_graph.KEY, ui_graph.FIT_KEY):
        assert key not in taken
        assert not any(k.endswith(f"+{key}") for k in taken)


def hands(router, energy):
    """A hands device's feed, as far as the right hand's energy goes."""
    if "hand" not in router.names:
        router.names["hand"] = {"right.energy": 0}
        router.labels["hand"] = ["R energy"]
    router.feed("hand", None if energy is None else [energy])


def drop(rig, monkeypatch, a: str, b: str) -> dict:
    """One frame of the page with the widget reporting a cable dragged from
    pin `a` and let go on pin `b` (what `_create` sees). Returns what the
    drag said: accepted / rejected, its tooltip."""
    st = ui_graph._state(rig.panel)
    got = {"accepted": 0, "rejected": 0, "tip": None}
    pins = (ui_graph._id(st, a), ui_graph._id(st, b))
    with monkeypatch.context() as m:
        m.setattr(ed, "begin_create", lambda *x, **k: True)
        m.setattr(ed, "end_create", lambda: None)
        m.setattr(ui_graph, "new_link", lambda: pins)
        m.setattr(ed, "accept_new_item",
                  lambda *x: got.__setitem__("accepted", got["accepted"] + 1) or True)
        m.setattr(ed, "reject_new_item",
                  lambda *x: got.__setitem__("rejected", got["rejected"] + 1))
        m.setattr(ui_graph, "_drag_tip", lambda w: got.__setitem__("tip", w))
        frame(rig.panel, "graph")
    return got


def picked(st, pin):
    """The stub's picker is open (`st["land"]`) and offers `pin`; its source."""
    held = st["land"]
    assert held is not None, "no picker opened"
    ok = {p for p, _, _, why in held["choices"] if why is None}
    assert pin in ok, (pin, sorted(ok))
    return held["fixed"]


# ---------------------------------------------------------------- plan 33 T6: one selection


# ---------------------------------------------------------------- the owner, 2026-10-24: a node's controls

def pick(rig, st, nid):
    """Select node `nid` as a click on the canvas does — its area's idle
    line opened first if it sits there — and draw the page twice (the side
    panel reads last frame's selection)."""
    n = st["view"].node(nid)
    if n.idle:
        st.setdefault("idle_open", set()).add(n.area)
        frame(rig.panel, "graph")
    _in_editor(rig, lambda: (ed.clear_selection(),
                             ed.select_node(ed.NodeId(ui_graph._id(st, "n:" + nid)))))
    frame(rig.panel, "graph")
    frame(rig.panel, "graph")
    sel = ui_graph._selection(st, st["view"])
    assert sel is not None and sel[1].id == nid
    return sel[1]


def test_the_side_column_width_is_clamped_and_this_macs(tmp_path):
    """The owner (2026-10-27): the details column must be resizable. Its
    width is held between `SIDE_MIN` and what leaves `CANVAS_MIN` of canvas,
    laid out by `details_rect`, and remembered per Mac in ``ui.json`` —
    a missing, broken or wrong-typed file is no width at all, and a write
    keeps whatever else the file holds."""
    assert ui_graph.side_width(ui_graph.SIDE_W, 1000.0) == ui_graph.SIDE_W
    assert ui_graph.side_width(100.0, 1000.0) == ui_graph.SIDE_MIN
    assert ui_graph.side_width(900.0, 1000.0) == 1000.0 - ui_graph.CANVAS_MIN
    assert ui_graph.side_width(900.0, 300.0) == ui_graph.SIDE_MIN     # never under the minimum
    pos, size = ui_graph.details_rect((10.0, 20.0), (1000.0, 600.0), wide=True, side_w=460.0)
    assert (pos, size) == ((10.0 + 1000.0 - 460.0, 20.0), (460.0, 600.0))
    assert ui_graph.read_side(tmp_path) is None                        # no file
    (tmp_path / ui_pane.UI_FILE).write_text("{not json")
    assert ui_graph.read_side(tmp_path) is None                        # a broken one
    (tmp_path / ui_pane.UI_FILE).write_text('{"graph": {"side_w": "wide"}, "other": 1}')
    assert ui_graph.read_side(tmp_path) is None                        # not a number
    ui_graph.write_side(tmp_path, 460.25)
    assert ui_graph.read_side(tmp_path) == 460.2                       # rounded to a tenth
    doc = json.loads((tmp_path / ui_pane.UI_FILE).read_text())
    assert doc["other"] == 1 and doc["graph"]["side_w"] == 460.2       # the rest kept
    ui_graph.write_side(tmp_path / "missing" / "dir", 300.0)           # a failed write: no raise


# ---------------------------------------------------------------- pin hit targets (2026-10-31)

def test_a_pins_hit_target_is_finger_sized_at_any_zoom():
    """The show of 2026-10-30: a cable's drag targets were far too small
    zoomed out. A pin's hit rect is never under `MIN_PX` on screen: its
    drawn square zoomed well in, `MIN_PX` × the zoom otherwise, held to its
    row down and to the pins beside it across — never under the square
    even when those are smaller."""
    PIN, ROW, px = ui_graph.PIN, graphview.ROW_H, ui_graph.MIN_PX
    assert px > PIN                          # (so even zoom 1 grows the square)
    pitch = PIN + 8.0                        # base / mod / depth, an item_spacing apart
    assert ui_graph.pin_hit_size(PIN / px, ROW, pitch) == (PIN, PIN)   # zoomed in: the square
    assert ui_graph.pin_hit_size(0.25, ROW, pitch) == (PIN, PIN)
    assert ui_graph.pin_hit_size(1.0, ROW, pitch) == (pitch, px)       # 22 px: across, the pins touch
    assert ui_graph.pin_hit_size(1.5, ROW, pitch) == (pitch, min(px * 1.5, ROW))
    assert ui_graph.pin_hit_size(4.0, ROW, pitch) == (pitch, ROW)
    reach, head = ui_graph.STUB_REACH, graphview.HEAD_H
    assert ui_graph.pin_hit_size(4.0, head, reach) == (reach, head)
    assert reach > 2 * PIN and head > ROW   # a stub's room: outward and the title line
    for zoom in (0.25, 1.0, 2.0, 4.0, 8.0):
        w, h = ui_graph.pin_hit_size(zoom, ROW, pitch)
        assert PIN <= w <= pitch and PIN <= h <= ROW
        assert w >= min(px * zoom, pitch) and h >= min(px * zoom, ROW)
    assert ui_graph.pin_hit_size(4.0, 6.0, 6.0) == (PIN, PIN)      # never under the square


