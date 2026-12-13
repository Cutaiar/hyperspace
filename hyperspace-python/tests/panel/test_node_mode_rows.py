# ruff: noqa: F811 — the fixtures `rig` and `pad_rig` are taken as arguments
"""Node mode's rows live only in the NodeDesk: never in the table, the file or the routes; a
shadowed row returns when they go; a modulator on a held param stands down; a desk or pad on the
other deck reaches nothing here."""

from __future__ import annotations

import math
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from support.analyzer import feed
from support.meta_controller import DESK
from support.node_desk import K1, K2, K3, pick_node, rig  # noqa: F401
from support.pad_learn import ScriptedPad

import hyperspace.gamepad as gp
from hyperspace import (
    apc40,
    devices,
    gamepad,
    generic,
    learn,
    node_desk,
    nodemode,
    routing,
    ui_client,
    undo,
)
from hyperspace.params import CHASE_PARAM, Registry
from hyperspace.players import Duty
from hyperspace.routing import Binding

from ._7 import (
    DT,
    FADER,
    ROLE,
    a_node,
    cc,
    committed,
    dispatch_agrees,
    let_through,
    make_pad_rig,
    make_small,
    modulated,
    note,
    on_first_param,
    pad_rig,  # noqa: F401
    pane,
    params_for,
    pass_value,
    point,
    push,
    rides,
    rides_after_load,
    route_on,
    rows,
    run_case,
    settle,
    spy,
    step,
)


def here(panel) -> bool:
    """Does the pad the panel draws read the deck it shows (the pad read's ``here``)?"""
    c = ui_client.of(panel)
    return c.api.pad(c.me)["here"]


def at(deg: float, r: float = 1.0) -> tuple[float, float]:
    """(x, y) — right and up — of a stick `deg` clockwise from straight up."""
    t = math.radians(deg)
    return r * math.sin(t), r * math.cos(t)


def rows_are_not_in_the_table_the_file_or_the_routes(rig):
    t, patch = rig.one.table, rig.one.loaded_patch
    node, _ = pick_node(rig.one)
    desk = [b.to_json() for b in t.desk()]
    routes = [b.to_json() for b in t.routes()]
    file_rows = t.to_json()
    assert patch.point_node_mode(1, "midi", node) is None
    assert rig.nd1.rows()
    assert not any(b is x for b in rig.nd1.rows() for x in t.bindings)
    assert [b.to_json() for b in t.desk()] == desk
    assert [b.to_json() for b in t.routes()] == routes
    assert t.to_json() == file_rows
    doc = patch.document("x")
    assert doc[nodemode.KEY] == [{"player": 1, "controller": "midi", "node": node}]
    assert not {b.target for b in rig.nd1.rows()} & {r["target"] for r in doc.get("desk") or ()}


def the_rows_are_not_in_the_table_the_file_or_the_routes(pad_rig):
    t, patch = pad_rig.one.table, pad_rig.patch
    routes = [b.to_json() for b in t.routes()]
    desk = [b.to_json() for b in t.desk()]
    file_rows = t.to_json()
    point(pad_rig)
    assert rows(pad_rig)
    assert not any(b is x for b in rows(pad_rig) for x in t.bindings)
    assert [b.to_json() for b in t.routes()] == routes
    assert [b.to_json() for b in t.desk()] == desk
    assert t.to_json() == file_rows
    doc = patch.document("x")
    assert doc[nodemode.KEY] == [{"player": 1, "controller": "gamepad", "node": a_node(pad_rig.one)}]
    assert not {b.target for b in rows(pad_rig)} & {r["target"] for r in doc.get("routes") or ()}


def rows_come_from_the_saved_state_and_nothing_else(rig):
    node, params = pick_node(rig.one)
    assert rig.nd1.rows() == []
    assert rig.one.loaded_patch.point_node_mode(1, "midi", node) is None
    rows = rig.nd1.rows()
    assert [b.target for b in rows] == params[:len(rows)]
    assert rows[0].source == f"cc:0:{K1}" and rows[0].feedback == "ring"
    assert all(a is b for a, b in zip(rows, rig.nd1.rows(), strict=True))   # the same objects
    rig.one.loaded_patch.leave_node_mode(1, "midi")
    assert rig.nd1.rows() == []


@pytest.mark.parametrize("case", [
    pytest.param(rows_are_not_in_the_table_the_file_or_the_routes, id="rows_are_not_in_the_table_the_file_or_the_routes"),
    pytest.param(the_rows_are_not_in_the_table_the_file_or_the_routes, id="the_rows_are_not_in_the_table_the_file_or_the_routes"),
    pytest.param(rows_come_from_the_saved_state_and_nothing_else, id="rows_come_from_the_saved_state_and_nothing_else"),
])
def test_node_rows_are_never_in_the_table_the_file_or_routes(request, case):
    run_case(request, case)



def a_row_shadowed_comes_back_and_a_control_not_filled_keeps_its_row(rig):
    node, params = pick_node(rig.one)
    make_small(rig.one, *params[:2])
    t = rig.one.table
    k3_saved = next(b for b in t.desk() if b.source == f"cc:0:{K3}")
    k1_saved = next(b for b in t.desk() if b.source == f"cc:0:{K1}")
    rig.one.loaded_patch.point_node_mode(1, "midi", node)
    assert [b.target for b in t.dispatch("cc", 0, K1, DESK)] == [params[0]]
    assert [b.target for b in t.dispatch("cc", 0, K3, DESK)] == [k3_saved.target]
    assert k1_saved not in t.active(DESK)
    assert rig.nd1.under(k1_saved) and not rig.nd1.under(k3_saved)
    rig.one.loaded_patch.leave_node_mode(1, "midi")
    assert [b.target for b in t.dispatch("cc", 0, K1, DESK)] == [k1_saved.target]
    assert not rig.nd1.under(k1_saved)


