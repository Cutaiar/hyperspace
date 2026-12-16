"""A Sony pad's touch: and motion: lanes (finger, tap, pinch and twist; tilt, spin,
yaw and shake), what a pad device offers for its model, and a pad's natural pairs."""

import math
import struct
import time
from types import SimpleNamespace as NS

import pytest
from support.pads_hid import EDGE, FakeDev, stepped
from support.pads_nintendo import full_report, joycon_pad
from support.pads_sony import usb_report
from support.paired_axes import ScriptedPad

import hyperspace.gamepad as gp
from devices._6 import edge_windows
from devices._7 import FakeReader, sony_pad
from hyperspace import devices
from hyperspace.pads import gesture as ge
from hyperspace.pads import models, sony
from hyperspace.pads.models import MODELS
from hyperspace.params import Registry
from hyperspace.routing import Sources

DT = 1 / 60


def lanes(tp) -> dict[str, float]:
    return dict(zip(ge.TOUCH_LANES, tp.lanes(), strict=True))


def motion_lanes(m) -> dict[str, float]:
    return dict(zip(ge.MOTION_LANES, m.lanes(), strict=True))


def settle(m, gyro, accel, n=120):
    for _ in range(n):
        m.step(gyro, accel, DT)


def gyro_report(z=2000, t=0.0):
    """A DualSense USB report turning about z, its sensor clock at `t` s."""
    rep = usb_report()
    struct.pack_into("<3h", rep, 1 + 15, 0, 0, z)
    struct.pack_into("<I", rep, 1 + 27, round(t * 3e6) & 0xFFFFFFFF)
    return bytes(rep)


def test_a_finger_reads_x_y_down_and_lifting_reads_nan():
    tp = ge.Touchpad()
    tp.step([(True, 1, 0.25, 0.1), (False, 0, 0, 0)], DT)
    got = lanes(tp)
    assert got["x"] == 0.25 and got["y"] == pytest.approx(0.9) and got["down"] == 1.0
    assert math.isnan(got["x2"]) and got["down2"] == 0.0
    assert math.isnan(got["pinch"]) and math.isnan(got["twist"])
    tp.step([(False, 1, 0, 0), (False, 0, 0, 0)], DT)
    got = lanes(tp)
    assert math.isnan(got["x"]) and got["down"] == 0.0     # not live: its routes let go

    # recorded touch points stay inside the touchpad's size
    seen = [t for _, r in edge_windows()["touch reach"]
            for t in sony.decode(r, bluetooth=True).touches if t.down]
    assert seen
    assert all(0 <= t.x < sony.TOUCH_W and 0 <= t.y < sony.TOUCH_H for t in seen)

    # a built report decodes a touch point, the sensors and the battery
    r = usb_report()
    p = memoryview(r)[1:]
    # finger 5 at (1919, 1079): x 12 bits, y 12 bits
    x, y = 1919, 1079
    p[32:36] = bytes([5, x & 0xFF, ((x >> 8) & 0x0F) | ((y & 0x0F) << 4), y >> 4])
    struct.pack_into("<3h", p, 15, 100, -200, 300)
    struct.pack_into("<3h", p, 21, 0, 8192, -50)
    p[52] = 0x17                                            # charging, level 7
    f = sony.decode(r)
    t = f.touches[0]
    assert t.down and (t.id, t.x, t.y) == (5, 1919, 1079) and not f.touches[1].down
    assert f.gyro == (100, -200, 300) and f.accel == (0, 8192, -50)
    assert (f.battery, f.charging) == (7, 1)


def test_a_quick_still_touch_is_a_one_frame_tap_and_a_drag_is_not():
    tp = ge.Touchpad()
    for _ in range(5):
        tp.step([(True, 1, 0.5, 0.5)], DT)
        assert lanes(tp)["tap"] == 0.0
    tp.step([(False, 1, 0, 0)], DT)
    assert lanes(tp)["tap"] == 1.0
    tp.step([(False, 1, 0, 0)], DT)
    assert lanes(tp)["tap"] == 0.0                          # one frame
    for k in range(5):
        tp.step([(True, 2, 0.1 + 0.1 * k, 0.5)], DT)
    tp.step([(False, 2, 0, 0)], DT)
    assert lanes(tp)["tap"] == 0.0


