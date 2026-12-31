"""What the scene pass draws of a shape this frame: one interface,
`provider(i).frame(shape, w, h, offset, eye)` → `ShapeFrame`, for every kind of
shape, so `render.draw_shape` draws them all by one rule and asks no shape
what it is.

- **A fixed shape** (a polytope, a solid, a surface, a curve) is its cached
  `geometry.geom`, turned by `geometry.shape_model`.
- **A compound shape** is its layers, each at its own spin (the same call;
  its per-layer weights are its `style`).
- **A morph** (`Morph`), while a shape node's `morph` carries one shape
  to the next, by its `morph_mode`. *Points*: a cloud of points sampled
  along the old shape's edges, each eased to its partner on the new
  shape's, over the old wireframe fading out and the new one's fading in;
  the cloud is drawn as the shape's points, so it shows only while they
  are on. *Vertices*: the node's swarm (`morph.Swarm`, `swarm_frame`), one
  particle a vertex, the new shape's wireframe joined on them from the
  first frame and the old one's fading on theirs (*optimal* the same, paired
  for the least travel). *Wythoff*, *compatible*, *progressive*: the node's
  `morphpath.Path`, a whole shape at each fraction of the way (`path_frame`).
  Each is one frame whose per-row weights are its `style` (as a compound
  shape's are).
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
from functools import cache

import numpy as np

from . import fractal
from .geometry import (
    camera_axes,
    face_triangles,
    face_uvs,
    geom,
    is_3d,
    shape_model,
    turned_depth,
    turned_points,
)
from .morph import Swarm
from .morphpath import Path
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


# the morph's cloud: how many points it carries; the most of the morph a
# point may wait before it sets off (a fraction of the time, each point its
# own, so the cloud moves as a swarm and not as one rigid sheet); and its
# ease-out's steepness: a point's remaining way falls by 2^-EASE over its run,
# most of the way in the first third and a long settle after
MORPH_POINTS = 1200
MORPH_STAGGER = 0.2
MORPH_EASE = 10.0
# a cloud point's weight against a corner's (its alpha, and its radius by
# the square root, as a compound layer's points): lighter, so the cloud
# reads as dust along the edges rather than as a second wireframe
MORPH_WEIGHT = 0.6


def ease_out(q):
    """The morph's ease, 0 at q = 0 to 1 at q = 1: an exponential approach
    (the way left falls by the same fraction every equal step) rescaled to
    land exactly on 1."""
    q = np.clip(q, 0.0, 1.0)
    return (1.0 - np.exp2(-MORPH_EASE * q)) / (1.0 - 2.0 ** -MORPH_EASE)


def _smooth(a: float, b: float, x: float) -> float:
    """0 at or below `a`, 1 at or above `b`, a smoothstep between."""
    t = min(max((x - a) / (b - a), 0.0), 1.0)
    return t * t * (3.0 - 2.0 * t)


def _rest(f: float, flat: bool) -> np.ndarray:
    return np.eye(4)


@cache
def _samples(i: int, n: int = MORPH_POINTS) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(a, b, t): `n` points spread evenly by length along shape i's edges at
    rest, each the fraction `t` of the way from vertex `a` to vertex `b`; a
    shape with no edges, its vertices in turn (`a` = `b`)."""
    g = geom(i)
    E = np.asarray(g["E"], dtype=np.int64).reshape(-1, 2)
    if not len(E):
        a = np.arange(n) % max(int(g["n"]), 1)
        return a, a, np.zeros(n)
    P, _, _ = shape_model(i, _rest)
    length = np.linalg.norm(P[E[:, 1]] - P[E[:, 0]], axis=1)
    if length.sum() <= 0.0:
        length = np.ones(len(E))
    ends = np.cumsum(length)
    at = (np.arange(n) + 0.5) / n * ends[-1]
    e = np.minimum(np.searchsorted(ends, at, side="right"), len(E) - 1)
    t = np.clip((at - (ends[e] - length[e])) / np.maximum(length[e], 1e-12), 0.0, 1.0)
    return E[e, 0], E[e, 1], t


@cache
def _pairing(src: int, dst: int) -> tuple[tuple, tuple, np.ndarray]:
    """Shape `src`'s samples and shape `dst`'s, each point paired with the
    one at the same place in the other's order (both ordered by their angle
    about their own centre at rest, so a point travels to the matching side
    of the new shape), and each point's wait (`MORPH_STAGGER`'s share)."""
    out = []
    for i in (src, dst):
        a, b, t = _samples(i)
        P, _, _ = shape_model(i, _rest)
        X = P[a] + (P[b] - P[a]) * t[:, None]
        X = X - X.mean(axis=0)
        order = np.argsort(np.arctan2(X[:, 1], X[:, 0]), kind="stable")
        out.append((a[order], b[order], t[order]))
    wait = np.random.default_rng(src * 7919 + dst).uniform(0.0, MORPH_STAGGER, MORPH_POINTS)
    return out[0], out[1], wait