def a_saved_fader_under_node_mode_does_not_jump_when_it_comes_back(rig):
    node, params = pick_node(rig.one)
    t = rig.one.table
    make_small(rig.one, params[0])
    free = next(p for p in rig.one.reg if p.modulatable and p.id not in params
                and routing.meta_refusal(p.id) is None and p.kind.name == "CONTINUOUS")
    saved = Binding(f"cc:0:{FADER}", free.id, "abs", feedback=None, ring=0, layer="preset")
    t.bind(saved, write=False)
    rig.push()
    free.set_norm(0.25)
    rig.push(cc(FADER, 32))                 # caught at about a quarter
    assert saved.caught or saved.last_hw is not None
    apc40_rows = apc40.degrees_of_freedom
    try:
        apc40.degrees_of_freedom = lambda: [(f"cc:0:{FADER}",)]
        rig.one.loaded_patch.point_node_mode(1, "midi", node)
        rig.push()
        rig.push(cc(FADER, 127))            # moved for node mode: the saved param stays
        assert free.norm == pytest.approx(0.25, abs=0.02)
        rig.one.loaded_patch.leave_node_mode(1, "midi")
        rig.push()
        assert not saved.caught             # it picks up: the fader is at the top
        rig.push(cc(FADER, 126))
        assert free.norm == pytest.approx(0.25, abs=0.02)
    finally:
        apc40.degrees_of_freedom = apc40_rows


def leaving_restores_the_rings_of_the_layers(rig):
    node, params = pick_node(rig.one)
    make_small(rig.one, params[0])
    t = rig.one.table
    saved = next(b for b in t.desk() if b.source == f"cc:0:{K1}")
    rig.one.reg[params[0]].set_norm(1.0)
    rig.one.reg[saved.target].set_norm(0.0)
    rig.push()
    rig.one.loaded_patch.point_node_mode(1, "midi", node)
    mark = len(rig.r.out.sent)
    rig.push()
    rings = [m.value for m in rig.r.out.sent[mark:]
             if m.type == "control_change" and m.control == K1]
    assert rings[-1] == 127
    mark = len(rig.r.out.sent)
    rig.one.loaded_patch.leave_node_mode(1, "midi")
    rig.push()
    rings = [m.value for m in rig.r.out.sent[mark:]
             if m.type == "control_change" and m.control == K1]
    assert rings[-1] == 0


def under_asks_what_dispatch_does_on_an_any_channel_row(rig, monkeypatch):
    node, params = pick_node(rig.one, 8)
    t = rig.one.table
    other = next(p.id for p in rig.one.reg if p.modulatable and p.id not in params
                 and routing.meta_refusal(p.id) is None and p.kind.name == "CONTINUOUS")
    saved = Binding(f"cc:*:{FADER}", other, "abs", ring=0, layer="preset")
    t.bind(saved, write=False)
    monkeypatch.setattr(apc40, "degrees_of_freedom", lambda: [(f"cc:0:{FADER}",)])
    rig.one.loaded_patch.point_node_mode(1, "midi", node)
    assert any(x is saved for x in t.dispatch("cc", 1, FADER, DESK))    # an any-channel row still fires
    assert not rig.nd1.under(saved) and not dispatch_agrees(rig, saved)
    every = [(f"cc:{k}:{FADER}",) for k in range(8)]
    monkeypatch.setattr(apc40, "degrees_of_freedom", lambda: every)
    t.rows_serial += 1
    assert rig.nd1.under(saved) and dispatch_agrees(rig, saved)


def under_reads_a_row_spelling_its_own_role(rig):
    node, params = pick_node(rig.one)
    t = rig.one.table
    t.remove(next(b for b in t.desk() if b.source == f"cc:0:{K1}"))
    other = next(p.id for p in rig.one.reg if p.modulatable and p.id not in params
                 and routing.meta_refusal(p.id) is None and p.kind.name == "CONTINUOUS")
    saved = Binding(f"cc@{DESK}:0:{K1}", other, "abs", layer="preset")
    t.bind(saved, write=False)
    assert not rig.nd1.under(saved)
    rig.one.loaded_patch.point_node_mode(1, "midi", node)
    assert rig.nd1.rows()[0].source == f"cc:0:{K1}"
    assert rig.nd1.under(saved)


@pytest.mark.parametrize("case", [
    pytest.param(a_row_shadowed_comes_back_and_a_control_not_filled_keeps_its_row, id="a_row_shadowed_comes_back_and_a_control_not_filled_keeps_its_row"),
    pytest.param(a_saved_fader_under_node_mode_does_not_jump_when_it_comes_back, id="a_saved_fader_under_node_mode_does_not_jump_when_it_comes_back"),
    pytest.param(leaving_restores_the_rings_of_the_layers, id="leaving_restores_the_rings_of_the_layers"),
    pytest.param(under_asks_what_dispatch_does_on_an_any_channel_row, id="under_asks_what_dispatch_does_on_an_any_channel_row"),
    pytest.param(under_reads_a_row_spelling_its_own_role, id="under_reads_a_row_spelling_its_own_role"),
])
def test_a_shadowed_row_returns_when_node_mode_leaves(request, case):
    run_case(request, case)



