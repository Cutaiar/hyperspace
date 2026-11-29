"""Plan 57 (NM0): node mode's saved form, the fill it derives its rows from, and
the cable kind, on a scratch home; no behaviour yet (N1, N2)."""

import json
from pathlib import Path

import pytest

from hyperspace import gamepad, graphview, headless, loadable, nodemode, routing, ui_graph
from hyperspace.nodemode import NodeMode, Slot, fill
from hyperspace.pads import models
from hyperspace.params import Param

ENTRY = {"player": 2, "controller": "gamepad", "node": "macro.1"}


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    home = tmp_path_factory.mktemp("nodemode")
    return headless.make_app(home)


def save(app, name: str) -> bytes:
    return Path(app.loaded_patch.save_as(name)).read_bytes()


def load(app, stem: str) -> str:
    app.lib.load(loadable.GROUP, stem)
    return app.lib.current(loadable.GROUP) or stem


# ---- the saved form ----

def test_the_entries_read_in_one_order_and_another_node_just_switches():
    a, _ = NodeMode.read([ENTRY, {"player": 1, "controller": "midi", "node": "macro.2"}])
    b = NodeMode().pointing(2, "gamepad", "macro.1").pointing(1, "midi", "macro.2")
    assert a == b and a.to_json()[0]["player"] == 1
    moved = a.pointing(2, "gamepad", "macro.3")
    assert moved.of(2, "gamepad") == "macro.3" and len(moved.entries) == 2
    assert moved.leaving(2, "gamepad").of(2, "gamepad") is None


@pytest.mark.parametrize("bad", [
    "nope", [3], [{"player": 5, "controller": "midi", "node": "x"}],
    [{"player": True, "controller": "midi", "node": "x"}],
    [{"player": 1, "node": "x"}], [{"player": 1, "controller": "midi", "node": ""}],
])
def test_what_is_not_an_entry_is_said_and_left_out(bad):
    got, notes = NodeMode.read(bad)
    assert not got and notes == [nodemode.BAD_ENTRY]


def test_a_second_entry_for_one_controller_loses_and_a_kind_unknown_here_is_kept():
    got, notes = NodeMode.read([ENTRY, {**ENTRY, "node": "macro.2"},
                                {"player": 1, "controller": "theremin", "node": "macro.1"}])
    assert got.of(2, "gamepad") == "macro.1" and got.of(1, "theremin") == "macro.1"
    assert notes == [nodemode.TWICE.format(player=2, controller="gamepad", node="macro.1")]


def test_a_loadable_says_the_key_one_entry_a_line():
    text = loadable.dumps({"schema": loadable.SAVE_SCHEMA, "node_mode": [ENTRY, ENTRY]})
    assert f'  {json.dumps(ENTRY)},\n  {json.dumps(ENTRY)}\n' in text


# ---- the row map: derived, never saved ----

def test_the_params_fill_the_freedoms_in_order():
    got = fill(["a", "b"], [("axis:LX",), ("axis:LY",), ("axis:RX",)])
    assert got.slots == (Slot(("axis:LX",), "a"), Slot(("axis:LY",), "b"))
    assert not got.over and not got.kept and got.too_many("render:acid") is None


def test_a_mapping_on_the_node_stays_and_the_rest_fill_what_is_left():
    got = fill(["a", "b", "c"], [("axis:LX",), ("axis:LY",), ("axis:RX",)],
               rows=[("axis:LX", "b"), ("axis:RY", "elsewhere")])
    assert got.kept == ("b",)
    assert got.slots == (Slot(("axis:LY",), "a"), Slot(("axis:RX",), "c"))


def test_another_players_mapping_stays_and_takes_no_freedom_of_this_controller():
    got = fill(["a", "b"], [("axis:LX",), ("axis:LY",)], rows=[("axis:LX", "a")], qualifier="p2")
    assert got.kept == ("a",) and got.slots == (Slot(("axis:LX",), "b"),)
    got = fill(["a", "b"], [("axis:LX",), ("axis:LY",)], rows=[("axis@p2:LX", "a")],
               qualifier="p2")
    assert got.slots == (Slot(("axis:LY",), "b"),)


def test_a_node_that_does_not_fit_lists_what_is_over_and_does_not_page():
    got = fill(["a", "b", "c"], [("axis:LX",)])
    assert got.slots == (Slot(("axis:LX",), "a"),) and got.over == ("b", "c")
    assert got.too_many("render:acid") == nodemode.TOO_MANY.format(node="acid", params="b, c")


