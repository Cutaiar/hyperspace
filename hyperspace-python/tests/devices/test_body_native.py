"""The compiled half of the body fit (`bodynative`, ``native/hs_body``) answers as `skeleton`'s Python
does: the points kept, the voxels, a limb placed afresh, the pose settled on and how well it matches.

What is chosen (points, voxels, limbs) is the same exactly. A settled pose may differ by `NEAR`: each
step solves 45 equations, and the two add the same numbers in another order."""

from __future__ import annotations

import math
import os
from dataclasses import replace

import numpy as np
import pytest

from hyperspace import bodynative as N
from hyperspace import kinect
from hyperspace import skeleton as S

NEAR = 1e-10            # metres, and of a cost or a confidence
AT = (0.05, -1.0, -0.5)
VIEW = S.View(mirror=True, centre=2.0)
POSES = {
    "hanging": {}, "one arm up": {"raise_r": 100, "bend_r": 60}, "reaching": {"reach_l": 90, "reach_r": 80},
    "turned": {"yaw": 1.2, "raise_l": 40}, "striding": {"step_l": 25, "step_r": -25, "knee_r": 30},
    "unmirrored": {"mirror": False, "raise_l": 150},
}


@pytest.fixture(autouse=True)
def _built(request):
    if not N.built() and "no_library" not in request.node.name:
        if os.environ.get("CI"):
            pytest.fail(N.WHY_NOT)
        pytest.skip(N.WHY_NOT)


@pytest.fixture()
def both(monkeypatch):
    """What `ask()` gives compiled, and in Python."""
    def run(ask):
        compiled = ask()
        with monkeypatch.context() as m:
            m.setattr(N, "LIB", None)
            return compiled, ask()
    return run


def figure(pose: dict) -> tuple[np.ndarray, S.View]:
    pose = {"mirror": True, **pose}
    return S.figure(1.75, AT, **pose), replace(VIEW, mirror=pose["mirror"])


def cloud(truth, view: S.View, floor: float | None = -1.0, wall: float | None = 4.2):
    d = S.figure_depth(truth, view, floor=floor, wall=wall)
    o = kinect.Options(mirror=view.mirror, centre=view.centre, step=view.step, near=0.5, far=3.5)
    return kinect.deproject(d, view.focal, o)[0], d


def suggestions(pose: dict, off: float = 0.0, seed: int = 0) -> tuple[np.ndarray, S.Suggestions]:
    """A pose `off` metres from the one a frame shows, and the frame's suggestions."""
    truth, view = figure(pose)
    pts, depth = cloud(truth, view)
    red = S.reduce(pts, depth=depth, view=view)
    rng = np.random.default_rng(seed)
    p = truth + rng.uniform(-off, off, truth.shape)
    return p, S.Suggestions(red.centroids, red.counts, depth, view, red.up, p, truth, 1 / 30, 1.75,
                            -1.0 if view.mirror else 1.0, S.TUBE_R * 1.75)


def close(got, want) -> bool:
    return np.allclose(got, want, rtol=0, atol=NEAR, equal_nan=True)


# ---------------------------------------------------------------- the person, cut out

@pytest.mark.parametrize("pose", POSES.values(), ids=POSES)
@pytest.mark.parametrize("floor", (-1.0, None), ids=("floor", "no floor"))
def test_a_cloud_is_reduced_to_the_same_points_to_the_last_bit(both, pose, floor):
    truth, view = figure(pose)
    pts, depth = cloud(truth, view, floor=floor)
    got, want = both(lambda: S.reduce(pts, depth=depth, view=view))
    assert len(want.points) > 1000
    for name in ("points", "centroids", "counts"):
        assert np.array_equal(getattr(got, name), getattr(want, name)), name
    assert (got.floor, got.extent, got.cut, got.cut_top) == (want.floor, want.extent, want.cut, want.cut_top)


