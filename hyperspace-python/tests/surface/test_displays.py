"""The displays' rows through the control API: the panel reads what each
connected display shows and the windows open on it, chooses a display's
target, ticks its fullscreen and flips on the row and the open window at
once, and takes what the other Mac chose; each verb is a batch of its own,
in the panel's role alone, refused in words with nothing changed."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from hyperspace import surface
from hyperspace.displays import CONTROL, DisplayList, Running, read_row, row
from hyperspace.outputs import Also, Slot
from hyperspace.overlay import register_switches
from hyperspace.params import Registry
from hyperspace.placement import Screen
from hyperspace.surface import Batch, Command

LAPTOP = Screen("Built-in", 0, 38, 1728, 1041, (0, 0))
TV = Screen("TV", 1728, 0, 1920, 1080, (1728, 0))
PROJECTOR = Screen("Projector", 3648, 0, 1920, 1080, (3648, 0))


@pytest.fixture()
def rig(tmp_path):
    """Three displays: the control window on the laptop, output 1 on the TV and
    the projector, its first window on the TV."""
    store = DisplayList(tmp_path, None, seed={
        "Built-in": row(CONTROL), "TV": row("output.1", flip_x=True), "Projector": row("output.1")})
    store.sync()
    one, two = Slot(1, "Stage"), Slot(2, "Floor")
    one.win, one.display = "w1", "TV"
    one.switches.flip_x = True
    also = Also("Projector", win="w2", output=SimpleNamespace(fullscreen=False))
    one.also = [also]
    reg = Registry()
    register_switches(reg, [one, two])
    run = Running(store, lambda: [LAPTOP, TV, PROJECTOR], [one, two],
                  {"Built-in": CONTROL, "TV": "output.1", "Projector": "output.1"})
    api = surface.Surface(deck=SimpleNamespace(reg=reg, displays=run, learn=None))
    yield SimpleNamespace(api=api, run=run, store=store, one=one, also=also, reg=reg,
                          panel=api.hello("panel", role=surface.PANEL))
    store.close()


def _land(r, *commands, by=None, dry=False):
    by = by or r.panel
    return r.api.land(Batch(by.id, tuple(commands), "displays", dry=dry), by)


def _row(r, tag):
    return read_row(r.store.current.get(tag))


def test_the_read_is_each_connected_display_across_the_desk_and_what_it_may_choose(rig):
    got = rig.api.displays(rig.panel)
    assert [d["tag"] for d in got["connected"]] == ["Built-in", "TV", "Projector"]
    laptop, tv, pr = got["connected"]
    assert (laptop["target"], laptop["output"], laptop["flip_x"]) == (CONTROL, False, False)
    assert (tv["target"], tv["output"], tv["flip_x"], tv["flip_y"]) == ("output.1", True, True, False)
    assert pr["output"] and not pr["flip_x"]
    assert got["choices"] == [["", "nothing"], [CONTROL, "control window"],
                              ["output.1", "output 1 (Stage)"], ["output.2", "output 2 (Floor)"]]
    assert got["renders"] and got["notes"] == [] and got["others"] == [] and not got["surfaces"]


def test_a_tick_reads_the_open_window_as_the_desk_moved_it(rig):
    rig.reg["output.1.flip_y"].set(True)
    rig.also.output.fullscreen = True
    tv, pr = rig.api.displays(rig.panel)["connected"][1:]
    assert tv["flip_y"] is True and pr["fullscreen"] is True
    assert _row(rig, "TV")["flip_y"] is False, "the row is as it was chosen"


def test_a_target_is_chosen_and_the_control_window_goes_to_one(rig):
    assert _land(rig, Command("display_target", "TV", {"target": CONTROL})).ok
    assert _row(rig, "TV")["target"] == CONTROL and _row(rig, "Built-in")["target"] == ""
    assert rig.store.chosen
    assert _land(rig, Command("display_target", "TV", {"target": ""})).ok
    assert _row(rig, "TV")["target"] == ""


def test_a_tick_goes_to_the_row_and_the_window_open_there(rig):
    assert _land(rig, Command("display_tick", "TV", {"tick": "flip_y", "on": True})).ok
    assert _row(rig, "TV")["flip_y"] is True
    assert rig.reg["output.1.flip_y"].value is True and rig.one.switches.flip_y is True
    assert _land(rig, Command("display_tick", "Projector", {"tick": "fullscreen", "on": True})).ok
    assert rig.also.output.fullscreen is True and _row(rig, "Projector")["fullscreen"] is True
    assert _land(rig, Command("display_tick", "Projector", {"tick": "flip_x", "on": True})).ok
    assert rig.also.flip_x is True and rig.one.switches.flip_x is True


def test_a_window_opened_for_another_target_is_left_alone(rig):
    rig.store.set("TV", target="output.2")
    assert _land(rig, Command("display_tick", "TV", {"tick": "flip_y", "on": True})).ok
    assert _row(rig, "TV")["flip_y"] is True
    assert rig.one.switches.flip_y is False, "what's open is output 1's until the window changes"


@pytest.mark.parametrize("cmd, code", [
    (Command("display_target", "Dell", {"target": ""}), "no-node"),
    (Command("display_target", "TV", {"target": "output.9"}), "bad-value"),
    (Command("display_tick", "Built-in", {"tick": "flip_x", "on": True}), "refused"),
    (Command("display_tick", "TV", {"tick": "floats_control", "on": True}), "bad-value"),
    (Command("display_tick", "TV", {"tick": "flip_x", "on": 1}), "bad-value"),
    (Command("display_take"), "refused"),
])
def test_what_cannot_be_is_refused_in_words_and_changes_nothing(rig, cmd, code):
    before = dict(rig.store.current)
    reply = _land(rig, cmd)
    assert not reply.ok and reply.refusal.code == code and reply.refusal.words
    assert rig.store.current == before


def test_a_dry_verb_changes_nothing(rig):
    reply = _land(rig, Command("display_target", "TV", {"target": "output.2"}), dry=True)
    assert reply.ok and _row(rig, "TV")["target"] == "output.1"


def test_what_the_other_mac_chose_is_taken_by_the_panel(rig):
    taken = []
    rig.run.plug = SimpleNamespace(lines=lambda: ["TV has gone"], others_chose=lambda: [("TV", "output.2")],
                                   take_others=lambda: taken.append(1))
    got = rig.api.displays(rig.panel)
    assert got["lines"] == ["TV has gone"] and got["others"] == [["TV", "output.2"]]
    assert _land(rig, Command("display_take")).ok and taken == [1]
    reply = _land(rig, Command("display_take", "TV"))
    assert reply.refusal.code == "bad-value" and taken == [1], "it takes them all, or none"


def test_a_display_verb_is_a_batch_of_its_own(rig):
    reply = _land(rig, Command("display_target", "TV", {"target": ""}),
                  Command("display_tick", "TV", {"tick": "flip_y", "on": True}))
    assert reply.refusal.code == "bad-command" and _row(rig, "TV")["target"] == "output.1"


def test_a_performer_neither_reads_nor_edits_the_rows(rig):
    other = rig.api.hello("telephone", role=surface.PERFORMER)
    assert rig.api.displays(other).code == "role"
    reply = _land(rig, Command("display_target", "TV", {"target": ""}), by=other)
    assert reply.refusal.code == "role" and _row(rig, "TV")["target"] == "output.1"


def test_with_no_rows_the_read_is_none_and_a_verb_is_refused(rig):
    rig.api.deck.displays = None
    assert rig.api.displays(rig.panel) is None
    assert _land(rig, Command("display_take")).refusal.code == "refused"


def test_the_protocol_reads_a_display_verb_and_refuses_one_missing_its_arguments():
    got = Command.from_json({"verb": "display_tick", "id": "TV", "tick": "flip_x", "on": True})
    assert got == Command("display_tick", "TV", {"tick": "flip_x", "on": True})
    assert Command.from_json({"verb": "display_tick", "id": "TV", "tick": "flip_x"}).code == "bad-command"
    assert Command.from_json({"verb": "display_take"}) == Command("display_take")
    assert Command.from_json({"verb": "display_target", "id": "TV"}).code == "bad-command"
