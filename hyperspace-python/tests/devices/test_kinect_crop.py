"""Crop quads (`crops.py`): a reading whose ray passes through a quad and lies beyond it is
dropped, on points and on a depth picture alike; a Kinect's and a recording's entry carry
them, `place` changes them for the run, and the cloud, the published picture and the body
tracker's offer are all cut. No libfreenect and no hardware."""

from __future__ import annotations

import math

import numpy as np
import pytest

from devices._12 import F, O, Steered, depth_at, live, until
from hyperspace import crops, devices, kinect, surfaces
from hyperspace import skeleton as S

Q = crops.CropQuad
SQUARE = Q((0.0, 0.0, 2.0), 1.0, 1.0)          # a metre square, square on, 2 m out on the axis


def _sensor(pts: np.ndarray, o: kinect.Options) -> np.ndarray:
    """Cloud-frame points in the sensor's frame."""
    return S.View(F, 640, 480, o.centre, o.mirror, o.step).sensor(pts)


# ---------------------------------------------------------------- the rule

def test_a_point_behind_a_quad_is_dropped_and_one_in_front_or_beside_it_kept():
    pts = np.array([[0.0, 0.0, 3.0],         # behind it, on the axis
                    [0.0, 0.0, 1.5],         # in front of it
                    [0.4, 0.4, 4.0],         # its ray meets the plane at (0.2, 0.2): inside
                    [1.2, 0.0, 4.0],         # …at (0.6, 0): beside it
                    [0.0, -0.9, 3.0],        # …at (0, -0.6): below it
                    [0.0, 0.0, 2.0]])        # on it: kept
    assert crops.keep(pts, (SQUARE,)).tolist() == [False, True, False, True, True, True]
    assert crops.keep(pts, (Q(SQUARE.centre, 1.0, 1.0, on=False),)).all()      # off hides nothing
    beside = Q((1.0, 0.0, 2.0), 1.0, 1.0)
    assert crops.keep(pts, (SQUARE, beside)).tolist() == [False, True, False, False, True, True]


def test_a_turned_quad_hides_what_is_behind_its_own_rectangle():
    # yawed 60°: its right edge goes away from the sensor, so it spans x ±0.25 and z 2 ± 0.43
    q = Q((0.0, 0.0, 2.0), 1.0, 1.0, yaw=60.0)
    a, b, n = q.axes()
    assert np.allclose(n, [-math.sqrt(3) / 2, 0, 0.5])
    assert np.allclose(a, [0.5, 0, math.sqrt(3) / 2]) and np.allclose(b, [0, 1, 0])
    c = q.corners()
    assert np.allclose(c[0], [-0.25, 0.5, 2 - math.sqrt(3) / 4])    # top-left, nearer
    assert np.allclose(c[1], [0.25, 0.5, 2 + math.sqrt(3) / 4])     # top-right, farther
    near_half = np.array([[-0.2, 0.0, 2.0], [0.2, 0.0, 2.0]])
    # the left one is behind the near half of the quad; the right one is in front of the far half
    assert crops.keep(near_half, (q,)).tolist() == [False, True]
    # pitched back 90°: a floor-like strip seen edge-on hides nothing above or below its edge
    flat = Q((0.0, -1.0, 2.0), 1.0, 1.0, pitch=90.0)
    assert np.allclose(flat.axes()[1], [0, 0, 1])
    assert crops.keep(np.array([[0.0, -1.2, 2.6], [0.0, -0.5, 3.0]]), (flat,)).tolist() == [False, True]
    # rolled 90°: its width runs up
    tall = Q((0.0, 0.0, 2.0), 2.0, 0.2, roll=90.0)
    assert crops.keep(np.array([[0.0, 0.8, 3.0], [0.8, 0.0, 3.0]]), (tall,)).tolist() == [False, True]


