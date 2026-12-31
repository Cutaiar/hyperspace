"""The vertices morph's points: a swarm that carries a shape node from one
shape to the next and keeps every point it has.

Each point is one particle with its own place (`X`, and its 4D divisor
`W` and depth cue `D`), chasing a row of the shape the node shows now. A
change of shape (`Swarm.retarget`) hands the rows of the new shape to the
particles already there, nearest first (`match`): a particle keeps
moving from where it is, so a change mid-flight bends its path and never
restarts it. A row with no particle left over gets a new one split off the
nearest particle (a progressive mesh's vertex split grows a vertex out of
one); a particle with no row left merges into the nearest row and fades
out (an edge collapse). The new shape's edges join its rows' particles
from the first frame, so its wireframe grows out of the old one whole; the
old shape's edges stay on their particles and fade.

Every particle eases toward its row by a fixed fraction of the way left
each moment (`step`: an exponential approach with time constant `tau`,
each particle a little faster or slower than the rest), the same
ease-out wherever it starts. What decays is its offset from its row
(`O`), not its place, and the row is where the shape is drawn this frame
(`geometry.shape_model`, spin and all, which the caller hands in): a
turning shape carries the swarm round with it and never leaves it
trailing behind.

Imports nothing of the package's.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

# how much faster or slower than the rest a particle may chase its row (×
# 1 ± this), so the swarm moves as a swarm and not as one rigid sheet
RATE_SPREAD = 0.25
# below this weight a fading particle or the old edges are gone
GONE = 0.01
# a swarm is settled once every particle is within this of its row (× the
# shape's own size)
SETTLED = 2e-3
# the most entries `distances` works on at once (a block of rows)
_BLOCK = 1 << 15


def distances(A: np.ndarray, B: np.ndarray) -> np.ndarray:
    """Every row of `A` (n × 3)'s distance to every row of `B` (m × 3),
    n × m, each the square root of its squared differences summed x, y, z
    in that order: bit for bit `np.linalg.norm(A[:, None] - B[None], axis=2)`
    without the n × m × 3 array between, a block of rows at a time so the
    work stays in cache."""
    A = np.asarray(A, dtype=np.float64).reshape(-1, 3)
    B = np.asarray(B, dtype=np.float64).reshape(-1, 3)
    n, m = len(A), len(B)
    D = np.empty((n, m))
    step = max(1, _BLOCK // max(m, 1))
    d = np.empty((min(step, n), m))
    for r in range(0, n, step):
        out, tmp = D[r:r + step], d[:min(step, n - r)]
        np.subtract.outer(A[r:r + step, 0], B[:, 0], out=out)
        np.multiply(out, out, out=out)
        for k in (1, 2):
            np.subtract.outer(A[r:r + step, k], B[:, k], out=tmp)
            np.multiply(tmp, tmp, out=tmp)
            out += tmp
        np.sqrt(out, out=out)
    return D


def match(A: np.ndarray, B: np.ndarray, D: np.ndarray | None = None
          ) -> tuple[np.ndarray, np.ndarray]:
    """A one-to-one matching of the rows of `A` (n × 3) with the rows of
    `B` (m × 3), min(n, m) pairs (rows of A, rows of B), short pairs
    first: each round every free row of A takes its nearest free row of B,
    and a row of B wanted by several goes to the nearest of them. A greedy
    match, so not the least total distance an optimal assignment (the
    Hungarian method) would find, but each pair is a near one. `D`: the
    rows' `distances`, if already at hand (read, never written).

    Ties go to the lower index, a row of B to the nearer row of A; the
    pairs come round by round, each round's in order of its rows of B.
    Only a row of A whose nearest row of B was taken last round looks
    again, along the free columns of its own row of `D`, so the work after
    the first round is a small share of one pass over `D`, not a pass each
    round."""
    D = distances(A, B) if D is None else np.asarray(D, dtype=np.float64)
    n, m = D.shape
    if not n or not m:
        return np.zeros(0, np.int64), np.zeros(0, np.int64)
    free_a = np.ones(n, bool)
    taken = np.zeros(m, bool)
    near = D.argmin(axis=1)
    dist = D[np.arange(n), near]
    look = np.zeros(0, np.int64)
    ia: list[np.ndarray] = []
    ib: list[np.ndarray] = []
    left = min(n, m)
    while left:
        if len(look):
            fb = np.flatnonzero(~taken)
            R = D[np.ix_(look, fb)]
            k = R.argmin(axis=1)
            near[look] = fb[k]
            dist[look] = R[np.arange(len(look)), k]
        fa = np.flatnonzero(free_a)
        order = fa[np.argsort(dist[fa], kind="stable")]
        b, first = np.unique(near[order], return_index=True)
        won = order[first]
        ia.append(won)
        ib.append(b)
        left -= len(won)
        free_a[won] = False
        taken[b] = True
        look = np.flatnonzero(free_a & taken[near])
    return np.concatenate(ia), np.concatenate(ib)



# above this many rows on either side `least_travel` hands over to `match`:
# the assignment's work grows as n²·m, ~30 ms at 600 rows
OPTIMAL_MOST = 600


def _assign(C: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The assignment of least total cost of cost matrix `C` (n × m, n ≤ m):
    (rows, their columns), every row assigned. Shortest augmenting paths
    with potentials (Kuhn–Munkres in the Jonker–Volgenant form), one row
    added a pass, the inner scan over the columns in numpy."""
    n, m = C.shape
    u, v = np.zeros(n + 1), np.zeros(m + 1)
    p, way = np.zeros(m + 1, np.int64), np.zeros(m + 1, np.int64)
    Cp = np.zeros((n + 1, m + 1))
    Cp[1:, 1:] = C
    for i in range(1, n + 1):
        p[0], j0 = i, 0
        minv, used = np.full(m + 1, np.inf), np.zeros(m + 1, bool)
        while True:
            used[j0] = True
            i0 = p[j0]
            cur = Cp[i0] - u[i0] - v
            free = ~used
            free[0] = False
            better = free & (cur < minv)
            minv[better] = cur[better]
            way[better] = j0
            cand = np.where(free, minv, np.inf)
            j1 = int(cand.argmin())
            delta = cand[j1]
            u[p[used]] += delta
            v[used] -= delta
            minv[free] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break
    r = p[1:]
    cols = np.flatnonzero(r > 0)
    return r[cols] - 1, cols