def shift_is_the_global_layer_as_it_was(rig):
    node, _ = pick_node(rig.one)
    t = rig.one.table
    rig.one.loaded_patch.point_node_mode(1, "midi", node)
    rig.push(note(apc40.N_SHIFT), note(apc40.N_SHIFT, 0))
    assert t.layer_of(DESK) == "global"
    assert [b.target for b in t.dispatch("cc", 0, K1, DESK)] == ["hands.smooth"]
    assert "tempo.bpm" in {b.target for b in t.active(DESK)}
    assert not any(b is x for b in t.active(DESK) for x in rig.nd1.rows())
    rig.push(note(apc40.N_SHIFT), note(apc40.N_SHIFT, 0))
    assert any(b is rig.nd1.rows()[0] for b in t.active(DESK))


def shift_does_not_let_a_held_param_go(rig):
    node, _pid, route = modulated(rig)
    rig.nd1.enter(DESK, node)
    rig.push(note(apc40.N_SHIFT), note(apc40.N_SHIFT, 0))
    assert rig.one.table.layer_of(DESK) == "global"
    assert rig.one.table.node_holds(route)


@pytest.mark.parametrize("case", [
    pytest.param(shift_is_the_global_layer_as_it_was, id="shift_is_the_global_layer_as_it_was"),
    pytest.param(shift_does_not_let_a_held_param_go, id="shift_does_not_let_a_held_param_go"),
])
def test_shift_keeps_the_global_layer_and_the_held_route(request, case):
    run_case(request, case)



def a_filled_param_rests_its_modulators_and_they_come_back_on_leave(rig):
    node, pid, route = modulated(rig)
    deck = rig.one
    assert rides(deck, pid)
    assert rig.nd1.enter(DESK, node) is None
    assert deck.table.node_holds(route)
    assert not rides(deck, pid)                # the knob is the param
    assert any(b is route for b in deck.table.routes())     # the row is where it was
    rig.nd1.leave(DESK)
    assert not deck.table.node_holds(route)
    assert rides(deck, pid)


def a_modulators_route_rests_and_comes_back_on_leave(pad_rig):
    pid = params_for(pad_rig.one, 1)[0]
    route = route_on(pad_rig.one, pid)
    saved = route.to_json()
    pass_value(pad_rig.one)
    q = pad_rig.one.reg[pid]
    rode = q.eff_norm
    assert rode != pytest.approx(0.25, abs=1e-3)

    point(pad_rig, pid)
    assert [b.target for b in rows(pad_rig)] == [pid]    # the route keeps no param from filling
    assert pad_rig.one.table.node_holds(route)
    pad_rig.pad.act(pad_rig.one.router)
    pass_value(pad_rig.one)
    assert q.eff_norm == pytest.approx(0.25, abs=1e-6)

    pad_rig.patch.leave_node_mode(1, "gamepad")
    assert not pad_rig.one.table.node_holds(route)
    pass_value(pad_rig.one)
    assert q.eff_norm == pytest.approx(rode, abs=1e-6)
    assert route.to_json() == saved and any(b is route for b in pad_rig.one.table.routes())


def a_new_built_in_lane_counts_as_a_modulator_by_import():
    from hyperspace.routing_sources import BUILTIN_LANES, DECK_SCHEMES
    for scheme in {*BUILTIN_LANES, *DECK_SCHEMES}:
        assert Binding(f"{scheme}:0", "x", "push").is_modulator_route
    assert node_desk.freedoms_of(generic) == []


def a_qualified_modulator_route_rests_as_a_plain_one_does(rig):
    """A qualified LFO counts. Filled, and held off, one rule for both."""
    b, pid = on_first_param(rig, "lfo@launch:0", "push")
    assert b.is_modulator_route and b.scheme == "lfo"
    assert pid in {r.target for r in rig.nd1.rows()}
    assert pid not in rig.nd1._follow(DESK).fit.kept
    assert rig.one.table.node_holds(b)


def a_param_past_the_desk_keeps_its_modulators(rig, monkeypatch):
    node, params = pick_node(rig.one, 3)
    monkeypatch.setattr(apc40, "degrees_of_freedom", lambda: [(f"cc:0:{K1}",)])
    route = Binding("lane@analyzer:0", params[1], "push", 0.5)
    rig.one.table.set_routes([*rig.one.table.routes(), route])
    rig.one.loaded_patch.point_node_mode(1, "midi", node)
    assert params[1] in rig.nd1._follow(DESK).fit.over
    assert not rig.one.table.node_holds(route)


def undo_and_re_pointing_bring_them_back(rig):
    node, pid, _route = modulated(rig)
    deck = rig.one
    other = next(n for n in sorted(deck.loaded_patch._pointable()) if n != node
                 and n != "render:camera")
    undo.install(deck.undo)
    rig.r.t += 10
    deck.undo.tick(rig.r.t)
    rig.nd1.enter(DESK, node)
    assert not rides(deck, pid)
    rig.r.t += 10
    deck.undo.tick(rig.r.t)
    assert deck.undo.undo()
    assert not deck.loaded_patch.node_mode
    assert rides(deck, pid)
    rig.nd1.enter(DESK, node)
    assert not rides(deck, pid)
    params = deck.loaded_patch.node_params
    deck.loaded_patch.node_params = lambda n: params(n) if n == node else []
    deck.loaded_patch.point_node_mode(1, "midi", other)     # another node holds other params
    assert rides(deck, pid)


def a_load_rests_them_again_and_another_load_lets_go(rig):
    node, pid, _route = modulated(rig)
    deck, patch = rig.one, rig.one.loaded_patch
    patch.point_node_mode(1, "midi", node)
    path = Path(patch.save_as("held"))
    patch.leave_node_mode(1, "midi")
    plain = Path(patch.save_as("plain"))
    assert not rides_after_load(deck, patch, path.stem, pid)
    assert rides_after_load(deck, patch, plain.stem, pid)


