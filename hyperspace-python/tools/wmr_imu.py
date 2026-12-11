#!/usr/bin/env python3
"""Read a Reverb G2 controller tape, calibrate its motion sensors and say
how fast they drift.

    uv run python tools/wmr_imu.py TAPE --config CFG.json [--side right]
        [--sensor ICM20602|Undefined] [--sign 1|-1] [--from S] [--to S]
        [--faces] [--json OUT]

A tape is `wmr_probe.py --record`'s: a header line with the absolute
`time.monotonic()` its `t` counts from, then a line a report. The config is
the calibration `wmr_probe.py` saves (``<out>.<side>-config.json``).

**The calibration.** It lists two gyros and two accelerometers, by Id
(``ICM20602`` and ``Undefined``), each with a mixing matrix and a bias as
cubics in temperature, a placement (`Rt`) and noise. Which pair the report
carries, and whether the bias is added or taken away, the calibration does
not say: `Calibration.load` takes `which` and `sign`, and the report prints
every choice side by side so the still and six-face numbers decide. The
temperature models are evaluated at 0 (the report's temperature unit is
unknown; every listed model is constant).

**The clock.** The sensor stamps each sample with a 32-bit, 100 ns clock
(it wraps every 429.5 s); `read_tape` unwraps it. A report reaches the Mac
only ever late (batched by Bluetooth), so `fit_clock` fits sensor time to
Mac time along the lower edge of the arrivals.

**What it prints** (JSON): the samples, losses and clock fit; for the still
stretches, the raw means, then per choice the gyro's mean (the bias left
after calibration), the yaw it drifts in a minute integrated from the gyro
alone, and |a| in g; the position a double integral reaches after 0.5, 1,
2 and 5 s of a still stretch (the floor of the uncorrected drift); and for
each move between two still stretches (a loop from a mark back to it), the
distance the uncorrected double integral puts between its start and its
end. `--faces` adds each still stretch's mean accelerometer vector and its
|a| error from 1 g, per choice: the six-face check.
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import wmr_probe as P

G = P.G
WRAP = 1 << 32
GYRO_STILL = 0.1            # rad/s: below this (raw) the controller may be still
ACCEL_STILL = 0.05 * G      # m/s²: | |a| − g | below this may be still
STILL_WINDOW_S = 0.1
GRAVITY_TOL = 0.1 * G       # the Mahony pull acts only while | |a| − g | is below this
SENSORS = ("ICM20602", "Undefined")
HORIZONS = (0.5, 1.0, 2.0, 5.0)


# ---- the tape ----

@dataclass
class Stream:
    """One controller's samples: arrival (absolute monotonic seconds), the
    sensor clock unwrapped (ticks of 100 ns), raw accelerometer and gyro
    counts (N×3), temperature and the Windows button."""
    t: np.ndarray
    ticks: np.ndarray
    accel_raw: np.ndarray
    gyro_raw: np.ndarray
    temperature: np.ndarray
    home: np.ndarray

    @property
    def ts(self) -> np.ndarray:
        """The sensor clock in seconds from its first sample."""
        return (self.ticks - self.ticks[0]) * P.TICK_S

    @property
    def period(self) -> float:
        d = np.diff(self.ticks)
        return float(np.median(d)) * P.TICK_S if len(d) else 0.0

    @property
    def lost(self) -> int:
        d = np.diff(self.ticks)
        if not len(d):
            return 0
        step = np.median(d)
        return int(np.clip(np.round(d / step) - 1, 0, None).sum())

    def cut(self, i0: int, i1: int) -> Stream:
        return Stream(*(getattr(self, k)[i0:i1] for k in
                        ("t", "ticks", "accel_raw", "gyro_raw", "temperature", "home")))


def unwrap_ticks(ticks) -> np.ndarray:
    """A 32-bit clock as a running int64 count: every step taken modulo 2**32."""
    a = np.asarray(ticks, np.int64)
    if not len(a):
        return a
    return a[0] + np.concatenate([[0], np.cumsum(np.diff(a) % WRAP)])


def is_sample(x: P.Input) -> bool:
    """False for the report after a sensor restart: zero sensors, 0x02 in `rest[6]`."""
    return not (x.rest[6] == 0x02 or (not any(x.accel_raw) and not any(x.gyro_raw)))


def read_tape(path: Path) -> tuple[dict, list[dict], dict[str, Stream]]:
    """The header (`{}` for a tape without one, its `t` then taken as
    absolute), the notes, and each side's samples."""
    header: dict = {}
    notes: list[dict] = []
    rows: dict[str, list] = {}
    with Path(path).open() as f:
        for i, line in enumerate(f):
            if not line.strip():
                continue
            d = json.loads(line)
            if i == 0 and "t0_monotonic" in d:
                header = d
                continue
            if "note" in d:
                notes.append(d)
                continue
            x = P.decode_input(bytes.fromhex(d.get("r", "")))
            if x is None or not is_sample(x):
                continue
            rows.setdefault(d["side"], []).append((d["t"], x))
    t0 = header.get("t0_monotonic", 0.0)
    out = {}
    for side, xs in rows.items():
        out[side] = Stream(
            t=np.array([t0 + t for t, _ in xs]),
            ticks=unwrap_ticks([x.ticks for _, x in xs]),
            accel_raw=np.array([x.accel_raw for _, x in xs], np.float64),
            gyro_raw=np.array([x.gyro_raw for _, x in xs], np.float64),
            temperature=np.array([x.temperature for _, x in xs], np.float64),
            home=np.array([x.home for _, x in xs]))
    return header, notes, out


