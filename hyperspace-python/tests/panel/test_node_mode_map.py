# ruff: noqa: F811 — the fixtures `rig` and `pad_rig` are taken as arguments
"""A controller's node-mode map is derived, never saved: what fills, what is kept, what is
over and what is refused, for a desk and for a pad."""

from __future__ import annotations

from functools import partial

import pytest
from imgui_bundle import imgui
from support.loadable import have_channels
from support.meta_controller import DESK
from support.midi import FakeIn, FakeOut
from support.node_desk import K1, K2, K3, pick_node, rig  # noqa: F401
from support.ui_shell import rig as shell_rig  # noqa: F401

from hyperspace import (
    apc40,
    devices,
    gamepad,
    graphview,
    headless,
    node_desk,
    nodemode,
    routing,
    ui_graph,
    ui_menu,
    undo,
)
from hyperspace.midi import MidiIO
from hyperspace.nodemode import Slot, fill
from hyperspace.pads.models import MODELS
from hyperspace.params import Param
from hyperspace.routing import Binding, layout_of

from ._7 import (
    AWKWARD,
    D1,
    D5,
    FADER,
    ROLE,
    SECOND,
    a_node,
    block,
    cables,
    cc,
    clear_buttons,
    dropdown,
    dropdowns_for,
    effect_with_slot,
    fake_nd,
    generic_above,
    make_pad_rig,
    make_small,
    note,
    on_first_param,
    pad_rig,  # noqa: F401
    params_for,
    point,
    reaches_what_it_says,
    rows,
    run_case,
)


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    return headless.make_app(tmp_path_factory.mktemp("nodemode"))


@pytest.fixture()
def panel_rig(shell_rig):
    return shell_rig


def the_params_fill_the_freedoms_in_order():
    got = fill(["a", "b"], [("axis:LX",), ("axis:LY",), ("axis:RX",)])
    assert got.slots == (Slot(("axis:LX",), "a"), Slot(("axis:LY",), "b"))
    assert not got.over and not got.kept and got.too_many("render:acid.1") is None


def a_desk_fills_continuous_params_then_dropdowns_and_a_pad_only_continuous(app):
    """No alias and no meta param, ever. A desk fills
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


def a_fader_filled_picks_up_and_a_full_desk_is_knobs_then_faders(rig, monkeypatch):
    knobs = apc40.degrees_of_freedom()
    assert knobs[0] == (f"cc:0:{K1}",) and knobs[8] == (f"cc:*:{D1}",) and len(knobs) == 24
    assert knobs[16] == (f"cc:0:{FADER}",) and knobs[23] == (f"cc:7:{FADER}",)
    assert not {f[0] for f in knobs} & set(apc40.META_CONTROLS)
    node, _ = pick_node(rig.one, 2)
    monkeypatch.setattr(apc40, "degrees_of_freedom", lambda: [(f"cc:3:{FADER}",)])
    rig.one.loaded_patch.point_node_mode(1, "midi", node)
    rig.push()
    b = rig.nd1.rows()[0]
    assert b.source == f"cc:3:{FADER}" and b.feedback is None
    p = rig.one.reg[b.target]
    p.set_norm(0.5)
    before = p.norm
    rig.push(cc(FADER, 0, channel=3))       # parked away: nothing yet
    assert p.norm == before
    rig.push(cc(FADER, 127, channel=3))     # a crossing catches it
    assert b.caught


def a_knob_on_a_dropdown_picks_a_choice_per_stretch_and_its_ring_says_which(rig):
    """A dropdown fills the knob after the node's continuous
    params, and the knob's throw is its choices in order (`Param.set_norm`)."""
    node, params = pick_node(rig.one, 1)
    enum = dropdown(rig.one)
    make_small(rig.one, enum, params[0])        # (listed first: it fills after all the same)
    rig.one.loaded_patch.point_node_mode(1, "midi", node)
    rig.push()
    rows = rig.nd1.rows()
    assert [(b.source, b.target) for b in rows] == [(f"cc:0:{K1}", params[0]),
                                                    (f"cc:0:{K2}", enum)]
    assert rows[1].feedback == "ring" and rows[1].op == "abs"
    p = rig.one.reg[enum]
    last = len(p.names) - 1
    mark = len(rig.r.out.sent)
    rig.push(cc(K2, 127))
    rig.push()
    assert p.value == last
    rig.push(cc(K2, 0))
    rig.push()
    assert p.value == 0
    rig.push(cc(K2, round(127 * 2 / last)))
    rig.push()
    assert p.value == 2
    rings = [m.value for m in rig.r.out.sent[mark:]
             if m.type == "control_change" and m.control == K2]
    assert rings and rings[-1] == round(127 * 2 / last)
    rig.one.loaded_patch.leave_node_mode(1, "midi")


def a_pads_dropdowns_go_on_its_bumpers_then_its_stick_clicks(tmp_path):
    """Bumpers, stick clicks, the middle buttons, then the D-pad
    and the face. After the continuous params, which keep the sticks and the pairs."""
    p = make_pad_rig(tmp_path, MODELS["xbox"])
    clear_buttons(p.one)
    cont = params_for(p.one, 1)
    drops = dropdowns_for(p.one, 3)
    point(p, *drops, *cont)                     # (listed first: they fill after all the same)
    got = [(b.source, b.target, b.op) for b in rows(p)]
    assert got[0] == ("axis:LX", cont[0], "push")
    assert got[1:] == [("pad:LB", drops[0], node_desk.CYCLE_OP),
                       ("pad:RB", drops[1], node_desk.CYCLE_OP),
                       ("pad:LSTICK", drops[2], node_desk.CYCLE_OP)]
    t = p.one.table
    assert [b.target for b in t.node_routes()] == cont
    assert [b.target for b in t.node_buttons()] == drops
    assert not any(b.target in drops for b in t.bindings)       # never in the file
    undo.install(None)


def when_the_pairs_hold_continuous_params_the_dropdowns_go_to_the_stick_clicks(tmp_path):
    p = make_pad_rig(tmp_path, MODELS["xbox"])
    clear_buttons(p.one)
    n_cont = len(node_desk.pad_freedoms(MODELS["xbox"]))      # every stick, trigger and pair
    cont = params_for(p.one, n_cont)
    drops = dropdowns_for(p.one, 2)
    point(p, *cont, *drops)
    buttons = [(b.source, b.target) for b in rows(p) if b.op == node_desk.CYCLE_OP]
    assert buttons == [("pad:LSTICK", drops[0]), ("pad:RSTICK", drops[1])]
    undo.install(None)


