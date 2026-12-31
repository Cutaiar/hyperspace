"""The progressive morph (`morphpath`): each shape collapsed edge by edge,
short edges between small clusters first, down to the same few vertices
(Hoppe's progressive meshes, on a wireframe); the first shape's collapses
play forward, its few vertices slide onto the second's, and the second's
collapses play backward as vertex splits. The edges stay joined at every
step, whatever the two shapes are."""

from __future__ import annotations

import itertools
from collections.abc import Callable

import numpy as np

from .geometry import geom, is_3d

BASE = 4         # the vertices both shapes collapse to
MOST = 800       # more vertices than this on either side: no path


def collapses(V: np.ndarray, E: np.ndarray, k: int):
    """Collapse the graph (`V` n × 4, `E` edges) to `k` vertices in rounds:
    each round takes the cheapest edges (length × the two clusters' sizes)
    no two of which touch, each joining its second vertex into its first,
    at the clusters' weighted mean pushed out to their mean radius. Gives
    (rounds, each a list of (keep, gone, from keep, from gone, to); the
    positions after; which vertices are left; the edges left among them),
    or None if the graph falls apart before `k`."""
    P = np.array(V, dtype=np.float64)
    n = len(P)
    cnt, alive = np.ones(n), np.ones(n, bool)
    rad = np.linalg.norm(P, axis=1)
    adj: list[set[int]] = [set() for _ in range(n)]
    for a, b in E:
        if a != b:
            adj[a].add(int(b))
            adj[b].add(int(a))
    rounds = []
    while alive.sum() > k:
        edges = [(a, b) for a in range(n) if alive[a] for b in adj[a] if b > a]
        if not edges:
            return None
        edges.sort(key=lambda e: (float(np.linalg.norm(P[e[0]] - P[e[1]]))
                                  * (cnt[e[0]] + cnt[e[1]]), e))
        used: set[int] = set()
        rnd = []
        budget = int(alive.sum()) - k
        for u, v in edges:
            if u in used or v in used:
                continue
            if len(rnd) >= budget:
                break
            rnd.append((u, v))
            used |= {u, v} | adj[u] | adj[v]
        rec = []
        for u, v in rnd:
            c = cnt[u] + cnt[v]
            to = (P[u] * cnt[u] + P[v] * cnt[v]) / c
            r = (rad[u] * cnt[u] + rad[v] * cnt[v]) / c
            to *= r / max(float(np.linalg.norm(to)), 1e-9)
            rec.append((u, v, P[u].copy(), P[v].copy(), to))
        for u, v, _, _, to in rec:
            rad[u] = (rad[u] * cnt[u] + rad[v] * cnt[v]) / (cnt[u] + cnt[v])
            P[u], cnt[u], alive[v] = to, cnt[u] + cnt[v], False
            for w in adj[v]:
                adj[w].discard(v)
                if w != u:
                    adj[w].add(u)
                    adj[u].add(w)
            adj[u].discard(v)
            adj[v] = set()
        rounds.append(rec)
    left = sorted({(min(a, b), max(a, b)) for a in range(n) if alive[a] for b in adj[a]})
    return rounds, P, alive, left


def _steps(V: np.ndarray, E: np.ndarray, rounds) -> list:
    """Each round's start: (positions, live vertices, edges, movers
    {vertex: (from, to)}), then the end state with no movers."""
    P = np.array(V, dtype=np.float64)
    alive = np.ones(len(P), bool)
    edges = {(min(a, b), max(a, b)) for a, b in E if a != b}
    out = []
    for rec in rounds:
        mv = {}
        for u, v, pu, pv, to in rec:
            mv[u], mv[v] = (pu, to), (pv, to)
        out.append((P.copy(), alive.copy(), np.array(sorted(edges)).reshape(-1, 2), mv))
        for u, v, _, _, to in rec:
            P[u], alive[v] = to, False
            joined = set()
            for a, b in edges:
                a, b = (u if a == v else a), (u if b == v else b)
                if a != b:
                    joined.add((min(a, b), max(a, b)))
            edges = joined
    out.append((P.copy(), alive.copy(), np.array(sorted(edges)).reshape(-1, 2), {}))
    return out


def _ease(t: float) -> float:
    return t * t * (3.0 - 2.0 * t)


def _at(step, t: float):
    P, alive, edges, mv = step
    Q = P.copy()
    s = _ease(t)
    for j, (a, b) in mv.items():
        Q[j] = a + (b - a) * s
    return Q, edges, np.ones(len(edges)), alive.astype(np.float64)


def path(a: int, b: int):
    """(at, flat, span) for `morphpath.Path`, or None: a shape over `MOST`
    vertices, or one whose edges fall apart before `BASE` vertices."""
    ga, gb = geom(a), geom(b)
    VA, VB = np.asarray(ga["V"], dtype=np.float64), np.asarray(gb["V"], dtype=np.float64)
    if max(len(VA), len(VB)) > MOST:
        return None
    EA = np.asarray(ga["E"], dtype=np.int64).reshape(-1, 2)
    EB = np.asarray(gb["E"], dtype=np.int64).reshape(-1, 2)
    k = min(BASE, len(VA), len(VB))
    ca, cb = collapses(VA, EA, k), collapses(VB, EB, k)
    if ca is None or cb is None:
        return None
    sa, sb = _steps(VA, EA, ca[0]), _steps(VB, EB, cb[0])
    ia, ib = np.flatnonzero(ca[2]), np.flatnonzero(cb[2])
    if len(ia) != len(ib):
        return None
    PA, PB = ca[1], cb[1]
    perm = min(itertools.permutations(range(len(ib))),
               key=lambda p: sum(float(np.linalg.norm(PA[ia[j]] - PB[ib[q]]))
                                 for j, q in enumerate(p)))
    to_b = {int(ia[j]): int(ib[perm[j]]) for j in range(len(ia))}
    ea = {tuple(sorted((to_b[x], to_b[y]))) for x, y in ca[3]}
    eb = {tuple(e) for e in cb[3]}
    both = sorted(ea | eb)
    E_base = np.array(both, dtype=np.int64).reshape(-1, 2)
    in_a = np.array([e in ea for e in both], dtype=np.float64)
    in_b = np.array([e in eb for e in both], dtype=np.float64)
    live_b = cb[2].astype(np.float64)

    def swap(t: float):
        s = _ease(t)
        Q = PB.copy()
        for x, y in to_b.items():
            Q[y] = PA[x] + (PB[y] - PA[x]) * s
        return Q, E_base, np.maximum(in_a * (1.0 - s), in_b * s), live_b

    segs: list[Callable[[float], tuple]] = [lambda t, st=st: _at(st, t) for st in sa[:-1]]
    segs.append(swap)
    segs += [lambda t, st=st: _at(st, 1.0 - t) for st in reversed(sb[:-1])]

    def at(u: float):
        x = min(max(u, 0.0), 1.0) * len(segs)
        i = min(int(x), len(segs) - 1)
        return segs[i](x - i)

    return at, is_3d(a), max(1.0, float(np.sqrt(len(segs))))
