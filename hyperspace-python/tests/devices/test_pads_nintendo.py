"""Joy-Cons and the Pro Controller: decoding, flash calibration, setup,
drift, sleep and wake, through fake hidapi devices and recorded tapes."""

import json
import math
import struct
import threading
import time
from pathlib import Path

import pytest
from support.pads_hid import EDGE, FakeDev
from support.pads_hid import stepped as sony_stepped
from support.pads_joycon_real import calibration as real_calibration
from support.pads_joycon_real import windows as real_windows
from support.pads_local import Plugged
from support.pads_nintendo import (
    IMU,
    JOYCON_L,
    L_FACTORY,
    FakeJoyCon,
    full_report,
    joycon_pad,
    pack3,
    spi_reply,
    stepped,
)
from support.pads_sony import usb_report
from support.totem import DT, ShimRouter
from support.totem import rig as totem_rig

import hyperspace.gamepad as gp
from devices._6 import NAMES, one_turn
from hyperspace import padsource
from hyperspace.devices import Context, PadDevice
from hyperspace.pads import gesture, hid, models, nintendo, sony
from hyperspace.pads import tape as padtape

MOVES = Path(__file__).resolve().parent.parent / "fixtures" / "pads" / "joycon-v0-moves.jsonl"
FINDINGS = (Path(__file__).resolve().parent.parent.parent
            / "docs" / "plans" / "assets" / "46-joycon" / "joycon-findings.json")
amap = nintendo.AXIS_MAP
FACE = {"A": "S", "B": "E", "X": "W", "Y": "N"}


def moves_calibration(offset_counts=0):
    found = json.loads(FINDINGS.read_text())
    records = {int(a, 16): bytes.fromhex(h) for a, h in found["flash"].items()}
    cal = nintendo.calibration(records, "l")
    if offset_counts:     # a pad whose rest reads off: the flash's origin is that far wrong
        gyro = tuple((o - offset_counts, s) for o, s in cal.gyro)
        cal = nintendo.Calibration(cal.left, cal.right, gyro, cal.accel, cal.nominal, cal.user_stick)
    return cal


def moves_windows():
    rows = [json.loads(ln) for ln in MOVES.read_text().splitlines() if ln.strip()]
    out, name = {}, None
    for d in rows[1:]:
        if "note" in d:
            name = d["note"]
            out[name] = []
        else:
            out[name].append((d["t"], bytes.fromhex(d["r"])))
    return out


def turned(reports, cal, turn):
    """The reader's turn over `reports`, degrees about the sensor's axes."""
    total = [0.0, 0.0, 0.0]
    for t, r in reports:
        samples = nintendo.gyro_of(r, None)
        if samples is not None:
            turn.add(samples, t, cal, nintendo.report_clock(r))
        got, _ = turn.take()
        total = [a + b for a, b in zip(total, got, strict=True)]
    return total


def shakes_of(reports, cal):
    m, last, fired = gesture.Motion(), None, []
    for t, r in reports:
        f = nintendo.decode(r, "l", cal)
        if f is None or not f.full:
            continue
        dt = 0.0 if last is None else min(0.25, t - last)
        last = t
        m.step(amap.pick(cal.gyro_dps(f.gyro), amap.gyro), amap.pick(cal.accel_g(f.accel), amap.accel), dt)
        if m.shake:
            fired.append(t)
    return fired


def driven(name):
    """One of the owner's button recordings through the real pad and the pad
    device, as a frame runs them: the buttons seen down."""
    reg, _, _ = totem_rig()
    pad, reader = joycon_pad()
    reader.calibration = real_calibration()
    dev = PadDevice("joy", {}, Context(reg=reg), io=pad)
    dev._dt = DT
    router = ShimRouter(reg)
    reg["totem.on"].set(False)
    down: set[str] = set()
    tape = {"S": "A", "N": "Y", "E": "B", "W": "X"}.get(name, name)   # (the tape's own words)
    for _t, r in real_windows()[tape]:
        reader._take(r)
        pad.poll(dt=DT)
        down |= {n for n, code in pad.buttons_named.items() if pad.down(code)}
        dev.act(router)
    return down