@pytest.mark.parametrize("case", [
    pytest.param(a_filled_param_rests_its_modulators_and_they_come_back_on_leave, id="a_filled_param_rests_its_modulators_and_they_come_back_on_leave"),
    pytest.param(a_modulators_route_rests_and_comes_back_on_leave, id="a_modulators_route_rests_and_comes_back_on_leave"),
    pytest.param(a_new_built_in_lane_counts_as_a_modulator_by_import, id="a_new_built_in_lane_counts_as_a_modulator_by_import"),
    pytest.param(a_qualified_modulator_route_rests_as_a_plain_one_does, id="a_qualified_modulator_route_rests_as_a_plain_one_does"),
    pytest.param(a_param_past_the_desk_keeps_its_modulators, id="a_param_past_the_desk_keeps_its_modulators"),
    pytest.param(undo_and_re_pointing_bring_them_back, id="undo_and_re_pointing_bring_them_back"),
    pytest.param(a_load_rests_them_again_and_another_load_lets_go, id="a_load_rests_them_again_and_another_load_lets_go"),
])
def test_a_modulator_on_a_held_param_stands_down_and_rides_again(request, case):
    run_case(request, case)



@pytest.mark.slow
def test_what_fills_and_what_is_held_off_are_one_rule(rig):
    """No row both lets its param fill and goes on running."""
    node, params = pick_node(rig.one, 6)
    pid = params[0]
    make = rig.one.table.bindings
    rig.one.loaded_patch.point_node_mode(1, "midi", node)
    for source in ("lfo:0", "lfo@launch:0", "lane@analyzer:0", "env:0", "seq:0", "mod:0", "axis:LX",
                   "axis@p2:LX", f"cc:0:{K2}"):
        for op in ("push", "position", "turn", "abs", "toggle"):
            b = Binding(source, pid, op, 0.5)
            make.append(b)
            rig.one.table.rows_serial += 1
            filled = pid in {r.target for r in rig.nd1.rows()}
            assert filled == rig.one.table.node_holds(b), (source, op)
            make.remove(b)
            rig.one.table.rows_serial += 1


def a_chase_commit_comes_through_a_visit_with_nothing_turned(rig):
    """The look the verb left is where it stands after: a visit is no row lost."""
    node, p, route = committed(rig)
    deck = rig.one
    shown, trim = p.eff_norm, p._trim
    assert rig.nd1.enter(DESK, node) is None
    settle(deck)
    assert deck.table.node_holds(route)
    assert p.eff_norm == pytest.approx(shown)           # the base holds what it showed
    rig.nd1.leave(DESK)
    settle(deck)
    assert p._trim == pytest.approx(trim)
    assert p.eff_norm == pytest.approx(shown), "the route came back and rides what it committed"
    settle(deck, 0.0, 40)                              # on its way home: the look holds
    assert p.eff_norm == pytest.approx(shown)
    assert p._trim == 0.0
    settle(deck, 1.0, 40)                              # home: it rides the new base in full
    assert p.eff_norm > shown


def a_chase_held_into_a_visit_keeps_its_ledger_too(rig):
    node, pid, _route = let_through(rig)
    deck, p = rig.one, rig.one.reg[pid]
    settle(deck)
    deck.reg.base_chase(True)
    settle(deck)
    shown = p.eff_norm
    rig.nd1.enter(DESK, node)
    settle(deck)
    assert p.eff_norm == pytest.approx(shown)
    deck.reg.base_chase(False)
    rig.nd1.leave(DESK)
    settle(deck)
    assert p.eff_norm == pytest.approx(shown)


def a_chase_through_the_mode_commits_and_stays(pad_rig):
    """Hold chase, push a stick, let go of chase, then of the stick."""
    pid = point(pad_rig, *params_for(pad_rig.one, 1))[0]
    reg = pad_rig.one.reg
    q = reg[pid]
    q.set_norm(0.5)
    chase = reg[CHASE_PARAM]
    chase.set(True)
    for _ in range(4):
        step(pad_rig, push(lx=0.5))
    held = q.eff_norm
    assert held != pytest.approx(0.5, abs=1e-3)
    chase.set(False)
    for _ in range(4):
        step(pad_rig, push(lx=0.5))
    for _ in range(4):
        step(pad_rig)
    assert q.eff_norm == pytest.approx(held, abs=1e-3)
    assert q.base == pytest.approx(held, abs=1e-3)


def a_commit_then_a_leave_does_not_jump(pad_rig):
    """The row goes, so `_forget_lost_rows` drops the ledger, and the base has the commit."""
    pid = point(pad_rig, *params_for(pad_rig.one, 1))[0]
    reg = pad_rig.one.reg
    q = reg[pid]
    q.set_norm(0.5)
    chase = reg[CHASE_PARAM]
    chase.set(True)
    for _ in range(4):
        step(pad_rig, push(lx=0.5))
    chase.set(False)
    for _ in range(4):
        step(pad_rig)
    held = q.eff_norm
    pad_rig.patch.leave_node_mode(1, "gamepad")
    for _ in range(3):
        step(pad_rig)
    assert q.eff_norm == pytest.approx(held, abs=1e-3)


def a_knob_turned_in_a_visit_stays_where_it_was_left(rig):
    """What a knob did to a base with a commit in it, on leave as under any route."""
    node, p, _route = committed(rig)
    deck = rig.one
    rig.nd1.enter(DESK, node)
    settle(deck)
    p.set_norm(0.4)
    settle(deck)
    assert p.eff_norm == pytest.approx(0.4)
    rig.nd1.leave(DESK)
    settle(deck)
    assert p.eff_norm == pytest.approx(0.4), "no jump on leave"


