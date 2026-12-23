"""The compiled half of the body fit: ``hs_body``, a Rust library of ours in
``native/hs_body`` (built by ``tools/build_body.sh``), loaded with ctypes.

It does what `skeleton.foreground`, `voxels`, `_near_tubes`, `search_limbs`, `settle`,
`_confidence` and `_weak_limbs` do in Python, and gives the same answers some tens of times sooner, with Python's
interpreter lock let go for the length of each call. Those stay: they say what the rules are, the
tests hold this to them, and they are what runs where the library is not built (`built` is then
False). A change to a rule is made in both.

Numbers and arrays cross here and nothing else. The constants the rules turn on come from the
caller (`rules`), and every array is made contiguous and its shape checked before a pointer to it
is taken, so the library never reads past one."""

from __future__ import annotations

import ctypes as C
import sys
from pathlib import Path

import numpy as np

ABI = 1         # hs_body's own (native/hs_body/src/lib.rs), moved with any change to what crosses
BUILD_HINT = "run tools/build_body.sh"
_NAME = {"darwin": "libhs_body.dylib", "win32": "hs_body.dll"}.get(sys.platform, "libhs_body.so")
PATH = Path(__file__).resolve().parent.parent / "native" / "hs_body" / "out" / _NAME

_F, _I, _N = C.c_double, C.c_int32, C.c_size_t
JOINTS, TUBES, TERMS, LINKS, PAIRS, LIMBS = 15, 14, 9, 26, 27, 4     # the library's own sizes
COORDS = 3 * JOINTS       # a pose, as the numbers it crosses as


class Rules(C.Structure):
    """`skeleton`'s constants, by the names they have there (a term's own are its class's)."""

    _fields_ = [(k, _F) for k in (
        "jump", "jump_z2", "ramp", "ramp_z2", "area_min", "front", "room_rim",
        "search_near", "search_inside", "search_air", "search_empty", "search_stay", "search_rest",
        "search_bent", "data_n", "centroids_sigma", "coverage_sigma", "coverage_slack",
        "coverage_gain", "free_margin", "free_reach", "free_sigma", "fold_most", "limits_slack",
        "limits_cone", "limits_gain", "collisions_touch", "collisions_gain", "match_far",
        "match_good", "match_span", "match_near", "limb_weak", "limb_stray", "stray_gap")] + [
            ("tube_samples", _F * 4), ("free_samples", _F * 6), ("link_k", _F * LINKS),
            ("link_len", _F * LINKS), ("speed", _F * JOINTS), ("rest", _F * COORDS),
            ("tube_a", _I * TUBES), ("tube_b", _I * TUBES), ("link_a", _I * LINKS),
            ("link_b", _I * LINKS), ("collide", _I * (2 * PAIRS)), ("limbs", _I * (5 * LIMBS)),
            ("core", _I * 6), ("rest_joints", _I * 9)] + [
                (k, _I) for k in ("pelvis", "neck", "head", "head_tube", "fringe", "search_keep")]


class View(C.Structure):
    """`skeleton.View`."""

    _fields_ = [(k, _F) for k in ("focal", "width", "height", "centre")] + [("mirror", _I)]


class Grid(C.Structure):
    _fields_ = [("depth", C.c_void_p), ("h", _N), ("w", _N), ("scale", _F), ("step", _F), ("edge", _N)]


class Scene(C.Structure):
    """`skeleton.Suggestions`; `scene` makes one, which keeps the arrays it points into."""

    _fields_ = [("centroids", C.c_void_p), ("counts", C.c_void_p), ("count", _N),
                ("depth", C.c_void_p), ("depth_h", _N), ("depth_w", _N), ("view", C.POINTER(View)),
                ("sizes", _F * TUBES), ("predicted", _F * COORDS), ("previous", _F * COORDS),
                ("dt", _F), ("height", _F), ("hand", _F)]


class Match(C.Structure):
    _fields_ = [("overall", _F), ("joint", _F * JOINTS), ("rms", _F)]


