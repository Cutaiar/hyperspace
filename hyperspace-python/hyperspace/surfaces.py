"""A display's surface: where its picture lands on the projector's window, and where light
is let through.

A `Surface` is one display's (its row in this Mac's ``devices.surfaces``, by the display's
label, kept by `surfacelist.SurfaceList`). It holds:

- **slices**, each a `src` quad in the picture and a `dst` quad on the window: the part of
  the picture in `src` is drawn onto `dst`, squared by a homography (exact perspective).
  A corner pin is one slice whose `src` is the whole picture. The list is the draw order:
  a later slice is on top. A slice has a `name`, is `on` or off, and its `dst` edge is
  `feather` window px soft, inside the quad. One that is off, or whose quads are refused,
  is not drawn (`drawn`); the others still are.
  A slice may carry a **grid** (a warp): cols × rows cells of control points over its pin,
  each stored as its offset from where the pin puts it, so the slice bends onto a curved
  surface. `evaluate` is where a point of the slice lands; with no grid, the pin's
  homography alone.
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
from dataclasses import dataclass, field, replace

import numpy as np

SCHEMA = "surfaces/3"
# the schemas before it, which the app refuses and tools/migrate_library.py lifts
OLDER = ("surfaces/1", "surfaces/2")
MAX_SLICES = 16
MAX_MASKS = 16
MAX_POINTS = 64                  # in one mask
MAX_FEATHER = 200.0              # px of the window
MAX_NAME = 40                    # characters of a slice's name
REACH = (-1.0, 2.0)              # how far past the window a point may sit, in fractions
MIN_AREA = 1e-6                  # a quad smaller than this, in fractions², is refused
MAX_CELLS = 16                   # a grid's cols, and its rows
MAX_OFFSET = REACH[1] - REACH[0]  # how far a control point may sit from where the pin puts it
CURVES = ("spline", "linear")
MESH_PER = 8                     # a grid cell is drawn as MESH_PER × MESH_PER quads
# the editor's handles the projector draws over a surface: (x, y, kind), at most MAX_MARKS
MARK_CORNER, MARK_POINT, MARK_SELECTED = 0, 1, 2
MAX_MARKS = 128

Point = tuple[float, float]
Quad = tuple[Point, Point, Point, Point]

WHOLE: Quad = ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))


@dataclass(frozen=True)
class Grid:
    """A warp's control points over a slice: (cols + 1) × (rows + 1) of them, row by row
    from the top, each an offset in window fractions from where the slice's pin puts it.
    `curve` is "spline" (Catmull-Rom, through every point) or "linear" (bilinear cells)."""

    cols: int
    rows: int
    curve: str
    offsets: tuple[Point, ...]

    @classmethod
    def zero(cls, cols: int = 3, rows: int = 3, curve: str = "spline") -> Grid:
        """A grid that bends nothing: the pin itself."""
        return cls(cols, rows, curve, ((0.0, 0.0),) * ((cols + 1) * (rows + 1)))

    def index(self, col: int, row: int) -> int:
        return row * (self.cols + 1) + col


@dataclass(frozen=True)
class Slice:
    """The picture inside `src` drawn onto `dst` on the window, when `on`; `dst`'s edge
    ramps up over `feather` window px inside it. Bent by `grid` when it has one."""

    src: Quad = WHOLE
    dst: Quad = WHOLE
    name: str = ""
    on: bool = True
    feather: float = 0.0
    grid: Grid | None = None

    @property
    def plain(self) -> bool:
        """The whole picture on the whole window, hard-edged, unbent and on: changes
        nothing."""
        return (self.on and self.feather <= 0.0 and self.grid is None
                and _same(self.src, WHOLE) and _same(self.dst, WHOLE))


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
        return not self.masks and len(self.slices) == 1 and self.slices[0].plain

    @property
    def pinned(self) -> bool:
        """Any slice moves the picture."""
        return any(s.grid is not None or not (_same(s.src, WHOLE) and _same(s.dst, WHOLE))
                   for s in self.slices)

    @property
    def warped(self) -> bool:
        """Any slice has a grid: the presenter draws it as a mesh."""
        return any(s.grid is not None for s in self.slices)

    @property
    def identity_on(self) -> bool:
        """True when, turned on, it would change nothing."""
        return Surface(True, self.slices, self.masks).identity

    def words(self) -> str:
        """"pinned · 2 masks", "3 slices · 1 not drawn", "off", "" when it changes
        nothing."""
        if not self.on:
            return "off" if not self.identity_on else ""
        bits = []
        if len(self.slices) > 1:
            bits.append(f"{len(self.slices)} slices")
        elif self.pinned:
            bits.append("pinned")
        elif any(sl.feather > 0.0 for sl in self.slices):
            bits.append("feathered")
        dark = len(self.slices) - len(drawn(self))
        if dark:
            bits.append(f"{dark} not drawn")
        if self.warped:
            bits.append("warped")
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


def inside(q: Quad, p: Point) -> bool:
    """`p` inside (or on) the convex quad `q`, wound either way."""
    turns = [_cross(q[i], q[(i + 1) % 4], p) for i in range(4)]
    return all(t >= 0 for t in turns) or all(t <= 0 for t in turns)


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


def _count(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= MAX_CELLS


def grid_refusal(g) -> str:
    """Why `g` (a row's `grid`) is not a warp a slice can use ("" when it is)."""
    if not isinstance(g, dict):
        return "a grid is a table"
    cols, rows = g.get("cols"), g.get("rows")
    if not (isinstance(cols, int) and isinstance(rows, int) and _count(cols) and _count(rows)):
        return f"its cols and rows are whole numbers from 1 to {MAX_CELLS}"
    if g.get("curve", "spline") not in CURVES:
        return f"its curve is one of {', '.join(CURVES)}"
    off = g.get("offsets")
    if not isinstance(off, list) or len(off) != (cols + 1) * (rows + 1):
        return "it has (cols + 1) × (rows + 1) offsets"
    for d in off:
        if not (isinstance(d, (list, tuple)) and len(d) == 2 and all(_finite(v) for v in d)
                and all(abs(float(v)) <= MAX_OFFSET for v in d)):
            return f"an offset is not a pair of numbers within ±{MAX_OFFSET:g}"
    return ""


def _grid(g) -> Grid:
    """A row's `grid` that `grid_refusal` passed."""
    return Grid(int(g["cols"]), int(g["rows"]), str(g.get("curve", "spline")),
                tuple((float(d[0]), float(d[1])) for d in g["offsets"]))


# ---------------------------------------------------------------- the file's row

def clamp_feather(v) -> float:
    """`v` as a feather the file keeps as it is: 0 to `MAX_FEATHER` px, 0 for no number."""
    return min(max(float(v), 0.0), MAX_FEATHER) if _finite(v) else 0.0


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
            name = s.get("name", "")
            feather = s.get("feather", 0.0)
            grid = None
            if s.get("grid") is not None:
                why = grid_refusal(s["grid"])
                if why:
                    said.append(f"slice {i + 1}'s warp left out: {why}")
                else:
                    grid = _grid(s["grid"])
            slices.append(Slice(q_src, q_dst,
                                name=name[:MAX_NAME] if isinstance(name, str) else "",
                                on=s.get("on") is not False,
                                feather=clamp_feather(feather), grid=grid))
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
            masks.append(Mask(points, clamp_feather(m.get("feather", 0.0)), m.get("invert") is True))
        if len(raw_masks) > MAX_MASKS:
            said.append(f"only the first {MAX_MASKS} masks are used")
    elif raw_masks is not None:
        said.append("masks is not a list")
    return Surface(on=e.get("on") is not False, slices=tuple(slices) or (Slice(),),
                   masks=tuple(masks)), said


def _slice_row(sl: Slice) -> dict:
    out: dict = {"src": [list(p) for p in sl.src], "dst": [list(p) for p in sl.dst],
                 "name": sl.name, "on": sl.on, "feather": sl.feather}
    if sl.grid is not None:
        g = sl.grid
        out["grid"] = {"cols": g.cols, "rows": g.rows, "curve": g.curve,
                       "offsets": [list(d) for d in g.offsets]}
    return out


def row_of(s: Surface, at: float) -> dict:
    """`s` as the file's row, chosen at `at` (wall seconds)."""
    return {"on": s.on, "at": at,
            "slices": [_slice_row(sl) for sl in s.slices],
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


def drawn(surface: Surface) -> tuple[Slice, ...]:
    """The slices that are drawn, in order: those on whose quads are not refused and fix a
    homography. Turned off, the whole picture on the whole window."""
    if not surface.on:
        return (Slice(),)
    out = []
    for s in surface.slices:
        if not s.on or quad_refusal(s.src) or quad_refusal(s.dst):
            continue
        try:
            slice_maps(s)
        except (ValueError, np.linalg.LinAlgError):
            continue
        out.append(s)
    return tuple(out)


def through(surface: Surface, p: Point) -> Point | None:
    """The point of the picture a window point `p` shows, through the topmost slice drawn
    there; None on no slice. Off, or changing nothing: `p` itself."""
    if surface.identity:
        return p
    for s in reversed(drawn(surface)):
        back, fwd = slice_maps(s)
        st = apply(back, p) if s.grid is None else unbend(s, p)
        if st is not None and 0.0 <= st[0] <= 1.0 and 0.0 <= st[1] <= 1.0:
            return apply(fwd, st)
    return None


def gl_matrix(h: np.ndarray) -> tuple[float, ...]:
    """`h` for a GLSL `mat3` uniform (column-major)."""
    return tuple(float(v) for v in h.T.reshape(-1))


# ---------------------------------------------------------------- the warp

def _weights(t: np.ndarray, n: int, curve: str) -> np.ndarray:
    """(len(t), n + 1): how much each of n + 1 evenly spaced control points counts at each
    of `t` (0 to 1). "linear" is a hat per point; "spline" is uniform Catmull-Rom, its two
    points past the ends taken in a straight line from the last two (P₋₁ = 2P₀ − P₁), so
    each weight row sums to 1 and an even spacing stays even."""
    t = np.clip(np.asarray(t, float), 0.0, 1.0) * n
    k = np.minimum(np.floor(t).astype(int), n - 1)
    f = t - k
    w = np.zeros((t.size, n + 1))
    rows = np.arange(t.size)
    if curve == "linear":
        w[rows, k] += 1.0 - f
        w[rows, k + 1] += f
        return w
    f2, f3 = f * f, f * f * f
    basis = (0.5 * (-f3 + 2 * f2 - f), 0.5 * (3 * f3 - 5 * f2 + 2),
             0.5 * (-3 * f3 + 4 * f2 + f), 0.5 * (f3 - f2))
    for j, b in zip(range(-1, 3), basis, strict=True):
        at = k + j
        lo, hi = at < 0, at > n
        mid = ~(lo | hi)
        w[rows[mid], at[mid]] += b[mid]
        w[rows[lo], 0] += 2 * b[lo]                    # P₋₁ = 2P₀ − P₁
        w[rows[lo], 1] -= b[lo]
        w[rows[hi], n] += 2 * b[hi]                    # Pₙ₊₁ = 2Pₙ − Pₙ₋₁
        w[rows[hi], n - 1] -= b[hi]
    return w


def _offsets(g: Grid) -> np.ndarray:
    return np.asarray(g.offsets, float).reshape(g.rows + 1, g.cols + 1, 2)


def bend(g: Grid, u, v) -> np.ndarray:
    """The grid's offset at each (u, v) of the lattice `v` × `u`: shape (len(v), len(u), 2)."""
    wu = _weights(np.atleast_1d(u), g.cols, g.curve)
    wv = _weights(np.atleast_1d(v), g.rows, g.curve)
    return np.einsum("aj,bi,jid->abd", wv, wu, _offsets(g))


def _pin(sl: Slice, u: np.ndarray, v: np.ndarray) -> np.ndarray:
    """The pin's homography of the lattice `v` × `u`, (len(v), len(u), 2) window fractions."""
    h = homography(WHOLE, sl.dst)
    uu, vv = np.meshgrid(u, v)
    p = np.stack((uu, vv, np.ones_like(uu)), axis=-1) @ h.T
    return p[..., :2] / p[..., 2:3]


def lattice(sl: Slice, u, v) -> np.ndarray:
    """`evaluate` over the lattice `v` × `u` at once: (len(v), len(u), 2)."""
    u, v = np.atleast_1d(np.asarray(u, float)), np.atleast_1d(np.asarray(v, float))
    p = _pin(sl, u, v)
    return p if sl.grid is None else p + bend(sl.grid, u, v)


def evaluate(sl: Slice, u: float, v: float) -> Point:
    """Where the point (u, v) of the slice's unit square lands on the window, in fractions:
    the pin's homography of it, plus the grid's offset there."""
    x, y = lattice(sl, [u], [v])[0, 0]
    return float(x), float(y)


_SEEDS: dict[Slice, tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
SEEDS_KEPT = 32


def _seeds(sl: Slice) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """(u, v, where the lattice `v` × `u` lands): the slice's mesh lattice, which `unbend`
    starts from, made once per slice (the last `SEEDS_KEPT` slices are kept)."""
    have = _SEEDS.get(sl)
    if have is not None:
        return have
    if len(_SEEDS) >= SEEDS_KEPT:
        _SEEDS.clear()
    _SEEDS[sl] = _lattice_of(sl)
    return _SEEDS[sl]


def _lattice_of(sl: Slice) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    g = sl.grid
    nu, nv = (g.cols, g.rows) if g is not None else (1, 1)
    u = np.linspace(0.0, 1.0, nu * MESH_PER + 1)
    v = np.linspace(0.0, 1.0, nv * MESH_PER + 1)
    return u, v, lattice(sl, u, v)


def unbend(sl: Slice, p: Point, steps: int = 24) -> Point | None:
    """The (u, v) of the slice that lands on the window point `p`; None where none does
    (`p` is off the slice) or the search does not settle (the grid folds there). Newton's
    method inside the unit square, started from the nearest point of the slice's mesh
    lattice, each step halved until it lands nearer; it stops when no step does."""
    goal, e = np.asarray(p, float), 1e-6
    u, v, at = _seeds(sl)
    near = np.hypot(*(at - goal).transpose(2, 0, 1))
    j, i = np.unravel_index(int(np.argmin(near)), near.shape)
    st = np.array((u[i], v[j]))

    def miss(q: np.ndarray) -> np.ndarray:
        return np.array(evaluate(sl, *q)) - goal

    def slope(q: np.ndarray, axis: int) -> np.ndarray:
        d = np.zeros(2)
        d[axis] = -e if q[axis] + e > 1.0 else e        # inward at the far edge
        return (miss(q + d) - miss(q)) / d[axis]

    off = miss(st)
    for _ in range(steps):
        gap = float(np.hypot(*off))
        if gap < 1e-10:
            break
        try:
            step = np.linalg.solve(np.column_stack((slope(st, 0), slope(st, 1))), off)
        except np.linalg.LinAlgError:
            return None
        k = 1.0
        while k > 1e-3:
            nxt = np.clip(st - k * step, 0.0, 1.0)
            trial = miss(nxt)
            if float(np.hypot(*trial)) < gap:
                st, off = nxt, trial
                break
            k *= 0.5
        else:
            break
    if float(np.hypot(*off)) > 1e-7:
        return None
    return float(st[0]), float(st[1])


def resample(g: Grid, cols: int, rows: int) -> Grid:
    """`g` as a cols × rows grid of the same curve: each new control point is the old
    curve's offset there, so the shape stays."""
    cols, rows = (min(max(int(n), 1), MAX_CELLS) for n in (cols, rows))
    d = bend(g, np.linspace(0.0, 1.0, cols + 1), np.linspace(0.0, 1.0, rows + 1))
    return Grid(cols, rows, g.curve, tuple((float(x), float(y)) for x, y in d.reshape(-1, 2)))


def control_points(sl: Slice) -> tuple[Point, ...]:
    """Where each of the grid's control points is on the window, in its order; () with no
    grid."""
    g = sl.grid
    if g is None:
        return ()
    p = _pin(sl, np.linspace(0.0, 1.0, g.cols + 1), np.linspace(0.0, 1.0, g.rows + 1))
    return tuple((float(x), float(y)) for x, y in (p + _offsets(g)).reshape(-1, 2))


def with_points(sl: Slice, at: dict[int, Point]) -> Slice:
    """`sl` with each control point `i` of `at` moved to its window point."""
    g = sl.grid
    if g is None:
        return sl
    home = np.asarray(control_points(sl)) - _offsets(g).reshape(-1, 2)
    off = list(g.offsets)
    for i, p in at.items():
        dx, dy = (float(p[0]) - home[i, 0], float(p[1]) - home[i, 1])
        off[i] = (min(max(dx, -MAX_OFFSET), MAX_OFFSET), min(max(dy, -MAX_OFFSET), MAX_OFFSET))
    return replace(sl, grid=Grid(g.cols, g.rows, g.curve, tuple(off)))


def card_grid(sl: Slice) -> tuple[float, ...]:
    """The test card's lines for `sl`'s warp (`outputs.Handoff.card_grid`): its cols and rows,
    then the picture → the slice's unit square (the inverse of its `src` map) as a GLSL
    `mat3`; () with no grid."""
    if sl.grid is None:
        return ()
    unit = gl_matrix(np.linalg.inv(homography(WHOLE, sl.src)))
    return (float(sl.grid.cols), float(sl.grid.rows), *unit)


def tessellate(sl: Slice, size: tuple[int, int], per: int = MESH_PER
               ) -> tuple[np.ndarray, np.ndarray]:
    """The slice as triangles: (vertices, indices). Each vertex is five float32s: where it
    lands (`evaluate`) in window px from the top-left, its (u, v) on the slice, and the
    pin's homogeneous weight there (positive, 1 on average), which the presenter gives the
    GPU as the vertex's w so (u, v) is interpolated as the pin's perspective has it: with
    no bend, each triangle maps exactly as the pin does. Each grid cell is `per` × `per`
    quads (the pin alone, one cell); indices are uint32 triangles."""
    g = sl.grid
    nu, nv = (g.cols, g.rows) if g is not None else (1, 1)
    u = np.linspace(0.0, 1.0, nu * per + 1)
    v = np.linspace(0.0, 1.0, nv * per + 1)
    at = lattice(sl, u, v) * np.array([float(size[0]), float(size[1])])
    uu, vv = np.meshgrid(u, v)
    w = np.stack((uu, vv, np.ones_like(uu)), axis=-1) @ homography(WHOLE, sl.dst)[2]
    w = w / np.mean(w)
    verts = np.concatenate((at, uu[..., None], vv[..., None], w[..., None]), axis=-1)
    cu = len(u)
    a = (np.arange(len(v) - 1)[:, None] * cu + np.arange(cu - 1)[None, :]).reshape(-1)
    idx = np.stack((a, a + 1, a + cu + 1, a, a + cu + 1, a + cu), axis=-1).reshape(-1)
    return verts.reshape(-1, 5).astype("f4"), idx.astype("u4")


# ---------------------------------------------------------------- edits

def warped(sl: Slice, cols: int, rows: int, curve: str = "spline") -> Slice:
    """`sl` with a cols × rows grid of `curve`: its current grid resampled to that size, or
    a grid that bends nothing when it has none."""
    cols, rows = (min(max(int(n), 1), MAX_CELLS) for n in (cols, rows))
    curve = curve if curve in CURVES else "spline"
    g = sl.grid
    if g is None:
        return replace(sl, grid=Grid.zero(cols, rows, curve))
    if (cols, rows) != (g.cols, g.rows):
        g = resample(g, cols, rows)
    return replace(sl, grid=Grid(g.cols, g.rows, curve, g.offsets))


def with_slice(s: Surface, i: int, sl: Slice) -> Surface:
    out = list(s.slices)
    out[i] = sl
    return Surface(s.on, tuple(out), s.masks)


def with_slices(s: Surface, slices) -> Surface:
    """`s` with these slices (at least one: none puts the whole picture back)."""
    return Surface(s.on, tuple(slices)[:MAX_SLICES] or (Slice(),), s.masks)


def split(n: int, across: bool) -> tuple[Slice, ...]:
    """The whole picture in `n` slices side by side (`across`) or stacked, each a
    rectangle of the picture on the same rectangle of the window, named "1 of n" and on."""
    n = max(1, min(int(n), MAX_SLICES))
    out = []
    for i in range(n):
        a, b = i / n, (i + 1) / n
        q: Quad = (((a, 0.0), (b, 0.0), (b, 1.0), (a, 1.0)) if across else
                   ((0.0, a), (1.0, a), (1.0, b), (0.0, b)))
        out.append(Slice(q, q, name=f"{i + 1} of {n}"))
    return tuple(out)


Corner = tuple[int, int]            # (slice, corner)


def welded(slices, at: Corner, size: tuple[float, float], reach: float) -> tuple[Corner, ...]:
    """The `dst` corners welded to corner `at`: `at` and each other slice's corner within
    `reach` window px of it (`size` the window's px), one per slice at most, the nearest."""
    i0, c0 = at
    p = slices[i0].dst[c0]
    out = [at]
    for i, s in enumerate(slices):
        if i == i0:
            continue
        best, pick = reach, None
        for c, q in enumerate(s.dst):
            d = math.hypot((q[0] - p[0]) * size[0], (q[1] - p[1]) * size[1])
            if d <= best:
                best, pick = d, c
        if pick is not None:
            out.append((i, pick))
    return tuple(out)


def snapped(slices, group, p: Point, size: tuple[float, float], reach: float) -> Point:
    """`p`, or the nearest `dst` corner within `reach` window px of it of a slice that has
    no corner in `group`: where a corner dragged there welds."""
    mine = {i for i, _ in group}
    best, out = reach, p
    for i, s in enumerate(slices):
        if i in mine:
            continue
        for q in s.dst:
            d = math.hypot((q[0] - p[0]) * size[0], (q[1] - p[1]) * size[1])
            if d <= best:
                best, out = d, q
    return out


def moved_corners(s: Surface, group, p: Point, which: str = "dst") -> Surface | None:
    """`s` with each (slice, corner) of `group` in the `which` quad ("dst" or "src") at `p`,
    or None when that would leave any of them no quad."""
    out = list(s.slices)
    for i, c in group:
        q = moved(getattr(out[i], which), c, p)
        if q is None:
            return None
        out[i] = replace(out[i], **{which: q})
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
