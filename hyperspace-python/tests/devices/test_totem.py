"""The totem: the first motion pad turns the shape's planes and tilts the pan, and while it is off
nothing jumps. The gyro integrates into three of the six planes, X / Y / B throw an axis into W,
A resets, and the pad's buttons are held off its rows while it drives."""

from __future__ import annotations

import math
import time
from itertools import product

import numpy as np
import pytest
from support.analyzer import engine
from support.pads_nintendo import full_report, joycon_pad
from support.poi import rig as poi_rig
from support.presses import deliver, poi_step, totem_step
from support.totem import DT, FLAT, FakePad, ShimRouter, phase, real_reports, rig

from devices._14 import (  # noqa: F401
    JOYCON,
    ROLE,
    driven,
    lane,
    node_pad,
    params_for,
    point,
    push,
    step,
    stick_rig,
)
from hyperspace import gamepad, geometry, totem
from hyperspace.control import Control
from hyperspace.devices import Context, PadDevice
from hyperspace.pads import gesture, lanes, models, nintendo
from hyperspace.pads.models import MODELS
from hyperspace.params import build_registry
from hyperspace.view import ViewState, shape_of

EDGE = models.MODELS["edge"]


def run(reg, state, pad, n, **kw):
    for _ in range(n):
        pad.frame(**kw)
        totem_step(state, pad, reg, kw.get("dt", DT))


def test_the_totem_is_off_by_default_and_never_saved():
    reg, state, _ = rig()
    assert reg["totem.on"].value is False and not state.on
    for p in reg:
        if p.group == "totem":
            assert not p.persist and not p.modulatable, p.id
    pad = FakePad()
    reg["shape.1.phase.XY"].set(0.7)
    run(reg, state, pad, 30, gyro=(0.0, 0.0, 200.0), hold=("S",))
    assert phase(reg, "XY") == pytest.approx(0.7)
    assert state.driving is None


def test_taking_over_adopts_the_phases_so_nothing_jumps():
    reg, state, _ = rig()
    reg["shape.1.phase.YZ"].set(1.0)
    reg["shape.1.phase.XW"].set(-0.5)
    reg["totem.on"].set(True)
    pad = FakePad()
    run(reg, state, pad, 5)
    assert phase(reg, "YZ") == pytest.approx(1.0) and phase(reg, "XW") == pytest.approx(-0.5)

    # the same pad back after LOST_S takes over afresh
    reg, state, _ = rig()
    reg["totem.on"].set(True)
    pad = FakePad()
    s, c = math.sin(math.radians(30)), math.cos(math.radians(30))
    for k in range(60):
        pad.frame(gyro=(0.0, 0.0, 90.0))
        totem_step(state, pad, reg, DT, "joy", now=k * DT)
    gone = 60 * DT
    reg["shape.1.phase.XY"].set(-1.0)                           # the integrator moved on meanwhile
    for _ in range(120):
        pad.frame(accel=(-s, c, 0.0))                        # ...and the pad came back tilted
    back = gone + totem.LOST_S + 0.1
    assert totem.will_drive(state, pad, "joy", now=back)
    totem_step(state, pad, reg, DT, "joy", now=back)
    assert phase(reg, "XY") == pytest.approx(-1.0, abs=1e-9)     # adopted, no jump
    assert state.note.startswith("reading joy")
    for k in range(1, 60):
        pad.frame(accel=(-s, c, 0.0))
        totem_step(state, pad, reg, DT, "joy", now=back + k * DT)
    assert reg["shape.1.position.x"].value == pytest.approx(0.0, abs=1e-3)   # re-referenced


