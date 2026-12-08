# ruff: noqa: F811 — `stacks` is the fixture of undo._1, taken as each test's argument
"""What makes no step: performers, round-off, an idle app, unwatched and unpersisted
params, and changes seen without a write mark."""

import math

import numpy as np
import pytest
from support.analyzer import hold
from support.undo import SETTLE, boot, frames, labels, settle
from support.undo_stacks import go as go_stacks

from hyperspace import params, undo, writes
from hyperspace.params import CHASE_PARAM
from hyperspace.routing import Binding
from hyperspace.undo import SETTLE_S
from hyperspace.view import shape_of
from undo._1 import BRIGHT, press, stacks  # noqa: F401


@pytest.fixture()
def rig(tmp_path):
    return boot(tmp_path / "home")


@pytest.mark.slow
def test_a_performer_moving_makes_no_step(rig):
    """A hand on `shape.1.speed` — a param whose base moves in its last bits
    when a performer takes it — entering, moving for
    120 frames and leaving: the stack stays empty. So does an LFO."""
    rig.table.set_routes([Binding("hand:0", "shape.1.speed", "position", 1.0),
                          Binding("lfo:0", "shape.1.bright", "push", 0.4)])
    rig.undo.clear()
    speed = rig.reg["shape.1.speed"]
    speed.set(0.3)
    rig.undo.clear()
    base = speed.base
    seen = []

    def hand(t):
        v = np.full(22, np.nan)
        v[0] = 0.5 + 0.5 * math.sin(t * 5.0)
        return v

    frames(rig, 10)                                    # no hand yet
    for _ in range(120):                               # in the box, moving
        frames(rig, hand=hand)
        seen.append(shape_of(rig.view).speed)
    frames(rig, 40)                                    # gone: the base shows again
    assert max(seen) - min(seen) > 0.5                 # it really performed
    assert speed.base == pytest.approx(base, rel=1e-9)
    assert rig.undo.stack == [] and rig.undo.redos == []
    # …while a setter under the hand is a step, like any other
    for _ in range(5):
        frames(rig, hand=hand)
    speed.set_norm(0.8)
    for _ in range(SETTLE):
        frames(rig, hand=hand)
    assert len(rig.undo.stack) == 1 and labels(rig)[0].startswith(speed.label)


def test_a_change_within_the_tolerance_makes_no_step_and_opens_nothing(stacks):
    """A performer's last-bits round-off, under `REL_TOL`, makes no step."""
    press(stacks)
    p = stacks.one.reg[BRIGHT]
    p.set(p.base * (1.0 + undo.REL_TOL / 10))
    go_stacks(stacks)
    assert stacks.one.undo.latched and stacks.one.undo.stack == []


def test_alike_is_exact_but_for_float_round_off():
    """`undo.alike`: nested dicts, tuples and lists, floats within
    REL_TOL / ABS_TOL, everything else exactly."""
    a = ({"shape.1.speed": 0.3, "x": [1, "a", (2.0, True)]}, '[{"t": 0.3}]')
    b = ({"shape.1.speed": 0.29999999999859905, "x": [1, "a", (2.0, True)]}, '[{"t": 0.3}]')
    assert undo.alike(a, b) and a != b
    assert not undo.alike(a, ({**b[0], "shape.1.speed": 0.3001}, b[1]))
    assert not undo.alike(a, (b[0], '[{"t": 0.29999999999859905}]'))   # text is exact
    assert not undo.alike(a, ({**b[0], "y": 0}, b[1]))                  # a key more
    assert not undo.alike({"x": [1, 2]}, {"x": [1, 2, 3]})
    assert not undo.alike({"x": [1, 2]}, {"x": (1, 2)}) and not undo.alike(0.0, 1e-9)
    assert undo.alike(float("nan"), float("nan")) and undo.alike(None, None)
    # a whole number written in a file is a number like any other
    assert undo.alike({"shape.1.scale": 1}, {"shape.1.scale": 0.9999999999999998})
    assert not undo.alike({"shape.1.scale": 1}, {"shape.1.scale": 0.999999})
    assert not undo.alike(True, 0.9999999999999998) and not undo.alike(10**400, 1e308)