def test_pinch_and_twist_rest_at_half_and_follow_two_fingers():
    tp = ge.Touchpad()
    tp.step([(True, 1, 0.4, 0.5), (True, 2, 0.6, 0.5)], DT)
    assert lanes(tp)["pinch"] == 0.5 and lanes(tp)["twist"] == 0.5
    tp.step([(True, 1, 0.3, 0.5), (True, 2, 0.7, 0.5)], DT)   # twice as far apart: one octave
    assert lanes(tp)["pinch"] == pytest.approx(0.75)
    tp.step([(True, 1, 0.5, 0.3), (True, 2, 0.5, 0.7)], DT)   # a quarter turn (y down: clockwise)
    assert lanes(tp)["twist"] == pytest.approx(0.75)
    # a new second finger starts the gesture afresh
    tp.step([(True, 1, 0.5, 0.3), (True, 9, 0.5, 0.9)], DT)
    assert lanes(tp)["pinch"] == 0.5 and lanes(tp)["twist"] == 0.5


def test_motion_lanes_read_tilt_spin_and_one_frame_shake(monkeypatch):
    m = ge.Motion()
    settle(m, (0, 0, 0), (0.0, 1.0, 0.0))                   # flat, face up
    got = motion_lanes(m)
    assert got["roll"] == pytest.approx(0.5) and got["pitch"] == pytest.approx(0.5)
    t = math.radians(30)
    settle(m, (0, 0, 0), (-math.sin(t), math.cos(t), 0.0))   # right side down 30 degrees
    assert motion_lanes(m)["roll"] == pytest.approx(0.5 + 0.5 * 30 / ge.TILT_DEG, abs=1e-3)
    settle(m, (0, 0, 0), (0.0, math.cos(t), -math.sin(t)))   # far edge up 30 degrees
    assert motion_lanes(m)["pitch"] == pytest.approx(0.5 + 0.5 * 30 / ge.TILT_DEG, abs=1e-3)

    m = ge.Motion()
    settle(m, (0, 0, 0), (0, 1, 0), 10)
    m.step((0.0, -180.0, 0.0), (0, 1, 0), 0.25)              # turning right at 180 deg/s
    got = motion_lanes(m)
    assert got["spin.yaw"] == pytest.approx(0.75) and got["yaw"] > 0.5
    turned = motion_lanes(m)["yaw"]
    settle(m, (0, 0, 0), (0, 1, 0), 60 * 3)                  # one time constant still
    assert motion_lanes(m)["yaw"] - 0.5 == pytest.approx((turned - 0.5) / math.e, rel=0.05)
    settle(m, (0, 0, 0), (0, 1, 0), 60 * 30)
    assert motion_lanes(m)["yaw"] == pytest.approx(0.5, abs=1e-3)
    m.step((0, 0, 0), (0.0, 3.0, 0.0), DT)                   # a 2 g jolt
    assert motion_lanes(m)["shake"] == 1.0 and motion_lanes(m)["energy"] > 0
    m.step((0, 0, 0), (0.0, 3.0, 0.0), DT)
    assert motion_lanes(m)["shake"] == 0.0                   # refractory
    settle(m, (0, 0, 0), (0, 1, 0), 60)
    assert motion_lanes(m)["energy"] < 0.05

    # with no reports, energy and yaw ease to rest
    r = stepped(EDGE, FakeDev())
    monkeypatch.setattr(gp.glfw, "joystick_present", lambda j: False)
    pad = gp.Pad(hid=True)
    pad._hid_reader = lambda: r
    t0 = time.monotonic()
    for k in range(30):                                     # a fast turn: energy up
        r._take(gyro_report(z=20000, t=0.004 * k), t=t0 + 0.004 * k)
        pad.poll(DT)
    e0, yaw0 = pad.motion.energy, pad.motion.yaw
    assert e0 > 0.3
    turned = pad.motion.take_turn()
    for _ in range(18):                                     # 300 ms with no report
        pad.poll(DT)
    assert pad.motion.energy < e0 * 0.5
    assert abs(pad.motion.yaw) <= abs(yaw0)
    assert pad.motion.take_turn() == (0.0, 0.0, 0.0)       # ...and nothing turned
    assert any(turned)


