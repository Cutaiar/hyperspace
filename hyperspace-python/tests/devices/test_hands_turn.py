# ruff: noqa: F811 — `app` is taken from support.hands_turn as each test's argument
"""A turn row on a room lane, clutched by its grab: turning, wrapping, cuts, undo steps,
re-pointing and saving.

Tape-driven through the real route path: hand poses as a real tape file, played through
`TapeSource` and `HandsIO`, the fist read from the skeleton's curls, the rows run by
`Router.modulate`.
"""

from __future__ import annotations

import json
import math
from contextlib import contextmanager
from itertools import pairwise

import pytest
from support.hands import make_app
from support.hands_room import FPS, lane, pose
from support.hands_turn import (  # noqa: F401
    GRAB,
    PITCH,
    SETTLE_FRAMES,
    YAW,
    Run,
    app,
    closing,
    fist,
    turn_rows,
)
from support.ui_shell import build_rig
from support.undo import boot, settle

from hyperspace import graphview, learn, ui_routing, undo
from hyperspace.deck import Deck
from hyperspace.hands import core as hc
from hyperspace.hands import room as R
from hyperspace.motion import DEFAULT_ROUTE_FEEL
from hyperspace.routing import TURN_GRACE_S, TURN_OP, Binding, Bindings, is_meta_row, whole_circle
from hyperspace.surface.rows import op_cells

LONG_OPEN = round((TURN_GRACE_S + 0.1) * FPS)        # long enough to be another closure


def opened(**kw):
    return (pose(**kw), False)


def opening(**kw):
    return [opened(**kw)] * SETTLE_FRAMES


def steps_of(seq):
    """Each frame's move, shortest way round."""
    return [R.wrap(b - a) for a, b in pairwise(seq)]


def fresh(tmp_path, name):
    """Another host half in its own directory, with the turn row and the camera at rest."""
    d = tmp_path / name
    d.mkdir()
    a = make_app(d)
    turn_rows(a.table)
    a.reg["shape.1.orientation.y"].set(0.0)
    a.reg["shape.1.orientation.x"].set(0.0)
    return a


@contextmanager
def deck_at(home):
    """The app's own deck over `home`, its `Undo` installed as app.main does."""
    r = boot(home)
    turn_rows(r.table)
    r.reg["shape.1.orientation.y"].set(0.0)
    settle(r)
    was = undo.installed()
    undo.install(r.undo)
    r.undo.tick(r.t)
    try:
        yield r
    finally:
        undo.install(was)


@pytest.fixture()
def deck(tmp_path):
    with deck_at(tmp_path / "home") as r:
        yield r


def _turns(r):
    return [s.label for s in r.undo.stack if s.label == "turn"]


# ------------------------------------------------------------ the clutch

def test_a_closed_fist_turns_the_camera_one_for_one_and_it_stays(app, tmp_path):
    script = closing() + [fist(yaw=float(k)) for k in range(31)] + opening(yaw=30.0)
    r = Run(app, tmp_path, script)
    assert r.yaw[-1] == pytest.approx(30.0, abs=0.2)
    assert r.value[-1] == pytest.approx(r.yaw[-1])       # the base: nothing rides on it
    assert not app.reg["shape.1.orientation.y"].modulated

    for n, (depth, want) in enumerate([(1.0, 30.0), (-1.0, -30.0), (0.5, 15.0)]):
        a = fresh(tmp_path, f"depth{n}")
        turn_rows(a.table, Binding(YAW, "shape.1.orientation.y", TURN_OP, depth, when=GRAB))
        r = Run(a, tmp_path, closing() + [fist(yaw=float(k)) for k in range(31)])
        assert r.yaw[-1] == pytest.approx(want, abs=0.2)

    a = fresh(tmp_path, "clamped")
    bright = a.reg["shape.1.bright"]
    bright.set_norm(0.9)
    start = bright.norm
    a.table.add(Binding(YAW, "shape.1.bright", TURN_OP, when=GRAB))
    Run(a, tmp_path, closing() + [fist(yaw=float(k)) for k in range(91)], target="shape.1.bright")
    assert start < bright.norm <= 1.0 and bright.norm == pytest.approx(1.0)


