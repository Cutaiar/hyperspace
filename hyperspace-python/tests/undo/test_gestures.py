# ruff: noqa: F811 — `stacks` is the fixture of undo._1, taken as each test's argument
"""One step is one gesture, whoever wrote it: it opens on the first change, stays open
while changes keep coming and closes after the settle time."""

import math

import pytest
from support.faces_view import copies_of
from support.loadable import have_instances
from support.undo import DT, SETTLE, boot, cc, frames, labels, settle

from hyperspace import routing, undo
from hyperspace.params import Param
from undo._1 import BRIGHT, change, press, stacks  # noqa: F401


@pytest.fixture()
def rig(tmp_path):
    return boot(tmp_path / "home")


def test_a_slider_drag_is_one_step_and_undo_sets_only_that_param(rig, monkeypatch):
    """Many base writes inside the settle time are one step, named from
    the difference; the restore calls `Param.set` on that one param."""
    p = rig.reg["shape.1.bright"]
    was = p.base
    for k in range(20):                                # a drag: a write a frame
        p.set(was + 0.02 * (k + 1))
        frames(rig)
    assert len(rig.undo.stack) == 1                    # open already: Ctrl+Z works at once
    settle(rig)
    assert labels(rig) == [f"{p.label} {p.fmt(was)} → {p.fmt(p.base)}"]
    now = p.base
    written: list[str] = []
    real = Param.set
    with monkeypatch.context() as m:
        m.setattr(Param, "set", lambda self, v: (written.append(self.id), real(self, v))[1])
        assert rig.undo.undo() is True
    assert written == ["shape.1.bright"] and p.base == was
    assert rig.undo.status == f"undid {p.label} {p.fmt(was)} → {p.fmt(now)}"
    assert rig.undo.stack == [] and len(rig.undo.redos) == 1
    # a toggle and a typed value are one step each, too
    frames(rig, undo.ABSORB_FRAMES + 1)                # the restore's own frames
    rig.reg["shape.1.points"].toggle()
    settle(rig)
    rig.reg["shape.1.speed"].set(0.77)
    settle(rig)
    assert len(rig.undo.stack) == 2 and labels(rig)[0].startswith(rig.reg["shape.1.points"].label)


def test_a_knob_turn_on_the_desk_is_one_step(rig):
    """CC messages through `MidiIO` over injected ports: a sweep of a
    patch-layer knob is one step, and undo puts the value back."""
    row = next(b for b in rig.table.active()
               if b.kind == "cc" and b.op == "abs" and b.feedback == "ring"
               and b.layer == "preset" and undo.watched(rig.reg[b.target]))
    p = rig.reg[row.target]
    was = p.base
    start = round(p.norm * 127)
    sweep = list(range(start, 128))[:24] if start < 100 else list(range(start, 0, -1))[:24]
    for v in sweep:
        rig.inp.queue.append(cc(row.number, v, row.channel or 0))
        frames(rig)
    assert p.base != was
    settle(rig)
    assert len(rig.undo.stack) == 1 and labels(rig)[0].startswith(p.label)
    rig.undo.undo()
    assert p.base == pytest.approx(was)


def test_a_pause_longer_than_the_settle_time_makes_a_second_step(rig):
    """`SETTLE_S` is the boundary: a pause under it is the same gesture,
    one over it ends the step."""
    p = rig.reg["shape.1.bright"]
    was = p.base
    short = math.floor(undo.SETTLE_S / DT) - 3
    p.set(was + 0.1)
    frames(rig, short)                                 # held still, under the settle time
    p.set(was + 0.2)
    frames(rig)
    assert len(rig.undo.stack) == 1
    frames(rig, SETTLE)                                # …and now over it
    p.set(was + 0.3)
    settle(rig)
    assert len(rig.undo.stack) == 2
    rig.undo.undo()
    assert p.base == pytest.approx(was + 0.2)
    rig.undo.undo()
    assert p.base == was


def _smoothed(rig, seconds=routing.SLEW_MAX_S):
    """Knob smoothing on, the adapter on the rig's clock, the stack empty;
    returns a patch-layer ring knob's row and its param."""
    rig.midi.clock = lambda: rig.t
    rig.reg["desk.slew"].set(seconds)
    settle(rig)
    rig.undo.clear()
    row = next(b for b in rig.table.active()
               if b.kind == "cc" and b.op == "abs" and b.feedback == "ring"
               and b.layer == "preset" and undo.watched(rig.reg[b.target])
               and not rig.reg[b.target].integer)
    return row, rig.reg[row.target]


