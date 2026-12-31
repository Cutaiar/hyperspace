# ruff: noqa: F811 -- `rig` is the headless panel fixture, taken as each test's argument
"""The ribbon under the page: a drag of one of its cells onto a param drives it, a controller's
arms a learn or enters node mode, and nothing it holds clicks what lies under it."""

from __future__ import annotations

import pytest
from imgui_bundle import imgui
from support.ui_shell import SHAPE_BODY, frame, rig  # noqa: F401
from ui_driver import Driver

from hyperspace import ui, ui_client, ui_graph, ui_ribbon

BRIGHT = "shape.1.bright"


@pytest.fixture()
def d(rig, monkeypatch):
    imgui.get_io().display_size = imgui.ImVec2(1600, 1400)
    table, audio = rig.router.table, rig.panel.audio
    table.set_routes([])
    inputs = table.meta_table.inputs
    inputs.controls, inputs.listed = audio.controls, audio.listed
    rig.router.use_bank(rig.lfos, rig.clock)
    if 1 not in rig.lfos:
        rig.lfos.add(1)
    it = Driver(step=lambda: frame(rig.panel, SHAPE_BODY))
    it.record(monkeypatch.setattr)
    it.run(it.wait(4))
    return it


def _drag(d, a, b):
    if isinstance(b, str):
        d.run(d.reveal(b))
    at = d.centre(b) if isinstance(b, str) else b
    d.run(d.move(a), d.press(True), d.move(at, 4), d.wait(1), d.press(False), d.wait(2))


def _tags(rig):
    return [(t.param, t.to) for t in rig.router.table.tags]


def _bass(rig):
    return f"ribbon.{rig.panel.audio.controls().label}.bass"


def test_a_band_dragged_onto_a_params_slider_is_what_it_listens_to(rig, d):
    was = rig.reg[BRIGHT].base
    _drag(d, _bass(rig), BRIGHT)
    assert _tags(rig) == [(BRIGHT, "audio:bass")]
    assert rig.reg[BRIGHT].base == was and not ui_ribbon.holding(rig.panel)
    d.run(d.wait(2))
    assert ui_ribbon.colour_of(rig.panel, BRIGHT) == ui_ribbon.COLOURS["bass"]
    view = rig.panel._view_of(BRIGHT)
    assert tuple(ui_ribbon.ink(rig.panel, view))[:3] == pytest.approx(ui_ribbon.COLOURS["bass"])


def test_an_lfo_dragged_on_takes_the_bands_place(rig, d):
    _drag(d, _bass(rig), BRIGHT)
    _drag(d, "ribbon.lfo.1", BRIGHT)
    assert _tags(rig) == []
    assert [(b.source, b.target) for b in rig.router.table.routes()] == [("lfo:0", BRIGHT)]
    assert ui_client.of(rig.panel).noted.endswith("in place of audio: bass")


def test_a_click_picks_a_cell_up_and_the_next_on_a_param_puts_it_there(rig, d):
    d.run(d.click("ribbon.tempo.beat"), d.wait(2))
    assert ui_ribbon.holding(rig.panel)
    d.run(d.click(BRIGHT), d.wait(2))
    assert _tags(rig) == [(BRIGHT, "tempo:beat")] and not ui_ribbon.holding(rig.panel)


def test_a_still_press_away_from_a_cells_middle_is_a_click(rig, d):
    x0, _, _, y1 = d.rect("ribbon.tempo.beat")
    d.run(d.move((x0 + 2.0, y1 - 2.0)), d.press(True), d.wait(2), d.press(False), d.wait(2))
    assert ui_ribbon.holding(rig.panel)