def test_closing_and_reopening_the_clutch_never_jumps(app, tmp_path):
    script = (closing() + [fist(yaw=float(k)) for k in range(31)] + opening(yaw=30.0)
              + [opened(yaw=30.0 - k) for k in range(61)]           # swings to −30°, free
              + closing(yaw=-30.0)
              + [fist(yaw=-30.0 + k) for k in range(21)])           # another 20°
    r = Run(app, tmp_path, script)
    k_open = len(closing()) + 31 + len(opening())
    assert r.yaw[k_open] == pytest.approx(30.0, abs=0.3)
    assert all(v == pytest.approx(r.yaw[k_open]) for v in r.yaw[k_open:k_open + 61])
    assert r.yaw[-1] == pytest.approx(50.0, abs=0.4)             # 30 + 20, not the palm's −10
    assert max(abs(s) for s in steps_of(r.yaw)) < 1.01           # never more than the palm's 1°

    a = fresh(tmp_path, "angle")
    r = Run(a, tmp_path, opening(yaw=120.0) + closing(yaw=120.0))
    assert all(v == pytest.approx(0.0, abs=1e-6) for v in r.yaw)

    a = fresh(tmp_path, "lost")
    script = (closing() + [fist(yaw=float(k)) for k in range(31)]
              + [None] * 30                                       # gone, mid-clutch
              + closing(yaw=-60.0)                                # back, elsewhere, still a fist
              + [fist(yaw=-60.0 + k) for k in range(11)])
    r = Run(a, tmp_path, script)
    gone = len(closing()) + 31
    assert r.yaw[gone - 1] == pytest.approx(30.0, abs=0.2)
    assert all(v == pytest.approx(r.yaw[gone - 1]) for v in r.yaw[gone:gone + 30])
    assert r.value[gone + 5] == pytest.approx(r.yaw[gone - 1])    # holds: does not go to a base
    assert r.yaw[-1] == pytest.approx(40.0, abs=0.3)
    assert all(abs(s) < 1.01 for s in steps_of(r.yaw))


def test_the_turn_wraps_the_shortest_way_across_both_seams(app, tmp_path):
    app.reg["shape.1.orientation.y"].set(math.radians(175.0))
    script = closing() + [fist(yaw=float(k)) for k in range(21)]
    r = Run(app, tmp_path, script)
    assert R.wrap(r.yaw[-1] - 195.0) == pytest.approx(0.0, abs=0.3)
    assert all(abs(s) < 1.01 for s in steps_of(r.yaw))
    assert -180.0 <= r.yaw[-1] < 180.0

    a = fresh(tmp_path, "palm")
    script = closing(yaw=170.0) + [fist(yaw=170.0 + k) for k in range(21)]     # through ±180°
    r = Run(a, tmp_path, script)
    lanes = lane(r.run, "right.room.yaw")
    assert max(lanes) - min(lanes) > 0.9                         # the lane did step across
    assert all(abs(s) < 1.01 for s in steps_of(r.yaw))
    assert r.yaw[-1] == pytest.approx(20.0, abs=0.3)

    # at depth 1 a wrapping target would hide a linear difference (a whole throw wraps to
    # nothing); off 1 the seam shows whether it is read as a turn
    for n, depth in enumerate([0.5, -0.5]):
        a = fresh(tmp_path, f"depth{n}")
        turn_rows(a.table, Binding(YAW, "shape.1.orientation.y", TURN_OP, depth, when=GRAB))
        r = Run(a, tmp_path, closing(yaw=170.0) + [fist(yaw=170.0 + k) for k in range(21)])
        assert all(abs(s) < 0.51 for s in steps_of(r.yaw))
        assert r.yaw[-1] == pytest.approx(20.0 * depth, abs=0.3)

    a = fresh(tmp_path, "whole")
    script = closing() + [fist(yaw=k * 2.0) for k in range(361)]         # 720°
    r = Run(a, tmp_path, script)
    assert R.wrap(r.yaw[-1]) == pytest.approx(0.0, abs=0.5)
    assert sum(steps_of(r.yaw)) == pytest.approx(720.0, abs=0.5)


