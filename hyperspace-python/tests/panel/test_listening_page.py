"""The listening tags and named inputs, the param menu's Listen to, and the
dashed cable of a match on GRAPH."""

from __future__ import annotations

import itertools
import math

import pytest
from imgui_bundle import imgui
from support.ui_shell import answered, frame
from support.ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture
from support.wire import heard
from ui_driver import Driver

from hyperspace import ui, ui_client, ui_fields, ui_graph, ui_kit, ui_menu, ui_routing
from hyperspace.listening import Tag

BRIGHT = "shape.1.bright"


@pytest.fixture()
def rig(shell_rig):  # noqa: F811
    shell_rig.router.table.set_routes([])
    return shell_rig


def _menu(panel, pid=BRIGHT):
    m = ui_menu.Menu("t")
    panel_view = panel._view_of(pid)
    ui_routing.listen_menu(panel, panel_view, m)
    return m


def test_a_nodes_panel_lists_the_tags_on_its_params(rig, monkeypatch):
    rig.router.table.set_tags([Tag(BRIGHT, "audio:bass"), Tag("gone.1.y", "tempo")])
    frame(rig.panel, "graph")
    read = ui_routing.table_read(rig.panel)
    assert [r["param"] for r in read["listens"]] == [BRIGHT, "gone.1.y"]
    assert [i["id"] for i in read["inputs"]][:2] == ["sub", "bass"]
    drawn = []
    real = ui_routing._listen_row
    monkeypatch.setattr(ui_routing, "_listen_row",
                        lambda p, r, c: drawn.append(r["param"]) or real(p, r, c))
    imgui.new_frame()
    imgui.begin("side")
    ui_routing.listens_block(rig.panel, {BRIGHT})       # the shape node's params
    ui_routing.inputs_block(rig.panel)
    imgui.end()
    imgui.end_frame()
    assert drawn == [BRIGHT]
    assert any("gone.1.y" in n for n in ui_routing.load_notes(rig.panel))


@pytest.fixture()
def turned(rig, monkeypatch):
    """The listening block with one tag at depth 0.5: a driver over it, and the tag's depth."""
    rig.router.table.set_tags([Tag(BRIGHT, "audio:bass", depth=0.5)])
    d = Driver(step=lambda: _block(rig.panel))
    d.record(monkeypatch.setattr)
    d.run(d.wait(2))
    return d, lambda: rig.router.table.tags[0].depth


def test_a_tags_depth_turns_as_a_knob_does(turned):
    d, depth = turned
    d.run(d.turn("depth", 25, frames=10), d.park(), d.wait(2))
    plain = depth() - 0.5
    assert plain == pytest.approx(2 * 25 / ui.KNOB_THROW, abs=0.02)
    d.run(d.turn("depth", -25, frames=10, fine=True), d.park(), d.wait(2))
    assert depth() == pytest.approx(0.5 + plain * (1 - ui.FINE), abs=0.005)
    d.run(d.turn("depth", -400, frames=20), d.park(), d.wait(2))
    assert depth() == -1.0


def test_a_tags_depth_lands_on_zero_and_a_double_click_goes_there(turned):
    d, depth = turned
    d.run(d.turn("depth", -52, frames=26), d.park(), d.wait(40))
    assert depth() == 0.0
    d.run(d.enter("depth", 0.8), d.park(), d.wait(40), d.double_click("depth"), d.park(), d.wait(2))
    assert depth() == 0.0


def test_a_tags_depth_can_be_typed(turned):
    d, depth = turned
    d.run(d.enter("depth", -0.37), d.park(), d.wait(2))
    assert depth() == pytest.approx(-0.37)


@pytest.mark.parametrize("fine", [False, True])
def test_a_depth_typed_past_the_throw_turns_from_where_it_is(turned, fine):
    d, depth = turned
    rate = 2 / ui.KNOB_THROW * (ui.FINE if fine else 1.0)
    d.run(d.enter("depth", 1.5), d.park(), d.wait(2))
    d.run(d.turn("depth", 10, frames=5, fine=fine), d.park(), d.wait(40))   # (no double-click)
    assert depth() == pytest.approx(1.5)               # no further out
    d.run(d.turn("depth", -10, frames=5, fine=fine), d.park(), d.wait(2))
    assert depth() == pytest.approx(1.5 - 10 * rate, abs=0.2 * 10 * rate)


def test_a_tags_row_keeps_pin_and_its_cross_inside_the_pane(turned, rig, monkeypatch):
    d, _depth = turned
    edges, real = [], ui_routing._listen_row

    def row(*a):
        left = imgui.get_cursor_screen_pos()
        right = left.x + imgui.get_content_region_avail().x
        real(*a)
        edges.append((left.x, left.y, right, imgui.get_cursor_screen_pos().y))
    monkeypatch.setattr(ui_routing, "_listen_row", row)
    chips, chip = {}, ui.chip

    def noted(label, *a, **k):
        got = chip(label, *a, **k)
        chips[label] = imgui.get_item_rect_max().x
        return got
    monkeypatch.setattr(ui, "chip", noted)
    rig.router.table.set_tags([Tag(BRIGHT, "audio:bass"), Tag("shape.1.scale", "audio:mid")])
    d.run(d.wait(2))
    (x0, y0, x1, y1), (bx0, by0, _bx1, _by1) = edges[-2:]
    assert x0 < chips["Pin"] < chips["×"] <= x1
    h = 2 * (ui.KNOB_R + ui.KNOB_MARGIN) + 2 * ui_fields.head_h()
    assert y0 + h <= y1 <= by0 and bx0 == x0           # the next row starts under the knob