@pytest.mark.parametrize("case", [
    pytest.param(a_chase_commit_comes_through_a_visit_with_nothing_turned, id="a_chase_commit_comes_through_a_visit_with_nothing_turned"),
    pytest.param(a_chase_held_into_a_visit_keeps_its_ledger_too, id="a_chase_held_into_a_visit_keeps_its_ledger_too"),
    pytest.param(a_chase_through_the_mode_commits_and_stays, id="a_chase_through_the_mode_commits_and_stays"),
    pytest.param(a_commit_then_a_leave_does_not_jump, id="a_commit_then_a_leave_does_not_jump"),
    pytest.param(a_knob_turned_in_a_visit_stays_where_it_was_left, id="a_knob_turned_in_a_visit_stays_where_it_was_left"),
])
def test_a_chase_through_node_mode_commits_without_a_jump(request, case):
    run_case(request, case)



def a_desk_that_does_not_act_here_holds_nothing(rig):
    node, _pid, route = modulated(rig, rig.two)
    patch = rig.two.loaded_patch
    patch.point_node_mode(1, "midi", node)
    assert not rig.nd2.on_here(DESK) and not rig.two.table.node_holds(route)   # the other Deck
    assert rig.nd2.enter(DESK, node) is None
    assert rig.two.table.node_holds(route)
    assert rig.one.table.node_held() == frozenset()         # no patch reaches another
    real, rig.desk.io.ports.inp, rig.desk.io.ports.out = (rig.desk.io.ports.inp, rig.desk.io.ports.out), None, None
    assert not rig.two.table.node_holds(route)              # the cable's out: they come back
    rig.desk.io.ports.inp, rig.desk.io.ports.out = real
    assert rig.two.table.node_holds(route)


def a_patch_on_the_other_deck_reaches_no_knob_and_no_param(rig):
    """Deck 2 points player 1 while the desk is on deck 1: its rows wait, nothing moves
    there, and deck 1's desk is its own."""
    node, params = pick_node(rig.two)
    assert rig.two.loaded_patch.point_node_mode(1, "midi", node) is None
    assert rig.nd2.rows() and not rig.nd2.on_here(DESK)
    assert rig.nd1.rows() == []
    saved = next(b for b in rig.one.table.desk() if b.source == f"cc:0:{K1}")
    p = rig.two.reg[params[0]]
    was = p.norm
    assert [b.target for b in rig.one.table.dispatch("cc", 0, K1, DESK)] == [saved.target]
    rig.push(cc(K1, 127), cc(K1, 126))
    assert p.norm == was


def a_pad_on_the_other_deck_runs_nothing_here_and_moves_nothing(pad_rig):
    """The rows are drawn dormant; the lanes are the shared half's, so a row left in this
    deck's plan would let a pad on the other reach this patch."""
    pid = point(pad_rig, *params_for(pad_rig.one, 1))[0]
    q = pad_rig.one.reg[pid]
    q.set_norm(0.5)
    pad_rig.meta.point(ROLE, pad_rig.two)
    assert pad_rig.one.table.node_routes() == []
    assert pad_rig.one.table.node_held() == frozenset()
    assert rows(pad_rig)                                 # what it would have waits
    assert gamepad.AX_LX not in pad_rig.one.router.claimed("axis")
    step(pad_rig, push(lx=1.0), pad_rig.two)
    feed(pad_rig.one.router, np.zeros(32))
    pad_rig.one.router.modulate(DT, 100.0)
    pad_rig.one.reg.apply()
    assert q.eff_norm == pytest.approx(0.5, abs=1e-6)
    h = next(h for h in pad_rig.nd1.held() if h.role == ROLE)
    assert not h.on_here


def a_patch_on_the_other_deck_reaches_no_pad_here(pad_rig):
    pid = point(pad_rig, *params_for(pad_rig.two, 1), deck=pad_rig.two)[0]
    assert pad_rig.two.table.node_rows(ROLE) and pad_rig.two.table.node_routes() == []
    assert pad_rig.one.table.node_rows(ROLE) == []
    q = pad_rig.two.reg[pid]
    q.set_norm(0.5)
    yaw = pad_rig.one.reg["shape.1.orientation.y"].base
    for _ in range(3):
        step(pad_rig, push(lx=1.0))                      # the pad's on deck 1: its view orbits
    assert pad_rig.one.reg["shape.1.orientation.y"].base != pytest.approx(yaw, abs=1e-6)
    feed(pad_rig.two.router, np.zeros(32))
    pad_rig.two.router.modulate(DT, 100.0)
    pad_rig.two.reg.apply()
    assert q.eff_norm == pytest.approx(0.5, abs=1e-6)


def a_pad_on_the_other_deck_moves_no_face_here(tmp_path, monkeypatch):
    """The panel shows one deck; a pad driving the other says nothing about its dials."""
    from support.ui_shell import build_rig

    faces, _ = spy(monkeypatch)
    with build_rig(tmp_path) as r:
        pad = ScriptedPad()
        r.panel.pad = pad
        x, y = at(100)
        pad.frame(axes=[x, -y, -x, y, -1.0, -1.0])
        ctx = devices.Context(reg=r.reg, table=r.router.table)
        where = SimpleNamespace(deck=SimpleNamespace(reg=r.reg, router=r.router))
        dev = devices.PadDevice("pad", None, ctx, io=pad)
        dev.point(where)
        r.panel.devices = devices.DeviceRegistry(devices=[dev], ctx=ctx)
        assert here(r.panel)
        pane(r.panel, pad)
        assert any(faces[-1][0]) or any(faces[-2][0])
        where.deck = SimpleNamespace(reg=Registry(), router=None)
        assert not here(r.panel)
        pane(r.panel, pad)
        assert faces[-1][0] == [0.0] * gp.DIAL and faces[-2][0] == [0.0] * gp.DIAL


