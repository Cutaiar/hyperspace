"""A display unplugged and plugged back mid-show: the window on it is hidden at once and taken out
of its slot, held for `HOLD_S`, closed in the one safe GL order past it, and comes back as it was."""

from functools import partial
from types import SimpleNamespace

import pytest

from devices._13 import Mon, _pair, rig  # noqa: F401
from hyperspace import app, config, placement
from hyperspace.displays import CONTROL, row
from hyperspace.hotplug import HOLD_S, LOOK_S, REOPEN_S, SETTLE_S
from hyperspace.outputs import Offscreen
from hyperspace.watchdog import RenderWatch


def test_with_nothing_unplugged_nothing_happens(rig):  # noqa: F811
    r = rig()
    before = list(r.g.windows)
    r.g.log.clear()
    r.run_for(5.0)
    assert list(r.g.windows) == before and r.g.log == []
    assert r.shown() == {"TV": 1, "Projector": 2}
    assert r.root.pacer.owner == r.slots[0].win


def test_output_1_unplugged_hides_at_once_closes_in_order_after_the_hold_and_comes_back(rig):  # noqa: F811
    r = rig()
    laptop, tv, _ = r.g.mons
    win = r.slots[0].win
    r.g.unplug(tv)
    assert r.on(win, laptop), "macOS moved it onto a display still here, and it's open"
    r.tick()
    # the same step, before anything is drawn: out of sight and out of the slot
    assert r.g.windows[win]["shown"] is False
    assert not r.slots[0].opened and r.main.win is None
    assert r.root.pacer.owner == r.slots[1].win, "the next display paces"
    assert r.g.intervals[r.slots[1].win] == 1
    assert r.root.hold_size, "output 1's frame keeps its size"
    assert any("TV has gone" in s for s in r.plug.lines())
    # the loop reads only live windows: the held one is in no slot, and both exits destroy it
    assert win not in app._slot_windows(r.slots)
    assert win in r.plug.windows(), "both exits destroy it"
    # the hold runs out: the close order, always
    r.g.log.clear()
    r.run_for(HOLD_S)
    assert win not in r.g.windows
    assert [e for e in r.g.log if e[0] in ("release", "destroy")] == [("release", win), ("destroy", win)]
    assert r.released == [win], "with its own context current"
    assert not r.root.hold_size and not r.plug.held
    assert r.slots[0].missing == "its display is not connected (TV)"
    assert any("TV has gone" in s for s in r.warned)
    # it comes back: the same job
    r.g.log.clear()
    r.g.plug(tv)
    r.tick()
    assert not r.slots[0].opened, "the list holds still first"
    r.run_for(SETTLE_S)
    assert r.shown() == {"TV": 1, "Projector": 2}
    assert r.slots[0].missing == "" and r.main.win == r.slots[0].win != win
    assert r.on(r.slots[0].win, tv)
    assert r.g.windows[r.slots[0].win]["title"] == "Hyperspace"
    assert r.root.pacer.owner == r.slots[0].win, "output 1 paces again"
    assert r.g.intervals[r.slots[1].win] == 0, "and only one window waits"
    assert any(s == "TV shows output 1" for s in r.said)
    assert r.plug.times and r.plug.times[-1][0] == "TV shows output 1"


def _a_first_display_flapping_leaves_everything_as_it_was(rig, monkeypatch):  # noqa: F811
    """Output 1 on a big TV and a small monitor, and the TV re-syncs for a second: the first, its
    flips, `output.fullscreen`, the mouse's window, who paces and the frame's size all come back."""
    r = _pair(rig)
    tv = r.g.mons[1]
    sl = r.slots[0]
    r.run_for(0.5)
    first, also = sl.win, sl.also[0].win
    r.root.size = (3840, 2160)
    r.g.unplug(tv)
    r.tick()
    assert sl.win == also, "the other display's picture goes on"
    assert r.root.hold_size, "the frame keeps its size, its first being away a moment"
    assert (sl.switches.flip_x, sl.switches.flip_y) == (False, True)
    r.run_for(1.0)
    r.g.plug(tv)
    r.run_for(SETTLE_S)
    assert sl.win == first and sl.display == "TV" and [a.win for a in sl.also] == [also]
    assert (sl.switches.flip_x, sl.switches.flip_y) == (True, False)
    assert sl.also[0].flip_y is True and sl.also[0].flip_x is False
    assert r.main.win == first and r.main.fullscreen is True and r.main.mode == "fullscreen"
    assert sl.also[0].output.win == also and sl.also[0].output.fullscreen is False
    assert r.root.pacer.owner == first and r.g.intervals[also] == 0 and r.g.intervals[first] == 1
    assert not r.root.hold_size and first in r.heard
    r.tick()
    assert r.g.get_window_pos(first) == tv.rect[:2], "and covers its display"


