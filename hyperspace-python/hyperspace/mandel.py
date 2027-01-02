"""The Mandelbrot effect's Python half: `shaders/fx/mandel.glsl`
says `// @hook mandel`, so `fx.FxChain.run_one` hands its pass here and
`fx.FxState.advance` its drives.

The iteration is z → z^p + c with every term a param: the start z₀, the
constant c and the whole-number exponent p (2–8). A pixel's point q in the
plane is laid into the two terms by **Slice** s: c = mix(q, c, s) and
z₀ = mix(z₀, q, s), so s = 0 is the Mandelbrot set (z₀ fixed, 0 by default)
and s = 1 a Julia set (c fixed), with a tilt through both between
(2swap's "Mandelbrot's Evil Twin").

Five things live here and not in the shader:

- **The drives** (`advance`). Pan x/y, Dive and the c and z₀ drives are rates,
  integrated in float64 into the terms every frame they run, in *view
  heights* a second (`VIEW` / zoom): a knob, a hand or an LFO on one moves
  the picture by the same amount on screen at any depth.
  The terms stay absolute, saved values. The rule of `@clock` (no shader
  multiplies time by a param) holds: the shader only ever reads where the
  view is.
- **The tier** (`perturbs`). Float32 direct iteration to `PERTURB_AT` (10⁴×),
  then perturbation: a reference orbit Z₀ … Z_N in float64 here
  (`reference_orbit`), uploaded as an RG32F texture `REF_W` wide, and each
  pixel iterates δₙ₊₁ = (Zₙ + δₙ)^p − Zₙ^p + δc in float32, the difference
  expanded by the binomial theorem (`binomial_delta`), with δ₀ = δz₀. When the
  full z = Zₙ + δₙ is nearer the orbit's start than δ is to the reference, or
  the reference runs out, δ becomes z − Z₀ and the index restarts (`rebase`,
  Zhuoran's rule; with Z₀ = 0 it is |Z + δ| < |δ|). The reference is kept
  while its terms hold and it is still in view (`Reference.stale`).
- **The dive points** (`declare`). A picker of places worth diving into
  (`DIVE_POINTS`), a Snap onto the nearest point a dive can go into for ever
  (`snap`) and a Next round those of the set as it is (`landmarks`): three
  params that write the file's own and are never saved.
- **The lock** (`hold`). As c, z₀ or Slice moves, the centre moves with the
  landmark the view is at, so a dive keeps its detail. At a wall, where that
  landmark stops being one, and at a change of Power, the view cuts to another
  at the same zoom.
- **The size and the skip** (`run`). The pass renders at 540, 810 or 1080
  lines and is upscaled to its output. With the inside black, on a slice
  whose set has no holes (p whole and z₀ = 0, or a pure Julia slice:
  `skip_valid`), two pre-passes first flag every 16×16 tile whose whole
  border is inside (Mariani–Silver, `tile_flags`), and the picture pass fills
  those black without iterating.

The numpy functions here are the float64 oracles the tests hold the shader
to: `escape_counts` (the direct iteration, with the shader's periodicity
check optional), `perturbed_counts` (the perturbation recurrence and the
rebase, in float32 or float64), `tile_flags` / `fill_tiles` (the border rule).

Hot reload: the GL objects live on the chain (`FxChain.mandel`), never at
module level, so a reload of this module keeps them; a reload of the shader
file is fx.py's as for any effect.
"""

from __future__ import annotations

import cmath
import functools
import math
import re
import time
from collections.abc import Generator
from dataclasses import dataclass, field
from typing import Any, NamedTuple, cast

import moderngl
import numpy as np

from . import mandelnative
from .glsl import QUAD_VS

VIEW = 3.0              # plane units top to bottom at zoom 1
# it paints the whole frame from nothing, so its graph node
# draws with no picture wired into `image` (`graph.Effect.generates`)
GENERATOR = True
SIZES = (540, 810, 1080)     # the Size choice's lines
PERTURB_AT = 1.0e4      # auto: float32 direct up to here, perturbation past it
REF_W = 1024            # the reference texture's width (mandel.glsl's REF_W)
BAIL = 1.0e4            # |z|² past this has escaped (mandel.glsl's BAIL)
TILE = 16               # the skip's tile, px (mandel.glsl's TILE)
BORDER = 64             # a tile's slots in the packed border pass (its 60 border px)
# the skip turns itself off where it costs more than it
# saves. Its pre-passes cost about a quarter of a picture (a tile's 60 border
# pixels of 256, iterated again), and it saves the flagged tiles: under
# SKIP_MIN of the tiles flagged it rests, and probes again every SKIP_PROBE
# passes. The count is an occlusion query on the tiles pass, read SKIP_LAG
# passes late so the CPU never waits on the GPU
SKIP_MIN = 0.3
SKIP_PROBE = 30
SKIP_LAG = 3
DIVE_DOUBLINGS = 4.0    # Dive at ±1: zoom doublings a second
PERIOD_EPS = 0.05       # periodicity: z within this many pixels of a saved z is a cycle
# the coloured inside is how fast a point settles onto its
# cycle, from the cycle's multiplier λ — the steps it takes to come SETTLE_K
# times nearer, L·ln K / ln|λ_L| over a lag L the check found (`Settle`) — not
# the step the periodicity check happened to catch it at, which hangs on a
# pixel's size, Brent's window and float32's last bit (the flat bands, discs
# and blocks deep in). K is what PERIOD_EPS is at zoom 1 and 810 lines.
SETTLE_K = PERIOD_EPS * VIEW / 810
# a lag is measured where z is back within this of the saved z (in the plane),
# or within the periodicity's own tolerance when that is wider; each later one
# overwrites the last, so the estimate is the one nearest the cycle
SETTLE_NEAR = 1e-3
# the steps a view shares: its pixels' δ is first-order while the next term is
# under this much of it, and no view uses a growth past `GROWN` (at the deepest
# zoom its δ is a tenth of a unit there)
LINEAR = 1e-6
GROWN = 1e12
DEEPEST = 1e13          # the zoom's end (mandel.glsl's `u_zoom`)
# what says where the view is, by key
VIEW_KEYS = ("centre_x", "centre_y", "zoom", "z0_x", "z0_y", "c_x", "c_y", "slice", "power",
             "iters")
TIERS = ("auto", "direct", "perturb")
DRIVES = (("centre_x", "pan_x"), ("centre_y", "pan_y"),
          ("c_x", "c_drive_x"), ("c_y", "c_drive_y"),
          ("z0_x", "z0_drive_x"), ("z0_y", "z0_drive_y"))


# ---- the maths, float64 oracles and the shader's twins ----

def view_height(zoom: float) -> float:
    """The plane units from the bottom of the view to its top."""
    return VIEW / max(float(zoom), 1e-300)


def offsets(w: int, h: int, zoom: float) -> np.ndarray:
    """Each pixel's offset from the view's centre in the plane, complex128,
    (h, w), row 0 at the bottom — the shader's `off` at the pixel's centre."""
    x = (np.arange(w) + 0.5) / w - 0.5
    y = (np.arange(h) + 0.5) / h - 0.5
    k = view_height(zoom)
    return (x[None, :] * (w / h) * k) + 1j * (y[:, None] * k)


def terms(q, v: dict) -> tuple[Any, Any]:
    """(c, z₀) for plane point(s) `q` under the values `v`: Slice s lays q into
    c at 0 and into z₀ at 1."""
    s = float(v["slice"])
    c = complex(v["c_x"], v["c_y"])
    z0 = complex(v["z0_x"], v["z0_y"])
    return q + s * (c - q), z0 + s * (q - z0)


def smooth(n, r2, p: int):
    """The smooth escape count n + 1 − log_p log|z|, at
    least 0, from the step n and |z|² just past the bail-out."""
    return np.maximum(n + 1.0 - np.log(0.5 * np.log(r2)) / math.log(p), 0.0)


def in_cardioid(c) -> np.ndarray:
    """The closed-form inside test for p = 2, z₀ = 0: the main cardioid and the
    period-2 bulb."""
    c = np.asarray(c, dtype=np.complex128)
    x, y = c.real - 0.25, c.imag
    q = x * x + y * y
    return (q * (q + x) <= 0.25 * y * y) | ((c.real + 1.0) ** 2 + y * y <= 0.0625)


class Settle:
    """How fast each inside point settles onto its cycle:
    the shader's `settle` twin. Each step adds ln|f′(z)| = ln p + (p − 1)
    ln|z| for the z the step starts from, so since the last save of the
    periodicity check the sum is ln|λ_L|, λ_L the product of f′ over those L
    steps. Where z is back near the saved z (`SETTLE_NEAR`), L is a multiple
    of the cycle's period and λ_L = λ^(L/period), so L·ln K / ln|λ_L| — the
    steps to come K = `SETTLE_K` times nearer — is the same whatever the
    multiple: smooth across the plane, the same at any depth, at any
    tolerance and in either tier. A sum that is not below 0 (not
    contracting yet) or no lag found leaves the cap."""

    def __init__(self, shape, p: int, iters: int, eps2: float | None):
        self.lnp, self.p1, self.iters = math.log(p), p - 1, float(iters)
        self.near2 = max(SETTLE_NEAR * SETTLE_NEAR, eps2 or 0.0)
        self.lw = np.zeros(shape)
        self.lag = np.zeros(shape)
        self.est = np.full(shape, float(iters))

    def step(self, live, z2) -> None:
        """One step from z with |z|² `z2` (an array over `live`)."""
        self.lw[live] += self.lnp + self.p1 * 0.5 * np.log(np.maximum(z2, 1e-30))
        self.lag[live] += 1.0

    def near(self, live, e2) -> None:
        """z is |e|² from the saved z: where near, take the estimate."""
        at = live & (e2 < self.near2)
        lw = self.lw[at]
        self.est[at] = np.where(lw < 0.0, np.minimum(self.lag[at] * math.log(SETTLE_K)
                                                     / np.minimum(lw, -1e-30), self.iters),
                                self.iters)

    def save(self) -> None:
        self.lw[:] = 0.0
        self.lag[:] = 0.0

    def counts(self, count, inside) -> np.ndarray:
        return np.where(inside, self.est, count)


def escape_counts(c, z0, p: int, iters: int, *, periodic_eps: float | None = None,
                  settle: bool = False,
                  dtype=np.complex128) -> tuple[np.ndarray, np.ndarray]:
    """The direct iteration over arrays of c and z₀: (count, inside). count is
    the smooth count where a point escaped, else the step a cycle was caught
    at (`periodic_eps`: the shader's check, Brent's doubling window, |z −
    saved| < eps) or `iters`. With no `periodic_eps` it is the plain oracle.
    `settle` (the coloured inside): an inside point's count is how
    fast it settles (`Settle`) instead; the inside itself is still decided
    by `periodic_eps`."""
    c = np.asarray(c, dtype=dtype)
    z = np.broadcast_to(np.asarray(z0, dtype=dtype), c.shape).copy()
    count = np.full(c.shape, float(iters))
    inside = np.ones(c.shape, bool)
    live = np.ones(c.shape, bool)
    saved = z.copy()
    lim, since = 8, 0
    eps2 = None if periodic_eps is None else periodic_eps * periodic_eps
    st = Settle(c.shape, p, iters, eps2) if settle else None
    r2 = z.real.astype(np.float64) ** 2 + z.imag.astype(np.float64) ** 2
    for n in range(iters):
        if st is not None:
            st.step(live, r2[live])
        zl = z[live]
        zl = zl ** p + c[live]
        z[live] = zl
        r2 = (z.real.astype(np.float64) ** 2 + z.imag.astype(np.float64) ** 2)
        out = live & (r2 > BAIL)
        if out.any():
            count[out] = smooth(n, r2[out], p)
            inside[out] = False
            live &= ~out
        if eps2 is not None or st is not None:
            d = z - saved
            e2 = d.real.astype(np.float64) ** 2 + d.imag.astype(np.float64) ** 2
            if st is not None:
                st.near(live, e2)
            if eps2 is not None:
                caught = live & (e2 < eps2)
                if caught.any():
                    count[caught] = n
                    live &= ~caught
            since += 1
            if since == lim:
                saved = z.copy()
                since, lim = 0, lim * 2
                if st is not None:
                    st.save()
        if not live.any():
            break
    return (st.counts(count, inside) if st is not None else count), inside


