"""A slice's warp as data: a grid that bends nothing is the pin exactly, the spline passes
through every control point, a resampled grid keeps the shape, the mesh stays within a
pixel of the curve, a window point goes back through the bend, and the file's grid reads,
writes and is refused in words."""

from __future__ import annotations

import json

import numpy as np
import pytest

from hyperspace import surfaces as S
from hyperspace.surfaces import WHOLE, Grid, Slice, Surface

PIN: S.Quad = ((0.05, 0.1), (0.9, 0.02), (0.97, 0.95), (0.02, 0.88))
SIZE = (1920, 1080)


def _bent(cols: int = 3, rows: int = 3, curve: str = "spline", seed: int = 7) -> Slice:
    """The pin with each control point pushed up to 4 % of the window off where it was."""
    rng = np.random.default_rng(seed)
    off = rng.uniform(-0.04, 0.04, ((cols + 1) * (rows + 1), 2))
    return Slice(dst=PIN, grid=Grid(cols, rows, curve, tuple(map(tuple, off))))


def _column(cols: int = 5, rows: int = 3, k: float = 0.06) -> Slice:
    """The pin bowed as a column bows it: the middle pushed down by up to `k` of the
    window, the top edge less than the bottom."""
    off = [(0.0, k * np.sin(np.pi * c / cols) * (1.0 - 0.5 * (1.0 - r / rows)))
           for r in range(rows + 1) for c in range(cols + 1)]
    return Slice(dst=PIN, grid=Grid(cols, rows, "spline", tuple(off)))


def _dense(n: int = 41) -> np.ndarray:
    return np.linspace(0.0, 1.0, n)


def test_a_grid_that_bends_nothing_is_the_pin_exactly():
    pin = Slice(dst=PIN)
    for curve in S.CURVES:
        zero = S.warped(pin, 4, 2, curve)
        assert zero.grid == Grid.zero(4, 2, curve)
        assert np.array_equal(S.lattice(zero, _dense(), _dense()), S.lattice(pin, _dense(), _dense()))
    h = S.homography(WHOLE, PIN)
    assert S.evaluate(pin, 0.3, 0.6) == pytest.approx(S.apply(h, (0.3, 0.6)), abs=1e-12)


@pytest.mark.parametrize("curve", S.CURVES)
def test_the_curve_passes_through_every_control_point(curve):
    sl = _bent(5, 3, curve)
    g = sl.grid
    pts = S.control_points(sl)
    for row in range(g.rows + 1):
        for col in range(g.cols + 1):
            at = S.evaluate(sl, col / g.cols, row / g.rows)
            assert at == pytest.approx(pts[g.index(col, row)], abs=1e-12)


def test_the_spline_is_smooth_where_the_linear_grid_has_a_corner():
    """Across a control point's column the spline's slope carries on; the linear grid's
    turns there."""
    off = [(0.0, 0.0)] * 16
    for row in range(4):
        off[row * 4 + 1] = (0.0, 0.05)              # the second column pushed down
    slopes = {}
    for curve in S.CURVES:
        sl = Slice(grid=Grid(3, 3, curve, tuple(off)))
        e = 1e-4
        left = (S.evaluate(sl, 1 / 3, 0.5)[1] - S.evaluate(sl, 1 / 3 - e, 0.5)[1]) / e
        right = (S.evaluate(sl, 1 / 3 + e, 0.5)[1] - S.evaluate(sl, 1 / 3, 0.5)[1]) / e
        slopes[curve] = abs(left - right)
    assert slopes["spline"] < 1e-2 < slopes["linear"]


def test_resampling_keeps_the_shape():
    """3 × 3 to 5 × 5 moves the curve by under 2.5 % of its bow; to 6 × 6 and back, whose
    points include the old ones, gives the old grid back."""
    sl = _column(3, 3, k=0.08)
    bow = np.abs(np.asarray(sl.grid.offsets)).max()
    a = S.lattice(sl, _dense(), _dense())
    finer = S.warped(sl, 5, 5)
    assert (finer.grid.cols, finer.grid.rows, finer.grid.curve) == (5, 5, "spline")
    assert np.abs(S.lattice(finer, _dense(), _dense()) - a).max() < 0.025 * bow
    there_and_back = S.warped(S.warped(sl, 6, 6), 3, 3)
    assert np.allclose(there_and_back.grid.offsets, sl.grid.offsets, atol=1e-12)


def test_resampling_a_linear_grid_onto_its_own_lines_is_exact():
    sl = _bent(2, 2, "linear")
    double = S.warped(sl, 4, 4, "linear")
    assert np.abs(S.lattice(double, _dense(), _dense()) - S.lattice(sl, _dense(), _dense())).max() < 1e-12


def test_a_grid_size_is_held_to_its_range():
    g = S.warped(Slice(), 0, 99).grid
    assert (g.cols, g.rows) == (1, S.MAX_CELLS)


