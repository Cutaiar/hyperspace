#!/usr/bin/env python3
"""Fuse a Reverb G2 controller's motion sensors with the Kinect's fixes of
its LED ring (or the body fit's wrist), offline, and say how well the
position holds.

    uv run python tools/wmr_fuse.py TAPE --config CFG.json --rings RINGS.jsonl
        [--side right] [--sensor ICM20602] [--sign 1] [--mode ring|wrist|both|none]
        [--wrists WRISTS.jsonl] [--latency S] [--every N] [--gap A:B ...]
        [--marks MARKS.json] [--yaw DEG] [--up X,Y,Z] [--no-lever] [--gate M]
        [--json OUT] [--plot OUT.png]

`--mode none` uses the first ring fix only, to place the start: the
uncorrected path, in the same frame as the others.

**The filter.** Orientation from the gyro, its tilt pulled towards gravity
(`wmr_imu.integrate_orientation`, Mahony) only where the controller is
still for `STEADY_S`: turning slower than `wmr_imu.GYRO_STILL`, |a| within
`wmr_imu.ACCEL_STILL` of g, and the accelerometer's spread under
`STEADY_SPREAD`. A steady push sideways passes the |a| test alone (2 m/s²
sideways reads within 10 % of g) and a pull there tilts the world; a slow
smooth push with no turn cannot be told from a tilt at all. Position from a linear
Kalman filter per axis of the camera's frame (position, velocity,
accelerometer bias; one covariance shared by the three axes, as their
dynamics and noise are the same), driven by the calibrated accelerometer
turned into the world with gravity taken out, and corrected by each fix.

**Frames.** Fixes are in the camera's frame as `ring_find.py` writes them:
x right, y up, z the distance along the axis. The IMU's world has +z up
(`wmr_imu.from_gravity`). The turn between them takes the IMU's up onto
`--up` (default +y: the Kinect level) and then turns about it by a yaw:
`--yaw`, or the one, searched over the first `--align-s` seconds of fixes,
whose fixes the filter predicts best (the median distance of each fix from
the prediction).

**Time.** The sensor clock is mapped to the Mac's by `wmr_imu.fit_clock`.
A fix's capture time is its arrival minus `--latency`. The fixes and the
samples are taken in the order they arrived; a fix is applied at the last
sample at or before its capture time and the samples since are run again
from there (a replay from the stored states), as a live filter would.

**The lever.** The ring's centre (the mean LED position) is not where the
accelerometer sits (its placement's translation): the difference, turned by
the orientation, connects the two. `--no-lever` drops it.

**Which ring.** Of a frame's rings, the one nearest the predicted ring; it
is used only within `--gate` metres, the gate grown by 1 m/s for each
second since the last fix used. The first fix (the brightest ring) starts
the filter.

**What it says** (`--json`): fixes used, held out and rejected; each fix's
distance from the prediction before its update (the innovation), its rms
and 95th percentile; with `--every N` the same for the fixes held out
(every one but each N-th), which is the error of the path between the
fixes it keeps; for each `--gap A:B` (seconds after the tape began) the
error 0.5 s into the gap and the time after it until a fix lands within
3 cm; with `--marks` (a JSON list of [from, to] windows, seconds after the
tape began, when the controller sat on one mark) each window's mean
position's distance from the first window's, corrected and uncorrected.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

try:
    from tools import wmr_imu as M
except ImportError:  # run as a script: tools/ is the first path entry
    import wmr_imu as M

SIGMA_ACCEL = 0.5        # m/s²: the accelerometer's error in the world (noise and turn error)
SIGMA_BIAS = 0.01        # m/s² a √s: how fast the bias wanders
SIGMA_RING = 0.02        # m: a ring fix
SIGMA_WRIST = 0.06       # m: a wrist fix
GATE = 0.15              # m
GATE_GROWTH = 1.0        # m/s: the gate grows this much a second since the last fix used
SETTLE = 0.03            # m: after a gap, settled when a fix lands this close
KP = 1.0                 # the Mahony pull's gain
STEADY_S = 0.25          # s: the pull acts only where the controller is still this long:
STEADY_SPREAD = 0.05     # m/s², the accelerometer's spread about its mean over that window


@dataclass
class Fix:
    """One frame's candidates (K×3, camera frame, metres), when it was
    captured and when it arrived."""
    tc: float
    arrive: float
    xyz: np.ndarray
    kind: str = "ring"


def read_rings(path: Path, latency: float) -> list[Fix]:
    out = []
    for line in Path(path).read_text().splitlines():
        if not line.strip():
            continue
        d = json.loads(line)
        xyz = [r["xyz"] for r in d.get("rings", ()) if r.get("xyz")]
        if xyz:
            out.append(Fix(d["t"] - latency, d["t"], np.array(xyz, np.float64)))
    return out


def read_wrists(path: Path, side: str, latency: float) -> list[Fix]:
    out = []
    for line in Path(path).read_text().splitlines():
        if line.strip():
            d = json.loads(line)
            if d.get("side") == side and d.get("xyz"):
                out.append(Fix(d["t"] - latency, d["t"], np.array([d["xyz"]], np.float64), "wrist"))
    return out


def from_to(a, b) -> np.ndarray:
    """The rotation matrix turning unit vector `a` onto unit vector `b`."""
    a, b = np.asarray(a, np.float64), np.asarray(b, np.float64)
    a, b = a / np.linalg.norm(a), b / np.linalg.norm(b)
    v, c = np.cross(a, b), float(a @ b)
    if c < -0.999999:
        p = np.array([1.0, 0, 0]) if abs(a[0]) < 0.9 else np.array([0, 1.0, 0])
        axis = np.cross(a, p)
        axis /= np.linalg.norm(axis)
        return 2 * np.outer(axis, axis) - np.eye(3)
    k = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + k + k @ k / (1 + c)


def about(axis, deg: float) -> np.ndarray:
    u = np.asarray(axis, np.float64) / np.linalg.norm(axis)
    k = np.array([[0, -u[2], u[1]], [u[2], 0, -u[0]], [-u[1], u[0], 0]])
    a = np.radians(deg)
    return np.eye(3) + np.sin(a) * k + (1 - np.cos(a)) * k @ k


def alignment(up, yaw_deg: float) -> np.ndarray:
    """Camera from IMU world: the IMU's +z onto `up`, then `yaw_deg` about it."""
    return about(up, yaw_deg) @ from_to([0, 0, 1], up)


