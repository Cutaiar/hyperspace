"""Which deck a controller acts on: pointers, holders, and what follows a player."""

# ruff: noqa: F811

from types import SimpleNamespace

import pytest
from support.presses import poi_step, totem_step
from support.totem import FakePad
from support.undo import boot

from hyperspace import devices, gamepad, graphview, osc, poi, undo
from hyperspace.deck import KEYS, MOUSE, Deck, MetaController
from hyperspace.learn import SAVE_PARAM
from hyperspace.players import Duty, Players
from hyperspace.pointer import Pointer, Through
from hyperspace.routing import Binding
from hyperspace.routing_sources import Sources

from ._6 import (
    DT,
    GRAB,
    ONE_STICK,
    PX,
    PY,
    TWO_STICK,
    Stick,
    pad_role,
    pans,
    rig,  # noqa: F401
    routes,
    shared,  # noqa: F401
    two_patches,
)


def _call(scenario, rig):
    scenario(rig)


def test_a_holder_reads_through_its_pointer_and_refuses_assignment():
    class Holder:
        reg = Through("reg")
        deck = Through(None)

    deck = SimpleNamespace(reg="the deck's")
    h = Holder()
    assert not hasattr(h, "reg")                 # as an attribute never set
    h.reg = "assigned"
    assert h.reg == "assigned"
    h.pointer = Pointer(deck)
    assert h.reg == "the deck's" and h.deck is deck
    with pytest.raises(AttributeError, match="move the pointer"):
        h.reg = "ignored"
    assert isinstance(Holder.reg, Through)


# ---------------------------------------------------------------- a row acts on its player's deck

def _each_player_moves_only_the_deck_it_is_on(rig):
    meta, one, two = rig.meta, rig.one, rig.two
    two_patches(rig)
    rest_one, rest_two = pans(one), pans(two)
    meta.move_player(2, Duty.OFF_AIR)
    rig.pad1.x, rig.pad2.x = 1.0, 0.0
    rig.frame()
    # deck 1: player 1 moves pan.x, player 2's row on pan.y is dormant
    assert one.reg[PX].value > rest_one[0] and one.reg[PY].value == rest_one[1]
    # deck 2: player 2 moves pan.x, player 1's row on pan.y is dormant
    assert two.reg[PX].value < rest_two[0] and two.reg[PY].value == rest_two[1]
    # letting go of one moves nothing of the other's
    was = two.reg[PX].value
    rig.pad1.x = 0.5
    rig.frame()
    assert one.reg[PX].value == rest_one[0] and two.reg[PX].value == was


def _a_controller_with_every_player_on_air_drives_deck_1_and_only_deck_1(rig):
    """The default: on air is deck 1. Deck 2's rows wait for a player."""
    one, two = rig.one, rig.two
    two_patches(rig)
    rest_two = pans(two)
    rig.pad1.x = rig.pad2.x = 1.0
    rig.frame()
    assert one.reg[PX].modulated and one.reg[PY].modulated
    assert pans(two) == rest_two and not two.reg[PX].modulated


def _coming_back_to_a_deck_starts_afresh(rig):
    meta, one = rig.meta, rig.one
    two_patches(rig)
    rig.pad2.x = 1.0
    rig.frame()
    out = one.reg[PY].value
    meta.move_player(2, Duty.OFF_AIR)
    rig.frame()
    assert one.reg[PY].value != out and not one.reg[PY].modulated
    meta.move_player(2, Duty.ON_AIR)
    rig.frame()
    assert one.reg[PY].value == pytest.approx(out)


def _a_gate_and_a_modifier_on_a_player_elsewhere_read_nothing(rig):
    meta, one, two = rig.meta, rig.one, rig.two
    one.table.set_routes([*one.table.routes(),
                          Binding("lfo:0", PX, "push", 1.0, when="axis@p2:LT")])
    rig.frame()
    gate = next(b for b in one.table.routes() if b.when)
    rig.pad2.lanes = lambda: [0.5, 0.5, 0.5, 0.5, 1.0, 0.0]
    rig.frame()
    assert one.router.gated(gate) is True
    meta.move_player(2, Duty.OFF_AIR)
    rig.frame()
    assert one.router.gated(gate) is False
    assert one.router._reading("axis@p2:LT", None) is None
    assert two.router._reading("axis@p2:LT", None) == 1.0


