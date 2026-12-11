"""The controller–ring fusion, on a synthetic controller: a known path, its
accelerometer with a bias, and ring fixes from a camera."""

from __future__ import annotations

import json
import math
import struct

import numpy as np
import pytest

from tools import wmr_fuse as F
from tools import wmr_imu as M
from tools import wmr_probe as P

RATE = 200
SECONDS = 8.0
BIAS = np.array([0.05, -0.04, 0.0])          # m/s², the accelerometer's, uncalibrated
GYRO_BIAS = (300, -200, 0)                    # raw counts: 3 and 2 mrad/s, never calibrated out
T_CAM = np.array([0.0, 0.2, 2.0])
LEVER = np.array([-0.01, 0.0, 0.0])           # the ring's centre less the accelerometer's place
T0 = 100.0


def path(t):
    """Still for 1 s, three loops that start and end at rest on the same
    spot, then still: position and acceleration in the IMU's world (+z up)."""
    tau = np.clip(np.asarray(t) - 1.0, 0, 6.0)
    w, r = 2 * math.pi / 2.0, 0.3
    on = ((np.asarray(t) > 1.0) & (np.asarray(t) < 7.0)).astype(float)
    p = np.stack([r * (1 - np.cos(w * tau)), 0.5 * r * (1 - np.cos(2 * w * tau)),
                  0.1 * (1 - np.cos(w * tau))], -1)
    a = np.stack([r * w * w * np.cos(w * tau), 2 * r * w * w * np.cos(2 * w * tau),
                  0.1 * w * w * np.cos(w * tau)], -1) * on[..., None]
    return p, a


def _i24(v: int) -> bytes:
    return (int(v) & 0xFFFFFF).to_bytes(3, "little")


def report(accel, ticks) -> bytes:
    b = bytes([0, 0xFF, 0xF7, 0x7F, 0, 0, 0, 80])
    b += b"".join(_i24(v) for v in accel) + struct.pack("<h", 300)
    b += b"".join(_i24(v) for v in GYRO_BIAS) + struct.pack("<I", ticks & 0xFFFFFFFF)
    rest = bytearray(12)
    rest[6] = 0x03
    return bytes([P.INPUT_REPORT]) + b + bytes(rest)


def write_tape(file):
    ts = np.arange(int(SECONDS * RATE)) / RATE
    _, a = path(ts)
    raw = np.round((a + [0, 0, M.G] + BIAS) * P.ACCEL_PER_MPS2).astype(int)
    with file.open("w") as f:
        f.write(json.dumps({"t0_monotonic": T0, "host": "x", "tick_s": P.TICK_S}) + "\n")
        for t, acc in zip(ts, raw):
            arrive = math.ceil(t / 0.025 - 1e-6) * 0.025 + 0.002     # in 25 ms batches, 2 ms late at least
            f.write(json.dumps({"t": arrive, "side": "right",
                                "r": report(acc, round(t / P.TICK_S)).hex()}) + "\n")


def calibration(file):
    def coeffs(vals):
        return [c for v in vals for c in (v, 0, 0, 0)]
    sensors = [{"Id": f"CALIBRATION_InertialSensorId_{which}",
                "SensorType": f"CALIBRATION_InertialSensorType_{kind}",
                "MixingMatrixTemperatureModel": coeffs(np.eye(3).ravel()),
                "BiasTemperatureModel": coeffs((0, 0, 0)),
                "Rt": {"Rotation": list(np.eye(3).ravel()), "Translation": list(-LEVER)}}
               for which in M.SENSORS for kind in ("Gyro", "Accelerometer")]
    leds = [{"Position": [math.cos(a) * 0.05, math.sin(a) * 0.05, 0.0], "Normal": [0, 0, 1]}
            for a in np.linspace(0, 2 * math.pi, 32, endpoint=False)]
    file.write_text(json.dumps({"CalibrationInformation": {"InertialSensors": sensors,
                                                           "ControllerLeds": leds}}))


