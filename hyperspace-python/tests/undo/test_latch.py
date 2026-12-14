"""The latch: focus coming to a stack shuts it, the first landing push opens it, and what is
and is not a focus event."""

import pytest
from support.undo_stacks import bases, go, here_is_meta, rig  # noqa: F401

from hyperspace import undo
from undo._3 import BRIGHT, META, change, meta_step, press, refused_on

# ruff: noqa: F811 — `rig` is the fixture of support.undo_stacks, taken as each test's argument


def test_coming_to_a_deck_latches_it_and_a_push_opens_it_all_the_way_down(rig):
    """A step from ten minutes ago, the panel comes to the deck, ⌘Z refuses and leaves the
    history; a minor action, then double undo, reaches it."""
    p = rig.two.reg[BRIGHT]
    was = p.base
    rig.meta.point_panel(rig.two)
    change(rig.two.reg)
    go(rig)
    rig.meta.point_panel(rig.one)
    rig.meta.point_panel(rig.two)  # the old step; away and back
    old, n = p.base, len(rig.two.undo.stack)
    press(rig)
    refused_on(rig.two.undo, "undo", "on deck 2")
    assert p.base == old and len(rig.two.undo.stack) == n == 1

    change(rig.two.reg, "shape.1.speed", 1)  # the minor action
    go(rig)
    assert not rig.two.undo.latched
    press(rig)
    assert p.base == old
    press(rig)
    assert p.base == was and rig.two.undo.stack == []


def test_a_redo_on_a_latched_stack_is_refused_and_keeps_the_redo(rig):
    p = rig.one.reg[BRIGHT]
    change(rig.one.reg)
    go(rig)
    press(rig)
    go(rig)
    back = p.base
    assert rig.one.undo.redos
    rig.meta.point_panel(rig.two)
    rig.meta.point_panel(rig.one)
    rig.reg["edit.redo"].fire()
    refused_on(rig.one.undo, "redo", "on deck 1")
    assert p.base == back and rig.one.undo.redos, "nothing moved, and the history is kept"
    change(rig.one.reg, "shape.1.speed", 1)
    go(rig)
    assert not rig.one.undo.redos


def test_a_redo_straight_after_an_undo_is_not_refused(rig):
    p = rig.one.reg[BRIGHT]
    change(rig.one.reg)
    go(rig)
    moved = p.base
    press(rig)
    rig.reg["edit.redo"].fire()
    assert p.base == moved


def test_a_change_out_of_focus_opens_nothing(rig):
    """What lands on deck 2 with the panel on deck 1 does not open deck 2 for later, and
    coming to it latches it whatever happened in between."""
    rig.meta.point_panel(rig.two)
    change(rig.two.reg)
    go(rig)
    assert not rig.two.undo.latched
    rig.meta.point_panel(rig.one)
    change(rig.two.reg, "shape.1.speed", 1)  # a player's knob on deck 2
    go(rig)
    rig.meta.point_panel(rig.two)
    held = bases(rig.two)
    press(rig)
    refused_on(rig.two.undo, "undo", "on deck 2")
    assert bases(rig.two) == held


def test_a_step_still_open_when_focus_comes_opens_nothing(rig):
    """The same, inside the settle time: the panel arrives before the step has closed."""
    change(rig.two.reg)
    go(rig, 1)
    assert rig.two.undo._open is not None
    rig.meta.point_panel(rig.two)
    held = bases(rig.two)
    press(rig)
    refused_on(rig.two.undo, "undo", "on deck 2")
    assert bases(rig.two) == held


def test_a_refused_press_does_not_cut_a_gesture_in_two(rig):
    """A step begun out of focus, still open: the press that finds it latched leaves it open,
    so the knob still turning is one step."""
    rig.meta.point_panel(rig.two)
    change(rig.one.reg)
    go(rig, 1)
    rig.meta.point_panel(rig.one)
    press(rig)
    refused_on(rig.one.undo, "undo", "on deck 1")
    assert rig.one.undo._open is not None
    change(rig.one.reg)
    go(rig)
    assert len(rig.one.undo.stack) == 1


def test_a_step_that_closes_empty_opens_nothing(rig):
    """A knob turned and brought back inside the settle, with a press inside it: the press
    does not cut the gesture, which closes empty and opens nothing."""
    u, p = rig.one.undo, rig.one.reg[BRIGHT]
    change(rig.one.reg)
    go(rig)
    rig.meta.point_panel(rig.two)
    rig.meta.point_panel(rig.one)
    old, steps = p.base, len(u.stack)
    change(rig.one.reg)
    go(rig, 1)
    p.set(old)
    go(rig, 1)
    assert u._open is not None
    press(rig)
    refused_on(u, "undo", "on deck 1")
    assert p.base == old and u._open is not None and len(u.stack) == steps + 1
    go(rig)
    assert u.latched and len(u.stack) == steps
    rig.reg["edit.redo"].fire()
    refused_on(u, "redo", "on deck 1")


def test_a_step_that_will_land_goes_back_at_the_press(rig):
    """Inside the settle time, a real change is the push, and ⌘Z takes it."""
    u, p = rig.one.undo, rig.one.reg[BRIGHT]
    press(rig)
    assert u.latched
    was = p.base
    change(rig.one.reg)
    go(rig, 1)
    press(rig)
    assert p.base == was and not u.latched