def simple_report() -> bytes:
    r = bytearray(12)
    r[0] = nintendo.REPORT_SIMPLE
    return bytes(r)


class SleepyJoyCon(FakeJoyCon):
    """Asleep: reads nothing and hears nothing. Woken (a button press): it
    is back in its default mode, sending the simple report, until a setup
    sets the full mode again; then it streams full reports."""

    def __init__(self):
        super().__init__(reports=[full_report(timer=k % 256) for k in range(100000)])
        self.awake = False

    def read(self, n, timeout=0):
        if not self.awake:
            return []
        if self.mode != nintendo.FULL_MODE and not self.queue:
            return list(simple_report()[:n])
        return super().read(n, timeout)

    def write(self, data):
        if not self.awake:
            return len(bytes(data))
        return super().write(data)

    def wake(self):
        self.mode = None
        self.awake = True


def edge_reader():
    return sony_stepped(EDGE, FakeDev())


def gyro_report(z=2000, t=0.0):
    """A DualSense USB report turning about z, its sensor clock at `t` s."""
    rep = usb_report()
    struct.pack_into("<3h", rep, 1 + 15, 0, 0, z)
    struct.pack_into("<I", rep, 1 + 27, round(t * 3e6) & 0xFFFFFFFF)
    return bytes(rep)


def _one(reader, samples):
    ref = padtape.Turn()
    ref.add(samples, 0.0, reader.calibration)
    ref.add(samples, 0.015, reader.calibration)
    return ref.take()[0]


class IdentityCal:
    def gyro_dps(self, s):
        return s


def even_turn(turn, rate, seconds, t0=0.0):
    """`rate` deg/s about x, dead even, three samples a report: what no tape has."""
    total, n = 0.0, round(seconds / 0.015)
    for i in range(n):
        turn.add(((rate, 0.0, 0.0),) * 3, t0 + i * 0.015, IdentityCal())
        total += turn.take()[0][0]
    return total


def test_each_nintendo_button_lands_by_position():
    held = {}
    for byte, bit, name in nintendo._L_BUTTONS:
        f = nintendo.decode(full_report(**{f"b{byte}": bit}), "l")
        held[name] = [NAMES[i] for i, v in enumerate(f.buttons) if v]
    assert held["S"] == ["S"] and held["N"] == ["N"]            # down and up
    assert held["LP"] == ["LP"] and held["RP"] == ["RP"]        # SL and SR, the back pair
    assert held["VIEW"] == ["VIEW"] and held["SHARE"] == ["SHARE"] and held["LSTICK"] == ["LSTICK"]
    zl = nintendo.decode(full_report(b5=0x80), "l")
    assert zl.axes[gp.AX_LT] == 1.0 and zl.axes[gp.AX_RT] == -1.0 and not any(zl.buttons)
    assert nintendo.decode(full_report(), "l").hat == 0        # no D-pad on a Joy-Con
    # the (R)'s stick is the left stick, ZR the right trigger, HOME the guide
    f = nintendo.decode(full_report(rstick=(2048 + 700, 2048 + 700)), "r")
    assert f.axes[gp.AX_LX] > 0.4 and f.axes[gp.AX_LY] < -0.4   # right and up (GLFW's up is -)
    assert f.axes[gp.AX_RX] == 0.0
    zr = nintendo.decode(full_report(b3=0x80), "r")
    assert zr.axes[gp.AX_RT] == 1.0
    home = nintendo.decode(full_report(b4=0x10), "r")
    assert [NAMES[i] for i, v in enumerate(home.buttons) if v] == ["GUIDE"]

    def one(kind, **bits):
        f = nintendo.decode(full_report(**bits), kind)
        return [NAMES[i] for i, v in enumerate(f.buttons) if v]
    assert one("l", b5=0x01) == ["S"] and one("r", b3=0x04) == ["S"]      # down and B: the bottom
    assert one("l", b5=0x04) == ["E"] and one("r", b3=0x08) == ["E"]      # right and A: the right
    assert one("l", b5=0x08) == ["W"] and one("r", b3=0x01) == ["W"]      # left and Y: the left
    assert one("l", b5=0x02) == ["N"] and one("r", b3=0x02) == ["N"]      # up and X: the top
    r = models.MODELS["joycon-r"]
    assert (models.glyph(r, "S", "S"), models.glyph(r, "E", "E"),
            models.glyph(r, "W", "W"), models.glyph(r, "N", "N")) == ("B", "A", "Y", "X")
    # the simple report before the mode is set: the same by position; the
    # (R)'s stick click is byte 2's 0x08 (0x04 is the left stick's)
    simple = nintendo.decode(bytes([0x3F, 0x04, 0x08, 0x08]), "r")
    assert [NAMES[i] for i, v in enumerate(simple.buttons) if v] == ["S", "LSTICK"]
    assert not nintendo.decode(bytes([0x3F, 0x00, 0x04, 0x08]), "r").buttons[models.CANON["LSTICK"]]
    assert nintendo.decode(bytes([0x3F, 0x00, 0x04, 0x08]), "l").buttons[models.CANON["LSTICK"]]
    # the Pro's A is the right button, B the bottom, X the top, Y the left
    # (byte 3's bits are the (R)'s), and it draws its own letters there

    def pro_one(**bits):
        f = nintendo.decode(full_report(**bits), "pro")
        return [NAMES[i] for i, v in enumerate(f.buttons) if v]
    assert pro_one(b3=0x08) == ["E"] and pro_one(b3=0x04) == ["S"]       # A, B
    assert pro_one(b3=0x02) == ["N"] and pro_one(b3=0x01) == ["W"]       # X, Y
    pro = models.MODELS["pro"] if "pro" in models.MODELS else next(
        m for m in models.MODELS.values() if "Pro" in m.name)
    assert [models.glyph(pro, k, k) for k in ("E", "S", "N", "W")] == ["A", "B", "X", "Y"]