def a_node_of_only_dropdowns_lets_a_desk_and_a_pad_in(app):
    """A pad fills a dropdown on a button, not on its sticks."""
    reg = app.reg
    ids = ["shape.1.form", "shape.1.face_map"]
    assert nodemode.enter_refusal(reg, "render:view", ids) is None
    assert nodemode.enter_refusal(reg, "render:view", ids, routed=True) is None
    assert nodemode.fillable(reg, ids, routed=True) == []
    assert nodemode.dropdowns(reg, ids) == ids


def a_dropdown_with_one_choice_or_a_list_asked_each_time_is_not_filled(app):
    reg = app.reg
    shape = reg["shape.1.form"]
    assert nodemode.fillable(reg, ["shape.1.form"]) == ["shape.1.form"]
    assert nodemode.fillable(reg, ["shape.1.form"], routed=True) == []
    one = Param("t.one", "one", nodemode.Kind.ENUM, choices=["only"])
    asked = Param("t.asked", "asked", nodemode.Kind.ENUM, choices=lambda: ["a", "b"])
    fake = {"t.one": one, "t.asked": asked, "shape.1.form": shape}
    assert nodemode.fillable(fake, ["t.one", "t.asked", "shape.1.form"]) == ["shape.1.form"]


@pytest.mark.parametrize("case", [
    pytest.param(the_params_fill_the_freedoms_in_order, id="the_params_fill_the_freedoms_in_order"),
    pytest.param(a_desk_fills_continuous_params_then_dropdowns_and_a_pad_only_continuous, id="a_desk_fills_continuous_params_then_dropdowns_and_a_pad_only_continuous"),
    pytest.param(a_fader_filled_picks_up_and_a_full_desk_is_knobs_then_faders, id="a_fader_filled_picks_up_and_a_full_desk_is_knobs_then_faders"),
    pytest.param(a_knob_on_a_dropdown_picks_a_choice_per_stretch_and_its_ring_says_which, id="a_knob_on_a_dropdown_picks_a_choice_per_stretch_and_its_ring_says_which"),
    pytest.param(a_pads_dropdowns_go_on_its_bumpers_then_its_stick_clicks, id="a_pads_dropdowns_go_on_its_bumpers_then_its_stick_clicks"),
    pytest.param(when_the_pairs_hold_continuous_params_the_dropdowns_go_to_the_stick_clicks, id="when_the_pairs_hold_continuous_params_the_dropdowns_go_to_the_stick_clicks"),
    pytest.param(a_node_of_only_dropdowns_lets_a_desk_and_a_pad_in, id="a_node_of_only_dropdowns_lets_a_desk_and_a_pad_in"),
    pytest.param(a_dropdown_with_one_choice_or_a_list_asked_each_time_is_not_filled, id="a_dropdown_with_one_choice_or_a_list_asked_each_time_is_not_filled"),
])
def test_params_fill_the_freedoms_in_order_continuous_then_dropdowns(request, case):
    run_case(request, case)



AXES_OF = {
    "xbox": gamepad.AXES, "x360": gamepad.AXES, "generic": gamepad.AXES, "procon": gamepad.AXES,
    "dualsense": gamepad.AXES, "edge": gamepad.AXES,
    "joycon-l": ("LX", "LY", "LT"), "joycon-r": ("LX", "LY", "RT"),
}


@pytest.mark.slow
@pytest.mark.parametrize("model", sorted(MODELS))
def test_each_pad_model_fills_only_the_axes_it_has(tmp_path, model):
    m = MODELS[model]
    p = make_pad_rig(tmp_path, m)
    pids = point(p)
    got = rows(p)
    n = len(AXES_OF[model])
    assert [b.source for b in got[:n]] == [f"axis:{a}" for a in AXES_OF[model]]
    # then a pair the factory's rows leave free, and no button anything has
    assert all(b.scheme == "pair" for b in got[n:])
    assert [b.target for b in got] == pids[:len(got)]
    assert all(b.op == "push" and b.value == node_desk.PAD_DEPTH and b.motion is None for b in got)

    p.patch.leave_node_mode(1, "gamepad")
    clear_buttons(p.one)
    point(p)
    held = layout_of(m).sources
    sources = {s for b in rows(p) for s in nodemode.own_sources(b.source)}
    assert not sources & held
    assert all(b.scheme in ("axis", "pair") for b in rows(p))
    assert all(len(f) == 2 or f[0].startswith("axis:") for f in node_desk.pad_freedoms(m))

    if model == "joycon-r":
        undo.install(None)
        p = make_pad_rig(tmp_path / "again", m)
        clear_buttons(p.one)
        drops = dropdowns_for(p.one, 2)
        point(p, *drops)
        have = {src for f in gamepad.degrees_of_freedom(m) for src in f}
        sources = [b.source for b in rows(p)]
        assert len(sources) == 2 and all(src in have for src in sources)
        assert not set(sources) & set(layout_of(m).sources)
    if model == "xbox":
        params = [f"p{i}" for i in range(40)]
        xbox = gamepad.degrees_of_freedom()
        joycon = gamepad.degrees_of_freedom(MODELS["joycon-l"])
        assert len(fill(params, xbox).slots) == len(xbox) != len(joycon)
        assert len(fill(params, joycon).slots) == len(joycon)
        assert fill(params, xbox) == fill(params, xbox)                 # one map
    undo.install(None)



def a_mapping_already_on_the_node_stays_and_the_rest_fill(rig):
    node, params = pick_node(rig.one)
    t = rig.one.table
    t.bind(Binding(f"cc:0:{D5}", params[0], "abs", layer="preset"), write=False)
    rig.one.loaded_patch.point_node_mode(1, "midi", node)
    rows = rig.nd1.rows()
    assert params[0] not in {b.target for b in rows}
    assert rows[0].target == params[1] and rows[0].source == f"cc:0:{K1}"
    assert f"cc:*:{D5}" not in {b.source for b in rows}      # its freedom is taken
    assert [b.target for b in t.dispatch("cc", 0, D5, DESK)] == [params[0]]
    assert rig.nd1._follow(DESK).fit.kept == (params[0],)


