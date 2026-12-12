"""The library's verbs and read: a client saves, steps, resets and loads a
group's patches through `Library`'s own calls, a load is the library's one
undo step, a loadable patch loads off air unless the command says air, and
every refusal is in the engine's words with nothing written."""

from __future__ import annotations

import pytest
from support.undo import DT, SETTLE, boot

from hyperspace import surface, undo
from hyperspace.library import LOADABLE
from hyperspace.surface import Batch, ClientsDevice, Command
from hyperspace.surface.refusal import BAD_COMMAND, BAD_VALUE, FAILED, NOTHING, REFUSED, ROLE

GROUP = "view"
PID = "shape.1.bright"


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    r.table.set_routes([])
    undo.install(r.undo)
    r.api = surface.Surface(deck=r.deck)
    r.cd = ClientsDevice(r.api)
    r.panel = r.api.hello("panel", role=surface.PANEL)
    _frame(r, SETTLE)
    yield r
    undo.install(None)


def _frame(r, n: int = 1) -> None:
    for _ in range(n):
        r.t += DT
        r.clock.tick(r.t)
        r.cd.poll(DT, r.t)
        r.undo.tick(r.t)
        r.meta_undo.tick(r.t)
        r.reg.apply()


def _send(r, *cmds, c=None, **kw):
    got = []
    who = c or r.panel
    r.cd.send(who, Batch(who.id, tuple(cmds), **kw), got.append)
    _frame(r)
    return got[0]


def _away(r, norm: float) -> None:
    r.reg[PID].set_norm(norm)
    _frame(r, SETTLE)


def test_save_as_then_save_write_the_groups_values_and_make_the_patch_current(rig):
    assert GROUP in rig.lib.groups()
    _away(rig, 0.2)
    got = _send(rig, Command("save_as", GROUP, {"name": "low"}))
    assert got.ok and got.results[0] == {"verb": "save_as", "id": GROUP, "current": "low",
                                         "name": "low"}
    assert rig.lib.current(GROUP) == "low" and "low" in rig.lib.list(GROUP)
    _away(rig, 0.7)
    assert rig.api.library(rig.panel, GROUP)["dirty"]
    assert _send(rig, Command("save", GROUP)).ok
    read = rig.api.library(rig.panel, GROUP)
    assert read["current"] == "low" and not read["dirty"] and not read["unsaved"]
    assert rig.lib.read(GROUP, "low")["values"][PID] == pytest.approx(rig.reg[PID].value)


def test_a_step_loads_the_next_patch_round_from_the_end_as_one_undo_step(rig):
    for name, norm in (("a", 0.1), ("b", 0.9)):
        _away(rig, norm)
        assert _send(rig, Command("save_as", GROUP, {"name": name})).ok
    assert rig.lib.current(GROUP) == "b"
    steps = len(rig.undo.stack)
    got = _send(rig, Command("step", GROUP, {"by": 1}))
    assert got.ok and got.results[0]["current"] == rig.lib.list(GROUP)[0]
    assert len(rig.undo.stack) == steps + 1
    back = _send(rig, Command("step", GROUP, {"by": -1}))
    assert back.ok and rig.lib.current(GROUP) == "b"
    assert rig.reg[PID].norm == pytest.approx(0.9, abs=0.02)


def test_load_and_reset_go_through_the_library(rig):
    _away(rig, 0.3)
    assert _send(rig, Command("save_as", GROUP, {"name": "third"})).ok
    _away(rig, 0.8)
    assert _send(rig, Command("load", GROUP, {"name": "third"})).ok
    assert rig.reg[PID].norm == pytest.approx(0.3, abs=0.02)
    _away(rig, 0.6)
    assert _send(rig, Command("reset", GROUP)).ok
    assert rig.api.library(rig.panel, GROUP)["current"] == rig.lib.current(GROUP)


def test_a_loadable_patch_loads_off_air_unless_the_command_says_air(rig):
    # with no meta controller the one deck is on air
    got = _send(rig, Command("new", LOADABLE, {"at": [10, 20]}))
    assert not got.ok and got.refusal.code == REFUSED and "on air" in got.refusal.words
    steps = len(rig.undo.stack)
    got = _send(rig, Command("new", LOADABLE, {"at": [10, 20], "air": True}))
    assert got.ok and len(rig.undo.stack) == steps + 1
    read = rig.api.library(rig.panel, LOADABLE)
    assert read["unsaved"] and read["new"] and read["deck"] is None
    # an unsaved patch's save would write over a file of its name: save_as names it
    got = _send(rig, Command("save", LOADABLE))
    assert not got.ok and "save_as" in got.refusal.words


