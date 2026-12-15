"""What the scene pass draws of a shape this frame: one interface,
`provider(i).frame(shape, w, h, offset, eye)` → `ShapeFrame`, for every kind of
shape, so `render.draw_shape` draws them all by one rule and asks no shape
what it is.

- **A fixed shape** (a polytope, a solid, a surface, a curve) is its cached
  `geometry.geom`, turned by `geometry.shape_model`.
- **A compound shape** is its layers, each at its own spin (the same call;
  its per-layer weights are its `style`).
- **A nested shape** (nest.py: a 3D shape with its Nest on) is made for the
  frame: its levels, each the shape or the one it alternates with, turned
  and sized by the nest's phases, then turned as one by the shape's spin.
- **A fractal** (fractal.py) is made for the frame: `fractal.walk` picks the
  cells the eye can see. Sorted, the CPU makes their geometry
  (`fractal.geometry_of`) and the pass painter-sorts it as any shape's;
  additive, the cells go to the GPU as instance rows (`walk`, drawn by
  fractal_gl.py) and nothing is sorted.

A fractal's differences from a fixed shape are fields here: the depth
cue's fixed ends (`cue`), the count the stroke density reads (`dens_m`),
whether a stroke scales with shape.1.scale (`zoom_strokes`), and the
frame's own triangles and their uvs and weights. For a fixed shape or a
compound shape every field is what `geometry` gives for it.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

import numpy as np

from . import fractal, nest
from .geometry import (
    camera_axes,
    face_triangles,
    face_uvs,
    geom,
    shape_model,
    turned_depth,
    turned_points,
)
from .world import aligned


@dataclass(eq=False)
class ShapeFrame:
    """One frame of a shape, as the scene pass draws it.

    `g`: the geometry dict (`V`, `E`, `n`, `m`, and a scene's `style`, a
    curve's `curve`, a star's `corners`); `P`, `w4`, `pd`: each point in 3D before shape.1.scale and
    pan, its 4D divisor and its depth cue (nearer is larger). `cue`: the
    cue's fixed ends, None for `pd`'s own extent. `dens_m`: the edge count
    the stroke density reads. `zoom_strokes`: a stroke
    scales with shape.1.scale. `walk`: a fractal drawn on the GPU (its cells;
    `P` is then only their bounding box's corners, for the copies' cull)."""

    g: dict
    P: np.ndarray
    w4: np.ndarray
    pd: np.ndarray
    cue: tuple[float, float] | None = None
    dens_m: int = 0
    zoom_strokes: bool = True
    walk: fractal.Walk | None = None
    # the faces, made only when drawn: (T, 4) corners and face id, (T, 3, 2)
    # uvs, and each triangle's own weight (None: every one 1)
    _faces: Callable[[], tuple] | None = field(default=None, repr=False)

    @property
    def style(self) -> dict | None:
        return self.g.get("style")

    def faces(self) -> tuple[np.ndarray, np.ndarray, np.ndarray | None]:
        """(tris, uv, alpha): the triangles, (T, 4) — three corners and the
        face — their corners' uvs (T, 3, 2), and each one's weight or None."""
        assert self._faces is not None
        return self._faces()


class Fixed:
    """A shape whose geometry is built once (`geometry.geom`)."""

    def __init__(self, i: int):
        self.i = i

    def frame(self, s, w: int, h: int, offset=None, eye=None) -> ShapeFrame:
        i = self.i
        g = geom(i)
        P, w4, pd = shape_model(i, s.spin_matrix, s.turn(), d4=s.depth4)
        back = seen_from(eye)
        if back is not None:
            # a turned camera: a 3D shape sorts and cues on its depth toward
            # that camera (after the offset's turn); a 4D shape's cue stays its w
            pd = turned_depth(i, P, pd, offset, back)
        elif offset is not None:
            # a turned offset turns a 3D shape before
            # the painter sort and the depth cue read its depth, so it sorts and
            # shades by where it is now; a 4D shape's cue stays its w
            pd = turned_depth(i, P, pd, offset)
        return ShapeFrame(g, P, w4, pd, dens_m=g["m"],
                          _faces=lambda: (face_triangles(i),
                                          face_uvs(i).reshape(-1, 3, 2), None))


class Compound(Fixed):
    """A compound shape: its layers, each turned at its own spin
    by `shape_model`, each edge's and point's weight its layer's (`style`)."""


class Nest:
    """A 3D shape nested in itself (nest.py), made for the frame: every level
    turned by the shape's one spin, each edge's, point's and face's weight
    its level's (`style`)."""

    def __init__(self, i: int):
        self.i = i

    def frame(self, s, w: int, h: int, offset=None, eye=None) -> ShapeFrame:
        i = self.i
        g = nest.geometry_of(s, i)
        P, w4, _ = turned_points(g["V"], s.spin_matrix(1.0, True), s.turn(), s.depth4)
        # every level is 3D: it sorts and cues on its depth toward the camera,
        # after the offset's turn (as `geometry.turned_depth` reads a 3D shape)
        back = seen_from(eye)
        axis = np.array([0.0, 0.0, 1.0]) if back is None else np.asarray(back, dtype=np.float64)
        if offset is not None:
            axis = np.asarray(offset, dtype=np.float64)[:3, :3].T @ axis
        pd = P @ axis
        return ShapeFrame(g, P, w4, pd, dens_m=geom(i)["m"],
                          _faces=lambda: (g["tris"], g["tri_uv"], g["tri_alpha"]))


