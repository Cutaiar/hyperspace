# ruff: noqa: F811 — the fixtures `learn_rig` and `pair_rig` are the support modules', taken as arguments
"""The pad's buttons: momentary, hold and learn presses, per pad and per deck."""

from types import SimpleNamespace as NS

import numpy as np
import pytest
from support.analyzer import feed
from support.pad_learn import ScriptedPad
from support.pad_learn import rig as learn_rig  # noqa: F401
from support.paired_axes import ScriptedPad as PairPad
from support.paired_axes import clear_pad_rows
from support.paired_axes import rig as pair_rig  # noqa: F401
from support.presses import deliver, learn_from
from support.routing import rig as registry_rig

import hyperspace.gamepad as gp
from hyperspace import devices, osc, routing, totem
from hyperspace.bands import CEIL
from hyperspace.pads import lanes
from hyperspace.pads.models import MODELS
from hyperspace.params import CHASE_LABEL, CHASE_PARAM
from hyperspace.players import Duty
from hyperspace.routing import Binding, Bindings, Router
from hyperspace.view import shape_of

from ._3 import (
    EDGE,
    JOYCON,
    ROLE,
    ChasePad,
    FakePad,
    HeldPad,
    TwoPadsPad,
    chase_rig,  # noqa: F401
    hold_menu,
    house,
    layout_rig,
    momentary_layout,
    node_rig,  # noqa: F401
    note,
    pan_bases,
    params_for,
    players_rig,  # noqa: F401
    point,
    pointed_rig,  # noqa: F401
    press,
    push,
    row_on_desk,
    saved,
    step,
    two_patches,
)

DT = 1 / 60


def test_pad_buttons_and_hat_fire_their_factory_targets(tmp_path):
    r = registry_rig(tmp_path=tmp_path, full=True)
    router = Router(r.reg, house())
    pad = FakePad()
    shape_of(r.view).form = 5
    pad.hits = {gp.RB, gp.Y}
    pad.hat = lanes.HAT_UP | lanes.HAT_LEFT
    p0, s0 = r.reg["shape.1.bright"].position(), r.reg["shape.1.speed"].position()
    lines = shape_of(r.view).lines
    deliver(router, pad)
    assert shape_of(r.view).form == 6 and shape_of(r.view).lines is not lines
    assert r.reg["shape.1.bright"].position() == p0 + 3
    assert r.reg["shape.1.speed"].position() == s0      # ← walks the list, held only
    shape_of(r.view).orientation = [0.0, 1.0, 0.0]
    pad.hits, pad.hat = {gp.LSTICK}, 0
    deliver(router, pad)
    assert shape_of(r.view).orientation[1] == 0.0


# ---------------------------------------------------------------- momentary rows


def _a_toggle_row(learn_rig):
    pad, r = ScriptedPad(), learn_rig.router
    learn_rig.table.add(Binding("pad:GUIDE", "shape.1.faces", "momentary"))
    faces = learn_rig.reg["shape.1.faces"]
    faces.set(False)

    def hold():
        pad.frame(held={gp.GUIDE})
        deliver(r, pad)

    def release():
        pad.frame()
        deliver(r, pad)

    return NS(hold=hold, release=release, on=lambda: bool(faces.value), lose=None)


def _the_chase_on_back(learn_rig):
    pad, r = ScriptedPad(), learn_rig.router
    clock = iter(range(1, 1000))

    def hold():
        pad.frame(held={gp.VIEW})
        deliver(r, pad, now=next(clock) * 0.25)      # past HOLD_S held

    def release():
        pad.frame()
        deliver(r, pad, now=next(clock) * 0.25)      # past HOLD_S held

    return NS(hold=hold, release=release, on=lambda: learn_rig.reg.chasing, lose=None)


EDGE_CHASE = ("LP", "RP", "LFN", "RFN")     # the Edge's two back buttons and its two Fn buttons


def _a_joycon_shoulder_on_the_chase(model, button):
    def case(_):
        reg, _, router, pad = layout_rig(model)
        chase = reg[CHASE_PARAM]

        def hold():
            pad.frame(hold=(button,))
            deliver(router, pad, buttons=True)

        def release():
            pad.frame()
            deliver(router, pad, buttons=True)

        return NS(hold=hold, release=release, on=lambda: chase.value is True,
                  lose=router.pad_lost)         # unplugged under a held shoulder
    return case


def _a_layout_row(_):
    reg, _, router, pad = momentary_layout()
    reg["shape.1.points"].set(False)

    def hold():
        pad.frame(hold=("LB",))
        deliver(router, pad, buttons=True)

    def release():
        pad.frame()
        deliver(router, pad, buttons=True)

    def lose():
        pad.on = False                                      # the pad gone: it lets go
        deliver(router, pad, buttons=True)

    return NS(hold=hold, release=release, on=lambda: reg["shape.1.points"].value is True, lose=lose)


@pytest.mark.parametrize(("fixture", "case"), [
    ("learn_rig", _a_toggle_row),
    ("learn_rig", _the_chase_on_back),
    ("tmp_path", _a_joycon_shoulder_on_the_chase(JOYCON, "LB")),
    ("tmp_path", _a_joycon_shoulder_on_the_chase(MODELS["joycon-r"], "RB")),
    *[("tmp_path", _a_joycon_shoulder_on_the_chase(EDGE, name)) for name in EDGE_CHASE],
    ("tmp_path", _a_layout_row),
], ids=["toggle", "chase-on-back", "joycon-L-chase", "joycon-R-chase",
        *[f"edge-{name}-chase" for name in EDGE_CHASE], "layout-row"])