def test_the_meta_stack_latches_by_the_same_rule(rig):
    """A press in a meta section, from the deck in focus, latches the meta stack; a change
    there opens it, down to the old step; a press back on the deck latches the deck."""
    m, q = rig.meta.undo, rig.reg[META]
    undo.by_hand(True)
    here_is_meta(rig)
    was = q.base
    change(rig.reg, META)
    go(rig)
    here_is_meta(rig, False)
    undo.by_hand(True)   # each change the person's own
    change(rig.one.reg)  # the deck takes the focus
    go(rig)
    moved, steps = q.base, len(m.stack)

    here_is_meta(rig)
    press(rig)
    refused_on(m, "undo", "on the meta controller")
    assert q.base == moved and len(m.stack) == steps

    undo.by_hand(True)
    rig.reg["desk.slew"].step(1)
    go(rig)
    press(rig)
    press(rig)
    assert q.base == was

    held = bases(rig.one)
    here_is_meta(rig, False)
    press(rig)
    refused_on(rig.one.undo, "undo", "on deck 1")
    assert bases(rig.one) == held


@pytest.mark.parametrize("how", ["crossing", "popup_mouse_back_in_time", "popup_mouse_late"])
def test_the_mouse_passing_over_is_no_focus_event(rig, how):
    """A meta change with the mouse across sections and back, no press and no change on the
    way: ⌘Z takes the change back on its own stack, whether or not the mouse came back in
    time, and a combo's choice opens by the step's own stack."""
    q = rig.reg[META]
    was = q.base
    if how == "crossing":
        meta_step(rig)
        go(rig, 3)
        here_is_meta(rig)
        press(rig)
        assert q.base == was and not rig.meta.undo.latched
        return
    undo.by_hand(True)
    change(rig.reg, META)
    go(rig, 1)
    undo.by_hand(False)
    go(rig, 2)
    if how == "popup_mouse_back_in_time":
        here_is_meta(rig)
    go(rig)
    here_is_meta(rig)
    press(rig)
    assert q.base == was


def test_moving_the_panel_with_the_mouse_in_a_meta_section_leaves_meta_as_it_was(rig):
    """The stack ⌘Z reaches never changed. But the deck left is still left: coming back to
    it, even so, is coming back."""
    q = rig.reg[META]
    p = rig.one.reg[BRIGHT]
    change(rig.one.reg)
    go(rig)
    moved = p.base
    undo.by_hand(True)
    here_is_meta(rig)
    was = q.base
    change(rig.reg, META)
    go(rig)
    undo.by_hand(False)
    rig.meta.point_panel(rig.two)
    assert not rig.meta.undo.latched
    press(rig)
    assert q.base == was

    change(rig.one.reg, "shape.1.speed", 1)  # (nothing here on deck 1 opens: panel elsewhere)
    go(rig)
    here_is_meta(rig, False)
    rig.meta.point_panel(rig.one)
    press(rig)
    refused_on(rig.one.undo, "undo", "on deck 1")
    assert p.base == moved


def test_pointing_the_panel_at_its_own_deck_latches_nothing(rig):
    change(rig.one.reg)
    go(rig)
    rig.meta.point_panel(rig.one)
    assert not rig.one.undo.latched


def test_a_controllers_change_opens_only_the_stack_in_focus_and_moves_no_focus(rig):
    """A real change on the focused deck opens it: a minor action on that deck is often on
    a controller. On another stack it opens nothing there, moves no focus and leaves what
    the focused stack can do, whatever `here` says."""
    p = rig.one.reg[BRIGHT]
    press(rig)
    assert rig.one.undo.latched
    was = p.base
    change(rig.one.reg)  # a knob, no hand on the panel
    go(rig)
    assert not rig.one.undo.latched
    rig.reg["desk.slew"].step(1)  # another layer's fader, the mouse in its section
    here_is_meta(rig)
    go(rig)
    assert undo._focused is rig.one.undo and rig.meta.undo.stack
    here_is_meta(rig, False)
    press(rig)
    assert p.base == was


def test_riding_a_meta_fader_while_crossing_a_section_opens_nothing(rig):
    """`desk.slew` ridden by a controller, with the mouse crossing a meta section inside the
    settle time. Focus stays on the deck, whose own step is still open to ⌘Z, and the meta
    stack's old step is out of reach."""
    q = rig.reg[META]
    meta_step(rig)
    moved = q.base
    p = rig.one.reg[BRIGHT]
    undo.by_hand(True)
    change(rig.one.reg)  # the deck has the focus, and a step
    go(rig)
    undo.by_hand(False)
    rig.reg["desk.slew"].step(2)
    go(rig, 2)
    here_is_meta(rig)  # crossing
    go(rig)
    here_is_meta(rig, False)
    assert not rig.one.undo.latched and undo._focused is rig.one.undo
    deck_moved = p.base
    press(rig)
    assert p.base != deck_moved, "the deck's own step, not latched by the crossing"
    here_is_meta(rig)
    press(rig)
    refused_on(rig.meta.undo, "undo", "on the meta controller")
    assert q.base == moved


def test_clear_leaves_the_latch_as_it_was(rig):
    """A stack reset (copy onto an empty deck) leaves the latch as it was, shut or open: an
    open one just has nothing left to say."""
    press(rig)
    assert rig.one.undo.latched
    rig.one.undo.clear()
    assert rig.one.undo.latched
    change(rig.one.reg)
    go(rig)
    rig.one.undo.clear()
    assert not rig.one.undo.latched
    press(rig)
    assert rig.one.undo.status == "nothing to undo"
