# ruff: noqa: F811 — `rig`, `stacks` and `pointed` are the fixtures of undo._2, taken as each test's argument
"""Held controls (the base chase, a turn row's clutch): one step per hold, the ledger undone with
its base, what ends a hold, the chase on its own deck."""

import math

import pytest
from support.pad_learn import ScriptedPad
from support.presses import deliver
from support.undo import frames, labels
from support.undo_stacks import go as go_stacks

import hyperspace.gamepad as gp
from hyperspace import undo
from hyperspace.bands import CEIL
from hyperspace.params import CHASE_LABEL, CHASE_PARAM
from hyperspace.routing import Binding
from hyperspace.undo import SETTLE_S
from undo._2 import beside, go, go_both, rig, routed, settle_with, stacks  # noqa: F401
from undo._2 import feed as feed_hand

BRIGHT = "shape.1.bright"


def test_one_hold_is_one_step_however_still_it_goes(rig):
    p = routed(rig)
    start = p.base
    rig.reg[CHASE_PARAM].set(True)
    for off in (0.6, 0.65, 0.65):
        rig.out_value[0] = off
        go(rig, 2)
        settle_with(rig)                       # quiet well past the settle time, still held
    assert len(rig.undo.stack) == 1
    rig.reg[CHASE_PARAM].set(False)
    assert labels(rig) == [CHASE_LABEL]
    moved = p.base
    assert moved != pytest.approx(start)
    # a second hold is a second step
    rig.reg[CHASE_PARAM].set(True)
    rig.out_value[0] = 0.7
    go(rig, 2)
    rig.reg[CHASE_PARAM].set(False)
    assert labels(rig) == [CHASE_LABEL, CHASE_LABEL]
    rig.out_value[0] = 0.5
    settle_with(rig)
    assert labels(rig) == [CHASE_LABEL, CHASE_LABEL], "a release settles nothing more"
    assert rig.undo.undo()
    assert p.base == pytest.approx(moved)
    assert rig.undo.undo()
    assert p.base == pytest.approx(start)
    go(rig, 3)
    assert p.value == pytest.approx(start)
    assert rig.undo.redo()
    assert p.base == pytest.approx(moved)


def test_a_tap_seen_by_one_frame_commits_once_and_is_one_step(rig):
    """BACK down for a single poll of the pad: the press holds the chase through
    that frame's landing and the next poll lets it go."""
    p = routed(rig)
    start = p.base
    pad = ScriptedPad()
    pad.frame()
    deliver(rig.router, pad)
    rig.out_value[0] = 0.7
    go(rig, 3)
    shown = p.value
    assert shown != pytest.approx(start) and p.base == pytest.approx(start)

    def tap():
        pad.frame(held={gp.VIEW})
        deliver(rig.router, pad)
        assert rig.reg.chasing
        go(rig)
        pad.frame()
        deliver(rig.router, pad)
        assert not rig.reg.chasing
        go(rig)

    tap()
    assert p.base == pytest.approx(shown) and p.value == pytest.approx(shown)
    assert labels(rig) == [CHASE_LABEL]
    rig.out_value[0] = 0.5                     # the hand goes home: the look stays
    go(rig, 3)
    assert p.value == pytest.approx(shown) and p.base == pytest.approx(shown)
    settle_with(rig)
    assert labels(rig) == [CHASE_LABEL]
    kept = p.norm
    rig.out_value[0] = 0.6
    go(rig, 3)
    tap()                                      # a second tap is a second step
    assert labels(rig) == [CHASE_LABEL, CHASE_LABEL]
    assert p.norm == pytest.approx(kept + 0.1), "the push past where the first tap left it"
    assert rig.undo.undo() and p.base == pytest.approx(shown)
    assert rig.undo.undo() and p.base == pytest.approx(start)


