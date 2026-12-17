"""Which neighbouring cells an endless flight shows through its walls.

An endless flight tiles one cell, the cube of half-width `radius` about the
sandbox's centre, without end (`flight.Flight.step`: `endless`). The camera is
always inside the cell, and a neighbour lies wholly beyond a face of it, so the
neighbour seen from the camera is the cell itself seen from a camera moved back
by one period (2 · radius) across that face. A **portal** is that moved camera:
`Portal.shift` is what to add to the real camera's position, and `weight` how
strongly the neighbour is shown, 1 at the face and 0 once the face is `reach`
away. Pure numpy, nothing from the package.

One portal per axis at most (the nearer face of that axis); the diagonal
neighbours are not shown. `picture_size` is the pixel size a portal's
picture is drawn at.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Portal:
    """A neighbour cell through the face of `axis` (0 x, 1 y, 2 z) on `sign`'s
    side (+1 or −1): the camera that sees it is the real one plus `shift`
    (world units), and it is shown at `weight` (0–1)."""

    axis: int
    sign: int
    weight: float
    shift: tuple[float, float, float]


def _smooth(t: float) -> float:
    t = min(max(t, 0.0), 1.0)
    return t * t * (3.0 - 2.0 * t)


def portals(p, radius: float, reach: float = 0.5, limit: int = 2) -> list[Portal]:
    """The portals for a camera at `p` in the cell's unit coordinates (each
    axis −1…1, a flight's position), the cell's half-width `radius` in world
    units: those whose face is nearer than `reach` (a fraction of the half-width,
    0–1), the nearest first, at most `limit`. Empty when the camera is deeper
    in the cell than `reach` on every axis or `limit` is 0."""
    p = np.asarray(p, dtype=np.float64).ravel()[:3]
    if not np.all(np.isfinite(p)) or not radius > 0.0 or limit <= 0 or not reach > 0.0:
        return []
    # DEBT: endless-no-diagonal-neighbours
    found: list[Portal] = []
    for axis in range(3):
        near = 1.0 - abs(float(p[axis]))                     # distance to the nearer face, in half-widths
        w = _smooth(1.0 - near / min(reach, 1.0))
        if w <= 0.0:
            continue
        sign = 1 if p[axis] >= 0.0 else -1
        shift = [0.0, 0.0, 0.0]
        shift[axis] = -sign * 2.0 * float(radius)
        found.append(Portal(axis, sign, w, (shift[0], shift[1], shift[2])))
    found.sort(key=lambda q: -q.weight)
    return found[:int(limit)]


def picture_size(frame: tuple[int, int], side: float) -> tuple[int, int]:
    """The pixel size a portal's picture is drawn at: the frame's aspect, its
    long side `side` px, never larger than the frame, at least 1 px each
    way."""
    w, h = max(int(frame[0]), 1), max(int(frame[1]), 1)
    s = side if math.isfinite(side) else 0.0
    long = min(max(round(s), 1), max(w, h))
    if w >= h:
        return long, max(1, round(long * h / w))
    return max(1, round(long * w / h)), long