def test_a_momentary_row_holds_until_its_release(request, fixture, case):
    h = case(request.getfixturevalue(fixture))
    for _ in range(5):
        h.hold()
        assert h.on()                    # held across frames, not a press that ends
    h.release()
    assert not h.on()
    h.hold()
    assert h.on()
    if h.lose:
        h.lose()
        assert not h.on()


# ---------------------------------------------------------------- a pad lost, asleep or moved


def _a_lost_pad_lets_go_of_a_learned_button(rig):
    for b in [b for b in rig.table.bindings if b.target == CHASE_PARAM]:
        rig.table.remove(b)                    # BACK's factory row: this stub is one button
    rig.learn.arm(CHASE_PARAM)
    assert rig.learn.learn_pad_button("pad:N")
    row = [b for b in rig.table.bindings if b.target == CHASE_PARAM]
    assert [b.op for b in row] == ["momentary"]
    pad = ChasePad()
    pad.is_down = True
    deliver(rig.router, pad, now=0.0)
    assert rig.reg.chasing
    pad.was_down = True
    deliver(rig.router, pad, now=0.1)
    assert rig.reg.chasing, "still held"
    pad.on = False                             # asleep, or unplugged, with the button down
    deliver(rig.router, pad, now=0.2)
    assert not rig.reg.chasing
    # …and the totem taking the button has the same hole
    pad.on, pad.was_down = True, False
    deliver(rig.router, pad, now=0.3)
    assert rig.reg.chasing
    pad.was_down = True
    deliver(rig.router, pad, now=0.4, skip=frozenset({"pad:N"}))
    assert not rig.reg.chasing
    # a release as ever
    pad.was_down = False
    deliver(rig.router, pad, now=0.5)
    assert rig.reg.chasing
    pad.was_down, pad.is_down = True, False
    deliver(rig.router, pad, now=0.6)
    assert not rig.reg.chasing


def _a_lost_pad_leaves_a_toggle_it_did_not_hold(rig):
    rig.reg[CHASE_PARAM].set(True)             # held from elsewhere
    pad = ChasePad()
    pad.on = False
    deliver(rig.router, pad, now=0.0)
    assert rig.reg.chasing


def _a_sleeping_pad_lets_go_of_back(rig):
    pad, r = ScriptedPad(), rig.router
    pad.frame(held={gp.VIEW})
    deliver(r, pad, now=0.0)
    assert rig.reg.chasing
    pad.source = None                           # asleep with the button down
    deliver(r, pad, now=0.1)
    assert not rig.reg.chasing


def _a_pad_gone_lets_go_of_what_a_node_held(rig):
    pid = point(rig, *params_for(rig.one, 1))[0]
    q = rig.one.reg[pid]
    q.set_norm(0.5)
    for _ in range(3):
        step(rig, push(lx=1.0))
    assert [b.target for b in rig.one.table.node_routes()] == [pid]
    rig.io.lose()
    rig.pad.act(rig.one.router)
    feed(rig.one.router, np.zeros(32))
    rig.one.router.modulate(DT, 100.0)
    rig.one.reg.apply()
    assert q.eff_norm == pytest.approx(0.5, abs=1e-6)
    assert rig.one.table.node_rows(ROLE)            # still drawn: the file still says so


@pytest.mark.parametrize(("fixture", "scenario"), [
    ("chase_rig", _a_lost_pad_lets_go_of_a_learned_button),
    ("chase_rig", _a_lost_pad_leaves_a_toggle_it_did_not_hold),
    ("learn_rig", _a_sleeping_pad_lets_go_of_back),
    ("node_rig", _a_pad_gone_lets_go_of_what_a_node_held),
], ids=["learned-button", "toggle-held-elsewhere", "sleeping-back", "node-held"])
def test_a_lost_or_sleeping_pad_lets_go_only_of_what_it_held(request, fixture, scenario):
    scenario(request.getfixturevalue(fixture))


# ---------------------------------------------------------------- two presses on one param


def _a_desk_button_and_a_pad_button(rig):
    row_on_desk(rig)
    pad = ChasePad()
    rig.inp.queue.append(note(True))
    rig.midi.poll()
    assert rig.reg.chasing
    pad.is_down = True
    deliver(rig.router, pad, now=0.0)                # BACK down
    pad.was_down, pad.is_down = True, False
    deliver(rig.router, pad, now=0.1)                # …and up: a brush
    assert rig.reg.chasing, "the APC's button still holds it"
    pad.was_down, pad.is_down = False, True
    deliver(rig.router, pad, now=0.2)
    rig.inp.queue.append(note(False))
    rig.midi.poll()
    assert rig.reg.chasing, "the pad's button still holds it"
    rig.inp.queue.append(note(True))
    rig.midi.poll()
    rig.midi._let_go_held()                     # the cable went
    assert rig.reg.chasing, "the pad's button still holds it"
    pad.was_down, pad.is_down = True, False
    deliver(rig.router, pad, now=0.3)
    assert not rig.reg.chasing