def test_a_hold_keeps_what_the_hand_pushes_and_leaves_a_band_lanes_param_alone(rig):
    p = routed(rig)
    for row in rig.table.routes_to("shape.1.lines_alpha"):
        rig.table.remove(row)
    rig.table.add(Binding("lane@analyzer:0", "shape.1.lines_alpha", "push", 0.3))
    alpha = rig.reg["shape.1.lines_alpha"]
    alpha.set_norm(0.5)

    def swing(n):
        """`n` frames, the band rising and falling, the hand where `out_value` says."""
        seen = set()
        for k in range(n):
            rig.chain.out[:] = CEIL * (0.5 + 0.5 * math.sin(k * 0.7))
            frames(rig, 1, hand=feed_hand(rig), lanes=True)
            seen.add(round(alpha.eff_norm, 4))
        return seen

    swing(int(SETTLE_S * 60) + 5)
    rig.undo.clear()
    base = alpha.base
    rig.out_value[0] = 0.7
    rig.reg[CHASE_PARAM].set(True)
    assert len(swing(40)) > 5, "the band moved its param throughout the hold"
    assert alpha.base == pytest.approx(base), "and the param keeps its base"
    rig.reg[CHASE_PARAM].set(False)
    assert p.base == pytest.approx(p.value), "the hand's push is kept"
    assert labels(rig) == [CHASE_LABEL]
    swing(40)
    assert alpha.base == pytest.approx(base) and labels(rig) == [CHASE_LABEL]


def test_a_hold_that_moved_nothing_costs_no_step_and_no_dirty_dot(rig):
    routed(rig)
    dirty = rig.loaded_patch.is_dirty()
    rig.undo.clear()
    rig.reg[CHASE_PARAM].set(True)
    go(rig, 5)                                 # the hand at rest: nothing to commit
    rig.reg[CHASE_PARAM].set(False)
    assert labels(rig) == []
    assert rig.loaded_patch.is_dirty() == dirty


def test_an_undo_under_a_hold_ends_it(rig):
    """One hold is never more than one step: the undo takes the hold back and
    the verb lets go, so the source moving on opens nothing."""
    p = routed(rig)
    start = p.base
    rig.reg[CHASE_PARAM].set(True)
    rig.out_value[0] = 0.6
    go(rig, 2)
    assert rig.undo.undo()
    assert not rig.reg.chasing and not rig.reg[CHASE_PARAM].value
    assert p.base == pytest.approx(start)
    assert rig.undo.redos, "the redo stands"
    rig.out_value[0] = 0.7
    settle_with(rig)
    assert p.base == pytest.approx(start) and rig.undo.redos and labels(rig) == []
    rig.reg[CHASE_PARAM].set(False)            # the hand comes off: nothing to do
    assert not rig.reg.chasing and labels(rig) == []


def test_an_action_under_a_hold_ends_it_and_is_its_own_step(rig):
    p = routed(rig)
    rig.reg[CHASE_PARAM].set(True)
    rig.undo.push("an action")                 # the very frame of the press
    assert not rig.reg.chasing
    assert labels(rig) == ["an action"], "a press that moved nothing leaves no step"
    rig.undo.clear()
    rig.reg[CHASE_PARAM].set(True)
    rig.out_value[0] = 0.6
    go(rig, 2)
    moved = p.base
    rig.undo.push("a later action")
    assert not rig.reg.chasing and labels(rig) == [CHASE_LABEL, "a later action"]
    rig.out_value[0] = 0.7
    go(rig, 2)
    assert p.base == pytest.approx(moved)


def _hold_by_chase_with_a_hand_on_it(rig):
    """A base chase held on a latched deck the person had the focus on: its writes, and a
    hand's during it, open nothing; a refused press leaves it held; letting go opens nothing."""
    u, reg = rig.one.undo, rig.one.reg
    undo.by_hand(True)                         # the deck has the focus
    reg[BRIGHT].step(3)
    go_stacks(rig)
    undo.by_hand(False)
    assert undo._focused is u and not u.latched
    rig.meta.point_panel(rig.two)
    rig.meta.point_panel(rig.one)
    assert u.latched
    n = len(u.stack)
    assert rig.one.chase(True)
    reg[BRIGHT].step(2)
    go_stacks(rig, 1)
    undo.by_hand(True)                         # the person's own write, during the hold
    reg[BRIGHT].step(2)
    go_stacks(rig, 1)
    undo.by_hand(False)
    assert u._kept is not None and u.latched and not u._opens
    rig.reg["edit.undo"].fire()
    assert u.latched
    assert u.status == "nothing to undo here yet: make a change on deck 1 first"
    assert reg.chasing and u._kept is not None, "still held"
    reg["shape.1.speed"].step(1)
    go_stacks(rig)
    assert len(u.stack) == n + 1, "one hold, one step"
    rig.one.chase(False)
    assert u._kept is None and u.latched, "and it opened nothing"
    reg[BRIGHT].step(3)                        # a change of its own does
    go_stacks(rig)
    assert not u.latched


