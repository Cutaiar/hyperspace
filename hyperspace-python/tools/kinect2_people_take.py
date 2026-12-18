#!/usr/bin/env python3
"""Takes of a Kinect v2's infrared and depth, and what the people tracker
finds in them with the infrared cut by the depth and without.

    T="uv run python tools/kinect2_people_take.py"
    $T record OUT.npz [--seconds 60] [--rate 5] [--role room2]
    $T replay TAKE.npz [--people N] [--cut off] [--cut FAR,KERNEL,FILL ...]
    $T sheet TAKE.npz OUT.png [--cut FAR,KERNEL,FILL] [--frames 8]

**record** opens the sensor itself (Hyperspace must be closed), reads the
infrared with every depth picture, as the device does while the people are
asked for, and keeps `rate` pairs a second for `seconds`, with how the depth
makes the cloud (`view`: focal, width, height, centre, mirror) and the
entry's `near` and `far`. The entry is the config's of kind ``kinect2`` and
`role`, its defaults without one. No crop quad applies.

**replay** runs Apple Vision's body pose (`peopletrack.VisionPose`, the
app's), `people.lift` and `people.Tracks` over the take once per setting:
``off`` (no cut) and each ``FAR,KERNEL,FILL`` (FAR in metres or ``far`` for
the take's, FILL ``black`` or ``grey``); with no `--cut`, off and every
kernel 3, 5, 7 × fill at the take's far. A take holds `--people` real
people (0 for an empty room): the tracks found in the most frames are
theirs, every other track is a false person. It prints, per setting, a
Markdown row: Vision's people a picture, the tracks made, the false
tracks, the share of pictures with a false person in view, the real
people's joints a picture and their wrists' share, and the median cost of
the cut and of Vision.

**sheet** draws a few of the take's pictures as Vision is given them, its
joints over them (green kept by the lift, red dropped), in one PNG: look
at it before reading a take's numbers.

Run from ``hyperspace-python/``; needs ``tools/build_freenect2.sh`` run once
(record) and macOS with pyobjc's Vision (replay, sheet)."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hyperspace import config, kinect2, kinect2spec, people, peopletrack

KERNELS = (3, 5, 7)
WRISTS = (people.P["l_wrist"], people.P["r_wrist"])


# ---------------------------------------------------------------- record

def entry_for(role: str) -> dict:
    """The config's Kinect v2 entry of `role` (empty: the defaults)."""
    for e in config.load().get("devices", ()):
        if e.get("kind") == "kinect2" and e.get("role") == role:
            return dict(e)
    return {}


def record(out: Path, seconds: float, rate: float, role: str) -> None:
    o = kinect2spec.Options.of(entry_for(role))
    s = kinect2.Sensor(o)
    s.open()
    s.ir_wanted = True
    irs, depths, ts = [], [], []
    try:
        t0 = time.monotonic()
        last = -1.0
        while (now := time.monotonic()) - t0 < seconds:
            got = s.read()
            if got is None or s.ir is None or now - last < 1.0 / rate:
                continue
            last = now
            irs.append(s.ir.copy())
            depths.append(got[0].copy())
            ts.append(now - t0)
            print(f"\r{now - t0:5.1f} s  {len(ts)} kept", end="", flush=True)
    finally:
        s.close()
    print()
    w, h = kinect2spec.W, kinect2spec.H
    np.savez_compressed(out, ir=np.stack(irs), depth=np.stack(depths), t=np.array(ts),
                        view=np.array([s.focal, w, h, o.centre, float(o.mirror)]),
                        near=o.near, far=o.far)
    print(f"{out}: {len(ts)} pictures, near {o.near} m, far {o.far} m")


# ---------------------------------------------------------------- replay

def load(path: Path) -> NS:
    z = np.load(path)
    f, w, h, centre, mirror = (float(v) for v in z["view"])
    look = NS(focal=f, width=int(w), height=int(h), centre=centre, mirror=bool(mirror))
    return NS(ir=z["ir"], depth=z["depth"], t=z["t"], look=look, near=float(z["near"]),
              far=float(z["far"]))


def setting(word: str, take: NS) -> people.Settings:
    """``off``, or ``FAR,KERNEL,FILL`` as the people's settings."""
    if word == "off":
        return people.Settings(cut=False)
    far, kernel, fill = word.split(",")
    if fill not in people.FILLS:
        raise SystemExit(f"fill is one of {people.FILLS}, not {fill!r}")
    return people.Settings(cut=True, cut_far=take.far if far == "far" else float(far),
                           kernel=int(kernel), fill=fill)


def given(pic: np.ndarray, depth: np.ndarray, take: NS, s: people.Settings) -> tuple[np.ndarray, float]:
    """The picture Vision is given under `s`, and the cut's cost (ms)."""
    if not s.cut:
        return pic, 0.0
    t0 = time.perf_counter()
    out = people.cut_picture(pic, depth, take.near, s.cut_far or take.far, s.kernel,
                             people.cut_fill(pic, s.fill))
    return out, (time.perf_counter() - t0) * 1000.0