def _two_buttons_on_the_chase(rig):
    rig.table.add(Binding("pad:N", CHASE_PARAM, "momentary"))
    pad, r = ScriptedPad(), rig.router
    pad.frame(held={gp.VIEW})
    deliver(r, pad, now=0.0)
    pad.frame(held={gp.VIEW, gp.Y})
    deliver(r, pad, now=0.1)
    pad.frame(held={gp.VIEW})                   # a brush of Y
    deliver(r, pad, now=0.2)
    assert rig.reg.chasing
    pad.frame()
    deliver(r, pad, now=0.3)
    assert not rig.reg.chasing


def _a_hidden_table_row_on_the_same_param(_):
    import dataclasses
    model = dataclasses.replace(JOYCON, id="test-hidden",
                                layout=(*JOYCON.layout[:3], ("VIEW", "totem.reset", "fire", 1.0),
                                        ("LB", "shape.1.points", "momentary", 1.0)))
    reg, _, router, pad = layout_rig(model, [routing.Binding("pad:VIEW", "shape.1.points", "momentary")])
    reg["shape.1.points"].set(False)
    for _ in range(3):
        pad.frame(hold=("LB",))
        deliver(router, pad, buttons=True)
        assert reg["shape.1.points"].value is True


@pytest.mark.parametrize(("fixture", "scenario"), [
    ("chase_rig", _a_desk_button_and_a_pad_button),
    ("learn_rig", _two_buttons_on_the_chase),
    ("tmp_path", _a_hidden_table_row_on_the_same_param),
], ids=["desk-and-pad", "two-pad-buttons", "layout-and-table-row"])
def test_two_presses_on_one_param_hold_it_until_the_last_lets_go(request, fixture, scenario):
    scenario(request.getfixturevalue(fixture))


# ---------------------------------------------------------------- a skipped button, a removed row


def _skip_holds_a_layout_row_off_too(_):
    reg, _, router, pad = layout_rig()
    start = reg["shape.1.form"].base
    pad.frame(hold=("RP",))
    deliver(router, pad, buttons=True, skip=frozenset({"pad:RP"}))
    assert reg["shape.1.form"].base == start


def _the_totem_skipping_a_learned_row(rig):
    rig.table.add(Binding("pad:S", CHASE_PARAM, "momentary"))
    pad, r = ScriptedPad(), rig.router
    for now in (0.0, 0.1):
        pad.frame(held={gp.VIEW})
        deliver(r, pad, now=now, skip=totem.SKIP)
        assert rig.reg.chasing, "BACK held under a skip on another row"
    pad.frame()
    deliver(r, pad, now=0.2, skip=totem.SKIP)
    assert not rig.reg.chasing
    # and A's own press, taken by the skip when it starts, is let go
    pad.frame(held={gp.A})
    deliver(r, pad, now=0.3)
    assert rig.reg.chasing
    pad.frame(held={gp.A})
    deliver(r, pad, now=0.4, skip=totem.SKIP)
    assert not rig.reg.chasing


@pytest.mark.parametrize(("fixture", "scenario"), [
    ("tmp_path", _skip_holds_a_layout_row_off_too),
    ("learn_rig", _the_totem_skipping_a_learned_row),
], ids=["layout-row", "learned-row"])
def test_a_skipped_button_lets_go_and_the_others_stay_held(request, fixture, scenario):
    scenario(request.getfixturevalue(fixture))


def test_removing_a_row_under_a_held_button_lets_go(learn_rig):
    rig = learn_rig
    pad, r = ScriptedPad(), rig.router
    pad.frame(held={gp.VIEW})
    deliver(r, pad, now=0.0)
    assert rig.reg.chasing
    rig.table.remove(next(b for b in rig.table.bindings if b.source == "pad:VIEW"))
    pad.frame(held={gp.VIEW})
    deliver(r, pad, now=0.1)
    assert not rig.reg.chasing


# ---------------------------------------------------------------- hold rows


def _hold_fires_once_after_hold_s(rig):
    pad, r = ScriptedPad(), rig.router
    fired = []
    rig.reg["shape.1.reset"].fire = lambda: fired.append(1)
    rig.table.add(Binding("hat:E", "shape.1.reset", "hold"))
    pad.frame(hat=lanes.HAT_RIGHT)
    deliver(r, pad, now=10.0)
    pad.frame(hat=lanes.HAT_RIGHT)
    deliver(r, pad, now=10.0 + routing.HOLD_S / 2)
    assert not fired
    pad.frame(hat=lanes.HAT_RIGHT)
    deliver(r, pad, now=10.0 + routing.HOLD_S)
    pad.frame(hat=lanes.HAT_RIGHT)
    deliver(r, pad, now=11.0 + routing.HOLD_S)
    assert fired == [1]                 # once per press
    pad.frame()
    deliver(r, pad, now=12.0)
    pad.frame(hat=lanes.HAT_RIGHT)         # a short tap: nothing
    deliver(r, pad, now=13.0)
    pad.frame()
    deliver(r, pad, now=13.1)
    assert fired == [1]


def _each_pad_times_its_own_holds(tmp_path):
    r = registry_rig(tmp_path=tmp_path, full=True)
    fired: list[str] = []
    r.reg.trigger("t.one", "one", lambda: fired.append("one"))
    r.reg.trigger("t.two", "two", lambda: fired.append("two"))
    table = Bindings([Binding("pad:MENU", "t.one", "hold"),
                      Binding("pad@p2:MENU", "t.two", "hold")])
    router = Router(r.reg, table)
    one, two = TwoPadsPad(), TwoPadsPad()
    one.hits = {gp.MENU}
    deliver(router, one, now=0.0)
    deliver(router, two, now=0.0, role="p2")
    one.prev = {gp.MENU}
    two.hits = {gp.MENU}                                  # p2 pressed later
    deliver(router, one, now=0.3)
    deliver(router, two, now=0.3, role="p2")
    two.prev = {gp.MENU}
    deliver(router, one, now=routing.HOLD_S + 0.01)
    deliver(router, two, now=routing.HOLD_S + 0.01, role="p2")
    assert fired == ["one"]                               # p2's press did not reset pad's
    deliver(router, one, now=0.3 + routing.HOLD_S + 0.01)
    deliver(router, two, now=0.3 + routing.HOLD_S + 0.01, role="p2")
    assert fired == ["one", "two"]


