"""The poi: off by default; on, the shape is a weight on a string from the pad's handle, written as
home + offset onto camera.pan and shape.1.scale, held to what the frame shows and its depth within
an octave each way, stepped at a fixed STEP_S whatever the frame rate. A Joy-Con gives no
position."""

from __future__ import annotations

import importlib.util
import math
import sys
from pathlib import Path

import pytest
from support.poi import circle, on, rig, run
from support.presses import poi_step
from support.totem import DT, FakePad, ShimRouter, real_reports

from hyperspace import geometry, poi, totem
from hyperspace.devices import Context, PadDevice
from hyperspace.pads import lanes, models, nintendo
from hyperspace.view import DEFAULT_CAMERA, CameraState, Orbit

ROOT = Path(__file__).resolve().parents[2]
TAPE = ROOT / "tests" / "fixtures" / "pads" / "joycon-poi-excerpt.jsonl"
FINDINGS = ROOT / "docs" / "plans" / "assets" / "46-joycon" / "joycon-findings.json"


def pan(reg):
    return reg["shape.1.position.x"].value, reg["shape.1.position.y"].value


def reach(state):
    """How far the weight is from the wrist, across the screen."""
    return math.hypot(state.ball[0] - state.wrist[0], state.ball[1] - state.wrist[1])


def carry(reg, state, pad, metres, seconds=1.0, axis=0, dt=DT):
    """The pad carried `metres` along a world axis in `seconds`, held level: a push one way for
    half the time, the other way for the rest (a triangle of speed, starting and ending still)."""
    a_mps2 = 4.0 * metres / seconds ** 2
    half = int(seconds / dt / 2)
    for sign in (1.0, -1.0):
        for _ in range(half):
            push = [0.0, 0.0, 0.0]
            push[axis] = sign * a_mps2 / poi.G_MPS2
            pad.frame(accel=(push[0], 1.0 + push[1], push[2]), dt=dt)
            poi_step(state, pad, reg, dt)


def shove(reg, state, pad, seconds=2.0, axis=0, g=0.5, dt=DT):
    """A push one way only, rising and falling: the farthest the wrist, the weight and the pan got
    along `axis` (the sign of `g`)."""
    n = int(seconds / dt)
    far = [0.0, 0.0, 0.0]
    sign = 1.0 if g >= 0 else -1.0
    for i in range(n):
        push = [0.0, 0.0, 0.0]
        push[axis] = g * (1.0 - math.cos(2.0 * math.pi * (i + 0.5) / n)) / 2.0
        pad.frame(accel=(push[0], 1.0 + push[1], push[2]), dt=dt)
        poi_step(state, pad, reg, dt)
        p = pan(reg)
        far = [max(far[0], sign * state.wrist[axis]), max(far[1], sign * state.ball[axis]),
               max(far[2], sign * p[axis]) if axis < 2 else far[2]]
    return far