def _three_flaps_tear_nothing_down(rig, monkeypatch):  # noqa: F811
    """A TV's HDMI re-sync: off and on within the hold. Hidden at once, the same window after."""
    r = rig(rows={"Built-in": row(CONTROL), "TV": row("output.1", fullscreen=True), "Projector": row("output.2")})
    _, tv, _ = r.g.mons
    win, presenter = r.slots[0].win, r.slots[0].presenter
    for _ in range(4):
        r.tick()
    assert r.g.get_window_pos(win) == tv.rect[:2] and r.main.mode == "fullscreen"
    r.g.log.clear()
    for _ in range(3):
        r.g.unplug(tv)
        r.run_for(1.0)
        assert r.g.windows[win]["shown"] is False and not r.slots[0].opened
        assert r.main.fullscreen is False, "the window took it with it"
        r.g.plug(tv)
        r.run_for(SETTLE_S)
        assert r.slots[0].win == win and r.slots[0].presenter is presenter
        assert r.main.win == win and r.main.fullscreen is True and r.main.mode == "fullscreen"
        assert r.g.windows[win]["shown"] is True
        assert r.g.windows[win]["attrs"]["FOCUS_ON_SHOW"] is False, "the operator keeps the focus"
        assert r.g.get_window_pos(win) == tv.rect[:2], "it covers its display again"
        assert r.root.pacer.owner == win and r.g.intervals[win] == 1
        assert not r.root.hold_size
    kinds = {e[0] for e in r.g.log}
    assert "destroy" not in kinds and "create" not in kinds and "release" not in kinds


def _a_drop_and_return_within_one_poll_is_put_right(rig, monkeypatch):  # noqa: F811
    """The list reads the same, and macOS has moved the window onto another display's picture."""
    r = rig(rows={"Built-in": row(CONTROL), "TV": row("output.1"), "Projector": row("output.2")})
    laptop, tv, _ = r.g.mons
    win, two = r.slots[0].win, r.slots[1].win
    r.g.set_window_pos(r.ctrl, 100, 100)
    r.g.set_window_pos(win, 1800, 50)
    r.run_for(1.2)
    # the control window's display too: it's the same fault
    r.g.unplug(tv)
    r.g.plug(tv)
    r.g.windows[r.ctrl]["pos"] = (5000, 40)
    r.g.queue = [()]
    assert r.on(win, laptop)
    r.tick()
    assert r.slots[0].win == win, "no window was torn down, as nothing's gone"
    assert r.on(win, tv) and r.g.get_window_pos(win) == (1800, 50)
    assert two in r.g.windows and r.slots[1].win == two
    assert r.g.get_window_pos(r.ctrl) == (100, 100)


def _a_plain_window_returns_where_it_was(rig, monkeypatch):  # noqa: F811
    r = rig()
    tv = r.g.mons[1]
    win = r.slots[0].win
    r.g.set_window_pos(win, 1800, 50)
    r.run_for(1.1)
    r.g.unplug(tv)
    r.tick()
    r.g.plug(tv)
    r.run_for(SETTLE_S)
    assert r.g.get_window_pos(win) == (1800, 50)
    # and after a close, a new window takes the spot its display had
    r.g.unplug(tv)
    r.run_for(HOLD_S + 0.1)
    r.g.plug(tv)
    r.run_for(SETTLE_S)
    assert r.slots[0].win != win and r.g.get_window_pos(r.slots[0].win) == (1800, 50)


FLAPS = [_a_first_display_flapping_leaves_everything_as_it_was, _three_flaps_tear_nothing_down,
         _a_drop_and_return_within_one_poll_is_put_right, _a_plain_window_returns_where_it_was]


@pytest.mark.parametrize("scenario", FLAPS, ids=lambda f: f.__name__.strip("_"))
def test_back_within_the_hold_is_the_same_window_as_it_was(rig, monkeypatch, scenario):  # noqa: F811
    scenario(rig, monkeypatch)


