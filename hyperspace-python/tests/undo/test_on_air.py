"""The room: on-air changes and loads on the other deck latch the panel's stack in place, and
the words promise ⌘Z only where it is true."""

import pytest
from support.undo_stacks import go, here_is_meta, rig  # noqa: F401

from hyperspace import undo
from undo._3 import BRIGHT, META, change, fade_across, press, refused_on, room_step

# ruff: noqa: F811 — `rig` is the fixture of support.undo_stacks, taken as each test's argument


def test_a_copy_onto_an_empty_deck_latches_the_room(rig):
    """`copy_on_air` clears the step it opened: the look landed all the same."""
    assert rig.two.loaded_patch.current is None and not rig.two.undo.stack
    p, _was = room_step(rig)
    moved = p.base
    rig.meta.copy_on_air()
    assert rig.two.undo.stack == []
    press(rig)
    refused_on(rig.one.undo, "undo", "on deck 1")
    assert p.base == moved


def test_a_copy_onto_a_deck_is_another_load_there_and_none_on_air(rig):
    """What a client that keeps a copy of the patch on a deck goes by (`surface.blob`'s
    ``load``): a second copy of the same patch is another load too."""
    air, seen = rig.one.loaded_patch.layout_serial, set()
    for _ in range(2):
        rig.meta.copy_on_air()
        seen.add(rig.two.loaded_patch.layout_serial)
    assert len(seen) == 2 and air not in seen
    assert rig.one.loaded_patch.layout_serial == air


@pytest.mark.parametrize("settled", [True, False])
def test_a_failed_load_shuts_nothing(rig, settled):
    """A load that changes nothing on the other deck: the room's ⌘Z is as it was, at the
    press inside the settle time and after it."""
    p, was = room_step(rig)
    undo.push_on(rig.two.reg, "load that failed", load=True)
    if settled:
        go(rig)
    assert not rig.one.undo.latched
    press(rig)
    assert p.base == was


@pytest.mark.parametrize("on_air", [True, False], ids=["on_air", "off_air"])
def test_a_fade_on_or_off_air_latches_the_panels_deck(rig, on_air):
    """A tweak long ago, a fade across: that tweak is now the room's look. A knob opens the
    latch again, and a meta stack in focus is left as it was."""
    if on_air:
        rig.meta.point_panel(rig.two)
        p = rig.two.reg[BRIGHT]
        change(rig.two.reg)
        go(rig)
        moved = p.base
        assert not rig.two.undo.latched
        fade_across(rig)
        assert rig.meta.on_air is rig.two
        press(rig)
        refused_on(rig.two.undo, "undo", "on deck 2")
        assert p.base == moved
        change(rig.two.reg, "shape.1.speed", 1)  # no focus moved: a knob opens it
        go(rig)
        assert not rig.two.undo.latched
        return
    p = rig.one.reg[BRIGHT]
    change(rig.one.reg)
    go(rig)
    moved = p.base
    q = rig.reg[META]
    undo.by_hand(True)
    here_is_meta(rig)
    was = q.base
    change(rig.reg, META)
    go(rig)
    undo.by_hand(False)
    fade_across(rig)
    press(rig)
    assert q.base == was, "meta in focus is as it was"
    here_is_meta(rig, False)
    press(rig)
    refused_on(rig.one.undo, "undo", "on deck 1")
    assert p.base == moved


def test_every_load_road_shuts_the_room_only_on_air_and_only_when_it_changes_something(rig):
    """Any `push_on(load=True)` onto the other deck with the panel on air shuts it; a push
    that is no load, or with the panel off air, does not."""
    change(rig.one.reg)
    go(rig)
    undo.push_on(rig.two.reg, "a verb that is no load")
    assert not rig.one.undo.latched
    go(rig)
    undo.push_on(rig.two.reg, "a future verb", load=True)
    change(rig.two.reg)  # a load that changes something
    go(rig)
    assert rig.one.undo.latched

    rig.meta.point_panel(rig.two)
    change(rig.two.reg)
    go(rig)
    undo.push_on(rig.one.reg, "panel off air", load=True)
    change(rig.one.reg)
    go(rig)
    assert not rig.two.undo.latched
