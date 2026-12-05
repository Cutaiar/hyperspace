# ruff: noqa: F811 — `stacks` is the fixture of undo._1, taken as each test's argument
"""Redo, and what costs neither a step nor the redo."""

import pytest
from support.undo import boot, frames, settle
from support.undo_stacks import go as go_stacks

from undo._1 import stacks  # noqa: F401


@pytest.fixture()
def rig(tmp_path):
    return boot(tmp_path / "home")


def test_redo_puts_back_what_undo_took_and_a_new_edit_clears_it(rig):
    reg = rig.reg
    p = reg["shape.1.bright"]
    a = p.base
    p.step(4)
    settle(rig)
    b = p.base
    assert rig.undo.undo() and p.base == a
    assert rig.undo.redo() and p.base == b and rig.undo.status.startswith("redid ")
    assert rig.undo.undo() and p.base == a
    assert rig.undo.undo() is False                    # nothing left
    frames(rig, 5)                                     # the restore's frames are no gesture
    assert len(rig.undo.redos) == 1 and rig.undo.stack == []
    reg["shape.1.speed"].step(2)                          # a new edit: the redo is gone
    settle(rig)
    assert rig.undo.redos == [] and rig.undo.redo() is False
    assert p.base == a
    # the triggers the keys fire reach the installed instance
    reg["edit.undo"].fire()
    assert rig.undo.status.startswith("undid ") and rig.undo.stack == []
    reg["edit.redo"].fire()
    assert rig.undo.status.startswith("redid ") and len(rig.undo.stack) == 1


def test_a_deck_step_a_show_change_left_untouched_is_dropped(stacks):
    """A deck's marks name the show only for its layout: a step whose `put` would
    change nothing is no step, whatever the show is called now. `Install.new` on a
    deck already at fresh values leaves "undid new show" unsaid."""
    pr, one = stacks.lib.install, stacks.one
    pr.new("first")
    go_stacks(stacks)
    one.undo.clear()
    stacks.meta.undo.clear()
    pr.new("second")
    go_stacks(stacks)
    assert pr.name == "second"
    assert [s.label for s in one.undo.stack] == []     # nothing of the deck moved
    assert [s.label for s in stacks.meta.undo.stack] == ["new install"]
    assert one.undo.undo() is False