# ---- the calibration ----

@dataclass
class Part:
    """One sensor's calibration: mix (3×3), bias (3), and its placement in
    the controller (rotation 3×3, translation in metres)."""
    id: str
    mix: np.ndarray
    bias: np.ndarray
    rotation: np.ndarray
    translation: np.ndarray


def _poly(coeffs, n: int, temperature: float) -> np.ndarray:
    c = np.asarray(coeffs, np.float64).reshape(n, 4)
    return c @ np.array([1.0, temperature, temperature ** 2, temperature ** 3])


@dataclass
class Calibration:
    """The calibration for one choice of sensor pair and bias sign, and the
    LED model: positions and normals (32×3, metres) and the ring's centre."""
    accel: Part
    gyro: Part
    leds: np.ndarray
    normals: np.ndarray
    sign: float = 1.0

    @property
    def ring_centre(self) -> np.ndarray:
        return self.leds.mean(axis=0)

    @classmethod
    def load(cls, path: Path, which: str = "ICM20602", sign: float = 1.0,
             temperature: float = 0.0) -> Calibration:
        info = json.loads(Path(path).read_text())["CalibrationInformation"]
        parts = {}
        for s in info["InertialSensors"]:
            if not s["Id"].endswith(which):
                continue
            kind = "accel" if s["SensorType"].endswith("Accelerometer") else "gyro"
            rt = s.get("Rt", {})
            parts[kind] = Part(s["Id"], _poly(s["MixingMatrixTemperatureModel"], 9, temperature)
                               .reshape(3, 3), _poly(s["BiasTemperatureModel"], 3, temperature),
                               np.array(rt.get("Rotation", np.eye(3).ravel())).reshape(3, 3),
                               np.array(rt.get("Translation", [0, 0, 0]), np.float64))
        if set(parts) != {"accel", "gyro"}:
            raise ValueError(f"{path}: no accelerometer and gyro with Id …{which}")
        leds = info.get("ControllerLeds") or []
        return cls(parts["accel"], parts["gyro"],
                   np.array([x["Position"] for x in leds], np.float64).reshape(-1, 3),
                   np.array([x["Normal"] for x in leds], np.float64).reshape(-1, 3), sign)

    def accel_si(self, raw: np.ndarray) -> np.ndarray:
        """m/s², N×3."""
        return (np.asarray(raw) / P.ACCEL_PER_MPS2) @ self.accel.mix.T - self.sign * self.accel.bias

    def gyro_si(self, raw: np.ndarray) -> np.ndarray:
        """rad/s, N×3."""
        return (np.asarray(raw) * P.GYRO_RAD_PER_COUNT) @ self.gyro.mix.T - self.sign * self.gyro.bias