def truth_cam(t, yaw=0.0):
    p, _ = path(np.asarray(t) - T0)
    return p @ F.alignment([0, 1, 0], yaw).T + T_CAM


def write_rings(file, latency=0.0, yaw=0.0, seed=1):
    rng = np.random.default_rng(seed)
    with file.open("w") as f:
        for tc in np.arange(0.5, SECONDS, 1 / 30):
            p = truth_cam(T0 + tc, yaw) + LEVER @ F.alignment([0, 1, 0], yaw).T + rng.normal(0, 0.005, 3)
            other = p + [0.6, 0, 0]                     # the other controller's ring
            f.write(json.dumps({"t": T0 + tc + latency, "rings": [
                {"xyz": p.round(4).tolist()}, {"xyz": other.round(4).tolist()}]}) + "\n")


@pytest.fixture
def rig(tmp_path):
    write_tape(tmp_path / "tape.jsonl")
    calibration(tmp_path / "c.json")
    write_rings(tmp_path / "rings.jsonl")
    _, _, s = M.read_tape(tmp_path / "tape.jsonl")
    return tmp_path, F.Motion.of(s["right"], M.Calibration.load(tmp_path / "c.json"))


def error(m, r, yaw=0.0):
    ok = ~np.isnan(r.p[:, 0])
    return m.tm[ok], np.linalg.norm(r.p[ok] - truth_cam(m.tm[ok], yaw), axis=1)


def test_the_ring_fixes_hold_a_path_the_accelerometer_alone_loses(rig):
    folder, m = rig
    fixes = F.read_rings(folder / "rings.jsonl", 0.0)
    rot = F.alignment([0, 1, 0], 0.0)
    t, bare = error(m, F.run(m, fixes[:1], rot))
    assert bare[np.searchsorted(t, T0 + 5.5)] > 0.10
    t, fused = error(m, F.run(m, fixes, rot))
    assert fused[t > T0 + 2.0].max() < 0.03


def test_a_late_fix_is_applied_at_its_capture_time_by_replay(rig, tmp_path):
    folder, m = rig
    write_rings(tmp_path / "late.jsonl", latency=0.06)
    rot = F.alignment([0, 1, 0], 0.0)
    on_time = F.run(m, F.read_rings(folder / "rings.jsonl", 0.0), rot)
    late = F.run(m, F.read_rings(tmp_path / "late.jsonl", 0.06), rot)
    ok = ~np.isnan(on_time.p[:, 0]) & ~np.isnan(late.p[:, 0])
    assert np.abs(on_time.p[ok] - late.p[ok]).max() < 1e-3
    assert late.rejected == 0 and late.used == on_time.used


def test_the_yaw_between_imu_and_camera_is_found_from_the_fixes(rig, tmp_path):
    _, m = rig
    write_rings(tmp_path / "turned.jsonl", yaw=30.0)
    yaw = F.best_yaw(m, F.read_rings(tmp_path / "turned.jsonl", 0.0), [0, 1, 0], 6.0)
    assert abs(yaw - 30.0) < 3.0


def test_the_cli_reports_held_out_fixes_gaps_and_marks(rig):
    folder, _ = rig
    (folder / "marks.json").write_text(json.dumps([[0.6, 0.9], [7.2, 7.9]]))
    out = folder / "out.json"
    args = [str(folder / "tape.jsonl"), "--config", str(folder / "c.json"),
            "--rings", str(folder / "rings.jsonl"), "--yaw", "0", "--marks", str(folder / "marks.json"),
            "--json", str(out), "--plot", str(folder / "p.png")]
    assert F.main([*args, "--every", "2", "--gap", "4:5"]) == 0
    d = json.loads(out.read_text())
    assert d["held_out"] > 50 and d["held_out_error"]["rms_cm"] < 3.0
    assert d["gaps"]["4:5"]["error_at_0_5s_cm"] is not None
    assert d["marks_cm"]["corrected"][1] < 3.0 < d["marks_cm"]["uncorrected"][1]
    assert (folder / "p.png").exists()
