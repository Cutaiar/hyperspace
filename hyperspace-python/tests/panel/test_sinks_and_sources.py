# ruff: noqa: F811 — `rig` is support.ui_shell's fixture, taken as each test's argument
"""Learn sink, the FACES section's + source and ROUTING's add: how a param is sent out and how a
push is added into the loaded patch."""

import json

import pytest
from support.fx import PageRig
from support.routing import legacy6_routes
from support.ui_shell import answered, frame, give_client
from support.ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture
from support.undo import boot, settle
from support.wire import heard, settled

from hyperspace import patterns, routing, ui, ui_client, ui_pattern, ui_routing, undo
from hyperspace.motion import DEFAULT_ROUTE_FEEL
from hyperspace.routing import Binding, Bindings, Router

from ._8 import run_scenario


@pytest.fixture()
def rig(shell_rig):
    return shell_rig


class FacesRig(PageRig):
    """PageRig with the faces pattern's panel in its frame, at the pane's width, and the links' rects
    recorded too."""

    def __init__(self, tmp_path, monkeypatch, r=None):
        super().__init__(tmp_path, monkeypatch, r)
        from hyperspace.params import declare_nodes

        declare_nodes(self.reg, "pattern", ["pattern.1"])    # the faces pattern node, its params
        imgui = self.imgui
        real = imgui.invisible_button

        def rec(label, *a, **k):
            out = real(label, *a, **k)
            lo, hi = imgui.get_item_rect_min(), imgui.get_item_rect_max()
            self.rects[label.split("##", 1)[-1]] = (lo.x, lo.y, hi.x, hi.y)
            return out
        monkeypatch.setattr(imgui, "invisible_button", rec)

    def frame(self) -> None:
        settled(self.panel, self._frame)

    def _frame(self) -> None:
        from hyperspace.ui import PANEL_W

        imgui = self.imgui
        self.rects.clear()
        self.texts.clear()
        self.wrapped.clear()
        ui_client.frame(self.panel)     # first, as `Panel._draw` runs it: what was sent lands
        imgui.new_frame()
        imgui.set_next_window_pos(imgui.ImVec2(0, 0))
        imgui.set_next_window_size(imgui.ImVec2(PANEL_W, self.size[1]))
        imgui.begin("page", None, imgui.WindowFlags_.no_title_bar | imgui.WindowFlags_.no_move)
        ui_pattern.draw(self.panel, "pattern.1", ())
        imgui.end()
        imgui.end_frame()


@pytest.fixture()
def faces(tmp_path, monkeypatch):
    r = FacesRig(tmp_path, monkeypatch)
    r.router = Router(r.reg, Bindings([]))
    r.deck = give_client(r.panel, r.reg, control=r.panel.control, router=r.router,
                           view=r.panel.view, renderer=r.panel.renderer)[0].deck
    r.reg["shape.1.faces"].set(True)
    yield r
    r.close()


def _an_undriven_input_offers_the_conventions_source_and_stays_here(faces, monkeypatch):
    faces.panel.go_page(ui.PAGE_KEYS.index("graph"))
    faces.reg["pattern.1.mode"].set(4)
    names = faces.panel.audio.controls().chain.band_names
    client = ui_client.of(faces.panel)
    assert heard(client, lambda: ui_pattern.suggest(faces.panel, 0)) == ("lane@analyzer:0", names[0])
    assert heard(client, lambda: ui_pattern.suggest(faces.panel, patterns.HUE)) == ("lfo:0", "LFO 1")
    assert heard(client, lambda: ui_pattern.suggest(faces.panel, patterns.SPREAD)) == ("lfo:1", "LFO 2")
    faces.frame()
    faces.click("route.pattern.1.mod.0")
    (b,) = faces.router.table.routes_to("pattern.1.mod.0")
    assert (b.source, b.op, b.value) == ("lane@analyzer:0", "push", ui_pattern.ROUTE_DEPTH)
    assert b.motion == DEFAULT_ROUTE_FEEL
    assert faces.panel.page == ui.PAGE_KEYS.index("graph")
    faces.frame()
    assert "drv.pattern.1.mod.0" in faces.rects and "route.pattern.1.mod.0" not in faces.rects


def _a_performer_landing_first_makes_the_route_ask_replace_or_keep(faces, monkeypatch):
    table = faces.router.table
    faces.reg["pattern.1.mode"].set(4)
    c = ui_client.of(faces.panel)
    real = c.send

    def send(*commands, **kw):
        table.add(Binding("hand:0", "pattern.1.mod.0", "push", 0.25))   # a learn lands first
        return real(*commands, **kw)
    monkeypatch.setattr(c, "send", send)
    faces.click("route.pattern.1.mod.0")
    assert [b.source for b in table.routes_to("pattern.1.mod.0")] == ["hand:0"]
    q = heard(c, lambda: ui_routing.route_asked(faces.panel))
    assert q is not None and (q["type"], q["detail"]["target"]) == ("replace", "pattern.1.mod.0")
    assert answered(faces.panel, ui_routing.answer_question(faces.panel, q, "replace")).ok
    (b,) = table.routes_to("pattern.1.mod.0")
    assert (b.source, b.value) == ("lane@analyzer:0", ui_pattern.ROUTE_DEPTH)
    assert ui_routing.route_asked(faces.panel) is None


