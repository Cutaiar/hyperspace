"""What crop quads hide, on points and on a depth picture. The quads
themselves, their frame and a patch's table of one are `cropquads`', named
here too.

**The rule** (one, for every quad that is `on`): a reading whose ray from the
sensor passes through the quad's rectangle and lies beyond it is dropped. A
quad is a screen held up in the room: what is behind it is not seen, what is
in front of it is. Several quads hide the union of what each hides.

**On a depth picture** the rule is a far limit per pixel: the depth at which
the pixel's ray meets the nearest quad it passes through (`limits`, made once
per set of quads, focal length and picture size), and a reading beyond it is
no reading (`cut`), one comparison a pixel. The ray of a pixel of a picture
smaller than the sensor's (a recording's) is that of the full picture's pixel
it stands for, as `skeleton.foreground` reads it. **On points** in the
sensor's frame, `keep` says the same of each point's own ray. Seen from the
sensor, a quad is a quad on the picture in `surfaces.Quad`'s shape
(`cropquads.image`): a pixel's ray passes through the rectangle exactly when
the pixel is inside it.

The device a patch's cloud node names applies the patch's quads
(`devices.DeviceRegistry.crop`).

A leaf: numpy, the standard library and `cropquads`; the patch's, imported by
the meta controller's devices.
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np

from .cropquads import (
    MAX_QUADS,
    REACH,
    SIZE,
    TURN,
    CropQuad,
    Point,
    Quad,
    image,
    read,
    refusal,
    row_of,
)

__all__ = ["MAX_QUADS", "NONE_MM", "REACH", "SIZE", "TURN", "CropQuad", "Point", "Quad", "cut",
           "image", "keep", "limits", "read", "refusal", "row_of"]

NONE_MM = 65535              # `limits` where no quad hides anything: beyond any reading


# ---------------------------------------------------------------- the rule

def keep(points: np.ndarray, quads) -> np.ndarray:
    """Which of `points` (N, 3, the sensor's frame) no `on` quad hides: a
    boolean (N,). A point is hidden when the segment from the sensor to it
    crosses a quad's rectangle before reaching it."""
    p = np.asarray(points, np.float32).reshape(-1, 3)
    out = np.ones(len(p), bool)
    for q in quads:
        if not q.on or not len(p):
            continue
        a, b, n = (np.asarray(v, np.float32) for v in q.axes())
        c = np.asarray(q.centre, np.float32)
        across = p @ n
        with np.errstate(divide="ignore", invalid="ignore"):
            lam = np.float32(c @ n) / across          # where along the segment the plane is
        hit = (lam > 0) & (lam < 1)
        if not hit.any():
            continue
        idx = np.nonzero(hit)[0]
        rel = p[idx] * lam[idx, None] - c
        inside = (np.abs(rel @ a) <= q.width / 2) & (np.abs(rel @ b) <= q.height / 2)
        out[idx[inside]] = False
    return out


@lru_cache(maxsize=8)
def limits(quads: tuple[CropQuad, ...], focal: float, shape: tuple[int, int],
           full: tuple[int, int] = (640, 480)) -> np.ndarray | None:
    """Per pixel of a depth picture of `shape` (rows, cols), the farthest
    reading in whole millimetres the `on` quads leave: (rows, cols) uint16,
    `NONE_MM` where no quad's rectangle is on the pixel's ray. `focal` is the
    full picture's focal length in pixels and `full` its (width, height); a
    pixel of a smaller picture stands for the full picture's pixel at the
    same fraction. None when no quad is on. Read-only and cached: it is made
    once for a set of quads."""
    on = [q for q in quads if q.on]
    if not on:
        return None
    h, w = shape
    fw, fh = full
    u = np.arange(w, dtype=np.float64) * (fw / w)
    v = np.arange(h, dtype=np.float64) * (fh / h)
    dx = ((u - fw / 2) / focal)[None, :]               # a pixel's ray per metre of depth
    dy = ((fh / 2 - v) / focal)[:, None]
    lim = np.full((h, w), np.inf)
    for q in on:
        a, b, n = (np.asarray(v, np.float64) for v in q.axes())
        c = np.asarray(q.centre, np.float64)
        across = dx * n[0] + dy * n[1] + n[2]
        with np.errstate(divide="ignore", invalid="ignore"):
            t = (c @ n) / across                       # the depth at which the ray meets the plane
        t = np.where(np.isfinite(t) & (t > 0), t, np.inf)
        tt = np.where(np.isfinite(t), t, 0.0)
        rx, ry, rz = dx * tt - c[0], dy * tt - c[1], tt - c[2]
        inside = ((np.abs(rx * a[0] + ry * a[1] + rz * a[2]) <= q.width / 2)
                  & (np.abs(rx * b[0] + ry * b[1] + rz * b[2]) <= q.height / 2))
        lim = np.where(inside & np.isfinite(t), np.minimum(lim, t), lim)
    out = np.where(np.isfinite(lim), np.clip(np.floor(lim * 1000.0), 0, NONE_MM - 1),
                   NONE_MM).astype(np.uint16)
    out.flags.writeable = False
    return out


def cut(depth: np.ndarray, lim: np.ndarray | None) -> np.ndarray:
    """`depth` (uint16 millimetres, 0 no reading) with every reading beyond
    `lim` (`limits`) made no reading: a new picture, or `depth` itself when
    there is no limit."""
    if lim is None:
        return depth
    return np.where(depth > lim, np.uint16(0), depth)