@pytest.mark.parametrize(("fixture", "scenario"), [
    ("learn_rig", _hold_fires_once_after_hold_s),
    ("tmp_path", _each_pad_times_its_own_holds),
], ids=["once-per-press", "each-pad-its-own-timer"])
def test_a_hold_row_fires_once_after_hold_s_on_each_pads_own_timer(request, fixture, scenario):
    scenario(request.getfixturevalue(fixture))


def _hold_to_save_is_in_the_edges_layout_once(_):
    reg, _, router, pad = layout_rig(EDGE, [routing.Binding("pad:MENU", "preset.save_new", "hold")])
    fired = saved(reg)
    hold_menu(router, pad, 0.05)
    assert fired == []                                      # a brush saves nothing
    hold_menu(router, pad, routing.HOLD_S + 0.1)
    assert fired == [1]                                     # the old table row is not a second save


def _an_edge_on_any_table_saves_and_no_other_pad_does(_):
    reg, _, router, pad = layout_rig(EDGE)
    router.table.bindings = [b for b in router.table.bindings if b.source != "pad:MENU"]
    fired = saved(reg)
    hold_menu(router, pad, routing.HOLD_S + 0.1)
    assert fired == [1]
    assert not [row for row in MODELS["dualsense"].layout if row[1] == "preset.save_new"]
    assert not MODELS["x360"].layout


def _an_edge_entry_keeps_hold_to_save_on_a_qualified_row_alone(edge_is_primary):
    def scenario(rig):
        rig.table.add(Binding("pad@edge:MENU", "preset.save_new", "hold"))
        rig.table.write()
        t = Bindings.load(rig.path)
        assert [b.target for b in t.of("pad") if b.source == "pad@edge:MENU"] == ["preset.save_new"]
        assert not [n for n in t.notes if "MENU" in n]
        table, r = rig.table, rig.router
        table.primaries = {"pad": "edge" if edge_is_primary else "pad"}
        fired = []
        rig.reg["preset.save_new"].fire = lambda: fired.append(1)
        edge_role = "" if edge_is_primary else "edge"
        other_role = "p2" if edge_is_primary else ""

        def held(role, base):
            pad = ScriptedPad()
            pad.frame(held={gp.MENU})
            deliver(r, pad, now=base, role=role)
            pad.frame(held={gp.MENU})
            deliver(r, pad, now=base + routing.HOLD_S, role=role)
        held(other_role, 1.0)
        assert fired == []
        held(edge_role, 3.0)
        assert fired == [1]
    return scenario


@pytest.mark.parametrize(("fixture", "scenario"), [
    ("tmp_path", _hold_to_save_is_in_the_edges_layout_once),
    ("tmp_path", _an_edge_on_any_table_saves_and_no_other_pad_does),
    ("learn_rig", _an_edge_entry_keeps_hold_to_save_on_a_qualified_row_alone(True)),
    ("learn_rig", _an_edge_entry_keeps_hold_to_save_on_a_qualified_row_alone(False)),
], ids=["layout-once", "any-table", "entry-primary", "entry-second"])
def test_the_edges_layout_saves_on_a_long_hold_only_for_its_own_pad(request, fixture, scenario):
    scenario(request.getfixturevalue(fixture))


def test_the_edges_back_and_fn_buttons_hold_the_chase_and_on_no_other_pad():
    assert {c: (t, op) for c, t, op, _ in EDGE.layout if t == CHASE_PARAM} == {
        name: (CHASE_PARAM, "momentary") for name in EDGE_CHASE}
    assert not [row for row in MODELS["dualsense"].layout if row[1] == CHASE_PARAM]
    # BACK's factory row is heard by a pad whose layout leaves BACK alone: not a Sony pad
    assert ("pad:VIEW", CHASE_PARAM, "momentary") in {
        (b.source, b.target, b.op) for b in routing.padmap()}
    assert "pad:VIEW" not in routing.layout_of(MODELS["xbox"]).sources
    assert "pad:VIEW" in routing.layout_of(EDGE).sources
    # a table row on one of the four is not heard by the Edge, and is by a pad with no such layout
    for model, heard in ((EDGE, False), (MODELS["dualsense"], True)):
        reg, _, router, pad = layout_rig(model)
        lines = reg["shape.1.lines"].value
        press(router, pad, "LP")
        assert (reg["shape.1.lines"].value != lines) is heard, model.id
        assert reg[CHASE_PARAM].value is False
    # two of the four held: the chase lasts until the last lets go
    reg, _, router, pad = layout_rig(EDGE)
    for held, on in ((("LP",), True), (("LP", "RFN"), True), (("RFN",), True), ((), False)):
        pad.frame(hold=held)
        deliver(router, pad, buttons=True)
        assert reg[CHASE_PARAM].value is on, held