@pytest.mark.parametrize(
    "scenario",
    [_each_player_moves_only_the_deck_it_is_on,
     _a_controller_with_every_player_on_air_drives_deck_1_and_only_deck_1,
     _coming_back_to_a_deck_starts_afresh,
     _a_gate_and_a_modifier_on_a_player_elsewhere_read_nothing],
    ids=lambda f: f.__name__.strip("_"))
def test_each_player_moves_only_the_deck_it_is_on(rig, scenario):
    _call(scenario, rig)


def _the_hands(rig):
    """A hand is a scheme no one qualifies: its rows act where its holder is."""
    meta, one, two = rig.meta, rig.one, rig.two
    routes(one, ("hand:right.grab", PX))
    routes(two, ("hand:right.grab", PX))
    rig.frame()
    rest_one, rest_two = one.reg[PX].value, two.reg[PX].value
    rig.hands.grab = 1.0
    rig.frame()
    assert one.reg[PX].value != rest_one and two.reg[PX].value == rest_two
    meta.register("hands", 2)
    meta.move_player(2, Duty.OFF_AIR)
    rig.frame()
    assert one.reg[PX].value == rest_one and two.reg[PX].value != rest_two


def _the_bridge(rig):
    meta, one, two = rig.meta, rig.one, rig.two
    ctx = rig.devs.ctx
    bridge = devices.BridgeDevice("bridge", None, ctx, io=SimpleNamespace(
        reconnect=lambda: None, receive=lambda src: src.feed("ext", [1.0]),
        publish=lambda _src: None, send_values=lambda _values: None))
    rig.devs.devices.append(bridge)
    rig.devs._opened.add("bridge")
    rig.devs.point(meta.pointer, meta.panel_pointer)
    routes(one, ("ext:0", PX))
    routes(two, ("ext:0", PY))
    rig.frame()
    assert one.reg[PX].modulated and not two.reg[PY].modulated
    meta.register("bridge", 4)
    meta.move_player(4, Duty.OFF_AIR)
    rig.frame()
    assert two.reg[PY].modulated and not one.reg[PX].modulated


@pytest.mark.parametrize("scenario", [_the_hands, _the_bridge], ids=["hands", "bridge"])
def test_a_devices_rows_go_with_whoever_holds_it(rig, scenario):
    _call(scenario, rig)


def _cable(view, target):
    return next(c for c in view.cables
                if isinstance(c.ref, Binding) and c.ref.target == target)


def _a_row_on_a_player_with_no_controller_is_dormant_and_drawn(rig):
    one = rig.one
    routes(one, ("axis@p3:LX", PX))
    rig.frame()
    rest = one.reg[PX].value
    rig.frame()
    assert one.reg[PX].value == rest and not one.reg[PX].modulated
    assert any(w.role == "p3" and w.state == devices.MISSING
               for w in devices.wants(one.table, rig.devs))
    view = graphview.build(one.table, one.reg, one.router, rig.devs, None, None)
    node = view.node("device:p3")
    assert node is not None and node.placeholder
    assert _cable(view, PX).dormant


def _a_row_on_a_player_on_the_other_deck_is_drawn_dormant_too(rig):
    meta, one = rig.meta, rig.one
    routes(one, (TWO_STICK, PX))
    rig.pad2.x = 1.0
    rig.frame()
    live = graphview.build(one.table, one.reg, one.router, rig.devs, None, None)
    assert not _cable(live, PX).dormant
    meta.move_player(2, Duty.OFF_AIR)
    rig.frame()
    away = graphview.build(one.table, one.reg, one.router, rig.devs, None, None)
    assert _cable(away, PX).dormant


@pytest.mark.parametrize(
    "scenario",
    [_a_row_on_a_player_with_no_controller_is_dormant_and_drawn,
     _a_row_on_a_player_on_the_other_deck_is_drawn_dormant_too],
    ids=lambda f: f.__name__.strip("_"))
def test_a_row_on_an_absent_or_away_player_is_dormant_and_drawn_dormant(rig, scenario):
    _call(scenario, rig)


