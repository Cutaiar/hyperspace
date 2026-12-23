"""4D polytope construction — port of the geometry section of hyperspace.html.

Vertex order is load-bearing: the golden traces index vertices by
construction order, so every builder walks in exactly the order the JS
did (JS Map insertion order == Python dict insertion order).
"""

from __future__ import annotations

import functools
import math
import threading
from dataclasses import dataclass, field

import numpy as np
from numpy.random import default_rng

from .paramspec import PLANE_NAMES, PLANES

PHI = (1 + math.sqrt(5)) / 2
IP1 = 1 / PHI
IP2 = 1 / (PHI * PHI)
PH2 = PHI * PHI
R5 = math.sqrt(5)


def _round6(x: float) -> float:
    # JS Math.round rounds half toward +inf; Python round() banker's-rounds.
    return math.floor(x * 1e6 + 0.5) / 1e6 + 0.0


def kkey(v) -> tuple:
    return tuple(_round6(x) for x in v)


def _perms() -> list[tuple[list[int], bool]]:
    out: list[list[int]] = []

    def walk(cur, rest):
        if not rest:
            out.append(cur[:])
            return
        for i in range(len(rest)):
            walk(cur + [rest[i]], rest[:i] + rest[i + 1 :])

    walk([], [0, 1, 2, 3])
    result = []
    for p in out:
        inv = sum(1 for i in range(4) for j in range(i + 1, 4) if p[i] > p[j])
        result.append((p, inv % 2 == 0))
    return result


PERMS = _perms()


def expand(base, mode: str, into: dict | None = None) -> dict:
    m = into if into is not None else {}
    for p, even in PERMS:
        if mode == "even" and not even:
            continue
        v = [base[p[0]], base[p[1]], base[p[2]], base[p[3]]]
        for s in range(16):
            w = [
                -v[0] if s & 1 else v[0],
                -v[1] if s & 2 else v[1],
                -v[2] if s & 4 else v[2],
                -v[3] if s & 8 else v[3],
            ]
            m[kkey(w)] = w
    return m


def d2(a, b) -> float:
    return sum((x - y) ** 2 for x, y in zip(a, b))


def _pair_d2(V) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Every vertex pair i < j in row-major order (the order the nested
    loops walked) and its squared distance, bit-for-bit d2's: the squared
    coordinate differences summed left to right, as Python's sum does."""
    A = np.asarray(V, dtype=np.float64)
    iu, ju = np.triu_indices(len(A), k=1)
    if len(iu) == 0:
        return iu, ju, np.zeros(0)
    D = A[iu] - A[ju]
    d = D[:, 0] * D[:, 0]
    for k in range(1, A.shape[1]):
        d = d + D[:, k] * D[:, k]
    return iu, ju, d


def _pairs(iu: np.ndarray, ju: np.ndarray, keep: np.ndarray) -> list[list[int]]:
    return [[int(i), int(j)] for i, j in zip(iu[keep], ju[keep])]


def _distance_classes(d: np.ndarray, tol: float) -> list[float]:
    """The distinct distances in d as the old pair walk found them: in pair
    order, a distance opened a new class unless it was within tol (relative)
    of one already seen. One pass over d per class, not per pair."""
    out: list[float] = []
    if len(d) == 0:
        return out
    seen = np.zeros(len(d), bool)
    k = 0
    while True:
        x = float(d[k])
        out.append(x)
        seen |= np.abs(d - x) <= x * tol
        rest = np.flatnonzero(~seen[k:])
        if len(rest) == 0:
            return out
        k += int(rest[0])


def edges_by_min_dist(V, tol: float = 1e-4) -> list[list[int]]:
    """Every vertex pair at the minimum pairwise distance (within tol), as
    [i, j] with i < j in row-major order."""
    iu, ju, d = _pair_d2(V)
    if len(d) == 0:
        return []
    lim = float(d.min()) * (1 + tol) + 1e-9
    return _pairs(iu, ju, d <= lim)


def auto(V) -> dict:
    return {"V": V, "E": edges_by_min_dist(V)}


def cyc3(a: float, b: float, c: float) -> list[list[float]]:
    m: dict = {}
    for t in ([a, b, c], [b, c, a], [c, a, b]):
        for s in range(8):
            v = [-t[0] if s & 1 else t[0], -t[1] if s & 2 else t[1], -t[2] if s & 4 else t[2]]
            m[kkey(v)] = v
    return list(m.values())


def icosa3() -> list[list[float]]:
    return cyc3(0, 1, PHI)


def dodeca3() -> list[list[float]]:
    m: dict = {}
    for s in range(8):
        v = [-1 if s & 1 else 1, -1 if s & 2 else 1, -1 if s & 4 else 1]
        m[kkey(v)] = v
    for v in cyc3(0, IP1, PHI):
        m[kkey(v)] = v
    return list(m.values())


def prism(V3) -> dict:
    E3 = edges_by_min_dist(V3)
    min_l = min(math.sqrt(d2(V3[a], V3[b])) for a, b in E3)
    h, n = min_l / 2, len(V3)
    V = [[v[0], v[1], v[2], h] for v in V3] + [[v[0], v[1], v[2], -h] for v in V3]
    E: list[list[int]] = []
    for a, b in E3:
        E.append([a, b])
        E.append([a + n, b + n])
    for i in range(n):
        E.append([i, i + n])
    return {"V": V, "E": E}


def duoprism(n: int, m: int, equal_radii: bool = False) -> dict:
    r1 = 1.0 if equal_radii else 1 / (2 * math.sin(math.pi / n))
    r2 = 1.0 if equal_radii else 1 / (2 * math.sin(math.pi / m))
    V, E = [], []
    idx = lambda i, j: i * m + j
    for i in range(n):
        a = 2 * math.pi * i / n
        for j in range(m):
            b = 2 * math.pi * j / m
            V.append([r1 * math.cos(a), r1 * math.sin(a), r2 * math.cos(b), r2 * math.sin(b)])
    for i in range(n):
        for j in range(m):
            E.append([idx(i, j), idx((i + 1) % n, j)])
            E.append([idx(i, j), idx(i, (j + 1) % m)])
    return {"V": V, "E": E}


def simplex5() -> list[list[float]]:
    return [
        [1, 1, 1, -1 / R5],
        [1, -1, -1, -1 / R5],
        [-1, 1, -1, -1 / R5],
        [-1, -1, 1, -1 / R5],
        [0, 0, 0, 4 / R5],
    ]


# ---------------------------------------------------------------- builders

def _build_5cell() -> dict:
    V = simplex5()
    E = [[i, j] for i in range(5) for j in range(i + 1, 5)]
    return {"V": V, "E": E}


def _build_cubic_pyramid() -> dict:
    V, E = [], []
    for s in range(8):
        V.append([1 if s & 1 else -1, 1 if s & 2 else -1, 1 if s & 4 else -1, -0.25])
    V.append([0, 0, 0, 0.75])
    for i in range(8):
        for b in range(3):
            j = i ^ (1 << b)
            if j > i:
                E.append([i, j])
        E.append([i, 8])
    return {"V": V, "E": E}


def _build_tesseract() -> dict:
    V, E = [], []
    for s in range(16):
        V.append([
            1 if s & 1 else -1, 1 if s & 2 else -1,
            1 if s & 4 else -1, 1 if s & 8 else -1,
        ])
    for i in range(16):
        for b in range(4):
            j = i ^ (1 << b)
            if j > i:
                E.append([i, j])
    return {"V": V, "E": E}


def _build_rectified_5cell() -> dict:
    s5 = simplex5()
    V = [
        [(s5[i][k] + s5[j][k]) / 2 for k in range(4)]
        for i in range(5)
        for j in range(i + 1, 5)
    ]
    return auto(V)


def _build_16cell() -> dict:
    V = []
    for a in range(4):
        for s in (1, -1):
            v = [0, 0, 0, 0]
            v[a] = s
            V.append(v)
    E = []
    for i in range(8):
        for j in range(i + 1, 8):
            d = d2(V[i], V[j])
            if 1e-6 < d < 3.9:
                E.append([i, j])
    return {"V": V, "E": E}


def _build_24cell() -> dict:
    return auto(list(expand([1, 1, 0, 0], "all").values()))


def _build_trunc_tesseract() -> dict:
    a = 1 + math.sqrt(2)
    return auto(list(expand([1, a, a, a], "all").values()))


def _build_120cell() -> dict:
    m: dict = {}
    expand([0, 0, 2, 2], "all", m)
    expand([1, 1, 1, R5], "all", m)
    expand([IP2, PHI, PHI, PHI], "all", m)
    expand([IP1, IP1, IP1, PH2], "all", m)
    expand([0, IP2, 1, PH2], "even", m)
    expand([0, IP1, PHI, R5], "even", m)
    expand([IP1, 1, PHI, 2], "even", m)
    return auto(list(m.values()))


def _build_600cell() -> dict:
    m: dict = {}
    expand([2, 0, 0, 0], "all", m)
    expand([1, 1, 1, 1], "all", m)
    expand([PHI, 1, IP1, 0], "even", m)
    return auto(list(m.values()))


# ------------------------------- more 4-polytopes
#
# None touches the face pipeline; all are under 500 edges.

def perm5(c) -> list[list[float]]:
    """The 5-cell family's vertices: Σ c[k]·simplex5()[σ(k)] over every
    permutation σ of the five corners, deduplicated — a point of the
    5-cell's Wythoff construction, ringed by the 5-tuple c."""
    S = np.asarray(simplex5(), dtype=np.float64)
    m: dict = {}
    for p in _permutations5():
        v = [float(x) for x in sum(c[k] * S[p[k]] for k in range(5))]
        m[kkey(v)] = v
    return list(m.values())


def _permutations5() -> list[tuple[int, ...]]:
    out: list[tuple[int, ...]] = []

    def walk(cur, rest):
        if not rest:
            out.append(tuple(cur))
        for i in range(len(rest)):
            walk(cur + [rest[i]], rest[:i] + rest[i + 1:])

    walk([], [0, 1, 2, 3, 4])
    return out


def edges_by_classes(V, k: int, tol: float = 1e-4) -> list[list[int]]:
    """Edges between every pair at one of the k shortest distances — for a
    shape with more than one edge length (a Catalan dual)."""
    iu, ju, d = _pair_d2(V)
    keep = np.zeros(len(d), bool)
    for x in sorted(_distance_classes(d, tol))[:k]:
        keep |= np.abs(d - x) <= x * tol
    return _pairs(iu, ju, keep)


def _build_snub_24cell() -> dict:
    # the 600-cell's corners less its inscribed 24-cell's
    return auto(list(expand([PHI, 1, IP1, 0], "even").values()))


def _build_rectified_24cell() -> dict:
    return auto(list(expand([0, 1, 1, 2], "all").values()))


def _build_bitruncated_5cell() -> dict:
    # the decachoron: ten truncated tetrahedra, every cell alike
    return auto(perm5((0, 0, 1, 2, 2)))


def _build_omnitruncated_5cell() -> dict:
    # the 4D permutohedron: an open honeycomb of hexagons and squares
    return auto(perm5((0, 1, 2, 3, 4)))


def _build_grand_antiprism() -> dict:
    # the 600-cell less two great decagons in completely orthogonal planes:
    # through a corner and its nearest neighbour lies one decagon; the
    # plane orthogonal to that one holds the other
    V = np.asarray(_build_600cell()["V"], dtype=np.float64)
    V /= np.linalg.norm(V[0])
    d = np.linalg.norm(V - V[0], axis=1)
    nb = int(np.argmin(np.where(d > 1e-9, d, np.inf)))
    Q = np.linalg.qr(np.stack([V[0], V[nb]], axis=1), mode="complete")[0]
    near_p = np.linalg.norm(V @ Q[:, 2:], axis=1) < 1e-6     # in the decagon's plane
    near_q = np.linalg.norm(V @ Q[:, :2], axis=1) < 1e-6     # in its orthogonal plane
    assert near_p.sum() == near_q.sum() == 10
    return auto([list(v) for v in V[~(near_p | near_q)]])


def _build_disphenoidal_288() -> dict:
    # dual of the bitruncated 24-cell: the 24-cell's corners and its
    # dual's, all at radius 1; 576 tetragonal disphenoids, two edge lengths
    m: dict = {}
    for v in expand([1, 1, 0, 0], "all").values():
        w = [x / math.sqrt(2) for x in v]
        m[kkey(w)] = w
    expand([1, 0, 0, 0], "all", m)
    expand([0.5, 0.5, 0.5, 0.5], "all", m)
    V = list(m.values())
    return {"V": V, "E": edges_by_classes(V, 2)}


# ------------------- the rest of the shortlist: every candidate drawn,
# every form with a recipe, and the cheap extras. Coordinates are checked
# against a convex hull.

R2 = math.sqrt(2)


def _expand_all(*bases) -> dict:
    m: dict = {}
    for b in bases:
        expand(b, "all", m)
    return auto(list(m.values()))


def _wythoff5(c):
    return lambda: auto(perm5(c))


def _build_dual_runcinated_5cell() -> dict:
    # the polar of the runcinated 5-cell: one corner per cell, at the cell
    # plane's normal over its distance. The 5-cell family's 30 facet
    # normals are the 5-tuples 1 on a subset of the corners, less the mean,
    # carried into 4D through simplex5
    S = np.asarray(simplex5(), dtype=np.float64)
    V = np.asarray(perm5((0, 1, 1, 1, 2)), dtype=np.float64)
    out = []
    for mask in range(1, 31):
        n = np.array([1.0 if mask >> k & 1 else 0.0 for k in range(5)])
        n -= n.mean()
        m = np.linalg.lstsq(S, n, rcond=None)[0]
        out.append(list(m / (V @ m).max()))
    return auto(out)


def _build_rectified_600cell() -> dict:
    # the midpoints of the 600-cell's 720 edges
    g = _build_600cell()
    V = g["V"]
    return auto([[(V[a][k] + V[b][k]) / 2 for k in range(4)] for a, b in g["E"]])


def _star(V, cls: int, face_len: int = 0) -> dict:
    """A star polychoron on vertex set V: its edges are the pairs at the
    cls-th shortest distance. Its faces cross through the middle, so the
    support test cannot find them: with face_len 3 or 5 they are the planar
    cycles of that length in the edge graph (triangles, convex pentagons);
    with 0 there are none drawn — a {5/2} pentagram face needs its edges'
    crossings as points, which this builder does not add (the snub
    icosidodecadodecahedron's does, `_star_crossings`)."""
    V = [list(v) for v in V]
    iu, ju, d = _pair_d2(V)
    target = sorted(_distance_classes(d, 1e-4))[cls]
    E = _pairs(iu, ju, np.abs(d - target) <= target * 1e-4)
    g = {"V": V, "E": E}
    if face_len:
        h = {"V": np.asarray(V, dtype=np.float64), "E": np.asarray(E, dtype=np.int32),
             "n": len(V)}
        g["F"] = [c for c in _planar_cycles(h) if len(c) == face_len]
    else:
        g["F"] = []
    return g


def _antiprism(n: int) -> list[list[float]]:
    """A uniform n-antiprism with unit edges: two n-gons, half a step apart."""
    r = 1 / (2 * math.sin(math.pi / n))
    h = math.sqrt(1 - (2 * r * math.sin(math.pi / (2 * n))) ** 2)
    return [[r * math.cos(math.pi * k / n), r * math.sin(math.pi * k / n),
             h / 2 if k % 2 else -h / 2] for k in range(2 * n)]


# ------------------------------------------ 3D shapes from trig equations
#
# Recognizable 3D shapes built from polar curves r(θ), parametric curves
# (x(t), y(t)), spherical functions r(θ, φ), and (u, v) surface patches.
# They are 3D (Form.dims == 3): every point sits at w = 0, and the W
# planes leave them alone (drawn_angles) — nothing turns them through a
# fourth dimension they do not have.
#
# Curved surfaces have no planar edge cycles for the polytope face
# extraction to find, so these builders return an extra "F" key — explicit
# face cycles — which faces() honours ahead of extraction, and
# face_triangles() ear-clips when a cap polygon is nonconvex.