# ---- the clock ----

@dataclass
class ClockFit:
    """Mac time = offset + slope × sensor seconds, along the arrivals' lower edge."""
    offset: float
    slope: float
    edge_rms_ms: float
    late_ms_p50: float
    late_ms_p95: float
    drift_ppm: float

    @property
    def ppm(self) -> float:
        return (self.slope - 1.0) * 1e6

    def to_mac(self, ts) -> np.ndarray:
        return self.offset + self.slope * np.asarray(ts)

    def summary(self) -> dict:
        return {"slope_ppm": round(self.ppm, 1), "edge_rms_ms": round(self.edge_rms_ms, 3),
                "late_ms_p50": round(self.late_ms_p50, 2), "late_ms_p95": round(self.late_ms_p95, 2),
                "half_to_half_drift_ppm": round(self.drift_ppm, 1)}


def _edge(ts: np.ndarray, t: np.ndarray, window_s: float) -> tuple[float, float, np.ndarray]:
    """The line under the arrivals: fitted to each window's earliest
    arrival, three times, each time against the last line."""
    slope, offset = np.polyfit(ts, t, 1)
    bins = np.floor((ts - ts[0]) / window_s).astype(int)
    keep = np.arange(len(ts))
    for _ in range(3):
        r = t - (offset + slope * ts)
        order = np.lexsort((r, bins))
        first = np.r_[True, bins[order][1:] != bins[order][:-1]]
        keep = order[first]
        if len(keep) < 2:
            break
        slope, offset = np.polyfit(ts[keep], t[keep], 1)
    return float(offset), float(slope), keep


def fit_clock(ts, arrival, window_s: float = 1.0) -> ClockFit:
    """`ts` sensor seconds, `arrival` Mac seconds, same length."""
    ts, t = np.asarray(ts, np.float64), np.asarray(arrival, np.float64)
    offset, slope, keep = _edge(ts, t, window_s)
    r = t - (offset + slope * ts)
    late = r - r[keep].min()
    edge = r[keep]
    half = len(ts) // 2
    drift = 0.0
    if half > 10 and ts[-1] - ts[0] > 4 * window_s:
        _, s1, _ = _edge(ts[:half], t[:half], window_s)
        _, s2, _ = _edge(ts[half:], t[half:], window_s)
        drift = (s2 - s1) * 1e6
    return ClockFit(offset, slope, float(np.sqrt(np.mean(edge ** 2))) * 1e3,
                    float(np.percentile(late, 50)) * 1e3, float(np.percentile(late, 95)) * 1e3, drift)


# ---- orientation and position ----

def qmul(a, b):
    aw, ax, ay, az = a
    bw, bx, by, bz = b
    return (aw * bw - ax * bx - ay * by - az * bz, aw * bx + ax * bw + ay * bz - az * by,
            aw * by - ax * bz + ay * bw + az * bx, aw * bz + ax * by - ay * bx + az * bw)


def rotate(q, v) -> np.ndarray:
    """v (3 or N×3) turned by unit quaternion(s) q (w, x, y, z; 4 or N×4)."""
    q, v = np.asarray(q, np.float64), np.asarray(v, np.float64)
    w, u = q[..., :1], q[..., 1:]
    t = 2.0 * np.cross(u, v)
    return v + w * t + np.cross(u, t)


def from_gravity(accel_body) -> tuple[float, float, float, float]:
    """The turn taking the measured up (the accelerometer at rest) onto world +z."""
    a = np.asarray(accel_body, np.float64)
    a = a / np.linalg.norm(a)
    z = np.array([0.0, 0.0, 1.0])
    c = float(a @ z)
    if c < -0.999999:
        return (0.0, 1.0, 0.0, 0.0)
    axis = np.cross(a, z)
    q = np.array([1.0 + c, *axis])
    q /= np.linalg.norm(q)
    return tuple(q)