def run(take: NS, s: people.Settings, model, n_real: int) -> dict:
    tracks = people.Tracks(s)
    cut_ms, vis_ms, found = [], [], []
    frames: list[tuple] = []
    for k in range(len(take.t)):
        pic, ms = given(take.ir[k], take.depth[k], take, s)
        cut_ms.append(ms)
        t0 = time.perf_counter()
        poses = model.run(pic)
        vis_ms.append((time.perf_counter() - t0) * 1000.0)
        found.append(len(poses))
        lifted = people.lift(poses, take.depth[k], take.look, take.near, take.far, s)
        frames.append(tracks.step(lifted, float(take.t[k]), k, take.look.mirror))
    seen: dict[int, int] = {}
    for ps in frames:
        for p in ps:
            if p.state == "tracking":
                seen[p.id] = seen.get(p.id, 0) + 1
    real = set(sorted(seen, key=lambda i: -seen[i])[:n_real])
    false_ids = set(seen) - real
    false_frames = sum(any(p.id in false_ids and p.state == "tracking" for p in ps) for ps in frames)
    joints, wrists = [], []
    for ps in frames:
        for p in ps:
            if p.id in real and p.state == "tracking":
                joints.append(int((p.joint_confidence > 0).sum()))
                px = p.pixels
                wrists.append(np.mean([bool(np.isfinite(px[i]).all()) for i in WRISTS]))
    n = max(len(frames), 1)
    return {"found": float(np.mean(found)) if found else 0.0, "tracks": len(seen),
            "false": len(false_ids), "false_share": false_frames / n,
            "joints": float(np.mean(joints)) if joints else float("nan"),
            "wrists": float(np.mean(wrists)) if wrists else float("nan"),
            "cut_ms": float(np.median(cut_ms)), "vision_ms": float(np.median(vis_ms))}


def _num(v: float, fmt: str) -> str:
    return "—" if not np.isfinite(v) else fmt.format(v)


def open_vision():
    model = peopletrack.pick_backend()
    if isinstance(model, str):
        raise SystemExit(model)
    model.open()
    return model


def replay(path: Path, n_real: int, cuts: list[str]) -> None:
    take = load(path)
    words = cuts or ["off"] + [f"far,{k},{f}" for k in KERNELS for f in people.FILLS]
    model = open_vision()
    print(f"{path.name}: {len(take.t)} pictures over {take.t[-1]:.0f} s, far {take.far} m, "
          f"{n_real} real, Vision on the {model.device}")
    print("| take | setting | Vision's people a picture | tracks | false | pictures with a false "
          "person | joints a real person | wrists | cut ms | Vision ms |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    try:
        for w in words:
            r = run(take, setting(w, take), model, n_real)
            print(f"| {path.stem} | {w} | {r['found']:.2f} | {r['tracks']} | {r['false']} | "
                  f"{r['false_share']:.0%} | {_num(r['joints'], '{:.1f}')} | {_num(r['wrists'], '{:.0%}')} | "
                  f"{r['cut_ms']:.2f} | {r['vision_ms']:.1f} |")
    finally:
        model.close()


# ---------------------------------------------------------------- sheet

def sheet(path: Path, out: Path, cut: str, count: int) -> None:
    from PIL import Image, ImageDraw

    take = load(path)
    s = setting(cut, take)
    model = open_vision()
    idx = np.linspace(0, len(take.t) - 1, min(count, len(take.t))).astype(int)
    w, h = take.look.width, take.look.height
    cols = 4
    rows = (len(idx) + cols - 1) // cols
    board = Image.new("RGB", (cols * w, rows * h))
    try:
        for n, k in enumerate(idx):
            pic, _ = given(take.ir[k], take.depth[k], take, s)
            poses = model.run(pic)
            im = Image.fromarray(pic).convert("RGB")
            dr = ImageDraw.Draw(im)
            kept = 0
            for pose in poses:
                lf = people.lift([pose], take.depth[k], take.look, take.near, take.far, s)
                ok = lf[0].ok if lf else np.zeros(people.NP, bool)
                kept += bool(lf)
                for i, (x, y) in enumerate(pose.points):
                    if not (np.isfinite(x) and pose.confidence[i] > 0):
                        continue
                    u, v = x * w - 0.5, (1 - y) * h - 0.5
                    dr.ellipse((u - 3, v - 3, u + 3, v + 3),
                               fill=(0, 220, 0) if ok[i] else (230, 0, 0))
            dr.text((4, 4), f"#{k} t={take.t[k]:.1f}s  {len(poses)} found, {kept} lifted",
                    fill=(255, 255, 0))
            board.paste(im, ((n % cols) * w, (n // cols) * h))
    finally:
        model.close()
    board.save(out)
    print(f"{out}: {len(idx)} pictures, {cut}")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("record")
    r.add_argument("out", type=Path)
    r.add_argument("--seconds", type=float, default=60.0)
    r.add_argument("--rate", type=float, default=5.0)
    r.add_argument("--role", default="room2")
    p = sub.add_parser("replay")
    p.add_argument("take", type=Path)
    p.add_argument("--people", type=int, default=0)
    p.add_argument("--cut", action="append", default=[])
    c = sub.add_parser("sheet")
    c.add_argument("take", type=Path)
    c.add_argument("out", type=Path)
    c.add_argument("--cut", default="off")
    c.add_argument("--frames", type=int, default=8)
    a = ap.parse_args(argv)
    if a.cmd == "record":
        record(a.out, a.seconds, a.rate, a.role)
    elif a.cmd == "replay":
        replay(a.take, a.people, a.cut)
    else:
        sheet(a.take, a.out, a.cut, a.frames)


if __name__ == "__main__":
    main()
