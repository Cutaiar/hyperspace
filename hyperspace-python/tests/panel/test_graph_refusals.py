"""GRAPH edits that cannot be made are refused in words and change nothing."""

from __future__ import annotations

import pytest
from support.node_desk import pick_node
from support.node_desk import rig as desk_rig  # noqa: F401
from support.paired_axes import clear_pad_rows
from support.paired_axes import rig as pad_rig  # noqa: F401
from support.ui_shell import (
    answered,
    deck_of,
    rig,  # noqa: F401
)
from support.wire import heard

from hyperspace import graphview, ui_client, ui_graph, ui_routing
from hyperspace.learn import Learn
from hyperspace.params import part_of
from hyperspace.routing import Binding

from ._2 import TARGET, by_cable


def _cable_door(src, meta, patch):
    def door(rig):  # noqa: F811
        table = rig.router.table
        view = graphview.build(table, rig.reg, rig.router, None, None, None)
        e = graphview.Edit(table, rig.reg, rig.router, view)
        assert e._value_refusal(src, meta)
        if patch is not None:
            assert e._value_refusal(src, patch) is None
    return door


def _route_end_moved(rig):  # noqa: F811
    table = rig.router.table
    table.set_routes([])
    b = table.add(Binding("hand:left.y", "shape.1.bright", "push", 0.3))
    view = graphview.build(table, rig.reg, rig.router, None, None, None)
    e = graphview.Edit(table, rig.reg, rig.router, view)
    res = e.move("mod:shape.1.bright", "mod:band.analyzer.gain")
    assert isinstance(res, graphview.Refusal) and res
    assert b.target == "shape.1.bright"


def _add_route(rig):  # noqa: F811
    panel = rig.panel
    table = deck_of(panel).router.table
    assert answered(panel, ui_routing.add_route(panel, "band.analyzer.gain")) is None
    assert not table.routes_to("band.analyzer.gain")
    assert ui_routing._state(panel)["error"]


def _route_from_items(rig):  # noqa: F811
    panel, reg = rig.panel, rig.reg
    c = ui_client.of(panel)
    assert heard(c, lambda: ui_graph.route_from_items(panel, reg["band.analyzer.gain"])) is None
    assert heard(c, lambda: ui_graph.route_from_items(panel, reg["shape.1.bright"]))


def _pickers(rig):  # noqa: F811
    panel, reg = rig.panel, rig.reg
    c = ui_client.of(panel)
    for offered in (heard(c, lambda: ui_routing._targets(panel)), heard(c, lambda: ui_routing._desk_targets(panel))):
        assert offered and not [p for p in offered if part_of(reg[p["id"]]) == "shared_meta"]
    gain = reg["band.analyzer.gain"]
    assert not ui_routing.route_target(gain) and not ui_routing.desk_target(gain)
    assert ui_routing.pad_target(gain)
    assert ui_routing.route_target(reg["shape.1.bright"]) and ui_routing.desk_target(reg["shape.1.bright"])
    assert not hasattr(ui_routing, "SESSION_MARK") and not hasattr(ui_routing, "SESSION_TIP")


def _view_has_no_mod_stub_but_the_meta_row_stands(rig):  # noqa: F811
    """A meta param gets no stub of its own, and a row of the meta controller's
    still draws: it is not a loadable patch's."""
    table = rig.router.table
    table.set_routes([])
    table.bindings = [b for b in table.bindings if b.target != "tempo.bpm"]
    view = graphview.build(table, rig.reg, rig.router, None, None, None)
    ports = {p.id for n in view.nodes for p in n.ports}
    assert "param:shape.1.bright" in ports and "param:tempo.bpm" not in ports
    assert any(b.target == "output.dim" for b in table.bindings)
    assert "param:output.dim" in ports


DOORS = {
    "a_mod_cable": _cable_door("out:hand:left.y", "mod:band.analyzer.gain", "mod:shape.1.bright"),
    "a_base_cable": _cable_door("out:cc:3:16", "base:band.analyzer.gain", None),
    "a_route_end_moved": _route_end_moved,
    "add_route": _add_route,
    "route_from_items": _route_from_items,
    "the_routing_and_desk_pickers": _pickers,
    "the_built_view": _view_has_no_mod_stub_but_the_meta_row_stands,
}


@pytest.mark.parametrize("door", DOORS.values(), ids=DOORS)
def test_no_door_lands_a_row_on_a_meta_param(rig, door):  # noqa: F811
    door(rig)


def test_a_drag_from_an_invariant_control_is_refused_and_learn_stays_armed(rig):  # noqa: F811
    table = rig.router.table
    view = graphview.build(table, rig.reg, rig.router, None, None, None)
    e = graphview.Edit(table, rig.reg, rig.router, view)
    fader = next(b.source for b in table.invariant_rows() if b.target == "output.dim")
    assert e._value_refusal(f"out:{fader}", "base:tempo.bpm")
    lrn = Learn(rig.reg, table)
    lrn.arm("tempo.bpm", "desk")
    assert lrn.learn_control(fader) is False
    assert lrn.last and lrn.learning == "tempo.bpm"


def test_a_bundle_or_node_mode_cable_cannot_be_deleted_as_a_cable(desk_rig, monkeypatch):  # noqa: F811
    """A delete goes through the kind's table: a node-mode kind's refuses, in
    words (leaving node mode is the chip's); a saved bundle's says to expand."""
    rig = desk_rig  # noqa: F811
    node, _ = pick_node(rig.one)
    rig.one.loaded_patch.point_node_mode(1, "midi", node)
    view = graphview.build(rig.one.table, rig.one.reg, rig.one.router, rig.devs)
    _, bundles = graphview.wiring(view, lambda _nid: True)
    mine = next(b for b in bundles if b.id.endswith("|node"))
    assert ui_graph._node_mode_roles(mine) == [rig.desk.role]
    monkeypatch.setattr(ui_graph.ed, "reject_deleted_item", lambda: None)
    st = {}
    assert ui_graph.delete_bundle(st, mine) == graphview.LEAVE_WORDS == st["note"]
    other = next(b for b in bundles if not b.id.endswith("|node"))
    assert ui_graph.delete_bundle({}, other) == graphview.EXPAND_TO_EDIT
    # a node-mode cable itself: the kind's own delete is refused in words
    said, st = [], {}
    monkeypatch.setattr(ui_graph.ed, "reject_deleted_item", lambda: said.append("rejected"))
    ui_graph.DELETE[graphview.NODE_MODE](None, st, None, None)
    assert said == ["rejected"] and st["note"] == graphview.LEAVE_WORDS


def test_a_performer_alone_on_the_target_is_the_referees_question(pad_rig):  # noqa: F811
    """Keep both could not keep it: `replace_owner` takes it. So this is Replace /
    Keep, and no pair question offers what the landing would undo."""
    rig = pad_rig  # noqa: F811
    clear_pad_rows(rig.table)
    theirs = rig.table.add(Binding("pair:hat.N/hat.W", TARGET, "push", 0.5))
    got = by_cable(rig)
    assert isinstance(got, graphview.Ask) and got.old is theirs
    assert rig.table.owner(TARGET) is theirs
