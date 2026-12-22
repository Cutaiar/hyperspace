"""A player move or give is one step on the meta undo stack: taken back from the
player board, refused in words while its controller is unplugged, and a
controller goes back to the side it was on."""

# ruff: noqa: F811


import pytest
from support.players_store import players_held

from hyperspace import devices, undo
from hyperspace.players import THERE, UNLISTED, UNPLUGGED, Duty

from ._6 import (
    PX,
    PY,
    away,
    by_hand,
    here_meta,
    pad_role,
    pans,
    reopening_rig,
    rig,  # noqa: F401
    shift_z,
    tune,
    two_patches,
    z,
)


def _call(scenario, rig, tmp_path, monkeypatch):
    scenario(rig=rig, tmp_path=tmp_path, monkeypatch=monkeypatch)


# ---------------------------------------------------------------- a move is a step

def _a_duty_move_is_one_step(rig, tmp_path, **_):
    meta, path = rig.meta, tmp_path
    meta.players.machine = path
    steps = len(meta.undo.stack)
    by_hand(rig, meta.move_player, 2, Duty.OFF_AIR)
    assert [s.label for s in meta.undo.stack[steps:]] == ["player 2 to off air"]
    assert players_held(path)["duties"] == {"2": "off_air"}
    assert meta.pointer("p2").deck is rig.two
    z(rig)
    assert meta.players.get(2).duty == Duty.ON_AIR and meta.pointer("p2").deck is rig.one
    assert players_held(path)["duties"] == {}, "the saved file follows the undo"
    assert meta.undo.status == "undid player 2 to off air"
    rig.tick()
    shift_z(rig)
    assert meta.players.get(2).duty == Duty.OFF_AIR and meta.pointer("p2").deck is rig.two
    assert players_held(path)["duties"] == {"2": "off_air"}


def _moving_nobody_makes_no_step(rig, **_):
    """The default holder too, whose file would otherwise change."""
    steps = len(rig.meta.undo.stack)
    rig.meta.move_player(2, Duty.ON_AIR)
    rig.meta.register("p2", 2)
    rig.tick()
    assert len(rig.meta.undo.stack) == steps and "p2" not in rig.meta.players.held


def _two_moves_are_taken_back_in_turn(rig, **_):
    meta = rig.meta
    by_hand(rig, meta.move_player, 2, Duty.OFF_AIR)
    by_hand(rig, meta.register, "hands", 2)
    assert [s.label for s in meta.undo.stack[-2:]] == ["player 2 to off air", "hands to player 2"]
    assert meta.pointer("hands").deck is rig.two
    z(rig)
    assert meta.players.player_of("hands").number == 1 and meta.players.get(2).duty == Duty.OFF_AIR
    assert meta.pointer("hands").deck is rig.one
    rig.tick()
    z(rig)
    assert meta.players.get(2).duty == Duty.ON_AIR


@pytest.mark.parametrize(
    "scenario",
    [_a_duty_move_is_one_step, _moving_nobody_makes_no_step, _two_moves_are_taken_back_in_turn],
    ids=lambda f: f.__name__.strip("_"))
def test_a_duty_move_is_one_undo_step_and_the_file_follows(rig, tmp_path, monkeypatch, scenario):
    here_meta(rig)
    _call(scenario, rig, tmp_path, monkeypatch)


def test_after_an_undo_a_players_rows_act_only_on_the_deck_it_is_back_on(rig):
    """A hardware row's result follows: the pad's rows land where the undo put it."""
    here_meta(rig)
    meta, one, two = rig.meta, rig.one, rig.two
    two_patches(rig)
    rest_one, rest_two = pans(one), pans(two)
    by_hand(rig, meta.move_player, 2, Duty.OFF_AIR)
    rig.pad1.x, rig.pad2.x = 0.5, 0.0
    rig.frame()
    assert two.reg[PX].value < rest_two[0] and one.reg[PY].value == rest_one[1]
    z(rig)
    rig.frame()
    assert one.reg[PY].value != rest_one[1], "player 2's row on deck 1 is live again"
    assert two.reg[PX].value == rest_two[0], "player 2's row on deck 2 has gone quiet"
    assert one.reg[PX].value == rest_one[0], "player 1, who was not moved, is as it was"