@pytest.mark.parametrize(("cmd", "code"), [
    (Command("step", GROUP, {"by": 2}), BAD_VALUE),
    (Command("step", GROUP, {"by": True}), BAD_VALUE),
    (Command("load", GROUP, {"name": "nothing such"}), NOTHING),
    (Command("load", GROUP, {"name": "x", "air": "yes"}), BAD_VALUE),
    (Command("save_as", GROUP, {"name": "  "}), BAD_VALUE),
    (Command("new", GROUP, {"air": True}), REFUSED),
    (Command("new", LOADABLE, {"at": [1], "air": True}), BAD_VALUE),
    (Command("reset", "no.such.group"), REFUSED),
])
def test_a_library_verb_the_engine_cannot_take_is_refused_in_its_words(rig, cmd, code):
    before = rig.lib.current(GROUP), len(rig.undo.stack)
    got = _send(rig, cmd)
    assert not got.ok and got.refusal.code == code and got.refusal.words
    assert (rig.lib.current(GROUP), len(rig.undo.stack)) == before
    assert _send(rig, cmd, dry=True).refusal.code == code


def test_a_library_verb_is_a_batch_of_its_own_and_the_panels_alone(rig):
    got = _send(rig, Command("set", PID, {"norm": 0.5}), Command("save_as", GROUP, {"name": "x"}))
    assert not got.ok and got.refusal.code == BAD_COMMAND
    t = rig.api.hello("telephone")
    got = _send(rig, Command("save_as", GROUP, {"name": "x"}), c=t)
    assert not got.ok and got.refusal.code == ROLE
    assert "x" not in rig.lib.list(GROUP)


def test_what_the_library_refuses_at_landing_is_on_its_warning_line_and_in_the_reply(rig, monkeypatch):
    from hyperspace.library import LibraryError

    def full(*a, **k):
        raise LibraryError("the disk is full")
    monkeypatch.setattr(type(rig.lib), "save_as", full)
    got = _send(rig, Command("save_as", GROUP, {"name": "x"}))
    assert not got.ok and got.refusal.code == FAILED and "the disk is full" in got.refusal.words
    assert rig.lib.error == "library: the disk is full"


def test_the_read_refuses_a_deck_with_no_library_and_a_group_that_is_no_words(rig):
    assert rig.api.library(rig.panel, "").code == BAD_COMMAND
    bare = surface.Surface(deck=type("D", (), {"reg": rig.reg, "table": rig.table})())
    c = bare.hello("panel", role=surface.PANEL)
    assert bare.library(c, GROUP).code == REFUSED


def test_a_step_lands_while_a_drag_holds_the_decks_step_as_the_strip_always_could(rig):
    for name, norm in (("a", 0.1), ("b", 0.9)):
        _away(rig, norm)
        assert _send(rig, Command("save_as", GROUP, {"name": name})).ok
    other = "shape.1.speed"
    held = _send(rig, Command("set", other, {"norm": 0.4}), gesture="knob", phase="begin")
    assert held.ok and rig.undo.keeping
    got = _send(rig, Command("step", GROUP, {"by": 1}))
    assert got.ok and rig.lib.current(GROUP) == "a"
    assert _send(rig, gesture="knob", phase="end").ok


def test_each_landed_library_verb_is_an_event_with_its_verb_and_group(rig):
    seq = rig.api.watched.seq
    assert _send(rig, Command("save_as", GROUP, {"name": "said"})).ok
    events = [e for e in rig.api.events(seq)["events"] if e["kind"] in ("library", "written")]
    assert events == [{"kind": "library", "by": "panel", "deck": "the deck", "verb": "save_as",
                       "group": GROUP, "seq": events[0]["seq"]}]


@pytest.mark.parametrize("group", ["../view", "view/x", ".hidden", " ", ""])
def test_a_group_a_path_could_take_apart_is_refused_by_the_read_and_the_verbs(rig, group):
    assert rig.api.library(rig.panel, group).code == BAD_COMMAND
    if group:
        got = _send(rig, Command("save_as", group, {"name": "x"}))
        assert not got.ok and got.refusal.code == BAD_COMMAND


def test_the_loadable_patches_read_says_the_desk_rows_the_last_load_dropped(rig):
    loaded = rig.deck.loaded_patch
    assert rig.api.library(rig.panel, LOADABLE, dirty=False)["desk_notes"] == []
    loaded.desk_notes = ["cc:0:14 → shape.1.bright: an invariant control"]
    got = rig.api.library(rig.panel, LOADABLE, dirty=False)
    assert got["desk_notes"] == ["cc:0:14 → shape.1.bright: an invariant control"]
    assert rig.api.library(rig.panel, GROUP, dirty=False)["desk_notes"] == []
