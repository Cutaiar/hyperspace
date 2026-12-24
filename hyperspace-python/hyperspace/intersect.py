"""A plane's cut through a shape, as the triangles a mask pass fills.

The intersection node (`graph.IntersectNode`) passes where a plane meets
the inside of the shape wired into it. The inside is read off the shape's
faces by parity: looking down the plane's normal, a point of the plane is
inside a closed surface when an odd number of the surface's triangles lie
over it on the far side of the plane (`masks.MaskPasses.parity` counts
them). So this module hands over the shape's surface, its corners
moved into the plane's frame and its triangles by index — x and y across the plane in the picture's
units, z the signed distance from the plane — and the pass keeps the parts
past the plane. Two faces that coincide (two cells of a fractal touching)
cancel, which is the union of the two cells, as it should be.

The shape is cut as it is drawn this frame: its 4D turn and the divide to
3D, then its pose's turn (`view.ShapeState.spin_matrix`, `turn`), before its
scale and place. A shape whose 3D picture is no closed surface (a 4D shape's
shadow, whose faces cross) is cut by the same rule: what shows is where its
faces overlap an odd number of times. A fractal shape (`fractal.FRACTALS`)
is cut as its cells, `depth` carvings deep, each cell the solid it is a copy
of; the dive does not move it. A shape with no faces (a curve, a star) has
nothing to cut.

Imports numpy and the geometry modules only; no GL.
"""

from __future__ import annotations

import functools
import math

import numpy as np

from . import fractal, geometry, shapeframe

# the most triangles a fractal's cells are cut from: the depth is lowered
# until its cells fit
MOST_TRIANGLES = 400_000
# the reach the picture fits at zoom 1: the shape's farthest point from its
# centre spans this share of the picture's shorter half side
FILL = 0.92
# how far inside the surface's span along the normal the plane stays at
# slice ±1, as a share of that span
EDGE = 1e-4


def plane_turn(tilt: float, turn: float) -> np.ndarray:
    """The plane's frame, rows: across it (the picture's right), up it, and
    its normal, each in the shape's drawn 3D. At tilt 0 and turn 0 it faces
    the eye (normal +z); `tilt` degrees tip it about the picture's horizontal,
    `turn` degrees about its vertical."""
    a, b = math.radians(float(tilt)), math.radians(float(turn))
    ca, sa, cb, sb = math.cos(a), math.sin(a), math.cos(b), math.sin(b)
    about_x = np.array([[1.0, 0.0, 0.0], [0.0, ca, -sa], [0.0, sa, ca]])
    about_y = np.array([[cb, 0.0, sb], [0.0, 1.0, 0.0], [-sb, 0.0, cb]])
    return (about_y @ about_x).T


@functools.lru_cache(maxsize=16)
def _cells(name: str, depth: int) -> tuple[np.ndarray, np.ndarray]:
    """Fractal `name`'s cells, `depth` carvings deep: their corners (cells × n,
    4), unturned, and their triangles (T, 3) into those corners. The same
    for every frame, so made once."""
    spec = fractal.FRACTALS[name]
    k = len(spec.centres)
    scale, offset = np.ones(1), np.zeros((1, 4))
    for _ in range(depth):
        # cell (s, o)'s children: (s · ratio, o + s · (1 − ratio) · centre)
        parent = np.repeat(scale, k)
        offset = (np.repeat(offset, k, axis=0)
                  + parent[:, None] * (1.0 - spec.ratio) * np.tile(spec.centres, (len(scale), 1)))
        scale = parent * spec.ratio
    n = len(spec.V)
    V = spec.V[None, :, :] * scale[:, None, None] + offset[:, None, :]
    tris = (spec.tris[None, :, :] + (np.arange(len(scale)) * n)[:, None, None]).reshape(-1, 3)
    V.setflags(write=False)
    tris.setflags(write=False)
    return V.reshape(-1, 4), tris.astype(np.int32)


