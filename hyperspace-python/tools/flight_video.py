"""Cut a flight demo: the render window's frames from tools/app_driver.py with
the flight laid over them — a top and a side view of the sandbox with the
aircraft's trail, how far from the centre it is against the turn-back band,
the sticks and the throttle, and a caption for each part.

    uv run python tools/flight_video.py RUN/ --telemetry RUN/telemetry.json --out flight.mp4

`RUN` is app_driver's `--out` (its `frames.json` and `<window>/NNNNN.png`);
the telemetry is what tools/drive_flight.py wrote: one row per app frame,

    {"frame": n, "p": [x, y, z], "dist": r, "speed": v, "band": b,
     "ctl": {"roll", "pitch", "yaw", "throttle", "brake", "recall"}, "caption": "..."}

`p` is the aircraft in sandbox units (a unit sphere), so the discs read the
same for a sandbox of any size. The video runs at `--fps` from the frames
captured, one picture per frame.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

FONT = "DejaVuSans.ttf"
BOLD = "DejaVuSans-Bold.ttf"
INK = (236, 240, 245)
DIM = (150, 160, 175)
PANEL = (10, 14, 22, 190)
WALL = (255, 120, 90)
BAND = (255, 190, 80)
FREE = (90, 220, 150)
TRAIL_S = 4.0                 # seconds of trail shown
SOFT_START = 0.62             # flight.ENVELOPE.soft_start, for the ring


def _font(name: str, size: int):
    try:
        return ImageFont.truetype(name, size)
    except OSError:
        return ImageFont.load_default()


def _tone(r: float) -> tuple[int, int, int]:
    """Green inside the free zone, amber in the band, red at the wall."""
    if r <= SOFT_START:
        return FREE
    t = min(1.0, (r - SOFT_START) / (1.0 - SOFT_START))
    a, b = (BAND, WALL) if t > 0.7 else (FREE, BAND)
    u = (t - 0.7) / 0.3 if t > 0.7 else t / 0.7
    return tuple(int(a[i] + (b[i] - a[i]) * u) for i in range(3))


def _disc(d: ImageDraw.ImageDraw, cx: int, cy: int, rad: int, rows: list[dict], ax: int, ay: int,
          flip: bool, label: str, small, cube: bool = False) -> None:
    """One view of the sandbox: the wall, the free zone's edge, the trail and the aircraft.
    `ax`, `ay` the sandbox axes drawn right and up. `cube`: the sandbox is a tiled cell, drawn
    as a square whose edges the aircraft wraps through, with its neighbours' edges beyond."""
    if cube:
        d.rectangle([cx - rad, cy - rad, cx + rad, cy + rad], outline=BAND, width=2)
    else:
        d.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], outline=WALL, width=2)
        s = int(rad * SOFT_START)
        d.ellipse([cx - s, cy - s, cx + s, cy + s], outline=(70, 90, 110), width=1)
    d.line([cx - rad, cy, cx + rad, cy], fill=(40, 52, 68))
    d.line([cx, cy - rad, cx, cy + rad], fill=(40, 52, 68))
    pts = []
    for row in rows:
        p = row["p"]
        pts.append((cx + p[ax] * rad, cy - p[ay] * rad * (1 if not flip else -1), row["dist"]))
    for i in range(1, len(pts)):
        k = i / len(pts)
        c = FREE if cube else _tone(pts[i][2])
        if abs(pts[i][0] - pts[i - 1][0]) > rad or abs(pts[i][1] - pts[i - 1][1]) > rad:
            continue                                   # a wrap across the cell: no line over it
        d.line([pts[i - 1][0], pts[i - 1][1], pts[i][0], pts[i][1]],
               fill=tuple(int(40 + (c[j] - 40) * k) for j in range(3)), width=2)
    if pts:
        x, y, r = pts[-1]
        d.ellipse([x - 5, y - 5, x + 5, y + 5], fill=FREE if cube else _tone(r), outline=INK)
    d.text((cx - rad, cy - rad - 16), label, fill=DIM, font=small)


def _bar(d, x: int, y: int, w: int, h: int, v: float, tone, label: str, small, lo: float = 0.0) -> None:
    d.rectangle([x, y, x + w, y + h], outline=(70, 90, 110))
    f = (min(max(v, lo), 1.0) - lo) / (1.0 - lo)
    d.rectangle([x + 1, y + 1, x + 1 + int((w - 2) * f), y + h - 1], fill=tone)
    d.text((x, y - 15), label, fill=DIM, font=small)


def _stick(d, cx: int, cy: int, half: int, x: float, y: float, label: str, small) -> None:
    d.rectangle([cx - half, cy - half, cx + half, cy + half], outline=(70, 90, 110))
    d.line([cx - half, cy, cx + half, cy], fill=(40, 52, 68))
    d.line([cx, cy - half, cx, cy + half], fill=(40, 52, 68))
    px, py = cx + x * half, cy - y * half
    d.ellipse([px - 6, py - 6, px + 6, py + 6], fill=INK)
    d.text((cx - half, cy - half - 16), label, fill=DIM, font=small)