@pytest.mark.slow
def test_a_gliding_knob_turn_is_one_step(rig):
    """At the longest glide (250 ms) with the tick running: a sweep, then a
    slow turn (a CC every 50 ms, each glide still in flight when the next
    message comes), are one step each — the glide's own writes after the
    hand stops never close the step early or open a second one — labelled
    with the landed value; undo puts back the value before the turn."""
    row, p = _smoothed(rig)
    assert undo.watched(rig.reg["desk.slew"])       # the setting itself is a step of its own
    for every in (1, 3):
        was, was_text = p.base, p.text()
        start = round(p.norm * 127)
        sweep = (list(range(start + 1, 128))[:24] if start < 100
                 else list(range(start - 1, 0, -1))[:24])
        for v in sweep:
            rig.inp.queue.append(cc(row.number, v, row.channel or 0))
            frames(rig, every)
        assert p.id in rig.midi._slews and labels(rig) == [""]     # still arriving, still open
        frames(rig, math.ceil(routing.SLEW_MAX_S / DT) + 1)
        assert p.id not in rig.midi._slews
        landed = p.base
        p.set_norm(sweep[-1] / 127)
        assert p.base == landed                     # where smoothing-off rests
        settle(rig)
        assert labels(rig) == [f"{p.label} {was_text} → {p.text()}"]
        rig.undo.undo()
        assert p.base == pytest.approx(was)
        frames(rig, 30)                             # and nothing glides on afterwards
        assert p.base == pytest.approx(was)
        settle(rig)
        rig.undo.clear()


def test_an_undo_during_a_glide_holds_the_earlier_value(rig):
    """⌘Z while a value is still arriving: the earlier value is put back,
    the glide sees a write that is not its own and stops, and the value
    holds through the next polls. A redo returns to where the glide had
    got to, not to where the knob was heading."""
    row, p = _smoothed(rig)
    was = p.base
    far = 0 if p.norm > 0.5 else 127
    rig.inp.queue.append(cc(row.number, far, row.channel or 0))
    frames(rig, 5)
    mid = p.base
    assert p.id in rig.midi._slews and mid != was
    assert rig.undo.undo()
    assert p.base == pytest.approx(was)
    frames(rig, 40)
    assert p.base == pytest.approx(was) and not rig.midi._slews
    assert rig.undo.redo()
    frames(rig, 40)
    assert p.base == pytest.approx(mid) and not rig.midi._slews
    assert p.norm != pytest.approx(far / 127, abs=0.05)


def test_the_desk_glide_can_never_outlast_the_settle_time(rig):
    """One knob turn is one undo step. The glide writes for up to
    `desk.slew` after the hand stops, so its maximum stays under the
    settle time by more than a slow (100 ms) frame, and the param cannot
    be set past it."""
    assert routing.SLEW_MAX_S <= undo.SETTLE_S - 0.1
    assert 0.0 < routing.SLEW_DEFAULT_S <= routing.SLEW_MAX_S
    slew = rig.reg["desk.slew"]
    assert (slew.lo, slew.hi) == (0.0, routing.SLEW_MAX_S)
    slew.set(undo.SETTLE_S * 2)
    assert rig.table.slew == routing.SLEW_MAX_S


def test_a_count_taken_to_zero_is_one_step_and_comes_back(rig):
    """The instance count reaches 0 (nothing drawn) from the slider's left end as
    one step; Ctrl+Z, the `edit.undo` trigger, brings it back and redo takes it again."""
    have_instances(rig)        # an instancing node copies the shape: its count is a param
    settle(rig)
    rig.undo.clear()
    p = rig.reg["instances.1.count"]
    settle(rig)
    was = copies_of(rig.view).count
    assert was >= 1 and labels(rig) == []
    p.set_norm(0.0)
    settle(rig)
    assert copies_of(rig.view).count == 0
    assert len(rig.undo.stack) == 1
    rig.reg["edit.undo"].fire()
    frames(rig, 5)
    assert copies_of(rig.view).count == was and rig.undo.stack == []
    rig.reg["edit.redo"].fire()
    frames(rig, 5)
    assert copies_of(rig.view).count == 0



@pytest.mark.parametrize("pid", [BRIGHT, "shape.1.speed"])
def test_an_edit_the_tick_has_not_seen_is_taken_back_by_the_press(stacks, pid):
    """The press brings the watcher up to date first: an edit in the frame of the press
    opens the latch and goes back, as it always has."""
    p = stacks.one.reg[pid]
    was = p.base
    change(stacks.one.reg, pid)
    press(stacks)
    assert p.base == was