@pytest.mark.parametrize("mirror", [True, False])
@pytest.mark.parametrize("shape", [(480, 640), (240, 320)])
def test_the_depth_picture_and_the_points_are_cut_alike(mirror, shape):
    """Cutting the picture and making the cloud of it is cutting the cloud by its points'
    own rays — for a picture the sensor's size, and for a half-size one standing for it."""
    rng = np.random.default_rng(3)
    full = (rng.uniform(800, 4400, (480, 640))).astype(np.uint16)
    full[rng.random((480, 640)) < 0.05] = 0
    quads = (Q((0.3, -0.2, 2.2), 1.4, 0.9, yaw=25.0, pitch=-10.0, roll=5.0),
             Q((-0.8, 0.4, 3.0), 0.8, 1.6, yaw=-40.0),
             Q((0.0, 0.0, 1.0), 0.4, 0.4, on=False))
    o = O(mirror=mirror, step=1, near=0.5, far=4.5)
    lim = crops.limits(quads, F, (480, 640))
    assert lim is not None and lim.dtype == np.uint16 and not lim.flags.writeable
    cut = crops.cut(full, lim)
    assert ((cut == 0) | (cut == full)).all() and (cut == 0).sum() > (full == 0).sum() + 10_000
    whole, _ = kinect.deproject(full, F, o)
    kept, _ = kinect.deproject(cut, F, o)
    assert np.array_equal(kept, whole[crops.keep(_sensor(whole, o), quads)])
    if shape != (480, 640):
        # a recorder's picture: every other pixel of the sensor's
        small = full[::2, ::2]
        small_lim = crops.limits(quads, F, shape)
        assert small_lim is not None
        assert np.array_equal(crops.cut(small, small_lim), cut[::2, ::2])


def test_no_quad_on_is_no_limit_and_leaves_the_picture_itself():
    d = depth_at((240, 320, 2000))
    assert crops.limits((), F, (480, 640)) is None
    assert crops.limits((Q(on=False),), F, (480, 640)) is None
    assert crops.cut(d, None) is d


def test_a_quad_seen_from_the_sensor_is_the_surfaces_quad_it_cuts():
    """The rectangle's image on the picture is a convex `surfaces.Quad` in its corner order,
    and a pixel is limited exactly when it is inside it."""
    q = Q((0.4, 0.1, 2.5), 1.2, 0.8, yaw=30.0, pitch=15.0, roll=10.0)
    im = crops.image(q, F)
    assert im is not None and surfaces.quad_refusal(im) == ""
    (tlx, tly), (trx, _), _, (_, bly) = im
    assert tlx < trx and tly < bly                 # top-left is up and to the left
    lim = crops.limits((q,), F, (480, 640))
    assert lim is not None
    rows, cols = np.mgrid[0:480:4, 0:640:4]
    inside = np.array([surfaces.inside(im, (c / 640, r / 480)) for r, c in zip(rows.ravel(), cols.ravel(),
                                                                              strict=True)])
    limited = lim[rows.ravel(), cols.ravel()] < crops.NONE_MM
    assert inside.sum() > 500 and (inside == limited).mean() > 0.995
    assert crops.image(Q((0.0, 0.0, 0.3), 1.0, 1.0, yaw=80.0), F) is None     # a corner behind the sensor


# ---------------------------------------------------------------- the entry

def test_the_entrys_crop_is_read_checked_and_written_back():
    rows = [{"centre": [0.5, -0.3, 2.5], "size": [3.0, 2.0], "turn": [8.5, 0, 0]},
            {"centre": [0, -1, 2.1], "size": [1, 0.5], "on": False}]
    quads = crops.read(rows)
    assert quads[0] == Q((0.5, -0.3, 2.5), 3.0, 2.0, 8.5, 0.0, 0.0)
    assert quads[1].on is False and quads[1].yaw == 0.0
    assert [crops.row_of(q) for q in quads] == [
        rows[0], {"centre": [0.0, -1.0, 2.1], "size": [1.0, 0.5], "on": False}]
    assert crops.read(None) == ()
    assert O.of({"crop": rows}).crop == quads and O.of({}).crop == ()