def reference_orbit(c: complex, z0: complex, p: int, iters: int) -> np.ndarray:
    """Z₀ = z₀ … Z_N in float64 at one point: N = `iters`, or the first step
    past the bail-out (that escaped value is the orbit's last entry, so a
    pixel reading it rebases)."""
    z = complex(z0)
    out = [z]
    for _ in range(iters):
        z = z ** p + c
        out.append(z)
        if z.real * z.real + z.imag * z.imag > BAIL:
            break
    return np.array(out, np.complex128)


def growth(ref: np.ndarray, p: int, slice_: float) -> np.ndarray:
    """A₀ … A_K: while δ is small, a pixel dq from the reference has
    δₘ = Aₘ·dq (its first-order term: Aₘ₊₁ = p·Zₘ^(p−1)·Aₘ + (1 − slice),
    A₀ = slice). Ends where A has passed `GROWN`, past any view's use."""
    a, t = complex(slice_), 1.0 - slice_
    out = [a]
    for z in ref[:-1].tolist():
        a = p * z ** (p - 1) * a + t
        if not abs(a.real) + abs(a.imag) < GROWN:
            break
        out.append(a)
    return np.array(out, np.complex128)


class Head(NamedTuple):
    """The steps a whole view shares (`shared_steps`), and the state of the
    shader's loop after them."""

    steps: int = 0
    a: complex = 0j             # δ = a · dq
    saved: int = 0              # the step the periodicity check last saved z at
    a_saved: complex = 0j       # … and δ's growth there
    since: int = 0              # steps since
    lim: int = 8                # … and how many until it saves again
    lw: float = 0.0             # the sum of ln|f′| since
    est: float = 0.0            # the settling estimate so far