@pytest.mark.parametrize("step", ["A", "Y", "B", "X", "LP", "RP", "LB", "axis:LT",
                                  "VIEW", "SHARE", "LSTICK"])
def test_every_recorded_joycon_button_press_reaches_the_pad(step):
    cal = real_calibration()

    def held(name: str) -> set[str]:
        frames = [nintendo.decode(r, "l", cal) for _, r in real_windows()[name]]
        out = {NAMES[i] for i in NAMES if all(f.buttons[i] for f in frames)}
        if all(f.axes[4] > 0.5 for f in frames):
            out.add("axis:LT")
        return out
    assert held("still") == set()
    name = FACE.get(step, step)                              # (the tape's words, NSEW's names)
    assert held(step) == {name}
    if step != "axis:LT":
        assert name in driven(name)


def test_the_flash_calibrates_the_stick_and_sensors_and_a_users_record_wins():
    cal = nintendo.calibration({nintendo.SPI_STICK_L_FACTORY: L_FACTORY,
                                nintendo.SPI_IMU_FACTORY: IMU}, "l")
    assert not cal.nominal and not cal.user_stick
    assert cal.left == nintendo.StickCal(2000, 2100, 1500, 1300, 1400, 1600)
    assert cal.left.norm(2000, 2100) == (0.0, 0.0)
    assert cal.left.norm(3500, 2100 - 800) == (1.0, -0.5)        # full right, half down
    assert cal.left.norm(0, 9999) == (-1.0, 1.0)
    g = cal.accel_g((10 + 4096, -20, 30 + 4096))
    assert abs(g[0] - 1.0) < 0.01 and abs(g[1]) < 1e-9 and abs(g[2] - 1.0) < 0.01
    dps = cal.gyro_dps((5 + 100, -5, 0))
    assert abs(dps[0] - 100 * 936 / (13371 - 5)) < 1e-6 and dps[1] == 0.0
    user = nintendo.USER_MAGIC + pack3(1000, 1000) + pack3(1800, 1900) + pack3(1000, 1000)
    cal = nintendo.calibration({nintendo.SPI_STICK_L_FACTORY: L_FACTORY,
                                nintendo.SPI_STICK_L_USER: user}, "l")
    assert cal.user_stick and cal.left.cx == 1800
    blank = nintendo.calibration({nintendo.SPI_STICK_L_FACTORY: L_FACTORY,
                                  nintendo.SPI_STICK_L_USER: b"\xff" * 11}, "l")
    assert not blank.user_stick and blank.left.cx == 2000
    assert nintendo.calibration({}, "l").nominal
    off = struct.pack("<12h", 0, 0, 0, 100, 100, 100, 0, 0, 0, 13371, 13371, 13371)
    assert nintendo.imu_cal(off) is None                           # a scale 160x off: not believed
    assert nintendo.stick_cal(b"\xff" * 9, "l") is None
    # the right stick's record is laid out centre, below, above
    r = nintendo.stick_cal(pack3(2000, 2100) + pack3(1300, 1600) + pack3(1500, 1400), "r")
    assert r == nintendo.StickCal(2000, 2100, 1500, 1300, 1400, 1600)
    # every recorded report is the full report, calibrated by the flash
    real_cal = real_calibration()
    assert not real_cal.nominal and not real_cal.user_stick   # the factory's records, no user ones
    assert abs(real_cal.gyro[0][1] - 0.061) < 0.002            # +-2000 deg/s: 0.061 deg/s a count
    assert abs(real_cal.accel[2][1] - 1 / 4096) < 1e-5         # +-8 g: 4096 counts a g
    for name, reports in real_windows().items():
        assert len(reports) >= 20, name                        # ~60 a second over Bluetooth
        replies = [r for _, r in reports if r[0] == nintendo.REPORT_REPLY]
        assert not replies or name == "settle", name           # the flash answering, at connect only
        for _, r in reports:
            if r[0] == nintendo.REPORT_REPLY:
                assert nintendo.decode(r, "l", real_cal) is None   # a reply is no frame
                continue
            f = nintendo.decode(r, "l", real_cal)
            assert f is not None and f.kind == sony.BT_IN and f.full, name
            assert f.battery == 5, name                        # it read "low"