@pytest.mark.parametrize("case", [
    pytest.param(a_desk_that_does_not_act_here_holds_nothing, id="a_desk_that_does_not_act_here_holds_nothing"),
    pytest.param(a_patch_on_the_other_deck_reaches_no_knob_and_no_param, id="a_patch_on_the_other_deck_reaches_no_knob_and_no_param"),
    pytest.param(a_pad_on_the_other_deck_runs_nothing_here_and_moves_nothing, id="a_pad_on_the_other_deck_runs_nothing_here_and_moves_nothing"),
    pytest.param(a_patch_on_the_other_deck_reaches_no_pad_here, id="a_patch_on_the_other_deck_reaches_no_pad_here"),
    pytest.param(a_pad_on_the_other_deck_moves_no_face_here,
                 id="a_pad_on_the_other_deck_moves_no_face_here"),
])
def test_a_desk_or_pad_on_the_other_deck_reaches_nothing_here(request, case):
    run_case(request, case)



def enter_is_an_edit_of_the_patch_looked_at_and_brings_the_desk(rig):
    node, params = pick_node(rig.two)
    assert rig.meta.pointer(DESK).deck is rig.one
    assert rig.nd2.enter(DESK, node) is None
    assert rig.meta.pointer(DESK).deck is rig.two
    assert rig.two.loaded_patch.node_mode.of(1, "midi") == node
    assert not rig.one.loaded_patch.node_mode
    assert rig.meta.players.get(1).duty == Duty.ON_AIR      # the duty stays
    rig.push()
    mine, theirs = rig.two.reg[params[0]], rig.one.reg[params[0]]
    theirs_was = theirs.norm
    rig.push(cc(K1, 127))
    for _ in range(40):
        rig.r.t += 0.05
        rig.push()
    assert mine.norm == pytest.approx(1.0, abs=0.02)
    assert theirs.norm == theirs_was
    rig.meta.move_player(1, Duty.ON_AIR)                    # moving the player brings it back
    assert rig.meta.pointer(DESK).deck is rig.one


def entering_where_it_is_already_saved_brings_the_desk_and_edits_nothing(rig):
    """The operator's attach: the patch already says this node, its player is elsewhere."""
    node, _ = pick_node(rig.two)
    patch = rig.two.loaded_patch
    patch.point_node_mode(1, "midi", node)
    steps = len(rig.two.undo.stack)
    assert not rig.nd2.on_here(DESK)
    assert rig.nd2.enter(DESK, node) is None
    assert rig.nd2.on_here(DESK) and len(rig.two.undo.stack) == steps


def re_pointing_is_one_undo_step_and_the_rows_follow(rig):
    node, _ = pick_node(rig.one)
    other = next(n for n in sorted(rig.one.loaded_patch._pointable())
                 if n != node and rig.nd1.refusal(DESK, n) is None)
    undo.install(rig.one.undo)
    rig.r.t += 10
    rig.one.undo.tick(rig.r.t)
    rig.nd1.enter(DESK, node)
    first = [b.target for b in rig.nd1.rows()]
    rig.r.t += 10
    rig.one.undo.tick(rig.r.t)
    rig.nd1.enter(DESK, other)
    second = [b.target for b in rig.nd1.rows()]
    assert first != second
    rig.r.t += 10
    rig.one.undo.tick(rig.r.t)
    sig = rig.one.loaded_patch.node_mode
    assert rig.one.undo.undo()
    assert sig != rig.one.loaded_patch.node_mode
    assert [b.target for b in rig.nd1.rows()] == first


def a_chip_per_controller_and_entering_is_one_undo_step(tmp_path):
    p = make_pad_rig(tmp_path, desk=True)
    assert [(h.role, h.kind) for h in p.nd1.held()] == [(DESK, node_desk.KIND), (ROLE, node_desk.PAD_KIND)]
    pids = params_for(p.one)
    p.patch.node_params = lambda _n: pids
    node = a_node(p.one)
    undo.install(p.one.undo)
    p.one.undo.tick(p.r.t)
    p.r.t += 2
    assert p.nd1.enter(ROLE, node) is None
    p.one.undo.tick(p.r.t)
    assert p.patch.node_mode.of(1, "gamepad") == node and rows(p)
    assert p.patch.node_mode.of(1, "midi") is None        # the desk's chip is its own
    p.r.t += 2
    p.one.undo.tick(p.r.t)
    p.one.undo.undo()
    assert p.patch.node_mode.of(1, "gamepad") is None and not rows(p)
    undo.install(None)


def enter_brings_the_pad_and_a_load_moves_no_pointer(pad_rig):
    nd2 = pad_rig.nd2
    pids = params_for(pad_rig.two, 3)
    pad_rig.two.loaded_patch.node_params = lambda _n: pids
    node = a_node(pad_rig.two)
    assert pad_rig.meta.pointer(ROLE).deck is pad_rig.one
    assert nd2.enter(ROLE, node) is None
    assert pad_rig.meta.pointer(ROLE).deck is pad_rig.two
    assert pad_rig.two.loaded_patch.node_mode.of(1, "gamepad") == node
    assert pad_rig.two.table.node_routes()
    nd2.leave(ROLE)
    assert pad_rig.two.loaded_patch.node_mode.of(1, "gamepad") is None
    assert pad_rig.meta.pointer(ROLE).deck is pad_rig.two    # it stays on this `Deck`