def a_mapping_on_the_node_stays_and_the_rest_fill_what_is_left():
    got = fill(["a", "b", "c"], [("axis:LX",), ("axis:LY",), ("axis:RX",)],
               rows=[("axis:LX", "b"), ("axis:RY", "elsewhere")])
    assert got.kept == ("b",)
    assert got.slots == (Slot(("axis:LY",), "a"), Slot(("axis:RX",), "c"))


def a_mapping_on_the_nodes_param_keeps_it_out(pad_rig):
    """A row from any controller on a param of the node stays, as on a desk."""
    t = pad_rig.one.table
    pids = params_for(pad_rig.one, 8)
    t.set_routes([*t.routes(), Binding("hand:right.grab", pids[0], "push", 0.5)])
    point(pad_rig, *pids)
    h = next(h for h in pad_rig.nd1.held() if h.role == ROLE)
    assert pids[0] in h.fit.kept and pids[0] not in {b.target for b in rows(pad_rig)}


def a_saved_row_on_a_dropdown_moves_no_continuous_param_off_its_knob(rig):
    """A patch-layer row on K1 aimed at the node's dropdown does not reserve K1
    or move every continuous param a knob along. Dropdowns fill as
    continuous params do (the row on K1 under node mode, as any patch-layer row there);
    a dropdown that has a row keeps out of the fill."""
    node, params = pick_node(rig.one, 2)
    enum = dropdown(rig.one)
    make_small(rig.one, params[0], params[1], enum)
    saved = Binding(f"cc:0:{K1}", enum, "abs", layer="preset")
    rig.one.table.bindings.append(saved)
    rig.one.loaded_patch.point_node_mode(1, "midi", node)
    assert [(b.source, b.target) for b in rig.nd1.rows()] == [(f"cc:0:{K1}", params[0]),
                                                              (f"cc:0:{K2}", params[1])]
    assert rig.nd1._follow(DESK).fit.kept == (enum,)
    rig.one.loaded_patch.leave_node_mode(1, "midi")


def a_knob_left_free_that_holds_a_dropdowns_row_stays_that_rows(rig, monkeypatch):
    """With a knob to spare, another dropdown does not take the one a saved row holds."""
    node, params = pick_node(rig.one, 1)
    rows = {b.target for b in rig.one.table.bindings}
    enums = [p.id for p in rig.one.reg if p.kind is nodemode.Kind.ENUM and p.id not in rows
             and nodemode.dropdowns(rig.one.reg, [p.id]) == [p.id]][:2]
    make_small(rig.one, params[0], *enums)
    monkeypatch.setattr(apc40, "degrees_of_freedom",
                        lambda: [(f"cc:0:{K1}",), (f"cc:0:{K2}",), (f"cc:0:{K3}",)])
    rig.one.table.bindings.append(Binding(f"cc:0:{K2}", enums[0], "abs", layer="preset"))
    rig.one.loaded_patch.point_node_mode(1, "midi", node)
    assert [(b.source, b.target) for b in rig.nd1.rows()] == [(f"cc:0:{K1}", params[0]),
                                                              (f"cc:0:{K3}", enums[1])]
    rig.one.loaded_patch.leave_node_mode(1, "midi")


@pytest.mark.parametrize("case", [
    pytest.param(a_mapping_already_on_the_node_stays_and_the_rest_fill, id="a_mapping_already_on_the_node_stays_and_the_rest_fill"),
    pytest.param(a_mapping_on_the_node_stays_and_the_rest_fill_what_is_left, id="a_mapping_on_the_node_stays_and_the_rest_fill_what_is_left"),
    pytest.param(a_mapping_on_the_nodes_param_keeps_it_out, id="a_mapping_on_the_nodes_param_keeps_it_out"),
    pytest.param(a_saved_row_on_a_dropdown_moves_no_continuous_param_off_its_knob, id="a_saved_row_on_a_dropdown_moves_no_continuous_param_off_its_knob"),
    pytest.param(a_knob_left_free_that_holds_a_dropdowns_row_stays_that_rows, id="a_knob_left_free_that_holds_a_dropdowns_row_stays_that_rows"),
])
def test_a_mapping_already_on_the_nodes_params_stays(request, case):
    run_case(request, case)



def a_row_elsewhere_takes_its_freedom_so_one_stick_never_moves_two_things():
    got = fill(["a"], [("axis:LX",), ("axis:LY",)], rows=[("axis:LX", "fx.other.mix")])
    assert got.slots == (Slot(("axis:LY",), "a"),) and not got.kept


def a_row_on_the_pad_takes_its_control_wherever_it_aims(pad_rig):
    """A route the patch has on a stick stays, and the rest fill what is left."""
    t = pad_rig.one.table
    aim = params_for(pad_rig.one, 1)[0]
    t.set_routes([*t.routes(), Binding("axis:RT", aim, "push", 0.5)])
    pids = point(pad_rig, *params_for(pad_rig.one, skip=(aim,)))
    got = [b.source for b in rows(pad_rig)]
    assert "axis:RT" not in got and got[:5] == ["axis:LX", "axis:LY", "axis:RX", "axis:RY", "axis:LT"]
    assert [b.target for b in rows(pad_rig)] == pids[:len(got)]
    assert any(b.source == "axis:RT" and b.target == aim for b in t.routes())


def a_row_is_read_however_it_spells_its_control(pad_rig, source, gone):
    t = pad_rig.one.table
    t.primaries = {**getattr(t, "primaries", {}), "pad": ROLE}
    aim = params_for(pad_rig.one, 1)[0]
    t.set_routes([*t.routes(), Binding(source, aim, "push", 0.5)])
    point(pad_rig, *params_for(pad_rig.one, skip=(aim,)))
    got = {b.source for b in rows(pad_rig)}
    assert not gone & got
    assert {f"axis:{a}" for a in gamepad.AXES} - gone <= got


def a_switched_off_row_holds_nothing(pad_rig):
    t = pad_rig.one.table
    aim = params_for(pad_rig.one, 1)[0]
    t.set_routes([*t.routes(), Binding("axis:LX", aim, "push", 0.5, enabled=False)])
    point(pad_rig, *params_for(pad_rig.one, skip=(aim,)))
    assert rows(pad_rig)[0].source == "axis:LX"