def _mesh_at(verts: np.ndarray, idx: np.ndarray, lam) -> tuple[np.ndarray, np.ndarray]:
    """At barycentric `lam` of every triangle: ((u, v), where the GPU draws it in px). The
    (u, v) is interpolated in clip space, each vertex's w its fifth float."""
    v = verts[idx.reshape(-1, 3)].astype(float)
    lw = np.asarray(lam)[None, :] * v[:, :, 4]
    return (np.einsum("k,tkd->td", np.asarray(lam), v[:, :, 2:4]),
            np.einsum("tk,tkd->td", lw, v[:, :, :2]) / lw.sum(1)[:, None])


def test_the_mesh_is_within_a_pixel_of_the_curve():
    """Each vertex is on the curve; inside each triangle the GPU's interpolation leaves the
    curve by under a pixel of a 1920 × 1080 window for a column's bow, and not at all for
    the pin alone."""
    for sl, within in ((_column(), 1.0), (_column(3, 3, k=0.1), 1.0), (S.warped(Slice(dst=PIN), 3, 3), 1e-3)):
        verts, idx = S.tessellate(sl, SIZE)
        g = sl.grid
        nu, nv = g.cols * S.MESH_PER + 1, g.rows * S.MESH_PER + 1
        assert verts.shape == (nu * nv, 5) and idx.shape == ((nu - 1) * (nv - 1) * 6,)
        exact = S.lattice(sl, np.linspace(0, 1, nu), np.linspace(0, 1, nv)) * SIZE
        assert np.abs(verts[:, :2].reshape(nv, nu, 2) - exact).max() < 1e-3
        for lam in ((1 / 3, 1 / 3, 1 / 3), (0.5, 0.5, 0.0), (0.0, 0.5, 0.5), (0.5, 0.0, 0.5)):
            uv, drawn = _mesh_at(verts, idx, lam)
            want = np.array([S.evaluate(sl, *q) for q in uv]) * SIZE
            assert np.hypot(*(drawn - want).T).max() < within


def test_the_mesh_carries_the_slices_uv_and_a_positive_weight():
    verts, _ = S.tessellate(S.warped(Slice(dst=PIN), 1, 1), SIZE, per=2)
    assert tuple(verts[0, 2:4]) == (0.0, 0.0) and tuple(verts[-1, 2:4]) == (1.0, 1.0)
    assert tuple(verts[0, :2]) == pytest.approx((PIN[0][0] * SIZE[0], PIN[0][1] * SIZE[1]), abs=1e-3)
    assert (verts[:, 4] > 0).all() and verts[:, 4].mean() == pytest.approx(1.0, abs=1e-6)


def test_a_window_point_goes_back_through_the_bend():
    sl = _bent(4, 3, "spline")
    surface = Surface(slices=(sl,))
    fwd = S.homography(WHOLE, sl.src)
    for uv in ((0.2, 0.3), (0.5, 0.5), (0.9, 0.85)):
        assert S.unbend(sl, S.evaluate(sl, *uv)) == pytest.approx(uv, abs=1e-6)
        assert S.through(surface, S.evaluate(sl, *uv)) == pytest.approx(S.apply(fwd, uv), abs=1e-6)
    assert S.through(surface, (0.0, 0.999)) is None              # off the slice


def test_moving_control_points_moves_only_them():
    sl = S.warped(Slice(dst=PIN), 3, 3)
    pts = S.control_points(sl)
    moved = S.with_points(sl, {5: (0.4, 0.3), 10: (0.7, 0.6)})
    after = S.control_points(moved)
    assert after[5] == pytest.approx((0.4, 0.3)) and after[10] == pytest.approx((0.7, 0.6))
    assert all(after[i] == pytest.approx(pts[i]) for i in range(16) if i not in (5, 10))


def test_resetting_the_pin_carries_the_grid_and_clearing_it_gives_back_the_pin():
    sl = _bent()
    reset = S.with_slice(Surface(slices=(sl,)), 0, Slice(grid=sl.grid)).slices[0]
    assert reset.grid == sl.grid and reset.dst == WHOLE
    assert S.evaluate(reset, 0.5, 0.5) == pytest.approx(
        np.add((0.5, 0.5), S.bend(sl.grid, [0.5], [0.5])[0, 0]))
    cleared = Slice(sl.src, sl.dst)
    assert S.evaluate(cleared, 0.5, 0.5) == S.evaluate(Slice(dst=PIN), 0.5, 0.5)


def test_a_warp_shows_in_the_words_and_is_never_identity():
    assert Surface(slices=(S.warped(Slice(), 3, 3),)).words() == "pinned · warped"
    assert not Surface(slices=(S.warped(Slice(), 3, 3),)).identity
    assert Surface(slices=(S.warped(Slice(), 3, 3),)).warped


