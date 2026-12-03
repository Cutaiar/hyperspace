"""A cable let go in empty canvas: the add menu opens there, and what it adds
is wired back to the pin the cable came from — one port taken outright,
several asked (the stub's own port picker)."""

from __future__ import annotations

import pytest
from support.ui_shell import frame
from support.ui_shell import rig as shell_rig  # noqa: F401

from hyperspace import graphview, ui_graph, ui_menu, ui_routing
from hyperspace.params import Kind


@pytest.fixture()
def rig(shell_rig):  # noqa: F811
    return shell_rig


def _arm(panel, pin: str) -> dict:
    """The state a let-go in empty canvas leaves once its menu closes: the
    pin the cable came from, and the nodes there before the pick."""
    st = ui_graph._state(panel)
    st["sprout_wire"] = {"pin": pin, "left": ui_graph.SPROUT_WAIT,
                         "before": frozenset(n.id for n in st["view"].nodes)}
    return st


def _free_param(rig):
    """A modulatable continuous param nothing performs."""
    table = rig.router.table
    for p in rig.reg:
        if (ui_routing.route_target(p) and not p.alias and p.kind is Kind.CONTINUOUS
                and table.owner(p.id) is None and not table.routes_to(p.id)):
            return p
    raise AssertionError("no free param")


def test_a_node_the_sprout_menu_added_takes_the_one_port_that_fits(rig):
    # a drag from a param's `mod` stub: a modifier has one output, so there
    # is nothing to ask and the cable is made
    panel, table = rig.panel, rig.router.table
    frame(panel, "graph")
    p = _free_param(rig)
    st = _arm(panel, f"{graphview.MOD}:{p.id}")
    m = ui_graph.add_modifier(panel, "smooth", at=(300.0, 40.0))
    frame(panel, "graph")                       # `_sprout_settle` runs here
    assert [b.source for b in table.routes_to(p.id)] == [m.address]
    assert st["sprout_wire"] is None and st["land"] is None


def test_a_node_with_several_ports_asks_which_one(rig):
    panel, table = rig.panel, rig.router.table
    frame(panel, "graph")
    st = _arm(panel, "out:lane:0")
    m = ui_graph.add_modifier(panel, "combine", at=(300.0, 40.0))     # two inputs
    frame(panel, "graph")
    assert table.modifier(m.id).inputs == ("", "")      # nothing taken yet
    held = st["land"]
    assert held is not None and held["node"] == m.id and held["fixed"] == "out:lane:0"
    # it is the picker a drag onto a collapsed node's stub opens, so the
    # ports are its rows — and picking one wires the cable
    menu = ui_menu.Menu("t.land")
    ui_graph._land_menu(panel, st, st["view"], menu)
    assert menu.labels()[:2] == ["in 1", "in 2"]
    assert menu.pick(f"in:{m.id}.1")
    assert table.modifier(m.id).inputs == ("", "lane:0")


def test_a_picture_node_wired_from_a_pin_it_cannot_take_says_so(rig):
    # the hands make geometry, so a resize asked for from their pin takes no
    # cable: it is added where it was asked for, and the head says why
    panel = rig.panel
    frame(panel, "graph")
    st = _arm(panel, "rout:hands")
    ui_graph.add_render(panel, ui_graph.render_edit(panel), "resize")
    frame(panel, "graph")
    assert st["view"].node("render:resize") is not None
    assert st["land"] is None and st["sprout_wire"] is None
    assert st["note"].startswith(graphview.NOTHING_TAKES.format(label="Resize"))


def test_a_node_that_fits_is_wired_from_a_render_pin(rig):
    # the same drag, with a node that CAN take the geometry
    panel = rig.panel
    frame(panel, "graph")
    st = _arm(panel, "rout:hands")
    ui_graph.add_render(panel, ui_graph.render_edit(panel), "scene")
    frame(panel, "graph")       # the settle wires it …
    frame(panel, "graph")       # … and the next view holds the cable
    # (the rig's patch has a scene already, so the new one is scene.2)
    assert any(c.id == "wire:hands>scene.2/geometry" for c in st["view"].cables)


def test_a_pick_that_adds_nothing_drops_the_wait(rig):
    panel = rig.panel
    frame(panel, "graph")
    st = _arm(panel, "out:lane:0")
    for _ in range(ui_graph.SPROUT_WAIT):
        assert st["sprout_wire"] is not None
        frame(panel, "graph")
    assert st["sprout_wire"] is None


def test_the_pin_a_drag_comes_from_reads_through_a_one_output_stub(rig):
    panel = rig.panel
    frame(panel, "graph")
    st = ui_graph._state(panel)
    m = ui_graph.add_modifier(panel, "smooth", at=(300.0, 40.0))
    frame(panel, "graph")
    view = st["view"]
    # a collapsed modifier's out stub stands for its one lane, so the drag
    # has a real pin and the add menu can wire what it makes
    st["names"][-1] = f"{graphview.STUB_OUT}:{m.id}"
    assert ui_graph.sprout_pin(view, st, -1) == f"out:{m.address}"
    # a node's INPUT stub is not resolved: which port the cable leaves is
    # the person's to say (`_sprout_drag` refuses it in words)
    st["names"][-2] = f"{graphview.STUB_IN}:{m.id}"
    assert graphview.is_stub(ui_graph.sprout_pin(view, st, -2))
    assert st["names"].get(-3) is None and ui_graph.sprout_pin(view, st, -3) == ""


def test_the_sprout_menu_is_the_picker_headed_by_the_pin(rig):
    panel = rig.panel
    frame(panel, "graph")
    st = ui_graph._state(panel)
    st["sprout"] = {"pin": "out:lane:0", "at": (10.0, 20.0)}
    m = ui_menu.Menu("t.sprout")
    ui_graph._sprout_menu(panel, st, st["view"], m)
    assert m.rows[0].label == ui_graph.SPROUT_FROM.format(
        name=ui_graph._name(st["view"], "out:lane:0"))
    assert m.hint == ui_graph.ADD_SEARCH            # it searches, as the picker does
    assert m.row("modifier", "smooth") is not None