def test_a_flapping_display_costs_no_window(rig):  # noqa: F811
    r = rig()
    tv = r.g.mons[1]
    r.g.log.clear()
    for _ in range(20):         # off for a second, on for an instant, for twenty seconds
        r.g.unplug(tv)
        r.run_for(1.0)
        r.g.plug(tv)
        r.tick()
    assert not [e for e in r.g.log if e[0] in ("create", "destroy")], "the hold restarts only by coming back"


def _a_further_display_unplugged_and_its_first_promoted(rig, monkeypatch):  # noqa: F811
    rows = {"Built-in": row(CONTROL), "TV": row("output.1", flip_x=True), "Projector": row("output.1", flip_y=True)}
    r = rig(rows=rows)
    _, tv, pr = r.g.mons
    sl = r.slots[0]
    first, also = sl.win, sl.also[0].win
    assert (sl.switches.flip_x, sl.switches.flip_y) == (True, False)
    # the further display goes: the first is untouched
    r.g.unplug(pr)
    r.tick()
    assert sl.win == first and sl.also == [] and r.g.windows[also]["shown"] is False
    r.g.plug(pr)
    r.run_for(SETTLE_S)
    assert sl.also[0].win == also and r.g.windows[also]["shown"] is True, "the same window"
    # the first goes: the next is the first, with its flips what the frame is drawn with
    r.g.unplug(tv)
    r.tick()
    assert sl.win == also and sl.display == "Projector" and sl.also == []
    assert (sl.switches.flip_x, sl.switches.flip_y) == (False, True)
    assert r.main.win == also, "output 1's params have whichever window is its first"
    assert r.root.hold_size, "its first is away a moment: the frame keeps its size"
    assert r.root.pacer.owner == also
    r.run_for(HOLD_S)
    assert not r.root.hold_size, "gone: the next has the size"
    assert first not in r.g.windows and sl.win == also
    # it comes back as the further display, and nothing moves that needn't
    r.g.plug(tv)
    r.run_for(SETTLE_S)
    assert sl.win == also and [a.display for a in sl.also] == ["TV"] and sl.also[0].flip_x is True
    assert r.on(sl.also[0].win, tv)


def _past_the_hold_the_promoted_display_stays_first(rig, monkeypatch):  # noqa: F811
    r = _pair(rig)
    tv = r.g.mons[1]
    sl = r.slots[0]
    also = sl.also[0].win
    r.g.unplug(tv)
    r.run_for(HOLD_S + 0.1)
    assert sl.win == also and not r.root.hold_size, "its size now"
    r.g.plug(tv)
    r.run_for(SETTLE_S)
    assert sl.win == also and [a.display for a in sl.also] == ["TV"]


def _a_later_output_unplugged_and_back(rig, monkeypatch):  # noqa: F811
    r = rig()
    _, _, pr = r.g.mons
    one, two = r.slots[0].win, r.slots[1].win
    r.g.unplug(pr)
    r.tick()
    assert not r.slots[1].opened and r.slots[1].output is None and r.g.windows[two]["shown"] is False
    assert r.root.pacer.owner == one and r.slots[0].win == one
    r.run_for(HOLD_S)
    assert two not in r.g.windows
    r.g.plug(pr)
    r.run_for(SETTLE_S)
    assert r.shown() == {"TV": 1, "Projector": 2} and r.on(r.slots[1].win, pr)
    assert r.root.pacer.owner == one, "the first still paces"


def _both_of_an_outputs_displays_return_in_order_whichever_is_first(rig, monkeypatch):  # noqa: F811
    r = _pair(rig)
    tv, pr = r.g.mons[1:]
    sl = r.slots[0]
    r.run_for(0.5)
    first, also = sl.win, sl.also[0].win
    r.g.unplug(tv)
    r.tick()
    r.g.unplug(pr)
    r.tick()
    assert not sl.opened and r.root.hold_size
    r.g.plug(pr)
    r.run_for(SETTLE_S)
    assert sl.win == also and r.root.hold_size
    r.g.plug(tv)
    r.run_for(SETTLE_S)
    assert sl.win == first and [a.win for a in sl.also] == [also] and not r.root.hold_size