@pytest.mark.parametrize("crop,words", [
    ({"centre": [0, 0, 2]}, "crop is not a list"),
    ([{"centre": [0, 0], "size": [1, 1]}], "quad 1: centre"),
    ([{"centre": [0, 0, 99], "size": [1, 1]}], "quad 1: centre"),
    ([{"centre": [0, 0, 2], "size": [0, 1]}], "quad 1: size"),
    ([{"centre": [0, 0, 2], "size": [1, 1], "turn": [0, 0, 400]}], "quad 1: turn"),
    ([{"centre": [0, 0, 2], "size": [1, 1], "on": 1}], "quad 1: on"),
    ([{"centre": [0, 0, 2], "size": [1, 1], "colour": "red"}], "quad 1: a crop quad has no colour"),
    ([{"centre": [0, 0, 2], "size": [1, 1]}] * 9, "at most 8")])
def test_a_bad_crop_is_refused_by_name(crop, words):
    with pytest.raises(ValueError, match=words):
        O.of({"crop": crop})


# ---------------------------------------------------------------- a Kinect

class Offers:
    """A body tracker that always asks, and keeps each depth picture it is offered."""

    wanted = True

    def __init__(self):
        self.depth: list[np.ndarray] = []

    def offer(self, pts, t, n, *, depth=None, view=None, up=None):
        self.depth.append(depth)

    def close(self):
        pass


def test_a_kinects_crop_cuts_the_cloud_the_picture_and_the_trackers_offer():
    entry = {"role": "room", "kind": "kinect", "crop": [crops.row_of(SQUARE)]}
    before = dict(entry)
    d = kinect.KinectDevice("room", entry, sensor=lambda o: Steered())     # one reading, 2 m on the axis
    d.open()
    seen = Offers()
    d.tracker = seen                    # type: ignore[assignment]
    try:
        live(d)
        assert d.options.crop == (SQUARE,)
        assert until(lambda: d._fresh is not None and d._fresh[1].shape[0] == 1)   # on the quad: kept
        nearer = Q((0.0, 0.0, 1.5), 1.0, 1.0)
        assert d.place(crop=(nearer,)) == ""
        assert until(lambda: d._fresh[1].shape[0] == 0)                           # behind it: cut
        assert until(lambda: bool(seen.depth) and seen.depth[-1][240, 320] == 0)  # …for the tracker too
        assert d.place(crop=(crops.CropQuad((0.0, 0.0, 1.5), on=False),)) == ""
        assert until(lambda: d._fresh[1].shape[0] == 1)
        assert "not a list of crop quads" in d.place(crop=[{"centre": [0, 0, 1]}])
        assert "size" in d.place(crop=(Q(width=0.0),))
        assert d.options.crop[0].on is False                                      # refused: as it was
        assert d.place(near=1.0) == "" and d.options.crop[0].on is False          # the rest keeps it
        assert entry == before                                                    # never written
    finally:
        d.close()


def test_the_limit_is_made_once_for_a_set_of_quads():
    """Cached: a frame costs one comparison a pixel, not the quads' geometry."""
    quads = (Q((0.3, -0.2, 2.2), 1.4, 0.9, yaw=25.0), Q((-0.8, 0.4, 3.0), 0.8, 1.6, yaw=-40.0))
    first = crops.limits(quads, F, (480, 640))
    assert crops.limits(quads, F, (480, 640)) is first


# ---------------------------------------------------------------- a recording

def _recording(tmp_path, view=True):
    v = S.View(mirror=True, centre=2.0)
    o = kinect.Options(mirror=True, centre=2.0, step=2, near=0.5, far=4.5)
    d = np.full((480, 640), 3000, np.uint16)
    pts, _ = kinect.deproject(d, v.focal, o)
    keys = {"focal": v.focal, "width": 640, "height": 480, "centre": 2.0, "mirror": 1, "step": 2}
    return devices.write_clouds(tmp_path / "wall.npz", [pts], 30, depth=[d[::2, ::2]] if view else None,
                                view=keys if view else None), len(pts)