@pytest.mark.parametrize("case", [
    pytest.param(enter_is_an_edit_of_the_patch_looked_at_and_brings_the_desk, id="enter_is_an_edit_of_the_patch_looked_at_and_brings_the_desk"),
    pytest.param(entering_where_it_is_already_saved_brings_the_desk_and_edits_nothing, id="entering_where_it_is_already_saved_brings_the_desk_and_edits_nothing"),
    pytest.param(re_pointing_is_one_undo_step_and_the_rows_follow, id="re_pointing_is_one_undo_step_and_the_rows_follow"),
    pytest.param(a_chip_per_controller_and_entering_is_one_undo_step, id="a_chip_per_controller_and_entering_is_one_undo_step"),
    pytest.param(enter_brings_the_pad_and_a_load_moves_no_pointer, id="enter_brings_the_pad_and_a_load_moves_no_pointer"),
])
def test_enter_moves_the_pointer_and_is_one_undo_step(request, case):
    run_case(request, case)



def a_load_moves_no_pointer(rig, tmp_path):
    node, _ = pick_node(rig.one)
    patch = rig.two.loaded_patch
    patch.point_node_mode(1, "midi", node)
    path = Path(patch.save_as("pointing"))
    patch.leave_node_mode(1, "midi")
    assert rig.meta.pointer(DESK).deck is rig.one
    patch.load(path.stem)
    assert patch.node_mode.of(1, "midi") == node
    assert rig.meta.pointer(DESK).deck is rig.one
    assert rig.nd2.rows() and rig.nd1.rows() == []


def a_copy_on_air_carries_the_pointing_and_its_rows_wait(rig):
    node, _ = pick_node(rig.one)
    rig.nd1.enter(DESK, node)
    rig.meta.copy_on_air()
    assert rig.two.loaded_patch.node_mode.of(1, "midi") == node
    assert rig.meta.pointer(DESK).deck is rig.one
    assert not rig.nd2.on_here(DESK) and rig.nd2.rows()


def two_patches_point_the_desk_each_on_its_own_deck(rig):
    node, params = pick_node(rig.one)
    rig.one.loaded_patch.point_node_mode(1, "midi", node)
    make_small(rig.two, params[-1])
    rig.two.loaded_patch.point_node_mode(1, "midi", node)
    assert rig.nd1.rows()[0].target == params[0]
    assert rig.nd2.rows()[0].target == params[-1]
    assert rig.nd1.rows()[0] is not rig.nd2.rows()[0]


@pytest.mark.parametrize("case", [
    pytest.param(a_load_moves_no_pointer, id="a_load_moves_no_pointer"),
    pytest.param(a_copy_on_air_carries_the_pointing_and_its_rows_wait, id="a_copy_on_air_carries_the_pointing_and_its_rows_wait"),
    pytest.param(two_patches_point_the_desk_each_on_its_own_deck, id="two_patches_point_the_desk_each_on_its_own_deck"),
])
def test_a_load_moves_no_pointer_and_copy_on_air_carries_it(request, case):
    run_case(request, case)



def a_knob_moves_the_nodes_param_and_its_ring_says_so(rig):
    node, params = pick_node(rig.one)
    rig.one.loaded_patch.point_node_mode(1, "midi", node)
    rig.push()
    mark = len(rig.r.out.sent)
    p = rig.one.reg[params[0]]
    rig.push(cc(K1, 127))
    for _ in range(40):
        rig.r.t += 0.05
        rig.push()
    assert p.norm == pytest.approx(1.0, abs=0.02)
    rings = [m.value for m in rig.r.out.sent[mark:]
             if m.type == "control_change" and m.control == K1]
    assert rings and rings[-1] == 127


def a_stick_pushes_and_the_look_comes_back_on_release(pad_rig):
    pid = point(pad_rig, *params_for(pad_rig.one, 1))[0]
    q = pad_rig.one.reg[pid]
    q.set_norm(0.5)
    for axis, want in ((push(lx=1.0), 1.0), (push(lx=-1.0), 0.0)):
        for _ in range(3):
            step(pad_rig, axis)
        assert q.eff_norm == pytest.approx(want, abs=1e-6)
    for _ in range(3):
        step(pad_rig)
    assert q.eff_norm == pytest.approx(0.5, abs=1e-6)


def a_stick_at_rest_moves_nothing_when_the_mode_goes_up(pad_rig):
    pids = params_for(pad_rig.one, 6)
    for i, pid in enumerate(pids):
        pad_rig.one.reg[pid].set_norm(0.2 + 0.1 * i)
    before = [pad_rig.one.reg[p].eff_norm for p in pids]
    point(pad_rig, *pids)
    for _ in range(4):
        step(pad_rig)
    assert [pad_rig.one.reg[p].eff_norm for p in pids] == pytest.approx(before, abs=1e-9)


def a_trigger_takes_the_whole_throw(pad_rig):
    pids = params_for(pad_rig.one, 5)
    point(pad_rig, *pids)
    q = pad_rig.one.reg[pids[4]]
    q.set_norm(0.0)
    for _ in range(3):
        step(pad_rig, push(lt=1.0))
    assert q.eff_norm == pytest.approx(1.0, abs=1e-6)


@pytest.mark.parametrize("case", [
    pytest.param(a_knob_moves_the_nodes_param_and_its_ring_says_so, id="a_knob_moves_the_nodes_param_and_its_ring_says_so"),
    pytest.param(a_stick_pushes_and_the_look_comes_back_on_release, id="a_stick_pushes_and_the_look_comes_back_on_release"),
    pytest.param(a_stick_at_rest_moves_nothing_when_the_mode_goes_up, id="a_stick_at_rest_moves_nothing_when_the_mode_goes_up"),
    pytest.param(a_trigger_takes_the_whole_throw, id="a_trigger_takes_the_whole_throw"),
])
def test_a_knob_or_stick_drives_its_filled_param_and_releases_to_base(request, case):
    run_case(request, case)