def hold_create(router, pad, seconds, start=100.0):
    pad.frame(hold=("VIEW",))
    deliver(router, pad, now=start, buttons=True)
    pad.frame(hold=("VIEW",))
    deliver(router, pad, now=start + seconds, buttons=True)
    pad.frame()
    deliver(router, pad, now=start + seconds + 0.01, buttons=True)


def recording(reg):
    """`record.on` over a plain flag, as the app's recorder registers it."""
    state = NS(on=False)
    reg.toggle("record.on", "Record", lambda: state.on, lambda v: setattr(state, "on", bool(v)),
               group="output", persist=False, modulatable=False)
    return state


@pytest.mark.parametrize("model", [MODELS["dualsense"], EDGE], ids=lambda m: m.id)
def test_create_held_starts_the_recording_and_a_press_stops_it_on_a_sony_pad(model):
    reg, _, router, pad = layout_rig(model, [routing.Binding("pad:VIEW", CHASE_PARAM, "momentary")])
    rec = recording(reg)
    hold_create(router, pad, 0.05)
    assert rec.on is False                                  # a brush records nothing
    hold_create(router, pad, routing.HOLD_S + 0.1, start=200.0)
    assert rec.on is True
    pad.frame(hold=("VIEW",))                               # recording: the press stops it
    deliver(router, pad, now=300.0, buttons=True)
    assert rec.on is False
    pad.frame(hold=("VIEW",))                               # and held on, starts nothing
    deliver(router, pad, now=305.0, buttons=True)
    assert rec.on is False
    pad.frame()
    deliver(router, pad, now=306.0, buttons=True)
    pad.frame(hold=("VIEW",))                               # started, and held on: once per press
    deliver(router, pad, now=400.0, buttons=True)
    pad.frame(hold=("VIEW",))
    deliver(router, pad, now=401.0, buttons=True)
    assert rec.on is True
    deliver(router, pad, now=410.0, buttons=True)
    assert rec.on is True
    # Create is the layout's alone: no table row on it is heard
    assert reg[CHASE_PARAM].value is False


def test_back_held_records_nothing_on_a_pad_that_is_not_sonys():
    reg, _, router, pad = layout_rig(MODELS["xbox"],
                                     [routing.Binding("pad:VIEW", CHASE_PARAM, "momentary")])
    rec = recording(reg)
    pad.frame(hold=("VIEW",))
    deliver(router, pad, now=100.0, buttons=True)
    pad.frame(hold=("VIEW",))
    deliver(router, pad, now=100.0 + routing.HOLD_S + 0.1, buttons=True)
    assert rec.on is False and reg[CHASE_PARAM].value is True


# ---------------------------------------------------------------- the Joy-Con's layout


@pytest.mark.parametrize("model", [JOYCON, MODELS["joycon-r"]])
@pytest.mark.parametrize("totem_on", [False, True])
def test_the_joycons_sl_and_sr_step_the_shape_in_both_modes(model, totem_on):
    reg, _, router, pad = layout_rig(model)
    reg["totem.on"].set(totem_on)
    start = reg["shape.1.form"].base
    press(router, pad, "RP")
    assert reg["shape.1.form"].base == start + 1
    press(router, pad, "LP")
    assert reg["shape.1.form"].base == start


def test_a_second_pads_layout_is_under_its_own_role():
    reg, _, router, pad = layout_rig()
    assert {b.device for b in routing.layout_of(JOYCON, "p2").rows} == {"p2"}
    chase = reg[CHASE_PARAM]
    for _ in range(3):
        pad.frame(hold=("LB",))
        deliver(router, pad, buttons=True, role="p2")
        assert chase.value is True
    pad.frame()
    deliver(router, pad, buttons=True, role="p2")
    assert chase.value is False


# ---------------------------------------------------------------- a press given to a learn


def _the_learning_press_does_not_fire_the_old_row(rig):
    pad, lrn = ScriptedPad(), rig.learn
    faces = rig.reg["shape.1.faces"].value
    lrn.arm("shape.1.points", "pad")
    pad.frame()
    pad.frame(held={gp.A})              # pad:S is view.faces's in the factory table
    learned = learn_from(pad, lrn)
    deliver(rig.router, pad, buttons=not learned)
    assert rig.reg["shape.1.faces"].value == faces


def _a_release_this_pad_did_not_press_touches_nothing(rig):
    rig.reg[CHASE_PARAM].set(True)
    pad, r = ScriptedPad(), rig.router
    pad.frame(held={gp.VIEW})
    deliver(r, pad, now=0.0, buttons=False)
    pad.frame()
    deliver(r, pad, now=0.1)
    assert rig.reg.chasing
    rig.reg[CHASE_PARAM].set(False)


def _a_learn_press_lets_a_step_row_be(rig):
    p = rig.reg["shape.1.bright"]
    clear_pad_rows(rig.table)
    rig.table.add(Binding("pair:hat.N/hat.S", p.id, "step", 1.0))
    pad = PairPad()
    pad.frame()
    deliver(rig.router, pad, 0.0)
    was = p.position()
    pad.frame(hat=lanes.HAT_UP)
    deliver(rig.router, pad, 0.1, buttons=False)
    assert p.position() == was