def test_the_pads_turn_turns_one_plane_per_axis_the_right_way():
    reg, state, _ = rig()
    reg["totem.on"].set(True)
    pad = FakePad()
    run(reg, state, pad, 1)
    dps = 90.0
    run(reg, state, pad, 60, gyro=(0.0, 0.0, dps))     # 1 s about z
    want = math.radians(gesture._banded(dps))       # the dead band passes a real turn exact
    assert phase(reg, "XY") == pytest.approx(want, abs=1e-6)   # no smoothing: the turn, whole
    for other in ("XZ", "YZ", "XW", "YW", "ZW"):
        assert phase(reg, other) == pytest.approx(0.0, abs=1e-9)
    xy = phase(reg, "XY")
    # B mid-stream: the turn goes on in ZW from its own 0, XY stays put
    run(reg, state, pad, 1, gyro=(0.0, 0.0, dps), hold=("E",))
    run(reg, state, pad, 29, gyro=(0.0, 0.0, dps))
    assert phase(reg, "XY") == pytest.approx(xy, abs=1e-9)
    assert phase(reg, "ZW") == pytest.approx(math.radians(gesture._banded(dps)) * 0.5,
                                             abs=0.01)

    for w in product((False, True), repeat=3):
        live = totem.live_planes(w)
        assert len(set(live)) == 3 and set(live) <= set(totem.PLANES)
        for i, plane in enumerate(live):
            assert plane == totem.AXIS_PLANES[i][w[i]]
    assert totem.live_planes([False] * 3) == ("YZ", "XZ", "XY")
    assert totem.live_planes([True] * 3) == ("XW", "YW", "ZW")

    assert totem.PLANES == tuple(geometry.PLANE_NAMES)
    assert totem.HAT_DOWN == lanes.HAT_DOWN
    # a right-hand turn about each body axis is +AXIS_SIGN in its plane, as
    # rotate4 composes it: omega x v for a small angle
    eps = 1e-4
    for i in range(3):
        for w in (False, True):
            if w:
                continue                    # a W plane has no axis in 3-space to check against
            ang = [0.0] * 6
            ang[totem.PLANES.index(totem.plane_of(i, w))] = totem.AXIS_SIGN[i] * eps
            R = geometry.rot_matrix(ang)[:3, :3]
            omega = np.zeros(3)
            omega[i] = eps
            for v in np.eye(3):
                assert np.allclose(R @ v - v, np.cross(omega, v), atol=1e-7)


def test_x_y_b_latch_their_axis_into_w_on_the_press():
    reg, state, _ = rig()
    reg["totem.on"].set(True)
    pad = FakePad()
    run(reg, state, pad, 2)
    assert state.driving == "" and totem.readout(state) == "YZ · XZ · XY"
    run(reg, state, pad, 10, hold=("E",))             # held: one flip, not ten
    assert state.w == [False, False, True] and reg["totem.w.z"].value is True
    run(reg, state, pad, 2)
    run(reg, state, pad, 1, hold=("W", "N"))
    assert totem.readout(state) == "XW · YW · ZW"
    run(reg, state, pad, 1)
    run(reg, state, pad, 1, hold=("E",))
    assert totem.readout(state) == "XW · YW · XY"


def test_only_new_reports_turn_and_a_still_pad_does_not_drift():
    reg, state, _ = rig()
    reg["totem.on"].set(True)
    pad = FakePad()
    run(reg, state, pad, 1)
    pad.frame(gyro=(0.0, 0.0, 90.0))
    totem_step(state, pad, reg, DT)
    xy = phase(reg, "XY")
    assert xy > 0.0
    for _ in range(30):                     # no report comes: the last one's 90 deg/s stands
        totem_step(state, pad, reg, DT)
    assert phase(reg, "XY") == pytest.approx(xy, abs=1e-12)
    for _ in range(2):                      # two reports between one frame and the next
        pad.motion.step((0.0, 0.0, 90.0), FLAT, DT)
    totem_step(state, pad, reg, DT)
    want = math.radians(2 * gesture._banded(90.0) * DT)   # the band per report
    assert phase(reg, "XY") - xy == pytest.approx(want, abs=1e-9)

    # through the real reader and Pad: the motion steps once a report, so frames with no new
    # report turn nothing
    pad, reader = joycon_pad()
    t0 = time.monotonic()
    reader._take(full_report(gyro=(0, 0, 0), timer=0), t=t0)
    pad.poll(dt=DT)
    pad.motion.take_turn()
    reader._take(full_report(gyro=(0, 0, 4000), timer=3), t=t0 + 0.015)
    pad.poll(dt=DT)
    one = pad.motion.take_turn()
    assert abs(one[1]) + abs(one[2]) + abs(one[0]) > 0.0
    for _ in range(10):                      # the same report, frame after frame
        pad.poll(dt=DT)
    assert pad.motion.take_turn() == (0.0, 0.0, 0.0)
    for k in (2, 3):                         # two reports land before the next frame
        reader._take(full_report(gyro=(0, 0, 4000), timer=3 * k), t=t0 + 0.015 * k)
    pad.poll(dt=DT)
    two = pad.motion.take_turn()
    assert [b for b in two] == pytest.approx([2 * a for a in one])

    reg, state, view = rig()
    reg["totem.on"].set(True)
    pad = FakePad()
    shape_of(view).planes = [True] * 6                           # every plane spinning on its own
    run(reg, state, pad, 1)
    before = [phase(reg, n) for n in totem.PLANES]
    for _ in range(120):
        pad.frame(gyro=(1.5, -2.0, 2.5))               # a still Joy-Con's noise
        totem_step(state, pad, reg, DT)
        view.integrate(DT)                             # the host's spin, after the devices
    totem_step(state, pad, reg, DT)
    after = [phase(reg, n) for n in totem.PLANES]
    assert after == pytest.approx(before, abs=1e-9)


