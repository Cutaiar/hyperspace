"""ROUTING's listening tags and inputs, the param menu's Listen to, and the
dashed cable of a match on GRAPH."""

from __future__ import annotations

import itertools
import math

import pytest
from support.ui_shell import answered, frame
from support.ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture
from support.wire import heard

from hyperspace import ui_client, ui_graph, ui_menu, ui_routing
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


def test_the_page_draws_the_tags_and_the_inputs(rig):
    rig.router.table.set_tags([Tag(BRIGHT, "audio:bass"), Tag("gone.1.y", "tempo")])
    frame(rig.panel, "routing")
    read = ui_routing.table_read(rig.panel)
    assert [r["param"] for r in read["listens"]] == [BRIGHT, "gone.1.y"]
    assert [i["id"] for i in read["inputs"]][:2] == ["sub", "bass"]
    n, m = ui_routing.found(rig.panel)
    ui_routing._state(rig.panel)["find"] = "audio: bass"
    assert ui_routing.found(rig.panel) == (1, m) and n == m


def test_listen_to_offers_every_choice_and_a_pick_tags_the_param(rig):
    frame(rig.panel, "routing")
    m = heard(ui_client.of(rig.panel), lambda: _menu(rig.panel))
    assert m.labels()
    m.choose(ui_routing.LISTEN_TO, "audio: bass")
    ui_client.frame(rig.panel)
    frame(rig.panel, "routing")
    assert [(t.param, t.to) for t in rig.router.table.tags] == [(BRIGHT, "audio:bass")]
    m = heard(ui_client.of(rig.panel), lambda: _menu(rig.panel))
    assert m.row(ui_routing.LISTEN_TO, "audio: bass").checked
    m.choose(ui_routing.LISTEN_TO, ui_routing.UNLISTEN_WORDS)
    ui_client.frame(rig.panel)
    assert rig.router.table.tags == ()


def test_no_listen_to_on_a_param_no_route_may_drive(rig):
    frame(rig.panel, "routing")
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