def test_esc_or_a_second_click_lets_go_and_a_drop_on_nothing_does_nothing(rig, d):
    d.run(d.click("ribbon.tempo.beat"), d.wait(2), d.key(imgui.Key.escape), d.wait(1))
    assert not ui_ribbon.holding(rig.panel)
    d.run(d.click("ribbon.tempo.beat"), d.wait(2), d.click("ribbon.tempo.beat"), d.wait(2))
    assert not ui_ribbon.holding(rig.panel)
    _drag(d, "ribbon.tempo.beat", (700.0, 5.0))
    assert _tags(rig) == [] and not ui_ribbon.holding(rig.panel)


def test_the_ribbon_is_one_row_between_the_page_and_the_footer(rig, d):
    _, y0, _, y1 = d.rect("ribbon.tempo.beat")
    foot = imgui.get_text_line_height_with_spacing()
    assert y1 - y0 == ui_ribbon.CELL_H and y1 < 1400 - foot
    assert ui_ribbon.HEIGHT < 1400 - y0 < ui_ribbon.HEIGHT + 2 * foot + ui.FONT_BASE


def test_analyzers_with_no_room_wait_behind_a_chip_and_the_picked_one_shows_first():
    rows = [{"id": str(i)} for i in range(4)]
    fits, rest = ui_ribbon.shown(rows, [100.0] * 4, 250.0, None)
    assert [a["id"] for a in fits] == ["0", "1"] and [a["id"] for a in rest] == ["2", "3"]
    fits, _ = ui_ribbon.shown(rows, [100.0] * 4, 250.0, "3")
    assert [a["id"] for a in fits] == ["0", "3"]


def test_an_analyzer_the_row_can_never_fit_gives_its_bands_from_the_menu(rig, d, monkeypatch):
    monkeypatch.setattr(ui_ribbon, "controllers", lambda *_: [
        ui_ribbon.Held(f"controller.{r}", r, ui_ribbon.RED, role=r, kind="midi") for r in "abc"])
    imgui.get_io().display_size = imgui.ImVec2(900, 1400)
    d.run(d.wait(3))
    assert _bass(rig) not in d.rects
    d.run(d.click("ribbon.more.analyzers"), d.wait(2))
    ident = rig.panel.audio.controls().id
    d.run(d.click(f"ribbon.rest.{ident}.bass"), d.wait(2))
    assert ui_ribbon._state(rig.panel)["held"].args == (("to", "audio:bass"),)


def test_a_band_of_the_second_of_two_analyzers_of_one_name_is_that_analyzers(rig, d):
    imgui.get_io().display_size = imgui.ImVec2(2600, 1400)
    for ident, name in (("zone", "Kick"), ("ztwo", "kick ")):
        rig.panel.audio.add_analyzer(ident, "audio").name = name
    d.run(d.wait(3))
    rows = {a["id"]: a for a in ui_client.of(rig.panel).automators()["analyzers"]}
    lane = next(c["lane"] for c in rows["ztwo"]["cells"] if c["input"] == "bass")
    _drag(d, "ribbon.ztwo.bass", BRIGHT)
    assert [(b.source, b.target) for b in rig.router.table.routes()] == [(lane, BRIGHT)]
    _drag(d, "ribbon.Kick.bass", BRIGHT)
    assert _tags(rig) == [(BRIGHT, "audio:bass@Kick")]


def test_lfos_with_no_room_wait_behind_a_chip_and_a_pick_there_picks_one_up(rig, monkeypatch, d):
    for n in range(2, 9):
        if n not in rig.lfos:
            rig.lfos.add(n)
    imgui.get_io().display_size = imgui.ImVec2(960, 1400)
    apc = ui_ribbon.Held("controller.apc40", "APC40", ui_ribbon.RED, role="apc40", kind="midi")
    monkeypatch.setattr(ui_ribbon, "controllers", lambda *_: [apc])
    d.run(d.wait(3))
    (more,) = [k for k in d.rects if k == "ribbon.more.lfos"]
    assert d.rect(more)[2] <= d.rect("ribbon.controller.apc40")[0]
    d.run(d.click(more), d.wait(2), d.click("ribbon.rest.lfo.8"), d.wait(2))
    assert ui_ribbon._state(rig.panel)["held"].args == (("source", "lfo:7"),)


