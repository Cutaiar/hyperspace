"""The Reverb G2 tape reader, calibration, clock fit and integration."""

from __future__ import annotations

import json
import math
import struct

import numpy as np
import pytest

from tools import wmr_imu as M
from tools import wmr_probe as P


def _i24(v: int) -> bytes:
    return (int(v) & 0xFFFFFF).to_bytes(3, "little")


def report(accel=(0, 0, 480_000), gyro=(0, 0, 0), ticks=0, restart=False) -> bytes:
    b = bytes([0, 0xFF, 0xF7, 0x7F, 0, 0, 0, 80])
    b += b"".join(_i24(v) for v in accel) + struct.pack("<h", 300)
    b += b"".join(_i24(v) for v in gyro) + struct.pack("<I", ticks & 0xFFFFFFFF)
    rest = bytearray(12)
    rest[6] = 0x02 if restart else 0x03
    return bytes([P.INPUT_REPORT]) + b + bytes(rest)


def write_tape(path, rows, t0=50.0):
    with path.open("w") as f:
        f.write(json.dumps({"t0_monotonic": t0, "host": "x", "tick_s": P.TICK_S}) + "\n")
        for t, side, r in rows:
            f.write(json.dumps({"t": t, "side": side, "r": r.hex()}) + "\n")
        f.write(json.dumps({"t": 9.0, "note": "hello"}) + "\n")


def calibration(tmp_path, mix=None, bias=(0.0, 0.0, 0.0)):
    mix = np.eye(3) if mix is None else mix
    def coeffs(vals):
        return [c for v in vals for c in (v, 0, 0, 0)]

    sensors = [{"Id": f"CALIBRATION_InertialSensorId_{which}",
                "SensorType": f"CALIBRATION_InertialSensorType_{kind}",
                "MixingMatrixTemperatureModel": coeffs(np.asarray(mix).ravel()),
                "BiasTemperatureModel": coeffs(bias),
                "Rt": {"Rotation": list(np.eye(3).ravel()), "Translation": [0.01, 0, 0]}}
               for which in M.SENSORS for kind in ("Gyro", "Accelerometer")]
    leds = [{"Position": [math.cos(a) * 0.05, math.sin(a) * 0.05, 0.0], "Normal": [0, 0, 1]}
            for a in np.linspace(0, 2 * math.pi, 32, endpoint=False)]
    path = tmp_path / "c.right-config.json"
    path.write_text(json.dumps({"CalibrationInformation": {"InertialSensors": sensors,
                                                           "ControllerLeds": leds}}))
    return path


def test_the_tape_reads_absolute_arrivals_unwraps_the_clock_and_skips_restart_reports(tmp_path):
    start = (1 << 32) - 100_000
    rows = [(0.001, "right", report(ticks=start, restart=True))]
    rows += [(0.005 * i, "right", report(ticks=start + 50_000 * i)) for i in range(1, 6) if i != 3]
    rows += [(0.01, "left", report(ticks=7))]
    path = tmp_path / "t.jsonl"
    write_tape(path, rows)
    header, notes, s = M.read_tape(path)
    assert header["t0_monotonic"] == 50.0 and notes == [{"t": 9.0, "note": "hello"}]
    r = s["right"]
    assert len(r.t) == 4 and r.t[0] == pytest.approx(50.005)
    assert np.all(np.diff(r.ticks) > 0) and r.ticks[-1] - r.ticks[0] == 200_000
    assert r.lost == 1 and r.period == pytest.approx(0.005)
    assert len(s["left"].t) == 1


def test_a_tape_without_a_header_keeps_its_own_times(tmp_path):
    path = tmp_path / "old.jsonl"
    path.write_text(json.dumps({"t": 1.5, "side": "left", "r": report(ticks=3).hex()}) + "\n")
    header, _, s = M.read_tape(path)
    assert header == {} and s["left"].t[0] == 1.5


