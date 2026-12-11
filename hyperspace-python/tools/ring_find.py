#!/usr/bin/env python3
"""Find a Reverb G2 controller's LED ring in a Kinect video recording.

    uv run python tools/ring_find.py REC_DIR [--thresh 200] [--cell 4] [--min-px 4]
        [--rings 2] [--settle 1.0] [--seg LABEL] [--roi X0,Y0,X1,Y1]
        [--out rings.jsonl] [--sheet sheet.png] [--every 30] [--summary out.json]

Reads a folder `kinect_video_record.py` wrote. For each video frame, after
the first `--settle` seconds of its segment: the picture as grey (the
brightest channel of a colour pixel), every pixel at or over `--thresh`,
and those pixels grouped into blobs on a grid of `--cell` px squares, so
LEDs a few pixels apart join one blob as the ring does at dancing distance.
Each blob gives its pixel count, brightness sum, mean and peak, the
brightness-weighted centre, an ellipse from its second moments (its
semi-axes as a ring outline's, √(2·variance), and the tilt), the bright spots inside it (local peaks two pixels or more
apart: how many single LEDs the camera resolves), the depth there and the
3D point.

**Depth.** The depth frame that arrived nearest the video frame; with
colour it is libfreenect's registered depth, aligned to the colour pixels,
and with infrared the depth camera's own picture (the infrared picture's 488
rows are its 480 and 8 more, read here as the same rows). The blob's depth
is the 25th percentile of the readings inside its box grown by `--cell`:
the ring sits in front of the hand and the room.

**The 3D point** is in the camera's frame, metres: x right, y up, z the
distance along the axis, by the same pinhole as `kinect.deproject` with the
recording's focal length (no centre offset, no mirror).

**Contrast**, per frame: the brightest blob's mean over the 99.9th
percentile of every pixel outside the blobs' boxes. The pass mark divides
the ring by the brightest background, so with no blob it is the peak over
that same percentile.

Writes one line a frame (``--out``), a summary per segment (printed and
``--summary``), and with ``--sheet`` a contact sheet of every ``--every``-th
frame with the blobs ringed: a circle per blob, the brightest green.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import deque
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

try:
    from tools.kinect_video_record import Recording
except ImportError:  # run as a script: tools/ is the first path entry
    from kinect_video_record import Recording

FOCAL = 575.0            # kinect.FOCAL: used when the recording names none


def grey(px: np.ndarray) -> np.ndarray:
    return px.max(axis=2) if px.ndim == 3 else px


def blobs(g: np.ndarray, thresh: int, cell: int, min_px: int) -> list[dict]:
    """The bright pixels of `g` grouped by touching `cell`-px squares,
    brightest sum first."""
    h, w = g.shape
    hot = g >= thresh
    if not hot.any():
        return []
    gh, gw = -(-h // cell), -(-w // cell)
    pad = np.zeros((gh * cell, gw * cell), bool)
    pad[:h, :w] = hot
    occupied = pad.reshape(gh, cell, gw, cell).any(axis=(1, 3))
    grid = occupied.copy()          # grown by a cell: spots up to two cells apart join
    grid[1:] |= occupied[:-1]
    grid[:-1] |= occupied[1:]
    grid[:, 1:] |= grid[:, :-1].copy()
    grid[:, :-1] |= grid[:, 1:].copy()
    label = np.zeros(grid.shape, np.int32)
    n = 0
    for r0, c0 in zip(*np.nonzero(grid)):
        if label[r0, c0]:
            continue
        n += 1
        label[r0, c0] = n
        todo = deque([(r0, c0)])
        while todo:
            r, c = todo.popleft()
            for dr in (-1, 0, 1):
                for dc in (-1, 0, 1):
                    rr, cc = r + dr, c + dc
                    if 0 <= rr < gh and 0 <= cc < gw and grid[rr, cc] and not label[rr, cc]:
                        label[rr, cc] = n
                        todo.append((rr, cc))
    rows, cols = np.nonzero(hot)
    ids = label[rows // cell, cols // cell]
    out = []
    for k in range(1, n + 1):
        sel = ids == k
        if sel.sum() < min_px:
            continue
        out.append(describe(g, rows[sel], cols[sel]))
    out.sort(key=lambda b: -b["sum"])
    return out


def describe(g: np.ndarray, rows: np.ndarray, cols: np.ndarray) -> dict:
    v = g[rows, cols].astype(np.float64)
    wsum = v.sum()
    cy, cx = (rows * v).sum() / wsum, (cols * v).sum() / wsum
    dy, dx = rows - cy, cols - cx
    cov = np.array([[(dx * dx * v).sum(), (dx * dy * v).sum()],
                    [(dx * dy * v).sum(), (dy * dy * v).sum()]]) / wsum
    ev, evec = np.linalg.eigh(cov)
    ev = np.clip(ev, 0, None)
    angle = float(np.degrees(np.arctan2(evec[1, 1], evec[0, 1])))
    return {"cx": round(float(cx), 2), "cy": round(float(cy), 2), "px": len(v),
            "sum": int(wsum), "mean": round(float(v.mean()), 1), "peak": int(v.max()),
            "a": round(float(np.sqrt(2 * ev[1])), 2), "b": round(float(np.sqrt(2 * ev[0])), 2),
            "angle": round(angle, 1), "spots": spots(g, rows, cols),
            "box": [int(cols.min()), int(rows.min()), int(cols.max()), int(rows.max())]}


def spots(g: np.ndarray, rows: np.ndarray, cols: np.ndarray) -> int:
    """Bright local peaks among the blob's pixels, at least two pixels
    apart: the LEDs the camera tells apart."""
    sub = g.astype(np.int32)
    h, w = g.shape
    n = 0
    for r, c in zip(rows, cols):
        r0, r1, c0, c1 = max(r - 2, 0), min(r + 3, h), max(c - 2, 0), min(c + 3, w)
        win = sub[r0:r1, c0:c1]
        if sub[r, c] == win.max() and (win == sub[r, c]).sum() == 1:
            n += 1
    return n


def depth_at(depth: np.ndarray, box: list[int], grow: int) -> float | None:
    """The 25th percentile of the non-zero millimetres in `box` grown by
    `grow` px, in metres; None where there are none."""
    h, w = depth.shape
    x0, y0, x1, y1 = box
    win = depth[max(y0 - grow, 0):min(y1 + grow + 1, h), max(x0 - grow, 0):min(x1 + grow + 1, w)]
    v = win[win > 0]
    return round(float(np.percentile(v, 25)) / 1000, 4) if len(v) else None


def point(cx: float, cy: float, z: float, focal: float, w: int, h: int) -> list[float]:
    return [round((cx - w / 2) * z / focal, 4), round((h / 2 - cy) * z / focal, 4), round(z, 4)]


def background(g: np.ndarray, found: list[dict], cell: int) -> float:
    keep = np.ones(g.shape, bool)
    for b in found:
        x0, y0, x1, y1 = b["box"]
        keep[max(y0 - cell, 0):y1 + cell + 1, max(x0 - cell, 0):x1 + cell + 1] = False
    v = g[keep]
    return float(np.percentile(v, 99.9)) if len(v) else 0.0


def focal_of(r: Recording) -> float:
    for n in r.notes:
        if n["note"].startswith("{"):
            try:
                return float(json.loads(n["note"]).get("focal") or FOCAL)
            except ValueError:
                pass
    return FOCAL


def frame_rings(g: np.ndarray, depth: np.ndarray | None, a, focal: float) -> dict:
    if a.roi:
        x0, y0, x1, y1 = a.roi
        cut = np.zeros_like(g)
        cut[y0:y1, x0:x1] = g[y0:y1, x0:x1]
        g = cut
    found = blobs(g, a.thresh, a.cell, a.min_px)
    bg = background(g, found, a.cell)
    top = found[0]["mean"] if found else float(g.max())
    for b in found[:a.rings]:
        if depth is not None:
            dh = depth.shape[0]
            box = [b["box"][0], min(b["box"][1], dh - 1), b["box"][2], min(b["box"][3], dh - 1)]
            z = depth_at(depth, box, a.cell)
            b["depth_m"] = z
            if z:
                b["xyz"] = point(b["cx"], b["cy"], z, focal, g.shape[1], dh)
    return {"bg999": round(bg, 1), "contrast": round(top / max(bg, 1.0), 2),
            "blobs": len(found), "rings": found[:a.rings]}


def summarise(lines: list[dict]) -> dict:
    by: dict[str, list[dict]] = {}
    for x in lines:
        by.setdefault(x["seg"], []).append(x)
    out = {}
    for seg, xs in by.items():
        con = [x["contrast"] for x in xs]
        top = [x["rings"][0] for x in xs if x["rings"]]
        z = [r["depth_m"] for r in top if r.get("depth_m")]
        out[seg] = {"frames": len(xs), "found_share": round(len(top) / len(xs), 3),
                    "contrast_median": round(float(np.median(con)), 2),
                    "contrast_p10": round(float(np.percentile(con, 10)), 2),
                    "bg999_median": round(float(np.median([x["bg999"] for x in xs])), 1),
                    "ring_mean_median": round(float(np.median([r["mean"] for r in top])), 1) if top else None,
                    "ring_px_median": int(np.median([r["px"] for r in top])) if top else None,
                    "ring_axes_median": [round(float(np.median([r[k] for r in top])), 1)
                                         for k in ("a", "b")] if top else None,
                    "spots_median": float(np.median([r["spots"] for r in top])) if top else None,
                    "spots_ge6_share": round(float(np.mean([r["spots"] >= 6 for r in top])), 3) if top else None,
                    "depth_m_median": round(float(np.median(z)), 3) if z else None,
                    "blobs_median": float(np.median([x["blobs"] for x in xs]))}
    return out


def tile(px: np.ndarray, info: dict, label: str, scale: float):
    from PIL import Image, ImageDraw
    g = grey(px).astype(np.float32)
    hi = max(float(np.percentile(g, 99.9)), 1.0)
    shown = (np.clip(g / hi, 0, 1) ** 0.5 * 255).astype(np.uint8)
    img = Image.fromarray(shown).convert("RGB")
    dr = ImageDraw.Draw(img)
    for i, b in enumerate(info["rings"]):
        r = max(b["a"], 4) + 3
        dr.ellipse([b["cx"] - r, b["cy"] - r, b["cx"] + r, b["cy"] + r],
                   outline=(0, 255, 0) if i == 0 else (255, 160, 0), width=2)
    img = img.resize((int(img.width * scale), int(img.height * scale)))
    out = Image.new("RGB", (img.width, img.height + 14), (20, 20, 20))
    out.paste(img, (0, 0))
    ImageDraw.Draw(out).text((3, img.height + 1), label, fill=(220, 220, 220))
    return out


def sheet(tiles: list, path: Path, cols: int) -> None:
    from PIL import Image
    if not tiles:
        return
    w, h = tiles[0].width, tiles[0].height
    rows = -(-len(tiles) // cols)
    out = Image.new("RGB", (w * min(cols, len(tiles)), h * rows), (0, 0, 0))
    for i, t in enumerate(tiles):
        out.paste(t, ((i % cols) * w, (i // cols) * h))
    out.save(path)


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("rec", type=Path)
    ap.add_argument("--thresh", type=int, default=200)
    ap.add_argument("--cell", type=int, default=4)
    ap.add_argument("--min-px", type=int, default=4)
    ap.add_argument("--rings", type=int, default=2)
    ap.add_argument("--settle", type=float, default=1.0)
    ap.add_argument("--seg", action="append", help="only this segment (repeatable)")
    ap.add_argument("--roi", type=lambda s: [int(v) for v in s.split(",")])
    ap.add_argument("--from", dest="t_from", type=float, help="seconds after the recording began")
    ap.add_argument("--to", dest="t_to", type=float)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--summary", type=Path)
    ap.add_argument("--sheet", type=Path)
    ap.add_argument("--every", type=int, default=30)
    ap.add_argument("--cols", type=int, default=6)
    ap.add_argument("--scale", type=float, default=0.5)
    return ap


def main(argv=None) -> int:
    a = parser().parse_args(argv)
    r = Recording(a.rec)
    focal = focal_of(r)
    t0 = r.header.get("t0_monotonic", 0.0)
    depth = r.stream("depth")
    dts = np.array([d["t"] for d in depth]) if depth else None
    lines, tiles = [], []
    out = a.out.open("w") if a.out else None
    for i, f in enumerate(r.stream("video")):
        if f.get("since", 99) < a.settle or (a.seg and f["seg"] not in a.seg):
            continue
        rel = f["t"] - t0
        if (a.t_from is not None and rel < a.t_from) or (a.t_to is not None and rel > a.t_to):
            continue
        px = r.pixels(f)
        dpx = None
        if dts is not None and len(dts):
            j = int(np.abs(dts - f["t"]).argmin())
            if abs(dts[j] - f["t"]) < 0.05:
                dpx = r.pixels(depth[j])
        info = frame_rings(grey(px), dpx, a, focal)
        line = {"n": f["n"], "t": f["t"], "ts": f["ts"], "seg": f["seg"], **info}
        lines.append(line)
        if out:
            out.write(json.dumps(line) + "\n")
        if a.sheet and i % a.every == 0:
            tiles.append(tile(px, info, f"{f['seg']} n{f['n']} c{info['contrast']}", a.scale))
    if out:
        out.close()
    if not lines:
        print("no video frames")
        return 1
    s = summarise(lines)
    print(json.dumps(s, indent=1))
    if a.summary:
        a.summary.write_text(json.dumps(s, indent=1))
    if a.sheet:
        sheet(tiles, a.sheet, a.cols)
        print(f"sheet → {a.sheet}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