def test_the_away_set_lists_controller_schemes_and_refreshes_on_every_move(rig):
    meta, one, two = rig.meta, rig.one, rig.two
    # no registry, or a bare one, hides nothing
    bare = Sources()
    assert bare.away_from(object()) == frozenset()
    bare.use(SimpleNamespace(continuous_schemes=tuple))
    assert bare.away_from(object()) == frozenset()
    # the analyzer and a deck's own lanes are nobody's
    away = one.sources.away_from(two.router)
    assert {"axis", "axis@p2", "pair", "motion", "touch", "hand"} <= away
    assert "lane" not in away and "lfo" not in away and "env" not in away
    assert one.sources.away_from(one.router) == frozenset()
    # right at once after a pointer move
    src = one.sources
    assert "axis@p2" in src.away_from(two.router)
    meta.move_player(2, Duty.OFF_AIR)
    moved = src.away_from(two.router)
    assert "axis@p2" not in moved
    assert "axis@p2" in src.away_from(one.router)
    # and after a list change
    rig.devs.apply(rig.devs.entries)             # an empty list: every device gone
    assert src.away_from(two.router) != moved
    assert src.away_from(two.router) == frozenset()


def _moving_a_player_moves_everything_it_holds_and_nothing_else(rig, tmp_path):
    meta, one, two = rig.meta, rig.one, rig.two
    meta.register("hands", 2)
    assert meta.players.player_of("hands").number == 2
    meta.move_player(2, Duty.OFF_AIR)
    assert meta.pointer("hands").deck is two and meta.pointer("p2").deck is two
    assert meta.pointer("pad").deck is one
    assert meta.panel is one and meta.on_air is one
    assert meta.pointer(KEYS).deck is one and meta.pointer(MOUSE).deck is one


def _a_duty_means_a_deck_until_the_crossfader_says_otherwise(rig, tmp_path):
    meta, one, two = rig.meta, rig.one, rig.two
    assert meta.deck_for(Duty.ON_AIR) is one and meta.deck_for("off_air") is two
    meta.move_player(2, Duty.OFF_AIR)
    assert meta.pointer("p2").deck is two and meta.pointer("pad").deck is one
    assert meta.pointer("hands").deck is one
    meta.move_player(2, Duty.ON_AIR)
    assert meta.pointer("p2").deck is one


def _an_off_air_player_stays_with_the_off_air_deck_when_on_air_moves(rig, tmp_path):
    """What the meta controller does as the fader passes the middle."""
    meta, one, two = rig.meta, rig.one, rig.two
    meta.move_player(2, Duty.OFF_AIR)
    meta.on_air_pointer.deck = two
    meta.place_players()
    assert meta.off_air is one
    assert meta.pointer("p2").deck is one and meta.pointer("pad").deck is two


def _a_player_off_air_at_launch_starts_there(rig, tmp_path):
    players = Players.load(tmp_path)
    players.move(2, Duty.OFF_AIR)
    meta = MetaController(rig.one, rig.two, Players.load(tmp_path))
    assert meta.pointer("p2").deck is rig.two and meta.pointer("pad").deck is rig.one
    assert meta.pointer(KEYS).deck is rig.one and meta.pointer(MOUSE).deck is rig.one


@pytest.mark.parametrize(
    "scenario",
    [_moving_a_player_moves_everything_it_holds_and_nothing_else,
     _a_duty_means_a_deck_until_the_crossfader_says_otherwise,
     _an_off_air_player_stays_with_the_off_air_deck_when_on_air_moves,
     _a_player_off_air_at_launch_starts_there],
    ids=lambda f: f.__name__.strip("_"))
def test_a_players_pointers_follow_its_duty(rig, tmp_path, scenario):
    scenario(rig, tmp_path)


def _a_list_change_that_changes_a_player_moves_the_pointer(rig):
    """`p2` off air; disable `pad`, `p2` is the primary, so player 1's, on air."""
    meta, one, two = rig.meta, rig.one, rig.two
    meta.move_player(2, Duty.OFF_AIR)
    assert meta.pointer("p2").deck is two
    meta.players.tell(("pad", "p2"), ("p2",))    # what the re-read list tells it
    meta.reseat()
    assert meta.players.player_of("p2").number == 1 and meta.pointer("p2").deck is one


def _a_reseat_leaves_a_controller_mapped_elsewhere_alone(rig):
    meta, two = rig.meta, rig.two
    meta.point("p2", two)
    meta.reseat()
    assert meta.pointer("p2").deck is two


@pytest.mark.parametrize(
    "scenario",
    [_a_list_change_that_changes_a_player_moves_the_pointer,
     _a_reseat_leaves_a_controller_mapped_elsewhere_alone],
    ids=lambda f: f.__name__.strip("_"))