def test_a_pair_is_one_degree_of_freedom_and_a_row_on_it_takes_both_poles():
    pair = ("hat:N", "hat:S")
    assert fill(["a", "b"], [pair, ("axis:LX",)]).slots[0] == Slot(pair, "a")
    assert nodemode.own_sources("pair:hat.N/hat.S") == pair
    assert nodemode.own_sources("pair@p2:hat.N/hat.S") == ()
    got = fill(["a", "b"], [pair, ("axis:LX",)], rows=[("pair:hat.N/hat.S", "a")])
    assert got.slots == (Slot(("axis:LX",), "b"),)
    got = fill(["a"], [pair, ("axis:LX",)], rows=[("hat:N", "a")])
    assert got.kept == ("a",) and not got.slots


def test_a_row_elsewhere_takes_its_freedom_so_one_stick_never_moves_two_things():
    got = fill(["a"], [("axis:LX",), ("axis:LY",)], rows=[("axis:LX", "fx.other.mix")])
    assert got.slots == (Slot(("axis:LY",), "a"),) and not got.kept


def test_a_pair_no_pad_can_have_takes_no_freedom():
    assert nodemode.own_sources("pair:UP/NOPE") == ()
    pair = ("hat:N", "hat:S")
    assert fill(["a"], [pair], rows=[("pair:UP/NOPE", "x")]).slots == (Slot(pair, "a"),)


def test_one_file_fills_what_each_controller_has():
    """Why no row is saved: the patch names a player, and the map is that
    controller's. On the shipped factories, not a stand-in."""
    params = [f"p{i}" for i in range(40)]
    xbox = gamepad.degrees_of_freedom()
    joycon = gamepad.degrees_of_freedom(models.MODELS["joycon-l"])
    assert len(fill(params, xbox).slots) == len(xbox) != len(joycon)
    assert len(fill(params, joycon).slots) == len(joycon)
    assert fill(params, xbox) == fill(params, xbox)                 # one map


def test_a_meta_param_is_never_filled(app):
    reg = app.reg
    assert routing.meta_refusal("master.gain") is not None
    assert "master.gain" not in nodemode.fillable(reg, ["master.gain"])
    assert nodemode.enter_refusal(reg, "render:out", ["master.gain"]) == (
        nodemode.ONLY_META.format(node="out"))


def test_a_desk_fills_continuous_params_then_dropdowns_and_a_pad_only_continuous(app):
    """Plan 86 (rows 1061, 1062): no alias and no meta param, ever. A desk fills
    the continuous params and then the dropdowns a knob can hold, after every
    continuous one, so a map made before dropdowns filled is the same map; a pad's
    rows are routes, and only continuous, modulatable params."""
    reg = app.reg
    ids = [p.id for p in reg]
    got = nodemode.fillable(reg, ids)
    assert got and all(not reg[p].alias and routing.meta_refusal(p) is None for p in got)
    kinds = [reg[p].kind for p in got]
    assert set(kinds) == {nodemode.Kind.CONTINUOUS, nodemode.Kind.ENUM}
    first_enum = kinds.index(nodemode.Kind.ENUM)
    assert all(k is nodemode.Kind.ENUM for k in kinds[first_enum:])
    assert got[:first_enum] == [p for p in ids if p in set(got[:first_enum])]
    assert all(len(reg[p].names) >= 2 and not callable(reg[p].choices) for p in got[first_enum:])
    padded = nodemode.fillable(reg, ids, routed=True)
    assert set(padded) <= set(got[:first_enum])
    assert all(reg[p].modulatable for p in padded)


def test_a_dropdown_with_one_choice_or_a_list_asked_each_time_is_not_filled(app):
    reg = app.reg
    shape = reg["view.shape"]
    assert nodemode.fillable(reg, ["view.shape"]) == ["view.shape"]
    assert nodemode.fillable(reg, ["view.shape"], routed=True) == []
    one = Param("t.one", "one", nodemode.Kind.ENUM, choices=["only"])
    asked = Param("t.asked", "asked", nodemode.Kind.ENUM, choices=lambda: ["a", "b"])
    fake = {"t.one": one, "t.asked": asked, "view.shape": shape}
    assert nodemode.fillable(fake, ["t.one", "t.asked", "view.shape"]) == ["view.shape"]