def spread(v: np.ndarray, ts: np.ndarray, window_s: float) -> np.ndarray:
    """Each sample's rms distance from the mean of the samples within
    ±`window_s`/2 of it (N×3 in, N out)."""
    if len(v) < 2:
        return np.zeros(len(v))
    k = max(1, round(window_s / float(np.median(np.diff(ts)))))
    w = np.ones(2 * (k // 2) + 1) / (2 * (k // 2) + 1)
    mean = np.stack([np.convolve(v[:, j], w, "same") for j in range(3)], -1)
    sq = np.convolve(((v - mean) ** 2).sum(axis=1), w, "same")
    return np.sqrt(sq)


@dataclass
class Motion:
    """One controller's samples ready for the filter: Mac times, and in the
    IMU's world the acceleration with gravity out and the lever arm."""
    tm: np.ndarray
    arrive: np.ndarray
    acc: np.ndarray
    lever: np.ndarray

    @classmethod
    def of(cls, s: M.Stream, cal: M.Calibration, use_lever: bool = True, kp: float = KP) -> Motion:
        clock = M.fit_clock(s.ts, s.t)
        acc, gyr = cal.accel_si(s.accel_raw), cal.gyro_si(s.gyro_raw)
        n0 = max(1, min(len(acc), 40))
        steady = M.still_mask(gyr, acc, s.ts, STEADY_S, M.GYRO_STILL, M.ACCEL_STILL) & \
            (spread(acc, s.ts, STEADY_S) < STEADY_SPREAD)
        pull = np.where(steady[:, None], acc, np.nan)      # nan: no pull at that sample
        q = M.integrate_orientation(s.ts, gyr, pull, kp, M.from_gravity(acc[:n0].mean(axis=0)))
        world = M.rotate(q, acc) - np.array([0.0, 0.0, M.G])
        arm = cal.ring_centre - cal.accel.translation if use_lever else np.zeros(3)
        return cls(clock.to_mac(s.ts), s.t, world, M.rotate(q, np.broadcast_to(arm, acc.shape)))


@dataclass
class Result:
    p: np.ndarray                                  # N×3 position, camera frame (the IMU's), nan before the start
    used: int = 0
    held: int = 0
    rejected: int = 0
    innov: list = field(default_factory=list)      # (tc, metres, held out)


def run(m: Motion, fixes: list[Fix], rot: np.ndarray, *, every: int = 1, gaps=(), gate: float = GATE,
        sigma_accel: float = SIGMA_ACCEL, sigma_bias: float = SIGMA_BIAS,
        sigma: dict | None = None, until: float | None = None) -> Result:
    """The filter over the samples, each fix applied at its capture time by
    replay, in the order things arrived. `gaps` are (from, to) Mac times
    whose fixes are measured but never applied."""
    sigma = sigma or {"ring": SIGMA_RING, "wrist": SIGMA_WRIST}
    n = len(m.tm) if until is None else int(np.searchsorted(m.tm, until))
    acc = m.acc[:n] @ rot.T
    lever = m.lever[:n] @ rot.T
    X = np.full((n, 3, 3), np.nan)                 # sample × axis × (p, v, b)
    P = np.zeros((n, 3, 3))
    res = Result(np.full((n, 3), np.nan))
    started = False
    last = -1                                      # the newest sample run
    last_used = -np.inf

    def step(i: int) -> None:
        if not started:
            return
        dt = m.tm[i] - m.tm[i - 1]
        F = np.array([[1, dt, -dt * dt / 2], [0, 1, -dt], [0, 0, 1]])
        g = np.array([dt * dt / 2, dt, 0])
        X[i] = X[i - 1] @ F.T + np.outer(acc[i - 1], g)
        Q = np.outer(g, g) * sigma_accel ** 2
        Q[2, 2] += sigma_bias ** 2 * dt
        P[i] = F @ P[i - 1] @ F.T + Q

    order = sorted(range(len(fixes)), key=lambda j: fixes[j].arrive)
    pending: list[tuple[int, Fix]] = []
    fi = 0
    while last < n - 1 or pending or fi < len(order):
        nxt = fixes[order[fi]].arrive if fi < len(order) else np.inf
        if last < n - 1 and m.arrive[last + 1] <= nxt:
            last += 1
            if last:
                step(last)
        elif fi < len(order):
            pending.append((order[fi], fixes[order[fi]]))
            fi += 1
        else:
            pending = [x for x in pending if x[1].tc <= m.tm[last]]
            if not pending:
                break
        if last < 0:
            continue
        ready = [x for x in pending if x[1].tc <= m.tm[last]]
        pending = [x for x in pending if x[1].tc > m.tm[last]]
        for j, f in ready:
            k = int(np.searchsorted(m.tm[:last + 1], f.tc, "right")) - 1
            if k < 0:
                continue
            arm = lever[k] if f.kind == "ring" else np.zeros(3)
            if not started:
                X[k] = 0.0
                X[k, :, 0] = f.xyz[0] - arm
                P[k] = np.diag([sigma[f.kind] ** 2, 1.0, 0.1 ** 2])
                started = True
                last_used = f.tc
                res.used += 1
                for i in range(k + 1, last + 1):
                    step(i)
                continue
            pred = X[k, :, 0] + arm
            d = np.linalg.norm(f.xyz - pred, axis=1)
            c = int(d.argmin())
            held = (every > 1 and j % every) or any(a <= f.tc < b for a, b in gaps)
            res.innov.append((f.tc, float(d[c]), bool(held)))
            if d[c] > gate + GATE_GROWTH * max(0.0, f.tc - last_used):
                res.rejected += 1
                continue
            if held:
                res.held += 1
                continue
            r = sigma[f.kind] ** 2
            K = P[k][:, 0] / (P[k][0, 0] + r)
            X[k] = X[k] + np.outer(f.xyz[c] - pred, K)
            P[k] = P[k] - np.outer(K, P[k][0])
            res.used += 1
            last_used = f.tc
            for i in range(k + 1, last + 1):
                step(i)
    res.p = X[:, :, 0].copy()
    return res


def best_yaw(m: Motion, fixes: list[Fix], up, align_s: float, **kw) -> float:
    """The yaw whose fixes, over the first `align_s` seconds of them, lie
    nearest the filter's predictions: 15° steps, then 1° about the best."""
    if not fixes:
        return 0.0
    t_end = min(f.tc for f in fixes) + align_s
    first = [f for f in fixes if f.tc <= t_end]

    def cost(yaw: float) -> float:
        r = run(m, first, alignment(up, yaw), until=t_end, **kw)
        d = [x[1] for x in r.innov]
        return float(np.median(d)) if d else np.inf

    coarse = min(range(0, 360, 15), key=cost)
    return float(min(np.arange(coarse - 14, coarse + 15, 1.0), key=cost)) % 360


def stats(d: list[float]) -> dict:
    if not d:
        return {"n": 0}
    a = np.asarray(d) * 100
    return {"n": len(a), "rms_cm": round(float(np.sqrt(np.mean(a ** 2))), 2),
            "p95_cm": round(float(np.percentile(a, 95)), 2), "max_cm": round(float(a.max()), 2)}


def gap_report(r: Result, a: float, b: float) -> dict:
    inside = [x for x in r.innov if a <= x[0] < b]
    at = min(inside, key=lambda x: abs(x[0] - (a + 0.5)), default=None)
    after = [x for x in r.innov if x[0] >= b and not x[2]]
    settled = next((x[0] - b for x in after if x[1] < SETTLE), None)
    return {"error_at_0_5s_cm": round(at[1] * 100, 2) if at else None,
            "settle_s": round(settled, 3) if settled is not None else None}


def marks_report(p: np.ndarray, tm: np.ndarray, windows) -> list:
    means = []
    for a, b in windows:
        sel = (tm >= a) & (tm < b) & ~np.isnan(p[:, 0])
        means.append(p[sel].mean(axis=0) if sel.any() else None)
    first = means[0] if means else None
    return [None if (x is None or first is None) else round(float(np.linalg.norm(x - first)) * 100, 2)
            for x in means]


def plot(r: Result, t0: float, path: Path) -> None:
    from PIL import Image, ImageDraw
    w, h = 1200, 400
    img = Image.new("RGB", (w, h), (16, 16, 16))
    dr = ImageDraw.Draw(img)
    if r.innov:
        t = np.array([x[0] for x in r.innov]) - t0
        span = max(float(t.max()), 1e-6)
        top = 0.2                                  # m at the top of the plot
        for cm in (3, 6, 10):
            y = h - cm / 100 / top * h
            dr.line([(0, y), (w, y)], fill=(60, 60, 60))
            dr.text((3, y - 12), f"{cm} cm", fill=(120, 120, 120))
        for (tc, d, held), x in zip(r.innov, t):
            y = h - min(d, top) / top * h
            dr.point((x / span * (w - 1), y), fill=(255, 160, 0) if held else (0, 220, 120))
    dr.text((3, 3), "fix distance from the prediction over time: green used, amber held out",
            fill=(220, 220, 220))
    img.save(path)


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("tape", type=Path)
    ap.add_argument("--config", type=Path, required=True)
    ap.add_argument("--rings", type=Path)
    ap.add_argument("--wrists", type=Path)
    ap.add_argument("--side", default="right")
    ap.add_argument("--sensor", choices=M.SENSORS, default="ICM20602")
    ap.add_argument("--sign", type=float, choices=(1.0, -1.0), default=1.0)
    ap.add_argument("--mode", choices=("ring", "wrist", "both", "none"), default="ring")
    ap.add_argument("--latency", type=float, default=0.0, help="s, capture to arrival")
    ap.add_argument("--every", type=int, default=1)
    ap.add_argument("--gap", action="append", default=[], help="A:B seconds after the tape began")
    ap.add_argument("--marks", type=Path)
    ap.add_argument("--yaw", type=float)
    ap.add_argument("--align-s", type=float, default=10.0)
    ap.add_argument("--up", type=lambda s: [float(v) for v in s.split(",")], default=[0.0, 1.0, 0.0])
    ap.add_argument("--no-lever", dest="lever", action="store_false")
    ap.add_argument("--gate", type=float, default=GATE)
    ap.add_argument("--json", type=Path)
    ap.add_argument("--plot", type=Path)
    return ap


def main(argv=None) -> int:
    a = parser().parse_args(argv)
    header, _, streams = M.read_tape(a.tape)
    s = streams.get(a.side)
    if s is None:
        print(f"no {a.side} controller on the tape ({sorted(streams)})")
        return 1
    t0 = header.get("t0_monotonic", float(s.t[0]))
    m = Motion.of(s, M.Calibration.load(a.config, a.sensor, a.sign), a.lever)
    fixes: list[Fix] = []
    if a.mode in ("ring", "both", "none") and a.rings:
        fixes += read_rings(a.rings, a.latency)
    if a.mode in ("wrist", "both") and a.wrists:
        fixes += read_wrists(a.wrists, a.side, a.latency)
    fixes.sort(key=lambda f: f.tc)
    if a.mode == "none":
        fixes = fixes[:1]                          # the first fix only places the start
    gaps = [tuple(t0 + float(v) for v in g.split(":")) for g in a.gap]
    kw = {"gate": a.gate}
    yaw = a.yaw if a.yaw is not None else best_yaw(m, fixes, a.up, a.align_s, **kw)
    rot = alignment(a.up, yaw)
    r = run(m, fixes, rot, every=a.every, gaps=gaps, **kw)
    used = [x[1] for x in r.innov if not x[2]]
    held = [x[1] for x in r.innov if x[2] and not any(g0 <= x[0] < g1 for g0, g1 in gaps)]
    out = {"side": a.side, "mode": a.mode, "yaw_deg": round(yaw, 1), "latency_s": a.latency,
           "every": a.every, "fixes": len(fixes), "used": r.used, "held_out": r.held,
           "rejected": r.rejected, "innovation": stats(used), "held_out_error": stats(held),
           "gaps": {f"{g0 - t0:g}:{g1 - t0:g}": gap_report(r, g0, g1) for g0, g1 in gaps}}
    if a.marks:
        windows = [(t0 + w0, t0 + w1) for w0, w1 in json.loads(a.marks.read_text())]
        bare = run(m, fixes[:1], rot, every=1, **kw) if fixes else r
        out["marks_cm"] = {"corrected": marks_report(r.p, m.tm, windows),
                           "uncorrected": marks_report(bare.p, m.tm, windows)}
    print(json.dumps(out, indent=1))
    if a.json:
        a.json.write_text(json.dumps(out, indent=1))
    if a.plot:
        plot(r, t0, a.plot)
        print(f"plot → {a.plot}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