def least_travel(A: np.ndarray, B: np.ndarray, D: np.ndarray | None = None
                 ) -> tuple[np.ndarray, np.ndarray]:
    """`match`'s pairs, min(n, m) of them, chosen for the least total squared
    travel rather than nearest first, so no pair is left a long trip across
    the shape (the optimal assignment). Above `OPTIMAL_MOST` rows on either
    side it is `match`. Pairs come in order of their rows of A."""
    D = distances(A, B) if D is None else np.asarray(D, dtype=np.float64)
    n, m = D.shape
    if not n or not m or max(n, m) > OPTIMAL_MOST:
        return match(A, B, D)
    C = D * D
    if n <= m:
        ia, ib = _assign(C)
    else:
        ib, ia = _assign(C.T)
    o = np.argsort(ia, kind="stable")
    return ia[o].astype(np.int64), ib[o].astype(np.int64)

def _rates(n: int, seed: int) -> np.ndarray:
    return 1.0 + np.random.default_rng(seed).uniform(-RATE_SPREAD, RATE_SPREAD, n)


@dataclass(eq=False)
class Swarm:
    """The particles of one shape node's vertices morph.

    `form`: the shape the rows are of. Per particle: `X` (n × 3), `W`, `D`
    its place as last stepped, and `O`, `OW`, `OD` its offset from its row;
    `alpha` its weight (1 while it holds a row, easing to 0 once
    it has none); `aim` the row it chases; `held` whether that row is its
    own. `own[r]`: the particle holding row r of `form`. `ghost`: the
    edges of the shape left last (`ghost_form`), as pairs of particles, at
    weight `ghost_w`, each the edge `ghost_edges` names of that shape, so
    it keeps its own look as it fades."""

    form: int
    X: np.ndarray
    W: np.ndarray
    D: np.ndarray
    alpha: np.ndarray
    aim: np.ndarray
    held: np.ndarray
    own: np.ndarray
    rate: np.ndarray
    O: np.ndarray
    OW: np.ndarray
    OD: np.ndarray
    ghost: np.ndarray = field(default_factory=lambda: np.zeros((0, 2), np.int64))
    ghost_w: float = 0.0
    ghost_form: int = -1
    ghost_edges: np.ndarray = field(default_factory=lambda: np.zeros(0, np.int64))

    @classmethod
    def at_rest(cls, form: int, P: np.ndarray, w4: np.ndarray, pd: np.ndarray) -> Swarm:
        """A swarm standing as shape `form` stands (`P`, `w4`, `pd`, its rows
        as drawn): one particle on each row."""
        n = len(P)
        rows = np.arange(n)
        return cls(form, np.array(P, dtype=np.float64), np.array(w4, dtype=np.float64),
                   np.array(pd, dtype=np.float64), np.ones(n), rows.copy(),
                   np.ones(n, bool), rows.copy(), _rates(n, form), np.zeros((n, 3)),
                   np.zeros(n), np.zeros(n))

    def retarget(self, form: int, P: np.ndarray, w4: np.ndarray, pd: np.ndarray,
                 edges: np.ndarray, pair=None) -> None:
        """Hand shape `form`'s rows (`P`, `w4`, `pd`, as drawn this frame) to the
        particles where they are now (`match`), every particle a candidate,
        a fading one too; a row left over gets a particle split off the
        nearest one, and a particle left over chases the nearest row and
        fades. `edges`: the shape being left's edges, as rows of it, which
        stay on their particles as the ghost. `pair`: how particles and rows
        are paired, `match` (nearest first, the default) or `least_travel`."""
        E = np.asarray(edges, dtype=np.int64).reshape(-1, 2)
        self.ghost, self.ghost_w = self.own[E], 1.0
        self.ghost_form, self.ghost_edges = self.form, np.arange(len(E))
        T = np.asarray(P, dtype=np.float64)
        Dxt = distances(self.X, T)
        ip, ir = (pair or match)(self.X, T, Dxt)
        m = len(T)
        own = np.full(m, -1, np.int64)
        own[ir] = ip
        held = np.zeros(len(self.X), bool)
        held[ip] = True
        aim = Dxt.argmin(axis=1)
        aim[ip] = ir
        free = np.flatnonzero(own < 0)
        if len(free):
            # each row left over splits off the particle nearest it
            near = Dxt[:, free].argmin(axis=0)
            k = len(self.X)
            own[free] = np.arange(k, k + len(free))
            self.X = np.concatenate([self.X, self.X[near]])
            self.W = np.concatenate([self.W, self.W[near]])
            self.D = np.concatenate([self.D, self.D[near]])
            self.alpha = np.concatenate([self.alpha, self.alpha[near]])
            self.rate = np.concatenate([self.rate, _rates(len(free), form * 7919 + k)])
            aim = np.concatenate([aim, free])
            held = np.concatenate([held, np.ones(len(free), bool)])
        self.form, self.own, self.aim, self.held = form, own, aim, held
        # each particle stays where it is: its offset is now from its new row
        self.O = self.X - T[aim]
        self.OW = self.W - np.asarray(w4, dtype=np.float64)[aim]
        self.OD = self.D - np.asarray(pd, dtype=np.float64)[aim]

    def step(self, dt: float, P: np.ndarray, w4: np.ndarray, pd: np.ndarray,
             tau: float) -> None:
        """`dt` seconds of the chase toward the rows' places this frame (`P`,
        `w4`, `pd`, shape `form` as drawn): every particle's offset from its
        row down to e^(−dt·rate/tau) of itself, its weight the same
        share of the way to 1 if it holds the row, to 0 if not; the
        ghost fades at the same pace. A fading particle that is gone is let
        go, and the ghost's edges on it with it."""
        left = np.exp(-dt * self.rate / max(tau, 1e-6))
        a = self.aim
        self.O *= left[:, None]
        self.OW *= left
        self.OD *= left
        self.X, self.W, self.D = P[a] + self.O, w4[a] + self.OW, pd[a] + self.OD
        self.alpha += (self.held.astype(np.float64) - self.alpha) * (1.0 - left)
        self.ghost_w *= float(np.exp(-dt / max(tau, 1e-6)))
        keep = self.held | (self.alpha >= GONE)
        if not keep.all():
            new_id = np.cumsum(keep) - 1
            self.own = new_id[self.own]
            g = self.ghost
            if len(g):
                stays = keep[g].all(axis=1)
                self.ghost, self.ghost_edges = new_id[g[stays]], self.ghost_edges[stays]
            for name in ("X", "W", "D", "O", "OW", "OD", "alpha", "aim", "held", "rate"):
                setattr(self, name, getattr(self, name)[keep])

    def settled(self, P: np.ndarray) -> bool:
        """Whether the swarm stands as shape `form` stands at `P`: every
        particle holds its row and is on it, and the ghost is gone."""
        if not self.held.all() or self.ghost_w >= GONE or len(self.X) != len(P):
            return False
        size = max(float(np.abs(P).max()), 1e-6)
        return float(np.abs(self.O).max()) < SETTLED * size