def test_the_pole_cone_and_the_box_keep_the_camera_from_sweeping(app, tmp_path):
    # about 9° off vertical, never in the cone: `atan2` swings most of half a turn in a few
    # frames, each step short of a flip
    def over(k):
        # the fingers' tilt from vertical: 9° to the side, sliding front to back
        a, b = math.radians(9.0), math.radians(k - 30.0)
        z = (math.sin(a), math.cos(a) * math.cos(b), math.cos(a) * math.sin(b))
        return z

    def palm(k):
        back = over(k)
        up = (back[0], -back[2], back[1])
        d = sum(u * v for u, v in zip(up, back))
        up = tuple(u - d * v for u, v in zip(up, back))
        n = math.sqrt(sum(u * u for u in up))
        normal = tuple(-u / n for u in up)
        return (normal, tuple(-v for v in back))

    script = [(palm(0), True)] * SETTLE_FRAMES + [(palm(k), True) for k in range(61)]
    r = Run(app, tmp_path, script)
    yaw = lane(r.run, "right.room.yaw")
    live = [v for v in yaw if not math.isnan(v)]
    assert any(math.isnan(v) for v in yaw)                      # it went blind
    assert live
    moved = max(abs(v) for v in r.yaw)
    assert moved < 45.0       # outside the zone its real yaw, inside POLE_SWING_DEG; not ~160°

    # up to vertical, twisted there, back down: the yaw the hand left the cone with is no
    # turn of it, so the lane restarts and the camera does not step
    a = fresh(tmp_path, "twist")
    climb = [fist(yaw=10.0, pitch=2.0 * k) for k in range(46)]             # to 90°
    twist = [fist(yaw=10.0, pitch=90.0, roll=2.0 * k) for k in range(31)]  # 60° about the fingers
    # the same palm seen from outside the cone: yaw 70° (Ry·Rx·Rz at pitch 90 is yaw + roll)
    down = [fist(yaw=70.0, pitch=90.0 - 2.0 * k) for k in range(31)]
    r = Run(a, tmp_path, closing(yaw=10.0) + climb + twist + down)
    assert max(abs(s) for s in steps_of(r.yaw)) < 2.0
    lanes = lane(r.run, "right.room.yaw")
    assert any(math.isnan(v) for v in lanes)                     # blind until away from the pole
    assert sum(math.isnan(v) for v in lanes) <= 8

    a = fresh(tmp_path, "box")
    cal = tmp_path / "calibration.json"
    cal.write_text(json.dumps({"schema": hc.CAL_SCHEMA, "axes": {},
                               "box": {"x": [-500.0, 0.0], "y": None, "z": None}}))
    r = Run(a, tmp_path, closing() + [fist(yaw=float(k)) for k in range(30)], cal=cal)
    assert r.run.io.box is not None
    assert all(v == 0.0 for v in r.yaw)


def test_a_turn_row_is_dormant_without_a_gate_a_circle_or_a_wrapping_target(app, tmp_path):
    # no gate: it would never stop acting
    turn_rows(app.table, Binding(YAW, "shape.1.orientation.y", TURN_OP))
    r = Run(app, tmp_path, [opened(yaw=float(k)) for k in range(31)])
    assert all(v == 0.0 for v in r.yaw)

    # a linear lane has no shortest way: 0.1 to 0.8 is not −0.3
    for n, source in enumerate(["hand:right.x", "hand:right.yaw", "hands:gap"]):
        a = fresh(tmp_path, f"source{n}")
        turn_rows(a.table, Binding(source, "shape.1.orientation.y", TURN_OP, when=GRAB))
        r = Run(a, tmp_path, closing() + [fist(yaw=float(k), pitch=k / 2.0) for k in range(31)])
        assert all(v == 0.0 for v in r.yaw), source

    # an enum: no turn, no error
    a = fresh(tmp_path, "enum")
    a.table.add(Binding(YAW, "shape.1.form", TURN_OP, when=GRAB))
    v = a.reg["shape.1.form"].value
    Run(a, tmp_path, closing() + [fist(yaw=float(k)) for k in range(31)])
    assert a.reg["shape.1.form"].value == v

    # a feel on the row is not read: the turn is the same without a spring
    a = fresh(tmp_path, "feel")
    turn_rows(a.table,
               Binding(YAW, "shape.1.orientation.y", TURN_OP, when=GRAB, motion=DEFAULT_ROUTE_FEEL))
    r = Run(a, tmp_path, closing(yaw=170.0) + [fist(yaw=170.0 + k) for k in range(21)])
    assert all(abs(s) < 171.0 for s in steps_of(r.yaw[len(closing()) + 1:]))
    assert r.yaw[-1] == pytest.approx(20.0, abs=0.3)