def test_an_amount_being_typed_is_drawn_over_the_source_picker(turned, monkeypatch):
    d, _depth = turned
    drawn, combo, entry = [], imgui.begin_combo, imgui.internal.temp_input_text
    monkeypatch.setattr(imgui, "begin_combo", lambda *a: (drawn.append(a[0]), combo(*a))[1])
    monkeypatch.setattr(imgui.internal, "temp_input_text",
                        lambda *a: (drawn.append("typing"), entry(*a))[1])
    d.run(d.move("depth"))
    imgui.get_io().add_key_event(d.ctrl, True)
    d.run(d.wait(1), d.press(True), d.press(False))
    imgui.get_io().add_key_event(d.ctrl, False)
    drawn.clear()
    d.run(d.wait(1))
    assert drawn.index("##to") < drawn.index("typing")


@pytest.mark.parametrize("kit", [True, False])
def test_a_tags_name_can_be_read_in_the_narrowest_pane(rig, monkeypatch, kit):
    """With the kit's knob beside it, and with the stock slider under it."""
    if not kit:
        monkeypatch.setattr(ui_kit, "ready", lambda: False)
    rig.router.table.set_tags([Tag(BRIGHT, "audio:bass")])
    said, text = [], imgui.text_disabled
    monkeypatch.setattr(imgui, "text_disabled", lambda s: (said.append(s), text(s))[1])
    d = Driver(step=lambda: _block(rig.panel, ui_graph.SIDE_MIN))
    d.record(monkeypatch.setattr)
    d.run(d.wait(3))
    assert any(s.startswith("Bright") for s in said)        # cut to fit, not to an ellipsis
    assert d.rect("depth")[2] <= 10 + ui_graph.SIDE_MIN


def _block(panel, width=400):
    """One frame of the listening block in a pane `width` wide."""
    imgui.new_frame()
    ui_client.frame(panel)
    panel._fine_frame()
    imgui.set_next_window_pos(imgui.ImVec2(10, 10))
    imgui.set_next_window_size(imgui.ImVec2(width, 700))
    imgui.begin("pane")
    ui_routing.listens_block(panel, {t["param"] for t in ui_routing.table_read(panel)["listens"]})
    imgui.end()
    imgui.end_frame()


def test_listen_to_offers_every_choice_and_a_pick_tags_the_param(rig):
    frame(rig.panel, "graph")
    m = heard(ui_client.of(rig.panel), lambda: _menu(rig.panel))
    assert m.labels()
    m.choose(ui_routing.LISTEN_TO, "audio: bass")
    ui_client.frame(rig.panel)
    frame(rig.panel, "graph")
    assert [(t.param, t.to) for t in rig.router.table.tags] == [(BRIGHT, "audio:bass")]
    m = heard(ui_client.of(rig.panel), lambda: _menu(rig.panel))
    assert m.row(ui_routing.LISTEN_TO, "audio: bass").checked
    m.choose(ui_routing.LISTEN_TO, ui_routing.UNLISTEN_WORDS)
    ui_client.frame(rig.panel)
    assert rig.router.table.tags == ()


def test_no_listen_to_on_a_param_no_route_may_drive(rig):
    frame(rig.panel, "graph")
    assert _menu(rig.panel, "output.dim").labels() == []


def test_a_match_is_drawn_dashed_and_pinned_from_its_cable(rig):
    rig.router.table.set_tags([Tag(BRIGHT, "tempo:beat")])
    frame(rig.panel, "graph")
    frame(rig.panel, "graph")
    st = ui_graph._state(rig.panel)
    (c,) = [c for c in st["view"].cables if c.kind == "listen"]
    m = ui_menu.Menu("cable")
    ui_graph._cable_menu(rig.panel, st["view"], c, None, m)
    assert ui_routing.PIN_WORDS in m.labels()
    answered(rig.panel, ui_routing.pin(rig.panel, BRIGHT))
    assert [b.source for b in rig.router.table.routes()] == ["tempo.clock:beat"]


def test_dashes_cover_the_wire_in_even_runs():
    runs = ui_graph.dashes([(0.0, 0.0), (10.0, 0.0), (10.0, 30.0)], on=4.0, off=2.0)
    lengths = [sum(math.dist(p, q) for p, q in itertools.pairwise(r)) for r in runs]
    assert lengths[:-1] == pytest.approx([4.0] * (len(runs) - 1)) and 0 < lengths[-1] <= 4.0
    assert runs[0][0] == (0.0, 0.0) and len(runs) == 7
    assert ui_graph.dashes([]) == []
