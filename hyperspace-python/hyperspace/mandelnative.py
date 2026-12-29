"""The compiled half of the Mandelbrot effect's landmarks: ``hs_mandel``, a Rust
library of ours in ``native/hs_mandel`` (built by ``tools/build_mandel.sh``), loaded
with ctypes.

It does what `mandel.follow`, `mandel.centred`, `mandel._snap_in` and `mandel._march` do in
Python, and gives the same answers some tens of times sooner. Those stay: they say
what the rules are, the tests hold this to them, and they are what runs where the library is not
built (`built` is then False). A change to a rule is made in both.

Numbers cross here and nothing else: a landmark is ``(at, by, start, period)``, terms are
`mandel.terms_of`'s, and the constants the rules turn on come from the caller (`Rules`)."""

from __future__ import annotations

import ctypes as C
import sys
from pathlib import Path

ABI = 1         # hs_mandel's own (native/hs_mandel/src/lib.rs), moved with any change to what crosses
BUILD_HINT = "run tools/build_mandel.sh"
_NAME = {"darwin": "libhs_mandel.dylib", "win32": "hs_mandel.dll"}.get(sys.platform, "libhs_mandel.so")
PATH = Path(__file__).resolve().parent.parent / "native" / "hs_mandel" / "out" / _NAME

Landmark = tuple[complex, complex, int, int]


class Complex(C.Structure):
    _fields_ = [("re", C.c_double), ("im", C.c_double)]


class Rules(C.Structure):
    """`mandel`'s constants of the same names."""

    _fields_ = [(k, C.c_double) for k in ("snap_trust", "snap_faint", "hold_shrink", "hold_turn",
                                          "reach_fine", "reach_tiny", "deepest")] + [
                (k, C.c_int32) for k in ("snap_period", "snap_tries", "snap_steps_max", "hold_split",
                                         "hold_orbit", "reach_most")]


class Terms(C.Structure):
    _fields_ = [("at", C.c_double * 5), ("power", C.c_int32)]


class Mark(C.Structure):
    _fields_ = [("at", Complex), ("by", Complex), ("start", C.c_int32), ("period", C.c_int32)]


class Look(C.Structure):
    _fields_ = [("here", Complex), ("height", C.c_double), ("side", C.c_int32), ("far", C.c_int32)]


class View(C.Structure):
    _fields_ = [(k, C.c_double) for k in ("slack", "hold", "cap", "zoom")]


class Ray(C.Structure):
    _fields_ = [("term", C.c_int32), ("end", C.c_double), ("first", C.c_double)]


class Reached(C.Structure):
    _fields_ = [("far", C.c_double), ("why", C.c_int32)]


def _load(path: Path) -> tuple[C.CDLL | None, str]:
    """The library at `path`, or None and why there is none."""
    try:
        lib = C.CDLL(str(path))
        lib.hm_abi.restype, lib.hm_abi.argtypes = C.c_int32, []
        abi = lib.hm_abi()
    except (OSError, AttributeError) as e:
        return None, f"hs_mandel is not built ({BUILD_HINT})" if not path.exists() else str(e)
    if abi != ABI:
        return None, f"hs_mandel is ABI {abi}, this build needs {ABI}: {BUILD_HINT} again"
    to, i, f = C.POINTER, C.c_int32, C.c_double
    for name, args in (
            ("follow", [to(Rules), to(Mark), to(Terms), to(Terms), i, to(Mark)]),
            ("centred", [to(Rules), to(Complex), f, to(Terms), to(Mark)]),
            ("search", [to(Rules), to(Look), to(Terms), to(Mark)]),
            ("march", [to(Rules), to(Mark), to(Terms), to(View), to(Ray), C.c_size_t, to(Reached)])):
        fn = getattr(lib, f"hm_{name}")
        fn.restype, fn.argtypes = i, args
    return lib, ""


LIB, WHY_NOT = _load(PATH)


_said = False


def built() -> bool:
    return LIB is not None


def say_why_not() -> None:
    """Say once on stderr that the library is not in use, and why."""
    global _said
    if LIB is None and not _said:
        _said = True
        print(f"mandel: searching in Python, slower: {WHY_NOT}", file=sys.stderr, flush=True)


def _lib() -> C.CDLL:
    if LIB is None:
        raise RuntimeError(WHY_NOT)
    return LIB


def _found(said: int, out: Mark) -> Landmark | None:
    if said < 0:
        raise RuntimeError("hs_mandel failed: its message is on stderr")
    if not said:
        return None
    return complex(out.at.re, out.at.im), complex(out.by.re, out.by.im), out.start, out.period


def _terms(t: tuple) -> Terms:
    return Terms((C.c_double * 5)(*t[:5]), int(t[5]))


def _mark(m: Landmark) -> Mark:
    at, by, start, period = m
    return Mark(Complex(at.real, at.imag), Complex(by.real, by.imag), start, period)


def follow(rules: Rules, mark: Landmark, a: tuple, b: tuple, most: int) -> Landmark | None:
    """`mandel.follow`, for terms `a` and `b` of one Power."""
    out = Mark()
    return _found(_lib().hm_follow(rules, _mark(mark), _terms(a), _terms(b), most, out), out)


def centred(rules: Rules, here: complex, near: float, terms: tuple) -> Landmark | None:
    """`mandel.centred`, for a landmark within `near` of `here`."""
    out = Mark()
    return _found(_lib().hm_centred(rules, Complex(here.real, here.imag), near, _terms(terms), out), out)


def search(rules: Rules, here: complex, height: float, side: int, far: int, terms: tuple
           ) -> Landmark | None:
    """`mandel._snap_in` over the view `height` tall about `here`."""
    out = Mark()
    look = Look(Complex(here.real, here.imag), height, side, far)
    return _found(_lib().hm_search(rules, look, _terms(terms), out), out)


def march(rules: Rules, mark: Landmark, terms: tuple, view: tuple[float, float, float, float],
          rays: list[tuple[int, float, float]]) -> list[tuple[float, int]]:
    """`mandel._march` along each of `rays` (a term's place, the end to go towards, the first
    step), all in one call: how far each got, and what stopped it (0 the end, 1 a wall, 2 a drift).
    `view`: the slide allowed, the lock's share, the cap on Steps and the zoom they are for."""
    out = (Reached * len(rays))()
    if _lib().hm_march(rules, _mark(mark), _terms(terms), View(*view),
                       (Ray * len(rays))(*(Ray(*r) for r in rays)), len(rays), out) < 0:
        raise RuntimeError("hs_mandel failed: its message is on stderr")
    return [(r.far, r.why) for r in out]