@pytest.mark.parametrize(("fixture", "scenario"), [
    ("learn_rig", _the_learning_press_does_not_fire_the_old_row),
    ("learn_rig", _a_release_this_pad_did_not_press_touches_nothing),
    ("pair_rig", _a_learn_press_lets_a_step_row_be),
], ids=["old-row", "release-elsewhere", "pair-step-row"])
def test_a_press_given_to_a_learn_fires_and_releases_nothing(request, fixture, scenario):
    scenario(request.getfixturevalue(fixture))


# ---------------------------------------------------------------- two pads


def _the_router_keeps_two_pads_apart(tmp_path):
    r = registry_rig(tmp_path=tmp_path, full=True)
    table = Bindings([Binding("pad:S", "shape.1.faces", "toggle"),
                      Binding("pad@p2:S", "shape.1.points", "toggle")])
    router = Router(r.reg, table)
    one, two = TwoPadsPad(), TwoPadsPad()
    faces, points = r.reg["shape.1.faces"].value, r.reg["shape.1.points"].value
    two.hits = {gp.A}
    deliver(router, one, now=0.0)
    deliver(router, two, now=0.0, role="p2")
    assert r.reg["shape.1.faces"].value == faces and r.reg["shape.1.points"].value != points
    assert router.labels["axis@p2"] == list(gp.LANE_LABELS) and "axis" in router.labels
    assert float(router.feeds["axis@p2"][5]) == 1.0
    assert router.lane("axis@p2:RT") == ("axis@p2", 5)
    points = r.reg["shape.1.points"].value
    one.hits = {gp.A}
    two.prev = {gp.A}
    deliver(router, one, now=0.1)
    deliver(router, two, now=0.1, role="p2")
    assert r.reg["shape.1.faces"].value != faces and r.reg["shape.1.points"].value == points
    two.on = False
    deliver(router, two, now=0.2, role="p2")
    assert router.feeds["axis@p2"] is None and router.feeds["axis"] is not None
    # the pad's feel is one set, applied to every pad
    assert router.source_feel("axis@p2") == router.source_feel("axis")
    a2 = Binding("axis@p2:LX", "instances.1.amplitude", "push", 0.25)
    assert router.feel_of(a2) == router.source_feel("axis")
    # the primary's steering job counts only its own axes as claimed
    table.add(a2)
    assert router.claimed("axis") == set() and router.claimed("axis@p2") == {0}


def _two_pads_drive_their_own_routes(rig):
    one, two, r, t = ScriptedPad(), ScriptedPad(), rig.router, rig.table
    t.add(Binding("axis@p2:RT", "instances.1.amplitude", "position", 1.0))
    t.add(Binding("axis:RT", "shape.1.rate.XY", "position", 1.0))
    amp, rate = rig.reg["instances.1.amplitude"], rig.reg["shape.1.rate.XY"]
    one.frame()
    two.frame(axes=[0, 0, 0, 0, -1, 1.0])               # p2's right trigger, all the way
    deliver(r, one)
    deliver(r, two, role="p2")
    r.modulate()
    rig.reg.apply()
    assert amp.value == pytest.approx(amp.hi) and rate.value < rate.hi
    assert r.claimed("axis") == {gp.AX_RT} and r.claimed("axis@p2") == {gp.AX_RT}
    one.frame(axes=[0, 0, 0, 0, -1, 1.0])
    two.frame()
    deliver(r, one)
    deliver(r, two, role="p2")
    r.modulate()
    rig.reg.apply()
    assert rate.value == pytest.approx(rate.hi) and amp.value < amp.hi


def _a_routed_axis_drives_its_param_and_is_claimed(rig):
    pad, r = ScriptedPad(), rig.router
    rig.table.add(Binding("axis:RT", "instances.1.amplitude", "position", 1.0))
    gp.publish(r)                       # the pad names its axes, not the router
    assert r.claimed("axis") == {gp.AX_RT}
    pad.frame(axes=[0, 0, 0, 0, -1, 1.0])
    deliver(r, pad)
    assert list(r.feeds["axis"][:6]) == [0.5, 0.5, 0.5, 0.5, 0.0, 1.0]
    assert r.describe(rig.table.owner("instances.1.amplitude")).startswith("right trigger")
    r.modulate()
    rig.reg.apply()
    amp = rig.reg["instances.1.amplitude"]
    assert amp.value == pytest.approx(amp.hi)
    pad.source = None                   # unplugged: the lanes go dark
    deliver(r, pad)
    assert r.feeds["axis"] is None


@pytest.mark.parametrize(("fixture", "scenario"), [
    ("tmp_path", _the_router_keeps_two_pads_apart),
    ("learn_rig", _two_pads_drive_their_own_routes),
    ("learn_rig", _a_routed_axis_drives_its_param_and_is_claimed),
], ids=["second-pad-rows", "two-routes", "one-routed-axis"])
def test_two_pads_feed_and_fire_only_their_own_rows(request, fixture, scenario):
    scenario(request.getfixturevalue(fixture))


# ---------------------------------------------------------------- a press ends on its deck