def test_the_clutch_acts_from_the_debounced_grab(app, tmp_path):
    closed = []
    script = [fist(yaw=float(k)) for k in range(30)]
    r = Run(app, tmp_path, script,
            each=lambda io, k: closed.append(io.lanes()[io.layout.grab["right"]]))
    first = closed.index(1.0)
    assert 0 < first < 15
    assert all(v == 0.0 for v in r.yaw[:first + 1])              # its first frame only reads
    assert r.yaw[-1] == pytest.approx(29.0 - first, abs=0.3)


# ------------------------------------------------------------ undo

@pytest.mark.slow
def test_one_clutch_closure_is_one_undo_step(tmp_path):
    with deck_at(tmp_path / "home1") as d:
        script = (closing() + [fist(yaw=float(k)) for k in range(31)] + opening(yaw=30.0)
                  + [opened(yaw=30.0)] * LONG_OPEN
                  + closing(yaw=30.0) + [fist(yaw=30.0 + k) for k in range(21)]
                  + opening(yaw=50.0) + [opened(yaw=50.0)] * LONG_OPEN)
        before = len(d.undo.stack)
        Run(d, tmp_path, script, steps=d.undo)
        assert _turns(d) == ["turn", "turn"]
        assert len(d.undo.stack) == before + 2
        yaw = d.reg["shape.1.orientation.y"]
        assert math.degrees(yaw.base) == pytest.approx(50.0, abs=0.5)
        d.undo.undo()
        assert math.degrees(yaw.base) == pytest.approx(30.0, abs=0.5)
        d.undo.undo()
        assert math.degrees(yaw.base) == pytest.approx(0.0, abs=1e-3)
        d.undo.redo()
        assert math.degrees(yaw.base) == pytest.approx(30.0, abs=0.5)

    with deck_at(tmp_path / "home2") as d:
        still = [fist(yaw=15.0)] * round(FPS * (undo.SETTLE_S + 0.3))
        script = (closing() + [fist(yaw=k / 2.0) for k in range(31)] + still
                  + [fist(yaw=15.0 + k / 2.0) for k in range(31)] + opening(yaw=30.0)
                  + [opened(yaw=30.0)] * LONG_OPEN)
        Run(d, tmp_path, script, steps=d.undo)
        assert _turns(d) == ["turn"]

    # each a frame with no hand, the grab's debounce coming back after it: the row forgets
    # each time (no jump), and the closure is one step
    with deck_at(tmp_path / "home3") as d:
        script = closing()
        a = 0.0
        for _ in range(20):
            script = script + [None] + closing(yaw=a) + [fist(yaw=a + k) for k in range(3)]
            a += 2.0
        script += opening(yaw=a) + [opened(yaw=a)] * LONG_OPEN
        Run(d, tmp_path, script, steps=d.undo)
        assert _turns(d) == ["turn"]

    with deck_at(tmp_path / "home4") as d:
        turn_rows(d.table, Binding(YAW, "shape.1.orientation.y", TURN_OP, when=GRAB),
                   Binding(PITCH, "shape.1.orientation.x", TURN_OP, when=GRAB))
        settle(d)
        d.undo.tick(d.t)
        script = (closing() + [fist(yaw=float(k), pitch=k / 2.0) for k in range(21)]
                  + opening(yaw=20.0, pitch=10.0) + [opened(yaw=20.0, pitch=10.0)] * LONG_OPEN)
        Run(d, tmp_path, script, steps=d.undo)
        assert _turns(d) == ["turn"]

    with deck_at(tmp_path / "home5") as d:
        Run(d, tmp_path, closing() * 2 + opening() + [opened()] * LONG_OPEN, steps=d.undo)
        assert _turns(d) == []
        assert d.undo._kept is None

    with deck_at(tmp_path / "home6") as d:
        script = (closing() + [fist(yaw=float(k)) for k in range(21)] + [None] * LONG_OPEN
                  + closing(yaw=20.0) + [fist(yaw=20.0 + k) for k in range(11)]
                  + opening(yaw=30.0) + [opened(yaw=30.0)] * LONG_OPEN)
        Run(d, tmp_path, script, steps=d.undo)
        assert _turns(d) == ["turn", "turn"]


