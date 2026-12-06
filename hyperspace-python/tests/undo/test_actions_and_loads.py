# ruff: noqa: F811 — `stacks` is the fixture of undo._1, taken as each test's argument
"""Replacing actions and loads: a named step pushed before the change, nested pushes,
what undoing a load puts back."""

import json

import pytest
from support.undo import boot, frames, labels, settle
from support.undo_stacks import go as go_stacks

from hyperspace import loadable, ui_loadable, undo
from hyperspace.library import LOADABLE
from undo._1 import stacks  # noqa: F401


@pytest.fixture()
def rig(tmp_path):
    return boot(tmp_path / "home")


def test_a_save_after_undoing_a_load_writes_the_earlier_patch(rig):
    """The marks: after undoing a load, Save writes the earlier
    look to the earlier loadable patch's file — never over the later one."""
    reg, lib, loaded_patch = rig.reg, rig.lib, rig.loaded_patch
    a = loaded_patch.save_as("AAA")
    reg["shape.1.form"].step(2)
    b = loaded_patch.save_as("BBB")
    settle(rig)
    rig.undo.clear()
    lib.load(LOADABLE, "AAA")
    settle(rig)
    lib.load(LOADABLE, "BBB")
    settle(rig)
    b_text = b.read_text()
    assert rig.undo.undo()                             # back on AAA
    assert lib.current(LOADABLE) == "AAA" and not lib.is_dirty(LOADABLE)
    reg["shape.1.bright"].step(4)
    assert lib.overwrite(LOADABLE) == a
    assert json.loads(a.read_text())["name"] == "AAA"
    assert json.loads(a.read_text())["values"]["shape.1.bright"] == reg["shape.1.bright"].base
    assert b.read_text() == b_text


def test_undoing_new_hands_back_a_patch_that_was_opened_from_a_file(rig):
    """The mark carries `unsaved`: New starts a patch opened from no file,
    whose save asks for a name, and undoing it hands back one with a file,
    whose save writes it. A redo starts the unsaved one again."""
    lib, loaded_patch = rig.lib, rig.loaded_patch
    path = loaded_patch.save_as("AAA")
    settle(rig)
    rig.undo.clear()
    assert not loaded_patch.unsaved and not ui_loadable.unsaved_patch(lib, LOADABLE)
    loaded_patch.new()
    settle(rig)
    assert loaded_patch.unsaved and ui_loadable.unsaved_patch(lib, LOADABLE)
    assert rig.undo.undo()
    assert lib.current(LOADABLE) == "AAA" and lib.path_of(LOADABLE, "AAA") == path
    assert not loaded_patch.unsaved and not ui_loadable.unsaved_patch(lib, LOADABLE)
    assert lib.overwrite(LOADABLE) == path             # save writes its file, no naming
    assert rig.undo.redo()
    assert loaded_patch.unsaved and ui_loadable.unsaved_patch(lib, LOADABLE)


def test_the_default_patch_is_opened_from_no_file_whatever_its_name(rig):
    """The launch's default is `unsaved` though it is not called `untitled`,
    so the strip's save acts as the as chip and the library's own `hypercube` stands."""
    lib, loaded_patch = rig.lib, rig.loaded_patch
    path = loaded_patch.save_as(loadable.DEFAULT_PATCH)
    was = path.read_bytes()
    loaded_patch.default()
    assert lib.current(LOADABLE) == loadable.DEFAULT_PATCH
    assert loaded_patch.unsaved and ui_loadable.unsaved_patch(lib, LOADABLE)
    assert path.read_bytes() == was


def test_a_push_and_its_changes_are_one_step(rig):
    """`undo.push`, then changes over the next frames: one entry, under the
    caller's label; a second push in the same frame is the same action;
    an edit not yet ticked is its own step, before the action."""
    reg = rig.reg
    bright, speed = reg["shape.1.bright"], reg["shape.1.speed"]
    was = (bright.base, speed.base)
    bright.step(2)                                     # an edit no tick has seen
    mid = bright.base
    undo.push("the action")
    undo.push("the same action, from the inside")
    bright.step(3)
    frames(rig, 2)
    speed.step(4)                                      # a follow-up, two frames on
    settle(rig)
    assert labels(rig)[1] == "the action" and len(rig.undo.stack) == 2
    assert labels(rig)[0].startswith(bright.label)
    rig.undo.undo()
    assert (bright.base, speed.base) == (mid, was[1])
    rig.undo.undo()
    assert (bright.base, speed.base) == was
    # a second action in a later frame closes the first and opens its own
    undo.push("one")
    bright.step(1)
    frames(rig)
    undo.push("two")
    speed.step(1)
    settle(rig)
    assert labels(rig) == ["one", "two"]


def test_undoing_a_tidy_moves_positions_only_within_one_show(stacks):
    """The same show: positions go back. Another show: they are not landed on it."""
    pr, one = stacks.lib.install, stacks.one
    pr.layout["lfo.1"] = [1, 2]
    go_stacks(stacks)
    undo.push("tidy", load=True)
    pr.layout["lfo.1"] = [9, 9]
    stacks.one.reg["shape.1.bright"].step(1)                 # (so the step has something)
    go_stacks(stacks)
    assert one.undo.undo() and pr.layout["lfo.1"] == [1, 2]
    assert one.undo.redo() and pr.layout["lfo.1"] == [9, 9]
    assert one.undo.undo()
    undo.push("tidy", load=True)
    pr.layout["lfo.1"] = [7, 7]
    stacks.one.reg["shape.1.bright"].step(1)
    go_stacks(stacks)
    pr.name = "another"
    assert one.undo.undo() and pr.layout["lfo.1"] == [7, 7]