def _a_routed_input_shows_its_source_and_a_click_shows_its_cable(faces):
    table = faces.router.table
    table.add(Binding("lane@analyzer:1", "pattern.1.mod.1", "push", 0.5))
    faces.reg["pattern.1.mode"].set(1)
    said = heard(ui_client.of(faces.panel), lambda: ui_pattern.drivers(faces.panel, "pattern.1.mod.1"))
    assert said.startswith("lane 1 pushes +0.5") or "pushes +0.5" in said
    faces.frame()
    assert "drv.pattern.1.mod.1" in faces.rects
    assert "drv.pattern.1.mod.0" not in faces.rects                   # nothing on SCALE
    faces.click("drv.pattern.1.mod.1")
    shown = ui_routing._state(faces.panel)["reveal"]      # the canvas takes it at its next draw
    assert (shown.source, shown.target) == ("lane@analyzer:1", "pattern.1.mod.1")


def _a_meta_control_on_an_input_is_named_and_nothing_is_offered(faces):
    table = faces.router.table
    table.bindings.append(Binding("cc:0:48", "pattern.1.mod.3", "abs", layer="global"))
    faces.reg["pattern.1.mode"].set(4)
    said = heard(ui_client.of(faces.panel), lambda: ui_pattern.drivers(faces.panel, "pattern.1.mod.3"))
    assert said.endswith("sets it")
    faces.frame()
    assert "drv.pattern.1.mod.3" in faces.rects and "route.pattern.1.mod.3" not in faces.rects


@pytest.mark.parametrize("scenario", [
    _an_undriven_input_offers_the_conventions_source_and_stays_here,
    _a_performer_landing_first_makes_the_route_ask_replace_or_keep,
    _a_routed_input_shows_its_source_and_a_click_shows_its_cable,
    _a_meta_control_on_an_input_is_named_and_nothing_is_offered,
], ids=lambda f: f.__name__.lstrip("_"))
def test_the_faces_source_chip_adds_a_push_through_the_table(request, scenario):
    run_scenario(request, scenario)


def _with_router(rig, tmp_path):
    table = Bindings.factory(path=routing.bindings_path(tmp_path))
    table.set_routes(legacy6_routes())     # a house preset's performer rows
    rig.router = rig.deck.router = Router(rig.reg, table)
    return rig.router


def test_routing_add_lands_a_lane_push_and_delete_removes_only_it(rig, tmp_path):
    panel, reg = rig.panel, rig.reg
    router = _with_router(rig, tmp_path)
    frame(panel, "routing")
    assert answered(panel, ui_routing.add_route(panel, "shape.1.bright", depth=0.5))["source"] == "lane@analyzer:0"
    b = router.table.owner("shape.1.bright")
    assert b.op == "push" and b.value == 0.5
    assert b.motion == DEFAULT_ROUTE_FEEL        # a new route is the smooth spring
    assert router.table.routes_to("shape.1.bright") == [b]
    frame(panel)
    reg["band.select"].set(3)
    answered(panel, ui_routing.add_route(panel, "shape.1.scale", depth=-0.25))
    b2 = router.table.owner("shape.1.scale")
    assert b2.source == "lane@analyzer:3" and b2.value == -0.25
    frame(panel)
    router.table.remove(b)
    assert not router.table.routes_to("shape.1.bright") and b2 in router.table.routes()
    frame(panel)


def test_learn_sink_writes_a_session_row_with_no_question_undo_or_dirt(tmp_path):
    home = tmp_path / "home"
    r = boot(home)
    try:
        settle(r)
        steps = len(r.undo.stack)
        assert not r.lib.is_dirty("loadable")
        row = r.learn.learn_sink("shape.1.bright", "bridge:2")
        assert (row.source, row.target, row.op) == ("param:shape.1.bright", "bridge:2", "send")
        assert row in r.table.sinks()
        doc = json.loads(routing.bindings_path(home).read_text())
        assert {"source": "param:shape.1.bright", "target": "bridge:2", "op": "send"} in doc["bindings"]
        assert r.learn.pending is None and r.learn.pair_ask is None and not r.learn.refused
        settle(r)
        assert len(r.undo.stack) == steps
        assert not r.lib.is_dirty("loadable")
    finally:
        undo.install(None)
