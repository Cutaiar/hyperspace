"""The players' reads and verbs: who holds what read as data, a move landed
through the meta controller as one undo step of its own, and every verb
refused in words, writing nothing, outside the panel's role or the engine's
reach."""

# ruff: noqa: F811

from types import SimpleNamespace

from routing._6 import here_meta, rig, z  # noqa: F401

from hyperspace import undo
from hyperspace.params import Registry
from hyperspace.players import Duty
from hyperspace.surface import PANEL, PERFORMER, Batch, Command, Surface


def _api(rig):
    """A surface over the rig's meta controller and device list, and the panel's session;
    the players told what is listed, as the device registry tells them."""
    rig.meta.players.tell(("pad", "p2", "hands"), ("pad",))
    api = Surface(meta=rig.meta)
    api.devices = rig.devs
    return api, api.hello("panel", role=PANEL)


def _land(api, me, *commands, dry=False):
    try:
        return api.land(Batch(me.id, tuple(commands), "board", dry=dry), me)
    finally:
        undo.by_hand(False)


def test_the_players_read_says_who_holds_what_and_where(rig):
    api, me = _api(rig)
    rig.meta.move_player(2, Duty.OFF_AIR)
    got = api.players(me)
    by = {p["number"]: p for p in got["players"]}
    assert by[1]["holds"] == ["pad", "hands"] and by[1]["duty"] == "on_air" and by[1]["deck"] == 1
    assert by[2]["holds"] == ["p2"] and by[2]["duty"] == "off_air" and by[2]["deck"] == 2
    assert by[1]["active"] and by[2]["active"] and not by[3]["active"]
    assert got["decks"] == {"on_air": 1, "off_air": 2}
    assert got["devices"]["hands"]["kind"] == "hands"
    assert got["devices"]["p2"]["pad"] and got["devices"]["p2"]["qualifier"] == "p2"
    assert got["list"] is None, "a registry with no shared list"
    assert got["error"] == ""


def test_a_language_client_reads_no_players_and_sends_no_move(rig):
    api, _ = _api(rig)
    them = api.hello("telephone", role=PERFORMER)
    assert api.players(them).code == "role" and api.loose(them).code == "role"
    got = api.land(Batch(them.id, (Command("move_player", "2", {"duty": "off_air"}),)), them)
    assert not got.ok and got.refusal.code == "role"
    assert rig.meta.players.get(2).duty == Duty.ON_AIR


def test_a_move_lands_through_the_meta_controller_as_one_step_of_its_own(rig):
    here_meta(rig)
    api, me = _api(rig)
    steps = len(rig.meta.undo.stack)
    moved = _land(api, me, Command("move_player", "2", {"duty": "off_air"}))
    gave = _land(api, me, Command("register", "2", {"role": "hands"}))
    assert moved.ok and gave.ok
    assert moved.results[0] | {"takes_back": None} == {
        "verb": "move_player", "id": "2", "duty": "off_air", "roles": ["p2"], "left": 1,
        "reached": 2, "error": "", "takes_back": None}
    assert gave.results[0]["deck"] == 2 and gave.results[0]["role"] == "hands"
    assert [s.label for s in rig.meta.undo.stack[steps:]] == \
        ["player 2 to off air", "hands to player 2"], "the meta controller's own steps, one each"
    assert rig.meta.pointer("hands").deck is rig.two
    rig.tick()
    z(rig)
    assert rig.meta.players.player_of("hands").number == 1, "⌘Z takes back the last move alone"
    assert rig.meta.players.get(2).duty == Duty.OFF_AIR


def test_a_player_verb_is_refused_in_words_and_writes_nothing(rig):
    api, me = _api(rig)
    for cmd, code in ((Command("move_player", "7", {"duty": "off_air"}), "bad-value"),
                      (Command("move_player", "2", {"duty": "sideways"}), "bad-value"),
                      (Command("adopt", "2", {"entry": {"kind": "midi"}}), "no-devices"),
                      (Command("register", "2", {"role": "apc40-typo"}), "no-devices"),
                      (Command("here", "pad", {"on": False}), "no-devices")):
        got = _land(api, me, cmd)
        assert not got.ok and got.refusal.code == code and got.refusal.words, cmd
    dry = _land(api, me, Command("move_player", "2", {"duty": "off_air"}), dry=True)
    assert dry.ok and rig.meta.players.get(2).duty == Duty.ON_AIR, "dry: checked, nothing moved"
    alone = _land(api, me, Command("move_player", "2", {"duty": "off_air"}),
                  Command("move_player", "3", {"duty": "off_air"}))
    assert not alone.ok and alone.refusal.code == "bad-command", "a batch of its own"
    assert "apc40-typo" not in rig.meta.players.held


def test_a_move_that_moves_nobody_closes_no_step_and_promises_nothing(rig):
    here_meta(rig)
    api, me = _api(rig)
    steps = len(rig.meta.undo.stack)
    got = _land(api, me, Command("move_player", "2", {"duty": "on_air"}))
    again = _land(api, me, Command("register", "1", {"role": "hands"}))
    assert got.ok and not got.results[0]["takes_back"] and not again.results[0]["takes_back"]
    rig.tick()
    assert len(rig.meta.undo.stack) == steps


def test_an_engine_with_no_meta_controller_has_no_players():
    api = Surface(deck=SimpleNamespace(reg=Registry()))
    me = api.hello("panel", role=PANEL)
    assert api.players(me) is None
    assert api.loose(me) == {"items": [], "midi_why": None}
    got = _land(api, me, Command("register", "2", {"role": "pad"}))
    assert not got.ok and got.refusal.code == "no-players"