def test_reseat_follows_a_list_change_and_leaves_a_hand_mapped_controller(rig, scenario):
    _call(scenario, rig)


def test_an_osc_device_closed_after_a_move_takes_its_lanes_with_it(rig):
    """Where it was live: `close` pops through a router's views."""
    one, two = rig.one, rig.two
    one.sources.feed("phone", [0.5])
    rig.devs.holders()["phone"] = rig.meta.pointer("p2")
    rig.meta.move_player(2, Duty.OFF_AIR)
    router = one.router
    assert "phone" not in router.feeds
    d = osc.OscDevice("phone", {}, rig.devs.ctx, io=SimpleNamespace(close=lambda: None))
    d._router = router
    d.close()
    assert "phone" not in one.sources.feeds and "phone" not in two.router.feeds


# ---------------------------------------------------------------- mapping moves a controller

def _mapping_a_controller_on_the_other_deck_moves_it_there(rig):
    meta, one, two = rig.meta, rig.one, rig.two
    two.learn.mapped = lambda b: rig.devs.mapped(two, b)
    meta.point_panel(two)
    two.learn.arm("shape.1.lines", "pad")
    two.learn.learn_pad_button("pad@p2:VIEW")
    meta.point_panel(one)
    assert meta.pointer("p2").deck is two and meta.pointer("pad").deck is one
    assert meta.players.player_of("p2").duty == Duty.ON_AIR       # the player did not move
    rig.frame()
    meta.move_player(2, Duty.ON_AIR)            # no change of duty: where it is stands…
    meta.place_players()                        # …until the players are placed
    assert meta.pointer("p2").deck is one


def _the_same_axis_learned_again_on_the_other_deck_moves_it_too(rig):
    """It said "learned", and the pad stayed away with the row dead."""
    meta, two = rig.meta, rig.two
    two.learn.mapped = lambda b: rig.devs.mapped(two, b)
    routes(two, (TWO_STICK, PX))
    two.learn.arm(PX)
    two.learn.learn_source(TWO_STICK)
    assert meta.pointer("p2").deck is two
    assert len([b for b in two.table.routes() if b.target == PX]) == 1


def _a_learn_that_makes_no_row_moves_nothing(rig):
    two = rig.two
    seen = []
    two.learn.mapped = seen.append
    two.learn.arm("shape.1.lines", "hand:left")     # not this pad's to complete
    assert two.learn.learn_pad_button("pad@p2:VIEW") is False
    two.learn.arm(SAVE_PARAM)                    # refused on any button
    assert two.learn.learn_pad_button("pad@p2:VIEW") is False
    assert seen == [] and rig.meta.pointer("p2").deck is rig.one


def _controller_of_finds_a_rows_device(rig):
    one = rig.one
    of = rig.devs.controller_of
    assert of(one.table, Binding("pad@p2:S", "shape.1.lines", "toggle")).role == "p2"
    assert of(one.table, Binding("axis:LX", PX, "push", 1.0)).role == "pad"
    assert of(one.table, Binding(GRAB, PX, "push", 1.0)).role == "hands"
    assert of(one.table, Binding("lfo:0", PX, "push", 1.0)) is None


@pytest.mark.parametrize(
    "scenario",
    [_mapping_a_controller_on_the_other_deck_moves_it_there,
     _the_same_axis_learned_again_on_the_other_deck_moves_it_too,
     _a_learn_that_makes_no_row_moves_nothing,
     _controller_of_finds_a_rows_device],
    ids=lambda f: f.__name__.strip("_"))
def test_mapping_a_controller_on_the_other_deck_moves_it_there(rig, scenario):
    _call(scenario, rig)


def _run_sticks(r, *, players):
    """One rig and pushed sticks, with or without the players."""
    second = Deck.beside(r.deck)
    ctx = devices.Context(reg=r.deck.reg, table=r.deck.table)
    pad = Stick()
    d = devices.PadDevice("pad", None, ctx, io=pad)
    devs = devices.DeviceRegistry(devices=[d], ctx=ctx)
    if players:
        meta = MetaController(r.deck, second)
        devs.point(meta.pointer, meta.panel_pointer)
    r.deck.router.use(devs)
    out = []
    router = r.deck.router
    routes(r.deck, (ONE_STICK, PX), ("axis:RY", PY))
    for k in range(40):
        pad.motion.step((0.0, 0.0, 0.0), (0.0, 1.0, 0.0), DT)
        pad.x = 0.5 + 0.5 * ((k % 10) / 10)
        devs.poll(DT, k * DT, router=router)
        devs.feed(r.deck.sources)
        router.modulate(DT, k * DT)
        r.deck.reg.apply()
        # `preset.select` reads the deck off air's slot once there are two decks: a pad's
        # light, nothing of this deck's
        out.append({p.id: repr(p.value) for p in r.deck.reg
                    if p.group not in ("ui", "panel") and p.id != "preset.select"})
    return out


