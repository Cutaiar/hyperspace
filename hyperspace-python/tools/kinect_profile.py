#!/usr/bin/env python3
"""Where a Kinect's depth frames go: a frame-timing profile of the device loop.

    uv run python tools/kinect_profile.py [--seconds 30] [--no-poll] [--picture]
        [--busy N] [--video off|color|ir] [--log OUT.json]

Opens the sensor directly (quit Hyperspace first) and runs the loop the
device thread runs (`KinectDevice._frames` and `_made`): `Sensor.read`, the
motor's `Sensor.poll` every `STATS_S`, `kinect.deproject`, and with
`--picture` the depth picture made as a held `/depth` picture makes it.
Every piece is timed per frame, and two things the loop cannot see are
listened to:

- **The camera's own clock.** libfreenect hands each depth frame the
  sensor's timestamp; a gap on that clock is a frame the camera made and
  libfreenect threw away (a packet lost on USB, a frame it could not
  assemble) — not one the loop was too slow to read.
- **libfreenect's notices** ("Lost N packets", "Invalid magic", a short
  frame), each with its time.

`--busy N` runs N pure-Python threads beside the loop, holding the
interpreter lock as the frame thread does. It prints the rate in each
second, the gaps between frames, and every gap over `--gap` ms with what
the loop was doing in it and what libfreenect said.
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hyperspace import kinect, kinectwire

LOG_NOTICE = 3           # libfreenect's level: packet losses and short frames are said at it


class Probe:
    """A `kinectwire.Sensor` whose depth callback and log are also written down."""

    def __init__(self, s: kinectwire.Sensor):
        self.s = s
        self.stamps: list[tuple[float, int]] = []          # (arrival, camera timestamp)
        self.notes: list[tuple[float, str]] = []
        depth, log = s._got_depth, s._log

        def got_depth(dev, data, ts):
            self.stamps.append((time.perf_counter(), int(ts)))
            depth(dev, data, ts)

        def said(ctx, level, msg):
            text = (msg or b"").decode("utf-8", "replace").strip()
            if text:
                self.notes.append((time.perf_counter(), text))
            log(ctx, level, msg)

        s._got_depth = got_depth
        s._log = said


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--seconds", type=float, default=30.0)
    ap.add_argument("--no-poll", dest="poll", action="store_false",
                    help="never read the motor (its blocking control transfer)")
    ap.add_argument("--picture", action="store_true", help="make the depth picture every frame")
    ap.add_argument("--busy", type=int, default=0, help="pure-Python threads holding the GIL")
    ap.add_argument("--video", default="off", choices=("off", "color", "ir"))
    ap.add_argument("--gap", type=float, default=100.0, help="ms: a gap this long is listed")
    ap.add_argument("--log", type=Path, help="write every frame's timings here as JSON")
    a = ap.parse_args()

    o = kinect.Options.of({"video": a.video})
    s = kinectwire.Sensor(o)
    probe = Probe(s)
    stop = threading.Event()

    def burn() -> None:
        x = 0
        while not stop.is_set():
            for i in range(10_000):
                x += i

    for _ in range(a.busy):
        threading.Thread(target=burn, daemon=True).start()

    rows: list[dict] = []
    s.open()
    s._lib.freenect_set_log_level(s._ctx, LOG_NOTICE)
    t_start = time.perf_counter()
    next_poll = 0.0
    it = {"events": 0.0, "poll": 0.0, "deproject": 0.0, "picture": 0.0, "loops": 0}
    try:
        while time.perf_counter() - t_start < a.seconds:
            t0 = time.perf_counter()
            got = s.read()
            t1 = time.perf_counter()
            it["events"] += t1 - t0
            it["loops"] += 1
            if a.poll and t1 >= next_poll:
                next_poll = t1 + kinect.STATS_S
                s.poll(time.monotonic())
            t2 = time.perf_counter()
            it["poll"] += t2 - t1
            if got is None:
                continue
            pts, _ = kinect.deproject(got[0], s.focal or kinect.FOCAL, o)
            t3 = time.perf_counter()
            it["deproject"] += t3 - t2
            if a.picture:
                kinect.depth_picture(got[0], o)
            t4 = time.perf_counter()
            it["picture"] += t4 - t3
            rows.append({"t": t4 - t_start, "points": len(pts),
                         "read": float((got[0] > 0).mean()),
                         **{k: round(v * 1000, 3) for k, v in it.items() if k != "loops"},
                         "loops": it["loops"]})
            it = dict.fromkeys(it, 0.0)
            it["loops"] = 0
    finally:
        stop.set()
        s.close()
    report(rows, probe, t_start, a)


def report(rows: list[dict], probe: Probe, t0: float, a) -> None:
    if len(rows) < 2:
        sys.exit("no depth frames came")
    t = np.array([r["t"] for r in rows])
    gaps = np.diff(t) * 1000
    secs = np.floor(t).astype(int)
    per_s = np.bincount(secs - secs.min())
    arr = np.array([p[0] - t0 for p in probe.stamps])
    cam = np.array([p[1] for p in probe.stamps], np.int64)
    dcam = np.diff(cam) & 0xFFFFFFFF
    tick = float(np.median(dcam)) if len(dcam) else 0.0
    missed = np.round(dcam / tick).astype(int) - 1 if tick else np.zeros(0, int)
    print(f"\n{len(rows)} frames in {t[-1] - t[0]:.1f} s: {len(rows) / (t[-1] - t[0]):.1f} fps mean; "
          f"per second min {per_s[1:-1].min() if len(per_s) > 2 else per_s.min()} "
          f"median {np.median(per_s[1:-1]) if len(per_s) > 2 else np.median(per_s):.0f} "
          f"max {per_s.max()}")
    print(f"gaps between frames ms: median {np.median(gaps):.1f}, 95th {np.percentile(gaps, 95):.1f}, "
          f"99th {np.percentile(gaps, 99):.1f}, worst {gaps.max():.1f}; "
          f"over {a.gap:.0f} ms: {(gaps > a.gap).sum()}")
    if tick:
        print(f"camera clock: {tick:.0f} ticks a frame; frames the camera made and libfreenect "
              f"did not deliver: {int(missed.clip(0).sum())} "
              f"({(missed > 0).sum()} holes, largest {int(missed.max()) if len(missed) else 0})")
    keys = ("events", "poll", "deproject", "picture")
    print("per frame ms (median / 95th / worst): " + ", ".join(
        f"{k} {np.median([r[k] for r in rows]):.1f}/{np.percentile([r[k] for r in rows], 95):.1f}"
        f"/{max(r[k] for r in rows):.1f}" for k in keys))
    pts = [r["points"] for r in rows]
    print(f"points a frame: median {np.median(pts):.0f}; share of pixels read: "
          f"median {np.median([r['read'] for r in rows]):.2f}")
    kinds: dict[str, int] = {}
    for _, m in probe.notes:
        k = m.split("]")[-1].strip()[:40]
        kinds[k] = kinds.get(k, 0) + 1
    print(f"libfreenect said {len(probe.notes)} things" + (": " if kinds else "") +
          "; ".join(f"{n}× {k}" for k, n in sorted(kinds.items(), key=lambda kv: -kv[1])[:6]))
    long = np.nonzero(gaps > a.gap)[0]
    if len(long):
        print(f"\ngaps over {a.gap:.0f} ms:")
    for i in long[:40]:
        r, lo, hi = rows[i + 1], t[i], t[i + 1]
        hole = 0
        if tick:
            j = int(np.searchsorted(arr, hi, "right")) - 1     # the frame delivered at `hi`
            if 1 <= j <= len(missed):
                hole = int(missed[j - 1])
        notes = [m for tt, m in probe.notes if lo - 0.05 <= tt - t0 <= hi + 0.05]
        print(f"  {lo:7.2f} s  {gaps[i]:6.0f} ms  camera skipped {hole}  "
              f"events {r['events']:.0f} poll {r['poll']:.0f} deproject {r['deproject']:.0f} "
              f"picture {r['picture']:.0f} ms over {r['loops']} pumps"
              + (f"  | {notes[0][:70]}" + (f" (+{len(notes) - 1})" if len(notes) > 1 else "")
                 if notes else ""))
    if a.log:
        a.log.write_text(json.dumps({"frames": rows, "camera": probe.stamps,
                                     "notes": probe.notes, "t0": t0}))
        print(f"→ {a.log}")


if __name__ == "__main__":
    main()
