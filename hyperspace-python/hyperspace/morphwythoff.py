"""The Wythoff morph (`morphpath`): two shapes of one symmetry family, each
the orbit of one seed point under the family's reflection group (Wythoff's
construction: the seed's distances to the group's mirrors say which shape).
The seed slides in a straight line from one shape's to the other's, and
the group carries it to every copy, one edge for each copy and mirror, so
every step of the way is a uniform shape of the family and the edges never
part: a cube truncates through the cuboctahedron into an octahedron.

A catalog shape is found in a family by its counts and its distances, then
fitted to the catalog's coordinates by one turn; where the two turns
differ, the shape turns between them on the way."""

from __future__ import annotations

import itertools
from functools import cache

import numpy as np

from .geometry import geom, is_3d

PHI = (1 + 5 ** 0.5) / 2


def _a4_roots() -> np.ndarray:
    # [3,3,3]: e_i − e_(i+1) in 5D, written in a basis of the hyperplane
    # the coordinates sum to 0 in
    R5 = np.eye(5)[:4] - np.eye(5)[1:]
    Q = np.linalg.qr(np.vstack([np.ones(5), np.eye(5)[:4]]).T)[0][:, 1:].T
    return R5 @ Q.T


# each family's simple roots, in the order of its Coxeter diagram
ROOTS = {
    "[3,3]": np.array([[1.0, -1, 0], [0, 1, -1], [0, 1, 1]]),
    "[4,3]": np.array([[0, 0, 1.0], [0, 1, -1], [1, -1, 0]]),
    "[5,3]": np.array([[1.0, 0, 0], [-PHI / 2, 0.5, -1 / (2 * PHI)], [0, -1.0, 0]]),
    "[3,3,3]": _a4_roots(),
    "[4,3,3]": np.array([[0, 0, 0, 1.0], [0, 0, 1, -1], [0, 1, -1, 0], [1, -1, 0, 0]]),
}
_TOL = 1e-4


class Family:
    """A reflection group: its elements (`els`, |G| × d × d), one edge slot
    for each element and mirror (`E`, the pairs g, g·s), and the seed of a
    ring (`seed`)."""

    def __init__(self, name: str):
        R = ROOTS[name].astype(np.float64)
        R = R / np.linalg.norm(R, axis=1, keepdims=True)
        self.name, self.d = name, R.shape[1]
        self.Wu = np.linalg.inv(R).T
        gens = [np.eye(self.d) - 2 * np.outer(r, r) for r in R]

        def key(M):
            return tuple(np.round(M, 6).ravel())

        els, idx = [np.eye(self.d)], {key(np.eye(self.d)): 0}
        k = 0
        while k < len(els):
            for G in gens:
                M = els[k] @ G
                kk = key(M)
                if kk not in idx:
                    idx[kk] = len(els)
                    els.append(M)
            k += 1
        self.els = np.array(els)
        E = []
        for g, M in enumerate(els):
            for G in gens:
                h = idx[key(M @ G)]
                if g < h:
                    E.append((g, h))
        self.E = np.array(E, dtype=np.int64)

    def seed(self, ring) -> np.ndarray:
        """The seed at distances `ring` from the mirrors, unit length."""
        v = np.asarray(ring, dtype=np.float64) @ self.Wu
        return v / np.linalg.norm(v)

    def points(self, v: np.ndarray) -> np.ndarray:
        """Every copy of seed `v`, one row an element."""
        return self.els @ v


@cache
def family(name: str) -> Family:
    return Family(name)


def _distinct(U: np.ndarray, E: np.ndarray):
    """The distinct points of `U` and the edges between distinct points."""
    _, first, lab = np.unique(np.round(U, 5), axis=0, return_index=True, return_inverse=True)
    lab = lab.ravel()
    order = np.argsort(first)
    rank = np.empty_like(order)
    rank[order] = np.arange(len(order))
    pts = U[np.sort(first)]
    e = rank[lab[E]]
    e = np.sort(e[e[:, 0] != e[:, 1]], axis=1)
    return pts, np.unique(e, axis=0) if len(e) else e.reshape(0, 2)


def _spread(X: np.ndarray) -> np.ndarray:
    D = np.linalg.norm(X[:, None] - X[None], axis=2)
    return np.sort(D.ravel()) / max(float(D.max()), 1e-12)


def _same_set(X: np.ndarray, Y: np.ndarray) -> bool:
    if len(X) != len(Y):
        return False
    D = np.linalg.norm(X[:, None] - Y[None], axis=2)
    return bool(D.min(axis=1).max() < _TOL and D.min(axis=0).max() < _TOL)


def _same_edges(X: np.ndarray, EX: np.ndarray, V: np.ndarray, EV: np.ndarray) -> bool:
    """Whether edges `EX` on points `X` are edges `EV` on the same points `V`."""
    to = np.linalg.norm(X[:, None] - V[None], axis=2).argmin(axis=1)
    a = {tuple(sorted(e)) for e in to[np.asarray(EX)].tolist()}
    b = {tuple(sorted(e)) for e in np.asarray(EV).reshape(-1, 2).tolist()}
    return a == b