@pytest.mark.slow
def test_an_undo_or_load_under_a_closed_fist_cuts_the_turn_until_it_opens(tmp_path):
    # the undo is not fought: a closed hand does not run on from what was put back, and the
    # next closure turns again, from there
    with deck_at(tmp_path / "home1") as d:
        n = len(closing()) + 31

        def each(io, k):
            if k == n:
                d.undo.undo()

        script = (closing() + [fist(yaw=float(k)) for k in range(31)]
                  + [fist(yaw=30.0 + k) for k in range(30)]                # still turning
                  + opening(yaw=60.0) + [opened(yaw=60.0)] * LONG_OPEN
                  + closing(yaw=60.0) + [fist(yaw=60.0 + k) for k in range(11)]
                  + opening(yaw=70.0) + [opened(yaw=70.0)] * LONG_OPEN)
        r = Run(d, tmp_path, script, steps=d.undo, each=each)
        assert r.yaw[n + 1] == pytest.approx(0.0, abs=1e-3)
        assert all(v == pytest.approx(0.0, abs=1e-3) for v in r.yaw[n + 1:n + 30])
        assert r.yaw[-1] == pytest.approx(10.0, abs=0.3)
        assert _turns(d) == ["turn"]                                  # the second
        assert len(d.undo.redos) == 0                                   # a new edit clears redo

    # undo mid-turn, then a one-frame dropout, and the fist comes back still closed: the
    # turn stays cut, and the next real closure turns from what was put back
    with deck_at(tmp_path / "home2") as d:
        n = len(closing()) + 11
        back = n + 5

        def each(io, k):
            if k == n:
                d.undo.undo()

        fists = [fist(yaw=float(k)) for k in range(21)]
        script = (closing() + fists + [None] + closing(yaw=20.0)
                  + [fist(yaw=20.0 + k) for k in range(21)])
        total = len(script)
        script += (opening(yaw=40.0) + [opened(yaw=40.0)] * LONG_OPEN
                   + closing(yaw=40.0) + [fist(yaw=40.0 + k) for k in range(11)]
                   + opening(yaw=50.0) + [opened(yaw=50.0)] * LONG_OPEN)
        r = Run(d, tmp_path, script, steps=d.undo, each=each)
        assert all(v == pytest.approx(0.0, abs=1e-3) for v in r.yaw[back:total])
        assert r.yaw[-1] == pytest.approx(10.0, abs=0.5)

    # the cut clears after the same grace with the hand gone: the next closure turns
    with deck_at(tmp_path / "home3") as d:
        n = len(closing()) + 11

        def each(io, k):
            if k == n:
                d.undo.undo()

        script = (closing() + [fist(yaw=float(k)) for k in range(21)] + [None] * LONG_OPEN
                  + closing(yaw=20.0) + [fist(yaw=20.0 + k) for k in range(11)]
                  + opening(yaw=30.0) + [opened(yaw=30.0)] * LONG_OPEN)
        r = Run(d, tmp_path, script, steps=d.undo, each=each)
        assert r.yaw[-1] == pytest.approx(10.0, abs=0.5)

    # undo with both rows acting: the clutched row, once its fist has opened and closed,
    # turns again while the other, never let go, stays cut
    with deck_at(tmp_path / "home4") as d:
        turn_rows(d.table, Binding(YAW, "shape.1.orientation.y", TURN_OP, when="hand:right.present"),
                   Binding(PITCH, "shape.1.orientation.x", TURN_OP, when=GRAB))
        settle(d)
        d.undo.tick(d.t)
        n = len(closing()) + 11

        def each(io, k):
            if k == n:
                d.undo.undo()

        pitch = d.reg["shape.1.orientation.x"]
        pitch.set(0.0)
        script = (closing() + [fist(yaw=float(k), pitch=float(k)) for k in range(21)]
                  + opening(yaw=20.0, pitch=20.0) + [opened(yaw=20.0, pitch=20.0)] * LONG_OPEN
                  + closing(yaw=20.0, pitch=20.0)
                  + [fist(yaw=20.0 + k, pitch=20.0 + k) for k in range(11)])
        r = Run(d, tmp_path, script, steps=d.undo, each=each)
        assert math.degrees(pitch.base) == pytest.approx(10.0, abs=0.5)
        assert r.yaw[-1] == pytest.approx(r.yaw[n + 1], abs=1e-6)

    # a load with the fist closed cuts the new patch's row until the fist opens
    with deck_at(tmp_path / "home5") as d:
        d.loaded_patch.save_as("ORBIT")
        n = len(closing()) + 11

        def each(io, k):
            if k == n:
                assert d.loaded_patch.load("ORBIT") == []

        script = (closing() + [fist(yaw=float(k)) for k in range(31)]
                  + opening(yaw=30.0) + [opened(yaw=30.0)] * LONG_OPEN
                  + closing(yaw=30.0) + [fist(yaw=30.0 + k) for k in range(11)]
                  + opening(yaw=40.0) + [opened(yaw=40.0)] * LONG_OPEN)
        r = Run(d, tmp_path, script, steps=d.undo, each=each)
        assert r.yaw[-1] == pytest.approx(10.0, abs=0.5)         # 0 at the load; only the last 10°


