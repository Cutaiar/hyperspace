"""A shape nested in itself without end: the Nest section of a shape node.

With `shape.<n>.nest` on, a 3D shape is drawn as levels: the shape, inside it
the shape it alternates with (`nest_with`; itself by default) turned by the
twist about the nest's axis and shrunk until it fits, inside that the first
shape again, and so on down. `nest_dive` moves the view through the levels
at a constant rate; the phases are a `ladder.Ladder` on the shape's state, so
the dive never ends and no knob step jumps the picture.

A level is as large as fits its parent (`fit`):

- touching: the largest copy whose every corner is inside every face plane
  of the parent at the turn it has, so a dual sits with its corners on the
  parent's faces (an octahedron in a cube at 1/√3) and a level's size follows
  the twist and the spin;
- insphere: the copy whose circumsphere is the parent's insphere, one size
  whatever the turn.

The levels are made for the frame (`geometry_of`) and drawn as any shape's
geometry is: through the shape's spin and pose, painter-sorted, with its
faces and points. The level the view stands on is the shape at its own size
when the dive is at a whole level, so a nest at rest is the shape with its
levels inside it. Levels larger than that fade out before they reach the eye.
"""

from __future__ import annotations

import functools
import math
from dataclasses import dataclass

import numpy as np

from . import fractal
from .geometry import SHAPES, face_triangles, face_uvs, faces, geom, is_3d

FITS = ("touching", "insphere")
SPINS = ("counter", "incremented")
AXES = ("upright", "corner", "skew")
_AXIS = tuple(np.asarray(a, dtype=np.float64) / np.linalg.norm(a)
              for a in ((0.0, 1.0, 0.0), (1.0, 1.0, 1.0), (2.0, 3.0, 5.0)))
TOUCHING, INSPHERE = range(2)
COUNTER, INCREMENTED = range(2)

PERIOD = 2.0                    # the ladder's: a nest alternates two shapes
R_MOST, R_LEAST = 0.97, 0.05    # a level's size against its parent's
NO_FACES = 0.5                  # …for a parent with no face planes (a curve)
SIZE_OUT = 1.6                  # a level this large has faded out; at 1 it is whole
SIZE_IN = 0.004                 # a level this small is not drawn; whole by 4 × this
LEVELS = 64                     # the most levels a frame draws


def nests(i: int) -> bool:
    """Whether shape i can be nested: a 3D shape built once (no fractal, no
    compound shape)."""
    return is_3d(i) and fractal.spec_of(i) is None and not SHAPES[i].layers


def with_choices() -> list[str]:
    """`nest_with`'s choices: itself, then every shape by its catalog index."""
    return ["itself", *(s.name for s in SHAPES)]


def other_of(s, i: int) -> int:
    """The shape the levels between are: `nest_with`'s, or shape i itself
    when that is itself or cannot be nested."""
    j = int(getattr(s, "nest_with", 0)) - 1
    return j if 0 <= j < len(SHAPES) and nests(j) else i


@functools.cache
def planes(i: int) -> tuple[np.ndarray, np.ndarray]:
    """Shape i's face planes, (unit normals (F, 3), distances (F,)) out from
    the middle: a point x is inside the shape's core while n·x ≤ d for each."""
    V = geom(i)["V"][:, :3]
    N, D = [], []
    for c in faces(i):
        p = V[list(c)]
        n = np.zeros(3)
        for a, b in zip(p, np.roll(p, -1, axis=0), strict=True):     # Newell's normal
            n += np.cross(a, b)
        length = np.linalg.norm(n)
        if length < 1e-12:
            continue
        n /= length
        d = float(n @ p.mean(axis=0))
        if d < 0.0:
            n, d = -n, -d
        if d > 1e-9:
            N.append(n)
            D.append(d)
    return np.asarray(N).reshape(-1, 3), np.asarray(D)


def about(axis: np.ndarray, angle: float) -> np.ndarray:
    """The 3×3 turn by `angle` radians about the unit `axis`."""
    x, y, z = axis
    k = np.array([[0.0, -z, y], [z, 0.0, -x], [-y, x, 0.0]])
    return np.eye(3) + math.sin(angle) * k + (1.0 - math.cos(angle)) * (k @ k)


def ratio(parent: int, child: int, turn: np.ndarray, fit: int) -> float:
    """The child's circumradius against the parent's, the child turned by
    `turn` (3×3) from the parent."""
    N, D = planes(parent)
    if not len(D):
        return NO_FACES
    if fit == INSPHERE:
        return float(D.min())
    reach = (geom(child)["V"][:, :3] @ turn.T) @ N.T            # (corners, planes)
    return float((D[None, :] / np.maximum(reach, 1e-9)).min())