def room(rng: np.random.Generator, view: S.View) -> np.ndarray:
    """A picture of slabs, ramps and holes at random depths over a wall, in millimetres."""
    h, w = view.height, view.width
    d = np.full((h, w), rng.integers(3000, 5000), np.float64)
    for _ in range(rng.integers(1, 12)):
        y, x = rng.integers(-40, h), rng.integers(-40, w)
        box = np.s_[max(y, 0):max(y + rng.integers(4, h), 0), max(x, 0):max(x + rng.integers(4, w // 2), 0)]
        slab = d[box]
        rows, cols = np.indices(slab.shape)
        slab[:] = rng.integers(700, 3500) + rows * rng.uniform(-3, 3) + cols * rng.uniform(-3, 3)
    d += rng.integers(-12, 13, d.shape) * rng.integers(0, 4)
    d[rng.random(d.shape) < rng.choice((0.0, 0.02, 0.3))] = 0
    return np.clip(d, 0, 65535).astype(np.uint16)


@pytest.mark.parametrize("seed", range(60))
def test_a_picture_of_anything_keeps_the_same_points(both, seed):
    rng = np.random.default_rng(seed)
    w, h = int(rng.integers(40, 220)), int(rng.integers(40, 160))
    view = S.View(focal=w * 0.9, width=w, height=h, centre=2.0, mirror=bool(seed % 2),
                  step=int(rng.integers(1, 4)))
    d = room(rng, view)
    if seed % 5 == 0:
        d = np.repeat(d, 2, axis=1)                      # a picture wider than its view says
    o = kinect.Options(mirror=view.mirror, centre=2.0, step=view.step, near=0.0, far=65.0)
    pts = kinect.deproject(d, view.focal, o)[0].astype(np.float64)
    drop = None if seed % 3 == 0 else rng.random(len(pts)) < 0.1
    got, want = both(lambda: S.foreground(pts, d, view, drop))
    assert got.dtype == want.dtype == bool and np.array_equal(got, want)


def test_the_pictures_tried_do_have_people_and_rooms_in_them():
    kept = []
    for seed in range(60):
        rng = np.random.default_rng(seed)
        w, h = int(rng.integers(40, 220)), int(rng.integers(40, 160))
        view = S.View(focal=w * 0.9, width=w, height=h, mirror=True, step=1)
        d = room(rng, view)
        pts = kinect.deproject(d, view.focal, kinect.Options(mirror=True, centre=2.0, step=1, near=0.0,
                                                             far=65.0))[0]
        kept.append(S.foreground(pts, d, view).mean())
    assert sum(0 < k < 0.9 for k in kept) > 10 and 0 in kept


@pytest.mark.parametrize("deeper", (0, 1, -1), ids=("equal", "left nearer", "right nearer"))
def test_of_two_parts_as_near_the_first_is_kept(both, deeper):
    d = np.full((120, 160), 4000, np.uint16)
    d[30:90, 30:60], d[30:90, 100:130] = 2000 - (deeper > 0), 2000 - (deeper < 0)
    view = S.View(focal=140.0, width=160, height=120, mirror=False, step=1)
    pts = kinect.deproject(d, 140.0, kinect.Options(mirror=False, centre=2.0, step=1, near=0.5, far=3.0))[0]
    got, want = both(lambda: S.foreground(pts, d, view))
    assert np.array_equal(got, want) and 0 < got.sum() < len(pts)
    assert (pts[got, 0] < 0).all() if deeper >= 0 else (pts[got, 0] > 0).all()


@pytest.mark.parametrize("shape", ((0, 0), (1, 1), (1, 40), (40, 1), (3, 3)))
def test_a_picture_with_almost_nothing_in_it(both, shape):
    d = np.full(shape, 1500, np.uint16)
    view = S.View(focal=30.0, width=max(shape[1], 1), height=max(shape[0], 1), step=1)
    for pts in (np.zeros((0, 3)), np.zeros((4, 3)), np.array([[0.0, 0.0, 2.0], [9.0, -9.0, 5.0]])):
        for drop in (None, np.ones(len(pts), bool)):
            got, want = both(lambda pts=pts, drop=drop: S.foreground(pts, d, view, drop))
            assert np.array_equal(got, want) and len(got) == len(pts)


@pytest.mark.parametrize("n", (0, 1, 5000))
def test_voxels_are_the_same_in_the_same_order(both, n):
    pts = np.random.default_rng(n).normal(0, 1.5, (n, 3))
    pts[::7] = np.round(pts[::7] / S.CELL) * S.CELL      # on the cells' own borders
    (gc, gn), (wc, wn) = both(lambda: S.voxels(pts, S.CELL))
    assert np.array_equal(gc, wc) and np.array_equal(gn, wn) and gn.sum() == n


def test_a_blob_bigger_than_a_person_is_cut_to_the_same_points(both):
    truth, _ = figure(POSES["turned"])
    pts = np.random.default_rng(5).uniform((-2, -1.2, -2), (2, 1, 1), (20000, 3))
    red = S.Reduced(pts, np.ones(len(pts)), pts, np.array([0.0, 1.0, 0.0]), None, (-1.2, 1.0))
    got, want = both(lambda: S._near_body(red, truth, 1.75))
    assert np.array_equal(got.points, want.points) and 100 < len(want.points) < len(pts)
    assert np.array_equal(got.centroids, want.centroids) and got.extent == want.extent


# ---------------------------------------------------------------- the fit

@pytest.mark.parametrize("pose", POSES.values(), ids=POSES)
@pytest.mark.parametrize("limbs", (None, [2], [3, 0]), ids=str)
def test_limbs_are_placed_the_same(both, pose, limbs):
    p, seen = suggestions(pose, off=0.05)
    for s in (seen, replace(seen, depth=None, view=None)):
        got, want = both(lambda s=s: S.search_limbs(p, s, limbs))
        assert not np.array_equal(want, p) and close(got, want)


@pytest.mark.parametrize("pose", POSES.values(), ids=POSES)
@pytest.mark.parametrize("off", (0.0, 0.03, 0.3))
def test_a_pose_settles_the_same(both, pose, off):
    p, seen = suggestions(pose, off)
    for s in (seen, replace(seen, depth=None, view=None)):
        (got, gc), (want, wc) = both(lambda s=s: S.settle(p, s, S.WEIGHTS, S.ITERATIONS))
        assert close(got, want) and gc.keys() == wc.keys()
        assert close(list(gc.values()), list(wc.values()))


@pytest.mark.parametrize("term", S.TERM_NAMES)
def test_each_term_beside_the_bones_costs_and_pulls_the_same(both, term):
    # tangled enough that every term has something to say
    p, s = suggestions(POSES["one arm up"], off=0.25, seed=3)
    p[S.J["r_wrist"]] = p[S.J["pelvis"]] + (0.0, 0.25, 0.12)
    p[S.J["head"]] = p[S.J["neck"]] - (0.0, 0.1, 0.0)
    s = replace(s, predicted=p + 0.1, previous=s.previous + 0.4)
    # alone, a term leaves most of the 45 unknowns to the damping
    weights = {n: 0.0 for n in S.TERM_NAMES} | {"bones": 1.0, "prediction": 1.0, term: 5.0}
    for n in (0, 1, 3):
        (got, gc), (want, wc) = both(lambda n=n: S.settle(p, s, weights, n))
        assert wc[term] > 0 and close(got, want) and gc.keys() == wc.keys()
        assert np.allclose(list(gc.values()), list(wc.values()), rtol=1e-9, atol=NEAR)


def test_of_two_tubes_or_centroids_as_near_the_first_pulls(both):
    p = S.rest_pose(1.75)                                # its left and right halves mirror each other
    mid = np.array([[0.0, y, 0.2] for y in np.linspace(0.05, 1.7, 30)])
    c = np.repeat(mid, 2, axis=0)
    s = S.Suggestions(c, np.ones(len(c)), None, None, np.array([0.0, 1.0, 0.0]), p, p, 1 / 30, 1.75, 1.0,
                      S.TUBE_R * 1.75)
    (got, _), (want, _) = both(lambda: S.settle(p, s, {"centroids": 1.0, "coverage": 1.0, "bones": 400.0}, 1))
    assert not np.allclose(want, p) and close(got, want)


@pytest.mark.parametrize("pose", POSES.values(), ids=POSES)
@pytest.mark.parametrize("off", (0.0, 0.05, 0.4))
def test_a_pose_matches_as_well_and_is_weak_in_the_same_limbs(both, pose, off):
    p, s = suggestions(pose, off)
    (go, gp, gr), (wo, wp, wr) = both(lambda: S._confidence(p, s))
    assert close([go, gr, *gp], [wo, wr, *wp])
    got, want = both(lambda: S._weak_limbs(p, s, wp))
    assert got == want and (off < 0.4 or want)


def test_a_pose_out_of_the_picture_and_one_that_is_no_number(both):
    p, s = suggestions({})
    for q in (p + (9.0, 0.0, 0.0), p + (0.0, 0.0, 5.0), np.full_like(p, np.nan)):
        with np.errstate(invalid="ignore"):
            (got, _), (want, _) = both(lambda q=q: S.settle(q, s, S.WEIGHTS, 2))
        assert close(got, want)
        (go, gp, _), (wo, wp, _) = both(lambda q=q: S._confidence(q, s))
        assert close([go, *gp], [wo, *wp])
        weak, same = both(lambda q=q, wp=wp: S._weak_limbs(q, s, wp))
        assert weak == same


def test_no_centroids_settle_to_the_same_rest(both):
    p, s = suggestions({}, off=0.1)
    s = replace(s, centroids=np.zeros((0, 3)), counts=np.zeros(0))
    (got, gc), (want, wc) = both(lambda: S.settle(p, s, S.WEIGHTS, 4))
    assert close(got, want) and gc["centroids"] == wc["centroids"] == 0
    assert S.search_limbs(p, s) is p and S._confidence(p, s)[0] == 0


def test_a_person_is_found_followed_lost_and_found_the_same(both):
    frames = []
    for i in range(14):
        if 7 <= i < 10:
            frames.append((np.zeros((0, 3), np.float32), None, None))
            continue
        truth, view = figure({"raise_r": 12 * i, "bend_r": 40, "yaw": 0.1 * i})
        frames.append((*cloud(truth, view), view))

    def track():
        sk = S.Skeleton()
        return [sk.step(pts, i / 30, i, depth=d, view=v) for i, (pts, d, v) in enumerate(frames)]
    for got, want in zip(*both(track), strict=True):
        assert got.state == want.state and got.centroids == want.centroids
        assert np.allclose(got.joints, want.joints, rtol=0, atol=1e-6)      # float32, metres
        assert math.isclose(got.confidence, want.confidence, abs_tol=1e-8)


# ---------------------------------------------------------------- what crosses

def test_a_picture_of_another_type_is_fitted_in_python(both):
    p, s = suggestions({}, off=0.03)
    as_floats = replace(s, depth=s.depth.astype(np.float32))
    got, want = S.settle(p, as_floats, S.WEIGHTS, 3)[0], S.settle(p, s, S.WEIGHTS, 3)[0]
    assert not S._compiled(as_floats) and close(got, want)


def test_a_picture_that_is_a_view_of_another_is_read_as_itself(both):
    p, s = suggestions(POSES["reaching"], off=0.05)
    flipped = replace(s, depth=s.depth[:, ::-1])
    got, want = both(lambda: S.settle(p, flipped, {**S.WEIGHTS, "free space": 50.0}, 3)[0])
    assert close(got, want) and not close(got, S.settle(p, s, {**S.WEIGHTS, "free space": 50.0}, 3)[0])


def test_arrays_of_the_wrong_shape_never_cross():
    p, s = suggestions({})
    scene, rules = S._scene(s), S._rules()
    for bad in (lambda: S._scene(replace(s, counts=s.counts[:-1])),
                lambda: S._scene(replace(s, centroids=s.centroids[:, :2])),
                lambda: S._scene(replace(s, sizes=s.sizes[:3])),
                lambda: N.settle(rules, scene, [1.0] * 9, 1, 1e-3, 0.1, p[:-1]),
                lambda: N.settle(rules, scene, [1.0] * 8, 1, 1e-3, 0.1, p),
                lambda: N.voxels(np.zeros((4, 2)), 0.1),
                lambda: N.foreground(rules, S._eye(VIEW), np.ones((4, 4)), 1.0, 1, 2, np.zeros((5, 3)),
                                     np.zeros(4, bool)),
                lambda: N.rules(jump=1.0)):
        with pytest.raises(ValueError):
            bad()
    with pytest.raises(IndexError):
        S.search_limbs(p, s, [4])


def test_a_fault_in_the_library_is_an_exception_here(capfd):
    p, s = suggestions({})
    broken = N.Rules.from_buffer_copy(S._rules())
    broken.tube_a[0] = 99
    with pytest.raises(RuntimeError, match="stderr"):
        N.settle(broken, S._scene(s), [1.0] * 9, 1, 1e-3, 0.1, p)
    assert "panicked" in capfd.readouterr().err
    nothing = S._scene(s)
    nothing.centroids = None
    with pytest.raises(RuntimeError, match="refused"):
        N.settle(S._rules(), nothing, [1.0] * 9, 1, 1e-3, 0.1, p)


def test_no_library_and_one_of_another_build_are_said_with_what_to_do(tmp_path, monkeypatch, capsys):
    lib, why = N._load(tmp_path / "none.so")
    assert lib is None and N.BUILD_HINT in why
    (tmp_path / "bad.so").write_bytes(b"not a library")
    assert N._load(tmp_path / "bad.so")[0] is None
    if N.built():
        monkeypatch.setattr(N, "ABI", N.ABI + 1)
        lib, why = N._load(N.PATH)
        assert lib is None and "ABI" in why and N.BUILD_HINT in why
    monkeypatch.setattr(N, "LIB", None)
    monkeypatch.setattr(N, "_said", False)
    N.say_why_not()
    N.say_why_not()
    assert capsys.readouterr().err.count("\n") == 1