def test_real_joycon_bytes_hold_still_and_turn_right():
    """The owner's Joy-Con (L) over Bluetooth (a recorded tape): through the flash's calibration
    and the (L)'s axis map, as the app reads it."""
    windows, cal = real_reports()
    amap = nintendo.AXIS_MAP

    def drive(names, state=None, reg=None):
        if state is None:
            reg, state, _ = rig()
            reg["totem.on"].set(True)
        pad = FakePad()
        for name in names:
            last = None
            for t, r in windows[name]:
                f = nintendo.decode(r, "l", cal)
                if f is None:
                    continue
                dt = 0.0 if last is None else t - last
                last = t
                pad.motion.step(amap.pick(cal.gyro_dps(f.gyro), amap.gyro),
                                amap.pick(cal.accel_g(f.accel), amap.accel), dt)
                totem_step(state, pad, reg, dt)
        return reg, state

    reg, _ = drive(["still"])
    assert all(abs(phase(reg, n)) < 0.01 for n in totem.PLANES)
    reg, _ = drive(["turn right"])
    # turning right about the up axis: x toward the player, the XZ plane +
    assert phase(reg, "XZ") > 0.005    # the window is the tail of the turn: weak, but its sign
    reg, _ = drive(["flat", "right down"])
    assert reg["shape.1.position.x"].value > 0.3                 # right side down: the shape right
    reg, _ = drive(["flat", "far up"])
    assert reg["shape.1.position.y"].value < -0.3                # the far end up: the shape up


def test_a_joycons_sensors_turn_the_shape_and_move_no_position_and_an_edges_tilt_pans():
    def flung(model):
        """A tilted, flung pad of `model` under the totem."""
        reg, state, _ = rig()
        pad = FakePad()
        pad.model = model
        reg["totem.on"].set(True)
        for i in range(100):
            pad.frame(gyro=(0.0, 0.0, 90.0), accel=(2.0 * math.sin(i), 1.0, -1.0))
            totem_step(state, pad, reg, DT)
        return reg

    reg = flung(JOYCON)
    assert reg["shape.1.position.x"].value == 0.0 and reg["shape.1.position.y"].value == 0.0
    assert abs(phase(reg, "XY")) > 1.0
    reg = flung(EDGE)
    assert reg["shape.1.position.x"].value != 0.0 or reg["shape.1.position.y"].value != 0.0