def a_pair_is_one_degree_of_freedom_and_a_row_on_it_takes_both_poles():
    pair = ("hat:N", "hat:S")
    assert fill(["a", "b"], [pair, ("axis:LX",)]).slots[0] == Slot(pair, "a")
    assert nodemode.own_sources("pair:hat.N/hat.S") == pair
    assert nodemode.own_sources("pair@p2:hat.N/hat.S") == ()
    got = fill(["a", "b"], [pair, ("axis:LX",)], rows=[("pair:hat.N/hat.S", "a")])
    assert got.slots == (Slot(("axis:LX",), "b"),)
    got = fill(["a"], [pair, ("axis:LX",)], rows=[("hat:N", "a")])
    assert got.kept == ("a",) and not got.slots


def a_pair_no_pad_can_have_takes_no_freedom():
    assert nodemode.own_sources("pair:UP/NOPE") == ()
    pair = ("hat:N", "hat:S")
    assert fill(["a"], [pair], rows=[("pair:UP/NOPE", "x")]).slots == (Slot(pair, "a"),)


def another_players_mapping_stays_and_takes_no_freedom_of_this_controller():
    got = fill(["a", "b"], [("axis:LX",), ("axis:LY",)], rows=[("axis:LX", "a")], qualifier="p2")
    assert got.kept == ("a",) and got.slots == (Slot(("axis:LX",), "b"),)
    got = fill(["a", "b"], [("axis:LX",), ("axis:LY",)], rows=[("axis@p2:LX", "a")],
               qualifier="p2")
    assert got.slots == (Slot(("axis:LY",), "b"),)


@pytest.mark.parametrize("case", [
    pytest.param(a_row_elsewhere_takes_its_freedom_so_one_stick_never_moves_two_things, id="a_row_elsewhere_takes_its_freedom_so_one_stick_never_moves_two_things"),
    pytest.param(a_row_on_the_pad_takes_its_control_wherever_it_aims, id="a_row_on_the_pad_takes_its_control_wherever_it_aims"),
    pytest.param(partial(a_row_is_read_however_it_spells_its_control, source="axis:L.NE",
                   gone={"axis:LX", "axis:LY"}), id="spelled-L-NE"),
    pytest.param(partial(a_row_is_read_however_it_spells_its_control, source="axis:0",
                   gone={"axis:LX"}), id="spelled-lane-0"),
    pytest.param(partial(a_row_is_read_however_it_spells_its_control, source="axis@pad:RX",
                   gone={"axis:RX"}), id="spelled-role-RX"),
    pytest.param(a_switched_off_row_holds_nothing, id="a_switched_off_row_holds_nothing"),
    pytest.param(a_pair_is_one_degree_of_freedom_and_a_row_on_it_takes_both_poles, id="a_pair_is_one_degree_of_freedom_and_a_row_on_it_takes_both_poles"),
    pytest.param(a_pair_no_pad_can_have_takes_no_freedom, id="a_pair_no_pad_can_have_takes_no_freedom"),
    pytest.param(another_players_mapping_stays_and_takes_no_freedom_of_this_controller, id="another_players_mapping_stays_and_takes_no_freedom_of_this_controller"),
])
def test_a_control_a_row_reads_is_never_taken(request, case):
    run_case(request, case)



def a_control_a_gate_or_a_modifier_reads_is_no_freedom(pad_rig):
    """Moving it would also open the gate or drive the modifier."""
    t, reg = pad_rig.one.table, pad_rig.one.reg
    aim = params_for(pad_rig.one, 1)[0]
    t.set_routes([*t.routes(), Binding("lane@analyzer:0", aim, "push", 0.5, when="axis:RT")])
    t.add_modifier("smooth", ["axis:LX"], reg)
    t.add_modifier("smooth", ["axis@p2:RY"], reg)       # another pad's: holds nothing of this one
    point(pad_rig, *params_for(pad_rig.one, skip=(aim,)))
    got = [b.source for b in rows(pad_rig)]
    assert "axis:RT" not in got and "axis:LX" not in got
    assert got[:4] == ["axis:LY", "axis:RX", "axis:RY", "axis:LT"]


def no_dropdown_takes_a_button_a_row_reads_or_guide(pad_rig):
    """The factory table's rows keep their buttons; the system's button is never one."""
    held = {s for b in pad_rig.one.table.bindings if b.enabled and b.scheme in ("pad", "hat")
            for s in nodemode.own_sources(b.source)}
    drops = dropdowns_for(pad_rig.one, 3)
    point(pad_rig, *drops)
    got = {s for b in rows(pad_rig) if b.op == node_desk.CYCLE_OP
           for s in nodemode.own_sources(b.source)}
    assert got and not got & held and "pad:GUIDE" not in got
    assert all(s in node_desk.PAD_BUTTONS for s in got)


def a_gate_edited_in_place_moves_the_fill(pad_rig):
    t = pad_rig.one.table
    aim = params_for(pad_rig.one, 1)[0]
    gated = Binding("lane@analyzer:0", aim, "push", 0.5)
    t.set_routes([*t.routes(), gated])
    point(pad_rig, *params_for(pad_rig.one, skip=(aim,)))
    assert rows(pad_rig)[0].source == "axis:LX"
    gated.when = "axis:LX"
    assert rows(pad_rig)[0].source == "axis:LY"


def a_learn_onto_a_filled_axis_lands_and_the_fill_moves_off_it(pad_rig):
    pids = point(pad_rig, *params_for(pad_rig.one, 3))
    assert rows(pad_rig)[0].source == "axis:LX"
    t = pad_rig.one.table
    aim = params_for(pad_rig.one, 1, skip=pids)[0]
    t.set_routes([*t.routes(), Binding("axis:LX", aim, "push", 0.25)])
    assert [b.source for b in rows(pad_rig)][:2] == ["axis:LY", "axis:RX"]
    assert [b.target for b in rows(pad_rig)] == pids


@pytest.mark.parametrize("case", [
    pytest.param(a_control_a_gate_or_a_modifier_reads_is_no_freedom, id="a_control_a_gate_or_a_modifier_reads_is_no_freedom"),
    pytest.param(no_dropdown_takes_a_button_a_row_reads_or_guide, id="no_dropdown_takes_a_button_a_row_reads_or_guide"),
    pytest.param(a_gate_edited_in_place_moves_the_fill, id="a_gate_edited_in_place_moves_the_fill"),
    pytest.param(a_learn_onto_a_filled_axis_lands_and_the_fill_moves_off_it, id="a_learn_onto_a_filled_axis_lands_and_the_fill_moves_off_it"),
])
def test_gates_modifiers_and_dropdown_buttons_avoid_what_rows_read(request, case):
    run_case(request, case)



