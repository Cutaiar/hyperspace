"""A pad with outputs is a sink: its channel values become Effects, written
only on change, and encoded into each family's output report — fake hidapi
devices, no controller."""

import struct
import time as _time

from support.pads_hid import EDGE, FakeDev, stepped
from support.pads_nintendo import JOYCON_L, FakeJoyCon, full_report
from support.pads_nintendo import stepped as joycon_stepped
from support.pads_sony import bt_report, usb_report

from hyperspace import devices
from hyperspace.pads import hid, nintendo, sony
from hyperspace.params import Registry

DUALSENSE_BT = {"path": b"ds-1", "vendor_id": 0x054C, "product_id": 0x0CE6,
                "usage_page": 1, "usage": 5, "bus_type": 2}


def test_sink_rows_become_one_effects_written_only_on_change():
    ident = ((0, 0, 255), 1)
    e = devices.pad_effects({}, ident)
    assert e.light == (0, 0, 255) and e.players == 0x04
    ch = devices.SINK_CHANNEL
    e = devices.pad_effects({ch["light.hue"]: 0.0, ch["light.level"]: 0.5, ch["rumble.low"]: 1.0,
                             ch["trigger.right"]: 1.0, ch["players"]: 0.6, ch["mic"]: 1.0}, ident)
    assert e.light == (128, 0, 0)                            # red at half level
    assert e.rumble_low == 1.0 and e.right.mode == "resist" and e.right.strength == 1.0
    assert e.players == 0b111 and e.mic == 1
    assert devices.pad_effects({ch["light.white"]: 1.0}, ident).light == (255, 255, 255)
    assert devices.pad_effects({ch["rumble.high"]: float("nan")}, ident).rumble_high == 0.0

    dev = FakeDev()
    r = stepped(EDGE, dev)
    r._take(bytes(usb_report()))
    r._write(dev)
    assert dev.writes == []                                  # nothing asked yet
    r.send(sony.Effects(light=(255, 0, 0)))
    r._write(dev)
    first, report = dev.writes
    assert first[1 + sony.C_FLAGS2] == sony.F2_LIGHT_SETUP and first[1 + sony.C_LIGHT_SETUP] == 2
    assert len(report) == 64 and tuple(report[1 + sony.C_RGB:1 + sony.C_RGB + 3]) == (255, 0, 0)
    r.send(sony.Effects(light=(255, 0, 0)))
    r._sent_t = 0.0
    r._write(dev)
    assert len(dev.writes) == 2                              # the same effects: no write


def test_a_recording_blinks_the_light_bar_red_and_pulses_the_mic_light():
    was = sony.Effects(light=(0, 0, 255), players=sony.player_bits(1), rumble_low=0.4,
                       left=sony.Trigger("resist", start=0.15, strength=0.5))
    full = devices.recording_effects(was, 10.0)
    dim = devices.recording_effects(was, 10.0 + devices.RECORD_BLINK_S / 2)
    assert full.light == devices.RECORD_LIGHT and full.mic == devices.MIC_PULSE
    assert dim.mic == devices.MIC_PULSE
    assert dim.light[0] < full.light[0] and dim.light[0] > 0 and dim.light[1:] == (0, 0)
    assert devices.recording_effects(was, 11.0).key() == full.key()     # the blink comes round
    for e in (full, dim):                                   # the rest is as it was
        assert (e.players, e.rumble_low, e.left) == (was.players, was.rumble_low, was.left)
    assert was.light == (0, 0, 255) and was.mic == 0

    # the pad device shows it while `record.on` is on, and the pad's own colour once it is off
    class Io:
        on, model = True, hid.models.MODELS["dualsense"]

        def send_effects(self, e):
            self.sent = e
    state = {"on": False}
    reg = Registry()
    reg.toggle("record.on", "Record", lambda: state["on"], lambda v: state.update(on=bool(v)),
               group="output", persist=False, modulatable=False)
    dev = devices.PadDevice("pad", {"light": "#00ff00"}, io=Io())
    dev.send(reg, None)
    assert dev.io.sent.light == (0, 255, 0) and dev.io.sent.mic == 0
    state["on"] = True
    dev.send(reg, None)
    assert dev.io.sent.light[1:] == (0, 0) and dev.io.sent.light[0] > 0
    assert dev.io.sent.mic == devices.MIC_PULSE
    state["on"] = False
    dev.send(reg, None)
    assert dev.io.sent.light == (0, 255, 0) and dev.io.sent.mic == 0