def overlay(img: Image.Image, row: dict, trail: list[dict]) -> Image.Image:
    W, H = img.size
    k = H / 1080.0
    big, mid, small = _font(BOLD, int(26 * k)), _font(FONT, int(18 * k)), _font(FONT, int(14 * k))
    out = img.convert("RGBA")
    layer = Image.new("RGBA", out.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    pad = int(18 * k)
    rad = int(92 * k)

    # the sandbox: from above (x right, -z up the screen) and from the side (x right, y up)
    pw = 2 * rad * 2 + 3 * pad
    ph = 2 * rad + 2 * pad + int(30 * k)
    d.rounded_rectangle([pad, H - pad - ph, pad + pw, H - pad], radius=int(10 * k), fill=PANEL)
    cy = H - pad - pad - rad
    cube = bool(row.get("cube"))
    _disc(d, pad + pad + rad, cy, rad, trail, 0, 2, True, "from above", small, cube)
    _disc(d, pad + 2 * pad + 3 * rad, cy, rad, trail, 0, 1, False, "from the side", small, cube)

    # how far from the centre, the speed, the lever
    gx = W - pad - int(480 * k)
    gh = int(190 * k)
    d.rounded_rectangle([gx, H - pad - gh, W - pad, H - pad], radius=int(10 * k), fill=PANEL)
    bx, bw, bh = gx + pad, int(190 * k), int(14 * k)
    by = H - pad - gh + int(34 * k)
    r = row["dist"]
    _bar(d, bx, by, bw, bh, r, _tone(r), f"distance {r * 100:3.0f}% of the way to the wall", small)
    x0 = bx + int((bw - 2) * SOFT_START)
    d.line([x0, by - 3, x0, by + bh + 3], fill=INK)
    _bar(d, bx, by + int(44 * k), bw, bh, row["speed"] / 0.55, (120, 170, 255), "speed", small)
    ctl = row["ctl"]
    _bar(d, bx, by + int(88 * k), bw, bh, ctl["throttle"], (120, 170, 255), "throttle", small)
    _bar(d, bx, by + int(132 * k), bw, bh, ctl["brake"], (255, 120, 120), "brake", small)
    sx = gx + int(318 * k)
    half = int(46 * k)
    _stick(d, sx - int(26 * k), H - pad - gh + int(110 * k), half, ctl["roll"], ctl["pitch"],
           "roll / pitch", small)
    _stick(d, sx + int(94 * k), H - pad - gh + int(110 * k), half, ctl["yaw"], 0.0, "yaw", small)
    if ctl.get("recall"):
        d.text((gx + pad, H - pad - gh - int(26 * k)), "RECALL", fill=BAND, font=mid)

    # the tier's numbers
    perf = row.get("perf")
    if perf:
        lines = [f"tier  {perf.get('tier', '')}",
                 f"portals drawn  {perf.get('portals', 0)}" + (f"  at {perf['size'][0]}x{perf['size'][1]}" if perf.get("size") else "")]
        if perf.get("ms") is not None:
            lines.append(f"frame  {perf['ms']:.0f} ms (software GL)")
        if perf.get("edges") is not None and perf.get("main_edges"):
            lines.append(f"edges  main {perf['main_edges']:,}  +portals {perf['edges']:,}")
        for w in perf.get("weights", []):
            lines.append("weight  " + "#" * round(w * 12) + "." * (12 - round(w * 12)) + f" {w:.2f}")
        pw = int(max(d.textlength(t, font=mid) for t in lines)) + 2 * pad
        ph = int(len(lines) * 26 * k) + pad
        d.rounded_rectangle([W - pad - pw, pad, W - pad, pad + ph], radius=int(10 * k), fill=PANEL)
        for i, t in enumerate(lines):
            d.text((W - pad - pw + pad, pad + int(i * 26 * k) + int(pad * 0.4)), t, fill=INK if i else BAND, font=mid)

    # the caption
    cap = row.get("caption", "")
    if cap:
        tw = d.textlength(cap, font=big)
        d.rounded_rectangle([pad, pad, pad + tw + 2 * pad, pad + int(26 * k) + 2 * pad],
                            radius=int(10 * k), fill=PANEL)
        d.text((2 * pad, pad + int(10 * k)), cap, fill=INK, font=big)
    return Image.alpha_composite(out, layer).convert("RGB")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run", type=Path)
    ap.add_argument("--telemetry", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--window", default="", help="the window to cut (default: the one with the most frames)")
    ap.add_argument("--fps", type=int, default=20)
    ap.add_argument("--frames-dir", type=Path, help="keep the composed pictures here")
    a = ap.parse_args()

    shots = json.loads((a.run / "frames.json").read_text())
    names = sorted({s["window"] for s in shots})
    if not a.window:
        a.window = max(names, key=lambda n: sum(1 for s in shots if s["window"] == n))
    shots = [s for s in shots if s["window"] == a.window]
    tele = {r["frame"]: r for r in json.loads(a.telemetry.read_text())}
    frames_dir = a.frames_dir or a.out.with_suffix("")
    frames_dir.mkdir(parents=True, exist_ok=True)
    rows: list[dict] = []
    keep = int(TRAIL_S * a.fps)
    n = 0
    for s in shots:
        row = tele.get(s["frame"])
        if row is None or row.get("cut"):
            continue
        rows.append(row)
        img = Image.open(a.run / s["png"])
        overlay(img, row, rows[-keep:]).save(frames_dir / f"{n:05d}.png", compress_level=1)
        n += 1
    if not n:
        sys.exit(f"no frame of window {a.window!r} has telemetry (windows: {names})")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(a.fps),
                    "-i", str(frames_dir / "%05d.png"), "-c:v", "libx264", "-preset", "medium",
                    "-crf", "23", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(a.out)],
                   check=True)
    print(f"{n} frames of {a.window!r} → {a.out}")


if __name__ == "__main__":
    main()