def _at(f: ShapeFrame, sample: tuple) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """A frame's P, w4 and pd at the sampled points (`_samples`)."""
    a, b, t = sample
    T = t[:, None]
    return (f.P[a] + (f.P[b] - f.P[a]) * T, f.w4[a] + (f.w4[b] - f.w4[a]) * t,
            f.pd[a] + (f.pd[b] - f.pd[a]) * t)


def _weights(f: ShapeFrame) -> dict:
    """A frame's per-row weights as a compound shape's `style` has them: its
    own (a compound shape's), else every one 1 but the points a shape does
    not dot (a curve's, the rows after its corners)."""
    tris = f.faces()[0]
    nf = int(tris[:, 3].max()) + 1 if len(tris) else 0
    if f.style is not None:
        st = {k: np.array(v, copy=True) for k, v in f.style.items()}
        if len(st["f_alpha"]) < nf:
            st["f_alpha"] = np.concatenate([st["f_alpha"], np.ones(nf - len(st["f_alpha"]))])
        return st
    return {**_plain_weights(f.g, len(f.P), f.dens_m), "f_alpha": np.ones(nf)}


def _plain_weights(g: dict, n: int, dens_m: int) -> dict:
    """The edge and point weights of a shape with no `style` of its own
    (`_weights`), `n` rows, `dens_m` the edge count its strokes read; no
    face weights, so no faces made."""
    m = len(g["E"])
    p_alpha = np.zeros(n) if g.get("curve") else np.ones(n)
    p_alpha[g.get("corners", n):] = 0.0
    return {"e_alpha": np.ones(m), "e_width": np.ones(m), "e_rgb": np.ones((m, 3)),
            "e_m": np.full(m, float(max(dens_m, 1))), "p_alpha": p_alpha,
            "p_rgb": np.ones((n, 3)), "p_tinted": np.zeros(n, bool)}