def test_a_recordings_crop_cuts_its_points_and_its_picture(tmp_path):
    path, n = _recording(tmp_path)
    q = Q((0.0, 0.0, 2.0), 1.0, 1.0)
    dev = devices.CloudDevice("rec", {"kind": "cloud", "file": str(path), "crop": [crops.row_of(q)]})
    dev.open()
    dev.poll(0.0, 0.0)
    assert dev.cloud is not None and 0 < dev.cloud.n < n
    pts, _, depth = devices.cropped(dev.io, 0, (q,))
    assert depth is not None and depth[120, 160] == 0 and depth[0, 0] == 3000
    assert len(pts) == dev.cloud.n and crops.keep(_sensor(pts, O()), (q,)).all()
    plain = devices.CloudDevice("rec", {"kind": "cloud", "file": str(path)})
    plain.open()
    plain.poll(0.0, 0.0)
    assert plain.cloud is not None and plain.cloud.n == n


def test_a_crop_on_a_recording_without_its_view_is_refused(tmp_path):
    path, _ = _recording(tmp_path, view=False)
    dev = devices.CloudDevice("rec", {"kind": "cloud", "file": str(path),
                                      "crop": [crops.row_of(SQUARE)]})
    with pytest.raises(ValueError, match="crop needs a recording with its depth pictures and view"):
        dev.open()


# ---------------------------------------------------------------- the body fit

def _box(view: S.View, lo, hi) -> np.ndarray:
    """The depth, metres, at which each pixel's ray first meets the box `lo`–`hi` (the
    sensor's frame, axis-aligned), inf where it misses."""
    w, h = view.width, view.height
    rays = (np.broadcast_to(((np.arange(w) - w / 2) / view.focal)[None, :], (h, w)),
            np.broadcast_to(((h / 2 - np.arange(h)) / view.focal)[:, None], (h, w)),
            np.ones((h, w)))
    t0, t1 = np.zeros((h, w)), np.full((h, w), np.inf)
    for r, a, b in zip(rays, lo, hi, strict=True):
        with np.errstate(divide="ignore", invalid="ignore"):
            ta, tb = a / r, b / r
        t0 = np.maximum(t0, np.where(r == 0, np.where(a <= 0 <= b, -np.inf, np.inf), np.minimum(ta, tb)))
        t1 = np.minimum(t1, np.where(r == 0, np.where(a <= 0 <= b, np.inf, -np.inf), np.maximum(ta, tb)))
    return np.where(t0 <= t1, t0, np.inf)


def test_a_person_touching_furniture_is_found_with_a_quad_in_front_of_it():
    """A person standing against the arm of a couch is one surface with it: no body is
    found. A quad held just in front of the arm's face hides the arm, and the person is
    tracked where they stand."""
    v = S.View(mirror=True, centre=2.0)
    truth = S.figure(1.75, (-0.05, -1.0, -0.5), mirror=True)        # 2.5 m out, 5 cm to the sensor's right
    person = S.figure_depth(truth, v, floor=-1.0, wall=4.2).astype(np.float64) * 0.001
    person = np.where(person > 0, person, np.inf)
    arm = _box(v, (0.15, -1.0, 2.5), (1.4, -0.1, 3.3))              # hip high, against their side
    both = np.minimum(person, arm)
    depth = np.where(np.isfinite(both), np.round(both * 1000), 0).astype(np.uint16)
    o = kinect.Options(mirror=True, centre=2.0, step=2, near=0.5, far=3.5)

    def fit(picture):
        sk, b = S.Skeleton(), None
        for i in range(8):
            b = sk.step(kinect.deproject(picture, v.focal, o)[0], i / 30, i, depth=picture, view=v)
        return b

    lost = fit(depth)
    assert lost is None or (lost.state != "tracking" and lost.confidence < 0.2)
    screen = Q((0.775, -0.4, 2.47), 1.25, 1.6)                      # the arm's face, 3 cm nearer
    found = fit(crops.cut(depth, crops.limits((screen,), v.focal, depth.shape)))
    assert found is not None and found.state == "tracking"
    err = np.linalg.norm(np.asarray(found.joints, np.float64) - truth, axis=1)
    assert err.mean() < 0.02