def a_meta_param_is_never_filled(app):
    reg = app.reg
    assert routing.meta_refusal("band.analyzer.gain", reg["band.analyzer.gain"]) is not None
    assert "band.analyzer.gain" not in nodemode.fillable(reg, ["band.analyzer.gain"])
    assert nodemode.enter_refusal(reg, "render:out", ["band.analyzer.gain"]) == (
        nodemode.ONLY_META.format(node="out"))


def no_meta_param_is_ever_a_row(rig):
    deck = rig.one
    for node in sorted(deck.loaded_patch._pointable()):
        if rig.nd1.refusal(DESK, node) is None:
            deck.loaded_patch.point_node_mode(1, "midi", node)
            for b in rig.nd1.rows():
                assert routing.meta_refusal(b.target) is None, b.target
                assert routing.meta_row_refusal(b) is None
    deck.loaded_patch.leave_node_mode(1, "midi")


def node_mode_never_takes_a_clip_pad_master_the_crossfader_or_a_meta_control(rig):
    t, deck = rig.one.table, rig.one

    def desk():
        out = {}
        for c in apc40.LAYOUT:
            b = Binding(c.source, "")
            if c.source in {f[0] for f in apc40.degrees_of_freedom()}:
                continue
            out[c.source] = [id(x) for x in t.dispatch(b.kind, b.channel or 0, b.number, DESK)]
        return out
    was = desk()
    freedoms = {f[0] for f in apc40.degrees_of_freedom()}
    assert all(s.startswith("cc:") for s in freedoms)               # no pad, no button
    assert not freedoms & set(apc40.META_CONTROLS)
    assert not any(f"cc:{apc40.CC_CUE}" in s or s.endswith(f":{apc40.CC_CUE}") for s in freedoms)
    pointed = 0
    have_channels(deck, "ab")       # (a channel's node is pointable while the patch has it)
    for node in sorted(deck.loaded_patch._pointable()):
        if rig.nd1.refusal(DESK, node) is None:
            deck.loaded_patch.point_node_mode(1, "midi", node)
            pointed += 1
            assert desk() == was, node
            assert all(b.kind == "cc" for b in rig.nd1.rows())
            shadowed = {b.control for b in rig.nd1.rows()}
            for b in t.invariant_rows():
                assert b.control not in shadowed, b
    assert pointed > 5
    # …and the SHIFT layer's own controls, node mode or not
    rig.push(note(apc40.N_SHIFT), note(apc40.N_SHIFT, 0))
    assert not any(any(x is b for x in rig.nd1.rows()) for b in t.active(DESK))


def a_reserved_control_is_no_freedom_whatever_the_profile_lists(rig, monkeypatch):
    node, params = pick_node(rig.one, 2)
    every = [(apc40.META_CONTROLS[0],), *apc40.degrees_of_freedom()]
    monkeypatch.setattr(apc40, "degrees_of_freedom", lambda: every)
    rig.one.loaded_patch.point_node_mode(1, "midi", node)
    assert apc40.META_CONTROLS[0] not in {b.source for b in rig.nd1.rows()}
    reaches_what_it_says(rig, params, [])


def no_row_on_a_meta_param_and_a_param_no_route_can_move_is_left_out(pad_rig):
    reg = pad_rig.one.reg
    still = next(p.id for p in reg if p.kind.name == "CONTINUOUS" and not p.modulatable
                 and not p.alias and nodemode.meta_refusal(p.id, p) is None)
    meta = next(p.id for p in reg if nodemode.meta_refusal(p.id) is not None)
    mine = params_for(pad_rig.one, 2)
    point(pad_rig, still, meta, *mine)
    assert [b.target for b in rows(pad_rig)] == mine
    # and on the desk, what no route can move still fills: `routed` is the pad's alone
    assert nodemode.fillable(reg, [still]) == [still]


@pytest.mark.slow
@pytest.mark.parametrize("case", [
    pytest.param(a_meta_param_is_never_filled, id="a_meta_param_is_never_filled"),
    pytest.param(no_meta_param_is_ever_a_row, id="no_meta_param_is_ever_a_row"),
    pytest.param(node_mode_never_takes_a_clip_pad_master_the_crossfader_or_a_meta_control, id="node_mode_never_takes_a_clip_pad_master_the_crossfader_or_a_meta_control"),
    pytest.param(a_reserved_control_is_no_freedom_whatever_the_profile_lists, id="a_reserved_control_is_no_freedom_whatever_the_profile_lists"),
    pytest.param(no_row_on_a_meta_param_and_a_param_no_route_can_move_is_left_out, id="no_row_on_a_meta_param_and_a_param_no_route_can_move_is_left_out"),
])
def test_meta_params_aliases_and_reserved_controls_are_never_filled(request, case):
    run_case(request, case)



def what_does_not_fit_is_listed_and_not_paged(rig, monkeypatch):
    node, params = pick_node(rig.one, 4)
    monkeypatch.setattr(apc40, "degrees_of_freedom", lambda: [(f"cc:0:{K1}",), (f"cc:0:{K2}",)])
    rig.one.loaded_patch.point_node_mode(1, "midi", node)
    fit = rig.nd1._follow(DESK).fit
    assert len(rig.nd1.rows()) == 2
    assert fit.over == tuple(params[2:])
    assert fit.too_many(node) == nodemode.TOO_MANY.format(
        node=node.removeprefix("render:"), params=", ".join(params[2:]))


def a_node_that_does_not_fit_lists_what_is_over_and_does_not_page():
    got = fill(["a", "b", "c"], [("axis:LX",)])
    assert got.slots == (Slot(("axis:LX",), "a"),) and got.over == ("b", "c")
    assert got.too_many("render:acid.1") == nodemode.TOO_MANY.format(node="acid.1", params="b, c")


def a_node_whose_continuous_params_fill_the_desk_leaves_its_dropdown_over(rig, monkeypatch):
    """The dropdowns take only what the continuous params leave: a map made before
    them is the same map, and a dropdown with no knob left is listed as over."""
    node, params = pick_node(rig.one, 2)
    enum = dropdown(rig.one)
    make_small(rig.one, params[0], enum, params[1])
    monkeypatch.setattr(apc40, "degrees_of_freedom", lambda: [(f"cc:0:{K1}",), (f"cc:0:{K2}",)])
    rig.one.loaded_patch.point_node_mode(1, "midi", node)
    assert [b.target for b in rig.nd1.rows()] == [params[0], params[1]]
    assert rig.nd1._follow(DESK).fit.over == (enum,)
    rig.one.loaded_patch.leave_node_mode(1, "midi")