def _fractal_surface(spec: fractal.Fractal, sh, depth: int) -> tuple[np.ndarray, np.ndarray]:
    """The cells of fractal `spec`, `depth` carvings deep (fewer when they
    would pass `MOST_TRIANGLES`), in the shape's drawn 3D (`surface`)."""
    per, k = len(spec.tris), len(spec.centres)
    while depth > 0 and per * k ** depth > MOST_TRIANGLES:
        depth -= 1
    V, tris = _cells(fractal.name_of(spec), depth)
    flat = geometry.is_3d(int(sh.form))
    P, _, _ = geometry.turned_points(V, sh.spin_matrix(1.0, flat), sh.turn(), sh.depth4)
    return P, tris


def is_fractal(sh) -> bool:
    """Whether shape `sh` is cut as a fractal's cells (`fractal.FRACTALS`)."""
    return fractal.spec_of(int(sh.form)) is not None


NONE = (np.zeros((0, 3)), np.zeros((0, 3), dtype=np.int32))


def surface(sh, depth: int, w: int = 1, h: int = 1) -> tuple[np.ndarray, np.ndarray]:
    """Shape `sh`'s surface (a `view.ShapeState`) as it is drawn this frame:
    its corners (n, 3) in its drawn 3D and its triangles (T, 3) into them,
    none for a shape with no faces. `depth`: how many carvings deep a
    fractal shape is cut."""
    spec = fractal.spec_of(int(sh.form))
    if spec is not None:
        return _fractal_surface(spec, sh, max(int(depth), 0))
    sf = shapeframe.frame(sh, max(int(w), 1), max(int(h), 1))
    if sf.walk is not None:
        return NONE
    try:
        tris = np.asarray(sf.faces()[0])
    except AssertionError:                  # a frame made with no faces
        return NONE
    if not len(tris):
        return NONE
    # only the corners on a face: a compound's wire-only layers and a morph's
    # spare rows would stretch the plane's span and the fit past the faces
    used, idx = np.unique(tris[:, :3], return_inverse=True)
    return (np.asarray(sf.P, dtype=np.float64)[used],
            idx.reshape(-1, 3).astype(np.int32))


def in_plane(P: np.ndarray, tris: np.ndarray, *, slice_: float, tilt: float, turn: float,
             zoom: float, aspect: float) -> tuple[np.ndarray, float]:
    """A surface's corners (`surface`: `P`, every one on a face of `tris`)
    moved into the plane's frame for the parity pass, which draws them by
    `tris`: (n, 3) float32, x and y in the picture's clip units (−1 … 1 across,
    `aspect` its width over its height), z the signed distance past the plane.
    `slice_` −1 … 1 puts the plane from the surface's nearest point along the
    normal to its farthest, kept `EDGE` of that span inside, so a face lying
    in the plane at either end is counted on the far side alike. `zoom` 1 fits
    the surface's reach from its centre to `FILL` of the picture's shorter
    half side. Also returns the plane's place along its normal."""
    if not len(tris) or not len(P):
        return np.zeros((0, 3), dtype=np.float32), 0.0
    R = plane_turn(tilt, turn)
    centre = 0.5 * (P.min(axis=0) + P.max(axis=0))
    q = (P - centre) @ R.T
    reach = float(np.sqrt((q * q).sum(axis=1)).max()) or 1.0
    lo, hi = float(q[:, 2].min()), float(q[:, 2].max())
    s = min(max(float(slice_), -1.0), 1.0)
    span = hi - lo
    at = min(max(lo + (s + 1.0) * 0.5 * span, lo + EDGE * span), hi - EDGE * span)
    k = FILL * max(float(zoom), 1e-3) / reach * min(1.0, float(aspect))
    out = np.empty(q.shape, dtype=np.float32)
    out[:, 0] = q[:, 0] * k / max(float(aspect), 1e-6)
    out[:, 1] = q[:, 1] * k
    out[:, 2] = q[:, 2] - at
    return out, at