def _every_display_gone_and_back_in_another_order(rig, monkeypatch):  # noqa: F811
    r = rig()
    laptop, tv, pr = r.g.mons
    one, two = r.slots[0].win, r.slots[1].win
    r.g.unplug(laptop, tv, pr)
    r.tick()
    assert r.plug.screens == [] and r.root.pacer.owner is None
    assert not any(sl.opened for sl in r.slots)
    assert r.ctrl in r.g.windows, "the panel's window stays"
    r.run_for(HOLD_S + 1.0)
    assert one not in r.g.windows and two not in r.g.windows
    assert r.root.pacer.owner is None
    # back, the projector first and listed first
    r.g.plug(pr)
    r.run_for(SETTLE_S)
    assert r.shown() == {"Projector": 2}
    assert r.slots[1].monitor == 0 and r.slots[1].output.monitor == 0
    r.g.plug(tv)
    r.run_for(SETTLE_S)
    r.g.plug(laptop)
    r.run_for(SETTLE_S)
    assert r.shown() == {"TV": 1, "Projector": 2}
    assert r.on(r.slots[0].win, tv) and r.on(r.slots[1].win, pr)
    assert (r.slots[1].monitor, r.slots[0].monitor) == (0, 1), "indices are the list's as it is"
    assert r.on(r.ctrl, laptop), "its row's display"
    assert r.root.pacer.owner == r.slots[0].win


def _every_index_follows_when_the_list_shifts(rig, monkeypatch):  # noqa: F811
    """`Output.monitor` is an index: with the primary gone, a fullscreen window's own display is
    a different number at once, or the next `apply` covers the wrong one."""
    r = rig(rows={"Built-in": row("output.2", fullscreen=True), "TV": row("output.1", fullscreen=True),
                  "Projector": row(CONTROL)})
    laptop, tv, _ = r.g.mons
    for _ in range(3):
        r.tick()
    assert r.g.get_window_pos(r.slots[0].win) == tv.rect[:2]
    r.g.unplug(laptop)
    r.tick()
    assert (r.main.monitor, r.slots[0].monitor) == (0, 0)
    r.tick()
    assert r.g.get_window_pos(r.slots[0].win) == tv.rect[:2], "still its own"


ORDER = [_a_further_display_unplugged_and_its_first_promoted, _past_the_hold_the_promoted_display_stays_first,
         _a_later_output_unplugged_and_back, _both_of_an_outputs_displays_return_in_order_whichever_is_first,
         _every_display_gone_and_back_in_another_order, _every_index_follows_when_the_list_shifts]


@pytest.mark.parametrize("scenario", ORDER, ids=lambda f: f.__name__.strip("_"))
def test_further_and_later_outputs_go_and_come_back_in_their_order(rig, monkeypatch, scenario):  # noqa: F811
    scenario(rig, monkeypatch)


def _a_list_that_cant_say_yet_isnt_every_display_gone(rig, monkeypatch):  # noqa: F811
    r = rig()
    win = r.slots[0].win
    monkeypatch.setattr(placement, "screens", lambda g: [])     # (all or nothing, mid-change)
    r.g.queue.append(())
    r.tick()
    assert r.slots[0].win == win and r.g.windows[win]["shown"] and r.plug.changed is True


def _a_change_before_the_callback_goes_in_isnt_missed(rig, monkeypatch):  # noqa: F811
    r = rig()
    assert r.plug.changed is True, "a first look"
    r.g.mons.remove(r.g.mons[2])    # unplugged after `_windows`, before `start`
    two = r.slots[1].win
    r.tick()
    assert not r.slots[1].opened and r.g.windows[two]["shown"] is False


@pytest.mark.parametrize("scenario", [_a_list_that_cant_say_yet_isnt_every_display_gone,
                                      _a_change_before_the_callback_goes_in_isnt_missed],
                         ids=lambda f: f.__name__.strip("_"))
def test_a_monitor_list_that_cannot_say_yet_or_changed_early_is_read_right(rig, monkeypatch, scenario):  # noqa: F811
    scenario(rig, monkeypatch)


def test_a_published_output_keeps_publishing_offscreen(rig):  # noqa: F811
    r = rig()
    pr = r.g.mons[2]
    sl = r.slots[1]
    sl.ndi, sl.publishers = "show", [object()]
    sl.tap = Offscreen(None)
    tap = sl.tap
    r.g.unplug(pr)
    r.tick()
    assert sl.publish_only and sl.drawn and sl.tap is None and sl.offscreen is not None
    assert sl.missing == ""
    r.run_for(HOLD_S + 0.1)
    assert sl.drawn and sl.offscreen is not None and tap.tex is None
    r.g.plug(pr)
    r.run_for(SETTLE_S)
    assert sl.opened and sl.tap is not None and sl.offscreen is None and not sl.publish_only


