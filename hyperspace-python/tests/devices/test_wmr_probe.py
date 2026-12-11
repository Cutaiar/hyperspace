"""The Reverb G2 probe's bytes: commands out, answers and input reports in,
the calibration's XOR, and the arrival timing."""

from __future__ import annotations

import json
import struct

from tools import wmr_probe as P
from tools.wmr_config_key import KEY


def _i24(v: int) -> bytes:
    return (v & 0xFFFFFF).to_bytes(3, "little")


def input_report(*, buttons=0, sx=0x7FF, sy=0x7FF, trigger=0, grip=0, face=0, battery=80,
                 accel=(0, 0, 49000), temp=300, gyro=(0, 0, 0), ticks=0) -> bytes:
    b = bytes([buttons, sx & 0xFF, (sx >> 8) & 0x0F | (sy & 0x0F) << 4, sy >> 4,
               trigger, grip, face, battery])
    b += b"".join(_i24(v) for v in accel) + struct.pack("<h", temp)
    b += b"".join(_i24(v) for v in gyro) + struct.pack("<I", ticks) + bytes(12)
    return bytes([P.INPUT_REPORT]) + b


def test_a_command_is_report_six_the_command_the_block_and_a_little_endian_address():
    c = P.fw_cmd(0x02, 0x03, 0xFFFFFFFF)
    assert len(c) == P.CMD_LEN
    assert c[:7] == bytes([0x06, 0x02, 0x03, 0xFF, 0xFF, 0xFF, 0xFF])
    assert set(c[7:]) == {0}
    assert P.fw_cmd(0x04, 0xC1, 0x02)[:7] == bytes([0x06, 0x04, 0xC1, 0x02, 0, 0, 0])


def test_an_answer_gives_its_echoes_what_is_left_and_only_its_own_length_of_data():
    r = bytes([0x02, 0, 0x02, 0, 0x03]) + struct.pack("<I", 500) + bytes([4]) + b"abcd" + bytes(64)
    a = P.parse_fw_response(r)
    assert (a.code, a.cmd_echo, a.block_echo, a.remain, a.data) == (0x02, 0x02, 0x03, 500, b"abcd")
    assert P.parse_fw_response(b"\x02\x00") is None


def test_the_calibration_is_the_json_after_two_length_bytes_xored_with_the_key():
    text = json.dumps({"CalibrationInformation": {
        "ControllerLeds": [{"Position": [0, 0, 0.05], "Normal": [0, 0, 1]}] * 32,
        "InertialSensors": [{"SensorType": "CALIBRATION_InertialSensorType_Gyro"}]}}).encode()
    assert len(text) > len(KEY)
    block = b"\x00\x10" + bytes(c ^ KEY[i % len(KEY)] for i, c in enumerate(text + b"\0\0"))
    got = P.deobfuscate(block)
    assert got == text
    s = P.summarise_config(got)
    assert s["parsed"] and s["leds"] == 32
    assert s["sensors"] == ["CALIBRATION_InertialSensorType_Gyro"]
    assert P.summarise_config(b"not json")["parsed"] is False


def test_an_input_report_decodes_buttons_stick_trigger_sensors_and_clock():
    r = input_report(buttons=0x01 | 0x04, sx=0xFFF, sy=0x000, trigger=255, grip=128, face=0x02,
                     accel=(-49000, 0, 49000 * 2), gyro=(100000, -100000, 0), ticks=123456)
    x = P.decode_input(r)
    assert x.stick_click and x.menu and not x.home and x.a_x and not x.b_y
    assert x.stick[0] == 1.0 and x.stick[1] < -0.99
    assert x.trigger == 1.0 and abs(x.grip - 128 / 255) < 1e-9
    assert x.accel_raw == (-49000, 0, 98000)
    assert abs(x.accel_g[2] - 2 / P.G) < 1e-6
    assert x.gyro_raw == (100000, -100000, 0)
    assert abs(x.gyro_dps[0] - 57.29578) < 1e-3
    assert x.ticks == 123456 and x.temperature == 300
    assert x.buttons() == "stick menu A/X"


def test_only_a_45_byte_report_one_is_an_input():
    assert P.decode_input(input_report()[:-1]) is None
    assert P.decode_input(b"\x02" + input_report()[1:]) is None