def _fit(U: np.ndarray, V: np.ndarray) -> np.ndarray | None:
    """A turn M (orthogonal, rows) with U @ M the same set of points as V,
    both one size: V[0] taken as U[0]'s image (the shapes are vertex-
    transitive), then a basis of U's nearest points matched among V's
    points at the same distances, each candidate checked whole."""
    d = U.shape[1]
    du = np.linalg.norm(U - U[0], axis=1)
    basis = [0]
    for j in np.argsort(du, kind="stable")[1:]:
        if np.linalg.matrix_rank(U[basis + [int(j)]], tol=1e-6) == len(basis) + 1:
            basis.append(int(j))
        if len(basis) == d:
            break
    if len(basis) < d:
        return None
    Ub = U[basis]

    def grow(chosen: list[int]):
        k = len(chosen)
        if k == d:
            Vb = V[chosen]
            W, _, Zt = np.linalg.svd(Ub.T @ Vb)
            M = W @ Zt
            if np.abs(Ub @ M - Vb).max() < _TOL and _same_set(U @ M, V):
                return M
            return None
        want = np.linalg.norm(Ub[:k] - Ub[k], axis=1)
        have = np.linalg.norm(V[chosen][:, None] - V[None], axis=2)
        for j in np.flatnonzero((np.abs(have - want[:, None]) < _TOL).all(axis=0)):
            if int(j) in chosen:
                continue
            got = grow(chosen + [int(j)])
            if got is not None:
                return got
        return None

    return grow([0])


@cache
def place(i: int) -> tuple:
    """Shape i's places in the families: (family, ring, turn, radius) for
    each family and ring whose orbit is shape i, fitted to its catalog
    coordinates. Empty for a shape no family makes."""
    g = geom(i)
    d = 3 if is_3d(i) else 4
    V = np.asarray(g["V"], dtype=np.float64)[:, :d]
    r = float(np.linalg.norm(V, axis=1).max())
    if r < 1e-9 or np.ptp(np.linalg.norm(V, axis=1)) > 1e-6 * r:
        return ()
    Vn = V / r
    sv = None
    out = []
    for name, R in ROOTS.items():
        if R.shape[1] != d:
            continue
        F = family(name)
        for ring in itertools.product((0, 1), repeat=d):
            if not any(ring):
                continue
            U, E = _distinct(F.points(F.seed(ring)), F.E)
            if len(U) != g["n"] or len(E) != g["m"]:
                continue
            sv = _spread(Vn) if sv is None else sv
            if not np.allclose(_spread(U), sv, atol=1e-4):
                continue
            M = _fit(U, Vn)
            if M is not None and _same_edges(U @ M, E, Vn, np.asarray(g["E"])):
                out.append((name, ring, M, r))
    return tuple(out)


def _power(R: np.ndarray):
    """t ↦ R^t for a turn R (orthogonal, det +1): its eigen-angles each
    scaled by t, the shortest way round."""
    w, P = np.linalg.eig(R)
    Pi = np.linalg.inv(P)
    ang = np.angle(w)
    return lambda t: np.real((P * np.exp(1j * ang * t)) @ Pi)


def path(a: int, b: int):
    """(at, flat, span) for `morphpath.Path`, or None: no family makes both
    shapes. Where the catalog holds the two at turns the family does not
    relate, the shape turns from one to the other on the way, by the
    smallest turn there is."""
    for fa, ra, Ma, rad_a in place(a):
        for fb, rb, Mb, rad_b in place(b):
            if fa != fb:
                continue
            F = family(fa)
            # the same orbit under any element: the one leaving the least turn
            T = np.einsum("ij,gjk,kl->gil", Ma.T, F.els, Mb)
            det = np.linalg.det(T)
            tr = np.where(det > 0, np.trace(T, axis1=1, axis2=2), -np.inf)
            R = T[int(tr.argmax())]
            return _walk(F, F.seed(ra) * rad_a, F.seed(rb) * rad_b, Ma, _power(R),
                         is_3d(a))
    return None


def _walk(F: Family, va: np.ndarray, vb: np.ndarray, M: np.ndarray, turn, flat: bool):
    """The seed's slide from `va` to `vb`: at each step every copy, turned by
    `M` onto the first shape and by `turn` of the step toward the second,
    each distinct point and edge drawn once (copies that meet weigh 0, as
    does an edge of length 0)."""
    n = len(F.els)
    E = F.E
    pad = np.zeros((n, 4 - F.d))

    def at(u: float):
        s = min(max(u, 0.0), 1.0)
        s = s * s * (3.0 - 2.0 * s)
        X = F.points(va + (vb - va) * s) @ M @ turn(s)
        _, first, lab = np.unique(np.round(X, 5), axis=0, return_index=True,
                                  return_inverse=True)
        lab = lab.ravel()
        pa = np.zeros(n)
        pa[first] = 1.0
        le = np.sort(lab[E], axis=1)
        ea = np.zeros(len(E))
        live = le[:, 0] != le[:, 1]
        _, ef = np.unique(le[live], axis=0, return_index=True)
        ea[np.flatnonzero(live)[ef]] = 1.0
        return np.concatenate([X, pad], axis=1), E, ea, pa

    return at, flat, 1.0