def _hold_kept_open_through_a_refused_press(rig):
    """A hold (`keep_open`) on a latched deck: its writes open nothing, and a refused Cmd+Z
    leaves the hold on and the step open."""
    u, ended = rig.one.undo, []
    reg = rig.one.reg
    rig.reg["edit.undo"].fire()
    u.keep_open("base chase", on_end=lambda: ended.append(1))
    reg[BRIGHT].step(3)
    go_stacks(rig)
    rig.reg["edit.undo"].fire()
    assert u.latched
    assert u.status == "nothing to undo here yet: make a change on deck 1 first"
    assert u._kept is not None and not ended, "still held"
    reg["shape.1.speed"].step(1)
    go_stacks(rig)
    assert len(u.stack) == 1, "one hold, one step"
    u.let_close()
    assert ended and u.latched, "and it opened nothing"
    reg[BRIGHT].step(3)                        # a change of its own does
    go_stacks(rig)
    assert not u.latched


@pytest.mark.parametrize("scenario", [_hold_by_chase_with_a_hand_on_it,
                                      _hold_kept_open_through_a_refused_press],
                         ids=lambda f: f.__name__.strip("_"))
def test_a_held_step_opens_no_latch_and_a_refused_press_does_not_end_it(stacks, scenario):
    scenario(stacks)


def test_a_knob_then_its_undo_on_a_commit_counts_nothing_twice(rig):
    p = routed(rig)
    rig.out_value[0] = 0.6
    go(rig, 2)
    rig.reg[CHASE_PARAM].set(True)
    go(rig, 2)
    rig.reg[CHASE_PARAM].set(False)
    settle_with(rig)
    shown = p.value
    p.set(p.base * 0.5)
    settle_with(rig)
    moved = p.value
    assert moved == pytest.approx(shown * 0.5)
    assert rig.undo.undo()
    go(rig, 2)
    assert p.value == pytest.approx(shown), "the commit's ledger came back with its base"
    assert rig.undo.redo()
    go(rig, 2)
    assert p.value == pytest.approx(moved)


def test_a_second_hold_undone_keeps_the_first_holds_ledger(rig):
    p = routed(rig)
    rig.out_value[0] = 0.55
    go(rig, 2)
    rig.reg[CHASE_PARAM].set(True)
    go(rig, 2)
    rig.reg[CHASE_PARAM].set(False)
    settle_with(rig)
    first = p.base
    rig.out_value[0] = 0.6
    go(rig, 2)
    riding = p.value
    assert riding > first
    rig.reg[CHASE_PARAM].set(True)
    go(rig, 2)
    rig.reg[CHASE_PARAM].set(False)
    assert p.base == pytest.approx(riding)
    assert rig.undo.undo()
    go(rig, 2)
    assert p.base == pytest.approx(first)
    assert p.value == pytest.approx(riding), "as it stood before that hold"


def test_undo_and_redo_under_a_live_push_show_what_stood_each_side(rig):
    """A steady push after undoing the hold: the old base plus the push, as
    if the verb had never been held; redo, the commit, not counted twice."""
    p = routed(rig)
    start = p.base
    rig.out_value[0] = 0.6
    go(rig, 2)
    shown = p.value
    assert shown != pytest.approx(start)
    rig.reg[CHASE_PARAM].set(True)
    go(rig, 2)
    rig.reg[CHASE_PARAM].set(False)
    assert rig.undo.undo()
    go(rig, 2)
    assert p.base == pytest.approx(start) and p.value == pytest.approx(shown)
    assert rig.undo.redo()
    go(rig, 2)
    assert p.base == pytest.approx(shown) and p.value == pytest.approx(shown), "not counted twice"