def test_timing_counts_bursts_lost_samples_and_other_reports():
    t = P.Timing()
    tick = 0
    now = 0.0
    for i in range(100):
        tick += 20000 if i != 50 else 60000        # 2 ms a sample; two lost at 50
        now += 0.0001 if i % 4 else 0.0079         # four a Bluetooth packet
        t.add(now, input_report(ticks=tick & 0xFFFFFFFF))
    t.add(now, b"\x06" + bytes(10))
    s = t.summary()
    assert s["reports"] == 100
    assert s["sample_rate_hz"] == 500.0
    assert s["lost_samples"] == 2
    assert s["in_bursts"] == 75            # 99 gaps, 24 of them a new packet
    assert s["other_reports"] == {"0x06": 1}


def test_the_sensor_clock_wraps_without_a_lost_sample():
    t = P.Timing()
    for k in range(5):
        t.add(k * 0.002, input_report(ticks=(0xFFFFFFFF - 30000 + k * 20000) & 0xFFFFFFFF))
    assert t.summary()["lost_samples"] == 0


def test_controllers_are_picked_by_id_or_name_once_a_path():
    devs = [
        {"vendor_id": 0x045E, "product_id": 0x066A, "path": b"a", "product_string": "Motion controller - Left"},
        {"vendor_id": 0x045E, "product_id": 0x066A, "path": b"a", "product_string": "Motion controller - Left"},
        {"vendor_id": 0x1234, "product_id": 0x1, "path": b"b", "product_string": "Motion controller - Right"},
        {"vendor_id": 0x05AC, "product_id": 0x2, "path": b"c", "product_string": "Keyboard"},
    ]
    found = P.controllers(lambda v, p: devs)
    assert [d["path"] for d in found] == [b"a", b"b"]
    assert [P.side_of(d) for d in found] == ["left", "right"]


class FakeController:
    """Answers the connect sequence as the controller is described to: report
    0x06 for a reset or restart, report 0x02 in chunks of 60 for a block."""

    def __init__(self, blocks: dict[int, bytes]):
        self.blocks, self.sent, self.queue = blocks, [], []

    def write(self, data) -> int:
        data = bytes(data)
        self.sent.append(data)
        if data[1] in (0x00, 0x04):
            self.queue.append(bytes([0x06, 0, data[1], 0]) + bytes(74))
        elif data[1] == P.FW_READ:
            blk, addr = data[2], struct.unpack_from("<I", data, 3)[0]
            whole = self.blocks[blk]
            at = 0 if addr == 0xFFFFFFFF else len(whole) - addr
            chunk = whole[at:at + 60]
            remain = len(whole) - at - len(chunk)
            self.queue.append(bytes([0x02, 0, 0x02, 0, blk]) + struct.pack("<I", remain)
                              + bytes([len(chunk)]) + chunk.ljust(68, b"\0"))
        return len(data)

    def read(self, n, timeout_ms):
        return self.queue.pop(0) if self.queue else b""

    def close(self):
        pass


def test_connect_reads_the_three_blocks_saves_the_calibration_and_turns_the_sensors_on(tmp_path):
    text = json.dumps({"CalibrationInformation": {"ControllerLeds": [{"Position": [1, 2, 3]}] * 3,
                                                   "InertialSensors": []}}).encode()
    b0 = bytearray(0x40)
    struct.pack_into("<I", b0, 0x14, 0x1234ABCD)
    struct.pack_into("<H", b0, 0x34, len(text) + 2)
    b3 = bytearray(0x94)
    b3[0x84:0x8C] = b"SERIAL01"
    b2 = b"\x00\x00" + bytes(c ^ KEY[i % len(KEY)] for i, c in enumerate(text))
    fake = FakeController({0: bytes(b0), 3: bytes(b3), 2: b2})
    info = {"path": b"x", "product_string": "Motion controller - Right"}
    c = P.Controller(info, P.Tape(None), dev=fake)
    out = c.connect(tmp_path / "found.json")
    assert out["reset_answered"] and out["restart_answered"]
    assert out["fw_revision"] == "1234abcd" and out["serial"] == "SERIAL01"
    assert out["config"]["leds"] == 3
    assert (tmp_path / "found.right-config.json").read_bytes() == text
    assert fake.sent[-2][:5] == P.STATUS_ON and fake.sent[-1][:5] == P.SENSORS_ON
    assert all(len(s) == P.CMD_LEN for s in fake.sent)


def test_a_tape_opens_with_the_absolute_monotonic_time_its_t_counts_from(tmp_path):
    path = tmp_path / "t.jsonl"
    tape = P.Tape(path)
    tape.report("right", tape.t0 + 0.5, b"\x01\x02")
    tape.close()
    first, second = (json.loads(x) for x in path.read_text().splitlines())
    assert first["t0_monotonic"] == tape.t0 and first["tick_s"] == P.TICK_S and "host" in first
    assert second == {"t": 0.5, "side": "right", "r": "0102"}