def an_armed_learn_lands_on_a_filled_knob_and_says_it_is_under(rig):
    node, params = pick_node(rig.one)
    t = rig.one.table
    patch = rig.one.loaded_patch
    patch.point_node_mode(1, "midi", node)
    rig.push()
    other = next(p.id for p in rig.one.reg if p.modulatable and p.id not in params
                 and routing.meta_refusal(p.id) is None and p.kind.name == "CONTINUOUS")
    rig.one.learn.arm(other)
    rig.push(cc(K2, 64))
    assert any(b.target == other and b.source == f"cc:0:{K2}" for b in t.desk())
    assert "under node mode" in rig.one.learn.last
    patch.leave_node_mode(1, "midi")
    assert [b.target for b in t.dispatch("cc", 0, K2, DESK)] == [other]


def a_learn_is_not_invariant_on_a_filled_knob(rig):
    node, _ = pick_node(rig.one)
    rig.one.loaded_patch.point_node_mode(1, "midi", node)
    assert not rig.one.table.is_invariant(Binding(f"cc:0:{K1}", ""))
    assert learn.blocked(rig.one.table, f"cc:0:{K1}") is None


def a_pairs_consent_does_not_ask_about_a_derived_row(rig):
    node, _ = pick_node(rig.one)
    rig.one.loaded_patch.point_node_mode(1, "midi", node)
    t = rig.one.table
    assert rig.nd1.rows()
    new = Binding("pair:hat.N/hat.S", rig.nd1.rows()[0].target, "push", 1.0)
    assert not [x for x in learn.pole_rows(t, new) if any(x is r for r in rig.nd1.rows())]
    landed = []
    assert learn.propose_row(t, Binding("cc:0:48", "x", "abs", layer="preset"),
                             lambda: landed.append(1)) is None and landed == [1]


@pytest.mark.parametrize("case", [
    pytest.param(an_armed_learn_lands_on_a_filled_knob_and_says_it_is_under, id="an_armed_learn_lands_on_a_filled_knob_and_says_it_is_under"),
    pytest.param(a_learn_is_not_invariant_on_a_filled_knob, id="a_learn_is_not_invariant_on_a_filled_knob"),
    pytest.param(a_pairs_consent_does_not_ask_about_a_derived_row, id="a_pairs_consent_does_not_ask_about_a_derived_row"),
])
def test_learn_on_a_filled_control_lands_and_says_under_node_mode(request, case):
    run_case(request, case)



def test_a_route_deleted_in_a_visit_clears_the_trim(rig):
    """A param none of whose rows is left forgets its ledger, visit or no visit."""
    node, p, route = committed(rig)
    deck = rig.one
    rig.nd1.enter(DESK, node)
    settle(deck)
    assert p._trim
    deck.table.remove(route)
    settle(deck)
    assert p._trim == 0.0


def test_fine_scales_a_node_mode_knob_without_a_jump(rig):
    """SEND B stays FINE. A knob node mode fills creeps while held, and takes up
    from where it is when let go: the ring goes out again, so no jump."""
    node, params = pick_node(rig.one)
    rig.one.loaded_patch.point_node_mode(1, "midi", node)
    rig.one.table.slew = 0.0
    rig.push()
    p, row = rig.one.reg[params[0]], rig.nd1.rows()[0]
    p.set_norm(0.5)
    rig.push()
    at = p.norm
    fine = note(apc40.N_SEND_B)
    rig.push(fine)
    assert rig.one.reg[routing.FINE_PARAM].value
    was = round(at * 127)
    rig.push(cc(K1, was + 10))
    moved = p.norm - at
    assert 0 < moved < 10 / 127 / 2         # a tenth as far
    mark = len(rig.r.out.sent)
    rig.push(note(apc40.N_SEND_B, 0))
    rig.push()
    ring = [m.value for m in rig.r.out.sent[mark:]
            if m.type == "control_change" and m.control == K1]
    assert ring == [round(p.norm * 127)]    # re-based onto the param
    assert row.caught
    rest = p.norm
    rig.push(cc(K1, ring[0] + 1))           # the next detent is a detent
    assert abs(p.norm - rest) < 3 / 127


def test_node_rows_survive_a_device_reapply(rig):
    node, _ = pick_node(rig.one)
    rig.one.loaded_patch.point_node_mode(1, "midi", node)
    row, keeper = rig.nd1.rows()[0], rig.one.table.node_desk
    rig.devs.entries = [{"role": DESK, "kind": "midi", "profile": "apc40", "enabled": True}]
    rig.devs.apply([dict(e) for e in rig.devs.entries])         # nothing changed: it stays
    for told in rig.devs.listeners:
        told()
    assert rig.one.table.node_desk is keeper and rig.nd1.rows()[0] is row



def test_the_sequencer_page_and_node_mode_stand_together(rig):
    node, _ = pick_node(rig.one)
    t = rig.one.table
    rig.one.loaded_patch.point_node_mode(1, "midi", node)
    page = SimpleNamespace(rows=lambda: [Binding("note:0:53", "seq.1.1", "toggle")])
    t.set_page(page)
    try:
        controls = {b.control for b in t.active(DESK)}
        assert ("note", 0, 53) in controls and ("cc", 0, K1) in controls
        assert t.dispatch("cc", 0, K1, DESK)[0] is rig.nd1.rows()[0]
    finally:
        t.set_page(None)