def _a_pad_moved_mid_press(rig):
    meta, one, two = rig.meta, rig.one, rig.two
    one.table.add(Binding("pad:RP", "shape.1.lines", "momentary", layer="preset"))
    two.table.add(Binding("pad:RP", "shape.1.lines", "momentary", layer="preset"))
    one.reg["shape.1.lines"].set(False)
    two.reg["shape.1.lines"].set(True)
    io = HeldPad()
    io.is_down = False
    pad = devices.PadDevice("pad", None, devices.Context(reg=one.reg, table=one.table), io=io)
    registry = devices.DeviceRegistry(devices=[pad])
    registry.point(meta.pointer, meta.panel_pointer)

    def frame(down):
        io.was_down, io.is_down = io.is_down, down
        registry.poll(1 / 60, 1.0, router=one.router)
        assert not registry.error

    frame(True)
    assert one.reg["shape.1.lines"].value is True
    meta.point("pad", two)
    frame(True)
    assert one.reg["shape.1.lines"].value is False               # let go where it was held
    assert two.reg["shape.1.lines"].value is True
    frame(False)
    assert two.reg["shape.1.lines"].value is True                # no press here, no release
    frame(True)                                               # the next press is this deck's
    assert two.reg["shape.1.lines"].value is True
    frame(False)
    assert two.reg["shape.1.lines"].value is False


def _a_duty_change_mid_press(rig):
    meta, one, two = rig.meta, rig.one, rig.two
    row = "pad@p2:VIEW"
    one.table.add(Binding(row, "shape.1.lines", "momentary", layer="preset"))
    two.table.add(Binding(row, "shape.1.lines", "momentary", layer="preset"))
    two_was = two.reg["shape.1.lines"].value
    rig.pad2.press("VIEW")
    rig.frame()
    was = one.reg["shape.1.lines"]
    assert was.value is True and was.__dict__["_pressed_by"] == {row}
    meta.move_player(2, Duty.OFF_AIR)
    rig.pad2.was = rig.pad2.held                # still down, the press already seen
    rig.frame()
    assert one.reg["shape.1.lines"].value is False and not was.__dict__["_pressed_by"]
    assert two.reg["shape.1.lines"].value == two_was
    rig.pad2.press()                            # the release has nothing to end on deck 2
    rig.frame()
    assert two.reg["shape.1.lines"].value == two_was and one.reg["shape.1.lines"].value is False
    rig.pad2.press("VIEW")                      # a new press acts there
    rig.frame()
    assert two.reg["shape.1.lines"].value is True and one.reg["shape.1.lines"].value is False


def _an_osc_press(rig):
    one, two = rig.one, rig.two
    source = "phone:hit"
    one.table.row_schemes = (*one.table.row_schemes, "phone")   # what its device tells the table
    for d in (one, two):
        d.table.add(Binding(source, "shape.1.lines", "momentary", layer="preset"))
    d = osc.OscDevice("phone", {"hits": ["hit"]}, rig.devs.ctx, io=NS())
    d.heard, d.now = 0.0, 0.0                   # connected, for all it is asked here
    d.hits = [("hit", 1.0)]
    d.act(one.router)
    assert one.reg["shape.1.lines"].value is True
    d.hits = []
    d.act(two.router)
    assert one.reg["shape.1.lines"].value is False and not d._pressed
    assert not one.reg["shape.1.lines"].__dict__["_pressed_by"]


def _a_chase_held_when_the_player_moves(rig):
    meta, one, two = rig.meta, rig.one, rig.two
    two_patches(rig)
    row = "pad@p2:VIEW"
    for d in (one, two):
        d.table.add(Binding(row, "deck.chase", "momentary", layer="preset"))
    rig.pad2.press("VIEW")
    rig.frame()
    assert one.reg.chasing
    meta.move_player(2, Duty.OFF_AIR)
    rig.pad2.was = rig.pad2.held
    rig.frame()
    assert not one.reg.chasing and not two.reg.chasing


def _an_undo_mid_press(rig):
    from ._3 import by_hand, here_meta, undo_once
    here_meta(rig)
    meta, one, two = rig.meta, rig.one, rig.two
    row = "pad@p2:VIEW"
    one.table.add(Binding(row, "shape.1.lines", "momentary", layer="preset"))
    two.table.add(Binding(row, "shape.1.lines", "momentary", layer="preset"))
    one_was = one.reg["shape.1.lines"].value
    by_hand(rig, meta.move_player, 2, Duty.OFF_AIR)
    rig.pad2.press("VIEW")
    rig.frame()
    was = two.reg["shape.1.lines"]
    assert was.value is True and was.__dict__["_pressed_by"] == {row}
    undo_once(rig)
    rig.pad2.was = rig.pad2.held                # still down, the press already seen
    rig.frame()
    assert two.reg["shape.1.lines"].value is False and not was.__dict__["_pressed_by"]
    assert one.reg["shape.1.lines"].value == one_was


@pytest.mark.parametrize(("fixture", "scenario"), [
    ("pointed_rig", _a_pad_moved_mid_press),
    ("players_rig", _a_duty_change_mid_press),
    ("players_rig", _an_osc_press),
    ("players_rig", _a_chase_held_when_the_player_moves),
    ("players_rig", _an_undo_mid_press),
], ids=["pointer-move", "duty-change", "osc-hit", "chase-held", "undone-move"])
def test_a_press_ends_on_the_deck_it_began_on(request, fixture, scenario):
    scenario(request.getfixturevalue(fixture))