def test_the_tilt_nudges_the_pan_and_off_gives_back_what_it_added():
    reg, state, _ = rig()
    reg["totem.on"].set(True)
    pad = FakePad()
    run(reg, state, pad, 30)                           # level: the reference
    assert reg["shape.1.position.x"].value == pytest.approx(0.0, abs=1e-6)
    s = math.sin(math.radians(30))
    c = math.cos(math.radians(30))
    run(reg, state, pad, 120, accel=(-s, c, 0.0))      # right side down 30 deg
    assert reg["shape.1.position.x"].value == pytest.approx(totem.PAN_PER_RAD * math.radians(30), abs=0.02)
    run(reg, state, pad, 120, accel=(0.0, c, -s))      # the far end up 30 deg
    assert reg["shape.1.position.y"].value == pytest.approx(-totem.PAN_PER_RAD * math.radians(30), abs=0.02)
    assert reg["shape.1.position.x"].value == pytest.approx(0.0, abs=0.02)
    run(reg, state, pad, 120)
    assert reg["shape.1.position.y"].value == pytest.approx(0.0, abs=0.02)
    # the pan is a relative move: someone else's pan stays under it
    reg["shape.1.position.x"].set(2.0)
    run(reg, state, pad, 120, accel=(-s, c, 0.0))
    assert reg["shape.1.position.x"].value == pytest.approx(2.0 + totem.PAN_PER_RAD * math.radians(30),
                                                      abs=0.02)

    from hyperspace.params import PAN_RANGE
    reg, state, _ = rig()
    reg["shape.1.position.x"].set(PAN_RANGE - 0.1)
    reg["totem.on"].set(True)
    pad = FakePad()
    run(reg, state, pad, 30)
    run(reg, state, pad, 120, accel=(-s, c, 0.0))           # wants +0.78: stops at the edge
    assert reg["shape.1.position.x"].value == pytest.approx(PAN_RANGE)
    assert state.pan_out[0] == pytest.approx(0.1)
    reg["totem.on"].set(False)
    assert reg["shape.1.position.x"].value == pytest.approx(PAN_RANGE - 0.1)

    reg, state, _ = rig()
    pad = FakePad()
    reg["totem.on"].set(True)
    run(reg, state, pad, 30)                                # level: the reference
    run(reg, state, pad, 120, accel=(-s, c, 0.0))           # tilted: the pan moves
    assert reg["shape.1.position.x"].value > 0.5
    for _ in range(2):
        reg["totem.on"].set(False)                          # off: the pan it added goes
        assert reg["shape.1.position.x"].value == pytest.approx(0.0, abs=1e-9)
        run(reg, state, pad, 1, accel=(-s, c, 0.0))
        reg["totem.on"].set(True)                           # on again, still tilted
        run(reg, state, pad, 120, accel=(-s, c, 0.0))
        assert reg["shape.1.position.x"].value == pytest.approx(0.0, abs=2e-3)   # gravity still settling
    run(reg, state, pad, 120)                               # levelled from the tilted reference
    assert reg["shape.1.position.x"].value < -0.5
    reg["totem.on"].set(False)
    assert reg["shape.1.position.x"].value == pytest.approx(0.0, abs=1e-9)
    assert reg["shape.1.position.y"].value == pytest.approx(0.0, abs=1e-9)