def _mesh3(grid, wrap_u: bool, wrap_v: bool) -> tuple[dict, list[list[int]]]:
    """Index an (nu, nv) grid of (x, y, z) points into V/E/F, placed at
    w = 0, merging coincident points (kkey) so poles, seams, and r = 0
    pinches become shared vertices. Quads that collapse below 3 distinct
    vertices are dropped, as is any cycle that revisits a vertex
    non-consecutively (face UVs need each cycle to be a simple polygon).
    Returns the geometry dict and the deduplicated index grid."""
    nu, nv = len(grid), len(grid[0])
    vid: dict = {}
    V: list[list[float]] = []
    idx: list[list[int]] = []
    for row in grid:
        r = []
        for p in row:
            k = kkey(p)
            if k not in vid:
                vid[k] = len(V)
                V.append([p[0], p[1], p[2], 0.0])
            r.append(vid[k])
        idx.append(r)

    seen: set = set()
    E: list[list[int]] = []

    def edge(a: int, b: int) -> None:
        if a != b and (a, b) not in seen:
            seen.add((a, b))
            seen.add((b, a))
            E.append([a, b])

    for i in range(nu if wrap_u else nu - 1):
        for j in range(nv):
            edge(idx[i][j], idx[(i + 1) % nu][j])
    for i in range(nu):
        for j in range(nv if wrap_v else nv - 1):
            edge(idx[i][j], idx[i][(j + 1) % nv])

    F: list[list[int]] = []
    for i in range(nu if wrap_u else nu - 1):
        for j in range(nv if wrap_v else nv - 1):
            quad = [
                idx[i][j],
                idx[(i + 1) % nu][j],
                idx[(i + 1) % nu][(j + 1) % nv],
                idx[i][(j + 1) % nv],
            ]
            cyc = [v for k, v in enumerate(quad) if v != quad[k - 1]]
            if len(cyc) >= 3 and len(set(cyc)) == len(cyc):
                F.append(cyc)
    return {"V": V, "E": E, "F": F}, idx


def param_surface(
    fn, nu: int, nv: int,
    u1: float = 2 * math.pi, v1: float = 2 * math.pi,
    wrap_u: bool = True, wrap_v: bool = True,
) -> dict:
    """Sample fn(u, v) -> (x, y, z) on an nu×nv grid. A wrapped axis is
    sampled half-open (the seam closes by index); an unwrapped axis
    includes its endpoint — coincident endpoints merge by kkey, which is
    how the Möbius half-twist seam finds its flipped partner column."""
    du = u1 / (nu if wrap_u else nu - 1)
    dv = v1 / (nv if wrap_v else nv - 1)
    grid = [[fn(i * du, j * dv) for j in range(nv)] for i in range(nu)]
    return _mesh3(grid, wrap_u, wrap_v)[0]


def spherical_surface(r_fn, n_theta: int = 32, n_phi: int = 17) -> dict:
    """Surface r(θ, φ) in spherical coordinates: azimuth θ ∈ [0, 2π),
    polar φ ∈ [0, π] measured from the +y pole (y is up on screen)."""

    def fn(th: float, ph: float):
        r = r_fn(th, ph)
        return (
            r * math.sin(ph) * math.cos(th),
            r * math.cos(ph),
            r * math.sin(ph) * math.sin(th),
        )

    return param_surface(fn, n_theta, n_phi, v1=math.pi, wrap_u=True, wrap_v=False)


def ring_prism(pts, depth: float, caps: bool = True) -> dict:
    """Extrude a closed 2D outline into a slab of the given thickness.
    Sides are quads; each cap, when the deduplicated outline is a simple
    polygon, is one big face (self-intersecting outlines like the rose
    just skip caps)."""
    h = depth / 2
    g, idx = _mesh3([[(x, y, h), (x, y, -h)] for x, y in pts], wrap_u=True, wrap_v=False)
    if caps:
        for col in (0, 1):
            ring = [r[col] for r in idx]
            cyc = [v for k, v in enumerate(ring) if v != ring[k - 1]]
            if len(cyc) >= 3 and len(set(cyc)) == len(cyc):
                g["F"].append(cyc if col == 0 else cyc[::-1])
    return g


def curve_prism(xy_fn, n: int = 64, depth: float = 0.35,
                t1: float = 2 * math.pi, caps: bool = True) -> dict:
    """Extrude the closed parametric plane curve (x(t), y(t)), t ∈ [0, t1)."""
    return ring_prism([xy_fn(t1 * k / n) for k in range(n)], depth, caps)


def polar_prism(r_fn, n: int = 96, depth: float = 0.3, caps: bool = True) -> dict:
    """Extrude the closed polar curve r(θ), θ ∈ [0, 2π). Negative r
    reflects through the origin, as polar plotting conventions do."""
    return curve_prism(
        lambda t: (r_fn(t) * math.cos(t), r_fn(t) * math.sin(t)), n, depth, caps=caps
    )


