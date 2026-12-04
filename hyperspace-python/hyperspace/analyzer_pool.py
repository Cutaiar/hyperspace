"""The analysis chain run once over every band of a set of analyzers.

A `Pool` holds the per-band state of its members — each `Analyzer`'s
trackers (`STATE`), its shaper scratch (`sc`, columns `SCRATCH`) — as
pooled arrays, one entry per band of every member in order, and each member
reads and writes its own bands through views into them (`a.env` is
`pool.env[o : o + n]`). One `step` runs each of the chain's operations once
over the whole band axis, so the cost is a fixed number of numpy calls plus
work per band, however the bands are split between analyzers.

The pool re-seats its members — concatenates their arrays afresh and hands
each its new views — when the set of members, a member's layout
(`layout_version`), its params list or its coupling (`_tune`) changes, or a
member was seated in another pool since. It gathers the knobs of every band
(`bands.Params`) into arrays again when any Params field has changed
(`bands.EDITS`). Per-analyzer scalars (`dyn`, `trim`, `warm`) are read
every step and broadcast over that analyzer's bands.

The arithmetic is `bands.py`'s chain over arrays: every transcendental is
numpy's, so it differs from the scalar chain in the last bits, and the
chain's memory carries that forward (the parity tolerance in DECISIONS). The
shapers run grouped by function, each group's scratch a column of `sc`; the
spring (`sprg`) is a loop over the bands that use it, on `motion.spring`.
"""

from __future__ import annotations

import math
from operator import attrgetter

import numpy as np

from .bands import (
    CEIL,
    CONF_LO,
    CONF_SPAN,
    COUPLE,
    DEV_AIM,
    DEV_MIN,
    EDITS,
    FAST_A,
    FAST_R,
    FLUX_G,
    FLUX_K,
    FLUX_MIN,
    HEAD,
    KNEE,
    MEAN_TAU,
    OPEN_SPAN,
    PK_MIN,
    PK_TAU,
    SHAPERS,
    SLOW_T,
    SPAN_MIN,
    SQ_FLOOR,
    TARGET,
    TRN_HEAD,
    U_LO,
    U_SPAN,
    VAL_TAU,
    WARM_F,
)
from .motion import spring

# per-band tracker arrays and what a fresh band starts from
SEEDS = (
    ("env", 0.0), ("fast", 0.0), ("slow", 0.0), ("fpk", 0.2), ("peak", 0.25),
    ("val", 0.25), ("avg", 0.5), ("dvr", DEV_AIM * DEV_AIM), ("norm", 0.0),
    ("inp", 0.0), ("out", 0.0),
)
STATE = tuple(name for name, _seed in SEEDS)

# the shapers' scratch, one column each; a fresh or reset band's row is zeros
SCRATCH = ("h", "e", "p", "t", "v", "x")
_H, _E, _P, _T, _V, _X = range(len(SCRATCH))

# the knobs gathered from each band's Params, in this column order
KNOBS = ("fn", "trim", "pre", "post", "atk", "dec", "thr", "exp", "trn", "norm")
_KNOBS = attrgetter(*KNOBS)


# ------------------------------------------------------------ array helpers

def clip(x, lo: float, hi: float):
    """`tapers.clamp` over an array: NaN lands on `lo`, like the scalar's."""
    return np.minimum(np.fmax(x, lo), hi)


def soft_ceil(x, knee: float, ceil: float):
    """`bands.soft_ceil` over an array."""
    r = ceil - knee
    t = (x - knee) / r
    return np.where(x <= knee, np.where(x > 0, x, 0.0), knee + r * t / np.sqrt(1 + t * t))


# ----------------------------------------------------------------- shapers
# Each takes the pooled scratch, the bands it runs on (an index array), their
# inputs and dt, updates those bands' scratch and returns their outputs —
# bands.SHAPERS' functions over arrays.

def _lin(sc, ix, x, dt):
    return x


def _sqrt(sc, ix, x, dt):
    return np.sqrt(x)