def test_a_node_of_only_dropdowns_lets_a_desk_and_a_pad_in(app):
    """A pad fills a dropdown on a button (plan 86, row 1062), not on its sticks."""
    reg = app.reg
    ids = ["view.shape", "view.inst_layout"]
    assert nodemode.enter_refusal(reg, "render:view", ids) is None
    assert nodemode.enter_refusal(reg, "render:view", ids, routed=True) is None
    assert nodemode.fillable(reg, ids, routed=True) == []
    assert nodemode.dropdowns(reg, ids) == ids


def test_you_enter_with_a_node_selected_and_a_node_with_no_params_cannot(app):
    reg = app.reg
    assert nodemode.enter_refusal(reg, None, []) == nodemode.NO_NODE
    assert nodemode.enter_refusal(reg, "render:acid", []) == nodemode.NO_PARAMS.format(node="acid")
    discrete = next(p.id for p in reg if p.kind is nodemode.Kind.TOGGLE
                    and routing.meta_refusal(p.id) is None)
    mixed = ["master.gain", discrete]                       # not only the meta one's fault
    assert nodemode.enter_refusal(reg, "render:acid", mixed) == (
        nodemode.NO_FILLABLE.format(node="acid"))
    pid = nodemode.fillable(reg, [p.id for p in reg])[0]
    assert nodemode.enter_refusal(reg, "render:acid", [pid]) is None


# ---- the cable ----

def test_a_node_mode_cable_is_its_own_kind_drawn_and_labelled():
    c = graphview.node_mode_cable(2, "src", "dst", "LX", "Mix")
    assert c.kind == graphview.NODE_MODE and not c.dormant and not c.off
    assert c.label == "node mode: player 2, LX → Mix"
    asleep = graphview.node_mode_cable(2, "src", "dst", "LX", "Mix", dormant=True)
    assert asleep.dormant and asleep.off and "other Deck" in asleep.label


def test_its_colour_is_no_other_cables_and_not_white(monkeypatch):
    k = ui_graph.KIND_COLOURS[graphview.NODE_MODE]
    rgb = (k.x, k.y, k.z)
    assert all(rgb != (o.x, o.y, o.z) for o in ui_graph.COLOURS.values())
    assert min(rgb) < 0.5                                   # no white, no grey
    seen = {}
    monkeypatch.setattr(ui_graph.ed, "link",
                        lambda lid, a, b, col, thick: seen.update(col=col))
    st = {}
    monkeypatch.setattr(ui_graph, "_id", lambda st, key: 1)
    ui_graph._cable(st, graphview.node_mode_cable(1, "a", "b", "LX", "Mix"))
    assert (seen["col"].x, seen["col"].y, seen["col"].z, seen["col"].w) == (*rgb, k.w)
    ui_graph._cable(st, graphview.node_mode_cable(1, "a", "b", "LX", "Mix", dormant=True))
    assert seen["col"].w == pytest.approx(ui_graph.DORMANT_ALPHA)


def test_a_bundle_of_only_node_mode_cables_is_its_colour_and_a_mix_is_not():
    """Nodes start collapsed, so the bundle is what the owner sees."""
    node = graphview.node_mode_cable(1, "a", "b", "LX", "Mix")
    route = graphview.VCable("r", "a", "b")
    green = ui_graph.KIND_COLOURS[graphview.NODE_MODE]
    assert ui_graph._bundle_colour(graphview.VBundle("b", "x", "y", cables=[node])) is green
    mixed = graphview.VBundle("b", "x", "y", cables=[node, route])
    assert ui_graph._bundle_colour(mixed) is ui_graph.COLOURS[graphview.VALUE]


def test_a_node_mode_cable_cannot_be_deleted_as_a_cable():
    """A delete goes through the kind's table: this kind's refuses, in words (leaving
    node mode is the chip's, N1b)."""
    st, said = {}, []
    real = ui_graph.ed.reject_deleted_item
    ui_graph.ed.reject_deleted_item = lambda: said.append("rejected")
    try:
        ui_graph.DELETE[graphview.NODE_MODE](None, st, None, None)
    finally:
        ui_graph.ed.reject_deleted_item = real
    assert said == ["rejected"] and st["note"] == graphview.LEAVE_WORDS