def test_the_pad_device_offers_only_its_models_sources_and_ports(monkeypatch):
    r = FakeReader()
    dev = devices.PadDevice("edge", {"controller": "edge", "light": "#ff0080", "player": 2})
    assert {p.address for p in dev.sources} >= {"pad:LP", "touch:pinch", "motion:shake"}
    assert [p.address for p in dev.sinks][:2] == ["edge:0", "edge:1"]     # before it is on
    dev.io = sony_pad(monkeypatch, r)
    dev.io.poll(1 / 60)
    router = NS(names={}, labels={}, rests={}, lane_kinds={}, gates={}, fed={})
    router.feed = lambda sc, v: router.fed.__setitem__(sc, v)
    dev._feed_extras(router, dev.io, "")
    assert router.names["touch"]["pinch"] == 6 and router.lane_kinds["motion"][6] == "trigger"
    assert router.gates["touch"] == [(2, "touch down"), (5, "second touch down")]
    assert len(router.fed["touch"]) == 9 and len(router.fed["motion"]) == 8
    dev.ctx.table = NS(sinks=lambda role: [])
    dev.send(Registry(), None)
    e = r.sent[-1]
    assert e.light == (255, 0, 128) and e.players == sony.player_bits(2)
    assert e.rumble_low == 0 and e.right.mode == "off"
    xbox = devices.PadDevice("pad", {"controller": "xbox"})
    assert xbox.schemes == ("axis", "pair", "pad", "hat") and xbox.sinks == ()

    # a Joy-Con device offers only its sources, its motion lanes and three sink ports
    pad, reader = joycon_pad()
    reader._take(full_report())
    pad.poll(dt=0.016)
    ctx = NS(pads=pad.claims, table=None)
    dev = devices.PadDevice("joy", {"controller": "joycon-l"}, ctx)
    dev.io = pad
    names = {(p.scheme, p.name) for p in dev.sources}
    assert ("axis", "LX") in names and ("axis", "LT") in names
    assert ("axis", "RX") not in names and ("axis", "RT") not in names
    assert ("pad", "S") in names and ("pad", "LP") in names and ("pad", "MENU") not in names
    assert not any(s == "hat" for s, _ in names)
    assert ("motion", "shake") in names and not any(s == "touch" for s, _ in names)
    sinks = {p.name for p in dev.sinks}
    assert sinks == {str(devices.SINK_CHANNEL[k]) for k in ("rumble.low", "rumble.high", "players")}
    schemes, _feeds = devices.PadDevice.schemes_for({"controller": "joycon-l"})
    assert "motion" in schemes and "touch" in schemes
    assert "motion" not in devices.PadDevice.schemes_for({"controller": "xbox"})[0]


def test_a_pad_publishes_its_models_natural_pairs():
    assert ("hat.N", "hat.S") in models.natural_pairs(None)
    assert ("RP", "LP") not in models.natural_pairs(MODELS["xbox"])
    # the Edge's back and Fn buttons are its layout's (the base chase), so no pair of its
    assert ("RP", "LP") not in models.natural_pairs(MODELS["edge"])
    assert ("RFN", "LFN") not in models.natural_pairs(MODELS["edge"])
    assert ("RB", "LB") in models.natural_pairs(MODELS["edge"])
    backed = models.Model("backed", "a pad with free back and Fn buttons", "generic", "glfw",
                          caps=frozenset({"back", "fn"}))
    assert {("RP", "LP"), ("RFN", "LFN")} <= set(models.natural_pairs(backed))
    joy = models.natural_pairs(MODELS["joycon-l"])
    assert ("N", "S") in joy and ("hat.N", "hat.S") not in joy and ("RB", "LB") not in joy

    pad, src = ScriptedPad(), Sources()
    pad.model = MODELS["joycon-l"]
    pad.publish(src)
    assert set(src.names["pair"]) == {
        f"{a}/{b}" for a, b in models.natural_pairs(MODELS["joycon-l"])}
    assert {"N/S", "E/W"} <= set(src.names["pair"]) and "hat.N/hat.S" not in src.names["pair"]

    ports = devices.PadDevice("pad").sources
    pairs = {p.address: p for p in ports if p.group == "pairs"}
    assert set(pairs) == {f"pair:{a}/{b}" for a, b in models.natural_pairs(None)}
    assert all(p.bipolar and p.rest == 0.5 and p.kind == "value" for p in pairs.values())
    assert pairs["pair:hat.N/hat.S"].label == "D-pad up / down"