def test_the_chase_through_the_real_router_commits_with_no_jump(rig):
    p = routed(rig)
    start = p.base
    rig.out_value[0] = 0.6
    go(rig, 2)
    shown = p.value
    assert shown != pytest.approx(start)
    rig.reg[CHASE_PARAM].set(True)
    go(rig, 2)
    assert p.value == pytest.approx(shown) and p.base == pytest.approx(shown)
    rig.reg[CHASE_PARAM].set(False)
    go(rig, 2)
    assert p.value == pytest.approx(shown)
    rig.out_value[0] = 0.5                     # the hand comes back to rest
    go(rig, 3)
    assert p.value == pytest.approx(shown) and p.base == pytest.approx(shown)
    assert rig.table.routes()[-1].value == 1.0, "the route's depth is the depth it was"


def test_a_lane_gone_nan_commits_nothing_again(rig):
    p = routed(rig)
    rig.out_value[0] = 0.6
    rig.reg[CHASE_PARAM].set(True)
    go(rig, 2)
    shown = p.value
    for _ in range(4):
        rig.out_value[0] = float("nan")        # out of view for a frame
        go(rig)
        rig.out_value[0] = 0.6
        go(rig)
        assert p.value == pytest.approx(shown)
    rig.reg[CHASE_PARAM].set(False)
    assert p.base == pytest.approx(shown)


def test_a_route_made_after_the_last_one_went_rides_in_full(rig):
    """The ledger was about the route that went."""
    p = routed(rig)
    row = rig.table.routes_to(p.id)[-1]
    rig.out_value[0] = 0.6
    go(rig, 2)
    rig.reg[CHASE_PARAM].set(True)
    go(rig, 2)
    rig.reg[CHASE_PARAM].set(False)
    offset = p._trim
    assert offset > 0
    rig.table.remove(row)
    go(rig, 2)
    assert p._trim == 0.0 and p.value == pytest.approx(p.base)
    base = p.norm
    rig.table.add(Binding("hand:1", p.id, "push", 1.0, rest=0.5))
    go(rig, 2)
    assert p.eff_norm == pytest.approx(base + offset)


def test_a_commit_lights_the_dirty_dot_and_a_save_holds_it(rig):
    p = routed(rig)
    rig.loaded_patch.save_as("CHASED")
    assert not rig.loaded_patch.is_dirty()
    rig.out_value[0] = 0.6
    go(rig, 2)
    assert not rig.loaded_patch.is_dirty(), "an offset alone is no edit"
    rig.reg[CHASE_PARAM].set(True)
    go(rig, 2)
    rig.reg[CHASE_PARAM].set(False)
    assert rig.loaded_patch.is_dirty()
    assert rig.reg.snapshot(part="patch")[p.id] == pytest.approx(p.value)


def test_a_chase_on_deck_2_holds_its_one_step_on_deck_2s_stack(rig):
    p1 = routed(rig)
    b = beside(rig)
    p2 = b.reg[BRIGHT]
    go_both(rig, b)
    b.undo.clear()
    rig.undo.clear()
    assert undo.watching(rig.reg) is rig.undo
    assert undo.watching(b.reg) is b.undo
    assert undo.watching(rig.deck.meta_reg) is rig.meta_undo
    start1, start2 = p1.base, p2.base
    rig.out_value[0] = 0.6
    go_both(rig, b)
    assert b.chase(True) and b.reg.chasing and not rig.reg.chasing
    assert b.undo._kept is not None and rig.undo._kept is None and rig.meta_undo._kept is None
    go_both(rig, b, int(SETTLE_S * 60) + 5)    # past the settle time, still one step
    assert p2.base != pytest.approx(start2), "deck 2's look took it"
    assert p2.base == pytest.approx(p2.value)
    assert p1.base == pytest.approx(start1) and not p1._trim, "deck 1's did not"
    assert p1.value != pytest.approx(start1), "and its route rides on as ever"
    assert not b.chase(False)
    assert b.undo._kept is None
    assert [s.label for s in b.undo.stack] == [CHASE_LABEL]
    assert labels(rig) == [] and rig.undo._kept is None
    assert b.undo.undo()
    assert p2.base == pytest.approx(start2)
    # the same through the control
    b.undo.clear()
    rig.undo.clear()
    b.reg[CHASE_PARAM].set(True)
    assert b.undo._kept is not None and rig.undo._kept is None
    rig.out_value[0] = 0.6
    go_both(rig, b)
    b.reg[CHASE_PARAM].set(False)
    assert b.undo._kept is None
    assert [s.label for s in b.undo.stack] == [CHASE_LABEL] and labels(rig) == []