def test_a_reset_zeroes_the_pose_and_re_references():
    reg, state, view = rig()
    reg["totem.on"].set(True)
    pad = FakePad()
    run(reg, state, pad, 10)
    s, c = math.sin(math.radians(40)), math.cos(math.radians(40))
    run(reg, state, pad, 60, gyro=(50.0, -40.0, 30.0), accel=(-s, c, 0.0))
    run(reg, state, pad, 120, accel=(-s, c, 0.0))      # gravity's low-pass settles
    reg["shape.1.orientation.y"].set(0.4)
    assert reg["shape.1.position.x"].value > 0.5 and abs(phase(reg, "YZ")) > 0.3
    run(reg, state, pad, 1, accel=(-s, c, 0.0), hold=("S",))
    for n in totem.PLANES:
        assert phase(reg, n) == pytest.approx(0.0, abs=1e-9), n
    for pid in ("shape.1.position.x", "shape.1.position.y", "shape.1.orientation.y", "shape.1.orientation.x"):
        assert reg[pid].value == pytest.approx(0.0, abs=1e-9), pid
    assert np.allclose(shape_of(view).spin_matrix(), np.eye(4))
    # held where it was reset, the pad is the new level: the pan stays at 0
    run(reg, state, pad, 60, accel=(-s, c, 0.0))
    assert reg["shape.1.position.x"].value == pytest.approx(0.0, abs=1e-3)
    # D-pad down is the same reset
    run(reg, state, pad, 30, gyro=(0.0, 0.0, 60.0), accel=(-s, c, 0.0))
    assert abs(phase(reg, "XY")) > 0.3
    run(reg, state, pad, 1, accel=(-s, c, 0.0), hat=totem.HAT_DOWN)
    assert phase(reg, "XY") == pytest.approx(0.0, abs=1e-9)

    # a modulated phase's base stays 0
    reg, state, _ = rig()
    reg["totem.on"].set(True)
    pad = FakePad()
    run(reg, state, pad, 30, gyro=(0.0, 0.0, 90.0))
    xy = reg["shape.1.phase.XY"]
    for _ in range(3):                                      # a route holds XY
        xy.modulate(0.05)
        run(reg, state, pad, 1, gyro=(0.0, 0.0, 90.0))
        xy.apply()
    assert abs(xy.base) > 0.3
    reg["totem.reset"].fire()
    xy.modulate(0.05)
    xy.apply()
    assert xy.base == pytest.approx(0.0, abs=1e-9)
    assert state.ang[totem.PLANES.index("XY")] == pytest.approx(0.0, abs=1e-9)
    xy.modulate(0.05)
    run(reg, state, pad, 1)                                 # the next step keeps it at 0
    xy.apply()
    assert xy.base == pytest.approx(0.0, abs=1e-9)

    # totem.reset is camera.reset and a re-reference
    def posed():
        reg, state, view = rig()
        reg["shape.1.orientation.y"].set(0.4)
        reg["shape.1.orientation.x"].set(-0.3)
        reg["shape.1.scale"].set(2.5)
        reg["shape.1.position.x"].set(1.2)
        reg["shape.1.phase.XW"].set(0.9)
        return reg, state, view

    def snap(reg, view):
        ids = [p.id for p in reg if p.group == "camera" or p.id.startswith("shape.1.phase.")]
        return {i: reg[i].value for i in ids}, shape_of(view).spin_matrix().tolist()

    a_reg, a_state, a_view = posed()
    a_reg["totem.on"].set(True)
    pad = FakePad()
    run(a_reg, a_state, pad, 5)
    a_state.ref = (0.1, 0.2)
    a_reg["totem.reset"].fire()
    b_reg, _, b_view = posed()
    b_reg["shape.1.reset"].fire()
    assert snap(a_reg, a_view) == snap(b_reg, b_view)
    assert a_state.ref is None and a_state.ang == [0.0] * 6 and a_state.pan_out == [0.0, 0.0]

    # the stick click under the totem: the real road, `totem.step` writes the phases, the row's
    # `camera.reset` zeroes them, and nothing may leave them there for the frame to draw
    reg, router, pad, dev = stick_rig()
    reg["totem.on"].set(True)
    pad.frame()
    dev.act(router)
    reg.totem.ang[0] = 1.0
    pad.frame()
    dev.act(router)
    phase_id = f"shape.1.phase.{totem.PLANES[0]}"
    assert reg[phase_id].value == pytest.approx(1.0)
    reg["shape.1.scale"].set(2.0)
    pad.frame(hold=("LSTICK",))
    dev.act(router)
    assert reg["shape.1.scale"].value == 1.0, "the reset ran"
    assert reg[phase_id].value == pytest.approx(1.0), "this frame's picture keeps the rotation"
    assert reg.totem.ang[0] == pytest.approx(1.0)