@pytest.mark.slow
def test_a_silent_flash_leaves_nominal_calibration_and_the_pad_still_reads():
    dev = FakeJoyCon(answer=False, reports=[full_report()] * 5)
    r = stepped(JOYCON_L, dev)
    assert r.calibration.nominal and "flash" in r.note
    r._take(full_report(lstick=(2048 + 700, 2048)))
    assert r.latest().axes[gp.AX_LX] == 0.5


@pytest.mark.slow
def test_the_reader_sets_up_the_pad_waiting_for_each_ack():
    rest = [full_report(lstick=(2000 + 100, 2100 - 50))] * 40
    dev = FakeJoyCon(reports=rest)
    r = stepped(JOYCON_L, dev)
    cmds = [w[10] for w in dev.writes if w[0] == nintendo.OUT_ID]
    assert cmds[:3] == [nintendo.SUB_MODE, nintendo.SUB_IMU, nintendo.SUB_VIBRATION]
    assert dev.mode == nintendo.FULL_MODE and cmds.count(nintendo.SUB_SPI_READ) >= 4
    assert set(r.flash) >= {nintendo.SPI_STICK_L_FACTORY, nintendo.SPI_IMU_FACTORY}
    assert not r.calibration.nominal and r.recentred and r.calibration.left.cx == 2100
    assert r.transport == "bluetooth" and r.reports >= 30 and r.axis_map is nintendo.AXIS_MAP
    r._take(full_report(lstick=(2100, 2050)))
    f = r.latest()
    assert f is not None and f.axes[:2] == [0.0, 0.0]                  # the drift reads 0
    assert r.note == ""
    # each setup subcommand is sent again until its 0x21 ack, up to
    # SETUP_TRIES; one that never acks is named in the note
    dev = FakeJoyCon(reports=[full_report()] * 40, deaf={nintendo.SUB_MODE: 1})
    r = stepped(JOYCON_L, dev)
    modes = [w for w in dev.writes if w[0] == nintendo.OUT_ID and w[10] == nintendo.SUB_MODE]
    assert len(modes) == 2 and dev.mode == nintendo.FULL_MODE and r.note == ""
    deaf = FakeJoyCon(reports=[full_report()] * 40, deaf={nintendo.SUB_IMU: 99})
    r2 = stepped(JOYCON_L, deaf)
    imus = [w for w in deaf.writes if w[0] == nintendo.OUT_ID and w[10] == nintendo.SUB_IMU]
    assert len(imus) == nintendo.SETUP_TRIES and "sensors on" in r2.note
    assert not r2.calibration.nominal                      # the flash still answered
    assert nintendo.acked(deaf.queue[-1] if deaf.queue else b"", nintendo.SUB_IMU) is False
    ack = bytearray(49)
    ack[0], ack[13], ack[14] = nintendo.REPORT_REPLY, nintendo.ACK, nintendo.SUB_IMU
    assert nintendo.acked(bytes(ack), nintendo.SUB_IMU) and not nintendo.acked(bytes(ack), 0x03)