def test_outputs_go_quiet_when_the_reader_stops():
    class Slow(FakeDev):
        def read(self, n, timeout=0):
            _time.sleep(0.002)
            return list(usb_report()) if timeout else []
    dev = Slow()
    r = hid.HidPad(EDGE, opener=lambda i: dev)
    r.send(sony.Effects(light=(9, 9, 9), rumble_low=1.0, right=sony.Trigger("resist", 0.1, 1.0)))
    deadline = _time.monotonic() + 2
    while len(dev.writes) < 2 and _time.monotonic() < deadline:
        _time.sleep(0.01)
    r.close()
    r._thread.join(1)
    last = dev.writes[-1][1:]
    assert last[sony.C_RUMBLE_LOW] == 0 and last[sony.C_TRIGGER_RIGHT] == sony.T_OFF
    assert tuple(last[sony.C_RGB:sony.C_RGB + 3]) == (9, 9, 9)


def test_a_joycons_rumble_is_refreshed_while_on():
    dev = FakeJoyCon(reports=[full_report()] * 40)
    r = joycon_stepped(JOYCON_L, dev)
    dev.writes.clear()
    r._take(full_report())
    r._write(dev)
    assert dev.writes == []
    r.send(sony.Effects(players=sony.player_bits(1)))
    r._write(dev)
    # the first send: the rumble (0x10, reply-free) and the lights (a 0x30 subcommand)
    assert [w[0] for w in dev.writes] == [nintendo.RUMBLE_ID, nintendo.OUT_ID]
    assert dev.writes[1][10] == nintendo.SUB_LEDS and dev.writes[1][11] == 0b0001
    r._sent_t = 0.0
    r.send(sony.Effects(players=sony.player_bits(1)))
    r._write(dev)
    assert len(dev.writes) == 2                                       # the same, no rumble: no write
    r.send(sony.Effects(players=sony.player_bits(1), rumble_high=0.5))
    r._sent_t = 0.0
    r._write(dev)
    r._sent_t -= nintendo.RUMBLE_REFRESH_S
    r._write(dev)
    # rumble on, then refreshed: 0x10 both times, never a subcommand (no 0x21
    # reply to push the newest input frame aside) while the lights stand
    assert [w[0] for w in dev.writes[2:]] == [nintendo.RUMBLE_ID, nintendo.RUMBLE_ID]
    assert dev.writes[-1][2:6] == nintendo.rumble_bytes(0.5, 0.0)
    r.send(sony.Effects(players=sony.player_bits(3), rumble_high=0.5))
    r._sent_t = 0.0
    r._write(dev)
    assert [w[0] for w in dev.writes[4:]] == [nintendo.RUMBLE_ID, nintendo.OUT_ID]   # lights changed
    assert dev.writes[-1][11] == 0b0111
    r._neutral(dev)
    assert dev.writes[-1][0] == nintendo.RUMBLE_ID and dev.writes[-1][2:6] == nintendo.RUMBLE_NEUTRAL