def test_a_pad_gone_quiet_lets_the_totem_go():
    from hyperspace import ui_pad
    from hyperspace.surface import gamepads
    reg, state, _ = rig()
    reg["totem.on"].set(True)
    a, b = FakePad(), FakePad()
    a.frame()
    totem_step(state, a, reg, DT, "pad", now=10.0)
    assert state.driving == "pad" and totem.reading(state, now=10.1) == "pad"
    b.frame(gyro=(0.0, 0.0, 90.0))
    totem_step(state, b, reg, DT, "p2", now=10.2)           # "pad" still heard: held
    assert state.driving == "pad" and phase(reg, "XY") == pytest.approx(0.0)
    # "pad"'s device is gone (no `act` steps it any more)
    assert totem.reading(state, now=10.0 + totem.LOST_S + 0.1) is None
    state.seen = time.monotonic() - 1.0        # as the header's clock sees it
    assert ui_pad.totem_word(gamepads.totem_state(reg))[0].endswith("(no pad)")
    state.seen = 10.0
    totem_step(state, b, reg, DT, "p2", now=10.0 + totem.LOST_S + 0.1)
    assert state.driving == "p2" and state.note.startswith("reading p2")
    b.frame()
    totem_step(state, b, reg, DT, "p2")                     # on the clock the header reads
    assert not ui_pad.totem_word(gamepads.totem_state(reg))[0].endswith("(no pad)")

    # with no other pad to take over, the pan is given back
    reg, state, _ = rig()
    reg["totem.on"].set(True)
    a = FakePad()
    s, c = math.sin(math.radians(30)), math.cos(math.radians(30))
    for k in range(30):
        a.frame()
        totem_step(state, a, reg, DT, "pad", now=k * DT)
    for k in range(30, 150):
        a.frame(accel=(-s, c, 0.0))
        totem_step(state, a, reg, DT, "pad", now=k * DT)
    assert reg["shape.1.position.x"].value > 0.5
    b = FakePad()
    b.on = False                                            # another device, no live pad
    totem_step(state, b, reg, DT, "p2", now=150 * DT + totem.LOST_S + 0.1)
    assert state.driving is None
    assert reg["shape.1.position.x"].value == pytest.approx(0.0, abs=1e-9)


def test_the_buttons_the_totem_uses_are_held_off_that_pads_rows(node_pad):  # noqa: F811
    reg, _, _ = rig()
    dev = PadDevice("pad", {}, Context(reg=reg), io=FakePad())
    dev.io.frame(gyro=(0.0, 0.0, 120.0))
    dev._dt = DT
    router = ShimRouter(reg)
    reg["shape.1.phase.XY"].set(0.25)
    dev.act(router)
    assert "skip" not in router.calls[-1]                # off: the rows as ever
    assert phase(reg, "XY") == pytest.approx(0.25)
    reg["totem.on"].set(True)
    for _ in range(10):
        dev.io.frame(gyro=(0.0, 0.0, 120.0))
        dev.act(router)
    assert router.calls[-1]["skip"] == totem.SKIP
    assert phase(reg, "XY") > 0.25 + 0.1
    reg["totem.on"].set(False)
    dev.act(router)
    assert "skip" not in router.calls[-1]

    from hyperspace.routing import Binding, Bindings, Router
    view = ViewState()
    audio, _ = engine()
    reg = build_registry(view, Control(audio), audio, None)
    table = Bindings([Binding("pad:S", "shape.1.faces", "toggle"),
                      Binding("pad:LB", "shape.1.lines", "toggle")])
    router = Router(reg, table)
    pad = FakePad()
    pad.buttons_named["LB"] = gamepad.LB
    faces, lines = reg["shape.1.faces"].value, reg["shape.1.lines"].value
    pad.frame(hold=("S", "LB"))
    deliver(router, pad, skip=totem.SKIP)
    assert reg["shape.1.faces"].value == faces            # A: the totem's
    assert reg["shape.1.lines"].value != lines            # LB: its row as ever

    _, _, call = driven("rest", totem_on=True)
    skip = call["skip"]
    assert {"pad:E", "pad:W", "pad:N"} <= skip and "pad:S" not in skip

    from hyperspace.routing import HOLD_S
    reg, _, _ = rig()
    router = Router(reg, Bindings([Binding("pad:S", "shape.1.reset", "hold")]))
    reg["shape.1.orientation.y"].set(0.4)
    pad = FakePad()
    pad.frame(hold=("S",))
    deliver(router, pad, now=0.0)                            # the press: timing starts
    pad.frame(hold=("S",))
    deliver(router, pad, now=0.1, skip=totem.SKIP)           # the totem takes the pad mid-press
    pad.frame(hold=("S",))
    deliver(router, pad, now=HOLD_S + 1.0)                   # ...and lets go, A still down
    assert reg["shape.1.orientation.y"].value == pytest.approx(0.4)
    pad.frame()
    deliver(router, pad, now=HOLD_S + 1.1)                   # a fresh press holds as ever
    pad.frame(hold=("S",))
    deliver(router, pad, now=HOLD_S + 1.2)
    pad.frame(hold=("S",))
    deliver(router, pad, now=2 * HOLD_S + 1.3)
    assert reg["shape.1.orientation.y"].value == pytest.approx(0.0)

    # with the totem on, a Joy-Con's stick row is free for a route
    p = node_pad(MODELS["joycon-l"])
    reg = p.one.reg
    if "totem.on" not in reg:
        totem.register(reg, totem.TotemState())
    reg["totem.on"].set(True)
    reg.totem.driving = ROLE
    pid = point(p, *params_for(p.one, 1))[0]
    q = reg[pid]
    q.set_norm(0.5)
    assert p.pad.quiet_stick(MODELS["joycon-l"], reg, p.one.router) == frozenset()
    p.pad._totem = lambda _io, _reg, _hand: {}             # (no sensors on this stand-in)
    for _ in range(3):
        step(p, push(lx=1.0))
    assert q.eff_norm == pytest.approx(1.0, abs=1e-6)