def test_the_calibration_mixes_the_scaled_reading_then_takes_the_bias_away_or_adds_it(tmp_path):
    mix = np.array([[1.0, 0.1, 0.0], [0.0, 2.0, 0.0], [0.0, 0.0, 1.0]])
    path = calibration(tmp_path, mix, (0.5, 0.0, -0.5))
    raw = np.array([[P.ACCEL_PER_MPS2, P.ACCEL_PER_MPS2, 0.0]])
    c = M.Calibration.load(path, "Undefined")
    np.testing.assert_allclose(c.accel_si(raw), [[0.6, 2.0, 0.5]])
    np.testing.assert_allclose(M.Calibration.load(path, "Undefined", -1).accel_si(raw), [[1.6, 2.0, -0.5]])
    np.testing.assert_allclose(c.gyro_si(np.array([[1e5, 0, 0]])), [[0.5, 0.0, 0.5]])
    assert c.leds.shape == (32, 3) and np.allclose(c.ring_centre, 0, atol=1e-12)
    np.testing.assert_allclose(c.accel.translation, [0.01, 0, 0])


def test_the_lower_edge_clock_fit_finds_offset_and_rate_under_late_arrivals():
    rng = np.random.default_rng(1)
    ts = np.arange(0, 120, 0.005)
    late = rng.exponential(0.008, len(ts)) + 0.025 * (rng.random(len(ts)) < 0.5)
    t = 1000.0 + ts * (1 + 40e-6) + 0.003 + late
    f = M.fit_clock(ts, t)
    assert f.ppm == pytest.approx(40, abs=2)
    assert f.to_mac(0) == pytest.approx(1000.003, abs=0.0005)
    assert f.edge_rms_ms < 1 and abs(f.drift_ppm) < 5
    assert f.late_ms_p95 > 20


def test_a_steady_turn_integrates_to_its_angle_and_gravity_pulls_back_a_tilt():
    ts = np.arange(201) * 0.005
    q = M.integrate_orientation(ts, np.tile([0.0, 0.0, 1.0], (201, 1)))
    x = M.rotate(q[-1], [1.0, 0.0, 0.0])
    assert math.atan2(x[1], x[0]) == pytest.approx(1.0, abs=1e-6)
    tilted = M.from_gravity([0.0, math.sin(0.2), math.cos(0.2)])
    up = np.tile([0.0, 0.0, M.G], (2000, 1))
    ts = np.arange(2000) * 0.005
    q = M.integrate_orientation(ts, np.zeros((2000, 3)), up, kp=2.0, q0=tilted)
    assert M.rotate(q[-1], [0, 0, 1.0])[2] > 0.9999


def test_the_velocity_reset_holds_a_still_controller_where_the_raw_integral_runs_off():
    n = 1000
    ts = np.arange(n) * 0.005
    acc = np.tile([0.05, 0.0, M.G], (n, 1))
    q = np.tile([1.0, 0, 0, 0], (n, 1))
    free, _ = M.integrate_position(ts, q, acc)
    held, _ = M.integrate_position(ts, q, acc, still=np.ones(n, bool))
    assert np.linalg.norm(free[-1]) > 0.5 * 0.05 * ts[-1] ** 2 * 0.9
    assert np.linalg.norm(held[-1]) == 0.0


def test_still_stretches_are_found_and_short_ones_dropped():
    ts = np.arange(3000) * 0.005
    gyro = np.zeros((3000, 3))
    gyro[1000:1100] = 1.0
    acc = np.tile([0, 0, M.G], (3000, 1))
    st = M.segments(M.still_mask(gyro, acc, ts), ts, 1.0)
    assert len(st) == 2 and st[0][0] == 0 and st[1][1] == 3000


def test_the_report_runs_on_a_still_tape(tmp_path):
    rows = [(0.005 * i + 0.01, "right", report(gyro=(100, 0, 0), ticks=50_000 * i)) for i in range(1200)]
    path = tmp_path / "rest.jsonl"
    write_tape(path, rows)
    out = M.report(path, calibration(tmp_path), None, "ICM20602", 1.0, None, None, faces=True)
    assert out["side"] == "right" and out["lost"] == 0
    assert out["still"]["choices"]["ICM20602-bias"]["gyro_bias_rad_s"][0] == pytest.approx(1e-3)
    assert out["still"]["raw_accel_norm_g"] == pytest.approx(480_000 / P.ACCEL_PER_MPS2 / M.G, abs=1e-4)
    assert len(out["faces"]) == 1
