"""N-band graphic-EQ analyzer — the six-band chain, reshaped.

The per-band chain math is bands.py's: spectrum in,
`atk dec thr exp trn trim fn pre post` per band, N lanes out. What changed
is the shape. A band is not a fixed row of the BANDS table but a
`BandSpec` — centre frequency, Q and a weighting curve — and there are
1..N_MAX of them, added, removed and reordered at runtime.

The chain itself runs over arrays in analyzer_pool.py: an Analyzer's
per-band state (`env`, `peak`, … `out`, the shaper scratch `sc`) is a view
into the `Pool` that last stepped it — its own, when `step` runs it alone,
or the engine's, which steps every analyzer at once.

Band model. The stored form is (f, q): f is the geometric centre in Hz and
q = f / (hi − lo), the usual band-pass Q, so lo and hi are derived
(`edges`) and the centre sits at the log midpoint of the two — which is
exactly how the reference table's edges relate (SUB 20–60 has f = 34.6 Hz,
q = 0.87). f/q is what the layout schema carries, what a fader maps evenly
(f is log-scaled), and what an editor's drag handles want: move f and the
band keeps its shape. The edges are a readout.

Weighting. Each band owns a weight vector over the FFT bins, recomputed
only when f/q/curve change; band RMS is the weighted mean of the power
spectrum under it, read off the smoothed linear magnitude (`_matrix`), never
through dB. `RECT` is the reference's band — every bin between the edges at
the reference's exact rounding (`Analyser.band_bins`), weight 1.0 — and the
other curves are shaped in log frequency about the
centre with the edges as their half-power points (TRI: zero at the edges).
Weights are normalised to mean 1 over their support so the u/dB
calibration, the gate threshold and every constant keep their meaning.

Harmonic coupling reads the next band *in frequency order*, which for the
legacy layout is `i + 1` (and the top band reads itself), as before.

Band → plane and `dir` are not the analyzer's business — the output is
`lanes`, and what they drive is the routing table's (routing.py; the
legacy table lives there as the "legacy6" loadable patch).

Spectrum history: a ring of the last HIST_S seconds of spectra on a
log-frequency axis, for the heat map. One column every HIST_DT of
frame time; a column is a `maximum.reduceat` over the frame's dB spectrum
into a preallocated row — no per-frame allocation.
"""

from __future__ import annotations

import math
from collections.abc import MutableMapping, Sequence
from dataclasses import dataclass, field

import numpy as np

from .analysis import Analyser, to_db
from .analyzer_pool import SCRATCH, SEEDS, Pool
from .bands import (
    BANDS,
    Params,
    clamp,
    default_band_params,
    default_params,
)

N_MAX = 16
F_LO, F_HI = 20.0, 20000.0     # centre frequency range, Hz
Q_LO, Q_HI = 0.1, 20.0         # from ten octaves wide to a sliver
W_EPS = 1e-4                   # below this weight a bin is outside the band
BUTTER_ORDER = 4

# history ring: HIST_T columns over HIST_S seconds, HIST_F log-spaced bins
HIST_S, HIST_T, HIST_F = 4.0, 240, 256
HIST_DT = HIST_S / HIST_T
HIST_LO = 20.0                 # Hz; the top is Nyquist
HIST_FLOOR = -120.0            # dB, silence and the unwritten ring

_SQRT_2LN2 = math.sqrt(2 * math.log(2))


# --------------------------------------------------------------- f/q ↔ edges

def edges(f: float, q: float) -> tuple[float, float]:
    """(lo, hi) Hz of a band with centre f and Q; hi − lo = f / q, lo·hi = f²."""
    h = 1 / (2 * q)
    r = math.sqrt(1 + h * h)
    return f * (r - h), f * (r + h)


def centre_q(lo: float, hi: float) -> tuple[float, float]:
    """The inverse of `edges`: geometric centre and f / bandwidth."""
    f = math.sqrt(lo * hi)
    return f, f / (hi - lo)


# ------------------------------------------------------------------ curves

# a curve maps x (octaves from the centre) and hw (half-width in octaves,
# the edges) to a weight in [0, 1]; vectorised over x

def _cv_rect(x, hw):
    return np.where(np.abs(x) <= hw, 1.0, 0.0)


