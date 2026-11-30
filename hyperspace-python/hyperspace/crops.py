"""Crop quads: flat rectangles placed in a depth sensor's own space that hide
what lies behind them.

**The frame** is the sensor's, not the cloud's: metres, x to the right as the
sensor looks out (the unmirrored depth picture's right), y up, z the depth it
reads, forward from the sensor. A cloud's `centre` and `mirror` do not move a
quad, so changing where the cloud is drawn leaves the crop where it was in the
room.

**A quad** is a rectangle: its `centre`, its `width` along its own x and
`height` along its own y, turned by `yaw` (about the vertical: positive takes
its right edge away from the sensor), `pitch` (about its own horizontal:
positive leans its top away) and `roll` (in its plane, counter-clockwise as
the sensor sees it). Unturned, it faces the sensor square on. Its corners run
top-left, top-right, bottom-right, bottom-left as the sensor sees them, the
order of `surfaces.Quad`.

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
sensor, a quad is a quad on the picture in `surfaces.Quad`'s shape (`image`):
a pixel's ray passes through the rectangle exactly when the pixel is inside
it.

**A patch's crop** is a cloud node's `crop` (`graph.CloudAt`): a list of
tables, each ``{"centre": [x, y, z], "size": [width, height], "turn": [yaw,
pitch, roll], "on": true}`` (`turn` degrees, and `on`, optional), read by
`read` and written by `row_of`. The device the node names applies it
(`devices.DeviceRegistry.crop`).

A leaf: numpy and the standard library; the patch's, imported by the meta
controller's devices.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

Point = tuple[float, float]
Quad = tuple[Point, Point, Point, Point]     # `surfaces.Quad`'s shape: four corners, in its order

MAX_QUADS = 8
REACH = 10.0                 # metres: how far from the sensor a centre may sit, on any axis
SIZE = (0.02, 10.0)          # metres: a side's least and most
TURN = 180.0                 # degrees: a turn's most either way
NONE_MM = 65535              # `limits` where no quad hides anything: beyond any reading


@dataclass(frozen=True)
class CropQuad:
    """One rectangle in the sensor's frame (see the module docstring)."""

    centre: tuple[float, float, float] = (0.0, 0.0, 2.0)
    width: float = 1.0
    height: float = 1.0
    yaw: float = 0.0
    pitch: float = 0.0
    roll: float = 0.0
    on: bool = True

    def axes(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Its own x (along the width), y (along the height) and normal, unit
        vectors in the sensor's frame; the normal points away from the sensor
        when unturned."""
        ys, ps, rs = (math.radians(v) for v in (self.yaw, self.pitch, self.roll))
        cr, sr = math.cos(rs), math.sin(rs)
        a = np.array([cr, sr, 0.0])
        b = np.array([-sr, cr, 0.0])
        cp, sp = math.cos(ps), math.sin(ps)
        pitch = np.array([[1.0, 0.0, 0.0], [0.0, cp, -sp], [0.0, sp, cp]])
        cy, sy = math.cos(ys), math.sin(ys)
        yaw = np.array([[cy, 0.0, -sy], [0.0, 1.0, 0.0], [sy, 0.0, cy]])
        m = yaw @ pitch
        a, b = m @ a, m @ b
        return a, b, np.cross(a, b)

    def corners(self) -> np.ndarray:
        """(4, 3): top-left, top-right, bottom-right, bottom-left as the
        sensor sees it, in the sensor's frame."""
        a, b, _ = self.axes()
        c = np.asarray(self.centre, np.float64)
        hw, hh = self.width / 2, self.height / 2
        return np.array([c - hw * a + hh * b, c + hw * a + hh * b,
                         c + hw * a - hh * b, c - hw * a - hh * b])


# ---------------------------------------------------------------- the entry's rows

def _num(v) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool) and math.isfinite(v)


def _triple(v) -> bool:
    return isinstance(v, list | tuple) and len(v) == 3 and all(_num(x) for x in v)


def refusal(row) -> str:
    """Why `row` is not a crop quad's table ("" when it is)."""
    if not isinstance(row, dict):
        return "a crop quad is a table"
    extra = set(row) - {"centre", "size", "turn", "on"}
    if extra:
        return f"a crop quad has no {', '.join(sorted(extra))}"
    c = row.get("centre") or ()
    if not _triple(c) or not all(abs(float(x)) <= REACH for x in c):
        return f"centre is not [x, y, z] metres within {REACH:g} of the sensor"
    s = row.get("size")
    if (not isinstance(s, list | tuple) or len(s) != 2 or not all(_num(x) for x in s)
            or not all(SIZE[0] <= float(x) <= SIZE[1] for x in s)):
        return f"size is not [width, height] metres from {SIZE[0]:g} to {SIZE[1]:g}"
    t = row.get("turn", (0.0, 0.0, 0.0))
    if not _triple(t) or not all(abs(float(x)) <= TURN for x in t):
        return f"turn is not [yaw, pitch, roll] degrees within ±{TURN:g}"
    if not isinstance(row.get("on", True), bool):
        return "on is not true or false"
    return ""


def read(rows) -> tuple[CropQuad, ...]:
    """An entry's `crop` as quads; a ValueError saying which row and why when
    it is not one."""
    if rows is None:
        return ()
    if not isinstance(rows, list | tuple):
        raise ValueError("crop is not a list of quads")    # noqa: TRY004 — said on the entry's line
    if len(rows) > MAX_QUADS:
        raise ValueError(f"crop has {len(rows)} quads: at most {MAX_QUADS}")
    out = []
    for i, row in enumerate(rows):
        why = refusal(row)
        if why:
            raise ValueError(f"crop quad {i + 1}: {why}")
        x, y, z = (float(v) for v in row["centre"])
        yaw, pitch, roll = (float(v) for v in row.get("turn", (0.0, 0.0, 0.0)))
        out.append(CropQuad((x, y, z), float(row["size"][0]), float(row["size"][1]),
                            yaw, pitch, roll, bool(row.get("on", True))))
    return tuple(out)


def row_of(q: CropQuad) -> dict:
    """A quad as the entry's table, millimetres and tenths of a degree."""
    row: dict = {"centre": [round(v, 3) for v in q.centre],
                 "size": [round(q.width, 3), round(q.height, 3)]}
    if q.yaw or q.pitch or q.roll:
        row["turn"] = [round(q.yaw, 1), round(q.pitch, 1), round(q.roll, 1)]
    if not q.on:
        row["on"] = False
    return row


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
        a, b, n = (v.astype(np.float32) for v in q.axes())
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
        a, b, n = q.axes()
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


def image(q: CropQuad, focal: float, full: tuple[int, int] = (640, 480)) -> Quad | None:
    """The quad as the sensor sees it: its corners on the unmirrored picture
    as fractions, top-left origin and y down, in `surfaces`' order; None
    when a corner is not in front of the sensor."""
    fw, fh = full
    pts = []
    for x, y, z in q.corners():
        if z <= 1e-3:
            return None
        pts.append((float((x * focal / z + fw / 2) / fw), float((fh / 2 - y * focal / z) / fh)))
    return pts[0], pts[1], pts[2], pts[3]