class Fractal:
    """A self-similar shape (fractal.py), made for the frame. `additive`:
    the cells go to the GPU unsorted (`shape.1.frac_additive`); else the CPU
    makes the frame's geometry and the pass sorts it."""

    def __init__(self, spec: fractal.Fractal):
        self.spec = spec

    def frame(self, s, w: int, h: int, offset=None, eye=None) -> ShapeFrame:
        wk = fractal.walk(self.spec, s, w, h, offset, eye)
        if getattr(s, "frac_additive", False):
            return self._gpu(wk)
        g, P, w4, pd = fractal.geometry_of(wk)
        return ShapeFrame(g, P, w4, pd, cue=g["cue"], dens_m=g["dens_m"], zoom_strokes=False,
                          _faces=lambda: (g["tris"], g["tri_uv"], g["tri_alpha"]))

    @staticmethod
    def _gpu(wk: fractal.Walk) -> ShapeFrame:
        # the cells' reach as a box, for the copies' cull (render._copies_of):
        # each cell's centre ± its radius, placed as its points would be
        X = np.concatenate([wk.line_o, wk.face_o, wk.origin[None]])
        R = np.concatenate([wk.line_s, wk.face_s, [wk.scale]])
        P, div4, _, _ = wk.place(X)
        r = (R * wk.d4 / div4)[:, None]              # its radius, through the 4D divide
        box = np.concatenate([P - r, P + r])
        g = {"V": X, "E": np.zeros((0, 2), np.int32), "n": len(box), "m": 0}
        return ShapeFrame(g, box, np.ones(len(box)), np.zeros(len(box)), cue=wk.cue,
                          dens_m=fractal.DENS_M, zoom_strokes=False, walk=wk,
                          _faces=lambda: (np.zeros((0, 4), np.int32), np.zeros((0, 3, 2)), None))


def seen_from(eye) -> np.ndarray | None:
    """The back axis of camera `eye` (a `view.CameraState`; None the
    default camera) in the world, or None while it is the default camera's
    +z: the direction a shape's painter sort and depth cue read its depth
    along (`geometry.turned_depth`)."""
    pose = getattr(eye, "pose", None)
    if pose is None:
        return None
    back = camera_axes(pose)[1][:, 2]
    return None if back[0] == 0.0 and back[1] == 0.0 and back[2] == 1.0 else back


def drawn_offset(s, world=None, oid: str = ""):
    """The offset the scene pass composes after the shape `s`'s own geometry
    and its pose's scale and position (a 4×4 in the world's axes about its
    position, `world.aligned`; None the identity). A fractal the view is
    inside draws the room placement it had as an object (`Dive.shift`,
    fixed in world units: in the home's frame ÷ shape.1.scale); its flight
    is folded into the view itself. Otherwise the offset of `world` (a
    `world.World`; None, none) on the object `oid`, the shape's node id,
    while it is an object (`World.offset`); while it is the space, no shape
    draws it."""
    d = getattr(s, "dive", None)
    if d is not None and d.inside and fractal.spec_of(s.form) is not None:
        sh = np.asarray(d.shift, dtype=np.float64)
        if not sh.any():
            return None
        m = np.eye(4)
        m[:3, 3] = sh / max(float(s.zoom), 1e-3)
        return m
    offset = world.offset(oid) if world is not None and hasattr(world, "offset") else None
    return None if offset is None else aligned(offset, s.pose.ql)


def provider(i: int, by_geom: bool = False, nested: bool = False) -> Fixed | Fractal | Nest:
    """Shape i's provider: a fractal's, a compound shape's or a fixed shape's
    — or, `nested`, a nest's, for a shape that can be one (`nest.nests`).
    `by_geom`: a fractal as its built levels (a view with no `dive`, which
    cannot be zoomed into)."""
    if nested and nest.nests(i):
        return Nest(i)
    spec = fractal.spec_of(i)
    if spec is not None and not by_geom:
        return Fractal(spec)
    if geom(i).get("layers"):
        return Compound(i)
    return Fixed(i)


def frame(s, w: int, h: int, offset=None, eye=None) -> ShapeFrame:
    """The shape `s` (a `view.ShapeState`) shows this frame, seen through
    `eye` (a `view.CameraState`: the camera of the scene it is drawn for;
    None the default camera), which its painter sort, its depth cue and a
    fractal's cull read — `provider(s.form).frame`."""
    return provider(s.form, by_geom=not hasattr(s, "dive"),
                    nested=bool(getattr(s, "nest", False))).frame(s, w, h, offset, eye)