# ---------------------------------------------------------------- a duty and a give go back as they were

def _a_duty_goes_back_after_the_crossfader_moved(rig, **_):
    """What is saved is the duty; on air may be the other deck by now."""
    meta, one, two = rig.meta, rig.one, rig.two
    by_hand(rig, meta.move_player, 2, Duty.OFF_AIR)
    meta.on_air_pointer.deck = two
    meta.place_players()
    assert meta.pointer("p2").deck is one
    z(rig)
    assert meta.players.get(2).duty == Duty.ON_AIR and meta.pointer("p2").deck is two


def _a_duty_goes_back_with_what_the_player_holds_unplugged(rig, **_):
    """A duty moves no controller's holder: there is nothing to bring back."""
    meta = rig.meta
    by_hand(rig, meta.register, "hands", 2)
    by_hand(rig, meta.move_player, 2, Duty.OFF_AIR)
    away(rig, hands=UNPLUGGED)
    z(rig)
    assert meta.players.get(2).duty == Duty.ON_AIR


@pytest.mark.parametrize(
    "scenario",
    [_a_duty_goes_back_after_the_crossfader_moved,
     _a_duty_goes_back_with_what_the_player_holds_unplugged],
    ids=lambda f: f.__name__.strip("_"))
def test_a_duty_goes_back_as_a_duty(rig, tmp_path, monkeypatch, scenario):
    here_meta(rig)
    _call(scenario, rig, tmp_path, monkeypatch)


def test_a_given_controller_goes_back_and_is_listed_again_on_the_next_tick(rig, monkeypatch):
    """A pad's rows name its player: the undo changes its address, as giving did, and not
    inside the press that fired it (a row may be the cmd-Z, in the pad's own `act`)."""
    monkeypatch.setattr(devices.PadDevice, "open", lambda self: None)
    here_meta(rig)
    meta, pads = rig.meta, [pad_role("pad"), pad_role("second")]
    ctx = devices.Context(reg=rig.one.reg, table=rig.one.table, players=meta.players)
    devs = devices.DeviceRegistry(pads, ctx)
    meta.players.tell(("pad", "second"), ("pad",))
    meta.on_players.append(lambda: devs.apply(devs.entries))
    assert devs.get("second").qualifier == "second"
    by_hand(rig, meta.register, "second", 2)
    assert devs.get("second").qualifier == "p2"
    was = devs.get("second")
    z(rig)
    assert meta.players.player_of("second").number == 1
    assert devs.get("second") is was, "not closed inside the press"
    assert meta.relist
    rig.tick(1)
    assert devs.get("second").qualifier == "second" and not meta.relist


# ---------------------------------------------------------------- an unplugged controller is not brought back

def _a_controller_unplugged_since_is_not_brought_back(rig, tmp_path, **_):
    """Refused in words, and no history moves: back in, the same press takes it back."""
    meta, path = rig.meta, tmp_path
    meta.players.machine = path
    where = away(rig)
    by_hand(rig, meta.register, "hands", 2)
    saved, steps = repr(players_held(path)), list(meta.undo.stack)
    where["hands"] = UNPLUGGED
    z(rig)
    assert meta.players.player_of("hands").number == 2 and repr(players_held(path)) == saved
    assert meta.undo.stack == steps and not meta.undo.redos
    assert meta.undo.status == ("not undone: hands unplugged since that move. Plug it back in "
                                "and try again")
    assert not meta.relist
    where.clear()
    rig.tick()
    z(rig)
    assert meta.players.player_of("hands").number == 1
    rig.tick()
    where["hands"] = UNPLUGGED
    shift_z(rig)
    assert meta.players.player_of("hands").number == 1
    assert meta.undo.status.startswith("not redone: hands unplugged")