def test_a_grid_reads_back_as_it_was_written():
    s = Surface(slices=(_bent(5, 3, "linear"), Slice(dst=PIN)))
    row = json.loads(json.dumps(S.row_of(s, 3.0)))
    assert "grid" not in row["slices"][1]
    back, said = S.read(row)
    assert back == s and said == []


@pytest.mark.parametrize(("grid", "why"), [
    ("x", "a table"),
    ({"cols": 0, "rows": 3, "offsets": []}, "whole numbers"),
    ({"cols": 3, "rows": 17, "offsets": []}, "whole numbers"),
    ({"cols": 1.5, "rows": 1, "offsets": []}, "whole numbers"),
    ({"cols": 1, "rows": 1, "curve": "bezier", "offsets": [[0, 0]] * 4}, "curve"),
    ({"cols": 1, "rows": 1, "offsets": [[0, 0]] * 3}, "(cols + 1)"),
    ({"cols": 1, "rows": 1, "offsets": [[0, 0]] * 3 + [[0, float("nan")]]}, "offset"),
    ({"cols": 1, "rows": 1, "offsets": [[0, 0]] * 3 + [[0, 9]]}, "offset"),
])
def test_a_grid_that_is_not_one_is_refused_in_words_and_the_slice_kept(grid, why):
    assert why in S.grid_refusal(grid)
    s, said = S.read({"slices": [{"dst": [list(p) for p in PIN], "grid": grid}]})
    assert s.slices == (Slice(dst=PIN),)
    assert said == [f"slice 1's warp left out: {S.grid_refusal(grid)}"]


def test_a_grid_with_no_curve_is_a_spline():
    s, said = S.read({"slices": [{"grid": {"cols": 1, "rows": 1, "offsets": [[0, 0]] * 4}}]})
    assert s.slices[0].grid == Grid.zero(1, 1, "spline") and said == []


def test_a_window_point_goes_back_through_an_uneven_grid():
    """Columns at 0.1, 0.2, 0.8 and 0.9 of the window: shallow cells beside a steep one,
    which a search from the pin's inverse alone overshoots."""
    xs, home = (0.1, 0.2, 0.8, 0.9), (0.0, 1 / 3, 2 / 3, 1.0)
    off = tuple((xs[c] - home[c], 0.0) for _ in range(4) for c in range(4))
    for curve in S.CURVES:
        sl = Slice(grid=Grid(3, 3, curve, off))
        for uv in ((0.4, 0.5), (0.05, 0.3), (0.7, 0.9), (0.95, 0.1)):
            assert S.unbend(sl, S.evaluate(sl, *uv)) == pytest.approx(uv, abs=1e-6)


def test_a_window_point_near_a_rotated_slices_far_edge_goes_back():
    """A 1 × 1 warp that turns the whole picture: a point just inside the edge at u = 1
    is found inside, not on the extrapolated side past it; one just outside is not."""
    want = {(0, 0): (0.875, 0.375), (1, 0): (0.625, 0.875), (0, 1): (0.375, 0.125),
            (1, 1): (0.125, 0.625)}
    off = tuple((want[(c, r)][0] - c, want[(c, r)][1] - r) for r in range(2) for c in range(2))
    for curve in S.CURVES:
        sl = Slice(grid=Grid(1, 1, curve, off))
        assert S.unbend(sl, S.evaluate(sl, 0.98, 0.5)) == pytest.approx((0.98, 0.5), abs=1e-6)
        assert S.through(Surface(slices=(sl,)), S.evaluate(sl, 0.98, 0.5)) is not None
        assert S.through(Surface(slices=(sl,)), (0.95, 0.95)) is None


def test_a_window_point_far_off_a_warped_slice_is_given_up_on_quickly():
    off = tuple((0.0, 0.02 * (c % 2)) for _ in range(4) for c in range(4))
    sl = Slice(dst=((0.7, 0.0), (0.9, 0.0), (0.9, 1.0), (0.7, 1.0)), grid=Grid(3, 3, "spline", off))
    calls = []
    real = S.evaluate

    def counted(*a):
        calls.append(a)
        return real(*a)

    S.evaluate = counted
    try:
        assert S.unbend(sl, (0.15, 0.5)) is None
    finally:
        S.evaluate = real
    assert len(calls) < 40


def test_the_lattice_unbend_starts_from_is_made_once_per_slice():
    sl = _column()
    S._SEEDS.clear()
    S.unbend(sl, S.evaluate(sl, 0.3, 0.6))
    first = S._SEEDS[sl]
    S.unbend(sl, S.evaluate(sl, 0.7, 0.2))
    assert S._SEEDS[sl] is first
    moved = S.with_points(sl, {3: (0.5, 0.2)})
    S.unbend(moved, S.evaluate(moved, 0.3, 0.6))
    assert S._SEEDS[moved] is not first