def _load(path: Path) -> tuple[C.CDLL | None, str]:
    """The library at `path`, or None and why there is none."""
    try:
        lib = C.CDLL(str(path))
        lib.hb_abi.restype, lib.hb_abi.argtypes = _I, []
        lib.hb_rules_size.restype, lib.hb_rules_size.argtypes = _N, []
        abi, size = lib.hb_abi(), lib.hb_rules_size()
    except (OSError, AttributeError) as e:
        return None, f"hs_body is not built ({BUILD_HINT})" if not path.exists() else str(e)
    if (abi, size) != (ABI, C.sizeof(Rules)):
        return None, f"hs_body is ABI {abi}, this build needs {ABI}: {BUILD_HINT} again"
    to, at = C.POINTER, C.c_void_p
    for name, args in (
            ("foreground", [to(Rules), to(View), to(Grid), at, at, _N, at]),
            ("voxels", [at, _N, _F, at, at]),
            ("near_tubes", [to(Rules), at, _N, to(_F * COORDS), to(_F * TUBES), _F, at]),
            ("search_limbs", [to(Rules), to(Scene), at, _N, at, _N, to(_F * COORDS)]),
            ("settle", [to(Rules), to(Scene), to(_F * TERMS), _I, _F, _F, to(_F * COORDS), to(_F * TERMS)]),
            ("confidence", [to(Rules), to(Scene), to(_F * COORDS), to(Match)]),
            ("weak_limbs", [to(Rules), to(Scene), to(_F * COORDS), to(_F * JOINTS)])):
        fn = getattr(lib, f"hb_{name}")
        fn.restype, fn.argtypes = C.c_int64, args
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
        print(f"body fit: fitting in Python, slower: {WHY_NOT}", file=sys.stderr, flush=True)


def _lib() -> C.CDLL:
    if LIB is None:
        raise RuntimeError(WHY_NOT)
    return LIB


def _done(said: int) -> int:
    if said < 0:
        raise RuntimeError("hs_body failed: its message is on stderr" if said == -1
                           else "hs_body refused its arguments")
    return said


def _array(a, dtype, shape: tuple[int, ...]) -> np.ndarray:
    """`a` contiguous, of `dtype` and exactly `shape`."""
    a = np.ascontiguousarray(a, dtype)
    if a.shape != shape:
        raise ValueError(f"an array of {shape} is needed, not {a.shape}")
    return a


def _filled(kind, a):
    """A ctypes array of `kind` holding `a`, whose size must be its own."""
    ctype = np.float64 if kind._type_ is _F else np.int32
    a = np.asarray(a, ctype).ravel()
    if len(a) != kind._length_:
        raise ValueError(f"{kind._length_} values are needed, not {len(a)}")
    return kind.from_buffer_copy(a)


def _pose(p) -> C.Array:
    return _filled(_F * COORDS, p)


def _joints(p: C.Array) -> np.ndarray:
    return np.array(p, np.float64).reshape(JOINTS, 3)


def rules(**constants) -> Rules:
    """A `Rules` of every one of its fields; a table of another size than the library's is refused."""
    kinds = {f[0]: f[1] for f in Rules._fields_}
    if constants.keys() != kinds.keys():
        raise ValueError(f"not the library's rules: {sorted(constants.keys() ^ kinds.keys())}")
    return Rules(**{k: _filled(kinds[k], v) if hasattr(kinds[k], "_length_") else v
                    for k, v in constants.items()})


def scene(centroids, counts, depth, view: View | None, sizes, predicted, previous,
          dt: float, height: float, hand: float) -> Scene:
    """What a frame offers the fit: the blob's `centroids` (k, 3) and `counts` (k,), the uint16
    `depth` picture and its `view` (or None), the tubes' radii, the predicted and the last pose."""
    c = _array(centroids, np.float64, (len(centroids), 3))
    n = _array(counts, np.float64, (len(c),))
    s = Scene(centroids=c.ctypes.data, counts=n.ctypes.data, count=len(c),
              sizes=_filled(_F * TUBES, sizes), predicted=_pose(predicted), previous=_pose(previous),
              dt=dt, height=height, hand=hand)
    keep: list = [c, n]
    if depth is not None:
        h, w = depth.shape
        d = _array(depth, np.uint16, (h, w))
        s.depth, s.depth_h, s.depth_w = d.ctypes.data, h, w
        keep.append(d)
    if view is not None:
        s.view = C.pointer(view)
    s.keep = keep
    return s


