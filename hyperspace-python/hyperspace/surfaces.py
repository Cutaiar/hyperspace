"""A display's surface: where its picture lands on the projector's window, and where light
is let through.

A `Surface` is one display's (its row in `<library>/surfaces.json`, by the display's label,
kept by `surfacelist.SurfaceList`). It holds:

- **slices**, each a `src` quad in the picture and a `dst` quad on the window: the part of
  the picture in `src` is drawn onto `dst`, squared by a homography (exact perspective).
  A corner pin is one slice whose `src` is the whole picture. Later slices are on top.
- **masks**, closed polygons on the window, after the slices: a mask lets light through
  inside it, an inverted mask blacks out inside it. With no plain mask everything passes,
  then each inverted mask cuts its shape away; with plain masks, light passes inside any of
  them. Each edge is `feather` window px wide.

Every point is a fraction of its space, **top-left origin, y down**, as a person sees the
wall: (0, 0) the top-left corner, (1, 1) the bottom-right. A quad's corners are in the order
top-left, top-right, bottom-right, bottom-left.

`Surface.identity` is a surface that changes nothing (off, or the whole picture on the whole
window with no mask): the presenter then draws as if there were none.

A leaf: the standard library and numpy only.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

SCHEMA = "surfaces/1"
MAX_SLICES = 16
MAX_MASKS = 16
MAX_POINTS = 64                  # in one mask
MAX_FEATHER = 200.0              # px of the window
REACH = (-1.0, 2.0)              # how far past the window a point may sit, in fractions
MIN_AREA = 1e-6                  # a quad smaller than this, in fractions², is refused

Point = tuple[float, float]
Quad = tuple[Point, Point, Point, Point]

WHOLE: Quad = ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))


@dataclass(frozen=True)
class Slice:
    """The picture inside `src` drawn onto `dst` on the window."""

    src: Quad = WHOLE
    dst: Quad = WHOLE


@dataclass(frozen=True)
class Mask:
    """A closed polygon on the window: light passes inside it (`invert`: is blacked out
    inside it), its edge `feather` px of the window wide."""

    points: tuple[Point, ...] = ()
    feather: float = 0.0
    invert: bool = False


@dataclass(frozen=True)
class Surface:
    """One display's slices and masks; `on` false shows the picture as it is, forgetting
    nothing."""

    on: bool = True
    slices: tuple[Slice, ...] = field(default_factory=lambda: (Slice(),))
    masks: tuple[Mask, ...] = ()

    @property
    def identity(self) -> bool:
        """True when it changes nothing on the window."""
        if not self.on:
            return True
        return (not self.masks and len(self.slices) == 1
                and _same(self.slices[0].src, WHOLE) and _same(self.slices[0].dst, WHOLE))

    @property
    def pinned(self) -> bool:
        """Any slice moves the picture."""
        return any(not (_same(s.src, WHOLE) and _same(s.dst, WHOLE)) for s in self.slices)

    def words(self) -> str:
        """"pinned · 2 masks", "off", "" when it changes nothing."""
        if not self.on:
            return "off" if self.pinned or self.masks else ""
        bits = []
        if self.pinned:
            bits.append("pinned" if len(self.slices) == 1 else f"{len(self.slices)} slices")
        if self.masks:
            bits.append("1 mask" if len(self.masks) == 1 else f"{len(self.masks)} masks")
        return " · ".join(bits)


NONE = Surface()


def _same(a, b, tol: float = 1e-9) -> bool:
    return all(abs(p[0] - q[0]) <= tol and abs(p[1] - q[1]) <= tol for p, q in zip(a, b, strict=True))


# ---------------------------------------------------------------- checking

def _finite(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _point(p) -> Point | None:
    if (isinstance(p, (list, tuple)) and len(p) == 2 and all(_finite(v) for v in p)
            and all(REACH[0] <= float(v) <= REACH[1] for v in p)):
        return float(p[0]), float(p[1])
    return None


def _points(seq) -> tuple[Point, ...] | None:
    """`seq` as points, or None if any is not one (`_point`)."""
    out = []
    for p in seq:
        q = _point(p)
        if q is None:
            return None
        out.append(q)
    return tuple(out)


def _quad(q) -> Quad | None:
    """`q` as a quad, or None where it is not four points."""
    pts = _points(q) if isinstance(q, (list, tuple)) and len(q) == 4 else None
    return None if pts is None else (pts[0], pts[1], pts[2], pts[3])


def _cross(o: Point, a: Point, b: Point) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def quad_refusal(q) -> str:
    """Why `q` is not a quad a slice can use ("" when it is): four points, convex (a
    homography maps a convex quad to a convex quad, so no other shape is reachable), and
    not too small."""
    if not isinstance(q, (list, tuple)) or len(q) != 4:
        return "a quad is four corners"
    pts = _quad(q)
    if pts is None:
        return f"a corner is not a pair of numbers from {REACH[0]:g} to {REACH[1]:g}"
    turns = [_cross(pts[i], pts[(i + 1) % 4], pts[(i + 2) % 4]) for i in range(4)]
    if not (all(t > 0 for t in turns) or all(t < 0 for t in turns)):
        return "its corners cross or fold in: a quad has to stay convex"
    area = 0.5 * abs(sum(pts[i][0] * pts[(i + 1) % 4][1] - pts[(i + 1) % 4][0] * pts[i][1]
                         for i in range(4)))
    if area < MIN_AREA:
        return "it has no area"
    return ""


def mask_refusal(points) -> str:
    """Why `points` is not a mask's polygon ("" when it is)."""
    if not isinstance(points, (list, tuple)) or len(points) < 3:
        return "a mask is at least three points"
    if len(points) > MAX_POINTS:
        return f"a mask is at most {MAX_POINTS} points"
    if any(_point(p) is None for p in points):
        return f"a point is not a pair of numbers from {REACH[0]:g} to {REACH[1]:g}"
    return ""


