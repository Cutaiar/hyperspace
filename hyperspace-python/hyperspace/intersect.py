"""A plane's cut through a shape, as the triangles a mask pass fills.

The intersection node (`graph.IntersectNode`) passes where a plane meets
the inside of the shape wired into it. The inside is read off the shape's
faces by parity: looking down the plane's normal, a point of the plane is
inside a closed surface when an odd number of the surface's triangles lie
over it on the far side of the plane (`masks.MaskPasses.parity` counts
them). So this module hands over every triangle of the shape's surface,
moved into the plane's frame — x and y across the plane in the picture's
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

import math

import numpy as np

from . import fractal, geometry, shapeframe

# the most triangles a fractal's cells are cut from: the depth is lowered
# until its cells fit
MOST_TRIANGLES = 400_000
# the reach the picture fits at zoom 1: the shape's farthest point from its
# centre spans this share of the picture's half height
FILL = 0.92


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


def _fractal_surface(spec: fractal.Fractal, sh, depth: int) -> np.ndarray:
    """The cells of fractal `spec`, `depth` carvings deep (fewer when they
    would pass `MOST_TRIANGLES`), as triangles (T, 3, 3) in the shape's
    drawn 3D."""
    per = len(spec.tris)
    k = len(spec.centres)
    while depth > 0 and per * k ** depth > MOST_TRIANGLES:
        depth -= 1
    scale, offset = np.ones(1), np.zeros((1, 4))
    for _ in range(depth):
        # cell (s, o)'s children: (s · ratio, o + s · (1 − ratio) · centre)
        parent = np.repeat(scale, k)
        offset = (np.repeat(offset, k, axis=0)
                  + parent[:, None] * (1.0 - spec.ratio) * np.tile(spec.centres, (len(scale), 1)))
        scale = parent * spec.ratio
    V = spec.V[None, :, :] * scale[:, None, None] + offset[:, None, :]     # (cells, n, 4)
    flat = geometry.is_3d(int(sh.form))
    P, _, _ = geometry.turned_points(V.reshape(-1, 4), sh.spin_matrix(1.0, flat), sh.turn(),
                                     sh.depth4)
    P = P.reshape(len(scale), -1, 3)
    return P[:, spec.tris].reshape(-1, 3, 3)


def surface(sh, depth: int, w: int = 1, h: int = 1) -> np.ndarray:
    """Shape `sh`'s surface (a `view.ShapeState`) as it is drawn this frame:
    triangles (T, 3, 3) in its drawn 3D, empty for a shape with no faces.
    `depth`: how many carvings deep a fractal shape is cut."""
    spec = fractal.spec_of(int(sh.form))
    if spec is not None:
        return _fractal_surface(spec, sh, max(int(depth), 0))
    sf = shapeframe.frame(sh, max(int(w), 1), max(int(h), 1))
    if sf.walk is not None:
        return np.zeros((0, 3, 3))
    try:
        tris = np.asarray(sf.faces()[0])
    except AssertionError:                  # a frame made with no faces
        return np.zeros((0, 3, 3))
    if not len(tris):
        return np.zeros((0, 3, 3))
    return np.asarray(sf.P, dtype=np.float64)[tris[:, :3]]


def in_plane(tris: np.ndarray, *, slice_: float, tilt: float, turn: float, zoom: float,
             aspect: float) -> tuple[np.ndarray, float]:
    """Triangles `tris` (T, 3, 3) moved into the plane's frame for the
    parity pass: (T, 3, 3) float32, x and y in the picture's clip units
    (−1 … 1 across, `aspect` its width over its height), z the signed distance
    past the plane. `slice_` −1 … 1 puts the plane from the surface's nearest
    point along the normal to its farthest; `zoom` 1 fits the surface's reach
    from its centre to `FILL` of the picture's half height. Also returns the
    plane's place along its normal."""
    if not len(tris):
        return np.zeros((0, 3, 3), dtype=np.float32), 0.0
    R = plane_turn(tilt, turn)
    pts = tris.reshape(-1, 3)
    centre = 0.5 * (pts.min(axis=0) + pts.max(axis=0))
    q = (pts - centre) @ R.T
    reach = float(np.sqrt((q * q).sum(axis=1)).max()) or 1.0
    lo, hi = float(q[:, 2].min()), float(q[:, 2].max())
    s = min(max(float(slice_), -1.0), 1.0)
    at = lo + (s + 1.0) * 0.5 * (hi - lo)
    k = FILL * max(float(zoom), 1e-3) / reach
    out = np.empty_like(q)
    out[:, 0] = q[:, 0] * k / max(float(aspect), 1e-6)
    out[:, 1] = q[:, 1] * k
    out[:, 2] = q[:, 2] - at
    return out.reshape(-1, 3, 3).astype(np.float32), at
