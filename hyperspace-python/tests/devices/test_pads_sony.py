"""DualSense and Edge over hidapi USB and Bluetooth, and GLFW where hidapi
cannot load: the report format against real and computed vectors, the reader
over fake hidapi devices, and a Sony pad through gamepad.Pad."""

import struct
from types import SimpleNamespace as NS

import pytest
from support.pads_hid import EDGE, FakeDev, stepped
from support.pads_sony import CALIBRATION, FIRMWARE, bt_report, usb_report

import hyperspace.gamepad as gp
from devices._6 import edge_held, edge_motion, edge_windows, joycon_motion
from hyperspace.pads import hid, models, sony

DUALSENSE_BT = {"path": b"ds-1", "vendor_id": 0x054C, "product_id": 0x0CE6,
                "usage_page": 1, "usage": 5, "bus_type": 2}
EDGE_GUID = "030000004c050000f20d000000010000"


class FakeReader:
    """What `Pad` reads from the hub: a model, a link, the latest frame."""

    road = "hid"

    def __init__(self, model="edge", transport="usb"):
        self.model = models.MODELS[model]
        self.transport = transport
        self.calibration = sony.calibration(CALIBRATION)
        self.report = bytes(usb_report())
        self.sent: list = []

    def latest(self):
        return sony.decode(self.report, bluetooth=self.transport == "bluetooth")

    def send(self, effects):
        self.sent.append(effects)


def sony_pad(monkeypatch, reader, controller="any"):
    """A Pad on the hid road: no GLFW joystick, `reader` lent."""
    monkeypatch.setattr(gp.glfw, "joystick_present", lambda j: False)
    pad = gp.Pad(hid=True, controller=controller)
    pad._hid_reader = lambda: reader
    return pad


def glfw_sees(monkeypatch, guids: dict[int, str]):
    """GLFW's raw API over joysticks with these GUIDs, all at rest."""
    monkeypatch.setattr(gp.glfw, "joystick_present", lambda j: j in guids)
    monkeypatch.setattr(gp.glfw, "get_joystick_guid", lambda j: guids[j])
    monkeypatch.setattr(gp.glfw, "get_joystick_buttons", lambda j: ([0] * 19, 19))
    monkeypatch.setattr(gp.glfw, "get_joystick_hats", lambda j: ([0], 1))
    monkeypatch.setattr(gp.glfw, "get_joystick_axes", lambda j: ([0.0] * 4 + [-1.0, -1.0], 6))


def claims_with_edge(found=(EDGE,)):
    """The registry's shared claims, its hub over a fake hidapi seeing `found`."""
    claims = gp.Claims()
    claims.hub = hid.HidHub(start=False, enumerate_=lambda v, p: list(found),
                            opener=lambda i: FakeDev(), start_readers=False)
    claims.hub.scan()
    for r in claims.hub.readers.values():
        r._take(bytes(usb_report(p7=0x28)))          # reporting: the cross held
    return claims


def test_every_sony_report_bit_lands_as_its_vocabulary_name():
    cases = {(7, 0x10): "W", (7, 0x20): "S", (7, 0x40): "E", (7, 0x80): "N",
             (8, 0x01): "LB", (8, 0x02): "RB", (8, 0x10): "VIEW", (8, 0x20): "MENU",
             (8, 0x40): "LSTICK", (8, 0x80): "RSTICK", (9, 0x01): "GUIDE", (9, 0x02): "TOUCH",
             (9, 0x04): "SHARE", (9, 0x10): "LFN", (9, 0x20): "RFN", (9, 0x40): "LP",
             (9, 0x80): "RP"}
    for (byte, bit), name in cases.items():
        r = usb_report()
        r[1 + byte] |= bit
        f = sony.decode(r)
        assert [i for i, v in enumerate(f.buttons) if v] == [models.CANON[name]], name
    # the digital L2 / R2 bits carry nothing (the axes do)
    r = usb_report(p8=0x0C)
    assert not any(sony.decode(r).buttons)
    bits = [sony.decode(usb_report(p7=n)).hat for n in range(9)]
    assert bits == [1, 3, 2, 6, 4, 12, 8, 9, 0]
    f = sony.decode(usb_report(p0=0, p1=0, p2=255, p3=255, p4=255, p5=0))
    assert f.axes[0] == -1.0 and f.axes[1] == -1.0        # left / up: -1, as GLFW
    assert f.axes[2] == 1.0 and f.axes[3] == 1.0
    assert f.axes[4] == 1.0 and f.axes[5] == -1.0         # a trigger rests at -1
    # a recorded Edge's back buttons are exactly LP and RP
    assert edge_held("still") == set()
    assert edge_held("left back") == {"LP"}
    assert edge_held("right back") == {"RP"}