# ---------------------------------------------------------------- the file's row

def read(entry) -> tuple[Surface, list[str]]:
    """A row of the file as a `Surface`, and in words what was left out of it. A slice or a
    mask that is refused is dropped and said; a row with no slice left gets the whole
    picture on the whole window, so the picture is never lost."""
    said: list[str] = []
    e = entry if isinstance(entry, dict) else {}
    raw_slices = e.get("slices")
    slices: list[Slice] = []
    if isinstance(raw_slices, list):
        for i, s in enumerate(raw_slices[:MAX_SLICES]):
            s = s if isinstance(s, dict) else {}
            src, dst = s.get("src", WHOLE), s.get("dst", WHOLE)
            why = quad_refusal(src) or quad_refusal(dst)
            q_src, q_dst = _quad(src), _quad(dst)
            if why or q_src is None or q_dst is None:
                said.append(f"slice {i + 1} left out: {why}")
                continue
            slices.append(Slice(q_src, q_dst))
        if len(raw_slices) > MAX_SLICES:
            said.append(f"only the first {MAX_SLICES} slices are used")
    elif raw_slices is not None:
        said.append("slices is not a list")
    masks: list[Mask] = []
    raw_masks = e.get("masks")
    if isinstance(raw_masks, list):
        for i, m in enumerate(raw_masks[:MAX_MASKS]):
            m = m if isinstance(m, dict) else {}
            pts = m.get("points")
            why = mask_refusal(pts)
            points = None if why else _points(pts)
            if points is None:
                said.append(f"mask {i + 1} left out: {why}")
                continue
            feather = m.get("feather", 0.0)
            feather = min(max(float(feather), 0.0), MAX_FEATHER) if _finite(feather) else 0.0
            masks.append(Mask(points, feather, m.get("invert") is True))
        if len(raw_masks) > MAX_MASKS:
            said.append(f"only the first {MAX_MASKS} masks are used")
    elif raw_masks is not None:
        said.append("masks is not a list")
    return Surface(on=e.get("on") is not False, slices=tuple(slices) or (Slice(),),
                   masks=tuple(masks)), said


