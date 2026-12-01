"""Cmd-Z goes to the stack of what is under the mouse: over the players board the meta controller's,
elsewhere the panel's deck, and with no stack installed it says nothing where a stack refuses."""

from __future__ import annotations

import json
from types import SimpleNamespace

from hyperspace import ui_players, undo
from hyperspace.players import FILE, Duty
from panel._4 import corner, drop, head, over, players_rig, real_stack, said


def test_cmd_z_over_the_players_board_is_the_meta_stack(tmp_path, monkeypatch):
    with players_rig(tmp_path / "small", monkeypatch) as r:
        d, meta = r.d, r.meta
        stack = real_stack(r, monkeypatch)
        over(d)
        assert ui_players.over(r.panel) and r.panel.in_meta_section() == undo.BOARD
        assert undo.here() is stack
        undo.undo()
        assert stack.status == ("nothing to undo here yet: make a change on the meta "
                                "controller first")      # coming to it takes nothing back
        drop(d, head(d, "players.p2"), lambda: corner(d, "players.lane.off_air"))
        assert meta.players.get(2).duty == Duty.OFF_AIR
        assert not stack.latched or stack._will_open()
        assert said(r) == ("Player 2 off air: p2 now on deck 2; rows on deck 1 go quiet. "
                           "Stays until moved. ⌘Z takes it back.")
        r.tick()
        assert [s.label for s in stack.stack] == ["player 2 to off air"]
        over(d)
        undo.undo()
        r.tick()
        assert meta.players.get(2).duty == Duty.ON_AIR
        assert meta.pointer("p2").deck is meta.on_air
        assert json.loads((tmp_path / "small" / FILE).read_text())["duties"] == {}
        state = ui_players._state(r.panel)
        assert said(r) == "undid player 2 to off air", "the line under the lanes follows"
        assert not state["said_warn"]
        undo.redo()
        r.tick()
        assert meta.players.get(2).duty == Duty.OFF_AIR and said(r) == "redid player 2 to off air"

    with players_rig(tmp_path / "large", monkeypatch) as r:
        d, meta = r.d, r.meta
        stack = real_stack(r, monkeypatch)
        told = []
        meta.on_players.append(lambda: told.append(1))
        ui_players._state(r.panel)["large"] = True
        d.run(d.wait(3))
        drop(d, "players.big.ctl.leap", lambda: head(d, "players.big.p2"))
        assert meta.players.player_of("leap").number == 2 and told == [1]
        assert said(r) == "leap to player 2, on deck 1. ⌘Z takes it back."
        r.tick()
        over(d, "players.big.lane.on_air")
        assert undo.here() is stack
        undo.undo()
        assert meta.players.player_of("leap").number == 1 and told == [1], \
            "the list waits for the tick"
        r.tick()
        assert told == [1, 1] and said(r) == "undid leap to player 2"


def test_off_the_board_cmd_z_is_the_decks_stack(tmp_path, monkeypatch):
    with players_rig(tmp_path, monkeypatch) as r:
        d = r.d
        stack = real_stack(r, monkeypatch)
        over(d)
        assert undo.here() is stack
        d.run(d.park(), d.wait(2))
        assert not ui_players.over(r.panel) and undo.here() is undo._installed

    # no stack installed: it says nothing where no stack answers, and where a stack refuses
    said_to = []
    monkeypatch.setattr(undo, "_meta", SimpleNamespace(_say=said_to.append))
    monkeypatch.setattr(undo, "_installed", None)
    monkeypatch.setattr(undo, "_where", lambda: False)
    assert undo.here() is None
    undo.undo()
    undo.redo()
    assert said_to == []
    monkeypatch.setattr(undo, "_where", lambda: None)
    assert undo.here() is None
    undo.undo()
    assert said_to == [undo.NOTHING_HERE]