def test_usb_and_bluetooth_decode_alike_and_bad_reports_are_refused():
    usb = usb_report(p9=0x80)
    a = sony.decode(usb)
    b = sony.decode(bt_report(bytes(usb)[1:]))
    assert a.kind == sony.USB_IN and b.kind == sony.BT_IN
    for f in (a, b):
        assert f.buttons[models.RP] == 1 and sum(f.buttons) == 1     # the Edge's right back button
        assert f.hat == 0 and not f.touches[0].down and not f.touches[1].down
        assert all(abs(v) < 0.01 for v in f.axes[:4]) and f.axes[4:] == [-1.0, -1.0]
    # a report is kept whatever hidapi said of the bus
    for info, report in ((EDGE, bytes(usb_report(p9=0x40))),
                         (DUALSENSE_BT, bt_report(bytes(usb_report(p9=0x40))[1:]))):
        r = stepped(info, FakeDev())
        r.transport = "bluetooth" if hid._bt_hint(info) else "usb"   # as `_run` sets it
        r._take(report)
        assert r.reports == 1 and r.latest().buttons[models.LP] == 1
    simple = bytes([0x01, 0x00, 0x80, 0x80, 0xFF, 0x28, 0x01, 0x02, 0x40, 0x00])
    f = sony.decode(simple)
    assert f.kind == sony.BT_SIMPLE and not f.full
    on = {n for n, i in models.CANON.items() if f.buttons[i]}
    assert on == {"S", "LB", "TOUCH"} and f.hat == 0      # 0x28: the hat released, the cross
    assert f.axes[0] == -1.0 and f.axes[3] == 1.0
    # a 0x01 report padded to 78 over Bluetooth is still the simple one (SDL)
    padded = simple + bytes(68)
    assert sony.decode(padded, bluetooth=True).kind == sony.BT_SIMPLE
    # a bad CRC, a microphone report, an unknown id and a short read: nothing
    good = bt_report(bytes(usb_report())[1:])
    assert sony.decode(good[:-1] + bytes([good[-1] ^ 1])) is None
    assert sony.decode(bt_report(bytes(usb_report())[1:], tag=0x02)) is None
    assert sony.decode(bytes([0x09] + [0] * 63)) is None
    assert sony.decode(b"\x01\x80") is None and sony.decode(b"") is None
    # a refused report keeps the last frame, so nothing fires again
    r = stepped(DUALSENSE_BT, FakeDev())
    held = bt_report(bytes(usb_report(p7=0x28))[1:])
    r._take(held)
    f = r.latest()
    assert f.buttons[gp.A]
    r._take(bt_report(bytes(usb_report())[1:], tag=0x02))       # a microphone report
    assert r.latest() is f
    bad = bytearray(held)
    bad[-1] ^= 0xFF
    r._take(bytes(bad))                                          # a bad CRC
    assert r.latest() is f


def test_the_crc_and_every_real_edge_report_validate():
    # the Edge right-back-button BT report, the reset-LEDs and lightbar outputs
    r = bt_report(bytes(usb_report(p9=0x80))[1:])
    assert r[74:] == bytes.fromhex("43701135")
    assert sony.bt_crc_ok(r)
    reset = sony.output_report(sony.Effects(), bluetooth=True, seq=0, first=True)
    assert reset[41] == 0x02 and reset[44] == 0x02 and reset[74:] == bytes.fromhex("43e63136")
    blue = bytearray(78)
    blue[0], blue[1], blue[2], blue[4], blue[49] = 0x31, 0x10, 0x10, 0x04, 0x80
    assert sony.crc32(sony.BT_OUTPUT_SEED, blue[:74]) == 0x4CEA2342
    assert len(FIRMWARE) == 64 and sony.bt_crc_ok(FIRMWARE, sony.BT_FEATURE_SEED)
    for name, reports in edge_windows().items():
        assert len(reports) >= 25, name                    # ~64 a second over Bluetooth
        for _, rep in reports:
            f = sony.decode(rep, bluetooth=True)
            assert f is not None and f.kind == sony.BT_IN and sony.bt_crc_ok(rep), name