@pytest.mark.parametrize("case", [
    pytest.param(what_does_not_fit_is_listed_and_not_paged, id="what_does_not_fit_is_listed_and_not_paged"),
    pytest.param(a_node_that_does_not_fit_lists_what_is_over_and_does_not_page, id="a_node_that_does_not_fit_lists_what_is_over_and_does_not_page"),
    pytest.param(a_node_whose_continuous_params_fill_the_desk_leaves_its_dropdown_over, id="a_node_whose_continuous_params_fill_the_desk_leaves_its_dropdown_over"),
])
def test_what_does_not_fit_is_listed_not_paged(request, case):
    run_case(request, case)



def the_words_are_the_map_then_the_kept_then_the_over(rig, monkeypatch):
    node, params = pick_node(rig.one, 4)
    t = rig.one.table
    t.bind(Binding("cc:*:20", params[0], "abs", layer="preset"), write=False)
    monkeypatch.setattr(apc40, "degrees_of_freedom",
                        lambda: [(f"cc:0:{K1}",), ("cc:*:20",), (f"cc:0:{K2}",)])
    rig.nd1.enter(rig.desk.role, node)
    h = next(x for x in rig.nd1.held() if x.role == rig.desk.role)
    words = ui_graph.node_mode_words(rig.nd1, h, node)
    assert words[0].startswith("K1 → ") and words[1].startswith("K2 → ")
    assert words[2] == f"mapped already: {params[0]}"
    assert words[3].startswith(f"{node.removeprefix('render:')} has too many params")
    assert ui_graph.node_mode_words(rig.nd1, h, "render:other") == []
    rig.meta.point(rig.desk.role, rig.two)
    h = next(x for x in rig.nd1.held() if x.role == rig.desk.role)
    assert ui_graph.node_mode_words(rig.nd1, h, node)[-1] == ui_graph.ASLEEP.format(
        role=rig.desk.role)


def what_did_not_fit_is_listed_whole_at_any_width(panel_rig, monkeypatch):
    p = panel_rig.panel
    over = tuple(f"fx.long.param.number.{k}" for k in range(12))
    nd = fake_nd(fit=nodemode.Fit(over=over), on_here=True)
    lines = []
    monkeypatch.setattr(imgui, "text_wrapped", lambda s: lines.append(s))
    block(p, nd, monkeypatch, [])
    assert any(all(x in line for x in over) for line in lines)


@pytest.mark.parametrize("case", [
    pytest.param(the_words_are_the_map_then_the_kept_then_the_over, id="the_words_are_the_map_then_the_kept_then_the_over"),
    pytest.param(what_did_not_fit_is_listed_whole_at_any_width, id="what_did_not_fit_is_listed_whole_at_any_width"),
])
def test_the_pane_lists_the_map_the_kept_and_the_over(request, case):
    run_case(request, case)



def you_enter_with_a_node_selected_and_a_node_with_no_params_cannot(app):
    reg = app.reg
    assert nodemode.enter_refusal(reg, None, []) == nodemode.NO_NODE
    assert nodemode.enter_refusal(reg, "render:acid.1", []) == nodemode.NO_PARAMS.format(node="acid.1")
    discrete = next(p.id for p in reg if p.kind is nodemode.Kind.TOGGLE
                    and routing.meta_refusal(p.id) is None)
    mixed = ["band.analyzer.gain", discrete]                       # not only the meta one's fault
    assert nodemode.enter_refusal(reg, "render:acid.1", mixed) == (
        nodemode.NO_FILLABLE.format(node="acid.1"))
    pid = nodemode.fillable(reg, [p.id for p in reg])[0]
    assert nodemode.enter_refusal(reg, "render:acid.1", [pid]) is None


def a_desk_of_no_known_shape_and_a_node_with_nothing_are_refused(rig):
    node, _ = pick_node(rig.one)
    rig.desk.entry = {"profile": "generic"}
    assert rig.nd1.refusal(DESK, node) == node_desk.NO_SHAPE.format(role=DESK)
    rig.desk.entry = {"profile": "apc40"}
    assert rig.nd1.refusal(DESK, None) == nodemode.NO_NODE
    assert rig.nd1.enter(DESK, None) == nodemode.NO_NODE
    assert rig.meta.pointer(DESK).deck is rig.one


def refusals_are_the_routes(pad_rig):
    reg = pad_rig.one.reg
    still = next(p.id for p in reg if p.kind.name == "CONTINUOUS" and not p.modulatable
                 and not p.alias and nodemode.meta_refusal(p.id, p) is None)
    node = a_node(pad_rig.one)
    word = node.removeprefix("render:")
    pad_rig.patch.node_params = lambda _n: [still]
    # a desk could fill it; a pad's row is a route, and no route can move it
    assert pad_rig.nd1.refusal(ROLE, node) == nodemode.NO_FILLABLE.format(node=word)
    assert nodemode.enter_refusal(reg, node, [still]) is None
    pad_rig.nd1._asked = ((), {})           # (a list asked again only when the registry moves)
    pad_rig.patch.node_params = lambda _n: []
    assert pad_rig.nd1.refusal(ROLE, node) == nodemode.NO_PARAMS.format(node=word)


def a_node_with_no_params_gets_no_point_row(panel_rig, monkeypatch):
    """A grey "apc40" row on a node the controller cannot enter is noise:
    the refusal "has no params to point at" hides the row."""
    from hyperspace import nodemode
    nd = fake_nd(node="render:other")
    nd.refusal = lambda *_a: nodemode.NO_PARAMS.format(node="acid.1")
    chips: list[str] = []
    block(panel_rig.panel, nd, monkeypatch, chips)
    assert chips == []


def a_bring_that_is_refused_says_so_and_a_grey_row_does_nothing(panel_rig, monkeypatch):
    p = panel_rig.panel
    said = []
    monkeypatch.setattr(p.library, "say", lambda **k: said.append(k["warning"]))
    nd = fake_nd()
    nd.enter = lambda *_a: "no such node"
    block(p, nd, monkeypatch, [], press="bring")
    assert said == ["no such node"]
    nd = fake_nd()
    nd.refusal = lambda *_a: "because"
    block(p, nd, monkeypatch, [], press="bring")
    assert nd.entered == []