def _saves(n: int) -> tuple[np.ndarray, np.ndarray]:
    """For steps 1 … n: the step the periodicity check compares z with (it
    saves after 8 steps, 16 more, 32 more, …), and the interval it is in."""
    m = np.arange(1, n + 1)
    k = np.floor(np.log2((m - 1) // 8 + 1)).astype(np.int64)
    return 8 * (2 ** k - 1), 8 * 2 ** k


def shared_steps(ref: np.ndarray, grow: np.ndarray, p: int, iters: int, reach: float, eps: float) -> Head:
    """How many steps every pixel within `reach` of the reference takes alike
    (`ref`, `grow`): δ stays first-order (to `LINEAR`), and none of them
    escapes, rebases, is caught by periodicity (`eps`) or parts from the others
    over whether z is back near the saved one. The orbit's own state then
    stands for all of them, and a pixel starts there (`orbit` in
    ``mandel.glsl``, whose loop this follows step for step)."""
    n = min(len(ref), len(grow)) - 1
    start = Head(a=complex(grow[0]), a_saved=complex(grow[0]), est=float(iters))
    if n < 1 or abs(grow[0]) * reach > LINEAR * abs(ref[0]):
        return start
    size, d = np.abs(ref[1:n + 1]), np.abs(grow[1:n + 1]) * reach
    saved, lim = _saves(n)
    e = np.abs(ref[1:n + 1] - ref[saved])
    de = np.abs(grow[1:n + 1] - grow[saved]) * reach
    near = max(SETTLE_NEAR, eps)
    apart = ((size + d) ** 2 > 0.99 * BAIL) | ((p - 1) * d > LINEAR * size)
    apart |= (np.abs(ref[1:n + 1] - ref[0]) <= 2 * d) | (e <= 1.01 * eps + de)
    apart |= np.abs(e - near) <= 1e-5 * near + de
    k = int(np.argmax(apart)) if apart.any() else n
    if k == 0:
        return start
    # ln|f′| at the z each step starts from, summed
    turns = np.cumsum(math.log(p) + 0.5 * (p - 1) * np.log(np.maximum(np.abs(ref[:k]) ** 2, 1e-30)))
    total = np.concatenate([[0.0], turns])
    est = float(iters)
    back = np.flatnonzero(e[:k] < near)
    if len(back):
        m = int(back[-1]) + 1
        lw = float(total[m] - total[saved[m - 1]])
        est = min((m - int(saved[m - 1])) * math.log(SETTLE_K) / lw, float(iters)) if lw < 0.0 else float(iters)
    at, span = int(saved[k - 1]), int(lim[k - 1])
    if k - at == span:              # this step saved
        at, span = k, span * 2
    return Head(k, complex(grow[k]), at, complex(grow[at]), k - at, span, float(total[k] - total[at]), est)


def binomial_delta(Z, d, p: int):
    """(Z + d)^p − Z^p by the binomial theorem, Horner in d — the shader's
    `binomial_delta`: no two large terms cancel, so it holds while d is many
    orders under Z."""
    zp = [np.ones_like(Z)]
    for _ in range(1, p):
        zp.append(zp[-1] * Z)
    s = np.ones_like(d)
    coef = 1.0
    for k in range(p - 1, 0, -1):
        coef = coef * (k + 1) / (p - k)          # C(p, k), walked down from k = p
        s = s * d + coef * zp[p - k]
    return s * d


def rebase(z, d, Z0) -> np.ndarray:
    """Where the rebase fires: the full z nearer the orbit's start Z₀ than δ
    is to the reference (with Z₀ = 0, |Z + δ| < |δ|). The rule; the iteration
    takes z − Z₀ part by part, (Zₘ − Z₀) + δ (`perturbed_counts`)."""
    return np.abs(z - Z0) < np.abs(d)


def perturbed_counts(ref: np.ndarray, dc, dz0, p: int, iters: int, *,
                     periodic_eps: float | None = None, settle: bool = False,
                     dtype=np.complex64,
                     rebasing: bool = True) -> tuple[np.ndarray, np.ndarray, int]:
    """The perturbation tier over arrays of δc and δz₀ against the reference
    `ref` (`reference_orbit`), δ in `dtype` (float32 as the shader, or float64)
    and the reference read in it too: (count, inside, rebases) — the same
    counts as `escape_counts` at c_ref + δc, z₀_ref + δz₀. `rebasing` False
    (tests only) keeps the rule out but for the reference running out, to show
    what it is for. `settle`: as `escape_counts`'s, |z|² taken from the
    reference value and δ."""
    R = ref.astype(dtype)
    last = len(ref) - 1
    dc = np.asarray(dc, dtype=dtype)
    d = np.broadcast_to(np.asarray(dz0, dtype=dtype), dc.shape).copy()
    m = np.zeros(dc.shape, np.int64)
    Z0 = R[0]
    # a z is its reference value and its δ, never their float32 sum subtracted
    # from another: deep in, that sum has lost δ's digits (the shader's rule)
    savedZ = np.full(dc.shape, Z0, dtype=dtype)
    savedD = d.copy()
    count = np.full(dc.shape, float(iters))
    inside = np.ones(dc.shape, bool)
    live = np.ones(dc.shape, bool)
    lim, since, rebases = 8, 0, 0
    eps2 = None if periodic_eps is None else periodic_eps * periodic_eps
    st = Settle(dc.shape, p, iters, eps2) if settle else None
    for n in range(iters):
        idx = np.flatnonzero(live)
        if idx.size == 0:
            break
        dl, ml = d.flat[idx], m.flat[idx]
        if st is not None:
            zs = R[ml] + dl
            st.step(live, zs.real.astype(np.float64) ** 2 + zs.imag.astype(np.float64) ** 2)
        dl = binomial_delta(R[ml], dl, p) + dc.flat[idx]
        ml = ml + 1
        zl = R[ml] + dl
        r2 = zl.real.astype(np.float64) ** 2 + zl.imag.astype(np.float64) ** 2
        out = r2 > BAIL
        back = (R[ml] - Z0) + dl                 # z − Z₀, part by part
        near = np.abs(back) < np.abs(dl)         # `rebase`'s rule
        reb = ~out & ((ml >= last) | (near if rebasing else False))
        rebases += int(reb.sum())
        dl = np.where(reb, back, dl)
        ml = np.where(reb, 0, ml)
        d.flat[idx], m.flat[idx] = dl, ml
        gone = idx[out]
        count.flat[gone] = smooth(n, r2[out], p)
        inside.flat[gone] = False
        live.flat[gone] = False
        if eps2 is not None or st is not None:
            Zm = R[m]
            e = (Zm - savedZ) + (d - savedD)
            e2 = e.real.astype(np.float64) ** 2 + e.imag.astype(np.float64) ** 2
            if st is not None:
                st.near(live, e2)
            if eps2 is not None:
                caught = live & (e2 < eps2)
                count[caught] = n
                live &= ~caught
            since += 1
            if since == lim:
                savedZ, savedD = Zm.copy(), d.copy()
                since, lim = 0, lim * 2
                if st is not None:
                    st.save()
    return (st.counts(count, inside) if st is not None else count), inside, rebases


def is_edge(w: int, h: int) -> np.ndarray:
    """(h, w): True on a tile's border — its first or last row or column, or
    the picture's last when the tile is cut short there."""
    x, y = np.arange(w), np.arange(h)
    ex = (x % TILE == 0) | (x % TILE == TILE - 1) | (x == w - 1)
    ey = (y % TILE == 0) | (y % TILE == TILE - 1) | (y == h - 1)
    return ex[None, :] | ey[:, None]


def border_slot(i: int) -> tuple[int, int]:
    """Slot `i` (0 … BORDER − 1) of a tile in the packed border
    pass — its pixel (x, y) in the tile, before the clamp to the picture:
    the bottom row, the top row, the left column, the right column, then
    four spare slots on the first pixel (mandel.glsl's `border_px`)."""
    if i < 16:
        return i, 0
    if i < 32:
        return i - 16, TILE - 1
    if i < 46:
        return 0, i - 31
    if i < 60:
        return TILE - 1, i - 45
    return 0, 0


def tile_flags(inside: np.ndarray) -> np.ndarray:
    """Mariani–Silver's rule over an (h, w) inside mask: (⌈h/16⌉, ⌈w/16⌉), True
    where the tile's whole border is inside. Only the border is read — what
    the shader's first pass computes."""
    h, w = inside.shape
    th, tw = -(-h // TILE), -(-w // TILE)
    out = np.zeros((th, tw), bool)
    for ty in range(th):
        for tx in range(tw):
            t = inside[ty * TILE:min((ty + 1) * TILE, h), tx * TILE:min((tx + 1) * TILE, w)]
            out[ty, tx] = bool(t[0].all() and t[-1].all() and t[:, 0].all() and t[:, -1].all())
    return out


def fill_tiles(inside: np.ndarray) -> np.ndarray:
    """The inside mask the skip draws: a flagged tile filled whole, every other
    pixel as iterated."""
    flags = tile_flags(inside)
    h, w = inside.shape
    filled = np.repeat(np.repeat(flags, TILE, 0), TILE, 1)[:h, :w]
    return inside | filled


def skip_valid(v: dict) -> bool:
    """Whether the skip may run: on, the inside black (a coloured inside needs
    every pixel's settling time), and a slice whose set has no holes — the
    Mandelbrot slice with z₀ = 0, or a pure Julia slice."""
    if int(v["skip"]) != 0 or int(v["interior"]) != 0:
        return False
    s = float(v["slice"])
    return (s == 0.0 and float(v["z0_x"]) == 0.0 and float(v["z0_y"]) == 0.0) or s == 1.0


def steps(v: dict) -> int:
    """The iteration cap: Steps is a float knob on a log taper, rounded as the
    shader rounds it."""
    return int(float(v["iters"]) + 0.5)


def perturbs(v: dict) -> bool:
    """Whether the pass runs the perturbation tier: Tier's choice, auto past
    `PERTURB_AT`."""
    t = TIERS[int(v["tier"])] if 0 <= int(v["tier"]) < len(TIERS) else "auto"
    return t == "perturb" or (t == "auto" and float(v["zoom"]) > PERTURB_AT)


def render_size(size: int, w: int, h: int) -> tuple[int, int]:
    """The render target for the Size choice `size` over an output rect w × h:
    that many lines at the output's aspect, or the output itself when it has
    no more lines than that."""
    lines = SIZES[max(0, min(int(size), len(SIZES) - 1))]
    if h <= lines or w <= 0 or h <= 0:
        return w, h
    return max(1, round(lines * w / h)), lines


# ---- the drives (FxState.advance) ----

# an off-screen term's drive. A pan of one view height a
# second slides the whole picture by a screen a second; moving c on a Julia
# slice (or z₀ on the Mandelbrot one) by the same amount can reshape it
# hundreds of times over, since how fast the picture answers a term depends
# on the term and where it sits, not on the zoom alone. So a term's rate is
# the view height times its measured sensitivity R (`sensitivity`), the
# rate at which it changes the picture as fast as a pan does, times
# TERM_RATE; never faster than a pan (an unused term, R → ∞, keeps the
# a pan's rate). Pan and Dive are not scaled.
TERM_RATE = 0.1         # an off-screen term at full throw: a tenth of a pan's change a
                        # second (tuned by eye)
SENS_GRID = (16, 9)     # the points across the view it is measured at
SENS_STEPS = 192        # … iterated at most this far
SENS_EVERY = 0.25       # seconds of a running drive between measurements
SENS_SOON = 0.05        # … or this soon after the slice or the power moved
SENS_EASE = 0.5         # s: a faster rate is eased into (a slower one is taken at once)
_sens: dict[int, dict] = {}     # id(values) → the cache, which holds its values (a
                                # freed dict's id is reused: an entry is that dict's only
                                # while `of` is it); a hot reload of this module starts it again


def sensitivity(v: dict, w: int = SENS_GRID[0], h: int = SENS_GRID[1],
                steps: int = SENS_STEPS) -> dict[str, float]:
    """R for each term, c and z₀, under the values `v`: the change a pan
    makes to the picture over the change the term makes, both per plane
    unit — Σ|∂z/∂q|·g / Σ|∂z/∂term|·g over a grid of the view's points, g
    = 1 / (|z| ln|z|) at the step a point escaped (how its smooth count, and
    so its brightness, answers a change of z; an inside point, which stays
    black, counts nothing). With q laid in by Slice s: ∂z/∂q = (1 − s)∂z/∂c
    + s ∂z/∂z₀, ∂z/∂c_term = s ∂z/∂c, ∂z/∂z₀_term = (1 − s) ∂z/∂z₀. A term
    the slice does not use (c at Slice 0, z₀ at 1) is inf: its drive keeps
    a pan's rate. A used term the measure cannot read — nothing escaped,
    or a first derivative of 0, as z₀ = 0 has (z₁ = z₀² + c: a step of z₀
    moves the picture by its square) — is 1, so its drive starts at
    `TERM_RATE` of the view and is measured again once it has moved (inf there
    would lurch a fifth of a screen)."""
    p, s = int(v["power"]), float(v["slice"])
    q = complex(v["centre_x"], v["centre_y"]) + offsets(w, h, float(v["zoom"]))
    c, z = terms(q, v)
    c = np.broadcast_to(np.asarray(c, np.complex128), q.shape)
    z = np.broadcast_to(np.asarray(z, np.complex128), q.shape).copy()
    dc = np.zeros_like(z)
    dz = np.ones_like(z)
    live = np.ones(q.shape, bool)
    out = np.zeros(q.shape, bool)
    with np.errstate(all="ignore"):
        for _ in range(min(steps, max(1, int(float(v["iters"]) + 0.5)))):
            zl = z[live]
            f1 = p * zl ** (p - 1)
            dc[live] = f1 * dc[live] + 1.0
            dz[live] = f1 * dz[live]
            z[live] = zl ** p + c[live]
            esc = live & (z.real ** 2 + z.imag ** 2 > BAIL)
            out |= esc
            live &= ~esc
            if not live.any():
                break
        a = np.abs(z[out])
        g = 1.0 / (a * np.log(np.maximum(a, 1.0001)))
        screen = float(np.sum(np.abs((1.0 - s) * dc[out] + s * dz[out]) * g))
        got = {}
        for term, share, d in (("c", s, dc[out]), ("z0", 1.0 - s, dz[out])):
            if share <= 0.0:
                got[term] = math.inf                      # unused by this slice
                continue
            moved = float(np.sum(np.abs(share * d) * g))
            r = screen / moved if moved > 0.0 and math.isfinite(moved) else math.nan
            got[term] = r if math.isfinite(r) and r > 0.0 else 1.0
    return got


def term_scale(v: dict, dt: float) -> dict[str, float]:
    """Each term's drive rate as a share of the view height (`TERM_RATE` ×
    R, at most 1), from the instance's cache: measured on a drive's first
    frame, then every `SENS_EVERY` seconds one runs (`SENS_SOON` after the
    slice or the power moved). Applied in log: a slower rate at once, a
    faster one eased in over `SENS_EASE`, so a drive never lurches."""
    got = _sens.get(id(v))
    if got is None or got["of"] is not v:
        if len(_sens) > 64:       # instances come and go: keep the cache small
            for k in list(_sens)[:-32]:
                _sens.pop(k, None)
        got = _sens[id(v)] = {"of": v, "key": None, "t": math.inf, "want": {}, "now": {}}
    key = (int(v["power"]), float(v["slice"]))
    got["t"] += dt
    if got["t"] >= (SENS_SOON if key != got["key"] else SENS_EVERY):
        got["t"], got["key"] = 0.0, key
        for term, r in sensitivity(v).items():
            got["want"][term] = math.log(min(1.0, TERM_RATE * r)) if r > 0.0 else math.log(1e-6)
    ease = 1.0 - math.exp(-max(dt, 0.0) / SENS_EASE)
    for term, want in got["want"].items():
        now = got["now"].get(term)
        got["now"][term] = want if now is None or want <= now else now + ease * (want - now)
    return {term: math.exp(got["now"][term]) for term in ("c", "z0")}


def advance(spec, v: dict, dt: float) -> None:
    """Each drive's rate into its term, and Dive into the zoom in doublings
    a second; clamped to each param's range. Pan moves the centre in view
    heights a second; a c or z₀ drive moves its term by the view height
    times that term's measured scale (`term_scale`). A rate at 0
    writes nothing (and measures nothing). Then the lock (`hold`)."""
    rng = {p.key: (p.lo, p.hi) for p in spec.params}
    base = _bases(v) if hasattr(v, "held") else v
    was, here = complex(base["centre_x"], base["centre_y"]), complex(v["centre_x"], v["centre_y"])
    if dt > 0.0:
        _drive(v, dt, rng)
    hold(v, was, complex(v["centre_x"], v["centre_y"]) - here, dt, rng)


def _drive(v: dict, dt: float, rng: dict) -> None:
    """`advance`'s drives over `dt` > 0 seconds."""
    dive = float(v.get("dive", 0.0))
    if dive:
        lo, hi = rng["zoom"]
        v["zoom"] = min(max(float(v["zoom"]) * 2.0 ** (DIVE_DOUBLINGS * dive * dt), lo), hi)
    h = view_height(v["zoom"])
    scale = None
    if not any(float(v.get(rate, 0.0)) for term, rate in DRIVES if not term.startswith("centre")):
        # every term drive at rest: forget the measure, so the next start
        # measures where the terms are then, not where they were (a c set by
        # hand while at rest would otherwise keep the old rate)
        _sens.pop(id(v), None)
    for term, rate in DRIVES:
        r = float(v.get(rate, 0.0))
        if r:
            k = 1.0
            if not term.startswith("centre"):
                if scale is None:
                    scale = term_scale(v, dt)
                k = scale["c" if term.startswith("c_") else "z0"]
            lo, hi = rng[term]
            v[term] = min(max(float(v[term]) + r * h * k * dt, lo), hi)


# ---- the dive points ----

@dataclass(frozen=True)
class DivePoint:
    """A place worth diving into: the view's centre, the set it is in (the Julia
    constant `c`, None the Mandelbrot set; with a `c`, the Slice `tilt`; the
    Power; z₀) and the Steps it needs to keep its detail from zoom 1 to the
    deepest. `centre` None is the spiral centre of `c`'s own Julia set
    (`julia_centre`), at Power 2."""
    name: str
    centre: complex | None
    c: complex | None = None
    steps: int = 1024
    power: int = 2
    tilt: float = 1.0
    z0: complex = 0j

    @property
    def slice(self) -> float:
        return 0.0 if self.c is None else self.tilt

    @property
    def at(self) -> complex:
        """The view's centre."""
        return julia_centre(self.c or 0j) if self.centre is None else self.centre


def julia_centre(c: complex) -> complex:
    """The fixed point of z² + c the Julia set winds round: (1 − √(1 − 4c)) / 2.
    It is on the Julia set while it repels, which it does for every c outside
    the main cardioid."""
    return (1.0 - cmath.sqrt(1.0 - 4.0 * c)) / 2.0


# the spirals, stars and branches of a set are points with a repelling cycle
# (`Snap`; the Mandelbrot set's are its Misiurewicz points), to every digit float64
# holds: the set is self-similar about one, so a dive there never runs out of detail
DIVE_POINTS = (
    DivePoint("Seahorse spiral", -0.7756837680090538 + 0.1364673682946901j),
    DivePoint("Seven-armed star", 0.3973918222965412 + 0.13351120487187762j),
    DivePoint("Four-way branch", 0.36636298342276435 + 0.5915337732614452j),
    DivePoint("Three-way branch", -0.10109636384562216 + 0.9562865108091415j),
    DivePoint("Tight spiral", -0.7612293320658461 - 0.08478575570271181j, steps=2048),
    DivePoint("Triple spiral", -0.08845402384940425 + 0.6543108953387043j),
    DivePoint("Tendrils", -0.749015152089644 + 0.09926279576603382j),
    # no cycle of its own: a new sight at every depth, and the dearest to draw
    DivePoint("Classic seahorse", -0.743643887037151 + 0.13182590420533j, steps=4096),
    DivePoint("Julia S spiral", None, -0.8 + 0.156j),
    DivePoint("Julia flower rings", None, -0.4 + 0.6j, steps=2048),
    DivePoint("Julia shell rings", None, 0.285 + 0.01j, steps=2048),
    DivePoint("Julia star", None, 0.3973918222965412 + 0.13351120487187762j),
    DivePoint("Tilt spiral", -0.7896334285731588 + 0.2983350361057587j, -0.8 + 0.156j, tilt=0.5),
    DivePoint("Tilt star", -0.2858940139041572 + 1.087676182853473j, -0.8 + 0.156j, tilt=0.5),
    DivePoint("Tilt pinwheel", 0.5170525303079525 + 0.03273887984549018j, 0.3 + 0.6j, tilt=0.5),
    DivePoint("Off-centre whorl", -0.5837991775517495 - 0.5582275907893572j, z0=0.4 + 0.3j),
    DivePoint("Power 3 branch", -0.22032992735402326 + 1.1863292989343286j, power=3),
    DivePoint("Power 3 Julia spiral", 0.247648418338341 + 0.5411167161627611j, 0.45 + 0.6j, power=3),
    DivePoint("Power 4 branch", -0.7327794605516291 - 0.3039061646313729j, power=4),
    DivePoint("Power 4 Julia web", 0.5288465432524035 + 0.8469875837001589j, 0.6 + 0.55j, power=4),
    DivePoint("Power 5 branch", 0.5841333728410968 + 0.8438082958352778j, power=5),
    DivePoint("Power 5 Julia rings", -0.18105130871983302 - 0.7919124404074553j, 0.9j, power=5),
    DivePoint("Power 6 branch", -0.5301026340468429 + 0.5398465361406457j, power=6),
    DivePoint("Power 7 branch", -0.7551299368994985 + 0.6010695984839053j, power=7),
    DivePoint("Power 8 branch", 0.8051307887421911 + 0.5318161534283432j, power=8),
)
NO_POINT = "free"       # the picker's first choice: the view is at none of them
DIVE_AT, DIVE_SNAP, DIVE_NEXT = "dive_at", "dive_snap", "dive_next"
EXTRAS = (DIVE_AT, DIVE_SNAP, DIVE_NEXT)      # the params `declare` adds, by key: the strip's own rows
UNSAID = {"lock": 0}    # a file with this node and no Lock was made without one (`fx.unsaid`)
EXTRAS_ABOVE = "dive"              # … drawn right above this param's row

# the strip's sections, safest first (`fx.sections`): what a change of the controls in one can
# do to the picture
SECTIONS = (
    {"title": "Look", "risk": "safe", "note": "Nothing here can lose the picture.",
     "rows": (("cycle",), ("output", "interior"))},
    {"title": "Travel", "risk": "drift",
     "note": "These can drift off the detail. Snap brings the view back to some.",
     "rows": ((("centre_x", "centre_y", "Centre"), ("pan_x", "pan_y", "Pan")), ("zoom", "dive"),
              ("iters", DIVE_SNAP))},
    {"title": "Shape", "risk": "live",
     "note": "How far these can go depends on the depth and on Lock: the bright part of a "
             "knob's ring is how far it can turn alone with the picture kept.",
     "rows": (("lock",), (("c_x", "c_y", "c"), ("c_drive_x", "c_drive_y", "c drive")),
              (("z0_x", "z0_y", "z₀"), ("z0_drive_x", "z0_drive_y", "z₀ drive")), ("slice",))},
    {"title": "Jump", "risk": "cut", "note": "Each of these cuts to another picture.",
     "rows": (("power", DIVE_NEXT), (DIVE_AT,))},
    {"title": "Engine", "risk": "cost", "note": "These change what it costs, not where the view is.",
     "folded": True, "rows": (("size", "tier"), ("skip",))},
)

SNAP_STARTS = 9         # the search starts from a grid of this many points a side
SNAP_STEPS = 2048       # … follows each one's orbit at most this far
SNAP_TRUST = 0.05       # … takes a guess only this near its start, as a share of the view
SNAP_PERIOD = 6         # … for cycles up to this long
SNAP_TRIES = 48         # the best guesses Newton's method is run on
SNAP_WIDEN = 8.0        # nothing in view: look again over a view this much taller
SNAP_STEPS_MAX = 4096   # the most Steps a snap asks for
SNAP_FAINT = 0.1        # what a bare tip, or a point that needs more Steps than that, scores


@dataclass(frozen=True)
class Snap:
    """A point `snap` found: where it is (`at`), how long its orbit runs
    before it repeats (`start`), the cycle's length (`period`) and the cycle's
    multiplier (`by`): the picture repeats each time the zoom grows |by|
    times, turned by its angle."""
    at: complex
    start: int
    period: int
    by: complex

    @property
    def steps(self) -> int:
        """The Steps a dive there needs to the deepest zoom: `period` more each
        time the zoom grows |by| times, and half as many again for the detail
        round it."""
        return self.steps_at(DEEPEST)

    def steps_at(self, zoom: float) -> int:
        """`steps`, for a dive that ends at `zoom`."""
        grows = math.log(max(zoom, 1.0)) / math.log(abs(self.by))
        return int(1.5 * (self.start + self.period * grows)) + 128


def _meets(a, da, b, db, p: int):
    """(g, g′) for two steps a ≠ b of an orbit whose next steps agree: g = (aᵖ −
    bᵖ) / (a − b), which is 0 there. Where a = b the orbit was on the cycle
    already (a minibrot's centre, above all, whose cycle does not repel) and
    g is not 0, so the search never lands on one. `da`, `db` are the steps'
    derivatives; arrays or numbers."""
    g = dg = 0.0
    for j in range(p):
        i = p - 1 - j
        g = g + a ** i * b ** j
        if i:
            dg = dg + i * a ** (i - 1) * b ** j * da
        if j:
            dg = dg + j * a ** i * b ** (j - 1) * db
    return g, dg


def _newton(q: complex, start: int, period: int, v: dict, sure: bool = False) -> Snap | None:
    """The point near `q` whose orbit, after `start` steps, repeats every
    `period`, by Newton's method in float64; None when it runs off or the
    cycle does not repel. `sure`: None too unless the second step is far
    shorter than the first (`HOLD_SHRINK`), which says the point found is the
    one `q` was moved off and not a neighbour with the same cycle."""
    p, s = int(v["power"]), float(v["slice"])
    first = 0.0
    for turn in range(32):
        c, z = (complex(x) for x in terms(q, v))
        d, orbit = complex(s), []
        for _n in range(start + period):
            orbit.append((z, d))
            d = p * z ** (p - 1) * d + (1.0 - s)
            z = z ** p + c
            if not abs(z) < 1e3:
                return None
        g, dg = (_meets(*orbit[start - 1], *orbit[-1], p) if start
                 else (z - orbit[0][0], d - orbit[0][1]))
        if dg == 0 or not cmath.isfinite(dg):
            return None
        step = g / dg
        q -= step
        if turn == 0:
            first = abs(step)
        elif turn == 1 and sure and abs(step) > max(HOLD_SHRINK * first, 1e-14):
            return None
        if abs(step) <= 4e-16 * max(1.0, abs(q)):
            break
    else:
        if abs(step) > 1e-14:
            return None
    z = orbit[start][0]
    by = 1.0 + 0j
    for _ in range(period):
        by *= p * z ** (p - 1)
        z = z ** p + c
    return Snap(q, start, period, by) if abs(by) > 1.001 else None


def _snap_in(v: dict, height: float, starts: int = SNAP_STARTS, far: int = SNAP_STEPS
             ) -> Snap | None:
    """The best point within half of `height` of the view's centre, or None,
    searched from `starts` points a side, each orbit followed `far` steps at most."""
    p, s = int(v["power"]), float(v["slice"])
    here = complex(v["centre_x"], v["centre_y"])
    if mandelnative.built():
        return _snap(mandelnative.search(_rules(), here, height, starts, min(far, steps(v)), terms_of(v)))
    side = np.linspace(-0.4, 0.4, starts) * height
    q = (here + side[None, :] + 1j * side[:, None]).ravel()
    c, z = (np.broadcast_to(np.asarray(x, np.complex128), q.shape) for x in terms(q, v))
    d = np.full(q.shape, s, np.complex128)
    zs, ds = [z], [d]
    with np.errstate(all="ignore"):
        for _ in range(min(far, steps(v))):
            d = p * z ** (p - 1) * d + (1.0 - s)
            z = z ** p + c
            zs.append(z)
            ds.append(d)
            if not (np.abs(z) < 4.0).any():
                break
        # an inside point's orbit closes on its own cycle, so every guess from it is
        # that cycle, which does not repel: only the starts that escape are read
        out = ~(np.abs(z) < 4.0)
        q, Z, D = q[out], np.array(zs)[:, out], np.array(ds)[:, out]
        Z = np.where(np.maximum.accumulate(np.abs(Z) >= 4.0, axis=0), np.nan, Z)
        guesses = []
        for period in range(1, min(SNAP_PERIOD, len(Z) - 1) + 1):
            # an orbit that is its cycle from the first step (a Julia set's own
            # points: at Slice 0 that is a minibrot's centre), then one that joins it
            g, dg = _meets(Z[:-period], D[:-period], Z[period:], D[period:], p)
            first = np.full((1, q.size), np.nan + 0j)
            g = np.concatenate([Z[period:period + 1] - Z[:1] if s else first, g])
            dg = np.concatenate([D[period:period + 1] - D[:1] if s else first, dg])
            at = q - g / dg                 # Newton's first step
            off = np.abs(at - here)
            # how big the point's surroundings are, capped at the view, over how
            # far off it is: what stands out near the middle comes first
            score = np.minimum(1.0 / np.abs(dg), height) / (off + height / 8.0)
            # (a long first step is a guess from too far off to mean anything)
            score = np.where((off < height / 2.0) & (np.abs(at - q) < SNAP_TRUST * height),
                             score, np.nan)
            start, k = np.nonzero(np.isfinite(score))
            guesses += zip(score[start, k], at[start, k], start, [period] * len(start),
                           strict=True)
    best, top, seen = None, 0.0, set()
    for score, at, start, period in sorted(guesses, key=lambda g: -g[0]):
        near = (int(start), period, round(at.real / height, 1), round(at.imag / height, 1))
        if near in seen:
            continue
        seen.add(near)
        if len(seen) > SNAP_TRIES or score <= top:
            break
        got = _newton(complex(at), int(start), period, v)
        if got is None or abs(got.at - here) > height / 2.0:
            continue
        if abs(got.by) ** (1.0 / period) > 1.1 * p or got.steps > SNAP_STEPS_MAX:
            score *= SNAP_FAINT
        if score > top:
            best, top = got, score
    return best


def snap(v: dict) -> Snap | None:
    """The point nearest the middle of the view `v` that a dive can go into for
    ever: one whose orbit falls onto a repelling cycle, so the picture about it
    repeats as the zoom grows. It holds for the Mandelbrot set, a Julia set and
    the slices between, at any power. With none in view it looks wider, up to
    the whole set; None when there is none there either."""
    height = view_height(v["zoom"])
    while True:
        got = _snap_in(v, height)
        if got is not None or height >= VIEW:
            return got
        height = min(height * SNAP_WIDEN, VIEW)


# ---- the lock ----

# a term (c, z₀, Slice) moves every landmark of the set across the plane, by
# millions of view heights deep in. The lock moves the centre with one, so the view
# stays on it: a landmark is a point with a repelling cycle (`Snap`), and as the
# terms move, Newton's method follows it from where it was
TERM_KEYS = ("z0_x", "z0_y", "c_x", "c_y", "slice", "power")
HOLD_FROM, HOLD_FULL = 1.0, 3.0     # doublings of zoom: under the first the lock leaves the
                                    # whole set where it is, from the second it holds in full
HOLD_STARTS = 5         # the search for a landmark to hold: this many points a side
HOLD_ON = 1e-2          # view heights: a view is centred on a landmark this near its middle
HOLD_ORBIT = 256        # the steps of the centre's orbit read for one
CENTRED_STEPS = 16      # … this many at a time, for one that spreads the look over frames
HOLD_SHRINK = 0.1       # a followed point's second Newton step is at most this much of its first
HOLD_TURN = 0.2         # … and its cycle's multiplier moves by at most this share of itself
HOLD_SPLIT = 10         # a move of the terms is halved at most this often to be followed
HOLD_NEWTONS = 300      # … and solved for at most this many points on the way
HOME_NEWTONS = 12       # … or this many on the way back from past a wall, tried every frame
HOLD_NEAR = 2.0         # view heights: a landmark further off the centre is let go for a nearer
HOLD_AGAIN = 0.25       # s from a search that found nothing, or a hop, to the next
HOP_LOOKS = ((2.0, 5), (3.0, 7))    # a hop's searches: (how tall, plane units; points a side)
HOP_ORBIT = 256         # … following each orbit at most this far
HOLD_TOL = 4e-15        # a centre this near where the lock left it was not moved since: what a
                        # modulated param's trip through its norm costs


def terms_of(v: dict) -> tuple[float, ...]:
    """What moves the landmarks: the values of `TERM_KEYS`."""
    return tuple(float(v[k]) for k in TERM_KEYS)


def _rules() -> mandelnative.Rules:
    """This module's constants, for the compiled search."""
    global _RULES
    if _RULES is None:
        _RULES = mandelnative.Rules(
            snap_trust=SNAP_TRUST, snap_faint=SNAP_FAINT, hold_shrink=HOLD_SHRINK, hold_turn=HOLD_TURN,
            reach_fine=REACH_FINE, reach_tiny=REACH_TINY, deepest=DEEPEST, snap_period=SNAP_PERIOD,
            snap_tries=SNAP_TRIES, snap_steps_max=SNAP_STEPS_MAX, hold_split=HOLD_SPLIT,
            hold_orbit=HOLD_ORBIT, reach_most=REACH_MOST)
    return _RULES


_RULES: mandelnative.Rules | None = None


def _snap(got: mandelnative.Landmark | None) -> Snap | None:
    return None if got is None else Snap(got[0], got[2], got[3], got[1])


def _plain(mark: Snap) -> mandelnative.Landmark:
    return mark.at, mark.by, mark.start, mark.period


def follow(mark: Snap, a: tuple, b: tuple, most: int = HOLD_NEWTONS) -> Snap | None:
    """The landmark `mark` of terms `a` (`terms_of`), followed to terms `b`: in one
    step where Newton's method is sure of it, else by halves. None at a wall, where it
    stops being one (its cycle no longer repels), across a change of Power, which
    has nothing between, and past `most` points solved for."""
    if a == b:
        return mark
    if a[-1] != b[-1]:
        return None
    if mandelnative.built():
        return _snap(mandelnative.follow(_rules(), _plain(mark), a, b, most))
    t, step, tries = 0.0, 1.0, 0
    while t < 1.0:
        tries += 1
        to = min(1.0, t + step)
        v = {k: x + (y - x) * to if to < 1.0 else y
             for k, x, y in zip(TERM_KEYS, a, b, strict=True)}
        got = _newton(mark.at, mark.start, mark.period, v, sure=True)
        if got is not None and abs(got.by - mark.by) <= HOLD_TURN * abs(mark.by):
            mark, t, step = got, to, step * 2.0
            continue
        step *= 0.5
        if step < 2.0 ** -HOLD_SPLIT or tries >= most:
            return None
    return mark


def hold_weight(zoom: float) -> float:
    """How much of a landmark's move the lock takes at `zoom`, 0 … 1: none with the
    whole set in view, all of it a few doublings in."""
    x = (math.log2(max(float(zoom), 1e-300)) - HOLD_FROM) / (HOLD_FULL - HOLD_FROM)
    x = min(max(x, 0.0), 1.0)
    return x * x * (3.0 - 2.0 * x)


@dataclass
class Hold:
    """One node's lock, kept on its values (`EffectState.held`), never saved.

    Two things move a term. A **setting** (a knob, a drive, the panel) moves its base, and
    the centre's base moves with it, so what is saved is a view on its landmark. A
    **performer** (a hand, an LFO) moves it off its base for a frame, and the centre
    rides along in what is drawn alone (`off`), so its base is left where the
    terms' bases want it."""

    terms: tuple = ()               # the terms' bases `mark` is at
    centre: complex | None = None   # the centre's base as this left it
    mark: Snap | None = None
    ride: Snap | None = None        # the landmark at the terms drawn, while they are off their bases
    rode: tuple = ()                # … and those terms
    home: tuple | None = None       # (mark, terms) a ride was last at before it met a wall and took
                                    # another landmark
    off: complex = 0j               # what is added to the centre drawn
    steps: float = 0.0              # the Steps drawn with, at least
    wait: float = 0.0               # s until the next search
    lost: bool = False              # past a wall, and no other landmark found yet

    def drop(self) -> None:
        self.ride, self.rode, self.home, self.off, self.steps = None, (), None, 0j, 0.0


def _bases(v: dict) -> dict:
    """The bases of `VIEW_KEYS`: what is saved, whatever a performer adds this
    frame. The values themselves on a dict no registry reads."""
    read = getattr(v, "base", None)
    return {k: v[k] for k in VIEW_KEYS} if read is None else {k: read(k) for k in VIEW_KEYS}


def centred(v: dict) -> Snap | None:
    """The landmark the view `v` is centred on, or None: `snap`'s search starts from
    points that escape, which this one does not. Of several that one point can
    be read as, the one that repeats soonest, the cheapest to follow."""
    looking = _centred(v)
    while True:
        try:
            next(looking)
        except StopIteration as done:
            return done.value


def _centred(v: dict) -> Generator[None, None, Snap | None]:
    """`centred`, yielding every `CENTRED_STEPS` steps of the orbit; at once where it is compiled."""
    p, s = int(v["power"]), float(v["slice"])
    here = complex(v["centre_x"], v["centre_y"])
    c, z = (complex(x) for x in terms(here, v))
    d, orbit = complex(s), []
    near = HOLD_ON * view_height(v["zoom"])
    if mandelnative.built():
        return _snap(mandelnative.centred(_rules(), here, near, terms_of(v)))
    for n in range(HOLD_ORBIT):
        if n % CENTRED_STEPS == 0:
            yield
        orbit.append((z, d))
        if not abs(z) < 4.0:
            return None
        for period in range(1, min(SNAP_PERIOD, n) + 1):
            start = n - period
            before = orbit[start - 1] if start else None
            if before is None and not s:
                continue                        # (z₀ is no point of the plane here)
            g, dg = (_meets(before[0], before[1], orbit[n - 1][0], orbit[n - 1][1], p) if before is not None
                     else (z - orbit[0][0], d - orbit[0][1]))
            if abs(g) <= near * abs(dg):
                got = _newton(here, start, period, v)
                if got is not None and abs(got.at - here) <= near:
                    return got
        d = p * z ** (p - 1) * d + (1.0 - s)
        z = z ** p + c
    return None


def _seek(h: Hold, v: dict, hop: bool = False) -> Snap | None:
    """A landmark to hold at view `v`: the one it is centred on, else the one that
    stands out near its middle. `hop`: one to go to instead, past a wall; the view
    is cut to it wherever it is, so it is looked for at the scale of the whole set,
    where a landmark is far from its next wall and cheap to follow. None too while
    the last search is recent (`HOLD_AGAIN`)."""
    if h.wait > 0.0:
        return None
    if hop:
        got = next((g for tall, side in HOP_LOOKS if (g := _snap_in(v, tall, side, HOP_ORBIT))), None)
        h.wait = HOLD_AGAIN
    else:
        # DEBT: lock-search-on-the-frame
        got = centred(v) or _snap_in(v, view_height(v["zoom"]), HOLD_STARTS)
    if got is None or got.steps_at(v["zoom"]) > max(steps(v), SNAP_STEPS_MAX):
        h.wait, got = HOLD_AGAIN, None
    return got


def _kept(mark: Snap | None, v: dict) -> Snap | None:
    """`mark`, unless a dive at `v`'s zoom needs more Steps there than the lock may
    ask for: so near a wall the picture is flat already."""
    if mark is None or mark.steps_at(v["zoom"]) > max(steps(v), SNAP_STEPS_MAX):
        return None
    return mark


def _with(v: dict, terms: tuple, centre: complex) -> dict:
    return {**v, **dict(zip(TERM_KEYS, terms, strict=True)),
            "centre_x": centre.real, "centre_y": centre.imag}


def hold(v: dict, was: complex, panned: complex, dt: float, rng: dict) -> None:
    """The lock, once a frame after the drives: `was` the centre's base before
    them, `panned` what Pan added to it, `rng` each param's (lo, hi)."""
    if not hasattr(v, "held"):
        return                                  # a plain dict: no node's values
    node: Any = v
    if not lock_on(v):
        node.held = None
        return
    base = _bases(v)
    to, centre = terms_of(base), was + panned
    h = node.held
    if h is None:
        h = node.held = Hold(terms=to, centre=was)
    h.wait = max(0.0, h.wait - max(dt, 0.0))
    w = hold_weight(base["zoom"])
    # a centre someone else moved (Snap, an undo, a load, a person) is where it is
    # wanted: the landmark is followed, and the view left there
    placed = h.centre is None or abs(was - h.centre) > HOLD_TOL
    drawn = terms_of(v)
    h.lost = h.lost and not placed
    if w <= 0.0:
        h.terms, h.centre, h.mark, h.lost = to, centre, None, False
        h.drop()
        return
    near = HOLD_NEAR * view_height(base["zoom"])
    if h.mark is not None and not placed and abs(h.mark.at - centre) > near:
        h.mark = None
        h.drop()
    if to != h.terms:
        if h.mark is None and not placed and not h.lost:
            h.mark = _seek(h, _with(base, h.terms, centre))
        got = _kept(follow(h.mark, h.terms, to), base) if h.mark is not None else None
        shift = 0j
        if not placed:
            if got is not None:
                assert h.mark is not None
                shift = got.at - h.mark.at
            elif h.mark is not None or h.lost:
                got = _seek(h, _with(base, to, centre), hop=True)
                h.lost = got is None
                if got is not None:
                    shift = got.at - centre
        elif got is not None and abs(got.at - centre) > near:
            got = None
        shift *= w
        # clamped as a drive is; written on the values, which the param takes
        # as its base's move
        for key, d, at in (("centre_x", shift.real, centre.real),
                           ("centre_y", shift.imag, centre.imag)):
            if d:
                lo, hi = rng[key]
                v[key] = float(v[key]) + (min(max(at + d, lo), hi) - at)
        centre += shift
        need = got.steps_at(base["zoom"]) if got is not None and not placed else 0
        if need > steps(base):
            v["iters"] = min(float(v["iters"]) + need - float(base["iters"]), rng["iters"][1])
            base["iters"] = float(need)
        h.mark, h.terms = got, to
        h.drop()
    h.centre = centre
    if drawn == to:
        h.drop()
        return
    _ride(h, base, centre, to, drawn, w)


def _ride(h: Hold, base: dict, centre: complex, at: tuple, to: tuple, w: float) -> None:
    """The centre drawn while the terms drawn, `to`, are off their bases, `at`."""
    if h.mark is None:
        h.mark = _seek(h, _with(base, at, centre))
        if h.mark is None:
            return
    if h.ride is None:
        h.ride, h.rode = h.mark, at
    got = None
    if h.home is not None:                      # back from past a wall?
        got = _kept(follow(h.home[0], h.home[1], to, HOME_NEWTONS), base)
        if got is not None:
            h.home = None
    if got is None:
        got = _kept(follow(h.ride, h.rode, to), base)
        if got is None:
            if h.wait > 0.0:
                return                          # (drawn where it was until the next search)
            found = _seek(h, _with(base, to, centre + h.off), hop=True)
            if found is None:
                return
            h.home = h.home or (h.ride, h.rode)
            got = found
    h.ride, h.rode = got, to
    # on another landmark the view is centred on it; on its own, as far off as it is set
    want = got.at - centre if h.home is not None else got.at - h.mark.at
    h.off, h.steps = w * want, float(got.steps_at(base["zoom"]))


def shown(v: dict) -> dict:
    """The values the pass draws: `v`, with the centre and the Steps its lock rides
    a performer's terms with."""
    h = getattr(v, "held", None)
    if h is None or not (h.off or h.steps > steps(v)):
        return v
    return {**v, "centre_x": float(v["centre_x"]) + h.off.real,
            "centre_y": float(v["centre_y"]) + h.off.imag,
            "iters": max(float(v["iters"]), h.steps)}


# ---- how far a term may travel ----

# the terms a safe range is given for, each with its place in `TERM_KEYS`
REACH_KEYS = tuple((k, TERM_KEYS.index(k)) for k in ("c_x", "c_y", "z0_x", "z0_y", "slice"))
_SLICE = TERM_KEYS.index("slice")
REACH_VIEW = 0.5        # view heights: a landmark that slid this far has left the view's middle for its edge
REACH_FINE = 1.0 / 128  # a wall is one where a step this share of the way there cannot be followed
REACH_FIRST = 1.0 / 16  # the first step looked at, as a share of the param's room, where the lock holds
REACH_TINY = 1e-15      # a step under this moves nothing in float64
REACH_MOST = 200        # the most points solved for along one way: past it the range ends short
REACH_REST = 0.3        # s a view is still before it is measured
REACH_MS = 0.5          # ms of a read spent on it: a round takes from one read to about 150
REACH_APART = 0.004     # s from one read's share of the work to the next's
HELD_ZOOM = 2.0 ** HOLD_FULL        # from here in the lock holds in full
WALL, DRIFT, END = "wall", "drift", "end"       # what stops a range: `Reach`
_WHY = (END, WALL, DRIFT)       # … in the compiled march's numbers


def idle(v: dict) -> tuple[str, ...]:
    """The keys the picture does not read at the values `v`: c and its drive at
    Slice 0, z₀ and its at Slice 1."""
    s = float(v["slice"])
    off = "c_" if s <= 0.0 else "z0_" if s >= 1.0 else ""
    return tuple(k for pair in DRIVES for k in pair if off and k.startswith(off))


def lock_on(v: dict) -> bool:
    return int(v.get("lock", 0)) == 1


def _march(mark: Snap, at: tuple, i: int, end: float, first: float, v: dict, hold: float, cap: float,
           zoom: float) -> Generator[None, None, tuple[float, str]]:
    """How far term `i` of `at` (`terms_of`) may go towards `end` with the picture kept,
    and what stops it (`WALL`, `DRIFT`, or `END`, the param's own). The landmark `mark` is
    followed out from `first`, in steps that grow while it can be and shrink
    where it cannot, and yields before each: a range stops short of what
    stops it. `hold`: the share of the landmark's move the lock takes; where it takes any, a landmark that
    needs more than `cap` Steps to `zoom` is a wall too."""
    way, room = math.copysign(1.0, end - at[i]), abs(end - at[i])
    slack = REACH_VIEW * view_height(v["zoom"])
    here, terms, gone, step, grow = mark, at, 0.0, min(first, room), 8.0
    for _ in range(REACH_MOST):
        if gone >= room:
            return room, END
        yield
        to = min(gone + step, room)
        there = (*at[:i], end if to >= room else at[i] + way * to, *at[i + 1:])
        got = follow(here, terms, there, 1)
        if got is None or (hold > 0.0 and got.steps_at(zoom) > cap):
            why = WALL
        elif (1.0 - hold) * abs(got.at - mark.at) > slack:
            why = DRIFT
        else:
            here, terms, gone, step = got, there, to, step * grow
            continue
        if step <= max(REACH_FINE * gone, REACH_TINY):
            return gone, why
        step, grow = step / 4.0, 2.0
    return (room, END) if gone >= room else (gone, WALL)


class View(NamedTuple):
    """What a safe range hangs on: the bases of the terms, where the view is, its zoom, whether the
    lock is on and how many Steps it may ask for."""

    terms: tuple[float, ...]
    centre: complex
    zoom: float
    lock: bool
    cap: float

    @property
    def held(self) -> bool:
        """The lock takes the whole of a landmark's move."""
        return self.lock and self.zoom >= HELD_ZOOM


class Span(NamedTuple):
    """One term's safe range: its low and high ends, what stops it at each, and the view it was
    measured in. `deep`: measured for a dive to the deepest zoom (`Reach._round`), so with the lock
    held it is good at any."""

    lo: float
    hi: float
    why_lo: str
    why_hi: str
    of: View
    deep: bool

    def current(self, i: int, now: View) -> bool:
        """Whether it holds in view `now`: nothing but its own term, `TERM_KEYS`' `i`, has moved since,
        and with it what the lock moved after it. A move of the term itself leaves its ends where they are."""
        was = self.of
        if now.lock != was.lock or now.cap < was.cap or any(a != b for j, (a, b) in enumerate(zip(now.terms, was.terms, strict=True))
                                       if j != i):
            return False
        moved = now.terms[i] != was.terms[i]
        if now.centre != was.centre and not (moved and now.lock):
            return False
        return now.zoom == was.zoom or (self.deep and now.held and was.held)


@dataclass
class Reach:
    """How far each term of one node may move with the picture kept (`EffectState.reach`), worked
    out while its strip is on show and the view has rested `REACH_REST`, a little a read. While a base
    moves nothing is worked out: a read compares the view and no more.

    `spans`: by key, each in place once it is found, and shown only while it is `Span.current`.
    `rough`: no landmark is at the middle of the view, so there is none to measure by."""

    spans: dict[str, Span] = field(default_factory=dict)
    rough: bool = False
    seen: View | None = None        # the view at the last read
    since: float = 0.0              # when it came to that
    done: View | None = None        # the last view measured whole
    work: Generator[None, None, None] | None = None
    next: float = 0.0               # the time the next share of the work may start
    said: tuple[View, dict[str, Any]] | None = None     # the last `reading` of a view measured whole

    def read(self, view: View, v: dict, held: Hold | None, spec, now: float) -> None:
        """Do this read's share of the work: `v` the bases of the view, `held` its lock's state."""
        if view != self.seen:
            self.seen, self.since, self.work = view, now, None
            return
        if view == self.done or now - self.since < REACH_REST or now < self.next:
            return
        if self.work is None:
            if self._settled(view):
                self.done = view
                return
            self.work = self._round(view, dict(v), held, _ranges(spec))
        until = time.perf_counter() + REACH_MS / 1e3
        while time.perf_counter() < until:
            if next(self.work, self) is self:
                self.work, self.done = None, view
                return
        self.next = now + REACH_APART

    def _settled(self, view: View) -> bool:
        """Whether every range there is to have is current and measured from here: a dive under a held lock."""
        keys = _read(view.terms)
        return not self.rough and all(
            k in self.spans and self.spans[k].of.terms == view.terms and self.spans[k].current(i, view)
            for k, i in keys)

    def _round(self, view: View, v: dict, held: Hold | None, rng: dict) -> Generator[None, None, None]:
        at, w = view.terms, hold_weight(view.zoom) if view.lock else 0.0
        height = view_height(view.zoom)
        mark = held.mark if w > 0.0 and held is not None and held.terms == at else None
        if mark is None or abs(mark.at - view.centre) > HOLD_NEAR * height:
            mark = yield from _centred(v)
        self.rough = mark is None       # DEBT: reach-off-a-landmark
        if mark is None:
            return
        # a landmark's Steps grow with the zoom, so a wall they make comes nearer in a dive: measured for
        # the deepest one, a little short of what holds here, it need not be measured again on the way
        deep = mark.steps_at(DEEPEST) <= view.cap
        zoom = DEEPEST if deep else view.zoom
        rays = [(key, i, end, self._first(key, i, end, side, at, w, height))
                for key, i in _read(at) for side, end in enumerate(rng[key])]
        got: list[tuple[float, str]] = []
        if mandelnative.built():
            yield
            got = [(far, _WHY[why]) for far, why in mandelnative.march(
                _rules(), _plain(mark), at, (REACH_VIEW * height, w, view.cap, zoom),
                [(i, end, first) for _key, i, end, first in rays])]
        for n, (key, i, end, first) in enumerate(rays):
            if len(got) == n:
                got.append((yield from _march(mark, at, i, end, first, v, w, view.cap, zoom)))
            if n % 2 == 0:                      # (a term's low end, then its high one)
                continue
            (down, why_lo), (up, why_hi) = got[n - 1:n + 1]
            self.spans[key] = Span(at[i] - down, at[i] + up, why_lo, why_hi, view, deep)

    def _first(self, key: str, i: int, end: float, side: int, at: tuple, w: float, height: float) -> float:
        """The first step looked at from `at` towards the param's `end`: half the way to the end last found."""
        was = self.spans.get(key)
        near = abs(was[side] - at[i]) if was else 0.0
        return (near / 2.0 if near > REACH_TINY else
                REACH_FIRST * abs(end - at[i]) if w >= 1.0 else REACH_VIEW * height)


def _read(terms: tuple) -> list[tuple[str, int]]:
    """The terms the picture reads at `terms`, each its key and its place in them."""
    off = idle({"slice": terms[_SLICE]})
    return [(k, i) for k, i in REACH_KEYS if k not in off]


SAYS_HELD = "Lock on: safe to the nearest wall, where the view cuts to another landmark."
SAYS_PART = "Lock on, but this far out it leaves the set where it is. It holds in full from 8× in."
SAYS_FREE = "Lock off: the deeper the view, the less a move keeps."
SAYS_ROUGH = "No landmark at the middle of the view, so nothing to measure by. Snap finds one."


def reading(spec, v: Any, now: float) -> dict[str, Any]:
    """What node `v`'s strip shows beside its values: the keys the picture does not read
    (``idle``), the ends each term may move between with the picture kept (``spans``: low, high, what
    stops it at each) and what those are of, in words (``says``). A read a frame while the strip is on show
    does the work, once the view rests (`Reach`)."""
    base = _bases(v)
    lock = lock_on(v)
    if not hasattr(v, "reach"):
        return {"idle": list(idle(base)), "spans": {}, "says": "", "picks": picks(base)}
    got = v.reach
    if got is None:
        got = v.reach = Reach()
    zoom = float(base["zoom"])
    view = View(terms_of(base), complex(base["centre_x"], base["centre_y"]), zoom, lock,
                float(max(steps(base), SNAP_STEPS_MAX)) if lock else 0.0)
    if got.said is not None and view == got.done == got.said[0]:
        return got.said[1]                  # at rest and measured: as it was
    got.read(view, base, v.held, spec, now)
    out: dict[str, Any] = {"idle": list(idle(base)), "spans": {}, "says": "", "picks": picks(base)}
    out["spans"] = {k: list(got.spans[k][:4]) for k, i in _read(view.terms)
                    if k in got.spans and got.spans[k].current(i, view)}
    out["says"] = (SAYS_ROUGH if got.rough and got.done == view else SAYS_FREE if not lock
                   else SAYS_HELD if view.held else SAYS_PART)
    if got.done == view:
        got.said = (view, out)
    return out


def _ranges(spec) -> dict[str, tuple[float, float]]:
    """Each param's (lo, hi) in the file `spec`."""
    return {p.key: (p.lo, p.hi) for p in spec.params}


NEXT_LOOKS = 8          # Next's searches: a ring of this many views over the whole set
NEXT_APART = 0.05       # plane units: nearer than this, two landmarks are one place


def landmarks(v: dict) -> list[Snap]:
    """Places worth diving into in the set the values `v` make, whatever its Power,
    Slice, c and z₀: the landmarks that stand out over the whole of it, in order round
    it. The same list for the same terms."""
    out: list[Snap] = []
    for i in range(NEXT_LOOKS):
        at = 0.75 * cmath.exp(2j * math.pi * i / NEXT_LOOKS)
        got = _snap_in({**v, "centre_x": at.real, "centre_y": at.imag}, 1.5, HOLD_STARTS, HOP_ORBIT)
        if got is not None and got.steps <= SNAP_STEPS_MAX and all(
                abs(got.at - o.at) > NEXT_APART for o in out):
            out.append(got)
    return sorted(out, key=lambda m: cmath.phase(m.at))


def next_landmark(v: dict) -> Snap | None:
    """The one of `landmarks` after the one the view is centred on; the first from
    anywhere else, None with none."""
    all_ = landmarks(v)
    here = complex(v["centre_x"], v["centre_y"])
    at = next((i for i, m in enumerate(all_) if abs(m.at - here) < 1e-12), -1)
    return all_[(at + 1) % len(all_)] if all_ else None


def point_at(v: dict) -> int:
    """The picker's choice for the values `v`: 1 + the index in `DIVE_POINTS`
    of the point the view is centred on, 0 at none."""
    z0 = complex(v["z0_x"], v["z0_y"])
    here, c = complex(v["centre_x"], v["centre_y"]), complex(v["c_x"], v["c_y"])
    for i, pt in enumerate(DIVE_POINTS):
        if (here == pt.at and int(v["power"]) == pt.power and z0 == pt.z0
                and float(v["slice"]) == pt.slice and pt.c in (None, c)):
            return i + 1
    return 0


KIND_WORDS = ("Mandelbrot", "Off-centre", "Julia", "Tilt")
PICKS_NONE = "None in this set. Next goes round its own landmarks."


def set_of(power: int, slice_: float, z0: complex) -> str:
    """The set a view is in, in words: its Power and its kind (Mandelbrot at Slice 0, off-centre
    with z₀ off zero, Julia at 1, a tilt between)."""
    kind = (0 if z0 == 0 else 1) if slice_ <= 0.0 else 2 if slice_ >= 1.0 else 3
    return f"{KIND_WORDS[kind]} · Power {power}"


def picks(v: dict) -> dict[str, dict[str, Any]]:
    """The dive points as the picker lays them out at the values `v`: by its key, the set the view is in
    (``here``), the choices in that set (``in``), the rest (``rest``), the words for
    none (``none``) and the name of their pictures (``pictures``, `pickpics`)."""
    return _picks(set_of(int(v["power"]), float(v["slice"]), complex(v["z0_x"], v["z0_y"])))


@functools.lru_cache(maxsize=64)
def _picks(here: str) -> dict[str, dict[str, Any]]:
    near = [i for i, pt in enumerate(DIVE_POINTS, 1) if set_of(pt.power, pt.slice, pt.z0) == here]
    return {DIVE_AT: {"here": here, "in": near, "none": PICKS_NONE, "pictures": f"mandel.{DIVE_AT}",
                      "rest": [i for i in range(1, len(DIVE_POINTS) + 1) if i not in near]}}


def declare(r, name: str, label: str, group: str, _values: dict | None = None) -> None:
    """Node `name`'s dive-point picker and its Snap on registry `r`, beside the
    params its file declares. Neither is saved: they write the file's params
    (their bases, so a route on one rides on) and the picker reads back which
    point those say. A pan or a term's drive would carry the view off the
    point, so each is brought to rest."""
    mandelnative.say_why_not()

    def put(**to) -> None:
        for key, x in to.items():
            p = r.get(f"{name}.{key}")
            if p is not None:
                p.set(x)

    def now() -> dict:
        # held, the centre is where the terms' bases want it (`Hold`)
        lock = r.get(f"{name}.lock")
        base = lock is not None and int(lock.value) == 1
        return {k: r[f"{name}.{k}"].base if base else r[f"{name}.{k}"].value for k in VIEW_KEYS}

    def go(i) -> None:
        if not 1 <= int(i) <= len(DIVE_POINTS):
            return
        pt = DIVE_POINTS[int(i) - 1]
        to = {} if pt.c is None else {"c_x": pt.c.real, "c_y": pt.c.imag}
        put(power=pt.power, slice=pt.slice, z0_x=pt.z0.real, z0_y=pt.z0.imag, zoom=1.0,
            centre_x=pt.at.real, centre_y=pt.at.imag, iters=float(pt.steps), **to,
            **{rate: 0.0 for _term, rate in DRIVES})

    def to_nearest() -> None:
        land(snap)

    def to_next() -> None:
        land(next_landmark)

    def land(find) -> None:
        v = now()
        got = find(v)
        if got is not None:
            put(centre_x=got.at.real, centre_y=got.at.imag,
                iters=float(min(max(steps(v), got.steps), max(steps(v), SNAP_STEPS_MAX))),
                **{rate: 0.0 for _term, rate in DRIVES})

    r.enum(f"{name}.{DIVE_AT}", f"{label} dive point", lambda: point_at(now()), go,
           [NO_POINT, *(pt.name for pt in DIVE_POINTS)], group=group,
           persist=False, modulatable=False,
           tip="Goes to a place worth diving into, at zoom 1, with the Steps it needs: "
               "then turn Dive up. Free: the view is at none of them.")
    r.trigger(f"{name}.{DIVE_SNAP}", f"{label} snap", to_nearest, group=group,
              modulatable=False,
              tip="Moves the centre onto the nearest spiral, star or branch point, where a "
                  "dive never runs into black or flat colour, and raises Steps to what it "
                  "needs. Zoom stays.")
    r.trigger(f"{name}.{DIVE_NEXT}", f"{label} next landmark", to_next, group=group,
              modulatable=False,
              tip="Goes to the next spiral, star or branch point round the set as it is now, "
                  "at any Power, Slice, c and z₀, and raises Steps to what it needs. Zoom stays.")


# ---- the reference orbit ----

@dataclass
class Reference:
    """The reference orbit uploaded for one effect instance: the point Q it is
    at, the terms it was made under, its length, its texture."""

    q: complex = 0j
    key: tuple = ()
    n: int = 0
    orbit: np.ndarray = field(default_factory=lambda: np.zeros(1, np.complex128))
    grow: np.ndarray = field(default_factory=lambda: np.zeros(1, np.complex128))      # `growth`
    tex: moderngl.Texture | None = None

    def stale(self, v: dict, aspect: float) -> bool:
        """New terms, a longer cap than an orbit that ran it out, or the point
        out of the view."""
        if self.tex is None or self.key != terms_key(v):
            return True
        half = 0.5 * view_height(v["zoom"])
        d = complex(v["centre_x"], v["centre_y"]) - self.q
        return abs(d.real) > half * aspect or abs(d.imag) > half

    def make(self, ctx: moderngl.Context, v: dict) -> None:
        """Compute the orbit at the view's centre and upload it."""
        self.q = complex(v["centre_x"], v["centre_y"])
        self.key = terms_key(v)
        c, z0 = terms(self.q, v)
        orbit = reference_orbit(c, z0, int(v["power"]), steps(v))
        self.n = len(orbit) - 1
        self.orbit, self.grow = orbit, growth(orbit, int(v["power"]), float(v["slice"]))
        rows = -(-len(orbit) // REF_W)
        data = np.zeros((rows * REF_W, 2), np.float32)
        data[:len(orbit)] = orbit.view(np.float64).reshape(-1, 2)    # (re, im) pairs
        if self.tex is not None and self.tex.size != (REF_W, rows):
            self.tex.release()
            self.tex = None
        if self.tex is None:
            self.tex = ctx.texture((REF_W, rows), 2, dtype="f4")
            self.tex.filter = (moderngl.NEAREST, moderngl.NEAREST)
        self.tex.write(data.tobytes())

    def release(self) -> None:
        if self.tex is not None:
            self.tex.release()
            self.tex = None


def terms_key(v: dict) -> tuple:
    """What a reference orbit depends on besides where it is."""
    return (int(v["power"]), steps(v), float(v["slice"]),
            float(v["c_x"]), float(v["c_y"]), float(v["z0_x"]), float(v["z0_y"]))


# ---- the pass ----

# a file's own reads of the picture wired in, straight or by the lib's helpers
READS_INPUT = re.compile(r"\b(?:u_src|src|here|field_in|reach|pushed)\b")
KEPT = 3        # the sizes one instance keeps a picture at: the frame's, the faces', a thumbnail's
# the uniforms that say where or how the picture is drawn, not what it is: the
# samplers (`picture_key` says what the orbit's holds), the tiles, the steps the
# view shares (worked out from what the key holds), and what only the picture
# under it is read by, unseen at mix 1
HOW = frozenset({"u_head", "u_head_a", "u_head_saved", "u_head_sa", "u_head_since", "u_head_lim", "u_head_lw",
                 "u_head_est", "u_src", "u_ref", "u_tiles", "u_tiles_on", "u_pass", "u_scaled", "u_origin", "u_mix", "u_blend"})

TILES_FS = """
#version 330
uniform sampler2D u_border;   // the packed border pass: 64 slots a tile along x, r 1 inside
out vec4 f_color;
void main() {
    ivec2 t = ivec2(gl_FragCoord.xy);
    float every = 1.0;
    for (int i = 0; i < 64; i++)
        every = min(every, texelFetch(u_border, ivec2(t.x * 64 + i, t.y), 0).r);
    if (every < 0.5) discard;     // only a flagged tile is drawn (and counted)
    f_color = vec4(1.0, 0.0, 0.0, 1.0);
}
"""


@dataclass
class Target:
    """A texture and its framebuffer at one size, remade when it changes."""

    size: tuple[int, int] = (0, 0)
    tex: moderngl.Texture | None = None
    fbo: moderngl.Framebuffer | None = None

    def at(self, ctx: moderngl.Context, size: tuple[int, int], dtype: str = "f2"
           ) -> moderngl.Framebuffer:
        if self.fbo is None or self.size != tuple(size):
            self.release()
            self.tex = ctx.texture(size, 4, dtype=dtype)
            self.tex.repeat_x = self.tex.repeat_y = False
            self.fbo = ctx.framebuffer(color_attachments=[self.tex])
            self.size = (int(size[0]), int(size[1]))
        return self.fbo

    def release(self) -> None:
        for res in (self.fbo, self.tex):
            if res is not None:
                res.release()
        self.fbo = self.tex = None
        self.size = (0, 0)


@dataclass
class Kept:
    """One size's picture and what it was drawn from (`key`). `target` is empty
    after a pass that drew straight into its output."""

    target: Target = field(default_factory=Target)
    key: tuple | None = None          # None: drawn from something `key` does not say


@dataclass
class SkipGate:
    """Whether the skip runs this pass: on while at
    least `SKIP_MIN` of the tiles come back flagged; else resting, with one
    pass in `SKIP_PROBE` run with it to look again. Each run of the tiles
    pass is counted by a samples query (`issue`), read `SKIP_LAG` passes
    later (`read`). A context with no samples queries keeps it on."""

    on: bool = True
    rest: int = 0                     # passes since the last probe while off
    zoom: float = 1.0                 # the zoom it last looked at
    pending: list = field(default_factory=list)       # [query, tiles, age]
    # read queries, used again: moderngl 5's Query has no release, so a query
    # once made lives as long as its context. `Gl.state` hands every gate on a
    # chain the chain's one pool, and a gate let go returns its queries there, so a
    # patch switched away and back makes no new ones
    free: list = field(default_factory=list)
    flagged: float | None = None      # the last share read back
    queries: bool = True              # False once a query could not be made

    def want(self, zoom: float = 1.0) -> bool:
        """Run the skip this pass? Resting, it probes every `SKIP_PROBE`
        passes, and at once when the zoom has moved a doubling since it
        last looked (a dive into a place it may pay)."""
        if self.on:
            self.zoom = zoom
            return True
        self.rest += 1
        if self.rest >= SKIP_PROBE or abs(math.log2(max(zoom, 1e-300) / self.zoom)) >= 1.0:
            self.rest, self.zoom = 0, zoom
            return True
        return False

    def issue(self, ctx: moderngl.Context, tiles: int):
        """A samples query for this pass's tiles pass, or None."""
        if not self.queries:
            return None
        try:
            q = self.free.pop() if self.free else ctx.query(samples=True)
        except Exception:  # noqa: BLE001 — no queries: the skip just stays on
            self.queries = False
            self.on = True
            return None
        self.pending.append([q, max(1, int(tiles)), 0])
        return q

    def read(self) -> None:
        """Age the queries a pass; read those `SKIP_LAG` old."""
        keep = []
        for item in self.pending:
            item[2] += 1
            if item[2] <= SKIP_LAG:
                keep.append(item)
                continue
            q, tiles, _ = item
            try:
                share = float(q.samples) / tiles
                self.flagged, self.on = share, share >= SKIP_MIN
            except Exception:  # noqa: BLE001
                self.queries, self.on = False, True
            self.free.append(q)
        self.pending = keep

    def release(self) -> None:
        """Return every query, read or not, to the pool (`free`, the chain's):
        a later gate begins it again, which drops a result still pending."""
        self.free.extend(q for q, _, _ in self.pending)
        self.pending = []


@dataclass
class State:
    """One effect instance's GL objects on one chain."""

    ref: Reference = field(default_factory=Reference)
    # (size, dtype) → the picture made at it, the one used last at the end: the
    # faces, the frame and a thumbnail each ask for their own
    kept: dict[tuple, Kept] = field(default_factory=dict)
    border: Target = field(default_factory=Target)    # the skip's first pass
    tiles: Target = field(default_factory=Target)     # one texel a tile
    gate: SkipGate = field(default_factory=SkipGate)  # the skip turns itself off
    stats: dict = field(default_factory=dict)         # the last pass's choices (tools, tests)

    def at(self, size: tuple[int, int], dtype: str) -> Kept:
        """The picture kept at `size`, an empty one when there is none; the one
        longest unused goes when there are more than `KEPT`."""
        slot = (size, dtype)
        got = self.kept[slot] = self.kept.pop(slot, None) or Kept()
        while len(self.kept) > KEPT:
            self.kept.pop(next(iter(self.kept))).target.release()
        return got

    def release(self) -> None:
        for t in (self.ref, self.border, self.tiles, self.gate, *(k.target for k in self.kept.values())):
            t.release()
        self.kept.clear()


@dataclass
class Gl:
    """Everything this module made on one chain's context: the tiles program
    and each instance's `State`. Lives on the chain (`FxChain.mandel`)."""

    states: dict[str, State] = field(default_factory=dict)
    tiles_prog: moderngl.Program | None = None
    tiles_vao: moderngl.VertexArray | None = None
    queries: list = field(default_factory=list)       # the skip gates' query pool
    max_px: int = 0                                   # the context's largest target side
    keep: bool = True                                 # False draws every pass (a tool timing them)

    def state(self, name: str) -> State:
        got = self.states.get(name)
        if got is None:
            got = self.states[name] = State(gate=SkipGate(free=self.queries))
        return got

    def fits(self, ctx: moderngl.Context, w: int) -> bool:
        """Whether the packed border pass (`BORDER` px a tile across)
        fits a target this context can make, for a render `w` px wide — over
        about 4096 px (an ultrawide output at Size 1080) it does not, and the
        pass runs without the skip."""
        if not self.max_px:
            info = getattr(ctx, "info", {}) or {}
            sides = [int(info.get("GL_MAX_TEXTURE_SIZE", 0) or 0)]
            dims = info.get("GL_MAX_VIEWPORT_DIMS")
            if dims:
                sides.append(int(min(dims)))
            self.max_px = min((x for x in sides if x > 0), default=8192)
        return -(-w // TILE) * BORDER <= self.max_px

    def prune(self, names) -> None:
        """Release every instance's objects that is not among `names` (a
        node deleted, a patch loaded without it)."""
        for name in [n for n in self.states if n not in names]:
            self.states.pop(name).release()

    def tiles(self, ctx: moderngl.Context):
        if self.tiles_prog is None:
            self.tiles_prog = ctx.program(vertex_shader=QUAD_VS, fragment_shader=TILES_FS)
            self.tiles_vao = ctx.vertex_array(self.tiles_prog, [])
            _set(self.tiles_prog, "u_border", 0)
        assert self.tiles_vao is not None
        return self.tiles_prog, self.tiles_vao

    def release(self) -> None:
        for s in self.states.values():
            s.release()
        self.states.clear()
        for res in (self.tiles_vao, self.tiles_prog):
            if res is not None:
                res.release()
        self.tiles_prog = self.tiles_vao = None


def tick(chain) -> None:
    """Once a frame (`FxChain.tick`): free the objects of instances that no
    longer exist, and drop them all after a hot reload of this module (a live
    `Gl` of the old class, its helpers and its tile program built from the
    old source) — rebuilt on next use."""
    gl = getattr(chain, "mandel", None)
    if gl is None:
        return
    if type(gl) is not Gl:
        gl.release()
        chain.mandel = None
        return
    if gl.states:
        gl.prune(chain.state.specs)


def gl_of(chain) -> Gl:
    """The chain's `Gl`, made on first use (a chain from before a hot reload of
    fx.py has none yet)."""
    got = getattr(chain, "mandel", None)
    if got is None:
        got = chain.mandel = Gl()
    return got


def _set(prog: moderngl.Program, name: str, value) -> None:
    if name in prog:
        cast(moderngl.Uniform, prog[name]).value = value


def _get(prog: moderngl.Program, name: str) -> Any:
    return cast(moderngl.Uniform, prog[name]).value if name in prog else None


def _tex(t: Target | Reference) -> moderngl.Texture:
    assert t.tex is not None
    return t.tex


def picture_key(chain, name: str, prog: moderngl.Program, said: dict, valid: bool) -> tuple | None:
    """Everything the pass's picture depends on, or None when that is more than
    this can say: a mix, a blend or a file that reads the picture under it, or a
    program reading a uniform not in `said`, not a param and not in `HOW` (a
    clock, the aux, a field wired to a knob; the driver drops those a file
    never reads). `said`: the uniforms `run` sets."""
    v = chain.state.nodes[name]
    if float(v["mix"]) != 1.0 or int(v["blend"]) != 0 or READS_INPUT.search(chain.state.specs[name].source):
        return None
    reads = {k for k in prog if isinstance(prog[k], moderngl.Uniform)} - HOW
    params = {p.uniform: v[p.key] for p in chain.state.specs[name].params if p.uniform in reads}
    params.update((k, x) for k, x in said.items() if k in reads)
    params.update((k, _get(prog, k)) for k in ("u_res", "u_opaque") if k in reads)
    if reads - params.keys():
        return None
    return (prog, valid, *sorted(params.items()))


def run(chain, name: str, prog: moderngl.Program, vao: moderngl.VertexArray,
        src: moderngl.Texture, dst: moderngl.Framebuffer, aux: moderngl.Texture | None = None) -> None:
    """The effect's pass (from `FxChain.run_one`, every uniform of the file
    already set): the tier's uniforms, the skip's two pre-passes when valid,
    the picture at the Size's lines, and the upscale into `dst`. A pass that
    would draw the picture the last one at its size drew copies that one."""
    ctx = chain.ctx
    gl = gl_of(chain)
    st = gl.state(name)
    v = shown(chain.state.values[name])
    vx, vy, vw, vh = (int(x) for x in dst.viewport)
    w, h = render_size(int(v["size"]), vw, vh)
    direct = (w, h) == (vw, vh)
    pert = perturbs(v)
    if pert:
        if st.ref.stale(v, w / h):
            st.ref.make(ctx, v)
            st.stats["references"] = st.stats.get("references", 0) + 1
        shift = complex(v["centre_x"], v["centre_y"]) - st.ref.q
        c, z0 = terms(st.ref.q, v)
    else:
        shift = 0j
        c, z0 = complex(v["c_x"], v["c_y"]), complex(v["z0_x"], v["z0_y"])
    said = {"u_iters": float(steps(v)), "u_perturb": int(pert), "u_ref_n": int(st.ref.n) if pert else 0,
            "u_view_x": float(v["centre_x"]), "u_view_y": float(v["centre_y"]),
            "u_shift_x": float(shift.real), "u_shift_y": float(shift.imag),
            "u_ref_cx": float(c.real), "u_ref_cy": float(c.imag),
            "u_ref_zx": float(z0.real), "u_ref_zy": float(z0.imag),
            "u_lines": int(h), "u_width": int(w)}
    scaled = int((w, h) != tuple(src.size))
    valid = skip_valid(v) and gl.fits(ctx, w)
    # a pass at the output's own size is kept in the output's own format, so
    # the copy is the picture to the bit
    atts = dst.color_attachments or ()
    dtype = atts[0].dtype if direct and atts else "f2"
    key = picture_key(chain, name, prog, said, valid) if gl.keep else None
    if key is not None and pert:
        # u_shift, u_ref_n and the terms do not name the orbit a pan left behind
        key += (st.ref.q, st.ref.key)
    kept = st.at((w, h), dtype)
    same = key is not None and kept.key == key
    if same and kept.target.tex is not None:
        st.stats["kept"] = st.stats.get("kept", 0) + 1
        chain.upscale(kept.target.tex, dst)
        return
    kept.key = key
    for k, x in said.items():
        _set(prog, k, x)
    if pert:
        _tex(st.ref).use(location=2)
        _set(prog, "u_ref", 2)
        pixel = view_height(v["zoom"]) / h
        head = shared_steps(st.ref.orbit, st.ref.grow, int(v["power"]), steps(v),
                            abs(shift) + 0.5 * pixel * math.hypot(w, h), PERIOD_EPS * pixel)
        st.stats["shared"] = head.steps
        for k, x in (("u_head", head.steps), ("u_head_a", (head.a.real, head.a.imag)),
                     ("u_head_saved", head.saved), ("u_head_sa", (head.a_saved.real, head.a_saved.imag)),
                     ("u_head_since", head.since), ("u_head_lim", head.lim),
                     ("u_head_lw", head.lw), ("u_head_est", head.est)):
            _set(prog, k, x)
    if valid:
        st.gate.read()
    skip = valid and st.gate.want(float(v["zoom"]))
    st.stats.update(size=(w, h), perturb=pert, skip=skip, skip_valid=valid,
                    flagged=st.gate.flagged)
    _set(prog, "u_tiles_on", 0)
    if skip:
        # the borders, flags only: the effect's own output, unblended
        mix, blend, opaque = (_get(prog, k) for k in ("u_mix", "u_blend", "u_opaque"))
        tw, th = -(-w // TILE), -(-h // TILE)
        fbo = st.border.at(ctx, (tw * BORDER, th), dtype="f1")
        fbo.use()
        _set(prog, "u_pass", 1)
        _set(prog, "u_mix", 1.0)
        _set(prog, "u_blend", 0)
        _set(prog, "u_opaque", 1)
        _set(prog, "u_scaled", 1)       # the packed target is no picture's size
        _set(prog, "u_origin", (0, 0))
        vao.render(moderngl.TRIANGLES, vertices=3)
        for k, x in (("u_mix", mix), ("u_blend", blend), ("u_opaque", opaque)):
            if x is not None:
                _set(prog, k, x)
        _tprog, tvao = gl.tiles(ctx)
        tfbo = st.tiles.at(ctx, (tw, th), dtype="f1")
        tfbo.use()
        tfbo.clear(0.0, 0.0, 0.0, 1.0)
        _tex(st.border).use(location=0)
        q = st.gate.issue(ctx, tw * th)
        if q is not None:
            with q:
                tvao.render(moderngl.TRIANGLES, vertices=3)
        else:
            tvao.render(moderngl.TRIANGLES, vertices=3)
        _tex(st.tiles).use(location=3)
        _set(prog, "u_tiles", 3)
        _set(prog, "u_tiles_on", 1)
        src.use(location=0)
    _set(prog, "u_pass", 0)
    if direct and not (same and atts):
        # straight into the output: a picture that moves is never copied, one
        # asked for a second time is drawn into its own target below
        kept.target.release()
        dst.use()
        _set(prog, "u_scaled", scaled)
        _set(prog, "u_origin", (vx, vy))
        vao.render(moderngl.TRIANGLES, vertices=3)
        return
    kept.target.at(ctx, (w, h), dtype).use()
    _set(prog, "u_scaled", scaled)
    _set(prog, "u_origin", (0, 0))
    vao.render(moderngl.TRIANGLES, vertices=3)
    # the chain's copy, read through its LINEAR sampler when the sizes differ
    chain.upscale(_tex(kept.target), dst)