# ---- a controller ----

@pytest.fixture()
def apc(rig, d, monkeypatch):
    it = ui_ribbon.Held("controller.apc40", "APC40", ui_ribbon.RED, role="apc40", kind="midi")
    monkeypatch.setattr(ui_ribbon, "controllers", lambda *_: [it])
    d.run(d.wait(2))
    return it


def test_a_controller_dragged_onto_a_param_arms_a_learn_only_it_can_complete(rig, d, apc, monkeypatch):
    armed = []
    monkeypatch.setattr(rig.panel, "_arm", lambda pid, want=None: armed.append((pid, want)))
    _drag(d, "ribbon.controller.apc40", BRIGHT)
    assert armed == [(BRIGHT, "@apc40")]


def _canvas(panel, held, rows, nodes, at=(5.0, 5.0)):
    st = ui_ribbon._state(panel)
    st.update(held=held, pid=None, node=None, why="")
    return ui_ribbon.over_canvas(panel, at, rows, nodes), st["pid"], st["node"]


def test_a_controller_over_a_node_plays_it_and_over_a_selected_nodes_row_learns(rig, d, apc, monkeypatch):
    row, node = (0.0, 0.0, 10.0, 10.0), (0.0, -10.0, 10.0, 50.0)
    nid = "render:shape.1"
    c = ui_client.of(rig.panel)
    monkeypatch.setattr(c, "node_mode", lambda n: {"pointable": True, "controllers": [
        {"role": "apc40", "refusal": None}]})
    rows, nodes = [(BRIGHT, nid, row)], [(nid, "Shape 1", node)]
    monkeypatch.setattr(rig.panel, "graph_selected", None)
    assert _canvas(rig.panel, apc, rows, nodes) == (node, None, nid)
    sent = []
    monkeypatch.setattr(ui_graph, "enter_node_mode", lambda _p, role, n: sent.append((role, n)))
    assert ui_ribbon.drop(rig.panel) and sent == [("apc40", nid)]
    monkeypatch.setattr(rig.panel, "graph_selected", nid)
    assert _canvas(rig.panel, apc, rows, nodes) == (row, BRIGHT, None)


def test_a_node_that_takes_no_controller_says_why_and_is_not_entered(rig, d, apc, monkeypatch):
    monkeypatch.setattr(ui_client.of(rig.panel), "node_mode", lambda n: None)
    box, _, node = _canvas(rig.panel, apc, [], [("render:out", "Out", (0.0, 0.0, 10.0, 10.0))])
    assert box is None and node == "render:out" and ui_ribbon.drop(rig.panel)
    assert ui_client.of(rig.panel).warning == "node mode cannot go on this node"


def test_a_band_dropped_on_an_open_nodes_row_drives_it(rig, d):
    panel, nid = rig.panel, "render:shape.1"
    st = ui_graph._state(panel)
    st["open"].add(nid)
    d.run(d.wait(16))       # the view glides to the opened node
    corner, zoom = panel.canvas_px[0], st["zoom"]
    (sx, sy) = st["seen_rect"][0]
    x0, y0, w, h = panel.canvas_free
    pid, at = next((p.param, (x, y)) for n in ui_graph.view_of(panel).nodes if n.id == nid
                   for p in n.ports if p.param and p.pins[0] in st["pin_xy"]
                   and panel._view_of(p.param).modulatable
                   for px, py in [st["pin_xy"][p.pins[0]]]
                   for x, y in [(corner[0] + (px + 20 - sx) / zoom, corner[1] + (py - sy) / zoom)]
                   if x0 < x < x0 + w and y0 < y < y0 + h - 20)
    _drag(d, _bass(rig), at)
    assert _tags(rig) == [(pid, "audio:bass")]