def _cv_tri(x, hw):
    return np.maximum(0.0, 1 - np.abs(x) / hw)


def _cv_gauss(x, hw):
    return np.exp(-0.5 * (x / (hw / _SQRT_2LN2)) ** 2)   # half power at the edges


def _cv_butter(x, hw):
    return 1 / (1 + (np.abs(x) / hw) ** (2 * BUTTER_ORDER))


@dataclass(frozen=True)
class Curve:
    tag: str
    name: str
    f: object = field(repr=False)


# A curve's tag is an enum option's words on screen, and it is also what a
# saved layout holds. `curve_index` reads a tag in any case, so "RECT" in an
# old layout still loads.
CURVES = [
    Curve("rect", "Rectangular — every bin between the edges, equally", _cv_rect),
    Curve("tri", "Triangular — full at the centre, zero at the edges", _cv_tri),
    Curve("gauss", "Gaussian — half power at the edges, soft skirts", _cv_gauss),
    Curve("butter", "Butterworth — flat top, 4th-order skirts, half power at the edges",
          _cv_butter),
]
RECT = 0


def curve_index(c) -> int:
    """A curve tag (any case), a Curve or an index → index into CURVES."""
    if isinstance(c, Curve):
        return CURVES.index(c)
    if isinstance(c, str):
        # case-folded on both sides, so the match is case-insensitive
        tags = [cv.tag.lower() for cv in CURVES]
        return tags.index(c.lower())
    i = int(c)
    if not 0 <= i < len(CURVES):
        raise ValueError(f"no curve {c}")
    return i


# ------------------------------------------------------------------- bands

@dataclass
class BandSpec:
    """Where a band listens: the spectral half of a band (the chain half is Params)."""
    f: float
    q: float
    curve: int = RECT
    name: str | None = None     # explicit tag; None → named by its centre

    @property
    def label(self) -> str:
        """The band's name on screen, as stored.

        The names in `bands.BANDS` and the repository's band presets are lower case,
        and nothing here rewrites a stored one: a layout keeps the
        capitals it holds, and a band somebody named keeps the name they
        gave it. A name is a label and never a key.
        """
        if self.name:
            return self.name
        return f"{self.f:.0f} Hz" if self.f < 1000 else f"{self.f / 1000:.1f} kHz"

    def edges(self) -> tuple[float, float]:
        return edges(self.f, self.q)


def legacy_layout() -> dict:
    """Today's six bands at the reference edges, RECT — the parity anchor."""
    rows = []
    for b in BANDS:
        f, q = centre_q(b.lo, b.hi)
        rows.append({"f": f, "q": q, "curve": CURVES[RECT].tag, "name": b.id})
    return {"bands": rows}


_STRIP_KEYS = ("fn", "trim", "pre", "post", "atk", "dec", "thr", "exp", "trn", "norm")
_INT_KEYS = ("fn", "norm")


def band_strip(values: dict, n: int, bands=None) -> dict:
    """The complete ``band.{i}.*`` strip `values` lands on `n` bands (or on
    the bands in `bands`): its row where it has one, the default strip
    (default_band_params) for a key or a band it lacks. What a band reset
    hands the registry, and what apply_strip writes."""
    rows, d = strip_rows(values), default_band_params()
    out: dict = {}
    for i in (range(n) if bands is None else bands):
        row = rows.get(i) or {}
        for k in _STRIP_KEYS:
            v = row.get(k, getattr(d, k))
            out[f"band.{i}.{k}"] = int(v) if k in _INT_KEYS else v
    return out


def stock_values(names: list[str]) -> dict:
    """Each band of `names` that is one of the six reference bands (by its
    name, `bands.BANDS`, case folded: a stored label keeps its capitals) with
    that band's own strip (`bands.default_params`), as ``band.{i}.*`` values:
    what a band reset goes back to when no preset has landed. A band of any
    other name has no row, so takes the default strip (`band_strip`)."""
    stock = {b.id.lower(): p for b, p in zip(BANDS, default_params(), strict=True)}
    return {f"band.{i}.{k}": getattr(stock[n.lower()], k) for i, n in enumerate(names)
            if n.lower() in stock for k in _STRIP_KEYS}


