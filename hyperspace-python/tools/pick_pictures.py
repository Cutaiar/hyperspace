#!/usr/bin/env python3
"""Make the pictures of an effect's choices that its picker shows (`hyperspace/pickpics.py`):
the Mandelbrot's dive points, each at the first of `ZOOMS` where
its own form, not the set's body, fills the view.

    uv run python tools/pick_pictures.py

Run it after a change to `mandel.DIVE_POINTS`; `tests/render/test_pick_pictures.py` fails until it is."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
from PIL import Image
from PIL.PngImagePlugin import PngInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hyperspace import mandel, pickpics

ZOOMS = (24.0, 100.0, 400.0, 1600.0, 6400.0, 25600.0)
INSIDE = 0.005      # the share of the view inside the set at which a point's own form fills it
OVER = 2            # samples a pixel, each way
STEPS = 1000
LOW, HIGH = 2.0, 98.0       # the percentiles of the step count drawn black and white


def shade(pt: mandel.DivePoint) -> np.ndarray:
    """`pt`'s view, (CELL_H, CELL_W) uint8: the smooth step count, evened out, the inside black."""
    c = pt.c or 0j
    v = {"slice": pt.slice, "c_x": c.real, "c_y": c.imag, "z0_x": pt.z0.real, "z0_y": pt.z0.imag}
    w, h = pickpics.CELL_W * OVER, pickpics.CELL_H * OVER
    for zoom in ZOOMS:
        q = pt.at + mandel.offsets(w, h, zoom)
        cs, zs = mandel.terms(q, v)
        n, inside = mandel.escape_counts(np.broadcast_to(cs, q.shape), np.broadcast_to(zs, q.shape),
                                         pt.power, STEPS)
        if inside.mean() <= INSIDE:
            break
    x = np.log(n + 1.0)
    lo, hi = np.percentile(x[~inside], (LOW, HIGH)) if (~inside).any() else (0.0, 1.0)
    x = np.where(inside, 0.0, np.clip((x - lo) / max(hi - lo, 1e-9), 0.0, 1.0))
    img = Image.fromarray(np.uint8(x[::-1] * 255))
    return np.asarray(img.resize((pickpics.CELL_W, pickpics.CELL_H), Image.Resampling.LANCZOS))


def dive_points() -> None:
    count = len(mandel.DIVE_POINTS) + 1         # the first choice is no point: a black cell
    out = np.zeros((-(-count // pickpics.COLS) * pickpics.CELL_H, pickpics.COLS * pickpics.CELL_W), np.uint8)
    for i, pt in enumerate(mandel.DIVE_POINTS, 1):
        x, y = pickpics.cell(i)
        out[y:y + pickpics.CELL_H, x:x + pickpics.CELL_W] = shade(pt)
    info = PngInfo()
    info.add_text(pickpics.OF, repr(mandel.DIVE_POINTS))
    at = pickpics.path(f"mandel.{mandel.DIVE_AT}")
    at.parent.mkdir(exist_ok=True)
    # as many greys as a tile's size shows, and half the file
    Image.fromarray(out).quantize(32).save(at, pnginfo=info, optimize=True)
    print(f"{at.name}: {count} cells, {at.stat().st_size // 1024} KB")


if __name__ == "__main__":
    dive_points()