def row_of(s: Surface, at: float) -> dict:
    """`s` as the file's row, chosen at `at` (wall seconds)."""
    return {"on": s.on, "at": at,
            "slices": [{"src": [list(p) for p in sl.src], "dst": [list(p) for p in sl.dst]}
                       for sl in s.slices],
            "masks": [{"points": [list(p) for p in m.points], "feather": m.feather,
                       "invert": m.invert} for m in s.masks]}


# ---------------------------------------------------------------- the maths

def homography(src, dst) -> np.ndarray:
    """The 3×3 that maps each of `src`'s four corners onto `dst`'s (row vectors as
    columns: ``dst ~ H @ (x, y, 1)``), normalised so ``H[2, 2]`` is 1. A ValueError for
    corners that fix no homography (three in a line)."""
    a = np.zeros((8, 8))
    b = np.zeros(8)
    for i, ((x, y), (u, v)) in enumerate(zip(src, dst, strict=True)):
        a[2 * i] = (x, y, 1, 0, 0, 0, -u * x, -u * y)
        a[2 * i + 1] = (0, 0, 0, x, y, 1, -v * x, -v * y)
        b[2 * i], b[2 * i + 1] = u, v
    try:
        h = np.linalg.solve(a, b)
    except np.linalg.LinAlgError as e:
        raise ValueError("these corners fix no homography") from e
    return np.append(h, 1.0).reshape(3, 3)


def apply(h: np.ndarray, p: Point) -> Point:
    """`p` through `h`."""
    x, y, w = h @ np.array((p[0], p[1], 1.0))
    return float(x / w), float(y / w)


def slice_maps(s: Slice) -> tuple[np.ndarray, np.ndarray]:
    """(window → the slice's unit square, the unit square → the picture), each a 3×3 on
    fractions, top-left origin. A window point is on the slice when the first maps it into
    [0, 1]². The first is the forward map's plain inverse, not rescaled: its third
    coordinate keeps the forward map's sign, positive on the slice, which the shader reads."""
    return np.linalg.inv(homography(WHOLE, s.dst)), homography(WHOLE, s.src)


def through(surface: Surface, p: Point) -> Point | None:
    """The point of the picture a window point `p` shows, through the topmost slice it is
    on; None on no slice. Off, or changing nothing: `p` itself."""
    if surface.identity:
        return p
    for s in reversed(surface.slices):
        back, fwd = slice_maps(s)
        st = apply(back, p)
        if 0.0 <= st[0] <= 1.0 and 0.0 <= st[1] <= 1.0:
            return apply(fwd, st)
    return None


def gl_matrix(h: np.ndarray) -> tuple[float, ...]:
    """`h` for a GLSL `mat3` uniform (column-major)."""
    return tuple(float(v) for v in h.T.reshape(-1))


# ---------------------------------------------------------------- edits

def with_slice(s: Surface, i: int, sl: Slice) -> Surface:
    out = list(s.slices)
    out[i] = sl
    return Surface(s.on, tuple(out), s.masks)


def with_mask(s: Surface, i: int, m: Mask | None) -> Surface:
    """`m` at `i` (at the end when `i` is past the last); None removes mask `i`."""
    out = list(s.masks)
    if m is None:
        del out[i]
    elif i >= len(out):
        out.append(m)
    else:
        out[i] = m
    return Surface(s.on, s.slices, tuple(out))


def moved(q: Quad, corner: int, p: Point) -> Quad | None:
    """`q` with `corner` at `p`, or None when that would leave it no quad (`quad_refusal`)."""
    out = list(q)
    out[corner] = (float(p[0]), float(p[1]))
    return None if quad_refusal(out) else _quad(out)