def test_only_output_1s_first_window_asks_for_alpha(rig):  # noqa: F811
    r = rig(rows={"Built-in": row(CONTROL), "TV": row("output.1"), "Projector": row("output.1")}, overlay=True)
    tv, pr = r.g.mons[1:]
    r.g.unplug(tv, pr)
    r.run_for(HOLD_S + 0.1)
    assert not r.slots[0].opened
    r.g.plug(pr)
    r.run_for(SETTLE_S)
    assert r.g.windows[r.slots[0].win]["hints"]["TRANSPARENT_FRAMEBUFFER"] is True
    r.g.plug(tv)
    r.run_for(SETTLE_S)
    assert r.g.windows[r.slots[0].also[0].win]["hints"]["TRANSPARENT_FRAMEBUFFER"] is False
    assert r.g.hints["TRANSPARENT_FRAMEBUFFER"] is False


def _a_window_that_wont_open_is_said_and_the_rest_go_on(rig, monkeypatch):  # noqa: F811
    r = rig()
    tv = r.g.mons[1]
    r.g.unplug(tv)
    r.run_for(HOLD_S + 0.1)
    r.g.fail_create = True
    r.g.plug(tv)
    r.run_for(SETTLE_S)
    assert not r.slots[0].opened and r.slots[1].opened
    assert "could not be created" in r.slots[0].missing and any("could not be created" in s for s in r.warned)
    r.g.fail_create = False
    new = Mon("Dell", (-1920, 0, 1920, 1080), 9)
    r.g.plug(new)               # the next change tries again
    r.run_for(SETTLE_S)
    assert r.slots[0].opened and r.slots[0].missing == ""


def _a_refused_window_no_row_wants_is_forgotten(how, rig, monkeypatch):  # noqa: F811
    """Its words don't stay on the slot, and nothing is tried again for the rest of the run."""
    r = rig()
    tv = r.g.mons[1]
    r.g.unplug(tv)
    r.run_for(HOLD_S + 0.1)
    r.g.fail_create = True
    r.g.plug(tv)
    r.run_for(SETTLE_S)
    assert "could not be created" in r.slots[0].missing
    if how == "its display goes":
        r.g.unplug(tv)
        r.run_for(SETTLE_S)
        assert r.slots[0].missing == "its display is not connected (TV)"
    else:
        r.store.set_target("TV", "", ["Built-in", "TV", "Projector"])
        r.tick()
        assert r.slots[0].missing == ""
    tries = []
    real = r.g.create_window
    r.g.create_window = lambda *a: (tries.append(1), real(*a))[1]
    r.run_for(REOPEN_S * 2 + 1.0)
    assert tries == []


def _a_window_that_wont_open_is_tried_every_few_seconds_with_no_change(rig, monkeypatch):  # noqa: F811
    r = rig()
    tv = r.g.mons[1]
    r.g.unplug(tv)
    r.run_for(HOLD_S + 0.1)
    r.g.fail_create = True
    tries = []
    real = r.g.create_window
    r.g.create_window = lambda *a: (tries.append(1), real(*a))[1]
    r.g.plug(tv)
    r.run_for(SETTLE_S + 12.0)
    assert 2 <= len(tries) <= 4, "not every frame: each one is a hitch"
    assert len([s for s in r.warned if "could not be created" in s]) == 1, "said once"
    r.g.fail_create = False
    r.run_for(REOPEN_S + 0.1)
    assert r.slots[0].opened and r.slots[0].missing == ""


def _a_context_that_wont_open_closes_its_window(rig, monkeypatch):  # noqa: F811
    r = rig()
    tv = r.g.mons[1]
    r.g.unplug(tv)
    r.run_for(HOLD_S + 0.1)
    r.plug.make_context = lambda: (_ for _ in ()).throw(RuntimeError("no"))
    made = set(r.g.windows)
    r.g.plug(tv)
    r.run_for(SETTLE_S)
    assert not r.slots[0].opened and set(r.g.windows) == made and "GL context" in r.slots[0].missing


REFUSED = [_a_window_that_wont_open_is_said_and_the_rest_go_on,
           partial(_a_refused_window_no_row_wants_is_forgotten, "its display goes"),
           partial(_a_refused_window_no_row_wants_is_forgotten, "its row changes"),
           _a_window_that_wont_open_is_tried_every_few_seconds_with_no_change,
           _a_context_that_wont_open_closes_its_window]