def strip_rows(values: dict) -> dict[int, dict]:
    """``{"band.3.atk": 0.05, …}`` → ``{3: {"atk": 0.05, …}}``, the strip
    keys only (a layout knob such as ``band.3.f`` is not a strip row)."""
    out: dict[int, dict] = {}
    for pid, v in values.items():
        parts = pid.split(".")
        if (len(parts) == 3 and parts[0] == "band" and parts[1].isdigit()
                and parts[2] in _STRIP_KEYS):
            out.setdefault(int(parts[1]), {})[parts[2]] = v
    return out


def _spec_of(row: dict) -> BandSpec:
    return BandSpec(float(row["f"]), float(row["q"]),
                    curve_index(row.get("curve", RECT)), row.get("name") or None)


def layout_refusal(layout) -> str | None:
    """Why `layout` is no band layout `Analyzer.apply_layout` takes, in words;
    None when it is one."""
    try:
        specs = [_spec_of(r) for r in layout["bands"]]
    except (TypeError, KeyError, ValueError, IndexError) as e:
        return f"a band layout that won't read ({type(e).__name__}: {e})"
    if not 1 <= len(specs) <= N_MAX:
        return f"a layout has 1..{N_MAX} bands, not {len(specs)}"
    return None


def layout_values(layout: dict) -> dict:
    """A layout's knobs as ``band.{i}.*`` values — each band's centre, Q and
    curve (its index in CURVES), what the band's params read — without
    applying it."""
    out: dict = {}
    for i, row in enumerate(layout["bands"]):
        s = _spec_of(row)
        out.update({f"band.{i}.f": s.f, f"band.{i}.q": s.q, f"band.{i}.curve": s.curve})
    return out


class BandScratch(MutableMapping):
    """One band's shaper scratch as a dict: a key is there while its value
    is not 0 (a fresh or reset band reads ``{}``). A view on the analyzer's
    `sc` row: writing a key writes the array the chain reads."""

    def __init__(self, row: np.ndarray):
        self._row = row

    def __getitem__(self, k):
        if k not in SCRATCH or self._row[SCRATCH.index(k)] == 0:
            raise KeyError(k)
        return float(self._row[SCRATCH.index(k)])

    def __setitem__(self, k, v):
        if k not in SCRATCH:
            raise KeyError(f"{k!r} is no shaper's scratch ({', '.join(SCRATCH)})")
        self._row[SCRATCH.index(k)] = v

    def __delitem__(self, k):
        if k not in self:
            raise KeyError(k)
        self._row[SCRATCH.index(k)] = 0.0

    def __iter__(self):
        return (k for k, v in zip(SCRATCH, self._row.tolist(), strict=True) if v != 0)

    def __len__(self):
        return sum(1 for _ in self)

    def __repr__(self):
        return repr(dict(self))


class Scratch(Sequence):
    """Every band's shaper scratch, a list of `BandScratch`. ``st[i] = {}``
    resets band i's (a shaper change does: the scratch belongs to the old
    transfer); ``st[i] = {"h": 1.0}`` sets it."""

    def __init__(self, sc: np.ndarray):
        self._sc = sc

    def __getitem__(self, i):
        if isinstance(i, slice):
            return [BandScratch(self._sc[k]) for k in range(len(self._sc))[i]]
        return BandScratch(self._sc[i])

    def __setitem__(self, i, d) -> None:
        self._sc[i] = 0.0
        row = BandScratch(self._sc[i])
        for k, v in dict(d).items():
            row[k] = v

    def __len__(self) -> int:
        return len(self._sc)

    def __eq__(self, other) -> bool:
        if isinstance(other, Sequence):
            return [dict(b) for b in self] == [dict(b) for b in other]
        return NotImplemented

    def __hash__(self) -> int:
        raise TypeError("a band's scratch is mutable: unhashable")

    def __repr__(self) -> str:
        return repr([dict(b) for b in self])


# ---------------------------------------------------------------- analyzer