def integrate_orientation(ts, gyro, accel=None, kp: float = 0.0, q0=(1.0, 0.0, 0.0, 0.0)) -> np.ndarray:
    """N×4 world-from-body quaternions, one a sample, from gyro (rad/s, N×3)
    on sensor seconds `ts`. With `kp` > 0 and `accel`, the tilt is pulled
    towards gravity (Mahony) wherever | |a| − g | < `GRAVITY_TOL`."""
    ts = np.asarray(ts, np.float64)
    gyro = np.asarray(gyro, np.float64)
    out = np.empty((len(ts), 4))
    q = tuple(float(x) for x in q0)
    out[0] = q
    for i in range(1, len(ts)):
        dt = ts[i] - ts[i - 1]
        wx, wy, wz = gyro[i - 1]
        if kp and accel is not None:
            a = accel[i - 1]
            n = math.sqrt(a[0] ** 2 + a[1] ** 2 + a[2] ** 2)
            if abs(n - G) < GRAVITY_TOL:
                w, x, y, z = q
                # world up in the body frame
                vx, vy, vz = 2 * (x * z - w * y), 2 * (y * z + w * x), w * w - x * x - y * y + z * z
                ax, ay, az = a[0] / n, a[1] / n, a[2] / n
                wx += kp * (ay * vz - az * vy)
                wy += kp * (az * vx - ax * vz)
                wz += kp * (ax * vy - ay * vx)
        rate = math.sqrt(wx * wx + wy * wy + wz * wz)
        if rate > 0.0:
            half = 0.5 * rate * dt
            k = math.sin(half) / rate
            q = qmul(q, (math.cos(half), wx * k, wy * k, wz * k))
        s = math.sqrt(sum(c * c for c in q))
        q = tuple(c / s for c in q)
        out[i] = q
    return out