REFUSED_IDS = ["said_and_the_rest_go_on", "forgotten_when_its_display_goes", "forgotten_when_its_row_changes",
               "tried_every_few_seconds", "context_that_wont_open"]


@pytest.mark.parametrize("scenario", REFUSED, ids=REFUSED_IDS)
def test_a_window_that_will_not_open_is_said_and_retried(rig, monkeypatch, scenario):  # noqa: F811
    scenario(rig, monkeypatch)


def _boom(*a, **k):
    raise RuntimeError("the window system says no")


def _a_raise_at_any_step_costs_the_frame_nothing(where, rig, monkeypatch):  # noqa: F811
    """Through a whole unplug, hold and return with a step raising throughout: every frame, nothing
    the frame holds is dead and the loop's context is current; then, with the fault gone, the
    same job is back by itself."""
    r = rig()
    tv = r.g.mons[1]
    r.run_for(0.5)
    who, name = where.split(".") if "." in where else ("presenter", where)
    owner = {"glfw": r.g, "plug": r.plug, "pacer": r.root.pacer}.get(who)
    if owner is not None:
        monkeypatch.setattr(owner, name, _boom)
    else:
        monkeypatch.setattr(app.Presenter, "release", _boom)
    r.g.unplug(tv)
    r.run_for(HOLD_S + 0.5)
    r.g.plug(tv)
    r.run_for(SETTLE_S + 0.5)
    monkeypatch.undo()
    r.run_for(LOOK_S + SETTLE_S + REOPEN_S + 1.0)
    assert r.shown() == {"TV": 1, "Projector": 2}, r.notes
    assert r.main.win == r.slots[0].win and r.root.pacer.owner == r.slots[0].win
    assert r.g.windows[r.slots[0].win]["shown"] is True
    assert not r.plug.held, "no hidden window left over"


def _a_step_that_raises_is_said_and_the_frame_goes_on(rig, monkeypatch):  # noqa: F811
    r = rig()
    tv = r.g.mons[1]
    r.g.unplug(tv)
    monkeypatch.setattr(placement, "screens", lambda g: 1 / 0)
    r.tick()
    r.tick()
    assert len([s for s in r.warned if "ZeroDivisionError" in s]) == 1, "once"


def _a_failing_step_is_tried_once_a_second_not_every_frame(rig, monkeypatch):  # noqa: F811
    r = rig()
    calls = []
    monkeypatch.setattr(r.plug, "_control", lambda *a: (calls.append(1), _boom())[1])
    r.g.unplug(r.g.mons[1])
    r.run_for(HOLD_S + 0.1)         # the hold has run out, which asks each frame
    n = len(calls)
    r.run_for(3.0)
    assert 1 <= len(calls) - n <= 4, "about one a second"


def _a_wire_that_fails_is_told_again_next_frame(rig, monkeypatch):  # noqa: F811
    r = rig()
    r.run_for(0.5)
    win = r.slots[0].win
    good, r.plug.wired = r.plug.wired, _boom
    r.strict = False
    r.g.unplug(r.g.mons[1])
    r.run_for(HOLD_S + 0.5)
    assert win not in r.g.windows and win in r.heard
    r.plug.wired = good
    r.tick()
    assert win not in r.heard


WHERES = [
    "glfw.hide_window", "glfw.show_window", "glfw.destroy_window", "glfw.create_window", "glfw.set_window_pos",
    "glfw.swap_interval", "glfw.set_window_attrib", "glfw.window_hint",
    "plug._control", "plug._follow", "plug._strays", "plug._after", "plug._publish_follows", "plug._move_control",
    "pacer.choose", "release",
]
RAISES = [partial(_a_raise_at_any_step_costs_the_frame_nothing, w) for w in WHERES] + [
    _a_step_that_raises_is_said_and_the_frame_goes_on,
    _a_failing_step_is_tried_once_a_second_not_every_frame,
    _a_wire_that_fails_is_told_again_next_frame]
RAISE_IDS = [f"raise_at_{w}" for w in WHERES] + ["said_once", "retried_once_a_second", "wire_told_again"]


@pytest.mark.parametrize("scenario", RAISES, ids=RAISE_IDS)
def test_a_step_that_raises_is_retried_and_costs_the_rest_nothing(rig, monkeypatch, scenario):  # noqa: F811
    scenario(rig, monkeypatch)