def test_output_reports_encode_the_effects():
    # the Sony report at its offsets
    e = sony.Effects(light=(10, 20, 30), players=sony.player_bits(2), mic=1,
                     rumble_low=1.0, rumble_high=0.5,
                     right=sony.Trigger("resist", 0.15, 1.0))
    usb = sony.output_report(e, bluetooth=False, usb_len=64)
    assert len(usb) == 64 and usb[0] == 0x02
    c = usb[1:]
    assert c[sony.C_FLAGS0] & sony.F0_HAPTICS and c[sony.C_FLAGS2] & sony.F2_RUMBLE_V2
    assert (c[sony.C_RUMBLE_LOW], c[sony.C_RUMBLE_HIGH]) == (255, 128)
    assert tuple(c[sony.C_RGB:sony.C_RGB + 3]) == (10, 20, 30)
    assert c[sony.C_PLAYERS] == 0x0A | sony.PLAYERS_INSTANT and c[sony.C_MIC_LED] == 1
    assert c[sony.C_TRIGGER_RIGHT] == 0x21 and c[sony.C_TRIGGER_LEFT] == 0x05
    v1 = sony.output_report(e, bluetooth=False, rumble_v2=False, usb_len=48)
    assert len(v1) == 48 and v1[1] & sony.F0_RUMBLE_V1 and not v1[1 + sony.C_FLAGS2] & 0x04
    bt = sony.output_report(e, bluetooth=True, seq=3)
    assert len(bt) == 78 and bt[1] == 0x30 and bt[2] == 0x10 and bt[3:50] == c[:47]
    assert sony.bt_crc_ok(bt, sony.BT_OUTPUT_SEED)
    assert [sony.player_bits(n) for n in range(6)] == [0, 0x04, 0x0A, 0x15, 0x1B, 0x1F]
    assert e.key() == sony.Effects(**e.__dict__).key()

    # the official trigger forms
    off = sony.trigger_block(sony.Trigger())
    assert off == bytes([0x05]) + bytes(10)
    assert sony.trigger_block(sony.Trigger("resist", strength=0.01)) == off   # rounds to 0: off
    full = sony.trigger_block(sony.Trigger("resist", start=0.0, strength=1.0))
    assert full[0] == 0x21 and struct.unpack_from("<H", full, 1)[0] == 0x3FF
    assert struct.unpack_from("<I", full, 3)[0] == sum(7 << (3 * z) for z in range(10))
    half = sony.trigger_block(sony.Trigger("resist", start=0.5, strength=0.5))
    mask = struct.unpack_from("<H", half, 1)[0]
    assert mask == sum(1 << z for z in range(4, 10))       # zones from position round(4.5) = 4
    pulse = sony.trigger_block(sony.Trigger("pulse", start=0.0, strength=1.0, freq=30))
    assert pulse[0] == 0x26 and pulse[9] == 30
    for block in (off, full, half, pulse):
        assert len(block) == 11 and block[0] not in (0xFC, 0xFD, 0xFE)

    # the USB length is learned, Bluetooth is framed
    dev = FakeDev(refuse={64})
    r = stepped(EDGE, dev)
    r._take(bytes(usb_report()))
    r.send(sony.Effects())
    r._write(dev)
    assert r.usb_len == 63 and {len(w) for w in dev.writes} == {63}
    bdev = FakeDev()
    b = stepped(DUALSENSE_BT, bdev)
    b._take(bt_report(bytes(usb_report())[1:]))
    b.send(sony.Effects(rumble_low=1.0))
    b._write(bdev)
    take, out = bdev.writes
    assert len(out) == 78 and sony.bt_crc_ok(out, sony.BT_OUTPUT_SEED)
    assert out[1] >> 4 == (take[1] >> 4) + 1                  # the sequence counts up
    assert out[3 + sony.C_FLAGS0] & sony.F0_RUMBLE_V1        # a DualSense below 0x0215: v1

    # Joy-Con rumble and player lights
    assert nintendo.rumble_bytes(0.0, 0.0) == nintendo.RUMBLE_NEUTRAL
    full = nintendo.rumble_bytes(1.0, 1.0)
    assert full[1] == 0xC8 + 0x01 and full[2:] == bytes((0x40, 0x72))     # the notes' maxima
    half = nintendo.rumble_bytes(0.5, 0.0)
    assert 0x01 < half[1] < 0xC9 and half[2:] == bytes((0x40, 0x40))
    assert nintendo._amp_code(0.0) == 0 and nintendo._amp_code(0.05) > 0
    assert nintendo._amp_code(0.23) <= nintendo._amp_code(0.231)       # monotone across the seams
    assert nintendo._amp_code(0.12) <= nintendo._amp_code(0.121)
    assert nintendo.player_leds(sony.player_bits(1)) == 0b0001
    assert nintendo.player_leds(sony.player_bits(3)) == 0b0111
    assert nintendo.player_leds(0x1F) == 0b1111 and nintendo.player_leds(0) == 0
    seqs = iter(range(3, 20))
    rum, out = nintendo.output_reports(sony.Effects(players=sony.player_bits(2), rumble_low=0.8),
                                       lambda: next(seqs))
    assert rum[0] == nintendo.RUMBLE_ID and rum[1] == 3 and rum[2:6] == rum[6:10]
    assert rum[2:6] == nintendo.rumble_bytes(0.0, 0.8)
    assert out[0] == 0x01 and out[1] == 4 and out[10] == nintendo.SUB_LEDS and out[11] == 0b0011
    assert out[2:6] == out[6:10] == nintendo.rumble_bytes(0.0, 0.8)
    assert nintendo.rumbling(sony.Effects(rumble_low=0.8)) and not nintendo.rumbling(sony.Effects())
    assert nintendo.subcommand(16, 0x40, b"\x01")[1] == 0            # the counter wraps at 16
    # the high band's code starts at 0x60 (80 Hz): a lower frequency is held there
    low = nintendo.rumble_bytes(0.5, 0.0, high_hz=60.0)
    assert low == nintendo.rumble_bytes(0.5, 0.0, high_hz=80.0)
    assert low[0] == 0 and low[1] == nintendo._amp_code(0.5) * 2    # the amplitude byte intact