def test_every_player_on_air_is_to_the_bit_what_no_players_was(tmp_path):
    plain = _run_sticks(boot(tmp_path / "a"), players=False)
    undo.install(None)
    pointed = _run_sticks(boot(tmp_path / "b"), players=True)
    undo.install(None)
    assert pointed == plain


# ---------------------------------------------------------------- the totem's angle, the poi's home

def _turn(pad, reg, state, frames=30):
    for _ in range(frames):
        pad.frame(gyro=(0.0, 0.0, 200.0))
        totem_step(state, pad, reg, DT, "pad")


def _a_turn_on_deck_2_does_not_jump_deck_1s_phase(shared):
    """One `ang` across decks: turn on 2, point back to 1, and 1 must not jump."""
    one, two, state = shared.one, shared.two, shared.state
    one.reg["shape.1.phase.XY"].set(0.3)
    two.reg["shape.1.phase.XY"].set(-0.7)
    state.on = True
    pad = FakePad()
    _turn(pad, two.reg, state)
    turned = two.reg["shape.1.phase.XY"].base
    assert turned != pytest.approx(-0.7) and one.reg["shape.1.phase.XY"].base == 0.3
    _turn(pad, one.reg, state, frames=1)        # pointed back
    assert one.reg["shape.1.phase.XY"].base == pytest.approx(0.3)   # adopted: nothing jumps
    assert two.reg["shape.1.phase.XY"].base == turned
    assert state.on_reg is one.reg
    _turn(pad, one.reg, state)
    assert one.reg["shape.1.phase.XY"].base != pytest.approx(0.3)
    assert two.reg["shape.1.phase.XY"].base == turned


def _the_tilt_goes_back_to_the_deck_it_was_added_to(shared):
    one, two, state = shared.one, shared.two, shared.state
    state.on = True
    pad = FakePad()
    tilted = (0.5, 0.86, 0.0)
    pad.frame(accel=(0.0, 1.0, 0.0))
    totem_step(state, pad, two.reg, DT, "pad")
    for _ in range(40):
        pad.frame(accel=tilted)
        totem_step(state, pad, two.reg, DT, "pad")
    assert any(state.pan_out)
    p1, p2 = one.reg[PX].base, two.reg[PX].base
    assert p2 != 0.0
    pad.frame(accel=(0.0, 1.0, 0.0))
    totem_step(state, pad, one.reg, DT, "pad")
    assert two.reg[PX].base == pytest.approx(0.0, abs=1e-9)     # given back where it was added
    assert one.reg[PX].base == p1


def _switching_off_on_the_other_deck_gives_the_pan_back_where_it_was(shared):
    one, two, state = shared.one, shared.two, shared.state
    state.on = True
    pad = FakePad()
    pad.frame(accel=(0.0, 1.0, 0.0))
    totem_step(state, pad, two.reg, DT, "pad")
    for _ in range(40):
        pad.frame(accel=(0.5, 0.86, 0.0))
        totem_step(state, pad, two.reg, DT, "pad")
    assert two.reg[PX].base != 0.0
    one.reg["totem.on"].set(False)              # the panel on deck 1
    assert two.reg[PX].base == pytest.approx(0.0, abs=1e-9) and one.reg[PX].base == 0.0


def _a_reset_of_the_other_deck_leaves_the_angles_alone(shared):
    one, two, state = shared.one, shared.two, shared.state
    state.on = True
    two.reg["shape.1.phase.XY"].set(0.5)
    pad = FakePad()
    _turn(pad, two.reg, state)
    turned = two.reg["shape.1.phase.XY"].base
    one.reg["shape.1.phase.XY"].set(0.3)
    one.reg["totem.reset"].fire()               # the panel on deck 1
    assert one.reg["shape.1.phase.XY"].base == 0.0
    _turn(pad, two.reg, state, frames=1)
    assert two.reg["shape.1.phase.XY"].base == pytest.approx(turned, abs=0.1)
    assert one.reg["shape.1.phase.XY"].base == 0.0