def _the_question_belongs_to_each_step_given_there_then_given_gone(rig, **_):
    """Given while there, then again while lost. The second goes back as
    it came; the first was there then and isn't now, so it refuses."""
    meta = rig.meta
    where = away(rig)
    by_hand(rig, meta.register, "hands", 2)
    where["hands"] = UNPLUGGED
    by_hand(rig, meta.register, "hands", 3)
    z(rig)
    assert meta.players.player_of("hands").number == 2
    rig.tick()
    z(rig)
    assert meta.players.player_of("hands").number == 2, "not under another name, lost"
    assert meta.undo.status.startswith("not undone: hands unplugged")


def _the_question_belongs_to_each_step_given_gone_then_given_there(rig, **_):
    """The reverse: the second was there then and refuses; plugged back and taken back,
    the first goes as it came, wherever the controller is by then."""
    meta = rig.meta
    where = away(rig, hands=UNPLUGGED)
    by_hand(rig, meta.register, "hands", 2)
    where.clear()
    by_hand(rig, meta.register, "hands", 3)
    where["hands"] = UNPLUGGED
    z(rig)
    assert meta.players.player_of("hands").number == 3
    where.clear()
    rig.tick()
    z(rig)
    assert meta.players.player_of("hands").number == 2
    rig.tick()
    where["hands"] = UNPLUGGED
    z(rig)
    assert meta.players.player_of("hands").number == 1


def _a_controller_off_the_list_passes_and_nothing_waits_behind_it(rig, **_):
    """No plugging it back in, so no words to that end: its holder goes back, which
    opens nothing for a role no entry lists, and the step before it is reachable."""
    meta = rig.meta
    where = away(rig)
    told = []
    meta.on_players.append(lambda: told.append(1))
    by_hand(rig, meta.move_player, 3, Duty.OFF_AIR)
    by_hand(rig, meta.register, "hands", 2)
    where["hands"] = UNLISTED
    told.clear()
    z(rig)
    assert meta.players.player_of("hands").number == 1
    assert meta.undo.status == "undid hands to player 2"
    rig.tick()
    z(rig)
    assert meta.players.get(3).duty == Duty.ON_AIR and meta.undo.status == "undid player 3 to off air"


@pytest.mark.parametrize(
    "scenario",
    [_a_controller_unplugged_since_is_not_brought_back,
     _the_question_belongs_to_each_step_given_there_then_given_gone,
     _the_question_belongs_to_each_step_given_gone_then_given_there,
     _a_controller_off_the_list_passes_and_nothing_waits_behind_it],
    ids=lambda f: f.__name__.strip("_"))
def test_the_undo_of_a_give_is_refused_while_the_controller_is_unplugged(
        rig, tmp_path, monkeypatch, scenario):
    here_meta(rig)
    _call(scenario, rig, tmp_path, monkeypatch)


# ---------------------------------------------------------------- a reopened controller's grace

def _a_controller_just_reopened_is_no_unplugged_one(rig, monkeypatch, **_):
    """Giving a pad reopens it, and it reads as lost until polled. cmd-Z at
    once does what the board promised, and redo after an undo's relist too."""
    clock = [0.0]
    meta, devs = rig.meta, reopening_rig(rig, monkeypatch, clock)
    by_hand(rig, meta.register, "second", 2)
    assert devs.get("second").status == "lost", "a real reopen: not polled yet"
    assert devs.presence("second") == THERE
    z(rig)
    assert meta.players.player_of("second").number == 1, meta.undo.status
    rig.tick()
    assert devs.get("second").status == "lost" and devs.presence("second") == THERE
    shift_z(rig)
    assert meta.players.player_of("second").number == 2, meta.undo.status


def _a_controller_reopened_and_never_found_is_unplugged(rig, monkeypatch, **_):
    clock = [0.0]
    meta, devs = rig.meta, reopening_rig(rig, monkeypatch, clock)
    by_hand(rig, meta.register, "second", 2)
    clock[0] += devices.REOPEN_S + 0.1
    assert devs.presence("second") == UNPLUGGED
    z(rig)
    assert meta.players.player_of("second").number == 2
    assert meta.undo.status.startswith("not undone: second unplugged")


def _a_controller_lost_before_the_reopen_gets_no_grace(rig, monkeypatch, **_):
    clock = [0.0]
    meta, devs = rig.meta, reopening_rig(rig, monkeypatch, clock)
    devs.get("second").io.on = False
    meta.register("second", 2)
    rig.tick(1)
    assert devs.presence("second") == UNPLUGGED