def _sq(sc, ix, x, dt):
    return x * x


def _cube(sc, ix, x, dt):
    return x * x * x


def _curv(sc, ix, x, dt):
    return np.where(x < 1, x * x * (3 - 2 * x), x)


def _gate(sc, ix, x, dt):
    return np.where(x > 0.35, np.where(x > 1, x, 1.0), 0.0)


def _inv(sc, ix, x, dt):
    return 1 - soft_ceil(x, 0.5, 1)


def _hold(sc, ix, x, dt):
    h = np.maximum(x, sc[ix, _H] - dt / 0.7)
    sc[ix, _H] = h
    return h


def _stac(sc, ix, x, dt):
    e = sc[ix, _E]
    k = np.where(np.abs(x) > np.abs(e), 1 - math.exp(-dt / 0.004), 1 - math.exp(-dt / 0.075))
    e = e + (x - e) * k
    sc[ix, _E] = e
    return np.where(e > 0.12, e, 0.0)


def _chop(sc, ix, x, dt):
    p = (sc[ix, _P] + dt * 5) % 1
    sc[ix, _P] = p
    return np.where(p < 0.5, x, 0.0)


def _trem(sc, ix, x, dt):
    p = (sc[ix, _P] + dt * 6) % 1
    sc[ix, _P] = p
    return x * (0.3 + 0.7 * (0.5 + 0.5 * np.sin(p * 6.2832)))


def _snh(sc, ix, x, dt):
    t = sc[ix, _T] + dt
    fire = t > 0.18
    sc[ix, _T] = np.where(fire, 0.0, t)
    v = np.where(fire, x, sc[ix, _V])
    sc[ix, _V] = v
    return v


def _slew(sc, ix, x, dt):
    e = sc[ix, _E]
    e = e + (x - e) * (1 - math.exp(-dt / 0.8))
    sc[ix, _E] = e
    return e


def _sprg(sc, ix, x, dt):
    y = np.empty(len(ix))
    for k, j in enumerate(ix.tolist()):
        p, v = spring(float(sc[j, _X]), float(sc[j, _V]), float(x[k]), dt, 3.0, 0.35)
        sc[j, _X], sc[j, _V] = p, v
        y[k] = p if p > 0 else 0.0
    return y


# bands.SHAPERS' tags → their array form
VECTOR = {
    "lin": _lin, "sqrt": _sqrt, "sq": _sq, "cube": _cube, "curv": _curv, "gate": _gate,
    "inv": _inv, "hold": _hold, "stac": _stac, "chop": _chop, "trem": _trem,
    "s&h": _snh, "slew": _slew, "sprg": _sprg,
}


# --------------------------------------------------------------------- pool

