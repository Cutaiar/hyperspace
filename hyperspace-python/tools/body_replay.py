#!/usr/bin/env python3
"""Fit the body skeleton to a recording, or to a synthetic person, and say
how it went — the bench every change to the fit is measured on.

    uv run python tools/body_replay.py REC.npz [--every 1] [--frames A:B]
        [--weight NAME=W ...] [--iterations N] [--height M] [--sheet OUT.png]
        [--cols 6] [--log] [--crop QUADS]
    uv run python tools/body_replay.py --synthetic [SCENARIO ...] [--sheet OUT.png]

A recording is a `devices.write_clouds` file (`tools/kinect_record.py` makes
one); with its depth pictures and view the free-space term runs, with its
accelerometer readings up is gravity's. `--crop` cuts each frame by crop
quads (`crops.py`) as a Kinect or cloud entry's `crop` would: a JSON list of
the entry's tables, or a .json file holding one. Each frame is fitted in order, as
the tracker would, at the recording's own clock. A synthetic scenario is a
posed tube figure drawn into depth pictures (`skeleton.figure_depth`), so
the true joints are known and the error is said too.

Prints per scenario: the states seen (t tracking, s seeking, l lost, - no
body), confidence, the settle's cost in ms (median and 95th percentile),
the terms' mean shares and, with truth, the joints' error. `--log` prints a
line a frame. `--sheet` draws every n-th fitted frame's depth picture with
the skeleton over it (green tracking, amber seeking, red lost), its frame,
state and confidence beneath: a contact sheet to look at.
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hyperspace import crops, devices, kinect
from hyperspace import skeleton as S

AT = (0.0, -1.0, -0.5)
N = 45


def _ph(i: int) -> float:
    return i / N * 2 * math.pi


SCENARIOS = {
    "still": lambda i: S.figure(1.75, AT, mirror=True),
    "arms-overhead": lambda i: S.figure(1.75, AT, mirror=True, raise_l=150 * min(1, i / 20),
                                        raise_r=150 * min(1, i / 20)),
    "arms-forward": lambda i: S.figure(1.75, AT, mirror=True, reach_l=90 * min(1, i / 15),
                                       reach_r=90 * min(1, i / 15)),
    "wave": lambda i: S.figure(1.75, AT, mirror=True, raise_r=100,
                               bend_r=60 + 40 * math.sin(3 * _ph(i))),
    "turn": lambda i: S.figure(1.75, AT, yaw=math.pi / 2 * min(1, i / 30), mirror=True),
    "walk": lambda i: S.figure(1.75, (-0.8 + 1.6 * i / N, -1.0, -0.5), mirror=True,
                               step_l=25 * math.sin(2 * _ph(i)), step_r=-25 * math.sin(2 * _ph(i)),
                               knee_l=30 * max(0, math.sin(2 * _ph(i))),
                               knee_r=30 * max(0, -math.sin(2 * _ph(i)))),
    "kick": lambda i: S.figure(1.75, AT, mirror=True, step_r=70 * max(0, math.sin(_ph(i)))),
    "leave": lambda i: None if 15 <= i < 30 else S.figure(1.75, AT, mirror=True, raise_l=45),
    "far": lambda i: S.figure(1.75, (0, -1, -1.2), mirror=True, raise_r=90),
}


def _synthetic(name: str):
    v = S.View(mirror=True, centre=2.0)
    o = kinect.Options(mirror=True, centre=2.0, step=2, near=0.5, far=3.5)
    for i in range(N):
        truth = SCENARIOS[name](i)
        if truth is None:
            yield i, i / 30, np.zeros((0, 3), np.float32), None, None, None, None
            continue
        d = S.figure_depth(truth, v, floor=-1.0, wall=4.2)
        yield i, i / 30, kinect.deproject(d, v.focal, o)[0], d, v, None, truth


def _recording(path: Path, every: int, span: tuple[int, int] | None,
               quads: tuple[crops.CropQuad, ...] = ()):
    f = devices.read_clouds(path)
    view = devices.recording_view(f)
    if quads and view is None:
        sys.exit(f"{path.name}: crop needs a recording with its depth pictures and view")
    lo, hi = span or (0, len(f))
    for i in range(lo, min(hi, len(f)), every):
        g = f.gravity(i)
        up = None if g is None or view is None else S.up_from_accel(g, view.mirror)
        pts, _, depth = devices.cropped(f, i, quads)
        yield (i, i / f.rate, pts, depth if view else None, view, up, None)


def _crop(text: str | None) -> tuple[crops.CropQuad, ...]:
    if not text:
        return ()
    import json

    p = Path(text)
    raw = json.loads(p.read_text() if p.suffix == ".json" and p.exists() else text)
    try:
        return crops.read(raw)
    except ValueError as e:
        sys.exit(f"--crop: {e}")


def _draw(depth, view, body, label: str):
    from PIL import Image, ImageDraw

    if depth is None:
        img = Image.new("RGB", (view.width, view.height) if view else (640, 480), (0, 0, 0))
        sx = sy = 1.0
    else:
        d = depth.astype(np.float32) * 0.001
        g = np.where(d > 0, np.clip(255 - (d - 0.5) * 60, 30, 255), 0).astype(np.uint8)
        if view is not None and view.mirror:
            g = g[:, ::-1]
        img = Image.fromarray(g).convert("RGB")
        sx, sy = img.width / (view.width if view else 640), img.height / (view.height if view else 480)
    dr = ImageDraw.Draw(img)
    if body is not None and view is not None:
        u, w, _ = view.pixels(np.asarray(body.joints, np.float64))
        if view.mirror:
            u = view.width - u
        col = {"tracking": (60, 220, 90), "seeking": (240, 180, 40)}.get(body.state, (230, 60, 60))
        for a, b in zip(S.TUBE_A, S.TUBE_B, strict=True):
            dr.line([(u[a] * sx, w[a] * sy), (u[b] * sx, w[b] * sy)], fill=col, width=2)
        for k in range(S.NJ):
            r = 2
            fill = (90, 160, 255) if S.JOINTS[k].startswith("l_") else col
            dr.ellipse([u[k] * sx - r, w[k] * sy - r, u[k] * sx + r, w[k] * sy + r], fill=fill)
    out = Image.new("RGB", (img.width, img.height + 14), (20, 20, 20))
    out.paste(img, (0, 0))
    ImageDraw.Draw(out).text((3, img.height + 1), label, fill=(220, 220, 220))
    return out


def _sheet(tiles, path: Path, cols: int) -> None:
    from PIL import Image

    if not tiles:
        return
    w, h = tiles[0].size
    rows = math.ceil(len(tiles) / cols)
    sheet = Image.new("RGB", (w * min(cols, len(tiles)), h * rows), (0, 0, 0))
    for k, t in enumerate(tiles):
        sheet.paste(t, ((k % cols) * w, (k // cols) * h))
    sheet.save(path)
    print(f"sheet: {len(tiles)} frames → {path}")


def run(name: str, frames, fit: S.Fit, log: bool, sheet_every: int, tiles: list) -> None:
    sk = S.Skeleton(fit)
    states, ms, conf, errs = [], [], [], []
    shares: dict[str, list[float]] = {}
    for k, (i, t, pts, depth, view, up, truth) in enumerate(frames):
        b = sk.step(pts, t, i, depth=depth, view=view, up=up)
        if b is None:
            states.append("-")
        else:
            states.append(b.state[0])
            ms.append(b.settle_ms)
            conf.append(b.confidence)
            for n, v in b.shares.items():
                shares.setdefault(n, []).append(v)
            if truth is not None:
                errs.append(np.linalg.norm(np.asarray(b.joints, np.float64) - truth, axis=1))
        if log:
            e = f"  err {errs[-1].mean() * 100:5.1f} cm" if truth is not None and b else ""
            print(f"{i:6d} {b.state if b else '-':8s} conf {b.confidence if b else 0:4.2f} "
                  f"rms {(b.residual * 100 if b and math.isfinite(b.residual) else 0):5.1f} cm "
                  f"{b.settle_ms if b else 0:6.1f} ms  {len(pts):6d} pts{e}")
        if sheet_every and k % sheet_every == 0:
            tiles.append(_draw(depth, view, b, f"{name} {i} {b.state if b else '-'} "
                                               f"{b.confidence if b else 0:.2f}"))
    line = f"{name:16s} {''.join(states)[:90]}"
    print(line)
    if ms:
        print(f"{'':16s} confidence {np.mean(conf):.2f} · settle {np.median(ms):.1f} ms "
              f"(95th {np.percentile(ms, 95):.1f}) · height {sk.height:.2f} m")
        print(f"{'':16s} shares " + ", ".join(f"{n} {np.mean(v):.2f}" for n, v in shares.items()))
    if errs:
        e = np.array(errs[3:] or errs)
        worst = S.JOINTS[int(e.max(axis=0).argmax())]
        print(f"{'':16s} error mean {e.mean() * 100:.1f} cm · 95th {np.percentile(e, 95) * 100:.1f} cm"
              f" · worst {e.max() * 100:.1f} cm ({worst})")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("recording", nargs="*", help="recordings (.npz), or scenario names with --synthetic")
    ap.add_argument("--synthetic", action="store_true")
    ap.add_argument("--every", type=int, default=1)
    ap.add_argument("--frames", help="A:B, frames A to B-1")
    ap.add_argument("--weight", action="append", default=[], help="NAME=W, a term's weight")
    ap.add_argument("--iterations", type=int, default=S.ITERATIONS)
    ap.add_argument("--height", type=float)
    ap.add_argument("--sheet", type=Path)
    ap.add_argument("--sheet-every", type=int, default=0, help="every n-th frame on the sheet")
    ap.add_argument("--cols", type=int, default=6)
    ap.add_argument("--log", action="store_true")
    ap.add_argument("--crop", help="crop quads: a JSON list of an entry's tables, or a .json file")
    a = ap.parse_args()
    quads = _crop(a.crop)
    fit = S.Fit(iterations=a.iterations, height=a.height)
    for kv in a.weight:
        k, _, v = kv.partition("=")
        if k not in S.WEIGHTS:
            sys.exit(f"{k}: not a term ({', '.join(S.WEIGHTS)})")
        fit.weights[k] = float(v)
    span = None
    if a.frames:
        lo, _, hi = a.frames.partition(":")
        span = (int(lo or 0), int(hi) if hi else 1 << 30)
    tiles: list = []
    names = a.recording or (list(SCENARIOS) if a.synthetic else [])
    if not names:
        ap.error("a recording, or --synthetic")
    for name in names:
        if a.synthetic:
            if name not in SCENARIOS:
                sys.exit(f"{name}: not a scenario ({', '.join(SCENARIOS)})")
            frames = list(_synthetic(name))
        else:
            frames = list(_recording(Path(name), a.every, span, quads))
        every = a.sheet_every or max(1, len(frames) // 24)
        run(Path(name).stem, frames, S.Fit(dict(fit.weights), fit.iterations, fit.height),
            a.log, every if a.sheet else 0, tiles)
    if a.sheet:
        _sheet(tiles, a.sheet, a.cols)


if __name__ == "__main__":
    main()