def _found_again_a_reopened_controller_owes_nothing(rig, monkeypatch, **_):
    clock = [0.0]
    meta, devs = rig.meta, reopening_rig(rig, monkeypatch, clock)
    meta.register("second", 2)
    devs.get("second").io.on = True
    assert devs.presence("second") == THERE
    devs.get("second").io.on = False             # pulled out straight after: no grace left
    assert devs.presence("second") == UNPLUGGED


def _the_registry_says_where_a_controller_is(**_):
    class Said(devices.Base):
        def __init__(self, role, status):
            super().__init__(role)
            self.said, self.io = status, object()

        @property
        def status(self):
            return self.said

    devs = devices.DeviceRegistry(devices=[Said("a", "connected"), Said("b", "lost"),
                                           Said("c", "off")])
    assert [devs.presence(r) for r in ("a", "b", "c", "never listed")] == [
        THERE, UNPLUGGED, THERE, UNLISTED]


@pytest.mark.parametrize(
    "scenario",
    [_a_controller_just_reopened_is_no_unplugged_one,
     _a_controller_reopened_and_never_found_is_unplugged,
     _a_controller_lost_before_the_reopen_gets_no_grace,
     _found_again_a_reopened_controller_owes_nothing,
     _the_registry_says_where_a_controller_is],
    ids=lambda f: f.__name__.strip("_"))
def test_a_reopened_controller_counts_as_there_until_its_grace_runs_out(
        rig, tmp_path, monkeypatch, scenario):
    here_meta(rig)
    _call(scenario, rig, tmp_path, monkeypatch)


# ---------------------------------------------------------------- a section takes back only its own

def _a_setting_is_not_taken_back_from_the_player_screen(rig, **_):
    p = rig.one.reg["hands.smooth"]
    tune(rig)
    tuned, steps = p.base, list(rig.meta.undo.stack)
    z(rig)
    assert p.base == tuned and rig.meta.undo.stack == steps
    assert rig.meta.undo.status == ("nothing to undo on the player screen: the meta controller's "
                                    "last change is not a player's move. Press over that setting")
    undo.where(lambda: True)          # over the HANDS section: its own
    z(rig)
    assert p.base != tuned


def _a_move_is_not_taken_back_from_another_section_and_opens_no_device(rig, **_):
    meta = rig.meta
    told = []
    meta.on_players.append(lambda: told.append(1))
    by_hand(rig, meta.register, "hands", 2)
    told.clear()
    undo.where(lambda: True)          # over the HANDS section
    z(rig)
    rig.tick()
    assert meta.players.player_of("hands").number == 2 and not told, "no device reopened"
    assert meta.undo.status == ("not here: the meta controller's last change is a player's move. "
                                "To undo it, press over the player screen")
    undo.where(lambda: undo.BOARD)
    z(rig)
    assert meta.players.player_of("hands").number == 1


def _one_stack_one_order_each_place_taking_its_own_in_turn(rig, **_):
    meta, p = rig.meta, rig.one.reg["hands.smooth"]
    was = p.base
    tune(rig)
    by_hand(rig, meta.move_player, 2, Duty.OFF_AIR)
    undo.where(lambda: True)
    z(rig)
    assert p.base != was and meta.players.get(2).duty == Duty.OFF_AIR, "the move is on top"
    undo.where(lambda: undo.BOARD)
    z(rig)
    assert meta.players.get(2).duty == Duty.ON_AIR
    rig.tick()
    undo.where(lambda: True)
    z(rig)
    assert p.base == was
    shift_z(rig)
    assert p.base != was, "redo: this place's own, and on top of the redos"
    rig.tick()
    shift_z(rig)
    assert meta.players.get(2).duty == Duty.ON_AIR, "the move's redo waits for the board"
    undo.where(lambda: undo.BOARD)
    shift_z(rig)
    assert meta.players.get(2).duty == Duty.OFF_AIR