class Morph:
    """The points morph: shape `src` carried to shape `dst`, `p` (0 to 1)
    of the way: the cloud (`MORPH_POINTS` points, each eased from its place on `src` to its
    partner on `dst` once its wait is over), then `dst`'s rows, then `src`'s,
    both turned by the node's spin as they would be drawn. `src`'s lines,
    points and faces fade out over the first 30 %, `dst`'s fade in over the
    last 40 %, and the cloud fades in at once and out as `dst` comes in, so
    the frame at 0 is `src`'s and the frame at 1 is `dst`'s, the depth cue's
    ends with them. Neither may be
    a fractal (`view.ShapeState.step_morph`)."""

    def __init__(self, src: int, dst: int, p: float):
        self.src, self.dst, self.p = src, dst, float(p)

    def frame(self, s, w: int, h: int, offset=None, eye=None) -> ShapeFrame:
        fa = Fixed(self.src).frame(s, w, h, offset, eye)
        fb = Fixed(self.dst).frame(s, w, h, offset, eye)
        return self._points(fa, fb)

    def _points(self, fa: ShapeFrame, fb: ShapeFrame) -> ShapeFrame:
        """The points morph: the cloud first, then `dst`'s rows, then
        `src`'s, each at its own place."""
        p = self.p
        sa, sb, wait = _pairing(self.src, self.dst)
        Pa, wa, da = _at(fa, sa)
        Pb, wb, db = _at(fb, sb)
        k = ease_out((p - wait) / (1.0 - MORPH_STAGGER))
        cloud = (Pa + (Pb - Pa) * k[:, None], wa + (wb - wa) * k, da + (db - da) * k)
        gone, come = 1.0 - _smooth(0.0, 0.3, p), _smooth(0.6, 1.0, p)
        lit = MORPH_WEIGHT * _smooth(0.0, 0.1, p) * (1.0 - come)
        P = np.concatenate([cloud[0], fb.P, fa.P])
        w4 = np.concatenate([cloud[1], fb.w4, fa.w4])
        pd = np.concatenate([cloud[2], fb.pd, fa.pd])
        return self._composite(fa, fb, P, w4, pd, lit, gone, come)

    def _composite(self, fa: ShapeFrame, fb: ShapeFrame, P, w4, pd, lit, gone: float,
                   come: float) -> ShapeFrame:
        """One frame of rows `P`, `w4`, `pd`: the cloud's (`lit` its weight;
        None, no cloud), then `dst`'s at weight `come`, then `src`'s at
        `gone`, with both shapes' edges and faces on their rows."""
        p = self.p
        n = 0 if lit is None else MORPH_POINTS
        nb = len(fb.P)
        A, B = _weights(fa), _weights(fb)
        st = {
            "e_alpha": np.concatenate([B["e_alpha"] * come, A["e_alpha"] * gone]),
            "e_width": np.concatenate([B["e_width"], A["e_width"]]),
            "e_rgb": np.concatenate([B["e_rgb"], A["e_rgb"]]),
            "e_m": np.concatenate([B["e_m"], A["e_m"]]),
            "p_alpha": np.concatenate([np.full(n, lit or 0.0), B["p_alpha"] * come,
                                       A["p_alpha"] * gone]),
            "p_rgb": np.concatenate([np.ones((n, 3)), B["p_rgb"], A["p_rgb"]]),
            "p_tinted": np.concatenate([np.zeros(n, bool), B["p_tinted"], A["p_tinted"]]),
            "f_alpha": np.concatenate([B["f_alpha"] * come, A["f_alpha"] * gone]),
        }
        E = np.concatenate([np.asarray(fb.g["E"]).reshape(-1, 2) + n,
                            np.asarray(fa.g["E"]).reshape(-1, 2) + n + nb]).astype(np.int32)
        g = {"V": P, "E": E, "n": len(P), "m": len(E), "style": st}
        nfb = len(B["f_alpha"])

        def faces():
            tb, ub, _ = fb.faces()
            ta, ua, _ = fa.faces()
            tb = tb.astype(np.int32) + np.array([n, n, n, 0], np.int32)
            ta = ta.astype(np.int32) + np.array([n + nb, n + nb, n + nb, nfb], np.int32)
            return np.concatenate([tb, ta]), np.concatenate([ub, ua]), None

        # the depth cue's ends slide from src's own extent to dst's, so the
        # rows faded out never stretch it (a 4D shape cues on w, a 3D one on z)
        m = _smooth(0.0, 1.0, p)
        cue = (float(fa.pd.min()) * (1.0 - m) + float(fb.pd.min()) * m,
               float(fa.pd.max()) * (1.0 - m) + float(fb.pd.max()) * m)
        return ShapeFrame(g, P, w4, pd, cue=cue, dens_m=fb.dens_m, _faces=faces)


@cache
def _form_weights(i: int) -> dict:
    """Shape i's per-row weights as `_weights` gives them for its frame;
    a shape with no `style` of its own has no "f_alpha" (every face
    weighs 1), so its faces are made only when they are drawn."""
    g = geom(i)
    if g.get("style") is None:
        return _plain_weights(g, g["n"], g["m"])
    sf = ShapeFrame(g, np.zeros((g["n"], 3)), np.ones(g["n"]), np.zeros(g["n"]),
                    dens_m=g["m"], _faces=lambda: (face_triangles(i), None, None))
    return _weights(sf)


@cache
def _rows_3d(i: int) -> np.ndarray:
    """Which of shape i's rows are a 3D part's (each layer's, a compound
    shape's), which cue on their depth toward the camera, not on w."""
    g = geom(i)
    out = np.zeros(g["n"], bool)
    for a, b, j, _ in g.get("layers") or [(0, g["n"], i, 1.0)]:
        out[a:b] = bool(is_3d(j))
    return out