def test_calibration_matches_the_linux_selftest_and_nonsense_falls_back():
    c = sony.calibration(CALIBRATION)
    assert not c.nominal
    assert [round(s, 6) for _, s in c.gyro] == [0.060924, 0.060921, 0.06078]
    assert [b for b, _ in c.accel] == [0.0, -114.0, 2.0]
    assert [round(2 / s) for _, s in c.accel] == [16374, 16362, 16395]
    assert c.accel_g((8187, 8192 - 114, 2))[0] == pytest.approx(1.0, abs=1e-3)
    # nothing believable: the nominal scales
    assert sony.calibration(b"\x05" + bytes(40)).nominal
    assert sony.calibration(b"\x06" + CALIBRATION[1:]).nominal
    nominal = sony.Calibration()
    assert nominal.gyro_dps((16, 0, -16)) == (1.0, 0.0, -1.0)
    assert sony.update_version(FIRMWARE) == 0x0204


def test_the_reader_calibrates_learns_its_link_and_decodes_once_a_frame():
    dev = FakeDev()
    r = stepped(EDGE, dev)
    assert not r.calibration.nominal and r.update_version == 0x0204 and r.rumble_v2   # an Edge
    assert r.transport == "" and r.latest() is None
    r._take(bytes(usb_report(p9=0x40)))
    assert r.transport == "usb"
    f = r.latest()
    assert f.buttons[models.LP] == 1 and r.latest() is f      # decoded once per new report
    bt = stepped(DUALSENSE_BT, FakeDev())
    bt._take(bt_report(bytes(usb_report())[1:]))
    assert bt.transport == "bluetooth" and bt.latest().kind == sony.BT_IN
    assert not bt.rumble_v2 and bt.tags == {1}               # a DualSense at update 0x0204


def test_a_sony_pad_through_pad_reads_the_vocabulary_with_touch_and_motion(monkeypatch):
    r = FakeReader()
    pad = sony_pad(monkeypatch, r)
    pad.poll(1 / 60)
    assert pad.on and pad.source == "hid" and pad.model.id == "edge" and pad.link == "usb"
    assert pad.lanes()[:6] == [pytest.approx(0.5, abs=0.01)] * 4 + [0.0, 0.0]
    assert set(pad.buttons_named) >= {"S", "TOUCH", "LP", "RP", "LFN", "RFN"}
    r.report = bytes(usb_report(p7=0x28, p9=0x40))         # the cross, the left back button
    pad.poll(1 / 60)
    assert pad.pressed(gp.A) and pad.pressed(gp.LP)
    touch = dict(zip(gp.gesture.TOUCH_LANES, pad.touch_lanes(), strict=True))
    assert touch["down"] == 0.0
    rep = usb_report()
    x, y = 960, 540
    memoryview(rep)[33:37] = bytes([3, x & 0xFF, (x >> 8) | ((y & 0x0F) << 4), y >> 4])
    struct.pack_into("<3h", rep, 22, -4096, 7094, 0)        # right side down 30 deg (half a g on -x)
    r.report = bytes(rep)
    for _ in range(90):
        pad.poll(1 / 60)
    touch = dict(zip(gp.gesture.TOUCH_LANES, pad.touch_lanes(), strict=True))
    assert touch["x"] == pytest.approx(0.5, abs=0.01) and touch["down"] == 1.0
    motion = dict(zip(gp.gesture.MOTION_LANES, pad.motion_lanes(), strict=True))
    assert motion["roll"] > 0.7                              # tipped right
    pad.send_effects(sony.Effects(light=(1, 2, 3)))
    assert r.sent[-1].light == (1, 2, 3)
    # an Xbox pad has no extras
    fake = NS(present=True, buttons=[0] * 20, hats=[0], axes=[0.0] * 4 + [-1.0, -1.0])
    monkeypatch.setattr(gp.glfw, "joystick_present", lambda j: j == 0)
    monkeypatch.setattr(gp.glfw, "get_joystick_buttons", lambda j: (fake.buttons, 20))
    monkeypatch.setattr(gp.glfw, "get_joystick_hats", lambda j: (fake.hats, 1))
    monkeypatch.setattr(gp.glfw, "get_joystick_axes", lambda j: (fake.axes, 6))
    xbox = gp.Pad()
    xbox.poll()
    assert xbox.source == "glfw" and xbox.touch_lanes() is None and xbox.motion_lanes() is None
    assert set(xbox.buttons_named) == set(gp.BUTTONS)
    # a simple-report Sony pad has none either
    simple = FakeReader("dualsense", "bluetooth")
    simple.report = bytes([0x01, 0x80, 0x80, 0x80, 0x80, 0x08, 0, 0, 0, 0])
    p2 = sony_pad(monkeypatch, simple)
    p2.poll(1 / 60)
    assert p2.on and p2.touch_lanes() is None and p2.motion_lanes() is None