def test_with_the_totem_on_the_stick_leaves_the_camera_and_a_pad_not_holding_it_is_heard():
    reg, _, _ = driven("stick right", totem_on=True)
    assert reg["shape.1.orientation.y"].base == pytest.approx(0.0, abs=1e-9)
    reg, _, _ = driven("stick up", totem_on=True)
    assert reg["shape.1.orientation.x"].base == pytest.approx(0.0, abs=1e-9)

    reg, router, pad, dev = stick_rig()
    reg["totem.on"].set(True)
    reg.totem.driving, reg.totem.seen = "another", math.inf     # another pad holds it
    pad.frame()
    dev.act(router)
    assert math.isnan(lane(router))                             # the device: quiet
    reg.totem.driving = dev.role
    pad.frame()
    dev.act(router)
    assert lane(router) == 1.0


def test_the_totem_and_the_poi_share_the_pad():
    m = gesture.Motion()
    m.take_turn("poi")
    m.add_turn((10.0, 0.0, 0.0))
    m.add_turn((5.0, 1.0, 0.0))
    assert m.take_turn() == (15.0, 1.0, 0.0)            # the totem's
    assert m.take_turn("poi") == (15.0, 1.0, 0.0)       # the poi's, the same degrees
    assert m.take_turn("poi") == (0.0, 0.0, 0.0)

    reg, state, _ = poi_rig()
    tstate = reg.totem
    pad = FakePad()
    reg["totem.on"].set(True)
    reg["poi.on"].set(True)
    tipped = (math.sin(0.4), math.cos(0.4), 0.0)       # right side down: tilt-pan would go right
    for _ in range(60):
        pad.frame(gyro=(0.0, 0.0, 90.0), accel=tipped)
        poi_step(state, pad, reg, DT)
        totem_step(tstate, pad, reg, DT)
    assert tstate.pan_out == [0.0, 0.0]
    assert abs(reg["shape.1.phase.XY"].value) > 0.3
    want = state.pan_home[0] + state.offset()[0]        # the poi's, held to the screen
    got = reg["shape.1.position.x"].value
    assert got == pytest.approx(min(state.box[0], max(-state.box[0], want)), abs=1e-6)

    reg, state, _ = poi_rig()
    dev = PadDevice("pad", {}, Context(reg=reg), io=FakePad())
    dev._dt = DT
    router = ShimRouter(reg)
    reg["shape.1.position.x"].set(0.7)
    reg["poi.on"].set(True)
    reg["totem.on"].set(True)
    for _ in range(30):
        dev.io.frame()
        dev.act(router)
    dev.io.frame(hold=("S",))
    dev.act(router)                                    # the totem's reset zeroes the pan
    for _ in range(30):
        dev.io.frame()
        dev.act(router)
    x, y = reg["shape.1.position.x"].value, reg["shape.1.position.y"].value
    assert x == pytest.approx(0.0, abs=1e-6)          # home is now 0, the weight under it
    assert y == pytest.approx(state.length, rel=0.05)