def swarm_frame(sw: Swarm, offset=None, eye=None) -> ShapeFrame:
    """The vertices morph's frame (`morph.Swarm`): one row a particle, at
    its place; shape `sw.form`'s edges and faces on the particles holding
    their rows, so its wireframe is whole and joined wherever they are; the
    shape left's edges on theirs, in their own look × the ghost's weight;
    each particle weighted as the row it chases, × its own weight. Seen
    through a turned camera (`eye`) or a turned offset, a particle chasing a
    3D part's row cues on its depth toward that camera, as `Fixed.frame`'s
    rows do (`geometry.turned_depth`)."""
    i = sw.form
    g, Wt = geom(i), _form_weights(i)
    pd = sw.D
    back = seen_from(eye)
    if back is not None or offset is not None:
        if back is None:
            axis = np.asarray(offset, dtype=np.float64)[2, :3]
        else:
            axis = np.asarray(back, dtype=np.float64)
            if offset is not None:
                axis = np.asarray(offset, dtype=np.float64)[:3, :3].T @ axis
        pd = np.where(_rows_3d(i)[sw.aim], sw.X @ axis, sw.D)
    if sw.ghost_form >= 0 and len(sw.ghost):
        Wg, ge = _form_weights(sw.ghost_form), sw.ghost_edges
        ghost = (Wg["e_alpha"][ge] * sw.ghost_w, Wg["e_width"][ge], Wg["e_rgb"][ge],
                 Wg["e_m"][ge])
    else:
        z = np.zeros(0)
        ghost = (z, z, np.zeros((0, 3)), z)
    E_now = sw.own[np.asarray(g["E"], dtype=np.int64).reshape(-1, 2)]
    E = np.concatenate([E_now, sw.ghost]).astype(np.int32)
    a = sw.aim
    st = {
        "e_alpha": np.concatenate([Wt["e_alpha"], ghost[0]]),
        "e_width": np.concatenate([Wt["e_width"], ghost[1]]),
        "e_rgb": np.concatenate([Wt["e_rgb"], ghost[2]]),
        "e_m": np.concatenate([Wt["e_m"], ghost[3]]),
        "p_alpha": Wt["p_alpha"][a] * sw.alpha,
        "p_rgb": Wt["p_rgb"][a],
        "p_tinted": Wt["p_tinted"][a],
    }
    if "f_alpha" in Wt:
        st["f_alpha"] = Wt["f_alpha"]
    gg = {"V": sw.X, "E": E, "n": len(sw.X), "m": len(E), "style": st}

    def faces():
        t = face_triangles(i).astype(np.int64)
        t = np.concatenate([sw.own[t[:, :3]], t[:, 3:]], axis=1).astype(np.int32)
        return t, face_uvs(i).reshape(-1, 3, 2), None

    return ShapeFrame(gg, sw.X, sw.W, pd, dens_m=g["m"], _faces=faces)



def path_frame(s, path: Path, u: float, offset=None, eye=None) -> ShapeFrame:
    """A path morph's frame (`morphpath.Path`): the path's shape `u` of the
    way, turned by the node's spin and pose as a shape of its own (3D or 4D
    as `path.flat` says), in plain weights × the path's edge and vertex
    weights; no faces. Seen through a turned camera or offset, a 3D path
    cues on its depth toward that camera, as `Fixed.frame`'s rows do."""
    # DEBT: morph-paths-prototype
    V, E, ea, pa = path.at(u)
    V = np.asarray(V, dtype=np.float64)
    E = np.asarray(E, dtype=np.int64).reshape(-1, 2)
    P, w4, pd = turned_points(V, s.spin_matrix(1.0, path.flat), s.turn(), s.depth4)
    if path.flat:
        pd = P[:, 2].copy()
        back = seen_from(eye)
        if back is not None or offset is not None:
            if back is None:
                axis = np.asarray(offset, dtype=np.float64)[2, :3]
            else:
                axis = np.asarray(back, dtype=np.float64)
                if offset is not None:
                    axis = np.asarray(offset, dtype=np.float64)[:3, :3].T @ axis
            pd = P @ axis
    dens = max(geom(path.start)["m"], geom(path.end)["m"])
    g = {"V": P, "E": E.astype(np.int32), "n": len(P), "m": len(E)}
    st = _plain_weights(g, len(P), dens)
    st["e_alpha"] = st["e_alpha"] * np.asarray(ea, dtype=np.float64)
    st["p_alpha"] = st["p_alpha"] * np.asarray(pa, dtype=np.float64)
    g["style"] = st
    z3 = np.zeros((0, 4), np.int32)
    return ShapeFrame(g, P, w4, pd, dens_m=dens,
                      _faces=lambda: (z3, np.zeros((0, 3, 2)), None))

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


def provider(i: int, by_geom: bool = False) -> Fixed | Fractal:
    """Shape i's provider: a fractal's, a compound shape's or a fixed shape's.
    `by_geom`: a fractal as its built levels (a view with no `dive`, which
    cannot be zoomed into)."""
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
    fractal's cull read — `provider(s.form).frame`; while a vertices morph
    runs its swarm's (`swarm_frame`), while a path morph runs its path's
    (`path_frame`), while a points morph runs
    (`view.ShapeState.morph_progress`) `Morph`'s."""
    path = getattr(s, "path", None)
    if path is not None:
        return path_frame(s, path, s.morph_path_u(), offset, eye)
    sw = getattr(s, "swarm", None)
    if sw is not None:
        return swarm_frame(sw, offset, eye)
    p = s.morph_progress() if hasattr(s, "morph_progress") else None
    if p is not None:
        return Morph(s.morph_from, s.form, p).frame(s, w, h, offset, eye)
    return provider(s.form, by_geom=not hasattr(s, "dive")).frame(s, w, h, offset, eye)
