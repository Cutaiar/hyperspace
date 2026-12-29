"""The params a picker offers, read by rule through the control API: each rule
keeps the params its combo or menu may offer, as rows of values, narrowed by
ids and less one; the list is kept while the registry and the macros stand;
an unknown rule or argument is refused; and a performer reads none of it."""

from __future__ import annotations

import pytest
from support.undo import SETTLE, boot

from hyperspace import graphview, routing, surface, undo
from hyperspace.params import Kind, part_of
from hyperspace.routing import Sub
from hyperspace.surface import ClientsDevice, picks
from hyperspace.surface.refusal import BAD_COMMAND, ROLE

BRIGHT = "shape.1.bright"
GAIN = "band.analyzer.gain"


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    undo.install(r.undo)
    r.api = surface.Surface(deck=r.deck)
    r.cd = ClientsDevice(r.api)
    r.panel = r.api.hello("panel", role=surface.PANEL)
    for _ in range(SETTLE):
        r.reg.apply()
    yield r
    undo.install(None)


def _ids(r, rule, **args):
    return [p["id"] for p in r.api.params(r.panel, rule, **args)]


def test_a_row_is_what_a_picker_draws_of_a_param(rig):
    (row,) = rig.api.params(rig.panel, "any", ids=[BRIGHT])
    p = rig.reg[BRIGHT]
    assert row == {"id": BRIGHT, "label": p.label, "group": p.group,
                   "group_word": row["group_word"], "kind": "continuous", "tip": p.tip or "",
                   "alias": False, "modulatable": True, "meta": None, "shared": False}
    assert row["group_word"]
    (gain,) = rig.api.params(rig.panel, "any", ids=[GAIN])
    assert gain["meta"] == routing.meta_refusal(GAIN) and gain["shared"]
    assert not gain["modulatable"]


def test_the_route_rule_keeps_the_modulatable_params_and_no_alias_or_meta_param(rig):
    reg = rig.reg
    ids = _ids(rig, "route")
    assert ids == [p.id for p in reg if p.modulatable and not p.alias]
    assert BRIGHT in ids and GAIN not in ids
    assert {f"macro.{k}" for k in range(1, 9)} <= set(ids)
    assert not [i for i in ids if part_of(reg[i]) == "shared_meta"]


def test_the_desk_and_pad_rules_keep_where_a_control_may_go(rig):
    reg = rig.reg
    desk, pad = _ids(rig, "desk"), _ids(rig, "pad")
    assert desk == [p.id for p in reg if routing.desk_target(p)]
    assert routing.SHIFT_PARAM not in desk and routing.SAVE_PARAM not in desk and GAIN not in desk
    assert GAIN in pad and routing.SHIFT_PARAM not in pad and routing.SAVE_PARAM not in pad
    assert not [i for i in pad if reg[i].kind is Kind.TEXT]
    assert picks.desk_target(reg[BRIGHT]) and not picks.desk_target(reg[GAIN])
    assert picks.pad_target(reg[GAIN]) and picks.route_target(reg[BRIGHT])


def test_the_base_rule_keeps_a_persisted_performance_param_and_no_macro(rig):
    reg = rig.reg
    ids = _ids(rig, "base")
    assert BRIGHT in ids and GAIN not in ids and "tempo.bpm" not in ids
    assert not [i for i in ids if reg[i].group == "macro"]
    assert all(routing.base_refusal(i, reg) is None for i in ids)
    assert not [i for i in ids if reg[i].kind in (Kind.TRIGGER, Kind.TEXT)]


def test_the_scale_rule_keeps_continuous_shared_meta_params_less_the_rows_own_target(rig):
    reg = rig.reg
    ids = _ids(rig, "scale")
    assert GAIN in ids and BRIGHT not in ids and not [i for i in ids if i.startswith("macro.")]
    assert all(reg[i].kind is Kind.CONTINUOUS and not reg[i].alias for i in ids)
    assert all(part_of(reg[i]) == "shared_meta" for i in ids)
    assert GAIN not in _ids(rig, "scale", but=GAIN) and len(_ids(rig, "scale", but=GAIN)) == len(ids) - 1


def test_the_macro_rule_keeps_the_knobs_and_with_free_those_doing_nothing_yet(rig):
    table = rig.table
    knobs = _ids(rig, "macro")
    assert knobs == [p.id for p in rig.reg.group("macro")] and knobs
    table.set_macros({})
    assert _ids(rig, "macro", free=True) == knobs
    table.add_sub(knobs[0], Sub(base=BRIGHT), rig.reg)
    assert _ids(rig, "macro", free=True) == knobs[1:]        # read again: the macros moved
    table.set_macro_label(knobs[1], "amt")
    assert _ids(rig, "macro", free=True) == knobs[2:]


def test_the_node_rule_keeps_a_canvas_nodes_params_in_its_order(rig):
    node = next(n for n in ("shape.1", "render:shape.1") if graphview.param_ids(rig.reg, n))
    assert _ids(rig, "node", node=node) == graphview.param_ids(rig.reg, node)


def test_ids_narrow_a_rule_to_what_it_keeps_of_them(rig):
    assert _ids(rig, "route", ids=[GAIN, BRIGHT]) == [BRIGHT]
    assert _ids(rig, "any", ids=["shape.9.gone"]) == []


def test_the_list_is_kept_while_the_registry_stands(rig):
    first = rig.api.params(rig.panel, "route")
    assert rig.api.params(rig.panel, "route") is first
    rig.reg.serial += 1
    again = rig.api.params(rig.panel, "route")
    assert again is not first and again == first


@pytest.mark.parametrize("rule, args", [
    ("every", {}), ("route", {"ids": "shape.1.bright"}), ("route", {"ids": [3]}),
    ("route", {"but": 3}), ("macro", {"free": "yes"}), ("node", {}), ("any", {"node": ["x"]}),
    ("route", {"where": 1}),
])
def test_a_rule_or_an_argument_it_does_not_know_is_refused(rig, rule, args):
    assert rig.api.params(rig.panel, rule, **args).code == BAD_COMMAND


def test_a_performer_reads_no_picker(rig):
    t = rig.api.hello("telephone")
    assert rig.api.params(t, "route").code == ROLE


def test_a_row_no_lane_may_drive_says_why_it_is_dormant():
    assert picks.undriven(GAIN) == f"{routing.meta_refusal(GAIN)} — the row is dormant"
    assert picks.undriven(BRIGHT) == f"{BRIGHT} is not modulatable — the row is dormant"