def _a_decks_cmd_z_does_not_reach_a_move(rig, **_):
    """Pressing it never crosses over."""
    meta, one = rig.meta, rig.one
    undo.where(lambda: False)
    by_hand(rig, meta.move_player, 2, Duty.OFF_AIR)
    z(rig)
    assert meta.players.get(2).duty == Duty.OFF_AIR
    assert undo.here() is one.undo


@pytest.mark.parametrize(
    "scenario",
    [_a_setting_is_not_taken_back_from_the_player_screen,
     _a_move_is_not_taken_back_from_another_section_and_opens_no_device,
     _one_stack_one_order_each_place_taking_its_own_in_turn,
     _a_decks_cmd_z_does_not_reach_a_move],
    ids=lambda f: f.__name__.strip("_"))
def test_a_move_is_taken_back_only_from_the_player_board(rig, tmp_path, monkeypatch, scenario):
    here_meta(rig)
    _call(scenario, rig, tmp_path, monkeypatch)


# ---------------------------------------------------------------- a moved controller goes back to its side

def _a_moved_controller_mapped_off_air_never_lands_on_the_rooms_deck(rig, **_):
    """The harm: player 1 on air, its pad mapped off air. Moving the player off air and
    undoing is "nothing changes", and the pad must stay off the room's deck."""
    meta, one, two = rig.meta, rig.one, rig.two
    meta.point("pad", two)
    assert meta.on_air is one
    by_hand(rig, meta.move_player, 1, Duty.OFF_AIR)
    z(rig)
    assert meta.players.get(1).duty == Duty.ON_AIR
    assert meta.pointer("pad").deck is two, "where it was before the move"
    assert meta.pointer("hands").deck is one, "with no mapping: its player's duty's deck"


def _a_moved_controller_goes_back_to_its_side_after_the_fader_crossed(rig, **_):
    """A side, not a deck: off air is deck 1 by now, and the room's deck is deck 2."""
    meta, one, two = rig.meta, rig.one, rig.two
    meta.point("pad", two)
    by_hand(rig, meta.move_player, 1, Duty.OFF_AIR)
    meta.on_air_pointer.deck = two
    meta.place_players()
    z(rig)
    assert meta.pointer("pad").deck is one, "off air, as it was: not the room's"


def _a_given_controller_goes_back_to_its_side_and_reseat_leaves_it(rig, **_):
    meta, two = rig.meta, rig.two
    meta.point("hands", two)
    by_hand(rig, meta.register, "hands", 2)
    z(rig)
    assert meta.players.player_of("hands").number == 1 and meta.pointer("hands").deck is two
    meta.reseat()
    assert meta.pointer("hands").deck is two


def _redo_puts_a_controller_back_on_the_side_the_undo_found_it(rig, **_):
    meta, one, two = rig.meta, rig.one, rig.two
    meta.point("pad", two)
    by_hand(rig, meta.move_player, 1, Duty.OFF_AIR)
    meta.point("pad", one)            # mapped back to on air while the player is off air
    z(rig)
    assert meta.pointer("pad").deck is two
    rig.tick()
    shift_z(rig)
    assert meta.pointer("pad").deck is one


@pytest.mark.parametrize(
    "scenario",
    [_a_moved_controller_mapped_off_air_never_lands_on_the_rooms_deck,
     _a_moved_controller_goes_back_to_its_side_after_the_fader_crossed,
     _a_given_controller_goes_back_to_its_side_and_reseat_leaves_it,
     _redo_puts_a_controller_back_on_the_side_the_undo_found_it],
    ids=lambda f: f.__name__.strip("_"))
def test_an_undone_move_puts_a_controller_back_on_its_side(rig, tmp_path, monkeypatch, scenario):
    here_meta(rig)
    _call(scenario, rig, tmp_path, monkeypatch)


def test_an_undo_whose_file_write_fails_still_restores_and_says_so(rig, tmp_path):
    here_meta(rig)
    meta = rig.meta
    by_hand(rig, meta.move_player, 2, Duty.OFF_AIR)
    meta.players.machine = tmp_path / "no" / "such"
    z(rig)
    assert meta.players.get(2).duty == Duty.ON_AIR, "it stands for this run"
    assert "not remembered after this run" in meta.undo.status