def _parallel_frames(C) -> tuple[list, list, float]:
    """Parallel-transport frames along the closed polyline C: the unit
    tangent T and a normal N carried round the loop, and the holonomy —
    the angle by which the carried normal misses itself on return. A
    winding measured against N must take off `holonomy · i / len(C)` to
    close."""
    n = len(C)
    T = []
    for i in range(n):
        t = C[(i + 1) % n] - C[i - 1]
        T.append(t / np.linalg.norm(t))
    a0 = np.array([0.0, 0.0, 1.0]) if abs(T[0][2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    N = [a0 - (a0 @ T[0]) * T[0]]
    N[0] /= np.linalg.norm(N[0])
    for i in range(1, n):
        v = N[i - 1] - (N[i - 1] @ T[i]) * T[i]
        N.append(v / np.linalg.norm(v))
    v = N[-1] - (N[-1] @ T[0]) * T[0]
    v /= np.linalg.norm(v)
    holonomy = math.atan2(float(v @ np.cross(T[0], N[0])), float(v @ N[0]))
    return T, N, holonomy


def _samples(curve_fn, n: int) -> list:
    """n points of the closed curve f(t), t ∈ [0, 2π)."""
    return [np.asarray(curve_fn(2 * math.pi * i / n), dtype=np.float64) for i in range(n)]


def tube_points(C, m: int = 8, radius: float = 0.32) -> dict:
    """Circular tube of m sides round the closed polyline C, on
    parallel-transport frames; the loop's accumulated holonomy is unwound
    linearly along it so the seam ring meets itself without shear."""
    n = len(C)
    T, N, holonomy = _parallel_frames(C)
    grid = []
    for i in range(n):
        B = np.cross(T[i], N[i])
        off = -holonomy * i / n
        row = []
        for j in range(m):
            aj = 2 * math.pi * j / m + off
            p = C[i] + radius * (math.cos(aj) * N[i] + math.sin(aj) * B)
            row.append((float(p[0]), float(p[1]), float(p[2])))
        grid.append(row)
    return _mesh3(grid, wrap_u=True, wrap_v=True)[0]


def tube(curve_fn, n: int = 72, m: int = 8, radius: float = 0.32) -> dict:
    """Circular tube around a closed 3D curve, sampled n times."""
    return tube_points(_samples(curve_fn, n), m, radius)


def _heart_xy(t: float) -> tuple[float, float]:
    """The classic parametric heart curve."""
    return (
        16 * math.sin(t) ** 3,
        13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t),
    )


def _build_heart() -> dict:
    return curve_prism(_heart_xy, n=64, depth=8.0)


def _build_star() -> dict:
    # {5/2} pentagram outline: 10 polar vertices alternating outer radius 1
    # and the pentagram's inner-vertex radius cos(2π/5)/cos(π/5) ≈ 0.382
    ri = math.cos(2 * math.pi / 5) / math.cos(math.pi / 5)
    pts = []
    for k in range(10):
        th = math.pi / 2 + k * math.pi / 5
        r = 1.0 if k % 2 == 0 else ri
        pts.append((r * math.cos(th), r * math.sin(th)))
    return ring_prism(pts, depth=0.35)


def _build_rose() -> dict:
    # the petals meet at the origin, where the walls pinch to one point
    return polar_prism(lambda th: math.cos(2 * th), n=96, depth=0.16, caps=False)


def _build_torus3() -> dict:
    R, r = 1.0, 0.45

    def fn(u: float, v: float):
        return (
            (R + r * math.cos(v)) * math.cos(u),
            r * math.sin(v),
            (R + r * math.cos(v)) * math.sin(u),
        )

    return param_surface(fn, 32, 16)


def _build_trefoil() -> dict:
    def c(t: float):
        return (
            (2 + math.cos(3 * t)) * math.cos(2 * t),
            (2 + math.cos(3 * t)) * math.sin(2 * t),
            1.5 * math.sin(3 * t),
        )

    return tube(c, n=72, m=8, radius=0.55)


def _build_starfruit() -> dict:
    return spherical_surface(
        lambda th, ph: 1.0 + 0.5 * math.cos(5 * th) * math.sin(ph) ** 5, 40, 15)


def _build_mobius() -> dict:
    def fn(u: float, v: float):
        h = v - 0.5
        rr = 1 + 0.55 * h * math.cos(u / 2)
        return (rr * math.cos(u), 0.55 * h * math.sin(u / 2), rr * math.sin(u))

    # the seam u = 2π lands on u = 0 flipped in v, and welds
    return param_surface(fn, 65, 5, v1=1.0, wrap_u=False, wrap_v=False)


def _klein_xyz(u: float, v: float) -> tuple[float, float, float]:
    """The classic 'bottle' immersion of the Klein bottle in 3D, u ∈ [0, π]:
    the body swells up from the base (fattest at u = π/4), the neck curls
    over and comes back down through the body's side (thinnest at 3π/4)
    to meet the base again. Where the neck passes through, the surface
    crosses itself — unavoidable in 3D."""
    cu, su, cv, sv = math.cos(u), math.sin(u), math.cos(v), math.sin(v)
    x = -(2 / 15) * cu * (3 * cv - 30 * su + 90 * cu**4 * su - 60 * cu**6 * su
                          + 5 * cu * cv * su)
    y = -(1 / 15) * su * (3 * cv - 3 * cu**2 * cv - 48 * cu**4 * cv + 48 * cu**6 * cv
                          - 60 * su + 5 * cu * cv * su - 5 * cu**3 * cv * su
                          - 80 * cu**5 * cv * su + 80 * cu**7 * cv * su)
    z = (2 / 15) * (3 + 5 * cu * su) * sv
    return x, y, z


def _build_klein() -> dict:
    # The seam: u = π meets u = 0 with v flipped to π − v (nv even puts the
    # flip on the grid), so it welds by kkey like the Möbius strip's —
    # 37 × 16 samples, 36 × 16 vertices. Centred on its bounding box. It
    # crosses itself where the neck passes through the body, as every
    # Klein bottle in 3D must.
    nu, nv = 37, 16
    pts = [_klein_xyz(math.pi * i / (nu - 1), 2 * math.pi * j / nv)
           for i in range(nu) for j in range(nv)]
    cx = (max(p[0] for p in pts) + min(p[0] for p in pts)) / 2
    cy = (max(p[1] for p in pts) + min(p[1] for p in pts)) / 2

    def fn(u: float, v: float):
        x, y, z = _klein_xyz(u, v)
        return (x - cx, y - cy, z)

    return param_surface(fn, nu, nv, u1=math.pi, wrap_u=False, wrap_v=True)


# ----------------------------------------- the catalog: closed 3D solids
#
# The closed solids of 3D — the five
# Platonic solids, Archimedean and Catalan solids, two Kepler–Poinsot
# stars, the classic compounds, spiked stars — and a few mathematical toys
# (the Hopf fibration, an armillary sphere, a geodesic sphere, the
# Sierpinski tetrahedron). Every one but the Hopf fibration is 3D: w = 0,
# untouched by the W planes. A solid's faces come from
# the polytope extraction (its faces are planar, convex polygons); a star
# or a compound, whose faces cross, brings its own "F".

# dodeca3's five-fold axes (its face normals): the corners of its dual
# icosahedron, which is not icosa3 — that one is turned a quarter turn
DODECA_AXES = cyc3(0, PHI, 1)


def perm3(base, mode: str = "all") -> list[list[float]]:
    """Every permutation of a 3-tuple ("all"), only the even ones
    ("even" — the cyclic shifts), with every sign change; deduplicated."""
    ps = [(0, 1, 2), (1, 2, 0), (2, 0, 1)]
    if mode == "all":
        ps += [(0, 2, 1), (2, 1, 0), (1, 0, 2)]
    m: dict = {}
    for p in ps:
        for s in range(8):
            v = [-base[p[k]] if s >> k & 1 else base[p[k]] for k in range(3)]
            m[kkey(v)] = [x + 0.0 for x in v]
    return list(m.values())


def _w0(V3) -> list[list[float]]:
    return [[float(v[0]), float(v[1]), float(v[2]), 0.0] for v in V3]


def solid(V3) -> dict:
    """A convex solid from its vertices: edges by the shortest distance
    (every Platonic and Archimedean solid has one edge length), faces by
    extraction when it is drawn."""
    return auto(_w0(V3))


def _boundary_faces(g: dict) -> list[list[int]]:
    """faces() for a geometry dict that is not in SHAPES (a core to stellate,
    a compound's part): planar cycles that pass the support test."""
    h = {"V": np.asarray(g["V"], dtype=np.float64),
         "E": np.asarray(g["E"], dtype=np.int32), "n": len(g["V"])}
    cyc = _planar_cycles(h)
    return [c for c, ok in zip(cyc, _boundary_mask(h["V"], cyc)) if ok]


def _merge(parts) -> dict:
    """One geometry from several, coincident vertices welded (kkey): each
    part keeps its own edges and faces ("F", extracted when it has none),
    re-indexed onto the merged vertices."""
    vid: dict = {}
    V: list[list[float]] = []
    E: list[list[int]] = []
    F: list[list[int]] = []
    seen: set = set()
    for g in parts:
        F_g = g["F"] if "F" in g else _boundary_faces(g)
        ix = []
        for v in g["V"]:
            k = kkey(v)
            if k not in vid:
                vid[k] = len(V)
                V.append([float(x) for x in v])
            ix.append(vid[k])
        for a, b in g["E"]:
            e = frozenset((ix[a], ix[b]))
            if len(e) == 2 and e not in seen:
                seen.add(e)
                E.append([ix[a], ix[b]])
        F.extend([ix[v] for v in c] for c in F_g)
    return {"V": V, "E": E, "F": F}


def _rot3(axis, ang: float) -> np.ndarray:
    a = np.asarray(axis, dtype=np.float64)
    a = a / np.linalg.norm(a)
    K = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
    return np.eye(3) + math.sin(ang) * K + (1 - math.cos(ang)) * (K @ K)


def _turned(g: dict, R: np.ndarray) -> dict:
    V = [list(R @ np.asarray(v[:3], dtype=np.float64)) + [0.0] for v in g["V"]]
    return {**g, "V": V}


def _scaled(g: dict, s: float) -> dict:
    return {**g, "V": [[x * s for x in v] for v in g["V"]]}


# the five Platonic solids, at the coordinates their duals and compounds share
def _tetra3(parity: int = 0) -> list[list[float]]:
    return [[(-1) ** (s & 1), (-1) ** (s >> 1 & 1), (-1) ** (s >> 2 & 1)]
            for s in range(8) if s.bit_count() % 2 == parity]


def _build_tetra() -> dict:
    return solid(_tetra3())


def _build_cube() -> dict:
    return solid(perm3([1, 1, 1]))


def _build_octa() -> dict:
    return solid(perm3([1, 0, 0]))


def _build_dodeca() -> dict:
    return solid(dodeca3())


def _build_icosa() -> dict:
    return solid(icosa3())


# Archimedean and Catalan solids (coordinates: the standard Cartesian forms)
def _build_cuboct() -> dict:
    return solid(perm3([1, 1, 0]))


def _build_trunc_oct() -> dict:
    return solid(perm3([0, 1, 2]))


def _build_rhombicuboct() -> dict:
    return solid(perm3([1, 1, 1 + math.sqrt(2)]))


def _build_icosidodeca() -> dict:
    return solid(perm3([0, 0, PHI], "even") + perm3([0.5, PHI / 2, PH2 / 2], "even"))


def _build_trunc_icosa() -> dict:
    return solid(perm3([0, 1, 3 * PHI], "even") + perm3([1, 2 + PHI, 2 * PHI], "even")
                 + perm3([PHI, 2, PHI ** 3], "even"))


def _build_snub_cube() -> dict:
    # even permutations with an even number of minus signs, odd ones with
    # an odd number: one hand of the chiral snub (t the tribonacci constant)
    t = (1 + (19 + 3 * math.sqrt(33)) ** (1 / 3) + (19 - 3 * math.sqrt(33)) ** (1 / 3)) / 3
    base = [1, 1 / t, t]
    V = []
    for p, even in [((0, 1, 2), 1), ((1, 2, 0), 1), ((2, 0, 1), 1),
                    ((0, 2, 1), 0), ((2, 1, 0), 0), ((1, 0, 2), 0)]:
        for s in range(8):
            if s.bit_count() % 2 == (0 if even else 1):
                V.append([-base[p[k]] if s >> k & 1 else base[p[k]] for k in range(3)])
    return solid(V)


def _build_rhombic_dodeca() -> dict:
    # the cube's corners and the octahedron's, edges only between the two
    return solid(perm3([1, 1, 1]) + perm3([2, 0, 0]))


def _build_rhombic_triaconta() -> dict:
    # the hull of the dodecahedron–icosahedron compound: each crossing pair
    # of edges spans one golden rhombus, so the edges run only between the
    # dodecahedron's 20 corners and the icosahedron's 12
    return solid(dodeca3() + [v[:3] for v in _dual_icosa()["V"]])


# the Kepler–Poinsot stars, drawn as what is seen: every face is a {5/2}
# pentagram, and what shows of it is its five tips (the inner pentagon is
# buried inside the star). A tip at outer corner P_k ends at two corners of
# the inner pentagon, c − (P_j − c)/φ² for j = k + 2 and k + 3.
def _pentagram_tips(V3: list, rings: list[list[int]]) -> dict:
    vid: dict = {}
    V: list[list[float]] = []

    def at(p) -> int:
        k = kkey(p)
        if k not in vid:
            vid[k] = len(V)
            V.append([float(x) for x in p])
        return vid[k]

    F: list[list[int]] = []
    for ring in rings:
        P = np.asarray([V3[r] for r in ring], dtype=np.float64)
        c = P.mean(axis=0)
        inner = [c - (P[j] - c) / PH2 for j in range(5)]
        for k in range(5):
            F.append([at(P[k]), at(inner[(k + 3) % 5]), at(inner[(k + 2) % 5])])
    seen: set = set()
    E: list[list[int]] = []
    for f in F:
        for a, b in ((f[0], f[1]), (f[1], f[2]), (f[2], f[0])):
            if frozenset((a, b)) not in seen:
                seen.add(frozenset((a, b)))
                E.append([a, b])
    return {"V": _w0(V), "E": E, "F": F}


def _rings_at(V3: list, axes: list) -> list[list[int]]:
    """For each of the 12 five-fold axes, the five corners of V3 one level
    in from the top along it — the second distinct height — in order round
    the axis."""
    V = np.asarray(V3, dtype=np.float64)
    V = V / np.linalg.norm(V, axis=1).max()
    rings = []
    for a in axes:
        n = np.asarray(a, dtype=np.float64)
        n /= np.linalg.norm(n)
        h = V @ n
        level = sorted({round(float(x), 6) for x in h}, reverse=True)[1]
        idx = [i for i in range(len(V)) if abs(h[i] - level) < 1e-5]
        assert len(idx) == 5, (a, level, len(idx))
        u = V[idx[0]] - (V[idx[0]] @ n) * n
        u /= np.linalg.norm(u)
        w = np.cross(n, u)
        idx.sort(key=lambda i: math.atan2(V[i] @ w, V[i] @ u))
        rings.append(idx)
    return rings


def _build_small_stellated() -> dict:
    # {5/2, 5}: the icosahedron's corners; a face is the pentagram on the
    # five neighbours of a corner. Twelve pentagonal spikes on a buried
    # dodecahedron
    V3 = icosa3()
    return _pentagram_tips(V3, _rings_at(V3, V3))


def _build_great_stellated() -> dict:
    # {5/2, 3}: the dodecahedron's corners; a face is the pentagram on the
    # five corners one level in from a face. Twenty triangular spikes on a
    # buried icosahedron
    V3 = dodeca3()
    return _pentagram_tips(V3, _rings_at(V3, DODECA_AXES))


# the plastic number: the real root of ρ³ = ρ + 1 (Cardano), ≈ 1.3247
PLASTIC = ((9 + math.sqrt(69)) / 18) ** (1 / 3) + ((9 - math.sqrt(69)) / 18) ** (1 / 3)


def _tetra_turns(p) -> list[list[float]]:
    """The twelve turns of p by the tetrahedron's rotations: its cyclic
    shifts, each with no sign changed or two."""
    out = []
    for c in range(3):
        q = [float(p[(k + c) % 3]) for k in range(3)]
        out.append(q)
        out.extend([x if k == keep else -x for k, x in enumerate(q)] for keep in range(3))
    return out


def _star_crossings(T: np.ndarray) -> np.ndarray:
    """Where a {5/2} pentagram's edges cross: with its five tips T in order
    round its centre c, the crossing between T_k and T_{k+1} is
    c − (T_{k+3} − c)/φ². Tips and crossings in turn are its outline, a
    simple decagon, so a fill covers the star once, inner pentagon and all."""
    c = T.mean(axis=0)
    return np.asarray([c - (T[(k + 3) % 5] - c) / PH2 for k in range(5)])


def _build_snub_icosidodecadodeca() -> dict:
    # U46, | 5/3 3 5: 80 triangles, 12 pentagons and 12 pentagrams, six at
    # each of its 60 corners (3.3.3.5.3.5/3). The corners are one corner's
    # 60 turns by the icosahedral group (dodeca3's: five-fold axes
    # DODECA_AXES, the twelve turns of the tetrahedron and fifths of a turn
    # about one axis), and at edge 2 that corner is
    # (√(2 − ρ), √(ρ + φρ²), √(ρ − ρ²/φ)), ρ the plastic number: its
    # circumradius is ½√(ρ⁴ + 2) edges. Its edges are the pairs at 2 (not
    # the shortest distance: a star's faces cross), a triangle is three
    # corners joined pairwise, and along each five-fold axis a ring of five
    # is a pentagon or, joined every other corner, a pentagram. A pentagram
    # is drawn filled, so its outline takes the five points where its edges
    # cross: they are face points, not corners ("corners": 60)
    rho = PLASTIC
    p = np.array([math.sqrt(2 - rho), math.sqrt(rho + PHI * rho * rho),
                  math.sqrt(rho - rho * rho / PHI)])
    V3 = np.asarray([v for k in range(5)
                     for v in _tetra_turns(_rot3(DODECA_AXES[0], 2 * math.pi * k / 5) @ p)])
    iu, ju, d = _pair_d2(V3)
    E = _pairs(iu, ju, np.abs(d - 4.0) < 1e-9)
    edge = {frozenset(e) for e in E}
    nbrs: list[set] = [set() for _ in V3]
    for a, b in E:
        nbrs[a].add(b)
        nbrs[b].add(a)
    F: list[list[int]] = [[a, b, c] for a, b in E for c in sorted(nbrs[a] & nbrs[b]) if c > b]
    stars = []
    for axis in DODECA_AXES:
        n = np.asarray(axis, dtype=np.float64) / np.linalg.norm(axis)
        u = np.cross(n, [0.0, 0.0, 1.0])
        w = np.cross(n, u)
        h = V3 @ n
        up = np.argsort(h, kind="stable")
        for level in np.split(up, np.flatnonzero(np.diff(h[up]) > 1e-6) + 1):
            if len(level) != 5 or h[level[0]] < 0:
                continue                # a ring below is the opposite axis's
            ring = sorted(level.tolist(), key=lambda i: math.atan2(V3[i] @ w, V3[i] @ u))
            if all(frozenset((ring[k], ring[(k + 1) % 5])) in edge for k in range(5)):
                F.append(ring)
            elif all(frozenset((ring[k], ring[(k + 2) % 5])) in edge for k in range(5)):
                stars.append(ring)
    V = V3.tolist()
    for ring in stars:
        cyc = []
        for k, q in enumerate(_star_crossings(V3[ring])):
            cyc += [ring[k], len(V)]
            V.append(q.tolist())
        F.append(cyc)
    return {"V": _w0(V), "E": E, "F": F, "corners": len(V3)}


# compounds: several solids sharing one centre, crossing each other
def _five(part: dict) -> dict:
    """Five copies of a part turned by fifths of a turn about a five-fold
    axis: the cube's and the tetrahedron's places inside a dodecahedron."""
    return _merge([_turned(part, _rot3(DODECA_AXES[0], 2 * math.pi * k / 5)) for k in range(5)])


def _build_stella() -> dict:
    return _merge([solid(_tetra3(0)), solid(_tetra3(1))])


def _build_five_tetra() -> dict:
    return _five(solid(_tetra3()))


def _build_five_cubes() -> dict:
    return _five(solid(perm3([1, 1, 1])))


def _build_cube_octa() -> dict:
    # dual compound: the octahedron's edges cross the cube's at their midpoints
    return _merge([solid(perm3([1, 1, 1])), solid(perm3([2, 0, 0]))])


def _dual_icosa() -> dict:
    # the icosahedron dual to dodeca3, scaled so each of its edges crosses
    # a dodecahedron edge at both their midpoints
    d, i = solid(dodeca3()), solid(DODECA_AXES)
    mid = lambda g: float(np.linalg.norm(np.add(g["V"][g["E"][0][0]], g["V"][g["E"][0][1]]) / 2))
    return _scaled(i, mid(d) / mid(i))


def _build_dodeca_icosa() -> dict:
    return _merge([solid(dodeca3()), _dual_icosa()])


# spiked stars: a pyramid on every face of a core, the core buried
def _spiked(core: dict, height: float) -> dict:
    """A pyramid on every face of a convex core, its apex `height` edge
    lengths out along the face's normal. What shows is the spikes' sides."""
    V = np.asarray(core["V"], dtype=np.float64)
    edge = float(np.linalg.norm(V[core["E"][0][0]] - V[core["E"][0][1]]))
    parts = []
    for cyc in _boundary_faces(core):
        P = V[np.asarray(cyc)][:, :3]
        c = P.mean(axis=0)
        n = np.cross(P[1] - P[0], P[2] - P[0])
        n /= np.linalg.norm(n)
        if n @ c < 0:
            n = -n
        apex = c + n * height * edge
        k = len(cyc)
        Vp = _w0(list(P) + [apex])
        parts.append({"V": Vp,
                      "E": [[a, (a + 1) % k] for a in range(k)] + [[a, k] for a in range(k)],
                      "F": [[a, (a + 1) % k, k] for a in range(k)]})
    return _merge(parts)


def _build_moravian() -> dict:
    # the Moravian (Herrnhut) star: 26 points on a rhombicuboctahedron
    return _spiked(_build_rhombicuboct(), 1.6)


def _build_starburst() -> dict:
    return _spiked(_build_icosa(), 2.2)


# mathematical toys
def _circle(n: int, f) -> dict:
    """A closed curve of n segments, f(t) for t ∈ [0, 2π): lines only."""
    return {"V": [list(f(2 * math.pi * k / n)) for k in range(n)],
            "E": [[k, (k + 1) % n] for k in range(n)], "F": [], "curve": True}


def _build_hopf() -> dict:
    # The Hopf fibration: the 3-sphere filled with great circles, any two
    # of them linked once. The fibre over a point of the 2-sphere at
    # latitude 2η, longitude α is (cos η·e^it, sin η·e^i(t+α)); three
    # latitudes of eight fibres each, every ring a nest of Villarceau
    # circles on a torus
    parts = []
    for r, eta in enumerate((0.22 * math.pi, 0.32 * math.pi, 0.42 * math.pi)):
        for k in range(8):
            al = 2 * math.pi * (k + 0.5 * r) / 8
            parts.append(_circle(36, lambda t, e=eta, a=al: (
                math.cos(e) * math.cos(t), math.cos(e) * math.sin(t),
                math.sin(e) * math.cos(t + a), math.sin(e) * math.sin(t + a))))
    return {**_merge(parts), "curve": True}


def _build_armillary() -> dict:
    # the celestial sphere's rings: the equator, the tropics and the polar
    # circles (±23.44°, ±66.56°), the ecliptic and two colures. y is the pole
    tilt = math.radians(23.44)
    rings = []
    for lat in (0.0, tilt, -tilt, math.pi / 2 - tilt, tilt - math.pi / 2):
        rings.append(_circle(48, lambda t, b=lat: (
            math.cos(b) * math.cos(t), math.sin(b), math.cos(b) * math.sin(t))))
    rings.append(_circle(48, lambda t: (
        math.cos(t), math.sin(t) * math.sin(tilt), math.sin(t) * math.cos(tilt))))
    for lon in (0.0, math.pi / 2):
        rings.append(_circle(48, lambda t, l=lon: (
            math.cos(t) * math.cos(l), math.sin(t), math.cos(t) * math.sin(l))))
    return {**_merge([{**r, "V": _w0(r["V"])} for r in rings]), "curve": True}


def _build_geodesic() -> dict:
    # the icosahedron, each face cut into nine (frequency 3), pushed out
    # onto the sphere: Fuller's dome, closed
    ico = solid(icosa3())
    V = np.asarray(ico["V"], dtype=np.float64)[:, :3]
    f = 3
    tris = []
    for a, b, c in _boundary_faces(ico):
        P = lambda i, j, a=a, b=b, c=c: (V[a] * (f - i - j) + V[b] * i + V[c] * j) / f
        for i in range(f):
            for j in range(f - i):
                tris.append([P(i, j), P(i + 1, j), P(i, j + 1)])
                if i + j < f - 1:
                    tris.append([P(i + 1, j), P(i + 1, j + 1), P(i, j + 1)])
    parts = []
    for t in tris:
        t = [p / np.linalg.norm(p) for p in t]
        parts.append({"V": _w0(t), "E": [[0, 1], [1, 2], [2, 0]], "F": [[0, 1, 2]]})
    return _merge(parts)


def _build_sierpinski() -> dict:
    # the Sierpinski tetrahedron, three levels deep: 64 tetrahedra
    def split(T, depth):
        if depth == 0:
            return [T]
        out = []
        for k in range(4):
            out += split([(T[k] + T[j]) / 2 for j in range(4)], depth - 1)
        return out

    T0 = [np.asarray(v, dtype=np.float64) for v in _tetra3()]
    six = [[a, b] for a in range(4) for b in range(a + 1, 4)]
    return _merge([{"V": _w0(T), "E": six, "F": [[1, 2, 3], [0, 3, 2], [0, 1, 3], [0, 2, 1]]}
                   for T in split(T0, 3)])


def _build_fractal(name: str, depth: int) -> dict:
    # a fractal's first levels (fractal.py, which imports this module)
    from . import fractal
    return fractal.build(name, depth)


def _build_lissajous() -> dict:
    # a Lissajous knot: cos(3t + 0.7), cos(2t + 0.2), cos 7t — three
    # coprime frequencies close into a knot
    g = _circle(240, lambda t: (math.cos(3 * t + 0.7), math.cos(2 * t + 0.2), math.cos(7 * t)))
    g["V"] = _w0(g["V"])
    return g


def _build_loxodrome() -> dict:
    # two rhumb lines, pole to pole and back, half a turn apart: each
    # crosses every meridian at the same angle, so it winds ever tighter
    # into the poles
    k, n = 0.35, 120
    pts = [(0.0, -1.0, 0.0)]
    for half in (0, 1):
        for j in range(1, n):
            s = -1 + 2 * j / n if half == 0 else 1 - 2 * j / n
            lat = math.asin(s)
            lon = math.log(math.tan(math.pi / 4 + lat / 2)) / k + math.pi * half
            pts.append((math.cos(lat) * math.cos(lon), s, math.cos(lat) * math.sin(lon)))
        if half == 0:
            pts.append((0.0, 1.0, 0.0))
    m = len(pts)
    return {"V": _w0(pts), "E": [[i, (i + 1) % m] for i in range(m)], "F": [], "curve": True}


# ---------------------------------------------------------- knots and links
#
# A knot is a closed curve, drawn as a tube round it; a link is several
# curves at once. Each tube is as thick as its knot allows (_thickness):
# the strands of a tight knot come close, and a tube fatter than half
# that would pass through itself.

def _thickness(parts) -> float:
    """The least distance between two points of `parts` (lists of samples)
    that are not neighbours along the same curve — a tenth of a curve's
    samples either side are skipped, since those are close by following
    it, not by its strands meeting."""
    best = math.inf
    for a, A in enumerate(parts):
        P = np.asarray(A, dtype=np.float64)
        n = len(P)
        gap = max(2, n // 10)
        D = np.linalg.norm(P[:, None, :] - P[None, :, :], axis=2)
        k = np.abs(np.arange(n)[:, None] - np.arange(n)[None, :])
        near = np.minimum(k, n - k) < gap
        D[near] = math.inf
        best = min(best, float(D.min()))
        for B in parts[a + 1:]:
            Q = np.asarray(B, dtype=np.float64)
            best = min(best, float(np.linalg.norm(P[:, None, :] - Q[None, :, :], axis=2).min()))
    return best


def knot(parts, m: int = 8, fill: float = 0.62) -> dict:
    """One tube per curve of `parts`, every tube at the same radius:
    `fill` of the half-distance the curves leave each other."""
    r = fill * _thickness(parts) / 2
    return _merge([tube_points(C, m, r) for C in parts])


def _torus_curve(p: int, q: int, phase: float = 0.0, height: float = 1.5):
    """The (p, q) curve on a torus of radii 2 and 1: p turns round the axis
    to q round the tube, the tube's circle stretched to `height` along it.
    Coprime p and q close into the (p, q) torus knot; a common factor g
    closes into a g-component link of (p/g, q/g) curves, one per `phase`."""
    def c(t: float):
        a = q * t + phase
        r = 2 + math.cos(a)
        return (r * math.cos(p * t), r * math.sin(p * t), height * math.sin(a))

    return c


def _build_cinquefoil() -> dict:
    # 5₁, the (2,5) torus knot: five lobes, two turns
    return knot([_samples(_torus_curve(2, 5), 120)])


def _build_septafoil() -> dict:
    # 7₁, the (2,7) torus knot
    return knot([_samples(_torus_curve(2, 7), 168)])


def _build_torus_34() -> dict:
    # 8₁₉, the (3,4) torus knot — the first knot that is both a torus knot
    # and a Lorenz knot, and the tightest of these for its crossing number
    return knot([_samples(_torus_curve(3, 4), 120)])


def _build_torus_35() -> dict:
    # 10₁₂₄, the (3,5) torus knot
    return knot([_samples(_torus_curve(3, 5), 150)])


def _build_figure_eight() -> dict:
    # 4₁: the simplest knot that is not a torus knot, and the simplest
    # hyperbolic one — its complement is two ideal tetrahedra
    def c(t: float):
        r = 2 + math.cos(2 * t)
        return (r * math.cos(3 * t), r * math.sin(3 * t), 1.5 * math.sin(4 * t))

    return knot([_samples(c, 120)])


def _build_solomon_link() -> dict:
    # 4₁², the (2,4) torus link: two (1,2) curves half a turn of the tube
    # apart, each one unknotted, the pair linked twice
    return knot([_samples(_torus_curve(1, 2, phase=k * math.pi), 64) for k in (0, 1)])


def _build_borromean() -> dict:
    # the Borromean rings: the boundaries of three golden rectangles in
    # perpendicular planes, here as ellipses. No two of the three are
    # linked, yet the three do not come apart — a Brunnian link
    def ring(k: int):
        def c(t: float):
            v = [0.0, math.cos(t), PHI * math.sin(t)]
            return tuple(v[(i - k) % 3] for i in range(3))

        return c

    return knot([_samples(ring(k), 64) for k in range(3)])


def _cable_points(curve_fn, n: int, p: int, q: int, offset: float) -> list:
    """The (p, q) cable of a closed curve: a curve on the surface of the
    tube round it, p turns along the companion to q turns round it. The
    winding is measured against the parallel-transport frame with the
    loop's holonomy unwound, the frame that closes, so the cable closes
    after p turns."""
    C = _samples(curve_fn, n)
    T, N, holonomy = _parallel_frames(C)
    pts = []
    for k in range(n * p):
        i = k % n
        B = np.cross(T[i], N[i])
        a = 2 * math.pi * q * k / (n * p) - holonomy * i / n
        pts.append(C[i] + offset * (math.cos(a) * N[i] + math.sin(a) * B))
    return pts


def _trefoil_curve():
    return _torus_curve(2, 3)


def _build_cable_trefoil() -> dict:
    # a satellite knot: the (2,7) cable of the trefoil — a curve on the
    # trefoil's own tube, twice round it to seven turns, which no sequence
    # of moves straightens into a torus knot
    return knot([_cable_points(_trefoil_curve(), 96, 2, 7, 0.5)], m=6)


# ------------------------------------------------------------ knots in 4D
#
# Room enough to untie them. A torus knot lies flat on the 3-sphere, where
# the two circles it winds round are the same size; and every knotted
# curve comes undone in 4D — what cannot is a knotted surface, so 4D's own
# knot is a 2-sphere, Artin's spin of a knotted arc.

def _clifford_curve(p: int, q: int):
    """The (p, q) curve on the Clifford torus: both circles at radius
    1/√2, so the curve is on the unit 3-sphere and the torus it winds is
    flat — no inside, no outside, no stretching."""
    s = 1 / math.sqrt(2)

    def c(t: float):
        return (s * math.cos(p * t), s * math.sin(p * t),
                s * math.cos(q * t), s * math.sin(q * t))

    return c


def _build_clifford_trefoil() -> dict:
    # the trefoil as a (2,3) curve on the Clifford torus: in 3D its shadow
    # crosses itself, in 4D it is a circle's worth of curve on a flat torus
    return {**_circle(240, _clifford_curve(2, 3)), "curve": True}


def _build_clifford_cinquefoil() -> dict:
    return {**_circle(240, _clifford_curve(2, 5)), "curve": True}


def _knotted_arc(n: int) -> list:
    """A knotted arc of the half-space h ≥ 0, as (x, z, h) with h last: the
    trefoil cut open at its lowest point, both cut ends dropped straight
    to the plane h = 0. Closing the arc under the plane gives the trefoil
    back, so the arc is knotted — an arc of a half-space is knotted when
    that closure is."""
    c = _trefoil_curve()
    cut = min(range(720), key=lambda k: c(2 * math.pi * k / 720)[1]) * 2 * math.pi / 720
    d = 2 * math.pi / n
    ts = [cut + d + d * k * (n - 2) / (n - 1) for k in range(n)]
    pts = [c(t) for t in ts]
    floor = min(pts[0][1], pts[-1][1]) - 0.4
    arc = [(p[0], p[2], p[1] - floor) for p in pts]
    return [(arc[0][0], arc[0][1], 0.0)] + arc + [(arc[-1][0], arc[-1][1], 0.0)]


def _build_spun_trefoil() -> dict:
    # Artin's spun trefoil: a knotted arc of a half-space, spun round the
    # plane that bounds it through the fourth dimension — a knotted
    # 2-sphere in 4D, drawn as eight of its turned copies and the circles
    # eight of its points sweep. The two ends, on the plane, stand still:
    # they are the sphere's poles
    arc = _knotted_arc(72)
    k = len(arc)
    parts = []
    for j in range(8):
        th = 2 * math.pi * j / 8
        V = [(x, h * math.cos(th), z, h * math.sin(th)) for x, z, h in arc]
        parts.append({"V": [list(v) for v in V],
                      "E": [[i, i + 1] for i in range(k - 1)], "F": []})
    for i in range(1, k - 1, (k - 2) // 8):
        x, z, h = arc[i]
        parts.append(_circle(20, lambda th, x=x, z=z, h=h: (
            x, h * math.cos(th), z, h * math.sin(th))))
    return {**_merge(parts), "curve": True}

# ----------------------------------------------------------- compound shapes
#
# A compound shape is several shapes in one frame, sharing its centre: a sphere
# round a hypercube round a star. Each layer is a shape of SHAPES (by
# name) at its own scale, drawn with its own weights and colour, turning
# at its own multiple of the view's angles (spin −1 counter-turns, 0 holds
# still); a layer keeps its shape's dimensions, so a 3D star turns in 3D
# inside a tesseract turning in 4D. The compound shape's geometry is
# its layers' in order (geom's "layers" says which rows are whose), and
# its faces are the layers' own faces — a support test over the whole
# compound would reject them.

@dataclass(frozen=True)
class Layer:
    shape: str                    # a SHAPES name
    scale: float = 1.0            # circumradius, against the scene's largest layer
    spin: float = 1.0             # multiple of the view's angles
    lines: float = 1.0            # line alpha; 0 hides them
    width: float = 1.0            # line width
    faces: float = 1.0            # face alpha; 0 draws no faces
    points: float = 1.0           # point alpha and size; 0 hides them
    tint: tuple = (1.0, 1.0, 1.0)  # the lines' colour (the points keep theirs × tint)


GOLD = (1.0, 0.80, 0.38)
ICE = (0.55, 0.78, 1.0)


def _build_compound(layers) -> dict:
    V: list = []
    E: list = []
    F: list = []
    parts = []
    for L in layers:
        j = shape_index(L.shape)
        g = geom(j)
        off, eoff, foff = len(V), len(E), len(F)
        V.extend((g["V"] * L.scale).tolist())
        E.extend((g["E"] + off).tolist())
        if L.faces > 0:
            F.extend([[v + off for v in c] for c in faces(j)])
        parts.append((off, len(V), eoff, len(E), foff, len(F), j, L))
    return {"V": V, "E": E, "F": F, "layers": parts}


# A shape is 4D or 3D (Form.dims), honestly: a 4D shape has real
# w-extent and the W planes turn it through w; a 3D shape sits at w = 0
# and the W planes do nothing to it (drawn_angles).
DIMS = (3, 4)


@dataclass(frozen=True)
class Form:
    name: str
    alias: str
    cells: int
    sym: str
    build: object = field(repr=False)
    dims: int = 4                 # 4: has a w; 3: w = 0, the W planes leave it alone
    family: str = ""              # its family in the catalog's tree (`catalog.TREE`)
    layers: tuple = ()            # a compound shape's layers (Layer), empty for one shape

    def __post_init__(self) -> None:
        if self.dims not in DIMS:
            raise ValueError(f"{self.name}: dims must be one of {DIMS}, not {self.dims!r}")



def _build_orbit() -> dict:
    g = _circle(64, lambda t: (math.cos(t), 0.0, math.sin(t)))
    g["V"] = _w0(g["V"])
    return g


# ---------------------------------------------------------- vector subjects
# A subject drawn from a vector source rather than a formula. The Wispr
# Flow mark is five pill-shaped bars (stadia), read off the paths of
# wisprflow.ai's own SVG on its 28-unit artboard: each bar's x centre and
# its top and bottom edge, SVG y running down, and the one end radius
# (half a bar's width) they share. The SVG is tests/fixtures/flow-mark.svg.

FLOW_R = 0.8648
FLOW_BARS = ((8.8096, 7.9961, 20.0039), (11.4058, 13.4966, 18.7963),
             (14.0000, 9.9612, 17.9536), (16.5943, 13.4966, 18.7963),
             (19.1884, 7.9961, 19.9996))


def _flow_bars():
    """Each bar as (x, the lower and the upper end's centre), y up, centred
    on the artboard's middle (14, 14)."""
    return [(cx - 14.0, 14.0 - bot + FLOW_R, 14.0 - top - FLOW_R) for cx, top, bot in FLOW_BARS]


def _build_flow_mark(n_cap: int = 12) -> dict:
    """The mark as drawn: five stadium outlines in the z = 0 plane, each one
    face. It draws no points: its outline's samples are not corners."""
    V: list = []
    E: list = []
    F: list = []
    for x, y0, y1 in _flow_bars():
        arc = [(FLOW_R * math.cos(math.pi * k / n_cap), FLOW_R * math.sin(math.pi * k / n_cap))
               for k in range(n_cap + 1)]
        # over the top end right to left, then under the bottom end: CCW
        ring = [(x + c, y1 + s) for c, s in arc] + [(x - c, y0 - s) for c, s in arc]
        off = len(V)
        V.extend([px, py, 0.0, 0.0] for px, py in ring)
        E.extend([off + k, off + (k + 1) % len(ring)] for k in range(len(ring)))
        F.append(list(range(off, off + len(ring))))
    return {"V": V, "E": E, "F": F, "curve": True}


def _build_flow_capsules(m: int = 16, n_cap: int = 6) -> dict:
    """The mark lifted into 3D: each bar a capsule round its own axis —
    a hemisphere, the cylinder between the ends' centres, a hemisphere —
    m segments round and n_cap rings over each end."""
    parts = []
    for x, y0, y1 in _flow_bars():
        prof = [(FLOW_R * math.sin(p), y0 - FLOW_R * math.cos(p))
                for p in (math.pi / 2 * k / n_cap for k in range(n_cap + 1))]
        prof += [(FLOW_R * math.sin(p), y1 - FLOW_R * math.cos(p))
                 for p in (math.pi / 2 * (1 + k / n_cap) for k in range(n_cap + 1))]
        grid = [[(x + rho * math.cos(a), y, rho * math.sin(a)) for rho, y in prof]
                for a in (2 * math.pi * j / m for j in range(m))]
        parts.append(_mesh3(grid, wrap_u=True, wrap_v=False)[0])
    # a smooth surface's samples are not corners: drawn without points,
    # which would bunch into a blot at each pole
    return {**_merge(parts), "curve": True}


def _kepler_layers() -> tuple:
    # Kepler's model of the six planets' spheres (Mysterium Cosmographicum,
    # 1596): each Platonic solid inscribed in one planet's sphere and
    # circumscribing the next one's. Outside in: Saturn, the cube,
    # Jupiter, the tetrahedron, Mars, the dodecahedron, Earth, the
    # icosahedron, Venus, the octahedron, Mercury. A solid's insphere over
    # its circumsphere sets the next radius; the inner shells turn faster
    nest = [("Cube", 1 / math.sqrt(3)), ("Tetrahedron", 1 / 3),
            ("Dodecahedron", 0.7946544722917661), ("Icosahedron", 0.7946544722917661),
            ("Octahedron", 1 / math.sqrt(3))]
    planets = [(0.95, 0.80, 0.50), (0.95, 0.62, 0.38), (1.0, 0.42, 0.32),
               (0.45, 0.70, 1.0), (1.0, 0.92, 0.62), (0.80, 0.80, 0.84)]
    out = [Layer("Armillary sphere", 1.0, spin=0.12, lines=0.45, width=0.8, faces=0,
                 points=0, tint=planets[0])]
    r = 1.0
    for k, (name, ratio) in enumerate(nest):
        out.append(Layer(name, r, spin=(-1) ** k * (0.35 + 0.25 * k), faces=0.6,
                         points=0.5, width=0.9 + 0.1 * k))
        r *= ratio
        out.append(Layer("Orbit", r, spin=0.3 + 0.3 * k, lines=0.9, faces=0, points=0,
                         tint=planets[k + 1]))
    return tuple(out)


def compound(name: str, alias: str, sym: str, layers: tuple, dims: int = 3) -> Form:
    """A form that is several shapes in one frame (Layer, _build_compound):
    4D when any layer is."""
    return Form(name, alias, 0, sym, lambda: _build_compound(layers), dims=dims,
                 family="Compound shapes", layers=layers)

SHAPES = [
    Form("5-cell", "hypertetrahedron", 5, "{3,3,3}", _build_5cell, family="Regular polytopes"),
    Form("3,3-duoprism", "triangle × triangle", 6, "{3}×{3}", lambda: duoprism(3, 3),
          family="Prisms and pyramids"),
    Form("Cubic pyramid", "hyperpyramid", 7, "({4,3}) ∨ •", _build_cubic_pyramid,
          family="Prisms and pyramids"),
    Form("Tesseract", "hypercube · hyperhexahedron", 8, "{4,3,3}", _build_tesseract,
          family="Regular polytopes"),
    Form("Rectified 5-cell", "truncation series", 10, "r{3,3,3}", _build_rectified_5cell,
          family="5-cell family"),
    Form("4,8-duoprism", "square × octagon", 12, "{4}×{8}", lambda: duoprism(4, 8),
          family="Prisms and pyramids"),
    Form("6,6-duoprism", "hexagon × hexagon", 12, "{6}×{6}", lambda: duoprism(6, 6),
          family="Prisms and pyramids"),
    Form("16-cell", "hyperoctahedron", 16, "{3,3,4}", _build_16cell, family="Regular polytopes"),
    Form("10,10-duoprism", "decagon × decagon", 20, "{10}×{10}", lambda: duoprism(10, 10),
          family="Prisms and pyramids"),
    Form("Icosahedral prism", "hyperprism", 22, "{3,5}×{ }", lambda: prism(icosa3()),
          family="Prisms and pyramids"),
    Form("24-cell", "no 3D counterpart exists", 24, "{3,4,3}", _build_24cell,
          family="Regular polytopes"),
    Form("Truncated tesseract", "truncation series", 24, "t{4,3,3}", _build_trunc_tesseract,
          family="Tesseract family"),
    Form("12,12-duoprism", "dodecagon × dodecagon", 24, "{12}×{12}", lambda: duoprism(12, 12),
          family="Prisms and pyramids"),
    Form("Dodecahedral prism", "hyperprism", 32, "{5,3}×{ }", lambda: prism(dodeca3()),
          family="Prisms and pyramids"),
    Form("20,20-duoprism", "icosagon × icosagon", 40, "{20}×{20}", lambda: duoprism(20, 20),
          family="Prisms and pyramids"),
    Form("120-cell", "hyperdodecahedron", 120, "{5,3,3}", _build_120cell,
          family="Regular polytopes"),
    Form("600-cell", "hypericosahedron", 600, "{3,3,5}", _build_600cell,
          family="Regular polytopes"),
    Form("Clifford torus", "flat torus on the 3-sphere", 0, "S¹ × S¹", lambda: duoprism(32, 16, True),
          family="Surfaces and fibrations"),
    # -------- 3D shapes from trig equations (appended: index is identity)
    Form("Heart", "classic heart curve, extruded", 0, "x=16 sin³t", _build_heart, dims=3, family="Surfaces"),
    Form("Star", "pentagram prism", 0, "{5/2} polar", _build_star, dims=3, family="Surfaces"),
    Form("Rose", "four-petal rose, extruded", 0, "r=cos 2θ", _build_rose, dims=3, family="Surfaces"),
    Form("Torus", "the donut", 0, "(R+r cos v)e^iu", _build_torus3, dims=3, family="Surfaces"),
    Form("Trefoil knot", "tube round a (2,3) torus knot", 0, "sin 3t · e^2it",
          _build_trefoil, dims=3, family="Surfaces"),
    Form("Starfruit", "spherical star", 0, "r=1+½cos 5θ sin⁵φ",
          _build_starfruit, dims=3, family="Surfaces"),
    Form("Möbius strip", "one-sided band", 0, "half-twist band",
          _build_mobius, dims=3, family="Surfaces"),
    Form("Klein bottle", "one-sided bottle, crossing itself", 0, "χ=0 · one side",
          _build_klein, dims=3, family="Surfaces"),
    # -------- the catalog — closed 3D solids, toys, compound shapes
    Form("Tetrahedron", "Platonic · 4 triangles", 0, "{3,3}", _build_tetra,
          dims=3, family="Platonic solids"),
    Form("Cube", "Platonic · 6 squares", 0, "{4,3}", _build_cube, dims=3, family="Platonic solids"),
    Form("Octahedron", "Platonic · 8 triangles", 0, "{3,4}", _build_octa,
          dims=3, family="Platonic solids"),
    Form("Dodecahedron", "Platonic · 12 pentagons", 0, "{5,3}", _build_dodeca,
          dims=3, family="Platonic solids"),
    Form("Icosahedron", "Platonic · 20 triangles", 0, "{3,5}", _build_icosa,
          dims=3, family="Platonic solids"),
    Form("Cuboctahedron", "Archimedean · 8 triangles, 6 squares", 0, "r{4,3}", _build_cuboct,
          dims=3, family="Archimedean solids"),
    Form("Truncated octahedron", "Archimedean · the space-filler", 0, "t{3,4}",
          _build_trunc_oct, dims=3, family="Archimedean solids"),
    Form("Rhombicuboctahedron", "Archimedean · 8 triangles, 18 squares", 0, "rr{4,3}",
          _build_rhombicuboct, dims=3, family="Archimedean solids"),
    Form("Snub cube", "Archimedean · chiral, 38 faces", 0, "sr{4,3}", _build_snub_cube,
          dims=3, family="Archimedean solids"),
    Form("Icosidodecahedron", "Archimedean · 20 triangles, 12 pentagons", 0, "r{5,3}",
          _build_icosidodeca, dims=3, family="Archimedean solids"),
    Form("Truncated icosahedron", "Archimedean · the football, C₆₀", 0, "t{3,5}",
          _build_trunc_icosa, dims=3, family="Archimedean solids"),
    Form("Rhombic dodecahedron", "Catalan · 12 rhombi", 0, "V3.4.3.4", _build_rhombic_dodeca,
          dims=3, family="Catalan solids"),
    Form("Rhombic triacontahedron", "Catalan · 30 golden rhombi", 0, "V3.5.3.5",
          _build_rhombic_triaconta, dims=3, family="Catalan solids"),
    Form("Small stellated dodecahedron", "Kepler–Poinsot · 12 points", 0, "{5/2,5}",
          _build_small_stellated, dims=3, family="Star polyhedra"),
    Form("Great stellated dodecahedron", "Kepler–Poinsot · 20 points", 0, "{5/2,3}",
          _build_great_stellated, dims=3, family="Star polyhedra"),
    Form("Moravian star", "spiked rhombicuboctahedron · 26 points", 0, "Herrnhut",
          _build_moravian, dims=3, family="Star polyhedra"),
    Form("Starburst", "spiked icosahedron · 20 points", 0, "{3,5} + pyramids",
          _build_starburst, dims=3, family="Star polyhedra"),
    Form("Stella octangula", "compound · two tetrahedra", 0, "2{3,3}", _build_stella,
          dims=3, family="Compounds"),
    Form("Five tetrahedra", "compound · chiral, in a dodecahedron", 0, "5{3,3}",
          _build_five_tetra, dims=3, family="Compounds"),
    Form("Five cubes", "compound · in a dodecahedron", 0, "5{4,3}", _build_five_cubes,
          dims=3, family="Compounds"),
    Form("Cube + octahedron", "compound · duals, edges crossing", 0, "{4,3}+{3,4}",
          _build_cube_octa, dims=3, family="Compounds"),
    Form("Dodecahedron + icosahedron", "compound · duals, edges crossing", 0, "{5,3}+{3,5}",
          _build_dodeca_icosa, dims=3, family="Compounds"),
    Form("Hopf fibration", "4D · the 3-sphere in linked great circles", 0, "S³ → S²",
          _build_hopf, family="Surfaces and fibrations"),
    Form("Armillary sphere", "celestial rings · tropics, ecliptic, colures", 0, "23.44°",
          _build_armillary, dims=3, family="Mathematical toys"),
    Form("Geodesic sphere", "icosahedron, frequency 3", 0, "{3,5+}₃,₀", _build_geodesic,
          dims=3, family="Mathematical toys"),
    Form("Sierpinski tetrahedron", "fractal · 64 tetrahedra, dimension 2", 0, "level 3",
          _build_sierpinski, dims=3, family="Fractals"),
    Form("Lissajous knot", "curve · frequencies 3, 2, 7", 0, "cos(3t+.7), cos(2t+.2), cos 7t",
          _build_lissajous, dims=3, family="Mathematical toys"),
    Form("Loxodrome", "curve · two rhumb lines, pole to pole", 0, "λ = ln tan(π/4+φ/2)/k",
          _build_loxodrome, dims=3, family="Mathematical toys"),
    Form("Orbit", "curve · one great circle", 0, "S¹", _build_orbit, dims=3, family="Mathematical toys"),
    # -------- compound shapes: several shapes in one frame (Layer), after the shapes
    # they name
    compound("Celestial tesseract", "compound · glome ⊃ tesseract ⊃ star", "S³ ⊃ {4,3,3} ⊃ {5/2,5}", (
        Layer("Hopf fibration", 1.0, spin=0.4, lines=1.0, width=1.0, faces=0, points=0,
              tint=ICE),
        Layer("Tesseract", 1.0, faces=1.4, points=0.6),
        Layer("Small stellated dodecahedron", 0.62, spin=-0.7, width=1.3, faces=2.2,
              points=1.4, tint=GOLD),
    ), dims=4),
    compound("Celestial cube", "compound · armillary ⊃ cube ⊃ star", "23.44° ⊃ {4,3} ⊃ {5/2,3}", (
        Layer("Armillary sphere", 1.0, spin=0.25, lines=0.6, width=0.9, faces=0, points=0,
              tint=ICE),
        Layer("Cube", 1.0, faces=1.5, points=0.5),
        Layer("Great stellated dodecahedron", 0.82, spin=-0.6, width=1.2, faces=2.0,
              points=1.3, tint=GOLD),
    )),
    compound("Mysterium Cosmographicum", "compound · Kepler's nested solids, 1596",
          "♄ {4,3} ♃ {3,3} ♂ {5,3} ♁ {3,5} ♀ {3,4} ☿", _kepler_layers()),
    # -------- the polytope shortlist
    Form("Snub 24-cell", "the 600-cell less its 24-cell", 144, "s{3,4,3}", _build_snub_24cell,
          family="24-cell family"),
    Form("Rectified 24-cell", "cuboctahedra and cubes", 48, "r{3,4,3}", _build_rectified_24cell,
          family="24-cell family"),
    Form("Bitruncated 5-cell", "decachoron · ten truncated tetrahedra", 10, "2t{3,3,3}",
          _build_bitruncated_5cell, family="5-cell family"),
    Form("Omnitruncated 5-cell", "the 4D permutohedron", 30, "t0,1,2,3{3,3,3}",
          _build_omnitruncated_5cell, family="5-cell family"),
    Form("Grand antiprism", "the 600-cell less two orthogonal decagons", 320, "non-Wythoffian",
          _build_grand_antiprism, family="600-cell family"),
    Form("Disphenoidal 288-cell", "dual of the bitruncated 24-cell", 288, "f{3,4,3}",
          _build_disphenoidal_288, family="Catalan duals"),
    # -------- the rest of the shortlist
    Form("Truncated 5-cell", "ten truncated tetrahedra and tetrahedra", 10, "t{3,3,3}",
          _wythoff5((0, 1, 2, 2, 2)), family="5-cell family"),
    Form("Cantellated 5-cell", "cuboctahedra, octahedra, prisms", 20, "rr{3,3,3}",
          _wythoff5((0, 1, 1, 2, 2)), family="5-cell family"),
    Form("Runcinated 5-cell", "tetrahedra and triangular prisms", 30, "t0,3{3,3,3}",
          _wythoff5((0, 1, 1, 1, 2)), family="5-cell family"),
    Form("Cantitruncated 5-cell", "truncated octahedra and tetrahedra", 20, "tr{3,3,3}",
          _wythoff5((0, 1, 2, 3, 3)), family="5-cell family"),
    Form("Runcitruncated 5-cell", "cuboctahedra, prisms, truncated tetrahedra", 30,
          "t0,1,3{3,3,3}", _wythoff5((0, 1, 2, 2, 3)), family="5-cell family"),
    Form("Rectified tesseract", "cuboctahedra and tetrahedra", 24, "r{4,3,3}",
          lambda: _expand_all([0, 1, 1, 1]), family="Tesseract family"),
    Form("Truncated 16-cell", "truncated tetrahedra and octahedra", 24, "t{3,3,4}",
          lambda: _expand_all([0, 0, 1, 2]), family="Tesseract family"),
    Form("Cantellated tesseract", "rhombicuboctahedra, octahedra, prisms", 56, "rr{4,3,3}",
          lambda: _expand_all([1, 1, 1 + R2, 1 + R2]), family="Tesseract family"),
    Form("Runcinated tesseract", "a cube lattice round a tesseract", 80, "t0,3{4,3,3}",
          lambda: _expand_all([1, 1, 1, 1 + R2]), family="Tesseract family"),
    Form("Bitruncated tesseract", "truncated octahedra, hexagons", 24, "2t{4,3,3}",
          lambda: _expand_all([0, 1, 2, 2]), family="Tesseract family"),
    Form("Cantitruncated tesseract", "great rhombicuboctahedra and more", 56, "tr{4,3,3}",
          lambda: _expand_all([1, 1 + R2, 1 + 2 * R2, 1 + 2 * R2]), family="Tesseract family"),
    Form("Runcitruncated tesseract", "truncated cubes, prisms, cuboctahedra", 80,
          "t0,1,3{4,3,3}", lambda: _expand_all([1, 1 + R2, 1 + R2, 1 + 2 * R2]),
          family="Tesseract family"),
    Form("Runcitruncated 16-cell", "rhombicuboctahedra, truncated tetrahedra", 80,
          "t0,1,3{3,3,4}", lambda: _expand_all([1, 1, 1 + R2, 1 + 2 * R2]),
          family="Tesseract family"),
    Form("Omnitruncated tesseract", "the tesseract's every truncation", 80, "t0,1,2,3{4,3,3}",
          lambda: _expand_all([1, 1 + R2, 1 + 2 * R2, 1 + 3 * R2]), family="Tesseract family"),
    Form("Truncated 24-cell", "truncated octahedra and cubes", 48, "t{3,4,3}",
          lambda: _expand_all([0, 1, 2, 3]), family="24-cell family"),
    Form("Cantellated 24-cell", "rhombicuboctahedra, cuboctahedra, prisms", 144, "rr{3,4,3}",
          lambda: _expand_all([1, 1, 1 + R2, 3 + R2], [0, 2, 2 + R2, 2 + R2]),
          family="24-cell family"),
    Form("Runcinated 24-cell", "octahedra and triangular prisms", 240, "t0,3{3,4,3}",
          lambda: _expand_all([0, 0, R2, 2 + R2], [1, 1, 1 + R2, 1 + R2]),
          family="24-cell family"),
    Form("Bitruncated 24-cell", "48 truncated cubes", 48, "2t{3,4,3}",
          lambda: _expand_all([1, 1 + R2, 1 + R2, 3 + 2 * R2], [0, 2 + R2, 2 + R2, 2 + 2 * R2]),
          family="24-cell family"),
    Form("Cantitruncated 24-cell", "great rhombicuboctahedra, truncated cubes", 144,
          "tr{3,4,3}", lambda: _expand_all([1, 1 + R2, 1 + 2 * R2, 3 + 3 * R2],
                                             [0, 2 + R2, 2 + 2 * R2, 2 + 3 * R2]),
          family="24-cell family"),
    Form("Rectified 600-cell", "icosahedra and octahedra · faces take seconds", 720, "r{3,3,5}",
          _build_rectified_600cell, family="600-cell family"),
    Form("Dual runcinated 5-cell", "60 rhombi on two radii", 20, "dual t0,3{3,3,3}",
          _build_dual_runcinated_5cell, family="Catalan duals"),
    Form("Grand 600-cell", "star · 600 tetrahedra through the middle", 600, "{3,3,5/2}",
          lambda: _star(_build_600cell()["V"], 4, 3), family="Star polychora"),
    Form("Great 120-cell", "star · the 600-cell's edges, pentagon faces", 120, "{5,5/2,5}",
          lambda: _star(_build_600cell()["V"], 0, 5), family="Star polychora"),
    Form("Small stellated 120-cell", "star · lines only: pentagram faces", 120, "{5/2,5,3}",
          lambda: _star(_build_600cell()["V"], 1), family="Star polychora"),
    Form("Great grand stellated 120-cell", "star · lines only: pentagram faces", 120,
          "{5/2,3,3}", lambda: _star(_build_120cell()["V"], 24), family="Star polychora"),
    Form("3,4-duoprism", "triangle × square", 7, "{3}×{4}", lambda: duoprism(3, 4),
          family="Prisms and pyramids"),
    Form("5,5-duoprism", "pentagon × pentagon", 10, "{5}×{5}", lambda: duoprism(5, 5),
          family="Prisms and pyramids"),
    Form("3,8-duoprism", "triangle × octagon", 11, "{3}×{8}", lambda: duoprism(3, 8),
          family="Prisms and pyramids"),
    Form("5,10-duoprism", "pentagon × decagon", 15, "{5}×{10}", lambda: duoprism(5, 10),
          family="Prisms and pyramids"),
    Form("8,8-duoprism", "octagon × octagon", 16, "{8}×{8}", lambda: duoprism(8, 8),
          family="Prisms and pyramids"),
    Form("Pentagonal antiprism prism", "hyperprism", 14, "s{2,10}×{ }",
          lambda: prism(_antiprism(5)), family="Prisms and pyramids"),
    Form("Heptagonal antiprism prism", "hyperprism", 18, "s{2,14}×{ }",
          lambda: prism(_antiprism(7)), family="Prisms and pyramids"),
    Form("Octagonal antiprism prism", "hyperprism", 20, "s{2,16}×{ }",
          lambda: prism(_antiprism(8)), family="Prisms and pyramids"),
    Form("Icosidodecahedral prism", "hyperprism", 34, "r{5,3}×{ }",
          lambda: prism(perm3([0, 0, PHI], "even") + perm3([0.5, PHI / 2, PH2 / 2], "even")),
          family="Prisms and pyramids"),
    Form("Truncated icosahedral prism", "hyperprism", 34, "t{3,5}×{ }",
          lambda: prism([v[:3] for v in _build_trunc_icosa()["V"]]),
          family="Prisms and pyramids"),
    # -------- vector marks: a subject drawn from an SVG (appended: index is
    # identity)
    Form("Flow mark", "vector · the Wispr Flow mark, five stadia", 0, "5 ⊂⊃ · SVG",
          _build_flow_mark, dims=3, family="Vector marks"),
    Form("Flow capsules", "vector · the Flow mark's bars as capsules", 0, "5 ⊂⊃ × S¹",
          _build_flow_capsules, dims=3, family="Vector marks"),
    # -------- fractals (fractal.py): shapes made of copies of themselves,
    # drawn for the frame and zoomed into forever; what is built here is
    # the first levels, for a thumbnail and the catalog
    Form("Octahedron flake", "fractal · 6 at ½, dimension 2.58", 0, "ln 6 / ln 2",
          lambda: _build_fractal("Octahedron flake", 2), dims=3, family="Fractals"),
    Form("Menger sponge", "fractal · 20 at ⅓, dimension 2.73", 0, "ln 20 / ln 3",
          lambda: _build_fractal("Menger sponge", 2), dims=3, family="Fractals"),
    Form("Cantor dust", "fractal · 8 at ⅓, dimension 1.89", 0, "ln 8 / ln 3",
          lambda: _build_fractal("Cantor dust", 2), dims=3, family="Fractals"),
    Form("Vicsek cross", "fractal · 7 at ⅓, dimension 1.77", 0, "ln 7 / ln 3",
          lambda: _build_fractal("Vicsek cross", 2), dims=3, family="Fractals"),
    Form("Icosahedron flake", "fractal · 12 at 1/(1+φ), dimension 2.58", 0, "ln 12 / ln (1+φ)",
          lambda: _build_fractal("Icosahedron flake", 1), dims=3, family="Fractals"),
    Form("Sierpinski 5-cell", "4D fractal · 5 at ½, dimension 2.32", 0, "ln 5 / ln 2",
          lambda: _build_fractal("Sierpinski 5-cell", 2), family="4D fractals"),
    Form("4D Cantor dust", "4D fractal · 16 at ⅓, dimension 2.52", 0, "ln 16 / ln 3",
          lambda: _build_fractal("4D Cantor dust", 1), family="4D fractals"),
    Form("4D Vicsek cross", "4D fractal · 9 at ⅓, dimension 2", 0, "ln 9 / ln 3",
          lambda: _build_fractal("4D Vicsek cross", 2), family="4D fractals"),
    # -------- a uniform star polyhedron (appended after the fractals: index is identity)
    Form("Snub icosidodecadodecahedron", "uniform star · chiral, from the plastic number", 0,
          "| 5/3 3 5", _build_snub_icosidodecadodeca, dims=3, family="Star polyhedra"),
    # -------- knots and links (appended after the star: index is identity)
    Form("Cinquefoil knot", "tube round a (2,5) torus knot · 5₁", 0, "sin 5t · e^2it",
          _build_cinquefoil, dims=3, family="Knots and links"),
    Form("Septafoil knot", "tube round a (2,7) torus knot · 7₁", 0, "sin 7t · e^2it",
          _build_septafoil, dims=3, family="Knots and links"),
    Form("3,4-torus knot", "three turns to four round the tube · 8₁₉", 0, "sin 4t · e^3it",
          _build_torus_34, dims=3, family="Knots and links"),
    Form("3,5-torus knot", "three turns to five round the tube · 10₁₂₄", 0, "sin 5t · e^3it",
          _build_torus_35, dims=3, family="Knots and links"),
    Form("Figure-eight knot", "the simplest hyperbolic knot · 4₁", 0, "sin 4t · (2+cos 2t)e^3it",
          _build_figure_eight, dims=3, family="Knots and links"),
    Form("Solomon's link", "link · two rings linked twice · 4₁²", 0, "(2,4) torus link",
          _build_solomon_link, dims=3, family="Knots and links"),
    Form("Borromean rings", "link · no two of the three linked · 6₂³", 0, "three golden ellipses",
          _build_borromean, dims=3, family="Knots and links"),
    Form("Cabled trefoil", "satellite · a cable on the trefoil's own tube", 0, "(2,7) on (2,3)",
          _build_cable_trefoil, dims=3, family="Knots and links"),
    # -------- knots in 4D
    Form("Clifford trefoil", "4D · the trefoil flat on the 3-sphere", 0, "(e^2it, e^3it)/√2",
          _build_clifford_trefoil, family="Knots in 4D"),
    Form("Clifford cinquefoil", "4D · the (2,5) knot flat on the 3-sphere", 0,
          "(e^2it, e^5it)/√2", _build_clifford_cinquefoil, family="Knots in 4D"),
    Form("Spun trefoil", "4D · a knotted 2-sphere, Artin's spin", 0, "S² ⊂ R⁴",
          _build_spun_trefoil, family="Knots in 4D"),
]

_cache: dict[int, dict] = {}

# The per-shape caches (geom, faces, face_triangles, face_uvs) are filled
# from two threads: the render thread, lazily, and warm_all's. Each shape
# has its own re-entrant lock, held while that shape's entry is built, so
# a frame that reaches a shape the warmer is part-way through waits for
# its result rather than building it a second time, and a frame that
# wants a shape the warmer has not reached is not held up by the one it
# is on. An entry is stored only once whole, so the lock-free read in
# front of each sees a finished entry or none. A compound shape's lock is taken
# before its layers' (it builds them); no build takes them the other way.
_locks: dict[int, threading.RLock] = {}
_locks_guard = threading.Lock()


def _lock(i: int) -> threading.RLock:
    with _locks_guard:
        lk = _locks.get(i)
        if lk is None:
            lk = _locks[i] = threading.RLock()
        return lk


def geom(i: int) -> dict:
    """Built geometry, normalised to unit circumradius, cached.

    Returns {"V": float64 (n,4), "E": int32 (m,2), "n": int, "m": int}, and
    "corners" when only V's first rows are corners (dotted, counted as its V)
    and the rest are points a face needs: a pentagram's crossings.
    """
    g = _cache.get(i)
    if g is not None:
        return g
    with _lock(i):
        if i not in _cache:
            _cache[i] = _geom_build(i)
        return _cache[i]


def _geom_build(i: int) -> dict:
    g = SHAPES[i].build()
    mx = max(math.hypot(*v) for v in g["V"])
    V = np.asarray(g["V"], dtype=np.float64) / mx
    E = np.asarray(g["E"], dtype=np.int32)
    out = {"V": V, "E": E, "n": len(g["V"]), "m": len(g["E"])}
    if "F" in g:  # explicit face cycles from a 3D surface builder
        out["F"] = g["F"]
    if g.get("curve"):  # a curve's samples are not corners: no points drawn
        out["curve"] = True
    if "corners" in g:  # V's first rows are its corners; the rest are face points
        out["corners"] = g["corners"]
    if "layers" in g:  # a compound shape: whose rows are whose, and how each draws
        out.update(_compound_style(g["layers"], len(g["V"]), len(g["E"]), len(g["F"])))
    return out


def shape_index(name: str) -> int:
    """The SHAPES index of the shape called `name`."""
    for i, s in enumerate(SHAPES):
        if s.name == name:
            return i
    raise KeyError(name)


def _compound_style(parts, n: int, m: int, nf: int) -> dict:
    """A compound shape's per-row weights: "layers" — (first vertex, end, the
    layer's shape, its spin) per layer — and "style": per edge its alpha,
    width, colour and its own shape's edge count (what the line density
    reads), per vertex its alpha, colour and whether it is tinted, per
    face its alpha."""
    st = {"e_alpha": np.ones(m), "e_width": np.ones(m), "e_rgb": np.ones((m, 3)),
          "e_m": np.ones(m), "p_alpha": np.ones(n), "p_rgb": np.ones((n, 3)),
          "p_tinted": np.zeros(n, bool), "f_alpha": np.ones(nf)}
    layers = []
    for a, b, ea, eb, fa, fb, j, L in parts:
        layers.append((a, b, j, float(L.spin)))
        st["e_alpha"][ea:eb] = L.lines
        st["e_width"][ea:eb] = L.width
        st["e_rgb"][ea:eb] = L.tint
        st["e_m"][ea:eb] = eb - ea
        st["p_alpha"][a:b] = 0.0 if geom(j).get("curve") else L.points
        st["p_alpha"][a + geom(j).get("corners", b - a):b] = 0.0   # face points, not corners
        st["p_rgb"][a:b] = L.tint
        st["p_tinted"][a:b] = tuple(L.tint) != (1.0, 1.0, 1.0)
        st["f_alpha"][fa:fb] = L.faces
    return {"layers": layers, "style": st}


# ------------------------------------------------------------- transforms

RATE = [0.62, 0.47, 0.31, 1.00, 0.79, 0.55]
CAM3 = 3.4


def rotate4(V: np.ndarray, ang) -> np.ndarray:
    """Sequential per-plane rotation, exactly as draw() applies it in-place."""
    v = V.copy()
    for p in range(6):
        _, a, b = PLANES[p]
        c, s = math.cos(ang[p]), math.sin(ang[p])
        va, vb = v[:, a].copy(), v[:, b].copy()
        v[:, a] = va * c - vb * s
        v[:, b] = va * s + vb * c
    return v


def is_3d(i: int) -> bool:
    """Whether shape i is 3D (Form.dims == 3): w = 0, no W planes."""
    return SHAPES[i].dims == 3


def rot_matrix(ang) -> np.ndarray:
    """The 4×4 turn rotate4 applies: rotate4(V, ang) == V @ rot_matrix(ang).T."""
    return rotate4(np.eye(4), ang).T


def pose_angles(R) -> list[float]:
    """The six plane angles whose turn is the 4×4 rotation `R` —
    `rot_matrix(pose_angles(R)) == R` for any R in SO(4): the phases a
    loaded spin reads as (`view.ShapeState.set_spin`).
    rot_matrix is G_ZW·G_YW·G_XW·G_YZ·G_XZ·G_XY on column points, so its
    w column is fixed by the three W planes alone (`G_ZW·G_YW·G_XW·e_w`)
    and, those undone, what is left turns x, y and z only: its z column by
    XZ and YZ, then XY is the rest. Each angle is read with atan2 off a
    non-negative cosine, in (−π, π]."""
    R = np.asarray(R, dtype=np.float64)
    v = R[:, 3]
    a4 = math.atan2(-v[0], math.hypot(v[1], v[2], v[3]))
    a5 = math.atan2(-v[1], math.hypot(v[2], v[3]))
    a6 = math.atan2(-v[2], v[3])
    W = rot_matrix([0.0, 0.0, 0.0, a4, a5, a6])
    M = W.T @ R                                   # x, y and z only
    u = M[:, 2]
    a2 = math.atan2(-u[0], math.hypot(u[1], u[2]))
    a3 = math.atan2(-u[1], u[2])
    N = rot_matrix([0.0, a2, a3, 0.0, 0.0, 0.0]).T @ M   # the XY turn left
    a1 = math.atan2(N[1, 0], N[0, 0])
    return [a + 0.0 for a in (a1, a2, a3, a4, a5, a6)]     # (no −0.0 in a file)


def drawn_angles(i: int, ang, flat: bool = False):
    """The angles shape i is drawn at. A 3D shape takes the view's 3D
    angles and 0 in every W plane: the W planes would turn it through a w
    it does not have, so whatever drives them does nothing to it. A 4D
    shape takes `ang` itself — or, `flat`, the 3D angles alone. The sweeps'
    angle form (`angles_spin` is the drawn one's)."""
    if not (flat or is_3d(i)):
        return ang
    return [float(a) for a in ang[:3]] + [0.0, 0.0, 0.0]


def project(
    V: np.ndarray, ang, yaw: float, pitch: float,
    d4: float = 2.6, w: int = 1200, h: int = 800,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The full draw() transform: 4D rotate → 4D→3D → view → 3D→2D.

    Returns (px, py, pd) matching the reference renderer at viewport (w, h),
    DPR 1. pd is the post-rotation w-coordinate used for depth cueing. This
    is the parity oracle the golden traces are checked against; it is
    `project_h` — the renderer's path — without the homogeneous divisor, so
    the two can never disagree (tests/render/test_camera_and_pose.py pins it on every shape).
    """
    px, py, pd, _ = project_h(V, ang, yaw, pitch, d4=d4, w=w, h=h)
    return px, py, pd


# ------------------------------------------------------------------ faces

_face_cache: dict[int, list[list[int]]] = {}


def _planar_cycles(g: dict, plane_tol: float = 1e-5, max_len: int = 64) -> list[list[int]]:
    """Every closed cycle of edges lying in one 2-plane (walk from each edge
    path a→b→c, stepping to the first neighbour of the current vertex, in
    edge order, that is in the plane and is not the vertex just left, until
    the walk is back at a), in the order of their first corners (a, b, c),
    a ascending, b and c each in its vertex's edge order.

    A walk is fixed by its plane, so every corner (x, y, z) of a cycle
    already found, in either direction, would only walk that cycle again:
    those starts are skipped. Every walk is fixed by its start alone, so
    they all step together in one numpy pass a step (`_walks`), and the
    skipping is done after, over the walks that closed."""
    V = np.asarray(g["V"], dtype=np.float64)
    E = np.asarray(g["E"], dtype=np.int64).reshape(-1, 2)
    n = int(g["n"])
    if not len(E) or not n:
        return []
    # each vertex's neighbours in edge order, a row padded with -1
    ends = np.concatenate([E, E[:, ::-1]])
    seq = np.concatenate([np.arange(len(E)), np.arange(len(E))])
    by = np.lexsort((seq, ends[:, 0]))
    src, dst = ends[by, 0], ends[by, 1]
    deg = np.bincount(src, minlength=n)
    nb = np.full((n, max(int(deg.max()), 1)), -1, np.int64)
    nb[src, np.arange(len(src)) - np.repeat(np.cumsum(deg) - deg, deg)] = dst
    # every start (a, b, c), c a neighbour of b other than a
    sb = nb[dst]
    keep = (sb >= 0) & (sb != src[:, None])
    starts = np.stack([np.broadcast_to(src[:, None], sb.shape)[keep],
                       np.broadcast_to(dst[:, None], sb.shape)[keep], sb[keep]], axis=1)

    found: set[frozenset] = set()
    walked: set[int] = set()
    faces: list[list[int]] = []
    key3 = (starts[:, 0] * n + starts[:, 1]) * n + starts[:, 2]
    step = 1024
    for r in range(0, len(starts), step):
        k = key3[r:r + step]
        todo = np.fromiter((int(x) not in walked for x in k), bool, len(k))
        S, kt = starts[r:r + step][todo], k[todo]
        for t, cyc in _walks(V, nb, S, plane_tol, max_len):
            if int(kt[t]) in walked:
                continue
            fs = frozenset(cyc)
            if fs not in found:
                found.add(fs)
                faces.append(cyc)
            m = len(cyc)
            for j in range(m):
                x, y, z = cyc[j], cyc[(j + 1) % m], cyc[(j + 2) % m]
                walked.add((x * n + y) * n + z)
                walked.add((z * n + y) * n + x)
    return faces


def _walks(V: np.ndarray, nb: np.ndarray, S: np.ndarray, plane_tol: float,
           max_len: int) -> list[tuple[int, list[int]]]:
    """The walks of `_planar_cycles` from starts `S` (T × 3, rows a, b, c),
    all a step at a time: (t, cycle) for each start t whose walk closes,
    in the order of `S`. A start whose first two edges are collinear has
    no plane and no walk; a walk fails at a vertex with no next step, on
    meeting itself anywhere but at a, or once it is past `max_len`
    corners."""
    T = len(S)
    a = S[:, 0]
    e1 = V[S[:, 1]] - V[a]
    e1 = e1 / np.sqrt((e1 * e1).sum(axis=1))[:, None]
    w = V[S[:, 2]] - V[S[:, 1]]
    w2 = w - (w * e1).sum(axis=1)[:, None] * e1
    nw = np.sqrt((w2 * w2).sum(axis=1))
    live = np.flatnonzero(nw >= plane_tol)
    e2 = np.zeros_like(e1)
    e2[live] = w2[live] / nw[live, None]
    cyc = np.full((T, max_len + 2), -1, np.int64)
    cyc[:, :3] = S
    L = np.full(T, 3, np.int64)
    closed = np.zeros(T, bool)
    act = live
    while len(act):
        La = L[act]
        prev, cur = cyc[act, La - 2], cyc[act, La - 1]
        cand = nb[cur]
        D = V[cand] - V[a[act]][:, None, :]
        u1, u2 = e1[act][:, None, :], e2[act][:, None, :]
        R = D - (D * u1).sum(axis=2)[:, :, None] * u1 - (D * u2).sum(axis=2)[:, :, None] * u2
        ok = (cand >= 0) & (cand != prev[:, None]) & (np.sqrt((R * R).sum(axis=2)) < plane_tol)
        has = ok.any(axis=1)
        nxt = cand[np.arange(len(act)), ok.argmax(axis=1)]
        go = has & (La <= max_len)
        home = go & (nxt == a[act])
        closed[act[home]] = True
        go &= ~home
        seen = ((cyc[act] == nxt[:, None]) & (np.arange(cyc.shape[1]) < La[:, None])).any(axis=1)
        go &= ~seen
        act = act[go]
        cyc[act, L[act]] = nxt[go]
        L[act] += 1
    return [(int(t), cyc[t, :L[t]].tolist()) for t in np.flatnonzero(closed)]


# the fixed random pair _boundary_mask completes a face's plane with: the
# same draw on every call, so drawn once
_COMPLEMENT_SEED = default_rng(1).standard_normal((4, 2))


def _boundary_mask(V: np.ndarray, cycles: list[list[int]], tol: float = 1e-7) -> np.ndarray:
    """Support test, per planar cycle: a cycle is a true 2-face iff all
    other vertices, projected into the plane's 2D orthogonal complement,
    fit in an open half-plane (max angular gap > π). Rejects central
    cycles — equatorial squares of the 16-cell, central hexagons of the
    24-cell — which are real planar edge cycles the 1-skeleton alone cannot
    tell from faces. Cycles of one length are tested together, a block at
    a time."""
    V = np.asarray(V, dtype=np.float64)
    n = len(V)
    out = np.zeros(len(cycles), bool)
    by_len: dict[int, list[int]] = {}
    for k, c in enumerate(cycles):
        by_len.setdefault(len(c), []).append(k)
    step = max(1, (1 << 18) // max(n, 1))
    for ks in by_len.values():
        rows = np.asarray(ks)
        idx = np.asarray([cycles[k] for k in ks], dtype=np.int64)
        for r in range(0, len(idx), step):
            out[rows[r:r + step]] = _support(V, idx[r:r + step], tol)
    return out


def _support(V: np.ndarray, idx: np.ndarray, tol: float) -> np.ndarray:
    """`_boundary_mask` for cycles `idx` (h × L), all of one length."""
    h, n = len(idx), len(V)
    P = V[idx]
    centre = P.mean(axis=1)
    e1 = P[:, 1] - P[:, 0]
    e1 = e1 / np.linalg.norm(e1, axis=1)[:, None]
    w = P[:, 2] - P[:, 1]
    w = w - (w * e1).sum(axis=1)[:, None] * e1
    e2 = w / np.linalg.norm(w, axis=1)[:, None]
    M = np.concatenate([e1[:, :, None], e2[:, :, None],
                        np.broadcast_to(_COMPLEMENT_SEED, (h, 4, 2))], axis=2)
    o = np.linalg.qr(M)[0][:, :, 2:]
    q = (V[None, :, :] - centre[:, None, :]) @ o
    r = np.sqrt(q[:, :, 0] ** 2 + q[:, :, 1] ** 2)
    valid = r > tol
    valid[np.arange(h)[:, None], idx] = False
    # a vertex left out sorts last, past every angle (each within ±π)
    ang = np.sort(np.where(valid, np.arctan2(q[:, :, 1], q[:, :, 0]), 4 * np.pi), axis=1)
    c = valid.sum(axis=1)
    gaps = np.diff(ang, axis=1)
    inner = np.where(np.arange(n - 1) < (c - 1)[:, None], gaps, -np.inf)
    widest = inner.max(axis=1) if n > 1 else np.full(h, -np.inf)
    last = ang[np.arange(h), np.maximum(c - 1, 0)]
    wrap = ang[:, 0] + 2 * np.pi - last
    return (c == 0) | (np.maximum(widest, wrap) > np.pi + 1e-9)


def faces(i: int) -> list[list[int]]:
    """Boundary 2-faces of shape i as vertex cycles. Cached like geom().
    Explicit "F" cycles from a builder (curved 3D surfaces, where no planar
    edge cycles exist) win over planar-cycle extraction."""
    f = _face_cache.get(i)
    if f is not None:
        return f
    with _lock(i):
        if i not in _face_cache:
            g = geom(i)
            if "F" in g:
                _face_cache[i] = [list(c) for c in g["F"]]
            else:
                cyc = _planar_cycles(g)
                _face_cache[i] = [c for c, ok in zip(cyc, _boundary_mask(g["V"], cyc)) if ok]
        return _face_cache[i]


def _face_xy(P: np.ndarray) -> np.ndarray:
    """Project a face cycle onto its own centred 2-plane basis, oriented
    CCW. Best-effort for the slightly non-planar quads of curved grids.

    A larger polygon that is not planar is projected onto its
    least-squares plane instead: the basis through its first two corners
    can fold such an outline over itself, and the ear clip and the UVs
    both need it simple. Every planar face keeps the basis it always had."""
    c = P.mean(axis=0)
    e1 = P[0] - c
    e1 = e1 / np.linalg.norm(e1)
    w = P[1] - c
    w = w - (w @ e1) * e1
    e2 = w / np.linalg.norm(w)
    D = P - c
    if len(P) > 4:
        off = D - np.outer(D @ e1, e1) - np.outer(D @ e2, e2)
        if np.abs(off).max() > 1e-6 * np.abs(D).max():
            e1, e2 = np.linalg.svd(D, full_matrices=False)[2][:2]
    xy = np.stack([D @ e1, D @ e2], axis=1)
    area = float(
        np.sum(xy[:, 0] * np.roll(xy[:, 1], -1) - np.roll(xy[:, 0], -1) * xy[:, 1])
    )
    if area < 0:
        xy[:, 1] = -xy[:, 1]
    return xy


def _ear_clip(xy: np.ndarray) -> list[tuple[int, int, int]]:
    """Triangulate a simple CCW polygon by ear clipping; positions are
    indices into xy. Falls back to a fan over whatever remains if no ear
    is found (degenerate input)."""

    def cross(o: int, a: int, b: int) -> float:
        return float(
            (xy[a, 0] - xy[o, 0]) * (xy[b, 1] - xy[o, 1])
            - (xy[a, 1] - xy[o, 1]) * (xy[b, 0] - xy[o, 0])
        )

    idx = list(range(len(xy)))
    out: list[tuple[int, int, int]] = []
    while len(idx) > 3:
        n = len(idx)
        for k in range(n):
            o, a, b = idx[k - 1], idx[k], idx[(k + 1) % n]
            if cross(o, a, b) <= 1e-12:
                continue  # reflex or collinear corner — not an ear
            if any(
                q not in (o, a, b)
                and cross(o, a, q) >= -1e-12
                and cross(a, b, q) >= -1e-12
                and cross(b, o, q) >= -1e-12
                for q in idx
            ):
                continue  # another vertex sits inside the candidate ear
            out.append((o, a, b))
            idx.pop(k)
            break
        else:
            break
    if len(idx) == 3:
        out.append((idx[0], idx[1], idx[2]))
    else:
        out.extend((idx[0], idx[k], idx[k + 1]) for k in range(1, len(idx) - 1))
    return out


def _tri_cycle(cyc: list[int], V: np.ndarray) -> list[tuple[int, int, int]]:
    """Triangulate one face cycle. Convex polygons keep the original fan
    from cyc[0] (bit-identical to the old output for every polytope face);
    nonconvex caps — hearts, stars — get ear-clipped."""
    n = len(cyc)
    if n == 3:
        return [(cyc[0], cyc[1], cyc[2])]
    xy = _face_xy(V[np.asarray(cyc)])
    x, y = xy[:, 0], xy[:, 1]
    xr, yr = np.roll(x, -1), np.roll(y, -1)
    turn = (xr - x) * (np.roll(y, -2) - y) - (yr - y) * (np.roll(x, -2) - x)
    if bool((turn > -1e-9).all()):
        return [(cyc[0], cyc[k], cyc[k + 1]) for k in range(1, n - 1)]
    return [(cyc[a], cyc[b], cyc[c]) for a, b, c in _ear_clip(xy)]


def _convex_planar(V: np.ndarray, F: list[list[int]]) -> np.ndarray:
    """Per face cycle of `F`, whether `_tri_cycle` would fan it from its
    first corner as it stands: a triangle, or a convex polygon `_face_xy`
    keeps on the basis through its first two corners (planar, for one of
    more than four corners). Faces of one length are tested together;
    False leaves the face to `_tri_cycle`."""
    out = np.zeros(len(F), bool)
    by_len: dict[int, list[int]] = {}
    for k, c in enumerate(F):
        by_len.setdefault(len(c), []).append(k)
    for L, ks in by_len.items():
        rows = np.asarray(ks)
        if L == 3:
            out[rows] = True
            continue
        if L < 3:
            continue
        P = V[np.asarray([F[k] for k in ks], dtype=np.int64)]
        c = P.mean(axis=1)
        e1 = P[:, 0] - c
        e1 = e1 / np.linalg.norm(e1, axis=1)[:, None]
        w = P[:, 1] - c
        w = w - (w * e1).sum(axis=1)[:, None] * e1
        e2 = w / np.linalg.norm(w, axis=1)[:, None]
        D = P - c[:, None, :]
        x = (D * e1[:, None, :]).sum(axis=2)
        y = (D * e2[:, None, :]).sum(axis=2)
        flat = np.ones(len(ks), bool)
        if L > 4:
            off = D - x[:, :, None] * e1[:, None, :] - y[:, :, None] * e2[:, None, :]
            flat = (np.abs(off).max(axis=(1, 2))
                    <= 1e-6 * np.abs(D).max(axis=(1, 2)))
        xr, yr = np.roll(x, -1, axis=1), np.roll(y, -1, axis=1)
        area = (x * yr - xr * y).sum(axis=1)
        y = np.where((area < 0)[:, None], -y, y)
        yr = np.roll(y, -1, axis=1)
        turn = (xr - x) * (np.roll(y, -2, axis=1) - y) - (yr - y) * (np.roll(x, -2, axis=1) - x)
        out[rows] = flat & (turn > -1e-9).all(axis=1)
    return out


_tri_cache: dict[int, np.ndarray] = {}


def face_triangles(i: int) -> np.ndarray:
    """Triangulation of faces(i): int32 (T, 3) vertex indices, plus the
    face index each triangle came from in the fourth column. Cached."""
    t = _tri_cache.get(i)
    if t is not None:
        return t
    with _lock(i):
        if i not in _tri_cache:
            V = np.asarray(geom(i)["V"], dtype=np.float64)
            F = faces(i)
            fan = _convex_planar(V, F)
            tris = []
            for fi, cyc in enumerate(F):
                if fan[fi]:
                    tris.extend((cyc[0], cyc[k], cyc[k + 1], fi) for k in range(1, len(cyc) - 1))
                else:
                    tris.extend((a, b, c, fi) for a, b, c in _tri_cycle(cyc, V))
            _tri_cache[i] = np.asarray(tris, dtype=np.int32).reshape(-1, 4)
        return _tri_cache[i]


_uv_cache: dict[int, np.ndarray] = {}


def face_uvs(i: int) -> np.ndarray:
    """Face-local UVs for face_triangles(i): float64 (T*3, 2) in [0,1].

    Each face is a planar regular polygon; projecting its cycle into the
    face's own orthonormal 2-plane basis gives 2D coordinates, normalised so
    the circumradius spans 0.5 about a (0.5, 0.5) centre with CCW winding.
    Congruent faces therefore carry identical UV polygons (up to the cycle's
    n-fold starting rotation), which is what makes one pattern land with the
    same scale and framing on every face.
    """
    uv = _uv_cache.get(i)
    if uv is not None:
        return uv
    with _lock(i):
        if i not in _uv_cache:
            _uv_cache[i] = _face_uvs_build(i)
        return _uv_cache[i]


def _face_uvs_build(i: int) -> np.ndarray:
    g = geom(i)
    V = g["V"]
    per_face: list[np.ndarray] = []
    for cyc in faces(i):
        xy = _face_xy(V[np.asarray(cyc)])   # the face in its own CCW 2-plane basis
        r = np.linalg.norm(xy, axis=1).max()
        per_face.append(xy / (2 * r) + 0.5)
    tris = face_triangles(i)
    # map triangle corner vertex ids back to positions within their cycle
    cyc_pos = [{v: k for k, v in enumerate(cyc)} for cyc in faces(i)]
    uv = np.empty((len(tris) * 3, 2))
    for t_i, (a, b, c, fi) in enumerate(tris):
        fuv, pos = per_face[fi], cyc_pos[fi]
        uv[t_i * 3 + 0] = fuv[pos[int(a)]]
        uv[t_i * 3 + 1] = fuv[pos[int(b)]]
        uv[t_i * 3 + 2] = fuv[pos[int(c)]]
    return uv


def warm(i: int) -> None:
    """Fill every per-shape cache the renderer reads for shape i: geom,
    faces, face_triangles, face_uvs."""
    face_uvs(i)   # builds geom, faces and face_triangles on the way


def warm_order(first: int | None = None) -> list[int]:
    """Every SHAPES index, `first` (when it is one) moved to the front."""
    order = list(range(len(SHAPES)))
    if first is not None and 0 <= first < len(SHAPES):
        order.remove(first)
        order.insert(0, first)
    return order


def warm_all(first: int | None = None) -> threading.Thread:
    """Warm every shape's caches on a background thread, `first` first.

    The first draw of a big shape otherwise builds its faces mid-frame —
    the rectified 600-cell, the 600-cell, the 120-cell, the Clifford torus
    each cost a visible stutter on the switch to them. It walks all of
    SHAPES: the 4-polytopes, the solids, the surfaces and curves, the
    compound shapes. A frame that reaches a shape first builds it itself, under the
    same per-shape lock (see _locks), so nothing is built twice. A daemon,
    so it never holds up quit."""
    order = warm_order(first)

    def run() -> None:
        for i in order:
            warm(i)

    t = threading.Thread(target=run, name="geometry-warm", daemon=True)
    t.start()
    return t


def _to3(V: np.ndarray, ang, d4: float):
    """4D rotate, then the 4D→3D perspective divide: (x, y, z, the rotated
    4D points, the divisor). project_h's first half and project3's whole."""
    v = rotate4(V, ang)
    div4 = d4 - v[:, 3]
    k = d4 / div4
    return v[:, 0] * k, v[:, 1] * k, v[:, 2] * k, v, div4


def project3(V: np.ndarray, ang, d4: float = 2.6) -> np.ndarray:
    """The (n, 3) cloud the renderer views: rotated in 4D and divided down
    to 3D, before the shape's 3D turn. What the volume ratio is measured on."""
    x, y, z, _, _ = _to3(V, ang, d4)
    return np.stack([x, y, z], axis=1)


def _turn3(x, y, z, yaw: float, pitch: float):
    """The shape's 3D turn: yaw about y, then pitch. (x1, y1, z1); the
    larger z1, the nearer the viewer. project_h's middle step."""
    cy, sy = math.cos(yaw), math.sin(yaw)
    cp, sp = math.cos(pitch), math.sin(pitch)
    x1 = x * cy + z * sy
    z1 = -x * sy + z * cy
    y1 = y * cp - z1 * sp
    z1 = y * sp + z1 * cp
    return x1, y1, z1


def turn_matrix(yaw: float, pitch: float) -> np.ndarray:
    """`_turn3` — the shape's yaw about y, then pitch — as a 3×3
    (column vectors), so what is turned on the GPU (a point cloud)
    turns exactly as the shape's vertices do on the CPU."""
    e = np.eye(3)
    x1, y1, z1 = _turn3(e[0], e[1], e[2], yaw, pitch)
    return np.stack([x1, y1, z1])


def view_depth(V: np.ndarray, ang, yaw: float, pitch: float, d4: float = 2.6) -> np.ndarray:
    """How near each vertex is to the viewer, nearer larger: z after the
    4D divide and the shape's yaw and pitch, the depth the 3D divide
    reads. What a 3D shape's depth cue reads, as a 4D shape's reads w
    (the depth the 4D divide reads)."""
    x, y, z, _, _ = _to3(V, ang, d4)
    return _turn3(x, y, z, yaw, pitch)[2]


def project_h(
    V: np.ndarray, ang, yaw: float, pitch: float,
    d4: float = 2.6, w: int = 1200, h: int = 800,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """The one transform: project()'s (px, py, pd) plus the combined
    homogeneous divisor per vertex.

    The 4D→3D and 3D→2D steps are each perspective divides; restricted to a
    planar face their composition is one projective map, so the product of
    the two divisors is exactly the w that makes GPU attribute interpolation
    perspective-correct across that face.
    """
    x, y, z, v, div4 = _to3(V, ang, d4)
    x1, y1, z1 = _turn3(x, y, z, yaw, pitch)
    div3 = CAM3 - z1 * 0.9
    k2 = CAM3 / div3
    scale = min(w, h) * 0.30
    px = w / 2 + x1 * k2 * scale
    py = h / 2 - y1 * k2 * scale
    return px, py, v[:, 3].copy(), div4 * div3


# ------------------------------------------------------------ the camera path
#
# The renderer's path is not project_h: the CPU takes a
# vertex to 3D (`model_points`: rotate4, the 4D divide, the turn of the
# shape's pose) and the GPU takes it on to the clip through two 4×4s — the
# rest of the shape's world pose (`posed_model`: its scale about the world
# origin, its position and the world's offset on it) and the scene's camera (`eye_matrix`:
# a perspective camera at its pose, `camera.<n>`). The default camera IS project_h's
# 3D divide: CAM3 − 0.9·z1 is an eye at CAM3 / 0.9 on +z looking at the
# origin, and min(w, h)·SCALE px per unit at the origin is a field of view
# across the shorter side with tan(fov / 2) = 1 / (2·SCALE·distance). With
# the default eye and the identity pose, `eye_project` lands every vertex
# where project_h puts it (tests/render/test_camera_and_pose.py: within a millionth of a
# pixel in float64, and the float32 the GPU sees well inside half a pixel);
# project / project_h stay the parity oracle.

SCALE = 0.30                         # project_h's px per unit at the origin, × min(w, h)
EYE_DISTANCE = CAM3 / 0.9            # world units from the eye to the origin
EYE_FOV = math.degrees(2.0 * math.atan(1.0 / (2.0 * SCALE * EYE_DISTANCE)))   # ≈ 47.6°
EYE_NEAR = 0.05                      # the eye's clip planes, world units: depth for
EYE_FAR = 1000.0                     # the scene's depth test, nothing the picture shows
# a preset/2 file's shape.1.position is in logical px; through the default eye a
# px at the origin is min(w, h)·SCALE of a unit, and the reference screen
# is the 1080p render cap (the projector the party runs on): 324 px a unit
PAN_REF_PX = SCALE * 1080.0


def model_points(V: np.ndarray, ang, yaw: float, pitch: float, d4: float = 2.6):
    """The CPU's half of the camera path: (P, div4, w) — P (n, 3) the
    vertices after the 4D tumble, the 4D divide and the yaw/pitch
    turntable (x right, y up, z toward the eye), in the shape's own units
    (the unit circumradius), before shape.1.scale/pan; div4 the 4D divisor,
    which the face shader multiplies into its clip w so the faces' uv
    stays perspective-correct across the 4D divide as well; w the rotated
    4D w, project_h's pd (the depth cue)."""
    x, y, z, v, div4 = _to3(V, ang, d4)
    x1, y1, z1 = _turn3(x, y, z, yaw, pitch)
    return np.stack([x1, y1, z1], axis=1), div4, v[:, 3].copy()


def turned_depth(i: int, P: np.ndarray, pd: np.ndarray, offset=None,
                 back=None) -> np.ndarray:
    """`shape_model`'s depth cue `pd` for shape i with the world's offset (a 4×4,
    `world.aligned`; None the identity) turning it, seen by a
    camera whose back axis is `back` (a world direction, `camera_axes`; None
    the default camera's +z): a 3D shape's vertices (each 3D layer's, in a
    scene) cue and sort on their depth toward that camera after the
    offset's turn — what `view_depth` reads, turned; a 4D shape's stays its
    w. The offset's move, and the shape's scale and position, shift or
    scale every depth alike and are left out."""
    g = geom(i)
    if back is None:
        axis = np.asarray(offset, dtype=np.float64)[2, :3]
    else:
        axis = np.asarray(back, dtype=np.float64)
        if offset is not None:
            axis = np.asarray(offset, dtype=np.float64)[:3, :3].T @ axis
    z = np.asarray(P, dtype=np.float64) @ axis
    out = np.array(pd, dtype=np.float64, copy=True)
    for a, b, j, _ in g.get("layers") or [(0, g["n"], i, 1.0)]:
        if is_3d(j):
            out[a:b] = z[a:b]
    return out


def posed_model(pose=None, offset=None) -> np.ndarray:
    """A geometry's world transform as the scene pass takes it, 4×4 (column
    vectors), from its pose (a `world.Pose`; None the identity): scale
    about the world origin, then move to its position — not its turn, which
    the CPU has already given the points (`model_points`, the pose's
    orientation read as `yaw` and `pitch`) — then `offset`, the world's
    offset on it in the world's axes about its position (a 4×4,
    `world.aligned`; None nothing). With no offset the matrix is the
    pose's scale and position alone, exactly."""
    m = np.eye(4)
    if pose is not None:
        m[0, 0] = m[1, 1] = m[2, 2] = float(pose.scale)
        m[:3, 3] = np.asarray(pose.position, dtype=np.float64)[:3]
    return m if offset is None else m @ np.asarray(offset, dtype=np.float64)


def eye_matrix(w: float, h: float, pose=None, fov: float = EYE_FOV,
               near: float = EYE_NEAR, far: float = EYE_FAR) -> np.ndarray:
    """A camera's view-projection, 4×4 (column vectors): the camera at
    `pose` (a 3D `world.Pose`: where it stands, `position`, and its
    orientation, `rotation4`, looking down its own −z, y up; None the default
    camera, `EYE_DISTANCE` on +z looking at the world origin) and its
    projection, `fov` degrees across the shorter side of a (w, h) picture
    (the longer side sees more), OpenGL clip space. The default camera is
    project_h's divide (module comment)."""
    f = 1.0 / math.tan(math.radians(fov) / 2.0)
    aspect = max(float(w), 1e-6) / max(float(h), 1e-6)
    p = np.zeros((4, 4))
    if aspect >= 1.0:
        p[0, 0], p[1, 1] = f / aspect, f
    else:
        p[0, 0], p[1, 1] = f, f * aspect
    p[2, 2] = (far + near) / (near - far)
    p[2, 3] = 2.0 * far * near / (near - far)
    p[3, 2] = -1.0
    view = np.eye(4)
    if pose is None:
        view[2, 3] = -EYE_DISTANCE
    else:
        back = np.asarray(pose.rotation4())[:3, :3].T     # the world into the camera's frame
        view[:3, :3] = back
        view[:3, 3] = -(back @ np.asarray(pose.position, dtype=np.float64)[:3])
    return p @ view


def eye_project(V: np.ndarray, ang, yaw: float, pitch: float, d4: float = 2.6,
                w: int = 1200, h: int = 800, *, place=None,
                fov: float = EYE_FOV, pose=None,
                dtype=np.float64, offset=None) -> tuple[np.ndarray, np.ndarray]:
    """(px, py) in logical pixels, y down, through a camera (`fov`, `pose`): what
    the scene's vertex shader computes (`render.FACE_VS`, `LINE_VS`), on
    the CPU, the points turned by `yaw` and `pitch` and placed by `place`
    (the shape's `world.Pose`: its scale and position, `posed_model`; None
    the identity) and `offset` (the world's offset on it, `world.aligned`).
    `pose` and `fov` are the camera's. `dtype=np.float32` does the GPU's
    arithmetic (positions and the matrix in float32). With the default eye
    and no place it is project_h's (px, py)."""
    P, _, _ = model_points(V, ang, yaw, pitch, d4)
    mvp = (eye_matrix(w, h, pose, fov) @ posed_model(place, offset)).astype(dtype)
    q = np.concatenate([P, np.ones((len(P), 1))], axis=1).astype(dtype)
    c = q @ mvp.T
    nx, ny = c[:, 0] / c[:, 3], c[:, 1] / c[:, 3]
    return (w / 2 + nx * (w / 2)).astype(np.float64), (h / 2 - ny * (h / 2)).astype(np.float64)


def px_per_unit(w: float, h: float, fov: float = EYE_FOV,
                distance: float = EYE_DISTANCE) -> float:
    """Logical px a world unit spans at the world origin (depth 0) through
    the eye: what a pan moves the shape's centre by on screen. The default
    eye's is project_h's min(w, h)·SCALE."""
    return min(float(w), float(h)) / 2.0 / math.tan(math.radians(fov) / 2.0) / float(distance)


def camera_axes(pose=None) -> tuple[np.ndarray, np.ndarray]:
    """Where a camera stands and how it is turned: (its position (3,), the
    3×3 whose columns are its right, up and back axes in the world). It
    looks down its own −z, so the back axis points from what it sees toward
    it. `pose` a 3D `world.Pose`; None the default camera (`EYE_DISTANCE` on
    +z, unturned: the identity's axes)."""
    if pose is None:
        return np.array([0.0, 0.0, EYE_DISTANCE]), np.eye(3)
    return (np.asarray(pose.position, dtype=np.float64)[:3].copy(),
            np.asarray(pose.rotation4(), dtype=np.float64)[:3, :3].copy())


def origin_depth(pose=None) -> float:
    """How far in front of a camera at `pose` (`camera_axes`) the world
    origin is, along its view axis: an orbit's distance for a camera that
    orbits the origin, `EYE_DISTANCE` for the default one. Never below
    `EYE_NEAR` (a camera level with the origin, or past it)."""
    at, axes = camera_axes(pose)
    return max(float(at @ axes[:, 2]), EYE_NEAR)


def camera_px_per_unit(w: float, h: float, pose=None, fov: float = EYE_FOV) -> float:
    """`px_per_unit` through a camera at `pose` and `fov` (`camera_axes`):
    logical px a world unit spans at the world origin's depth before it
    (`origin_depth`). The default camera's is `px_per_unit`'s, bit for bit."""
    return px_per_unit(w, h, fov, origin_depth(pose))


def pan_px_to_world(px: float) -> float:
    """A preset/2 file's shape.1.position (logical px) in world units, through
    the default eye at the reference screen (`PAN_REF_PX`): the shape's
    centre lands where it did on that screen."""
    return float(px) / PAN_REF_PX
@functools.cache
def spin_keys(i: int) -> tuple[tuple[float, bool], ...]:
    """The ways shape i is drawn, as the spin keeps a turn for each
    (`view.ShapeState.spins`): (the fraction of the shape's turn, whether
    the part is 3D) — one shape's (1.0, 3D or not), a compound shape's one
    per distinct layer (its `Layer.spin`, its shape's dims)."""
    layers = SHAPES[i].layers
    if not layers:
        return ((1.0, is_3d(i)),)
    return tuple(dict.fromkeys((float(L.spin), is_3d(shape_index(L.shape))) for L in layers))


def turned_points(V: np.ndarray, spin, turn=None, d4: float = 2.6):
    """`model_points` by matrices: (P, div4, w) — `V` turned by the 4×4
    `spin` (column vectors), divided down to 3D by the 4D eye at `d4`, then
    turned by the 3×3 `turn` (the pose's orientation; None none)."""
    v = np.asarray(V, dtype=np.float64) @ np.asarray(spin, dtype=np.float64).T
    div4 = d4 - v[:, 3]
    k = d4 / div4
    P = v[:, :3] * k[:, None]
    if turn is not None:
        P = P @ np.asarray(turn, dtype=np.float64).T
    return P, div4, v[:, 3].copy()


def _parts(i: int):
    g = geom(i)
    for a, b, j, f in g.get("layers") or [(0, g["n"], i, 1.0)]:
        yield a, b, j, f, (g["V"][a:b] if "layers" in g else g["V"])


def shape_model(i: int, spin, turn=None, d4: float = 2.6
                ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """What the renderer draws shape i at, on the camera path: (P, div4, pd)
    as `turned_points` gives them, each part turned by `spin(f, flat)` (a
    4×4: the shape's spin for the fraction `f` of its turn a compound
    shape's layer takes, `flat` a 3D part: `view.ShapeState.spin_matrix`)
    and then by `turn`, the pose's orientation (3×3; None none). pd is the
    depth cue: w for a 4D part; for a 3D part, whose w is 0 at every turn,
    its depth toward the viewer (z after the turn, so a shape turned round
    never puts the far side on top)."""
    g = geom(i)
    n = g["n"]
    P, div4, pd = np.empty((n, 3)), np.empty(n), np.empty(n)
    for a, b, j, f, V in _parts(i):
        Pj, dj, wj = turned_points(V, spin(f, is_3d(j)), turn, d4)
        if is_3d(j):
            wj = Pj[:, 2].copy()
        if "layers" not in g:
            return Pj, dj, wj
        P[a:b], div4[a:b], pd[a:b] = Pj, dj, wj
    return P, div4, pd


def shape_screen(i: int, spin, turn=None, d4: float = 2.6, w: int = 1200, h: int = 800
               ) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """`shape_model` through project_h's 3D divide: (px, py, pd, wc) in
    logical pixels of a (w, h) picture, wc the two divisors' product."""
    P, div4, pd = shape_model(i, spin, turn, d4)
    div3 = CAM3 - P[:, 2] * 0.9
    k2 = CAM3 / div3
    scale = min(w, h) * 0.30
    return w / 2 + P[:, 0] * k2 * scale, h / 2 - P[:, 1] * k2 * scale, pd, div4 * div3


def angles_spin(ang):
    """A `shape_model` spin of plane angles `ang`: every part at
    `rot_matrix` of its fraction of them, a 3D part's W planes left out
    (`drawn_angles`) — the angle form's turn, for tools and tests that pose
    a shape by angles."""
    return lambda f, flat: rot_matrix([float(a) * f for a in
                                       (list(ang[:3]) + [0.0] * 3 if flat else ang)])


# ----------------------------------------------------------- volume ratio
#
# How much volume a shape keeps on screen: the projected 3D cloud's
# smallest singular value over its largest (centred). 1 is a ball, 0 a
# plane or a line. tools/turntable.py sweeps it through the W planes,
# tests/render/test_shapes.py gates the 4D shapes on it.

# the floor a 4D shape keeps through a full turn of each W plane. The 18
# polytopes' worst case — from rest and from generic poses, which 2000
# random poses of all six planes never undercut — is the cubic pyramid's
# 0.30; then the 4,8-duoprism 0.53, the dodecahedral prism 0.64, the
# tesseract 0.94, the Clifford torus 0.97, the 24-cell 1.00. The floor is
# half the worst case. A 3D shape is not swept: the W planes leave it as
# it is.
VOLUME_FLOOR = 0.15
# a pose with every plane turned, for sweeps that are not from rest
GENERIC_POSE = (0.3, 0.7, 1.1, 0.5, 0.9, 1.3)


def volume_ratio(P: np.ndarray) -> float:
    """Smallest over largest singular value of the centred point cloud P."""
    P = np.asarray(P, dtype=np.float64)
    s = np.linalg.svd(P - P.mean(axis=0), compute_uv=False)
    return float(s[-1] / s[0]) if s[0] > 0 else 0.0


def edge_on_share(V: np.ndarray, P: np.ndarray, tris: np.ndarray) -> float:
    """The share of a shape's face area the 4D→3D projection turns
    edge-on: faces drawn at under a tenth of their true (4D) area. The
    second gate beside the volume ratio — it catches a cloud whose volume
    passes while its faces still read as a sheet (tools/turntable.py).
    V the 4D vertices, P their 3D projection, tris the face triangles'
    (T, 3) vertex indices."""
    def area(X):
        a, b = X[tris[:, 1]] - X[tris[:, 0]], X[tris[:, 2]] - X[tris[:, 0]]
        aa, bb, ab = (a * a).sum(1), (b * b).sum(1), (a * b).sum(1)
        return 0.5 * np.sqrt(np.maximum(aa * bb - ab * ab, 0.0))

    true = area(V)
    total = true.sum()
    return float(true[area(P) < 0.1 * true].sum() / total) if total > 0 else 0.0


def _sweep(i: int, plane: str, steps: int, pose, d4: float, measure) -> np.ndarray:
    p = PLANE_NAMES.index(plane)
    V = geom(i)["V"]
    base = [0.0] * 6 if pose is None else [float(a) for a in pose]
    out = np.empty(steps)
    for k in range(steps):
        ang = list(base)
        ang[p] = 2 * math.pi * k / steps
        out[k] = measure(V, project3(V, drawn_angles(i, ang), d4))
    return out


def sweep_ratios(i: int, plane: str, steps: int = 72, pose=None,
                 d4: float = 2.6) -> np.ndarray:
    """volume_ratio of shape i at each of `steps` angles round one full
    turn of `plane`, the other planes held at `pose` (0 when None). Drawn
    as the renderer draws it, through drawn_angles."""
    return _sweep(i, plane, steps, pose, d4, lambda V, P: volume_ratio(P))


def sweep_edge_on(i: int, plane: str, steps: int = 72, pose=None,
                  d4: float = 2.6) -> np.ndarray:
    """edge_on_share of shape i round one turn of `plane`, as sweep_ratios."""
    tris = face_triangles(i)[:, :3]
    return _sweep(i, plane, steps, pose, d4, lambda V, P: edge_on_share(V, P, tris))