class Analyzer:
    """The full per-frame chain: spectrum in, N lanes out.

    `params` and `layout` default to the legacy six; a `params` list must
    match the layout's band count. `out` is the lanes array.
    """

    def __init__(self, analyser: Analyser, params: list[Params] | None = None,
                 layout: dict | None = None):
        self.an = analyser
        self.gain = 1.0
        self.dyn = 1.0
        self.trim = 0.0  # global input trim, dB
        self.spec: list[BandSpec] = []
        self.params: list[Params] = []
        for name, _seed in SEEDS:
            setattr(self, name, np.zeros(0))
        self.sc = np.zeros((0, len(SCRATCH)))      # shaper scratch, a row a band
        self._wlo: list[int] = []
        self._whi: list[int] = []
        self._w: list[np.ndarray] = []
        self._W: np.ndarray | None = None          # see `_matrix`
        self._rank = np.zeros(0, dtype=int)
        self._next = np.zeros(0, dtype=int)
        self._tune = 0              # bumped whenever the coupling or _rank changes
        self._pool: Pool | None = None   # the pool whose arrays this one's state views
        self._solo = Pool()         # the pool `step` runs this analyzer alone in
        self.warm = 0
        self.layout_version = 0     # bumped whenever the band set changes shape
        self.show_history = True    # keep the spectrum history (the heat map)
        self._hist_init()
        if layout is None:
            layout = legacy_layout()
            if params is None:
                params = default_params()
        self.apply_layout(layout, params=params)

    # ---- shape ----

    @property
    def n(self) -> int:
        return len(self.spec)

    @property
    def band_names(self) -> list[str]:
        return [s.label for s in self.spec]

    @property
    def st(self) -> Scratch:
        """Each band's shaper scratch as a dict (`Scratch`)."""
        return Scratch(self.sc)

    @property
    def lanes(self) -> np.ndarray:
        """The N band outputs in [0, CEIL) — valid after step()."""
        return self.out

    def edges(self, i: int) -> tuple[float, float]:
        """The derived readout: (lo, hi) Hz of band i."""
        return self.spec[i].edges()

    def layout(self) -> dict:
        """{"bands": [{"f", "q", "curve"(, "name")}, …]} — the loadable patch's layout key."""
        rows = []
        for s in self.spec:
            row = {"f": s.f, "q": s.q, "curve": CURVES[s.curve].tag}
            if s.name:
                row["name"] = s.name
            rows.append(row)
        return {"bands": rows}

    def apply_layout(self, layout: dict, params: list[Params] | None = None) -> None:
        """Take the band set from a layout. Trackers of bands that keep their
        index carry on; new indices start fresh. Params are kept by index
        (a loadable patch restores its values after the layout) unless given."""
        specs = [_spec_of(r) for r in layout["bands"]]
        if not 1 <= len(specs) <= N_MAX:
            raise ValueError(f"a layout has 1..{N_MAX} bands, not {len(specs)}")
        if params is not None and len(params) != len(specs):
            raise ValueError(f"{len(params)} params for {len(specs)} bands")
        old = self.n
        self._reshape([k if k < old else None for k in range(len(specs))])
        self.spec = specs
        if params is not None:
            self.params = list(params)
            self.sc[:] = 0.0
        self._rebuild()

    def add_band(self, f: float | None = None, q: float = 1.0, curve=RECT,
                 name: str | None = None) -> int:
        """Insert a band in frequency order (into the widest gap when f is
        not given) and return its index."""
        if self.n >= N_MAX:
            raise ValueError(f"already {N_MAX} bands")
        if f is None:
            f = self._widest_gap()
        i = sum(1 for s in self.spec if s.f < f)
        idx = list(range(self.n))
        idx.insert(i, None)
        self._reshape(idx)
        self.spec.insert(i, BandSpec(float(f), float(q), curve_index(curve), name))
        self._rebuild()
        return i

    def remove_band(self, i: int) -> None:
        if self.n <= 1:
            raise ValueError("the last band stays")
        self._reshape([k for k in range(self.n) if k != i])
        del self.spec[i]
        self._rebuild()

    def move_band(self, i: int, j: int) -> None:
        """Move band i to index j — strip order, not frequency order."""
        idx = list(range(self.n))
        idx.insert(j, idx.pop(i))
        self._reshape(idx)
        self.spec = [self.spec[k] for k in idx]
        self._rebuild()

    def set_band(self, i: int, f: float | None = None, q: float | None = None,
                 curve=None, name=...) -> None:
        """Retune a band in place — trackers keep running."""
        s = self.spec[i]
        if f is not None:
            s.f = float(f)
        if q is not None:
            s.q = float(q)
        if curve is not None:
            s.curve = curve_index(curve)
        if name is not ...:
            s.name = name or None
        self._weigh(i)
        if f is not None:
            self._recouple()

    def _widest_gap(self) -> float:
        """Log midpoint of the widest gap between centres (and the range ends)."""
        fs = sorted([F_LO] + [s.f for s in self.spec] + [F_HI])
        k = int(np.argmax(np.diff(np.log2(fs))))
        return math.sqrt(fs[k] * fs[k + 1])

    def _reshape(self, idx: list[int | None]) -> None:
        """Re-lay every per-band array/list along idx: an int keeps that
        band's state, None seeds a fresh one."""
        for name, seed in SEEDS:
            a = getattr(self, name)
            setattr(self, name, np.array([seed if k is None else a[k] for k in idx]))
        sc = np.zeros((len(idx), len(SCRATCH)))
        for j, k in enumerate(idx):
            if k is not None:
                sc[j] = self.sc[k]
        self.sc = sc
        self.params = [default_band_params() if k is None else self.params[k] for k in idx]
        self.layout_version += 1

    def _rebuild(self) -> None:
        self._wlo, self._whi, self._w = [0] * self.n, [0] * self.n, [None] * self.n
        for i in range(self.n):
            self._weigh(i)
        self._recouple()

    def _recouple(self) -> None:
        # each band couples with the next one up in frequency; the top band
        # with itself (the reference's min(i + 1, 5))
        order = sorted(range(self.n), key=lambda i: (self.spec[i].f, i))
        nxt = np.zeros(self.n, dtype=int)
        for k, i in enumerate(order):
            nxt[i] = order[k + 1] if k + 1 < self.n else i
        if not np.array_equal(nxt, self._next):
            self._next = nxt
            self._tune += 1

    # ---- weighting ----

    def _weigh(self, i: int) -> None:
        """Band i's weights over its support [bin_lo, bin_hi], mean 1."""
        s = self.spec[i]
        lo, hi = s.edges()
        bins = self.an.bins
        if s.curve == RECT:
            # the reference's rounding, verbatim: floor the low edge, ceil the high
            blo, bhi = self.an.band_bins(lo, hi)
            blo = min(blo, bhi)
            w = np.ones(bhi - blo + 1)
        else:
            df = self.an.sample_rate / 2 / bins
            k = np.arange(1, bins)               # DC is never in a band
            w = CURVES[s.curve].f(np.log2(k * df / s.f), math.log2(hi / s.f))
            on = np.nonzero(w > W_EPS)[0]
            if len(on) == 0:                     # narrower than a bin: the nearest one
                blo = bhi = int(clamp(round(s.f / df), 1, bins - 1))
                w = np.ones(1)
            else:
                blo, bhi = int(on[0]) + 1, int(on[-1]) + 1
                w = w[on[0] : on[-1] + 1]
                w = w / w.mean()
        self._wlo[i], self._whi[i], self._w[i] = blo, bhi, w
        self._W = None

    def _matrix(self) -> np.ndarray:
        """The band-power matrix: ``_W @ |X|²`` is every band's mean of
        w·|X|² over its support, row ``_rank[i]`` band i's. Rows are in
        (f, q, curve) order, so a band's power does not depend on where the
        strip puts it. Rebuilt after a weighting changed."""
        if self._W is None:
            order = sorted(range(self.n), key=lambda i: (self.spec[i].f, self.spec[i].q,
                                                         self.spec[i].curve, i))
            rank = np.empty(self.n, dtype=int)
            rank[order] = np.arange(self.n)
            if not np.array_equal(rank, self._rank):
                self._rank = rank
                self._tune += 1
            W = np.zeros((self.n, self.an.bins))
            for i in range(self.n):
                W[rank[i], self._wlo[i] : self._whi[i] + 1] = self._w[i] / len(self._w[i])
            self._W = W
        return self._W

    def weights(self, i: int) -> np.ndarray:
        """Band i's weight over every FFT bin (zero outside its support)."""
        w = np.zeros(self.an.bins)
        w[self._wlo[i] : self._whi[i] + 1] = self._w[i]
        return w

    def band_curve(self, i: int, freqs, f: float | None = None,
                   q: float | None = None) -> np.ndarray:
        """Band i's weighting rasterised on a frequency axis, peak 1 — for
        drawing over the spectrum history. `f` / `q` override the band's
        own (the editor draws the *base* while a lane modulates them)."""
        s = self.spec[i]
        fc = s.f if f is None else float(f)
        lo, hi = edges(fc, s.q if q is None else float(q))
        fx = np.maximum(np.asarray(freqs, dtype=float), 1e-9)
        if s.curve == RECT:       # compared in Hz so the edges themselves are inside
            return ((fx >= lo) & (fx <= hi)).astype(float)
        return np.asarray(CURVES[s.curve].f(np.log2(fx / fc), math.log2(hi / fc)), dtype=float)

    # ---- spectrum history ----

    def _hist_init(self) -> None:
        nyq = self.an.sample_rate / 2
        bins = self.an.bins
        df = nyq / bins
        self._hfreq = np.geomspace(HIST_LO, nyq, HIST_F)
        # each log bin reads the FFT bins from its lower edge (geometric
        # midpoint to its neighbour) up to the next one's; a log bin narrower
        # than an FFT bin reads the one bin it sits in (reduceat's rule for
        # equal consecutive indices)
        lower = np.concatenate([[HIST_LO], np.sqrt(self._hfreq[1:] * self._hfreq[:-1])])
        self._hstart = np.clip(np.rint(lower / df).astype(int), 1, bins - 1)
        self._hrow = np.zeros(HIST_F)
        self._hist = np.full((HIST_T, HIST_F), HIST_FLOOR, dtype=np.float32)
        self._hw = 0
        self._hacc = 0.0

    def _hist_push(self, freq: np.ndarray, dt: float) -> None:
        self._hacc += dt
        if self._hacc < HIST_DT:
            return
        np.maximum.reduceat(freq, self._hstart, out=self._hrow)
        np.maximum(self._hrow, HIST_FLOOR, out=self._hrow)     # -inf (silence) → floor
        pushes = 0
        while self._hacc >= HIST_DT and pushes < HIST_T:      # a long frame repeats its column
            self._hist[self._hw] = self._hrow
            self._hw = (self._hw + 1) % HIST_T
            self._hacc -= HIST_DT
            pushes += 1
        self._hacc = min(self._hacc, HIST_DT)

    def history(self) -> tuple[np.ndarray, np.ndarray]:
        """(spec[T, F] in dB, oldest column first; freqs[F] Hz log-spaced)."""
        return np.roll(self._hist, -self._hw, axis=0), self._hfreq

    # ---- strips ----

    def apply_band_strip(self, i: int, row: dict | None) -> None:
        """One band's strip: `row` is that band's values with the
        ``band.{i}.`` prefix off ({"fn", "pre", …}); None, or a key it
        lacks, takes the default strip (default_band_params)."""
        P, d = self.params[i], default_band_params()
        row = row or {}
        for k in _STRIP_KEYS:
            v = row.get(k, getattr(d, k))
            setattr(P, k, int(v) if k in _INT_KEYS else v)
        self.st[i] = {}

    def apply_strip(self, values: dict) -> None:
        """Band preset values onto every band loaded — their ``band.{i}.*``
        strip entries. Bands past the values' rows take the default strip.
        The layout is not this method's: a preset load applies it first
        (Library.load)."""
        rows = strip_rows(values)
        for i in range(self.n):
            self.apply_band_strip(i, rows.get(i))

    # ---- the frame ----

    def step(self, dt: float) -> np.ndarray:
        """One frame alone: read the analyser, run the chain, return the
        lanes. The engine steps its analyzers together instead
        (`AudioEngine.step`, one `analyzer_pool.Pool`)."""
        mag = self.an.magnitude()
        if self.show_history:
            self._hist_push(to_db(mag), dt)
        self._solo.step((self,), (mag * mag,), (0,), (1.0,), dt)
        return self.out