def _tool():
    if "poi_probe" in sys.modules:
        return sys.modules["poi_probe"]
    spec = importlib.util.spec_from_file_location("poi_probe", ROOT / "tools" / "poi_probe.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["poi_probe"] = mod
    spec.loader.exec_module(mod)
    return mod


def _frames(**dials):
    return _tool().frames(TAPE, FINDINGS, dials)


def test_the_poi_is_off_by_default_and_never_saved():
    reg, state, _ = rig()
    assert not state.on and reg["poi.on"].value is False
    for pid in ("poi.on", "poi.weight", "poi.length", "poi.spring", "poi.gravity",
                "poi.drag", "poi.hand", "poi.depth", "poi.reset"):
        p = reg[pid]
        assert not p.persist and not p.modulatable and p.group == "poi", pid
    pad = FakePad()
    reg["shape.1.position.x"].set(0.4)
    run(reg, state, pad, 30, gyro=(200.0, 0.0, 200.0))
    assert pan(reg) == (pytest.approx(0.4), pytest.approx(0.0))
    assert state.driving is None


def test_a_still_pad_hangs_the_shape_under_the_handle_and_it_does_not_creep():
    reg, state, _ = rig()
    pad = FakePad()
    on(reg, state, pad, settle=120)
    x, y = pan(reg)
    sag = state.weight * poi.G_WORLD / state.stiffness()
    assert x == pytest.approx(0.0, abs=1e-6)
    assert y == pytest.approx(state.length + sag, rel=0.02)       # pan.y is down
    assert reg["shape.1.scale"].value == pytest.approx(1.0, abs=1e-3)
    before = list(state.ball)
    run(reg, state, pad, 600)                                     # ten seconds still
    assert math.dist(before, state.ball) < 1e-3

    # a still pad whose attitude is a few degrees off reads a little of gravity as a push; still,
    # its velocity is zeroed: the hand holds
    reg, state, _ = rig()
    pad = FakePad()
    on(reg, state, pad)
    off = math.radians(3.0)
    run(reg, state, pad, 600, accel=(math.sin(off), math.cos(off), 0.0))
    assert math.hypot(*state.wrist) < 0.05

    # fast swings with no travel (the pad turning about itself, not carried) leave the hand where
    # it was, and held still after, nothing creeps
    reg, state, _ = rig()
    pad = FakePad()
    on(reg, state, pad)
    circle(reg, state, pad, 4.0, f=1.5, amp=600.0)
    after = list(state.wrist)
    assert math.hypot(*after) < 0.3
    truth = pad.truth
    for _ in range(300):                                  # held still where it ended
        truth.frame(pad, (0.0, 0.0, 0.0), DT)
        poi_step(state, pad, reg, DT)
    assert math.dist(state.wrist, after) < 0.05

    # the owner's Joy-Con (L) over Bluetooth, as the app reads it: lying still, the weight hangs
    # and does not wander
    windows, cal = real_reports()
    amap = nintendo.AXIS_MAP
    reg, state, _ = rig()
    reg["poi.on"].set(True)
    pad = FakePad()
    ys = []
    last = None
    for t, r in windows["still"]:
        f = nintendo.decode(r, "l", cal)
        if f is None:
            continue
        dt = 0.0 if last is None else t - last
        last = t
        pad.motion.step(amap.pick(cal.gyro_dps(f.gyro), amap.gyro),
                        amap.pick(cal.accel_g(f.accel), amap.accel), dt)
        poi_step(state, pad, reg, dt)
        ys.append(pan(reg))
    assert len(ys) > 20
    tail = ys[len(ys) // 2:]
    assert max(abs(x) for x, _ in tail) < 0.05
    assert all(abs(y - state.length) < 0.1 for _, y in tail)


def test_bad_or_stale_readings_push_nothing():
    # a pad at rest off 1 g settles on what it reads, and a second one does too
    for rest in (0.93, 1.07, 1.15):
        reg, state, _ = rig()
        pad = FakePad()
        reg["poi.on"].set(True)
        run(reg, state, pad, 600, accel=(0.0, rest, 0.0))
        assert math.hypot(*state.wrist) < 1e-6
        assert pan(reg)[0] == pytest.approx(0.0, abs=1e-6)
        poi.reset(state)                                           # A, or another pad
        run(reg, state, pad, 600, accel=(0.0, 1.0, 0.0))
        assert math.hypot(*state.wrist) < 1e-6
        assert pan(reg)[0] == pytest.approx(0.0, abs=1e-6)

    # a stalled pad's last accel is not integrated on and on
    reg, state, _ = rig()
    pad = FakePad()
    on(reg, state, pad)
    pad.frame(accel=(0.5, 1.0, 0.0))
    poi_step(state, pad, reg, DT)
    v = list(state.wrist_v)
    for _ in range(60):                      # the same reading, frame after frame
        poi_step(state, pad, reg, DT)
    assert math.hypot(*state.wrist_v) <= math.hypot(*v) + 0.5 * poi.STALL_S * poi.G_WORLD

    # sensor samples with no gravity in them push nothing and settle nothing
    reg, state, _ = rig()
    pad = FakePad()
    reg["poi.on"].set(True)
    run(reg, state, pad, 90, accel=(0.0, 0.0, 0.0))
    assert not state.settled and state.wrist == [0.0, 0.0, 0.0]
    tipped = (math.sin(0.3), math.cos(0.3), 0.0)
    run(reg, state, pad, 60, accel=tipped)                         # gravity arrives: settled from it
    assert state.settled
    assert poi._apply_t(state.att, [0.0, 1.0, 0.0]) == pytest.approx(list(tipped), abs=0.02)
    assert math.hypot(*state.wrist) < 0.05
    before = list(state.wrist)
    run(reg, state, pad, 30, accel=(0.0, 0.0, 0.0))                # a glitch mid-run: ignored
    assert state.wrist == pytest.approx(before, abs=1e-6)

    # over 3 g it is the push of a swing, not a stalled pad: it pushes, and nothing stops
    reg, state, _ = rig()
    pad = FakePad()
    on(reg, state, pad)
    state.wrist_v = [1.0, 0.0, 0.0]
    for _ in range(8):
        pad.frame(accel=(4.0, 1.0, 0.0), dt=DT)
        poi_step(state, pad, reg, DT)
    assert state.wrist_v[0] > 1.0


def test_the_string_hangs_and_swings_by_its_dials():
    def hang(**dials):
        reg, state, _ = rig(**dials)
        pad = FakePad()
        on(reg, state, pad, settle=600)
        return -state.ball[1]            # the string's own: the box holds the shape, not it
    assert hang(length=2.0) == pytest.approx(2 * hang(length=1.0), rel=0.05)
    stiff, soft = hang(spring=0.0), hang(spring=0.8)
    assert soft > stiff + 0.1
    light, heavy = hang(spring=0.6, weight=0.1), hang(spring=0.6, weight=1.0)
    assert heavy > light + 0.1

    reg, state, _ = rig()
    pad = FakePad()
    on(reg, state, pad)
    seen_x, peak = [], 0.0
    for k in range(10):
        circle(reg, state, pad, 0.5, t0=k * 0.5)
        seen_x.append(pan(reg)[0])
        peak = max(peak, reach(state))
    assert peak > 0.8 * state.length                  # out to the string's length
    assert peak <= poi.MAX_STRETCH * state.length + poi.HANDLE + 1e-6
    assert max(seen_x) - min(seen_x) > 0.6           # round: a wide swing across the hand

    # the dials still say how it hangs when the shape is at the wall
    def hung(**dials):
        reg, state, _ = rig(**dials)
        pad = FakePad()
        on(reg, state, pad, settle=300)
        return state.ball[1], pan(reg)[1], state.box[1]
    long_string, shape, wall = hung(length=3.0)
    assert long_string < -2.9 and shape == pytest.approx(wall, abs=1e-9)
    assert hung(spring=0.8, length=2.0)[0] < hung(spring=0.0, length=2.0)[0] - 0.1


def test_the_hand_moves_the_handle_and_reset_puts_it_home():
    def shoved(hand):
        reg, state, _ = rig(hand=hand)
        pad = FakePad()
        on(reg, state, pad)
        x0 = state.ball[0]
        run(reg, state, pad, 12, accel=(0.8, 1.0, 0.0))          # a shove to the right
        run(reg, state, pad, 20)
        return state.ball[0] - x0, state.wrist
    moved, _ = shoved(1.0)
    assert moved > 0.05
    still, wrist0 = shoved(0.0)
    assert still == pytest.approx(0.0, abs=1e-9) and wrist0 == [0.0, 0.0, 0.0]

    # the Joy-Con moved a metre to one side moves the shape that far and it stays, no pull back
    # to the centre
    reg, state, _ = rig()
    pad = FakePad()
    on(reg, state, pad)
    carry(reg, state, pad, 1.0)
    there = state.wrist[0]
    assert there == pytest.approx(poi.UNITS_PER_M, rel=0.1)       # a metre, in world units
    run(reg, state, pad, 300)                                      # five seconds still
    assert state.wrist[0] == pytest.approx(there, abs=1e-6)
    assert pan(reg)[0] == pytest.approx(there + state.ball[0] - state.wrist[0], abs=1e-6)
    carry(reg, state, pad, -0.4)                                   # back a way: it follows
    assert state.wrist[0] == pytest.approx(there - 0.4 * poi.UNITS_PER_M, rel=0.1)
    pad.frame(hold=("S",))
    poi_step(state, pad, reg, DT)
    assert math.hypot(*state.wrist) < 1e-2

    # A puts the weight to hang still and the wrist home
    reg, state, _ = rig()
    pad = FakePad()
    on(reg, state, pad)
    circle(reg, state, pad, 2.0)
    assert reach(state) > 0.3 and math.hypot(*state.ball_v) > 0.1
    pad.frame(hold=("S",))
    poi_step(state, pad, reg, DT)
    assert math.hypot(*state.wrist) < 0.01                  # home (this frame's push after)
    tip = state.tip()                                        # hanging under the tip
    assert math.hypot(state.ball[0] - tip[0], state.ball[2] - tip[2]) < 0.02
    assert math.hypot(*state.ball_v) < 0.2
    pad.frame(hat=lanes.HAT_DOWN)                    # the D-pad's down too
    state.ball_v = [1.0, 0.0, 0.0]
    poi_step(state, pad, reg, DT)
    assert math.hypot(*state.ball_v) < 0.2


def test_the_shape_is_held_to_what_the_frame_shows_and_its_depth_within_an_octave():
    # a carry past the edge stops the hand at it and the shape, an octave of zoom each way, while
    # the weight itself swings on
    reg, state, _ = rig()
    pad = FakePad()
    on(reg, state, pad)
    hx, hy, hz = state.box
    assert state.box == poi.DEFAULT_BOX and hx > hy > 1.0
    wrist, ball, panned = shove(reg, state, pad)                   # right, hard
    assert wrist == pytest.approx(hx, abs=1e-9)                    # to the edge, not past it
    assert panned == pytest.approx(hx, abs=1e-9) and ball > hx
    poi.reset(state)
    wrist, _, panned = shove(reg, state, pad, axis=1, g=-0.5)      # down: pan.y is down
    assert wrist == pytest.approx(hy, abs=1e-9) and panned <= hy + 1e-9
    poi.reset(state)
    zooms = []
    for _ in range(int(2.0 / DT)):                                 # toward the eye
        pad.frame(accel=(0.0, 1.0, 0.5), dt=DT)
        poi_step(state, pad, reg, DT)
        zooms.append(reg["shape.1.scale"].value)
    assert max(zooms) <= 2.0 ** (hz * poi.DEPTH_OCTAVES) + 1e-6

    # a home off centre is held to the same screen
    reg, state, _ = rig()
    pad = FakePad()
    on(reg, state, pad)
    reg["shape.1.position.x"].set(1.0)
    run(reg, state, pad, 2)
    assert state.pan_home[0] == pytest.approx(1.0)
    _, _, panned = shove(reg, state, pad)
    assert panned == pytest.approx(state.box[0], abs=1e-6)

    # the box is what the camera sees, and the default is a 16 by 9 output
    # through the default camera
    for w, h in ((1920, 1080), (1280, 1024), (800, 600)):
        ppu = geometry.px_per_unit(w, h, geometry.EYE_FOV, geometry.EYE_DISTANCE)
        box = poi.box_for(w, h)
        assert box == poi.box_for(w, h, DEFAULT_CAMERA)
        assert box[0] == pytest.approx(w / 2 / ppu, abs=1e-9)
        assert box[1] == pytest.approx(h / 2 / ppu, abs=1e-9)
        assert box[2] == poi.DEPTH_HALF
    want = poi.box_for(1920, 1080)
    assert poi.DEFAULT_BOX == pytest.approx(want, abs=1e-6)
    # a camera by its pose: an orbit twice as far sees twice as much, a turned
    # one at that distance the same
    far = CameraState(orbit=Orbit(distance=2 * geometry.EYE_DISTANCE))
    far.aim()
    turned = CameraState(orbit=Orbit(distance=2 * geometry.EYE_DISTANCE, yaw=0.7, pitch=-0.3))
    turned.aim()
    assert poi.box_for(800, 600, far)[0] == pytest.approx(2 * poi.box_for(800, 600)[0])
    assert poi.box_for(800, 600, turned) == pytest.approx(poi.box_for(800, 600, far))

    # the hand's depth wall is even toward and away from the eye: the shape's depth is `offset()`,
    # the weight less `HANDLE`, and a weight hanging from the tip has that equal to the wrist's, so
    # the wrist's own wall is +-hz about home, not about `HANDLE`
    reg, state, _ = rig()
    hz = state.box[2]
    lo, hi = poi.box_limits(state)
    assert (lo[2], hi[2]) == (-hz, hz)
    pad = FakePad()
    on(reg, state, pad)
    assert state.offset()[2] == pytest.approx(state.wrist[2], abs=1e-3)
    zooms = {}
    for sign in (1.0, -1.0):
        poi.reset(state)
        run(reg, state, pad, 2)
        state.wrist[2], state.wrist_v[2] = sign * hz, 0.0
        run(reg, state, pad, 120)
        zooms[sign] = reg["shape.1.scale"].value
    assert zooms[1.0] * zooms[-1.0] == pytest.approx(1.0, abs=0.02)

    # waiting for gravity writes the shape on the screen
    reg, state, _ = rig(length=4.0)
    pad = FakePad()
    on(reg, state, pad, settle=1)
    poi.reset(state)
    run(reg, state, pad, 5, accel=(0.0, 0.0, 0.0))
    assert not state.settled
    assert abs(pan(reg)[1]) <= state.box[1] + 1e-9

    # depth toward the eye grows the shape, and the switch turns it off
    reg, state, _ = rig(gravity=0.0, drag=0.0)
    pad = FakePad()
    on(reg, state, pad, settle=2)
    state.ball = [0.0, 0.0, 1.0 + poi.HANDLE]
    state.ball_v = [0.0, 0.0, 0.0]
    run(reg, state, pad, 1)
    assert reg["shape.1.scale"].value == pytest.approx(2 ** poi.DEPTH_OCTAVES, rel=0.01)
    reg["poi.depth"].set(False)
    run(reg, state, pad, 1)
    assert reg["shape.1.scale"].value == pytest.approx(1.0, rel=1e-6)


def test_the_swing_is_stepped_at_step_s_whatever_the_frame_rate():
    def track(dt):
        reg, state, _ = rig()
        pad = FakePad()
        reg["poi.on"].set(True)
        run(reg, state, pad, int(1.0 / dt), dt=dt)
        circle(reg, state, pad, 2.0, dt=dt)
        return list(state.ball)
    slow, fast = track(1 / 30), track(1 / 120)
    assert math.dist(slow, fast) < 0.15


def test_a_violent_pad_stays_finite():
    reg, state, _ = rig(spring=0.0, weight=poi.RANGES["weight"][0], drag=0.0)
    pad = FakePad()
    on(reg, state, pad)
    for i in range(600):
        g = 2000.0 if (i // 7) % 2 else -2000.0
        pad.frame(gyro=(g, -g, g), accel=(3.0 * (i % 3 - 1), 1.0, -2.0))
        poi_step(state, pad, reg, DT)
        assert all(math.isfinite(v) for v in state.ball + state.ball_v)
        assert math.dist(state.ball, state.tip()) <= poi.MAX_STRETCH * state.length + 1e-6
    assert all(math.isfinite(v) for v in pan(reg))


def test_anyone_elses_write_is_the_new_home_and_off_puts_the_bases_back():
    reg, state, _ = rig()
    pad = FakePad()
    reg["shape.1.position.x"].set(0.5)
    reg["shape.1.scale"].set(2.0)
    on(reg, state, pad, settle=120)
    assert pan(reg)[0] == pytest.approx(0.5, abs=1e-6)
    assert pan(reg)[1] == pytest.approx(state.length, rel=0.05)
    assert reg["shape.1.scale"].value == pytest.approx(2.0, rel=1e-3)
    reg["shape.1.position.x"].set(-1.0)                      # a knob, a reset, a load
    run(reg, state, pad, 2)
    assert state.pan_home[0] == pytest.approx(-1.0)
    assert pan(reg)[0] == pytest.approx(-1.0, abs=1e-6)
    reg["poi.on"].set(False)
    assert pan(reg) == (pytest.approx(-1.0), pytest.approx(0.0, abs=1e-3))
    assert reg["shape.1.scale"].value == pytest.approx(2.0, rel=1e-3)

    reg, _, _ = rig()
    dev = PadDevice("pad", {}, Context(reg=reg), io=FakePad())
    dev._dt = DT
    router = ShimRouter(reg)
    dev.io.frame()
    dev.act(router)
    assert "skip" not in router.calls[-1]
    reg["poi.on"].set(True)
    for _ in range(30):
        dev.io.frame()
        dev.act(router)
    assert router.calls[-1]["skip"] == poi.SKIP
    assert pan(reg)[1] > 0.5                           # hanging
    reg["totem.on"].set(True)                          # both: the totem's buttons too
    dev.io.frame()
    dev.act(router)
    assert router.calls[-1]["skip"] == totem.SKIP | poi.SKIP
    reg["poi.on"].set(False)
    reg["totem.on"].set(False)
    dev.io.frame()
    dev.act(router)
    assert "skip" not in router.calls[-1]
    assert pan(reg) == (pytest.approx(0.0, abs=1e-6), pytest.approx(0.0, abs=1e-6))


def test_a_joycon_gives_no_position_and_an_edge_does():
    for model, reads in ((models.MODELS["joycon-l"], False), (models.MODELS["edge"], True)):
        reg, state, _ = rig()
        pad = FakePad()
        pad.model = model
        reg["poi.on"].set(True)
        for _ in range(60):
            pad.frame()
            poi_step(state, pad, reg, DT)
        assert (state.driving is not None) is reads
        assert (reg["shape.1.position.y"].value != 0.0) is reads


def test_a_real_pickup_and_hold_stay_on_the_screen(monkeypatch):
    # every frame of the owner's tape stays on the screen
    hx, hy, hz = poi.DEFAULT_BOX
    octave = 2.0 ** (hz * poi.DEPTH_OCTAVES)
    for _, _, _, tape_rig, n in _frames():
        x, y = n["pan"]
        assert abs(x) <= hx + 1e-6 and abs(y) <= hy + 1e-6
        assert 1.0 / octave - 1e-6 <= n["zoom"] <= octave + 1e-6
        assert abs(n["wrist"][0]) <= hx + 1e-6 and abs(n["wrist"][1]) <= hy + 1e-6
        assert all(math.isfinite(v) for v in (*n["wrist"], *n["ball"], *n["pan"], n["zoom"]))
        assert tape_rig.state.settled

    # from 33.6 s the pad is hardly turning with the attitude a few degrees out; that does not
    # read as a push, and the hand stops within a second
    stopped = None
    for _, note, t, tape_rig, n in _frames():
        if note == "hold" and t >= 33.6 and n["still"] >= poi.STILL_S and n["speed"] == 0.0:
            stopped = t
            assert tape_rig.state.wrist_v == [0.0, 0.0, 0.0]
            break
    assert stopped is not None and stopped < 34.75

    # the box is the output's, not 16:9's
    eye = CameraState(fov=40.0, orbit=Orbit(distance=4.0))
    eye.aim()
    small = poi.box_for(600, 600, eye)
    monkeypatch.setattr(poi, "DEFAULT_BOX", small)
    for _, _, _, tape_rig, n in _frames():
        assert tape_rig.state.box == small
        assert abs(n["pan"][0]) <= small[0] + 1e-6 and abs(n["pan"][1]) <= small[1] + 1e-6