def test_the_hold_comes_from_the_config(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HYPERSPACE_HOME", str(home))
    (home / "config.toml").write_text('[output]\nunplug_hold_s = 8\n')
    assert config.load()["output"]["unplug_hold_s"] == 8
    (home / "config.toml").write_text('[output]\nunplug_hold_s = "long"\n')
    cfg = config.load()
    assert cfg["output"]["unplug_hold_s"] == HOLD_S and any("unplug_hold_s" in n for n in cfg["notes"])


def test_a_closed_windows_spot_outlives_a_quit(rig, tmp_path):  # noqa: F811
    r = rig()
    tv = r.g.mons[1]
    r.g.set_window_pos(r.slots[0].win, 1800, 50)
    r.run_for(1.2)
    r.g.unplug(tv)
    r.tick()
    assert r.plug.away_spots()["TV"][:2] == (1800, 50), "a quit during the hold"
    r.run_for(HOLD_S + 0.1)
    assert r.plug.away_spots()["TV"][:2] == (1800, 50), "and after it"
    scr = placement.screens(r.g)
    home = tmp_path / "saved"
    home.mkdir()
    placement.save(home, None, [None], scr, {}, r.plug.away_spots())
    seen = placement.load(home)
    assert placement.spot(seen, "TV", 1)["x"] == 1800, "though no display here can show it"
    r.g.plug(tv)
    r.run_for(SETTLE_S)
    assert "TV" not in r.plug.away_spots(), "its window has it again"


def _the_wheel_over_a_window_thats_no_longer_output_1s_moves_nothing(rig, monkeypatch):  # noqa: F811
    """A return demotes the promoted window: alive, a further display, its callback still set."""
    calls: dict = {}
    monkeypatch.setattr(app, "glfw", SimpleNamespace(set_scroll_callback=lambda w, fn: calls.__setitem__(w, fn)))
    reg = dict.fromkeys(("shape.1.orientation.y", "shape.1.orientation.x", "shape.1.scale", "shape.1.position.x", "shape.1.position.y"))
    m = app.Mouse("first", reg, SimpleNamespace())
    calls["first"]("first", 0.0, 1.0)
    assert m._wheel == 1.0
    m.aim("promoted")
    calls["first"]("first", 0.0, 1.0)
    assert m._wheel == 1.0, "not output 1's now"
    calls["promoted"]("promoted", 0.0, 1.0)
    assert m._wheel == 2.0
    m.aim("first")
    calls["promoted"]("promoted", 0.0, 1.0)
    assert m._wheel == 2.0, "demoted: it's a further display"
    calls["first"]("first", 0.0, 1.0)
    assert m._wheel == 3.0
    m.aim(None)
    calls["first"]("first", 0.0, 1.0)
    assert m._wheel == 3.0


def _the_stall_watch_with_windows_coming_and_going(rig, monkeypatch):  # noqa: F811
    """A display gone isn't a stall; a picture that stopped is, and the banner's the only warning."""
    open_now = [("output 1", {"presentable": True}), ("output 2", {"presentable": False})]
    w = RenderWatch(None, limit=2.0, poll=0.0,
                    info=lambda: open_now[0][1] if open_now else {}, outputs=lambda: list(open_now))
    for t in range(4):
        w.drew(float(t))
        w.tick(float(t))
    assert any("output 2" in a for a in w.alerts()), "dark beside another: named"
    # its window closed: it starts afresh when it's back
    open_now[1:] = []
    w.drew(5.0)
    w.tick(5.0)
    assert "output 2" not in w._dark
    w.dismiss()
    open_now.append(("output 2", {"presentable": False}))
    w.drew(6.0)
    w.tick(6.0)
    assert w._dark["output 2"] == 6.0
    # no window at all: drawn is drawn
    open_now.clear()
    for t in range(7, 12):
        w.drew(float(t))
        w.tick(float(t))
    assert not w.stalled
    # the draw stops, with no window: that's a stall, and it's said
    for t in range(12, 16):
        w.tick(float(t))
    assert w.stalled


WATCHED = [_the_wheel_over_a_window_thats_no_longer_output_1s_moves_nothing,
           _the_stall_watch_with_windows_coming_and_going]


@pytest.mark.parametrize("scenario", WATCHED, ids=lambda f: f.__name__.strip("_"))
def test_input_and_watches_follow_only_live_windows(rig, monkeypatch, scenario):  # noqa: F811
    scenario(rig, monkeypatch)