def still_mask(gyro_raw_si, accel_si, ts, window_s: float = STILL_WINDOW_S,
               gyro_max: float = GYRO_STILL, accel_tol: float = ACCEL_STILL) -> np.ndarray:
    """True where every sample within ±`window_s`/2 turns slower than
    `gyro_max` and reads | |a| − g | under `accel_tol`."""
    ok = (np.linalg.norm(gyro_raw_si, axis=1) < gyro_max) & \
         (np.abs(np.linalg.norm(accel_si, axis=1) - G) < accel_tol)
    if not len(ok):
        return ok
    period = float(np.median(np.diff(ts))) if len(ts) > 1 else 1.0
    k = max(1, round(window_s / period))
    bad = np.convolve((~ok).astype(int), np.ones(2 * (k // 2) + 1, int), mode="same")
    return bad == 0


def segments(mask, ts, min_s: float) -> list[tuple[int, int]]:
    """The runs of True at least `min_s` long, as [i0, i1) index pairs."""
    m = np.r_[False, np.asarray(mask, bool), False]
    d = np.diff(m.astype(int))
    starts, ends = np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]
    return [(int(a), int(b)) for a, b in zip(starts, ends) if ts[b - 1] - ts[a] >= min_s]


def integrate_position(ts, quats, accel, still=None) -> tuple[np.ndarray, np.ndarray]:
    """Position and velocity (N×3, world, metres) from the accelerometer
    (m/s², body) turned into the world, gravity taken out; the velocity is
    zeroed wherever `still` is True."""
    ts = np.asarray(ts, np.float64)
    a = rotate(quats, accel) - np.array([0.0, 0.0, G])
    p, v = np.zeros((len(ts), 3)), np.zeros((len(ts), 3))
    for i in range(1, len(ts)):
        if still is not None and still[i]:
            p[i] = p[i - 1]
            continue
        dt = ts[i] - ts[i - 1]
        v[i] = v[i - 1] + a[i - 1] * dt
        p[i] = p[i - 1] + v[i - 1] * dt + 0.5 * a[i - 1] * dt * dt
    return p, v


def yaw_drift(ts, quats, gyro) -> float:
    """°/min: the turn about world up, the gyro's rate turned into the world
    and integrated, as a straight line's slope."""
    ts = np.asarray(ts)
    rate = rotate(quats, gyro)[:, 2]
    yaw = np.concatenate([[0.0], np.cumsum(rate[:-1] * np.diff(ts))])
    return float(np.polyfit(ts, np.degrees(yaw), 1)[0] * 60.0) if len(ts) > 2 else 0.0


# ---- the report ----

def _choices(config: Path) -> dict[str, Calibration]:
    out = {}
    for which in SENSORS:
        for sign in (1.0, -1.0):
            try:
                out[f"{which}{'-' if sign > 0 else '+'}bias"] = Calibration.load(config, which, sign)
            except ValueError:
                pass
    return out


def still_report(s: Stream, stretches, choices: dict[str, Calibration]) -> dict:
    idx = np.concatenate([np.arange(a, b) for a, b in stretches])
    longest = max(stretches, key=lambda ab: ab[1] - ab[0])
    out = {"seconds": round(float(sum(s.ts[b - 1] - s.ts[a] for a, b in stretches)), 1),
           "raw_gyro_mean_dps": np.degrees(s.gyro_raw[idx].mean(0) * P.GYRO_RAD_PER_COUNT).round(3).tolist(),
           "raw_accel_mean_g": (s.accel_raw[idx].mean(0) / P.ACCEL_PER_MPS2 / G).round(4).tolist(),
           "raw_accel_norm_g": round(float(np.linalg.norm(s.accel_raw[idx] / P.ACCEL_PER_MPS2, axis=1).mean() / G), 4),
           "choices": {}}
    a0, a1 = longest
    seg = s.cut(a0, a1)
    for name, cal in choices.items():
        g = cal.gyro_si(s.gyro_raw[idx])
        acc = cal.accel_si(s.accel_raw[idx])
        gs, accs = cal.gyro_si(seg.gyro_raw), cal.accel_si(seg.accel_raw)
        q = integrate_orientation(seg.ts, gs, q0=from_gravity(accs[: max(1, len(accs) // 20)].mean(0)))
        out["choices"][name] = {
            "gyro_bias_rad_s": g.mean(0).round(6).tolist(),
            "gyro_bias_deg_min": np.degrees(g.mean(0) * 60).round(2).tolist(),
            "yaw_drift_deg_min": round(yaw_drift(seg.ts, q, gs), 3),
            "accel_norm_g": round(float(np.linalg.norm(acc, axis=1).mean() / G), 4)}
    return out


def drift_growth(s: Stream, stretch, cal: Calibration) -> dict:
    """How far a double integral wanders over a still stretch, no correction."""
    seg = s.cut(*stretch)
    acc, gyr = cal.accel_si(seg.accel_raw), cal.gyro_si(seg.gyro_raw)
    q = integrate_orientation(seg.ts, gyr, q0=from_gravity(acc[: max(1, len(acc) // 20)].mean(0)))
    p, _ = integrate_position(seg.ts, q, acc)
    return {f"{h:g}s_cm": round(float(np.linalg.norm(p[np.searchsorted(seg.ts, h)])) * 100, 2)
            for h in HORIZONS if h <= seg.ts[-1]}


def loops_report(s: Stream, stretches, cal: Calibration) -> list[dict]:
    """Each move between two still stretches, integrated from the first's
    mean (its tilt from gravity) with no correction: the end's distance from
    the start is the error when the move returns to its mark."""
    out = []
    for (a0, a1), (b0, b1) in itertools.pairwise(stretches):
        seg = s.cut(a0, b1)
        acc, gyr = cal.accel_si(seg.accel_raw), cal.gyro_si(seg.gyro_raw)
        q = integrate_orientation(seg.ts, gyr, acc, kp=1.0, q0=from_gravity(acc[: a1 - a0].mean(0)))
        p, _ = integrate_position(seg.ts, q, acc, still=np.r_[np.ones(a1 - a0, bool), np.zeros(b1 - a1, bool)])
        start, end = a1 - a0, b0 - a0
        moving = seg.ts[end] - seg.ts[start]
        row = {"start_s": round(float(s.t[a1] - s.t[0]), 2), "moving_s": round(float(moving), 2),
               "return_error_cm": round(float(np.linalg.norm(p[end] - p[start])) * 100, 1)}
        for h in HORIZONS:
            if h <= moving:
                i = start + int(np.searchsorted(seg.ts[start:] - seg.ts[start], h))
                row[f"at_{h:g}s_cm"] = round(float(np.linalg.norm(p[i] - p[start])) * 100, 1)
        out.append(row)
    return out


def faces_report(s: Stream, stretches, choices: dict[str, Calibration]) -> list[dict]:
    out = []
    for a, b in stretches:
        row = {"start_s": round(float(s.t[a] - s.t[0]), 2), "seconds": round(float(s.ts[b - 1] - s.ts[a]), 1),
               "raw_g": (s.accel_raw[a:b].mean(0) / P.ACCEL_PER_MPS2 / G).round(4).tolist()}
        for name, cal in choices.items():
            m = cal.accel_si(s.accel_raw[a:b]).mean(0) / G
            row[name] = {"g": m.round(4).tolist(), "norm_error_g": round(float(np.linalg.norm(m) - 1), 4)}
        out.append(row)
    return out


def report(tape: Path, config: Path, side: str | None, which: str, sign: float,
           t_from: float | None, t_to: float | None, faces: bool) -> dict:
    header, notes, streams = read_tape(tape)
    if not streams:
        raise SystemExit("no samples in the tape")
    side = side or next(iter(streams))
    s = streams[side]
    t0 = s.t[0]
    lo = 0 if t_from is None else int(np.searchsorted(s.t - t0, t_from))
    hi = len(s.t) if t_to is None else int(np.searchsorted(s.t - t0, t_to))
    s = s.cut(lo, hi)
    choices = _choices(config)
    cal = Calibration.load(config, which, sign)
    still = still_mask(s.gyro_raw * P.GYRO_RAD_PER_COUNT, s.accel_raw / P.ACCEL_PER_MPS2, s.ts)
    stretches = segments(still, s.ts, 1.0)
    clock = fit_clock(s.ts, s.t)
    out = {"tape": str(tape), "side": side, "sides": sorted(streams), "header": header,
           "samples": len(s.t), "seconds": round(float(s.ts[-1]), 1),
           "sample_rate_hz": round(1 / s.period, 1) if s.period else None, "lost": s.lost,
           "lost_pct": round(100 * s.lost / (len(s.t) + s.lost), 2), "clock": clock.summary(),
           "still_stretches": [(round(float(s.t[a] - t0), 1), round(float(s.ts[b - 1] - s.ts[a]), 1))
                               for a, b in stretches],
           "choice": f"{which} sign {sign:+g}", "notes": len(notes)}
    if stretches:
        out["still"] = still_report(s, stretches, choices)
        out["still_drift_growth"] = drift_growth(s, max(stretches, key=lambda ab: ab[1] - ab[0]), cal)
        out["loops"] = loops_report(s, stretches, cal)
    if faces:
        out["faces"] = faces_report(s, segments(still, s.ts, 5.0), choices)
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("tape", type=Path)
    ap.add_argument("--config", type=Path, required=True)
    ap.add_argument("--side", choices=("left", "right"))
    ap.add_argument("--sensor", choices=SENSORS, default="ICM20602")
    ap.add_argument("--sign", type=float, choices=(1.0, -1.0), default=1.0,
                    help="+1: calibrated = mix·raw − bias; −1: + bias")
    ap.add_argument("--from", dest="t_from", type=float, help="seconds from the side's first sample")
    ap.add_argument("--to", dest="t_to", type=float)
    ap.add_argument("--faces", action="store_true", help="the six-face check: still stretches ≥ 5 s")
    ap.add_argument("--json", type=Path)
    a = ap.parse_args(argv)
    out = report(a.tape, a.config, a.side, a.sensor, a.sign, a.t_from, a.t_to, a.faces)
    text = json.dumps(out, indent=1)
    print(text)
    if a.json:
        a.json.write_text(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