class Pool:
    """Per-band state of a set of analyzers, stepped as one band axis."""

    # the pooled per-band state (`STATE`) and scratch, set by `_seat`
    env: np.ndarray
    fast: np.ndarray
    slow: np.ndarray
    fpk: np.ndarray
    peak: np.ndarray
    val: np.ndarray
    avg: np.ndarray
    dvr: np.ndarray
    norm: np.ndarray
    inp: np.ndarray
    out: np.ndarray
    sc: np.ndarray

    def __init__(self):
        self.members: tuple = ()
        self._key: tuple | None = None
        self._edits: tuple | None = None
        self.n = 0

    # ---- seating ----

    def _seat(self, members: tuple, key: tuple) -> None:
        """Pool the members' state and give each its views into it."""
        self.members = members
        self._key = key
        ns = [a.n for a in members]
        offs = np.concatenate([[0], np.cumsum(ns)]).astype(int).tolist()
        self.n = offs[-1]
        self.spans = [(offs[k], offs[k + 1]) for k in range(len(members))]
        for name in (*STATE, "sc"):
            pooled = np.concatenate([getattr(a, name) for a in members])
            setattr(self, name, pooled)
            for a, (o, e) in zip(members, self.spans, strict=True):
                setattr(a, name, pooled[o:e])
        for a in members:
            a._pool = self
        self.seg = np.repeat(np.arange(len(members)), ns)
        self.next = np.concatenate([a._next + o for a, (o, _e) in zip(members, self.spans,
                                                                       strict=True)])
        self.rank = np.concatenate([a._rank + o for a, (o, _e) in zip(members, self.spans,
                                                                       strict=True)])
        self.pw = np.zeros(self.n)
        self._edits = None

    def on_reload(self) -> None:
        """After a hot reload: the shapers are gathered again from the new
        module (`VECTOR`), the trackers' arrays left as they are."""
        self._edits = None

    def _gather(self) -> None:
        """Every band's knobs as arrays, and the bands grouped by shaper."""
        rows = [_KNOBS(p) for a in self.members for p in a.params]
        k = np.array(rows, dtype=float).reshape(-1, len(KNOBS)).T
        fn = np.clip(np.nan_to_num(k[0]), 0, len(SHAPERS) - 1).astype(int)
        (self.trim, self.pre, self.post, self.atk, self.dec, self.thr, self.exp, self.trn,
         norm) = k[1:]
        self.manual = norm != 0
        self.any_manual = bool(self.manual.any())
        self.groups = [(VECTOR[SHAPERS[f].tag], np.nonzero(fn == f)[0])
                       for f in np.unique(fn).tolist()]
        self._edits = (EDITS, EDITS[0])

    # ---- the frame ----

    def step(self, members, power, rows, scales, dt: float) -> None:
        """One frame for every member: `power[rows[k]]` is member k's power
        spectrum (its smoothed linear magnitude squared, over the FFT bins),
        `scales[k]` the gain² it is heard at."""
        members = tuple(members)
        if not members:
            return
        mats = [a._matrix() for a in members]
        key = tuple((id(a), a.layout_version, id(a.params), a._tune) for a in members)
        if key != self._key or any(a._pool is not self for a in members):
            self._seat(members, key)
        edits = EDITS
        if self._edits is None or self._edits[0] is not edits or self._edits[1] != edits[0]:
            self._gather()

        # per analyzer: its band power, and its scalars over its bands
        pw = self.pw
        per = []
        seeding = False
        k_avg_warm = 1 - math.exp(-dt / 0.25)
        k_avg_run = 1 - math.exp(-dt / MEAN_TAU)
        for a, W, (o, e), r, s in zip(members, mats, self.spans, rows, scales, strict=True):
            np.matmul(W, power[r], out=pw[o:e])
            a.warm += 1
            w = a.warm
            seeding = seeding or w <= 3
            per.append((s, a.dyn, a.trim, k_avg_warm if w < 60 else k_avg_run,
                        min(1, w / WARM_F), w <= 3))
        scale, dyn, gtrim, k_avg, fade, seed = np.array(per, dtype=float)[self.seg].T

        k_pk = 1 - math.exp(-dt / PK_TAU)
        k_val = 1 - math.exp(-dt / VAL_TAU)
        k_slow = 1 - math.exp(-dt / SLOW_T)
        fpk_dec = math.exp(-dt / 2.5)
        k_fa = 1 - math.exp(-dt / FAST_A)
        k_fr = 1 - math.exp(-dt / FAST_R)

        with np.errstate(all="ignore"):
            # band RMS into u, where 1.0 is nominal
            db = 20 * np.log10(np.sqrt(pw[self.rank] * scale) + 1e-9)

            # input trim, applied pre-envelope AND (AUTO only) as tU offset
            # below — the reference's design; MANUAL applies it once
            t_db = self.trim + gtrim
            t_u = t_db / U_SPAN
            u = clip((db + t_db - U_LO) / U_SPAN, 0, 2.5)

            # LEVEL path — asymmetric one-pole (motion.follow at rest 0)
            env = self.env
            tau = np.where(np.abs(u) > np.abs(env), self.atk, self.dec)
            env[:] = env + (u - env) * (1 - np.exp(-dt / tau))

            # TRANSIENT path — fast minus slow, relative flux, peak-normalised
            fast, slow = self.fast, self.slow
            fast[:] = fast + (u - fast) * np.where(np.abs(u) > np.abs(fast), k_fa, k_fr)
            slow[:] = slow + (u - slow) * k_slow
            flux = clip((fast - slow) / (slow + FLUX_K) * FLUX_G, 0, 1.5)
            fpk = self.fpk
            fpk[:] = np.maximum(np.maximum(flux, fpk * fpk_dec), FLUX_MIN)
            trn = clip(flux / fpk, 0, 1) * TRN_HEAD

            # WINDOW — moving ceiling and floor
            peak, val = self.peak, self.val
            if seeding:
                on = seed != 0
                peak[:] = np.where(on, env, peak)
                val[:] = np.where(on, env, val)
            peak[:] = np.maximum(env, peak + (env - peak) * k_pk)
            val[:] = np.minimum(env, val + (env - val) * k_val)

            lo, hi = val, np.maximum(peak, PK_MIN)
            narrow = hi - lo < SPAN_MIN
            c = (hi + lo) * 0.5
            lo = np.where(narrow, c - SPAN_MIN * 0.5, lo)
            hi = np.where(narrow, c + SPAN_MIN * 0.5, hi)

            conf = clip((hi - CONF_LO) / CONF_SPAN, 0, 1)
            da = clip(dyn, 0, 1) * conf
            n_dyn = clip((env - lo) / (hi - lo), 0, 1)
            n_abs = clip(env / np.maximum(hi, PK_MIN), 0, 1)
            nrm = n_abs + (n_dyn - n_abs) * da
            self.norm[:] = nrm

            # EXPANSION about the running mean, scaled by how squashed the band is
            squash = clip(1 - (peak - val) / OPEN_SPAN, 0, 1)
            avg = self.avg
            if seeding:
                avg[:] = np.where(on, nrm, avg)
            avg[:] = avg + (nrm - avg) * k_avg
            c_ratio = 1 + self.exp * dyn * conf * (SQ_FLOOR + (1 - SQ_FLOOR) * squash)
            dev = (nrm - avg) * c_ratio

            # gain staging on the expanded deviation (attenuate-only), warm-up fade
            dvr = self.dvr
            d2 = dev * dev
            if seeding:
                dvr[:] = np.where(on, d2, dvr)
            dvr[:] = dvr + (d2 - dvr) * k_avg
            dev = dev * np.minimum(1, DEV_AIM / np.maximum(np.sqrt(dvr), DEV_MIN))
            dev = dev * fade
            lvl = TARGET * conf + dev

            x = lvl + (trn * conf - lvl) * self.trn + t_u
            if self.any_manual:
                # MANUAL: the level is the envelope itself in u, which
                # carries the trim once; the transient knob blends toward
                # the peak-normalised flux scaled by that level
                x = np.where(self.manual, env + (trn * env - env) * self.trn, x)
            x = np.where(env < self.thr, 0.0, x)   # gate: band goes quiet
            raw = np.where(x > 0, x, 0.0)

            # harmonic coupling — each band reads its neighbour's uncoupled value
            up = np.minimum(raw[self.next], 1)
            coh = np.sqrt(np.minimum(raw, 1) * up)
            inp = self.inp
            inp[:] = soft_ceil(raw * (1 + COUPLE * coh), KNEE, HEAD)

            # TRANSFER stage — pre-drive → shaper → post-drive → fader
            x = soft_ceil(inp * self.pre, KNEE, HEAD)
            if len(self.groups) == 1:
                f, ix = self.groups[0]
                y = f(self.sc, ix, x, dt)
            else:
                y = np.empty(self.n)
                for f, ix in self.groups:
                    y[ix] = f(self.sc, ix, x[ix], dt)
            self.out[:] = soft_ceil(y * self.post, KNEE, CEIL)