@pytest.mark.parametrize("case", [
    pytest.param(you_enter_with_a_node_selected_and_a_node_with_no_params_cannot, id="you_enter_with_a_node_selected_and_a_node_with_no_params_cannot"),
    pytest.param(a_desk_of_no_known_shape_and_a_node_with_nothing_are_refused, id="a_desk_of_no_known_shape_and_a_node_with_nothing_are_refused"),
    pytest.param(refusals_are_the_routes, id="refusals_are_the_routes"),
    pytest.param(a_node_with_no_params_gets_no_point_row, id="a_node_with_no_params_gets_no_point_row"),
    pytest.param(a_bring_that_is_refused_says_so_and_a_grey_row_does_nothing, id="a_bring_that_is_refused_says_so_and_a_grey_row_does_nothing"),
])
def test_entering_on_no_node_or_nothing_fillable_is_refused(request, case):
    run_case(request, case)



def a_players_second_desk_is_refused_in_words(rig):
    t = rig.one.table
    io2 = MidiIO(rig.one.reg, t, inp=FakeIn(), out=FakeOut(), learner=rig.one.learn, role="launch")
    rig.devs.devices.append(devices.MidiDevice("launch", {"profile": "apc40"},
                            devices.Context(reg=rig.one.reg, table=t), io=io2))
    t.midi_roles = (DESK, "launch")
    node, _ = pick_node(rig.one)
    assert rig.nd1.refusal("launch", node) == node_desk.NOT_FIRST.format(role="launch", player=1)


def a_generic_box_listed_above_the_apc40_is_not_its_players_first_desk(rig):
    generic_above(rig)
    node, _ = pick_node(rig.one)
    assert rig.nd1.is_first(DESK) and not rig.nd1.is_first("box")
    assert rig.nd1.refusal(DESK, node) is None
    assert rig.nd1.enter(DESK, node) is None
    assert rig.nd1.rows(DESK) and rig.nd1.rows("box") == []


def an_entry_switched_off_was_never_a_first_desk(rig):
    """An off entry is an `OffDevice`, no `MidiDevice`."""
    t = rig.one.table
    off = devices.OffDevice("old", "midi", {"role": "old", "kind": "midi", "enabled": False})
    rig.devs.devices.insert(0, off)
    t.midi_roles = rig.devs.midi_roles()
    assert rig.nd1.is_first(DESK)


def a_second_pad_of_a_player_is_refused_and_its_own_player_has_its_own_rows(tmp_path):
    p = make_pad_rig(tmp_path, second=MODELS["edge"])
    pids = params_for(p.one)
    p.patch.node_params = lambda _n: pids
    node = a_node(p.one)
    # both player 1's until someone says otherwise: the second is not its player's first
    assert p.nd1.refusal(SECOND, node) == node_desk.NOT_FIRST_PAD.format(role=SECOND, player=1)
    p.patch.point_node_mode(1, "gamepad", node)
    assert rows(p, SECOND) == []
    assert [h.role for h in p.nd1.held()] == [ROLE]

    p.meta.register(SECOND, 2)                      # the real door: the player screen's
    p.meta.point(SECOND, p.one)                     # (and onto this deck, to act here)
    assert p.meta.players.player_of(SECOND).number == 2
    assert p.patch.point_node_mode(2, "gamepad", node) is None
    first, second = rows(p), rows(p, SECOND)
    assert second[0].source == "axis@p2:LX"
    assert not {b.target for b in first} & {b.target for b in second}    # what's left
    assert second[0].target == pids[len(first)]
    undo.install(None)


@pytest.mark.parametrize("case", [
    pytest.param(a_players_second_desk_is_refused_in_words, id="a_players_second_desk_is_refused_in_words"),
    pytest.param(a_generic_box_listed_above_the_apc40_is_not_its_players_first_desk, id="a_generic_box_listed_above_the_apc40_is_not_its_players_first_desk"),
    pytest.param(an_entry_switched_off_was_never_a_first_desk, id="an_entry_switched_off_was_never_a_first_desk"),
    pytest.param(a_second_pad_of_a_player_is_refused_and_its_own_player_has_its_own_rows, id="a_second_pad_of_a_player_is_refused_and_its_own_player_has_its_own_rows"),
])
def test_only_a_players_first_desk_or_pad_enters(request, case):
    run_case(request, case)



@pytest.mark.slow
@pytest.mark.parametrize("which", sorted(AWKWARD))
def test_every_filled_control_reaches_its_param_over_awkward_tables(rig, which):
    node, params = pick_node(rig.one, 4)
    t = rig.one.table
    added = AWKWARD[which](params)
    t.bindings.extend(added)
    t.rows_serial += 1
    if which == "disabled invariant":                   # only SHIFT and a reserved control stay
        assert t.above_layers("cc", 0, K1, DESK) is None    # no layer's with their row off
    rig.one.loaded_patch.point_node_mode(1, "midi", node)
    assert rig.nd1.rows()
    reaches_what_it_says(rig, params, added)
    if which == "disabled invariant":
        assert rig.nd1.rows()[0].source == f"cc:0:{K1}" and rig.nd1.rows()[0].target == params[0]
        assert t.dispatch("cc", 0, K1, DESK) == [rig.nd1.rows()[0]]



def a_route_from_a_modulator_does_not_keep_its_param_from_filling_but_a_pads_does(rig):
    node, params = pick_node(rig.one)
    t = rig.one.table
    make_small(rig.one, *params[:2])
    t.bind(Binding("lfo:0", params[0], "push", 0.5), write=False)
    t.bind(Binding("axis:LX", params[1], "push", 0.5), write=False)
    rig.one.loaded_patch.point_node_mode(1, "midi", node)
    assert [b.target for b in rig.nd1.rows()] == [params[0]]
    assert rig.nd1._follow(DESK).fit.kept == (params[1],)


def a_modulators_row_that_no_plan_can_rest_keeps_its_param(rig, op):
    """Not a performer op, so `node_holds` can't hold it off: filling too would be two writers."""
    b, pid = on_first_param(rig, "lfo:0", op)
    assert not b.is_modulator_route
    assert pid in rig.nd1._follow(DESK).fit.kept
    assert pid not in {r.target for r in rig.nd1.rows()}
    assert not rig.one.table.node_holds(b)