def test_a_resting_stick_becomes_its_centre_and_still_reaches_full_deflection():
    cal = nintendo.calibration({nintendo.SPI_STICK_L_FACTORY: L_FACTORY}, "l")
    drifted = [(2000 + 120, 2100 - 80)] * 30                       # drift: 0.08 right, 0.05 down
    c = nintendo.recentre(cal, "l", drifted)
    assert c.left.cx == 2120 and c.left.cy == 2020 and c.left.x_above == 1500 - 120
    assert c.left.norm(2120, 2020) == (0.0, 0.0)
    held = [(2000 + 1000, 2100)] * 30                              # a thumb on it
    assert nintendo.recentre(cal, "l", held) is cal
    wobbling = [(2000 + (k % 2) * 300, 2100) for k in range(30)]
    assert nintendo.recentre(cal, "l", wobbling) is cal
    assert nintendo.recentre(cal, "l", []) is cal
    rc = nintendo.calibration({nintendo.SPI_STICK_R_FACTORY:
                               pack3(2000, 2100) + pack3(1300, 1600) + pack3(1500, 1400)}, "r")
    assert nintendo.recentre(rc, "r", [(2050, 2050)] * 30).right.cx == 2050
    # a recentred stick keeps the flash's extremes
    assert (c.left.cx, c.left.cy) == (2120, 2020)
    assert (c.left.x_above, c.left.x_below) == (1500 - 120, 1300 + 120)
    assert (c.left.y_above, c.left.y_below) == (1400 + 80, 1600 - 80)
    assert c.left.norm(2000 + 1500, 2100 + 1400) == (1.0, 1.0)      # the flash's extremes still +-1
    assert c.left.norm(2000 - 1300, 2100 - 1600) == (-1.0, -1.0)
    assert c.left.norm(2120, 2020) == (0.0, 0.0)
    # the recorded stick reaches each way and rests at centre
    rcal = real_calibration()

    def axes(step: str) -> list[list[float]]:
        return [nintendo.decode(r, "l", rcal).axes for _, r in real_windows()[step]]
    assert max(a[0] for a in axes("stick right")) > 0.95
    assert min(a[0] for a in axes("stick left")) < -0.95
    assert min(a[1] for a in axes("stick up")) < -0.95          # GLFW's up is -
    assert max(a[1] for a in axes("stick down")) > 0.95
    rest = axes("rest")
    assert all(abs(a[0]) < 0.05 and abs(a[1]) < 0.05 for a in rest)   # recentred: the drift reads 0