def foreground(rules: Rules, view: View, depth: np.ndarray, scale: float, step: int, edge: int,
               points: np.ndarray, drop: np.ndarray | None) -> np.ndarray:
    """`skeleton.foreground`: which of `points` (N, 3) are the person, from the picture `depth`
    (metres, at every `step`-th of its pixels; `scale` of them a pixel of the view's), its edges
    `edge` pixels deep. `drop` flags the points that are no part's."""
    d = _array(depth, np.float64, depth.shape[:2])
    p = _array(points, np.float64, (len(points), 3))
    off = None if drop is None else _array(drop, np.bool_, (len(p),))
    out = np.zeros(len(p), np.bool_)
    grid = Grid(d.ctypes.data, *d.shape, scale, step, edge)
    _done(_lib().hb_foreground(rules, view, grid, p.ctypes.data,
                               None if off is None else off.ctypes.data, len(p), out.ctypes.data))
    return out


def voxels(points: np.ndarray, cell: float) -> tuple[np.ndarray, np.ndarray]:
    """`skeleton.voxels`: each occupied cell's mean point and how many it has."""
    p = _array(points, np.float64, (len(points), 3))
    cents, counts = np.empty((len(p), 3)), np.empty(len(p))
    n = _done(_lib().hb_voxels(p.ctypes.data, len(p), cell, cents.ctypes.data, counts.ctypes.data))
    return cents[:n].copy(), counts[:n].copy()


def near_tubes(rules: Rules, points: np.ndarray, pose, sizes, reach: float) -> np.ndarray:
    """`skeleton._near_tubes`: which of `points` (N, 3) lie within `reach` of a tube's surface."""
    p = _array(points, np.float64, (len(points), 3))
    out = np.zeros(len(p), np.bool_)
    _done(_lib().hb_near_tubes(rules, p.ctypes.data, len(p), _pose(pose), _filled(_F * TUBES, sizes),
                               reach, out.ctypes.data))
    return out


def search_limbs(rules: Rules, scene: Scene, directions: np.ndarray, limbs, pose) -> np.ndarray:
    """`skeleton.search_limbs` over `limbs`, in the order given."""
    d = _array(directions, np.float64, (len(directions), 3))
    k = np.fromiter(limbs, np.int32)
    if ((k < 0) | (k >= LIMBS)).any():
        raise IndexError(f"a limb is 0 to {LIMBS - 1}")
    p = _pose(pose)
    _done(_lib().hb_search_limbs(rules, scene, d.ctypes.data, len(d), k.ctypes.data, len(k), p))
    return _joints(p)


def settle(rules: Rules, scene: Scene, weights, iterations: int, damping: float, max_step: float,
           pose) -> tuple[np.ndarray, list[float]]:
    """`skeleton.settle` over all its terms: the pose, and each term's cost (0 for one of no weight)."""
    p, costs = _pose(pose), (_F * TERMS)()
    _done(_lib().hb_settle(rules, scene, _filled(_F * TERMS, weights), iterations, damping, max_step,
                           p, costs))
    return _joints(p), list(costs)


def confidence(rules: Rules, scene: Scene, pose) -> tuple[float, np.ndarray, float]:
    """`skeleton._confidence`: overall, per joint, and the centroids' rms distance."""
    if not scene.count:
        raise ValueError("no centroids to match")
    out = Match()
    _done(_lib().hb_confidence(rules, scene, _pose(pose), out))
    return out.overall, np.array(out.joint, np.float64), out.rms


def weak_limbs(rules: Rules, scene: Scene, pose, joint) -> list[int]:
    """`skeleton._weak_limbs`, for a pose of these joint confidences."""
    bits = _done(_lib().hb_weak_limbs(rules, scene, _pose(pose), _filled(_F * JOINTS, joint)))
    return [k for k in range(LIMBS) if bits >> k & 1]