def test_a_base_chase_keeps_its_own_step_around_a_turn(tmp_path):
    # the chase keeps its step; the turn lands in it, and a fist ends no verb
    with deck_at(tmp_path / "home1") as d:
        assert d.reg.base_chase(True, steps=d.undo)
        script = (closing() + [fist(yaw=float(k)) for k in range(21)]
                  + opening(yaw=20.0) + [opened(yaw=20.0)] * LONG_OPEN)
        r = Run(d, tmp_path, script, steps=d.undo)
        assert d.reg.chasing
        assert r.yaw[-1] == pytest.approx(20.0, abs=0.3)
        assert _turns(d) == []
        d.reg.base_chase(False)
        d.undo.undo()
        assert math.degrees(d.reg["shape.1.orientation.y"].base) == pytest.approx(0.0, abs=1e-3)

    with deck_at(tmp_path / "home2") as d:
        n = len(closing()) + 11
        k_open = len(closing()) + 21 + len(opening()) + LONG_OPEN

        def each(io, k):
            if k == n:
                assert d.reg.base_chase(True, steps=d.undo)
            if k > k_open:
                assert d.reg.chasing                     # the fist opening let it be

        script = (closing() + [fist(yaw=float(k)) for k in range(21)]
                  + opening(yaw=20.0) + [opened(yaw=20.0)] * (LONG_OPEN + 3))
        r = Run(d, tmp_path, script, steps=d.undo, each=each)
        assert r.yaw[-1] == pytest.approx(r.yaw[n], abs=1e-6)        # cut from the press
        assert d.reg.chasing and d.undo._kept is not None
        assert _turns(d) == ["turn"]                            # its own, closed by the press
        d.reg.base_chase(False)
        assert d.undo._kept is None

def test_a_turn_acts_on_its_own_deck_and_its_own_undo(tmp_path):
    with deck_at(tmp_path / "home1") as d:
        beside = Deck.beside(d.deck)
        other = beside.reg["shape.1.orientation.y"]
        was = other.base
        Run(d, tmp_path,
            closing() + [fist(yaw=float(k)) for k in range(31)] + opening(yaw=30.0),
            steps=d.undo)
        assert math.degrees(d.reg["shape.1.orientation.y"].base) == pytest.approx(30.0, abs=0.3)
        assert other.base == was and not beside.undo.stack

    with deck_at(tmp_path / "home2") as d:
        (tmp_path / "elsewhere").mkdir()
        elsewhere = make_app(tmp_path / "elsewhere")
        turn_rows(elsewhere.table)
        before = len(d.undo.stack)
        Run(elsewhere, tmp_path,
            closing() + [fist(yaw=float(k)) for k in range(21)] + opening(yaw=20.0))
        assert len(d.undo.stack) == before
        assert d.undo._kept is None

    (tmp_path / "uninstalled").mkdir()
    # deck B's `Undo`, found by its registry, one step a closure; and installing another
    # deck mid-closure changes nothing for it
    a = make_app(tmp_path / "uninstalled")
    turn_rows(a.table)
    a.reg["shape.1.orientation.y"].set(0.0)
    steps = undo.Undo(a.reg, a.table)
    was = undo.installed()
    (tmp_path / "other").mkdir()
    other = make_app(tmp_path / "other")
    other_steps = undo.Undo(other.reg, other.table)
    undo.install(other_steps)
    n = len(closing()) + 11

    def each(io, k):
        if k == n:
            undo.install(steps)
        if k == n + 5:
            steps.undo()

    try:
        script = (closing() + [fist(yaw=float(k)) for k in range(31)]
                  + opening(yaw=30.0) + [opened(yaw=30.0)] * LONG_OPEN
                  + closing(yaw=30.0) + [fist(yaw=30.0 + k) for k in range(11)]
                  + opening(yaw=40.0) + [opened(yaw=40.0)] * LONG_OPEN)
        r = Run(a, tmp_path, script, steps=steps, each=each)
    finally:
        undo.install(was)
    assert r.yaw[n + 6] == pytest.approx(0.0, abs=1e-3)          # the undo stood, no running on
    assert r.yaw[-1] == pytest.approx(10.0, abs=0.5)
    assert other_steps.stack == []
    assert undo.watching(a.reg) is steps and undo.watching(other.reg) is other_steps