def test_the_newest_sensor_sample_is_read_and_a_reply_is_no_frame(tmp_path):
    r = bytearray(full_report(accel=(1, 2, 3), gyro=(4, 5, 6)))
    struct.pack_into("<6h", r, 13 + 24, 7, 8, 9, 10, 11, 12)    # the last sample differs
    f = nintendo.decode(bytes(r), "l")
    assert f.accel == (7, 8, 9) and f.gyro == (10, 11, 12) and f.full and f.kind == sony.BT_IN
    assert len(nintendo.imu_samples(bytes(r))) == 3
    # byte 2's high nibble: 8 full ... 2 critical, its low bit charging (0x4e
    # read "low" on a real Joy-Con (L))
    assert nintendo.decode(full_report(battery=0x90), "l").charging == 1
    assert nintendo.decode(full_report(battery=0x81), "l").charging == 0
    assert nintendo.decode(full_report(battery=0x80), "l").battery == 10
    assert nintendo.decode(full_report(battery=0x4E), "l").battery == 5
    assert nintendo.decode(spi_reply(0x6020, b"\x00"), "l") is None    # a reply is no frame
    simple = nintendo.decode(bytes([0x3F, 0x02, 0x00, 0x08]), "l")
    assert simple is not None and not simple.full and simple.buttons[models.CANON["S"]] == 1
    # a tape with a recorded reply keeps the last frame standing
    rec = padtape.Recorder(tmp_path / "jc.jsonl", "joycon-l", "bluetooth")
    rec.write(full_report(b5=0x01), t=0.0)
    rec.write(spi_reply(0x6020, b"\x00"), t=0.1)
    rec.write(full_report(), t=0.2)
    rec.close()
    now = [0.05]
    tape = padtape.TapePad(tmp_path / "jc.jsonl", clock=lambda: now[0])
    assert tape.model.id == "joycon-l" and tape.nintendo and tape.kind == "l"
    assert tape.latest().buttons[models.CANON["S"]] == 1
    now[0] = 0.15
    assert tape.latest().buttons[models.CANON["S"]] == 1           # the reply: the frame stands
    now[0] = 0.25
    assert tape.latest().buttons[models.CANON["S"]] == 0


@pytest.mark.slow
def test_a_joycon_that_sleeps_goes_quiet_or_wakes_is_picked_up_with_no_restart(monkeypatch):
    # no report at all for QUIET_S after the setup: the reader lets go, saying why
    dev = SleepyJoyCon()
    r = hid.HidPad(JOYCON_L, start=False, opener=lambda i: dev)
    r._opened_t = r._setup_t = 100.0
    assert r._tend(dev, 100.0 + hid.QUIET_S - 0.1)
    assert not r._tend(dev, 100.0 + hid.QUIET_S + 0.1)
    assert "opened again" in r.note
    r._take(full_report(), t=104.0)                  # a streaming one is never let go
    assert r._tend(dev, 104.0 + hid.QUIET_S - 0.1)
    # one that let go is opened afresh while the pad is there
    monkeypatch.setattr(padsource, "LOOK_S", 0.0)
    plugged = Plugged([JOYCON_L], opener=lambda i: SleepyJoyCon())
    pad = gp.Pad(hid=True)
    pad.attach(plugged.claims())
    pad.poll(DT)
    plugged.readers[0]._alive = False                # let go (quiet)
    pad.poll(DT)
    pad.poll(DT)
    assert len(plugged.readers) == 2 and plugged.readers[1].alive
    # asleep when the app opened it, then a button pressed: it wakes sending
    # the simple report; the reader sends its setup again and the full
    # report comes, with no restart
    monkeypatch.setattr(nintendo, "REPLY_TIMEOUT_S", 0.02)
    monkeypatch.setattr(hid, "RESETUP_S", 0.05)
    monkeypatch.setattr(hid, "QUIET_S", 30.0)
    dev = SleepyJoyCon()
    r = hid.HidPad(JOYCON_L, start=False, opener=lambda i: dev)
    t = threading.Thread(target=r._run, daemon=True)
    t.start()
    try:
        time.sleep(0.4)                      # the setup went unanswered: asleep
        assert dev.mode is None and r.latest() is None
        dev.wake()
        end = time.monotonic() + 5.0
        f = None
        while time.monotonic() < end:
            f = r.latest()
            if f is not None and f.full:
                break
            time.sleep(0.02)
        assert f is not None and f.full                  # the sensors are back
        assert dev.mode == nintendo.FULL_MODE
    finally:
        r.close()
        t.join(1.0)