def _the_pad_device_carries_the_totem_to_the_players_deck(shared):
    meta, one, two, state = shared.meta, shared.one, shared.two, shared.state
    one.reg["shape.1.phase.XY"].set(0.3)
    two.reg["shape.1.phase.XY"].set(-0.7)
    state.on = True
    shared.frame()
    assert state.driving is not None and state.on_reg is one.reg
    meta.move_player(1, Duty.OFF_AIR)
    shared.frame()
    assert state.on_reg is two.reg
    assert two.reg["shape.1.phase.XY"].base == pytest.approx(-0.7)
    assert one.reg["shape.1.phase.XY"].base == pytest.approx(0.3)
    meta.move_player(1, Duty.ON_AIR)
    shared.frame()
    assert state.on_reg is one.reg and one.reg["shape.1.phase.XY"].base == pytest.approx(0.3)


@pytest.mark.parametrize(
    "scenario",
    [_a_turn_on_deck_2_does_not_jump_deck_1s_phase,
     _the_tilt_goes_back_to_the_deck_it_was_added_to,
     _switching_off_on_the_other_deck_gives_the_pan_back_where_it_was,
     _a_reset_of_the_other_deck_leaves_the_angles_alone,
     _the_pad_device_carries_the_totem_to_the_players_deck],
    ids=lambda f: f.__name__.strip("_"))
def test_the_totem_keeps_its_angles_per_deck(shared, scenario):
    scenario(shared)


def _swing(pad, reg, state, frames=30):
    for _ in range(frames):
        pad.frame(gyro=(0.0, 0.0, 200.0))
        poi_step(state, pad, reg, DT, "pad")


def _the_poi_leaves_a_deck_at_home_and_writes_only_the_next(shared):
    one, two, swing = shared.one, shared.two, shared.swing
    one.reg[PX].set(0.25)
    two.reg[PX].set(-0.25)
    two_zoom, one_zoom = two.reg["shape.1.scale"].base, one.reg["shape.1.scale"].base
    swing.on = True
    pad = FakePad()
    _swing(pad, two.reg, swing)
    assert swing.on_reg is two.reg
    assert one.reg[PX].base == 0.25 and two.reg[PX].base != -0.25
    _swing(pad, one.reg, swing, frames=1)       # pointed back
    assert swing.on_reg is one.reg
    assert two.reg[PX].base == pytest.approx(-0.25)             # home
    assert two.reg["shape.1.scale"].base == pytest.approx(two_zoom)
    assert swing.pan_home[0] == pytest.approx(0.25)             # this deck's home, not that one's
    _swing(pad, one.reg, swing)
    assert two.reg[PX].base == pytest.approx(-0.25)
    one.reg["poi.on"].set(False)
    assert one.reg[PX].base == pytest.approx(0.25)
    assert one.reg["shape.1.scale"].base == pytest.approx(one_zoom)


def _a_poi_whose_sensors_dropped_still_leaves_its_deck_at_home(shared):
    """`driving` is None by then, yet the old deck goes home and its homes do not
    pass to the new one."""
    one, two, swing = shared.one, shared.two, shared.swing
    one.reg[PX].set(0.25)
    two.reg[PX].set(-0.25)
    zoom = one.reg["shape.1.scale"].base
    swing.on = True
    pad = FakePad()
    _swing(pad, one.reg, swing)
    assert one.reg[PX].base != 0.25
    pad.on = False
    poi_step(swing, pad, one.reg, DT, "pad")     # the sensors go quiet
    assert swing.driving is None and swing.on_reg is one.reg
    pad.on = True
    _swing(pad, two.reg, swing, frames=1)        # back, on the other deck
    assert one.reg[PX].base == pytest.approx(0.25)
    assert one.reg["shape.1.scale"].base == pytest.approx(zoom)
    assert swing.pan_home[0] == pytest.approx(-0.25) and swing.on_reg is two.reg


def _switching_the_poi_off_on_the_other_deck_sends_home_where_it_swung(shared):
    one, two, swing = shared.one, shared.two, shared.swing
    two.reg[PX].set(-0.25)
    swing.on = True
    pad = FakePad()
    _swing(pad, two.reg, swing)
    one.reg["poi.on"].set(False)
    assert two.reg[PX].base == pytest.approx(-0.25)