# ------------------------------------------------------------ the row

def test_a_disabled_turn_row_turns_nothing_and_a_new_one_starts_afresh(app, tmp_path):
    row = app.table.owner("shape.1.orientation.y")
    row.enabled = False
    r = Run(app, tmp_path, closing() + [fist(yaw=float(k)) for k in range(31)])
    assert all(v == 0.0 for v in r.yaw)

    # a row added anew starts afresh: a fist closing at an angle does not jump the camera
    turn_rows(app.table)
    r = Run(app, tmp_path, opening(yaw=120.0) + closing(yaw=120.0)
            + [fist(yaw=120.0 + k) for k in range(11)])
    assert all(abs(s) < 1.01 for s in steps_of(r.yaw))
    assert r.yaw[-1] == pytest.approx(10.0, abs=0.3)


def test_a_room_lane_lands_as_a_turn_on_a_wrapping_target_else_as_the_fader(app):
    row = learn.row_for(YAW, app.reg["shape.1.orientation.y"])
    assert (row.op, row.value, row.when, row.motion) == (TURN_OP, 1.0, GRAB, None)
    named = learn.row_for(YAW, app.reg["shape.1.orientation.y"], "hand:right.pinch.index")
    assert named.when == "hand:right.pinch.index"
    left = learn.row_for("hand:left.room.pitch", app.reg["shape.1.orientation.x"])
    assert left.when == "hand:left.grab"

    row = learn.row_for(YAW, app.reg["shape.1.bright"])
    assert (row.op, row.value, row.when, row.motion) == ("position", 1.0, None, None)


def _plain_row_keeps_what_it_was(app, tmp_path):
    app.table.add(Binding("lane@analyzer:0", "shape.1.bright", "push", 0.3))
    row = app.table.owner("shape.1.bright")
    learn.move_route(app.table, app.reg, row, source="lane@analyzer:1")
    assert (row.op, row.value) == ("push", 0.3)


def _room_row_onto_a_wrapping_target(app, tmp_path):
    app.table.add(Binding(PITCH, "shape.1.bright", "position"))
    row = app.table.owner("shape.1.bright")
    learn.move_route(app.table, app.reg, row, target="shape.1.orientation.x")
    assert (row.op, row.when) == (TURN_OP, GRAB)


def _turn_onto_a_clamped_target(app, tmp_path):
    row = app.table.owner("shape.1.orientation.y")
    learn.move_route(app.table, app.reg, row, target="shape.1.bright")
    assert (row.op, row.value, row.when, row.motion) == ("position", 1.0, None, None)


def _turn_onto_a_linear_source(app, tmp_path):
    row = app.table.owner("shape.1.orientation.y")
    learn.move_route(app.table, app.reg, row, source="lane@analyzer:0")
    want = learn.row_for("lane@analyzer:0", app.reg["shape.1.orientation.y"])
    assert (row.op, row.value, row.when) == (want.op, want.value, None)
    assert row.op != TURN_OP


def _turn_onto_the_other_hand(app, tmp_path):
    row = app.table.owner("shape.1.orientation.y")
    row.value = -1.0
    learn.move_route(app.table, app.reg, row, source="hand:left.room.yaw")
    assert (row.op, row.when, row.value) == (TURN_OP, "hand:left.grab", -1.0)


