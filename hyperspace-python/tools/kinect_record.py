#!/usr/bin/env python3
"""Record a Kinect's point cloud with its depth pictures, for the body fit.

    uv run python tools/kinect_record.py OUT.npz [--seconds 60] [--countdown 5]
        [--near 0.5] [--far 3.5] [--centre 2.0] [--step 2] [--no-mirror]
        [--depth-step 2]

Opens the sensor directly (quit Hyperspace first), counts down, then keeps
every depth frame for `--seconds`: the cloud `kinect.deproject` makes of it
(the same placement the app's Kinect device takes), the picture itself at
every `--depth-step`-th pixel and row, how the cloud was made from it, and
the accelerometer's reading. The file is a `devices.write_clouds` recording:
a recorded cloud in the meta controller (``meta.clouds``) plays it (and fits
a body to it) with no sensor,
and `tools/body_replay.py` fits one and draws what it found.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hyperspace import devices, kinect, kinectwire


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("out", type=Path)
    ap.add_argument("--seconds", type=float, default=60.0)
    ap.add_argument("--countdown", type=float, default=5.0)
    ap.add_argument("--near", type=float, default=0.5)
    ap.add_argument("--far", type=float, default=3.5)
    ap.add_argument("--centre", type=float, default=2.0)
    ap.add_argument("--step", type=int, default=2)
    ap.add_argument("--no-mirror", dest="mirror", action="store_false")
    ap.add_argument("--depth-step", type=int, default=2)
    a = ap.parse_args()
    o = kinect.Options.of({"near": a.near, "far": a.far, "centre": a.centre, "step": a.step,
                           "mirror": a.mirror})
    s = kinectwire.Sensor(o)
    clouds, pics, accel, stamps = [], [], [], []
    s.open()
    try:
        end = time.monotonic() + a.countdown
        while (left := end - time.monotonic()) > 0:
            s.read()
            s.poll(time.monotonic())
            print(f"\rrecording in {left:4.1f} s", end="", flush=True)
        print(f"\rrecording {a.seconds:g} s …        ", flush=True)
        t0 = time.monotonic()
        while time.monotonic() - t0 < a.seconds:
            got = s.read()
            now = time.monotonic()
            s.poll(now)
            if got is None:
                continue
            depth = got[0]
            pts, _ = kinect.deproject(depth, s.focal or kinect.FOCAL, o)
            clouds.append(pts)
            pics.append(depth[::a.depth_step, ::a.depth_step].copy())
            accel.append(None if s.tilt is None else s.tilt[2])
            stamps.append(now - t0)
    finally:
        s.close()
    if not clouds:
        sys.exit("no depth frames came")
    rate = (len(stamps) - 1) / (stamps[-1] - stamps[0]) if len(stamps) > 1 else 30.0
    view = {"focal": s.focal or kinect.FOCAL, "width": kinect.W, "height": kinect.H,
            "centre": o.centre, "mirror": 1 if o.mirror else 0, "step": o.step}
    devices.write_clouds(a.out, clouds, rate, depth=pics, view=view, accel=accel)
    seen = [a for a in accel if a is not None]
    print(f"{len(clouds)} frames at {rate:.1f} fps, {np.mean([len(c) for c in clouds]):.0f} "
          f"points a frame, focal {view['focal']:.1f} px, accel "
          f"{np.mean(seen, axis=0).round(2).tolist() if seen else 'none'} → {a.out} "
          f"({a.out.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