def _the_poi_owns_the_pan_only_on_its_own_deck(shared):
    one, two, swing, state = shared.one, shared.two, shared.swing, shared.state
    swing.on = True
    assert poi.owns_pan(one.reg) and poi.owns_pan(two.reg)      # before it has a deck
    _swing(FakePad(), two.reg, swing, frames=1)
    assert poi.owns_pan(two.reg) and not poi.owns_pan(one.reg)
    state.on = True
    pad = FakePad()
    pad.frame(accel=(0.0, 1.0, 0.0))
    totem_step(state, pad, one.reg, DT, "other")
    for _ in range(40):
        pad.frame(accel=(0.5, 0.86, 0.0))
        totem_step(state, pad, one.reg, DT, "other")
    assert one.reg[PX].base != 0.0              # the totem's tilt on the deck the poi is not on


@pytest.mark.parametrize(
    "scenario",
    [_the_poi_leaves_a_deck_at_home_and_writes_only_the_next,
     _a_poi_whose_sensors_dropped_still_leaves_its_deck_at_home,
     _switching_the_poi_off_on_the_other_deck_sends_home_where_it_swung,
     _the_poi_owns_the_pan_only_on_its_own_deck],
    ids=lambda f: f.__name__.strip("_"))
def test_the_poi_keeps_its_home_per_deck(shared, scenario):
    scenario(shared)


# ---------------------------------------------------------------- the steering job

def _the_pad_with_the_steering_job_is_the_first_on_its_deck(rig, monkeypatch):
    """With everyone on air the first pad's alone, as ever; a player off
    air has a stick that orbits."""
    meta, one, two = rig.meta, rig.one, rig.two
    steered = []
    monkeypatch.setattr(gamepad, "steer",
                        lambda pad, router, *a, scheme="axis", **k: steered.append((pad, router, scheme)))
    rig.frame()
    assert steered == [(rig.pad1, one.router, "axis")]
    steered.clear()
    meta.move_player(2, Duty.OFF_AIR)
    rig.frame()
    assert steered == [(rig.pad1, one.router, "axis"), (rig.pad2, two.router, "axis@p2")]
    steered.clear()
    meta.move_player(1, Duty.OFF_AIR)
    rig.frame()
    assert steered == [(rig.pad1, two.router, "axis")]         # one on a deck


def _the_only_pad_given_to_player_2_steers_and_it_is_said(rig, monkeypatch):
    players = rig.meta.players
    players.hold("pad", 2)
    ctx = devices.Context(reg=rig.one.reg, table=rig.one.table, players=players)
    (d,) = devices.make_all([pad_role("pad")], ctx)
    assert d.qualifier == "p2"
    d.io = rig.pad1
    devs = devices.DeviceRegistry(devices=[d], ctx=ctx)
    assert any("no pad is player 1's" in n for n in devs.notes)
    devs.point(rig.meta.pointer, rig.meta.panel_pointer)
    rig.one.router.use(devs)
    steered = []
    monkeypatch.setattr(gamepad, "steer", lambda pad, *a, **k: steered.append(pad))
    devs.poll(DT, 0.0, router=rig.one.router)
    assert steered == [rig.pad1]
    routes(rig.one, (ONE_STICK, PX))
    wanted = {w.role: w.state for w in devices.wants(rig.one.table, devs)}
    assert wanted["player 1"] == devices.MISSING and "pad" not in wanted


def _the_steering_second_pad_reads_its_own_lanes(rig, monkeypatch):
    rig.meta.move_player(2, Duty.OFF_AIR)
    rig.pad2.axis = lambda i: 1.0 if i == gamepad.AX_LX else 0.0
    was, one_was = rig.two.reg["shape.1.orientation.y"].base, rig.one.reg["shape.1.orientation.y"].base
    rig.frame(5)
    assert rig.two.reg["shape.1.orientation.y"].base != was
    assert rig.one.reg["shape.1.orientation.y"].base == one_was


@pytest.mark.parametrize(
    "scenario",
    [_the_pad_with_the_steering_job_is_the_first_on_its_deck,
     _the_only_pad_given_to_player_2_steers_and_it_is_said,
     _the_steering_second_pad_reads_its_own_lanes],
    ids=lambda f: f.__name__.strip("_"))
def test_the_steering_job_goes_to_the_first_pad_on_each_deck(rig, monkeypatch, scenario):
    scenario(rig, monkeypatch)