def _a_picked_gate_stays(app, tmp_path):
    row = app.table.owner("shape.1.orientation.y")
    row.when = "hand:right.pinch.index"
    learn.move_route(app.table, app.reg, row, source="hand:left.room.yaw")
    assert row.when == "hand:right.pinch.index"


def _flip(row: Binding) -> None:
    """The op chip's click on a wrapping target: the op it offers, tuned in."""
    Bindings([row]).tune(row, **op_cells(row, ui_routing.next_op(row.op, True,
                                                                 whole_circle(row.source))))


def _flipping_to_turn_and_back(app, tmp_path):
    row = Binding(YAW, "shape.1.orientation.y", "position", motion=DEFAULT_ROUTE_FEEL)
    _flip(row)
    assert (row.op, row.when, row.motion) == (TURN_OP, GRAB, None)
    _flip(row)
    assert row.op == "position" and row.motion is None          # no stale spring back
    assert row.when is None                                     # the clutch it landed with
    chosen = Binding(YAW, "shape.1.orientation.y", "position", when="hand:right.pinch.index")
    _flip(chosen)
    assert chosen.when == "hand:right.pinch.index"
    _flip(chosen)
    assert (chosen.op, chosen.when) == ("position", "hand:right.pinch.index")


def _a_graph_cable_move(app, tmp_path):
    with build_rig(tmp_path) as rig:
        table, reg = rig.router.table, rig.reg
        for b in list(table.bindings):
            if b.target in ("shape.1.orientation.y", "shape.1.bright"):
                table.remove(b)
        table.add(Binding(YAW, "shape.1.orientation.y", TURN_OP, when=GRAB))
        row = table.owner("shape.1.orientation.y")
        view = graphview.build(table, reg, rig.router, None, None, None)
        e = graphview.Edit(table, reg, rig.router, view)
        # refused: nothing about the row moves, its op and clutch least of all
        assert isinstance(e.move("mod:shape.1.orientation.y", "mod:no.such.param"), graphview.Refusal)
        assert (row.target, row.op, row.when) == ("shape.1.orientation.y", TURN_OP, GRAB)
        got = e.move("mod:shape.1.orientation.y", "mod:shape.1.bright")
        assert not isinstance(got, graphview.Refusal), got
        assert row.target == "shape.1.bright" and (row.op, row.when) == ("position", None)


@pytest.mark.parametrize("case", [
    _plain_row_keeps_what_it_was, _room_row_onto_a_wrapping_target,
    _turn_onto_a_clamped_target, _turn_onto_a_linear_source, _turn_onto_the_other_hand,
    _a_picked_gate_stays, _flipping_to_turn_and_back, _a_graph_cable_move])
def test_re_pointing_a_row_lands_what_its_new_ends_call_for(app, tmp_path, case):
    case(app, tmp_path)


# ------------------------------------------------------------ saved and held

def test_a_saved_patch_carries_the_turn_row_and_the_turned_camera(deck, tmp_path):
    row = deck.table.owner("shape.1.orientation.y")
    assert not is_meta_row(row)
    assert row.to_json()["op"] == TURN_OP and row.to_json()["when"] == GRAB
    assert Binding.from_json(row.to_json()) == row
    assert '"turn"' not in deck.table.dumps()

    script = closing() + [fist(yaw=float(k)) for k in range(31)] + opening(yaw=30.0)
    Run(deck, tmp_path, script, steps=deck.undo)
    path = deck.loaded_patch.save_as("ORBIT")
    doc = json.loads(path.read_text())
    assert doc["schema"].endswith("/28")                  # the newest schema
    assert doc["values"]["shape.1.orientation.y"] == pytest.approx(math.radians(30.0), abs=0.01)
    assert {"source": YAW, "target": "shape.1.orientation.y", "op": TURN_OP, "when": GRAB}.items() <= next(
        r for r in doc["routes"] if r["target"] == "shape.1.orientation.y").items()
    deck.reg["shape.1.orientation.y"].set(0.0)
    turn_rows(deck.table, Binding(PITCH, "shape.1.orientation.x", "position"))
    assert deck.loaded_patch.load("ORBIT") == []
    assert deck.table.owner("shape.1.orientation.y").op == TURN_OP
    assert deck.reg["shape.1.orientation.y"].base == pytest.approx(math.radians(30.0), abs=0.01)