def test_a_chase_follows_the_players_deck(players_rig):
    rig = players_rig
    meta, one, two = rig.meta, rig.one, rig.two
    two_patches(rig)
    row = "pad@p2:VIEW"
    for d in (one, two):
        d.table.add(Binding(row, "deck.chase", "momentary", layer="preset"))
    meta.move_player(2, Duty.OFF_AIR)
    bases_one = pan_bases(one)
    steps_one = len(one.undo.stack)
    rig.pad2.x = 1.0
    rig.pad2.press("VIEW")
    rig.frame()
    assert two.reg.chasing and not one.reg.chasing
    rig.frame(3)
    pushed = two.reg["shape.1.position.x"].value
    rig.pad2.press()
    rig.frame()
    assert not two.reg.chasing
    rig.pad2.x = 0.5                            # the look stays, on deck 2
    rig.frame()
    assert two.reg["shape.1.position.x"].base == pytest.approx(pushed)
    assert two.reg["shape.1.position.x"].value == pytest.approx(pushed)
    assert pan_bases(one) == bases_one
    assert len(one.undo.stack) == steps_one
    assert [s.label for s in two.undo.stack].count(CHASE_LABEL) == 1


class GatePad(FakePad):
    """A pad that publishes its lanes and says which buttons are down."""

    def __init__(self):
        super().__init__()
        self.on = True
        self.buttons_named = {**gp.BUTTONS, "LP": gp.LP, "RP": gp.RP}
        self.down_now: set[int] = set()

    def publish(self, router, scheme="axis"):
        gp.publish(router, scheme)

    def lanes(self):
        return [0.5, 0.5, 0.5, 0.5, 0.0, 1.0] + [0.0] * len(gp.DIAL_LANES)

    def down(self, code):
        return code in self.down_now

    def held_lanes(self):
        return gp.held_lanes(self)


def test_a_route_gated_on_a_pad_button_acts_only_while_it_is_held(tmp_path):
    r = registry_rig(tmp_path=tmp_path, full=True)
    table = Bindings([Binding("axis:RT", "shape.1.scale", "push", 0.5, when="pad:RP"),
                      Binding("axis:RT", "shape.1.bright", "push", 0.5, when="pad:TOUCH")])
    router = Router(r.reg, table)
    pad = GatePad()
    zoom, bright = r.reg["shape.1.scale"], r.reg["shape.1.bright"]
    rest = zoom.value

    def frame():
        deliver(router, pad, buttons=False)
        router.modulate(DT, 0.0)
        r.reg.apply()

    frame()
    assert zoom.value == rest                           # up: the row is shut
    pad.down_now = {gp.RP}
    frame()
    assert zoom.value != rest                           # held: it acts
    assert router.describe(table.bindings[0]).endswith("while right back button")
    pad.down_now = set()
    frame()
    assert zoom.value == rest                           # let go: the base is back
    b0 = bright.value
    pad.down_now = {gp.TOUCH}
    frame()
    assert bright.value == b0                           # a button this pad lacks never opens
    pad.down_now = {gp.RP}
    frame()
    router.pad_lost()
    router.modulate(DT, 0.0)
    r.reg.apply()
    assert zoom.value == rest                           # the pad gone: shut, not held open


# ---------------------------------------------------------------- what the chase commits


@pytest.mark.parametrize(("source", "when", "played"), [
    ("axis:RT", None, True), ("axis:LX", None, True), ("axis@p2:L.N", None, True),
    ("pair:RB/LB", None, True), ("touch:x", None, True), ("motion:roll", None, True),
    ("hand:left.x", None, True), ("hands:gap", None, True), ("phone:x", None, True),
    ("ext:0", None, True),
    ("lfo:0", None, False), ("env:1", None, False), ("seq:0", None, False),
    ("mod:2", None, False), ("lane@analyzer:0", None, False),
    ("lfo:0", "pad:RP", True), ("lfo:0", "pad@p2:LP", True),
    ("lane@analyzer:0", "hand:right.pinch.index", True),
    ("lfo:0", "mod:3", False), ("axis:RT", "mod:3", True),
])
def test_a_row_is_played_when_a_controller_feeds_it_or_lets_it_through(source, when, played):
    assert Binding(source, "shape.1.bright", "push", 0.5, when=when).is_played is played
    assert Binding(source, "shape.1.bright", "position", 1.0, when=when).is_played is played


def test_the_chase_commits_the_pads_rows_and_a_modulators_only_behind_a_button(tmp_path):
    r = registry_rig(tmp_path=tmp_path, full=True)
    table = Bindings([Binding("axis:RT", "shape.1.scale", "push", 0.2),
                      Binding("lane@analyzer:0", "shape.1.bright", "push", 0.2),
                      Binding("lane@analyzer:0", "shape.1.lines_alpha", "push", 0.2, when="pad:RP")])
    router = Router(r.reg, table)
    pad = GatePad()
    pad.down_now = {gp.RP}
    ids = ("shape.1.scale", "shape.1.bright", "shape.1.lines_alpha")
    for pid in ids:
        r.reg[pid].set_norm(0.4)
    r.chain.out[:] = CEIL

    def frame():
        deliver(router, pad, buttons=False)
        feed(router, r.chain)
        router.modulate(DT, 0.0)
        r.reg.apply()

    frame()
    shown = {pid: r.reg[pid].eff_norm for pid in ids}
    assert all(shown[pid] == pytest.approx(0.6) for pid in ids)
    r.reg.base_chase(True)
    frame()
    r.reg.base_chase(False)
    frame()
    assert {pid: r.reg[pid].eff_norm for pid in ids} == pytest.approx(shown), "nothing shown moved"
    assert r.reg["shape.1.scale"].norm == pytest.approx(0.6), "the trigger's push is in the base"
    assert r.reg["shape.1.bright"].norm == pytest.approx(0.4), "the band's is not"
    assert r.reg["shape.1.lines_alpha"].norm == pytest.approx(0.6), "behind a held button, it is"