def test_setup_is_repeated_only_for_a_pad_back_in_the_simple_report(monkeypatch):
    dev = SleepyJoyCon()
    r = hid.HidPad(JOYCON_L, start=False, opener=lambda i: dev)
    calls = []
    monkeypatch.setattr(r, "_calibrate", lambda d: calls.append(d))
    r._setup_t = 0.0
    r._take(simple_report(), t=1.0)
    r._take(full_report(), t=1.5)                    # the full report came after: set up
    assert r._tend(dev, 3.0) and calls == []
    r._take(simple_report(), t=1.5 + hid.RESETUP_S / 2)   # a stray simple, the full just gone
    assert r._tend(dev, 1.5 + hid.RESETUP_S * 0.9) and calls == []
    r._take(simple_report(), t=4.0)                  # back to simple: asleep and woken
    assert r._tend(dev, 4.1) and calls == [dev]      # the full stopped long ago: set up again
    assert r._tend(dev, 4.2) and calls == [dev]      # once, not every loop
    sony_pad = hid.HidPad({"path": b"ds", "vendor_id": 0x054C, "product_id": 0x0CE6},
                          start=False, opener=lambda i: dev)
    assert sony_pad._tend(dev, 1e9)


def test_a_nintendo_pad_is_never_seized_on_a_guess_about_its_bus():
    """Without hidapi's bus_type (before 0.14) the interface number tells
    USB (0 or more) from Bluetooth (-1); unknown both ways reads as USB."""
    no_bus_bt = {**JOYCON_L, "path": b"bt-old"}
    no_bus_bt.pop("bus_type")
    no_bus_bt["interface_number"] = -1
    no_bus_usb = {**no_bus_bt, "path": b"usb-old", "interface_number": 0}
    unknown = {**no_bus_bt, "path": b"unknown"}
    unknown.pop("interface_number")
    found = [no_bus_bt, no_bus_usb, unknown]
    assert hid.pad_devices(lambda vid, pid: [d for d in found if d["vendor_id"] == vid]) == [no_bus_bt]
    assert hid._on_usb(no_bus_usb) and not hid._on_usb(no_bus_bt) and hid._on_usb(unknown)
    assert not hid._on_usb(JOYCON_L) and hid._on_usb({**JOYCON_L, "bus_type": 1})


def test_a_joycon_through_pad_is_one_stick_and_its_motion():
    pad, reader = joycon_pad()
    # the Joy-Con flat on its back: the chip's z is +1 g, which is "up out of the face"
    reader._take(full_report(accel=(0, 0, 4096 + 30), lstick=(2000, 2100), b5=0x02))
    pad.poll(dt=0.016)
    assert pad.on and pad.source == "hid" and pad.model.id == "joycon-l"
    assert pad.down(gp.Y) and pad.has("motion") and not pad.has("touch")
    assert set(pad.buttons_named) == {"S", "E", "W", "N", "LB", "VIEW", "SHARE", "LSTICK", "LP", "RP"}
    assert pad.touch_lanes() is None
    lanes = dict(zip(gesture.MOTION_LANES, pad.motion_lanes(), strict=True))
    assert abs(lanes["roll"] - 0.5) < 0.02 and abs(lanes["pitch"] - 0.5) < 0.02
    # the shoulder end lifted: up now has a part along the chip's +x, which
    # the map reads as away from the player (-z): the far edge up, pitch high
    # each report 50 ms after the last (the motion steps per report, on
    # the time between them, not the frame's dt)
    t0 = time.monotonic()
    for _ in range(80):
        reader._take(full_report(accel=(2900, 0, 2900), timer=_ & 0xFF), t=t0 + 0.05 * _)
        pad.poll(dt=0.05)
    lanes = dict(zip(gesture.MOTION_LANES, pad.motion_lanes(), strict=True))
    assert lanes["pitch"] > 0.65 and abs(lanes["roll"] - 0.5) < 0.05
    assert all(math.isfinite(v) for v in pad.lanes())


def test_a_joycon_gyro_offset_is_learned_away_but_never_a_real_move():
    # rest read 5 deg/s off, past the 3 deg/s band: unlearned, the shape
    # would spin at that rate for ever
    reports, cal = moves_windows()["rest"], moves_calibration(round(5.0 / 0.061))
    split = reports[0][0] + 6.0
    turn = padtape.Turn(learn=True)
    early = turned([x for x in reports if x[0] <= split], cal, turn)
    assert max(abs(v) for v in early) < 30.0
    late = turned([x for x in reports if x[0] > split], cal, turn)
    assert max(abs(v) for v in late) < 0.05
    # a real moving hand is never learned as an offset
    for move in ("carry", "swing", "thrust"):
        turn = padtape.Turn(learn=True)
        turned(moves_windows()[move], moves_calibration(), turn)
        assert max(abs(v) for v in turn.offset) < 1.0, move
    # 10 deg/s, dead even for six seconds: it goes on turning, and no back-spin follows
    turn = padtape.Turn(learn=True)
    went = even_turn(turn, 10.0, 6.0)
    assert turn.offset == [0.0, 0.0, 0.0]
    assert went == pytest.approx(even_turn(padtape.Turn(), 10.0, 6.0))
    assert went > 30.0
    assert even_turn(turn, 0.0, 3.0, t0=6.1) == pytest.approx(0.0, abs=1e-9)


