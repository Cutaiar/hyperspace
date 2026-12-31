"""The compatible-mesh morph (`morphpath`): two convex 3D shapes, each seen
from its centre on the unit sphere, overlaid into one mesh that is both
(Kent, Carlson and Parent's merged topology): every vertex of either, and
a vertex where an edge of one crosses an edge of the other. Each of the
merged mesh's vertices sits on both shapes' surfaces (where the ray from
the centre through it leaves each), and slides in a straight line from
one to the other; the first shape's edges fade out as the second's fade
in, so each end is its shape exactly."""

from __future__ import annotations

import itertools

import numpy as np

from .geometry import face_triangles, geom

MOST = 60000     # edge pairs to test for crossings past which there is no path
_EPS = 1e-9


def _unit(x: np.ndarray) -> np.ndarray:
    return x / np.linalg.norm(x, axis=-1, keepdims=True)


def planes(V: np.ndarray, tris: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The outward planes (normals, offsets) of a body's triangles `tris`
    (T × ≥3, corners of `V` first), the centre inside."""
    a, b, c = V[tris[:, 0]], V[tris[:, 1]], V[tris[:, 2]]
    n = np.cross(b - a, c - a)
    keep = np.linalg.norm(n, axis=1) > 1e-12
    n, a = _unit(n[keep]), a[keep]
    d = np.einsum("ij,ij->i", n, a)
    flip = d < 0
    n[flip] *= -1
    d[flip] *= -1
    return n, d


def raycast(U: np.ndarray, n: np.ndarray, d: np.ndarray) -> np.ndarray:
    """Where the ray from the centre along each row of `U` leaves the
    convex body of planes (`n`, `d`)."""
    nu = U @ n.T
    pos = nu > 1e-12
    t = np.where(pos, d[None, :] / np.where(pos, nu, 1.0), np.inf)
    return U * t.min(axis=1)[:, None]


def _convex(V: np.ndarray, i: int) -> tuple[np.ndarray, np.ndarray] | None:
    """Shape i's planes if it is a convex body round its centre, else None."""
    T = face_triangles(i)
    if not len(T):
        return None
    n, d = planes(V, np.asarray(T, dtype=np.int64))
    if not len(d) or d.min() < 1e-6 or (V @ n.T - d[None, :]).max() > 1e-6:
        return None
    return n, d


def merged(VA, EA, VB, EB):
    """The merged mesh of two shapes round the centre: (U, the merged
    vertices on the unit sphere; sub, its edges as rows (i, j, owner), the
    owner 0 for a piece of an edge of the first shape, 1 of the second;
    kind, each vertex's: 0 the first's, 1 the second's, 2 a crossing, 3 both
    shapes')."""
    U = list(_unit(VA))
    ib = []
    for u in _unit(VB):
        dots = np.asarray(U) @ u
        k = int(dots.argmax())
        if dots[k] > 1 - 1e-9:
            ib.append(k)
        else:
            U.append(u)
            ib.append(len(U) - 1)
    ea = [(int(p), int(q)) for p, q in EA]
    eb = [(ib[p], ib[q]) for p, q in EB]
    splits: dict[tuple[int, int], list[int]] = {}

    def find_or_add(x):
        dots = np.asarray(U) @ x
        k = int(dots.argmax())
        if dots[k] > 1 - 1e-9:
            return k
        U.append(x)
        return len(U) - 1

    if ea and eb:
        # every crossing at once: the line where the two edges' great
        # circles meet, either way along it, strictly inside both arcs
        Uv = np.asarray(U)
        PA, QA = Uv[[p for p, _ in ea]], Uv[[q for _, q in ea]]
        PB, QB = Uv[[r for r, _ in eb]], Uv[[t for _, t in eb]]
        n1, n2 = np.cross(PA, QA), np.cross(PB, QB)
        dx = np.cross(n1[:, None], n2[None, :])
        ln = np.linalg.norm(dx, axis=2)
        dx = dx / np.maximum(ln, 1e-300)[..., None]
        ia_ = np.array(ea)
        ib_ = np.array(eb)
        touch = ((ia_[:, None, 0, None] == ib_[None, :, :]).any(-1)
                 | (ia_[:, None, 1, None] == ib_[None, :, :]).any(-1))
        ok = (ln > 1e-12) & ~touch

        def side(x, P, Q, n, ax):
            l = np.einsum("...k,...k->...", np.cross(np.expand_dims(P, ax), x),
                          np.expand_dims(n, ax))
            r = np.einsum("...k,...k->...", np.cross(x, np.expand_dims(Q, ax)),
                          np.expand_dims(n, ax))
            return np.minimum(l, r)

        for sign in (1.0, -1.0):
            x = dx * sign
            sa, sb = side(x, PA, QA, n1, 1), side(x, PB, QB, n2, 0)
            hit = ok & (sa > -_EPS) & (sb > -_EPS)
            for ai, bi in zip(*np.nonzero(hit), strict=True):
                k = find_or_add(x[ai, bi])
                if sa[ai, bi] > _EPS:
                    splits.setdefault((0, int(ai)), []).append(k)
                if sb[ai, bi] > _EPS:
                    splits.setdefault((1, int(bi)), []).append(k)
    Ua = np.asarray(U)
    sub = []
    for who, edges in ((0, ea), (1, eb)):
        for e, (p, q) in enumerate(edges):
            ks = sorted(set(splits.get((who, e), [])),
                        key=lambda k: float(np.arccos(np.clip(Ua[k] @ Ua[p], -1, 1))))
            chain = [p, *ks, q]
            sub += [(x, y, who) for x, y in itertools.pairwise(chain)]
    kind = np.full(len(Ua), 2)
    kind[:len(VA)] = 0
    ibs = np.asarray(ib, dtype=np.int64)
    kind[ibs] = np.where(ibs < len(VA), 3, 1)
    return Ua, np.asarray(sub, dtype=np.int64).reshape(-1, 3), kind


def path(a: int, b: int):
    """(at, flat, span) for `morphpath.Path`, or None: a 4D pair, a shape
    that is not a convex body round its centre, or too many edge pairs."""
    ga, gb = geom(a), geom(b)
    VA = np.asarray(ga["V"], dtype=np.float64)
    VB = np.asarray(gb["V"], dtype=np.float64)
    if np.abs(VA[:, 3]).max() > 1e-9 or np.abs(VB[:, 3]).max() > 1e-9:
        return None
    EA = np.asarray(ga["E"], dtype=np.int64).reshape(-1, 2)
    EB = np.asarray(gb["E"], dtype=np.int64).reshape(-1, 2)
    if len(EA) * len(EB) > MOST:
        return None
    A3, B3 = VA[:, :3], VB[:, :3]
    pa, pb = _convex(A3, a), _convex(B3, b)
    if pa is None or pb is None:
        return None
    U, sub, kind = merged(A3, EA, B3, EB)
    XA, XB = raycast(U, *pa), raycast(U, *pb)
    E = sub[:, :2]
    of_b = sub[:, 2].astype(bool)
    show_a = (kind == 0) | (kind == 3)
    show_b = (kind == 1) | (kind == 3)

    def at(u: float):
        s = min(max(u, 0.0), 1.0)
        s = s * s * (3.0 - 2.0 * s)
        X = XA + (XB - XA) * s
        V = np.concatenate([X, np.zeros((len(X), 1))], axis=1)
        fa, fb = min(1.0, 2.0 * (1.0 - s)), min(1.0, 2.0 * s)
        ea = np.where(of_b, fb, fa)
        pv = np.maximum(show_a * (1.0 - s), show_b * s)
        return V, E, ea, pv

    return at, True, 1.5