@pytest.mark.parametrize("case", [
    pytest.param(a_route_from_a_modulator_does_not_keep_its_param_from_filling_but_a_pads_does, id="a_route_from_a_modulator_does_not_keep_its_param_from_filling_but_a_pads_does"),
    pytest.param(partial(a_modulators_row_that_no_plan_can_rest_keeps_its_param, op="abs"),
                id="op-abs"),
    pytest.param(partial(a_modulators_row_that_no_plan_can_rest_keeps_its_param, op="toggle"),
                id="op-toggle"),
    pytest.param(partial(a_modulators_row_that_no_plan_can_rest_keeps_its_param, op="step"),
                id="op-step"),
])
def test_a_modulators_route_does_not_block_a_fill_but_a_pads_does(request, case):
    run_case(request, case)



def a_desk_fills_first_and_a_pad_pointed_later_changes_nothing_of_its(tmp_path):
    p = make_pad_rig(tmp_path, desk=True)
    pids = params_for(p.one)
    p.patch.node_params = lambda _n: pids
    node = a_node(p.one)
    p.patch.point_node_mode(1, "midi", node)
    desk = list(rows(p, DESK))
    assert desk
    p.patch.point_node_mode(1, "gamepad", node)
    assert all(a is b for a, b in zip(desk, rows(p, DESK), strict=True))
    assert not {b.target for b in desk} & {b.target for b in rows(p)}
    assert rows(p)[0].target == pids[len(desk)]
    undo.install(None)


def a_nap_moves_no_map_and_no_later_pads(tmp_path):
    """A `controller = any` pad asleep reads as no model. The map stays the last one
    read, and so does every pad after it."""
    p = make_pad_rig(tmp_path, MODELS["joycon-l"], second=MODELS["edge"])
    p.meta.register(SECOND, 2)
    p.meta.point(SECOND, p.one)
    pids = params_for(p.one)
    p.patch.node_params = lambda _n: pids
    node = a_node(p.one)
    p.patch.point_node_mode(1, "gamepad", node)
    p.patch.point_node_mode(2, "gamepad", node)
    first, second = list(rows(p)), list(rows(p, SECOND))
    assert [b.source for b in first] == ["axis:LX", "axis:LY", "axis:LT"]
    p.io.lose()
    assert p.pad.model is None                       # what the fill used to read
    assert all(a is b for a, b in zip(first, rows(p), strict=True)) and len(rows(p)) == 3
    assert all(a is b for a, b in zip(second, rows(p, SECOND), strict=True))
    p.io.source = "usb"                              # awake
    assert all(a is b for a, b in zip(first, rows(p), strict=True))
    undo.install(None)


@pytest.mark.parametrize("case", [
    pytest.param(a_desk_fills_first_and_a_pad_pointed_later_changes_nothing_of_its, id="a_desk_fills_first_and_a_pad_pointed_later_changes_nothing_of_its"),
    pytest.param(a_nap_moves_no_map_and_no_later_pads, id="a_nap_moves_no_map_and_no_later_pads"),
])
def test_a_desk_filled_first_is_untouched_by_a_later_pad_or_a_nap(request, case):
    run_case(request, case)



def test_the_menu_names_each_controller_under_point_here(panel_rig, monkeypatch):
    """A row is the controller's name; the one on this node is checked, and one
    saved here with its player elsewhere has **bring** under it."""
    p = panel_rig.panel
    for h, want, checked in (({"node": None, "on_here": True}, ["apc40"], None),
                             ({"node": "render:b", "on_here": True}, ["apc40"], None),
                             ({"on_here": True}, ["apc40"], True),
                             ({"on_here": False}, ["apc40", "bring apc40 here"], True)):
        nd = fake_nd(**h)
        monkeypatch.setattr(ui_graph, "_node_desk", lambda _p, nd=nd: nd)
        m = ui_menu.Menu("t")
        ui_graph.desk_rows(p, nd, "render:acid.1", m)
        assert m.rows[0].label == ui_graph.DESKS_HEAD
        assert m.labels() == want and m.row("apc40").checked is checked
    moved = m_tip(p, fake_nd(node="render:b", on_here=True))
    assert moved.startswith(ui_graph.MOVE_TIP.format(node="b"))


def m_tip(panel, nd) -> str:
    m = ui_menu.Menu("t")
    ui_graph.desk_rows(panel, nd, "render:acid.1", m)
    return m.row("apc40").tip


def the_cameras_knobs_are_pointable_on_its_node(panel_rig):
    """Node mode asks `param_ids`: a camera's `camera.<n>.*` are its node's, read
    off their ids, so a controller can be pointed at its fov and its orbit."""
    from hyperspace import params
    params.declare_nodes(panel_rig.reg, "camera", ["camera.1"])
    ids = graphview.param_ids(panel_rig.reg, "render:camera.1")
    assert {"camera.1.fov", "camera.1.distance", "camera.1.yaw"} <= set(ids)
    assert not any(i.startswith("camera.") for i in graphview.param_ids(panel_rig.reg, "render:scene"))
    from hyperspace import nodemode
    assert nodemode.fillable(panel_rig.reg, ids)


def node_mode_on_an_effect_with_a_slot_lands_on_its_one_set_of_knobs(rig):
    """The slot is the effect's own node's — node mode points at the
    effect, and its cables land on the effect's own params' ports (no pin of
    a node of its own, as a copy's needed)."""
    node, spec = effect_with_slot(rig)
    assert rig.nd1.enter(rig.desk.role, node) is None
    rows = rig.nd1.rows()
    assert rows and all(b.target.startswith("acid.1") for b in rows)
    view = graphview.build(rig.one.table, rig.one.reg, rig.one.router, rig.devs, None, spec)
    got = cables(view)
    assert len(got) == len(rows) and {view.owner(c.dst_port)[0].id for c in got} == {node}
    assert not any(c.dst_port.startswith(f"{graphview.NODE_PIN}:") for c in got)


@pytest.mark.parametrize("case", [
    pytest.param(the_cameras_knobs_are_pointable_on_its_node, id="the_cameras_knobs_are_pointable_on_its_node"),
    pytest.param(node_mode_on_an_effect_with_a_slot_lands_on_its_one_set_of_knobs, id="node_mode_on_an_effect_with_a_slot_lands_on_its_one_set_of_knobs"),
])
def test_a_camera_and_a_slot_effects_knobs_are_pointable_on_their_node(request, case):
    run_case(request, case)