@pytest.mark.slow
def test_the_clock_and_integrated_state_are_not_watched(rig):
    """`rot.phase.*` advancing, a tap burst, the panel's page and the
    output's fullscreen switch: none is a step."""
    reg = rig.reg
    rig.deck.lfos.set([1])
    for pid in ("shape.1.phase.XY", "tempo.bpm", "tempo.nudge", "ui.page", "ui.panel",
                "output.fullscreen", "output.monitor", "band.select", "band.sel.thr",
                "preset.select", "band.preset", "band.ctl.0.thr", "desk.shift", "audio.mic",
                "edit.undo"):
        assert pid in reg and not undo.watched(reg[pid]), pid
    hold(rig.deck)                                      # a patch holding the analyzer node
    params.declare_nodes(reg, "hands", ["hands.1"])     # a hands node the graph holds
    for pid in ("shape.1.bright", "band.analyzer.gain", "hands.smooth", "hands.1.on",
                "hands.mirror", "output.bg", "shape.1.orientation.y", "band.analyzer.0.thr",
                "macro.1", "lfo.1.rate"):
        assert undo.watched(reg[pid]), pid
    reg["shape.1.rate.XY"].set(0.5)
    reg["shape.1.rotate"].set(True)
    settle(rig)
    rig.undo.clear()
    ang, bpm = list(shape_of(rig.view).ang), reg["tempo.bpm"].base
    for _ in range(5):                                 # a burst at 100 BPM
        reg["tempo.tap"].fire()
        frames(rig, 36)
    reg["ui.page"].set(3)
    reg["output.fullscreen"].set(True)
    reg["band.select"].set(2)
    settle(rig)
    assert shape_of(rig.view).ang != ang and reg["tempo.bpm"].base != bpm
    assert rig.undo.stack == []


def routed(r, pid="shape.1.bright"):
    """A hand axis pushing `pid` as the real router drives it. `out` is its
    reading (rests at 0.5); the frame loop feeds it."""
    for row in r.table.routes_to(pid):
        r.table.remove(row)
    r.table.add(Binding("hand:0", pid, "push", 1.0, rest=0.5))
    r.out_value = [0.5]
    settle_with(r)
    r.undo.clear()
    return r.reg[pid]


def feed(r):
    return lambda _t: [r.out_value[0]] * 16


def go(r, n=1):
    frames(r, n, hand=feed(r))


def settle_with(r):
    go(r, int(SETTLE_S * 60) + 5)


def test_a_turn_row_commits_with_no_step(rig):
    """`rot.phase.*` is no base to undo (the pose): a route on it commits and
    stays, and costs the stack nothing."""
    p = routed(rig, "shape.1.phase.XY")
    rig.out_value[0] = 0.6
    go(rig, 2)
    rig.reg[CHASE_PARAM].set(True)
    go(rig, 2)
    rig.reg[CHASE_PARAM].set(False)
    shown = p.value
    rig.out_value[0] = 0.5
    shape_of(rig.view).rate[0] = 0.0
    assert labels(rig) == []
    go(rig, 2)
    assert p.base == pytest.approx(shown, abs=0.05)


class _Box(writes.Observed):
    """An object whose attributes a param reads as write cells."""


def _box(**values) -> _Box:
    box = _Box()
    for name, v in values.items():
        setattr(box, name, v)
    return box


def test_a_change_with_no_write_mark_is_still_seen(rig, undo_oracle):
    """A frame with no write mark skips the fingerprint, and yet no change is missed: a
    macro and a param declared again over a new object are read all the same and make a
    step, an enum whose choices are worked out is read every frame (the oracle stays
    silent), and a base moved with no mark at all is reported through the oracle."""
    reg, table = rig.reg, rig.table

    def declare(box):
        """A param of the look's on `box.level`, a write cell."""
        if "test.level" in reg:
            reg.remove("test.level")
        get, put = writes.cell(box, "level")
        assert hasattr(get, "cell")
        return reg.continuous("test.level", "Level", get, put, group="view")

    declare(_box(level=0.2))
    table.set_macros({"macro.1": {"subs": [{"base": "shape.1.bright", "from": 0.0, "to": 1.0}]}},
                      reg)
    settle(rig)
    rig.undo.clear()

    table.macros["macro.1"].subs[0].hi = 0.5           # a plain field: nothing marks
    settle(rig)
    assert len(rig.undo.stack) == 1
    rig.undo.clear()

    declare(_box(level=0.7))                           # a new object, nothing written
    settle(rig)
    assert len(rig.undo.stack) == 1 and labels(rig)[0].startswith("Level")
    rig.undo.clear()

    # an enum on a write cell, held by a route: its base is a position along the
    # choices, so more choices move it for a frame and nothing marks; the stack reads
    # it all the same, and the choice the object holds stands, no step
    names = ["one", "two", "three", "four", "five"]
    get, put = writes.cell(_box(mode=2), "mode")
    assert hasattr(get, "cell")
    reg.enum("test.mode", "Mode", get, put, lambda: list(names), group="view")
    mode = routed(rig, "test.mode")
    assert mode.modulated and mode.base == 2
    names += ["six", "seven", "eight", "nine"]
    assert mode.base == 4
    settle_with(rig)
    assert undo_oracle == [] and mode.base == 2 and rig.undo.stack == []
    for row in table.routes_to("test.mode"):
        table.remove(row)
    settle(rig)
    rig.undo.clear()

    # an unmarked change of a base the stack does not read every frame is the oracle's
    vars(shape_of(rig.view))["bright"] = shape_of(rig.view).bright * 0.5
    frames(rig)
    assert undo_oracle and undo_oracle[0].startswith("shape.1.bright: ")
    undo_oracle.clear()