@dataclass(frozen=True)
class Level:
    """One level of a frame: the shape, its circumradius against the shape
    node's own, its turn (3×3) and how much of it is drawn (0 … 1)."""

    form: int
    size: float
    turn: np.ndarray
    weight: float


def levels(s, i: int) -> list[Level]:
    """The levels shape state `s` draws of shape i this frame, outside in."""
    c = s.nest_clock
    root, toward = c.root % 2, c.toward
    forms = (i, other_of(s, i))
    axis = _AXIS[int(s.nest_axis) % len(_AXIS)]
    spins = int(s.nest_spins)

    def angle(j: int) -> float:
        a = math.radians((j - toward) * s.nest_twist + c.turn)
        if spins == COUNTER:
            return a + (-math.tau if (root + j) % 2 else math.tau) * c.spin
        return a + math.tau * (j * c.spin + c.carry)

    # the log of each level's size against its parent's, by the parent's
    # place from the root: a nest has two, and two levels on are `pair` smaller
    log_r = []
    for j in (0, 1):
        r = ratio(forms[(root + j) % 2], forms[(root + j + 1) % 2],
                  about(axis, angle(j + 1) - angle(j)), int(s.nest_fit))
        log_r.append(math.log(min(max(r * s.nest_slack, R_LEAST), R_MOST)))
    pair = log_r[0] + log_r[1]

    def size(j: int) -> float:
        half = j // 2
        return math.exp(half * pair + (j - 2 * half) * log_r[0] - toward * log_r[0])

    j = 0
    while size(j) >= SIZE_OUT:          # the root itself, grown past the fade
        j += 1
    while size(j - 1) < SIZE_OUT:
        j -= 1
    out: list[Level] = []
    while len(out) < LEVELS:
        sz = size(j)
        if sz < SIZE_IN:
            break
        weight = max(0.0, min(1.0, (SIZE_OUT - sz) / (SIZE_OUT - 1.0))
                     * min(1.0, (sz - SIZE_IN) / (3.0 * SIZE_IN)))
        out.append(Level(forms[(root + j) % 2], sz, about(axis, angle(j)), weight))
        j += 1
    return out


def geometry_of(s, i: int) -> dict:
    """The frame's geometry of shape i nested, as the scene pass takes a
    shape's: `V` (n, 4) in the shape's own frame, `E`, `n`, `m`, its `style`
    (each level's weight on its edges, points and faces; a stroke's width
    follows its level's size), and the faces' `tris` (T, 4), `tri_uv`
    (T, 3, 2) and `tri_alpha`."""
    Vs, Es, tris, uvs, tri_a = [], [], [], [], []
    e_alpha, e_width, e_m, p_alpha = [], [], [], []
    n = 0
    for lv in levels(s, i):
        g = geom(lv.form)
        V = np.zeros((g["n"], 4))
        V[:, :3] = (g["V"][:, :3] @ lv.turn.T) * lv.size
        Vs.append(V)
        Es.append(g["E"] + n)
        m = g["m"]
        e_alpha.append(np.full(m, lv.weight))
        e_width.append(np.full(m, min(1.0, lv.size) ** 0.5))
        e_m.append(np.full(m, float(m)))
        pa = np.full(g["n"], 0.0 if g.get("curve") else lv.weight)
        pa[g.get("corners", g["n"]):] = 0.0             # face points are not corners
        p_alpha.append(pa)
        t = face_triangles(lv.form)
        if len(t):
            tris.append(np.concatenate([t[:, :3] + n, t[:, 3:]], axis=1))
            uvs.append(face_uvs(lv.form).reshape(-1, 3, 2))
            tri_a.append(np.full(len(t), lv.weight))
        n += g["n"]

    def cat(parts, empty):
        return np.concatenate(parts) if parts else empty

    E = cat(Es, np.zeros((0, 2), np.int32)).astype(np.int32)
    T = cat(tris, np.zeros((0, 4), np.int32)).astype(np.int32)
    m = len(E)
    st = {"e_alpha": cat(e_alpha, np.zeros(0)), "e_width": cat(e_width, np.zeros(0)),
          "e_rgb": np.ones((m, 3)), "e_m": cat(e_m, np.zeros(0)),
          "p_alpha": cat(p_alpha, np.zeros(0)), "p_rgb": np.ones((n, 3)),
          "p_tinted": np.zeros(n, bool),
          "f_alpha": np.ones(int(T[:, 3].max()) + 1 if len(T) else 0)}
    return {"V": cat(Vs, np.zeros((0, 4))), "E": E, "n": n, "m": m, "style": st,
            "tris": T, "tri_uv": cat(uvs, np.zeros((0, 3, 2))), "tri_alpha": cat(tri_a, np.zeros(0))}