def test_glfw_reads_a_sony_pad_through_its_own_map(monkeypatch):
    # hid off still reads a Sony pad through its own map
    glfw_sees(monkeypatch, {0: EDGE_GUID})
    hid_raw = [0] * 19
    hid_raw[1] = 1                                        # cross, in GLFW's Sony order
    monkeypatch.setattr(gp.glfw, "get_joystick_buttons", lambda j: (hid_raw, 19))
    monkeypatch.setattr(gp.glfw, "get_joystick_axes",
                        lambda j: ([0.0, 0.0, 0.0, -1.0, -1.0, 0.0], 6))
    pad = gp.Pad(hid=False)
    pad.poll()
    assert pad.model.id == "edge" and pad.down(gp.A) and not pad.down(gp.B)
    assert pad.lanes()[3] == pytest.approx(0.5)           # RY rests: no camera drift
    guids = {0: "030000004c050000f20d000000010000", 1: "030000005e040000130b000009050000"}
    raw = [0] * 19
    raw[1] = 1                                               # cross, in GLFW's Sony order
    raw[13] = 1                                              # the touchpad click
    monkeypatch.setattr(gp.glfw, "joystick_present", lambda j: j in guids)
    monkeypatch.setattr(gp.glfw, "get_joystick_guid", lambda j: guids[j])
    monkeypatch.setattr(gp.glfw, "get_joystick_buttons", lambda j: (raw, len(raw)))
    monkeypatch.setattr(gp.glfw, "get_joystick_hats", lambda j: ([0], 1))
    axes = [0.0, 0.0, 0.0, -1.0, 1.0, 0.5]                   # LX LY RX L2 R2 RY
    monkeypatch.setattr(gp.glfw, "get_joystick_axes", lambda j: (axes, 6))
    monkeypatch.setattr(gp.Pad, "_hub", lambda self, make=True: None)   # no hidapi
    sony_only = gp.Pad(hid=True, controller="sony")
    sony_only.poll()
    assert sony_only.jid == 0 and sony_only.model.id == "edge"
    assert sony_only.down(gp.A) and sony_only.down(gp.TOUCH)
    assert sony_only.axes == [0.0, 0.0, 0.0, 0.5, -1.0, 1.0]  # RY, then L2 rests, R2 full
    xbox_only = gp.Pad(hid=True, controller="xbox")
    xbox_only.poll()
    assert xbox_only.jid == 1


def test_hid_reads_the_edge_even_when_glfw_sees_it_too(monkeypatch):
    glfw_sees(monkeypatch, {0: EDGE_GUID})
    claims = claims_with_edge()
    one, two = gp.Pad(hid=True), gp.Pad(hid=True)
    one.attach(claims, "pad")
    two.attach(claims, "p2")
    for p in (one, two):
        p.poll(1 / 60)
    assert one.source == "hid" and one.jid is None and one.touch_lanes() is not None
    assert not two.on and two.jid is None, (two.source, two.jid, two._may_read(0))   # the same Edge, not twice


@pytest.mark.parametrize(("pad", "flat"), [("edge", None), ("joycon", "flat")])
def test_recorded_motion_turns_the_way_the_lanes_say(pad, flat):
    motion = edge_motion if pad == "edge" else joycon_motion
    if flat:
        lanes = motion(flat)
        assert abs(lanes["roll"] - 0.5) < 0.08 and abs(lanes["pitch"] - 0.5) < 0.08
    assert motion("right down")["roll"] > 0.65              # right side down: roll high
    assert motion("far up")["pitch"] > 0.65                 # far edge up: pitch high
    turn = motion("turn right")
    assert turn["spin.yaw"] > 0.52 and turn["yaw"] > 0.5    # turning right: yaw high


def test_hub_close_stops_its_scan_thread_at_once():
    hub = hid.HidHub(start=True, enumerate_=lambda *a: [])
    thread = hub._thread
    hub.close()
    assert not thread.is_alive()


def test_claims_close_stops_the_hub_it_made():
    claims = gp.Claims()
    claims.hub = hid.HidHub(start=True, enumerate_=lambda *a: [])
    thread = claims.hub._thread
    claims.close()
    assert claims.hub is None
    assert not thread.is_alive()