def test_a_real_thrust_and_swing_fire_shake_and_a_rest_does_not():
    moves, cal = moves_windows(), moves_calibration()
    assert shakes_of(moves["rest"], cal) == []
    assert len(shakes_of(moves["thrust"], cal)) >= 3
    assert len(shakes_of(moves["swing"], cal)) >= 3


def test_every_report_in_a_burst_counts_once(monkeypatch):
    # 120 reports of a 1000 Hz pad arrive in one slow frame
    r = edge_reader()
    pad = gp.Pad(hid=True)
    pad._reader = lambda: r
    raw = gyro_report()
    t0 = time.monotonic()
    r._take(raw, t=t0)
    pad.poll(DT)
    pad.motion.take_turn()
    calls = []
    real = sony.decode
    with monkeypatch.context() as m:
        m.setattr(sony, "decode", lambda *a, **k: calls.append(1) or real(*a, **k))
        for k in range(1, 121):
            r._take(gyro_report(t=0.001 * k), t=t0 + 0.001 * k)
        assert calls == []                                  # the reader's thread decodes nothing
        pad.poll(0.12)
        assert len(calls) <= 1                              # the frame decodes `latest` only
    want = one_turn(r, raw, 0.001)[2] * 120
    assert pad.motion.take_turn()[2] == pytest.approx(want)
    # Bluetooth holds 20 reports through a 300 ms pause and hands them over
    # within 2 ms: their own clock (the timer byte, 5 ms a tick, three a
    # report) says they span 300 ms, and all of it turns
    pad, reader = joycon_pad()
    t0 = time.monotonic()
    reader._take(full_report(gyro=(0, 0, 4000), timer=0), t=t0)
    pad.poll(dt=DT)
    pad.motion.take_turn()
    for k in range(1, 21):
        reader._take(full_report(gyro=(0, 0, 4000), timer=(3 * k) & 0xFF),
                     t=t0 + 0.3 + 0.0001 * k)
    pad.poll(dt=DT)
    got = pad.motion.take_turn()
    samples = reader.codec.gyro_of(full_report(gyro=(0, 0, 4000)), reader)
    pad_map = gesture.axis_map_of(pad.__dict__.get("axis_map"), reader)
    one = pad_map.pick(_one(reader, samples), pad_map.gyro)      # one report's 15 ms
    assert got == pytest.approx([20 * v for v in one])
    # a reply as the newest report adds no second turn: every LED change is
    # acked with a 0x21 reply, refused, and the full report before it is
    # integrated once, at its own time
    pad, reader = joycon_pad()
    t0 = time.monotonic()
    reader._take(full_report(gyro=(0, 0, 0), timer=0), t=t0)
    pad.poll(dt=DT)
    pad.motion.take_turn()
    reader._take(full_report(gyro=(0, 0, 4000), timer=3), t=t0 + 0.015)
    reader._take(spi_reply(0x6020, b"\x00"), t=t0 + 0.02)
    pad.poll(dt=DT)
    one = pad.motion.take_turn()
    assert any(one)
    reader._take(full_report(gyro=(0, 0, 4000), timer=6), t=t0 + 0.03)
    reader._take(spi_reply(0x6020, b"\x00"), t=t0 + 0.035)
    pad.poll(dt=DT)
    assert pad.motion.take_turn() == pytest.approx(one)    # once each, not twice
    reader._take(spi_reply(0x6020, b"\x00"), t=t0 + 0.04)
    pad.poll(dt=DT)
    assert pad.motion.take_turn() == (0.0, 0.0, 0.0)       # a reply alone turns nothing
