"""People from a 2D pose model lifted to 3D (`people.py`): the lift agrees
with the cloud's own model, the cut shows the model only what lies within
the depth's range, the joint filter drops what the depth cannot place, identity holds across frames, and a person reads as a fitted body
does. Every person here is synthetic: pose-model joints made from 3D points
through the sensor's pinhole, and a depth picture painted under them."""

from __future__ import annotations

import sys
import time
from types import SimpleNamespace as NS

import numpy as np
import pytest

from hyperspace import graph, kinect, people, skeleton
from hyperspace.bodyspec import JOINTS, J

W, H, F = 512, 424, 366.8
LOOK = skeleton.View(F, W, H, 2.0, True, 2)
NEAR, FAR = 0.5, 4.5

# a person standing, as the sensor sees them (x right, y up, metres), each pose joint
STAND = {
    "nose": (0.0, 0.62, 0.0), "l_eye": (0.03, 0.66, 0.0), "r_eye": (-0.03, 0.66, 0.0),
    "l_ear": (0.07, 0.64, 0.05), "r_ear": (-0.07, 0.64, 0.05), "neck": (0.0, 0.45, 0.0),
    "l_shoulder": (0.18, 0.42, 0.0), "r_shoulder": (-0.18, 0.42, 0.0),
    "l_elbow": (0.24, 0.15, 0.0), "r_elbow": (-0.24, 0.15, 0.0),
    "l_wrist": (0.26, -0.1, 0.0), "r_wrist": (-0.26, -0.1, 0.0),
    "root": (0.0, -0.05, 0.0), "l_hip": (0.1, -0.05, 0.0), "r_hip": (-0.1, -0.05, 0.0),
    "l_knee": (0.1, -0.5, 0.0), "r_knee": (-0.1, -0.5, 0.0),
    "l_ankle": (0.1, -0.9, 0.0), "r_ankle": (-0.1, -0.9, 0.0),
}


def sensor_joints(x: float = 0.0, z: float = 2.5) -> np.ndarray:
    """The standing person's pose joints (19, 3) in the sensor's frame, at
    `x` across and `z` away."""
    return np.array([STAND[n] for n in people.POSE_JOINTS]) + (x, 0.0, z)


def pixels_of(p: np.ndarray) -> np.ndarray:
    """Sensor-frame points as (column, row) in the depth picture."""
    return np.stack([p[:, 0] * F / p[:, 2] + W / 2, H / 2 - p[:, 1] * F / p[:, 2]], -1)


def pose_of(p: np.ndarray, conf: float = 0.8) -> people.Pose:
    """What a pose model says of sensor-frame joints: normalised, y up from the bottom."""
    uv = pixels_of(p)
    xy = np.stack([(uv[:, 0] + 0.5) / W, 1.0 - (uv[:, 1] + 0.5) / H], -1)
    return people.Pose(xy, np.full(people.NP, conf))


def paint(depth: np.ndarray, p: np.ndarray, r: int = 6) -> np.ndarray:
    """Each joint's depth painted in a square round its pixel."""
    for (u, v), z in zip(np.rint(pixels_of(p)).astype(int), p[:, 2], strict=True):
        depth[max(v - r, 0):v + r + 1, max(u - r, 0):u + r + 1] = round(z * 1000)
    return depth


def scene(*xz: tuple[float, float]):
    """People standing at each (x, z): their poses and the depth under them."""
    d = np.zeros((H, W), np.uint16)
    poses = []
    for x, z in xz:
        p = sensor_joints(x, z)
        paint(d, p)
        poses.append(pose_of(p))
    return poses, d


def cloud_of(p: np.ndarray, look=LOOK) -> np.ndarray:
    """Sensor-frame points as the cloud places them."""
    q = p.copy()
    if look.mirror:
        q[:, 0] = -q[:, 0]
    q[:, 2] = look.centre - q[:, 2]
    return q


# ---------------------------------------------------------------- the cut

def room(person_mm: int = 2000, wall_mm: int = 6000) -> tuple[np.ndarray, np.ndarray]:
    """An infrared picture and its depth: a person (a block, grey 200) in front
    of a far wall (grey 90)."""
    d = np.full((H, W), wall_mm, np.uint16)
    d[100:380, 200:300] = person_mm
    ir = np.full((H, W), 90, np.uint8)
    ir[100:380, 200:300] = 200
    return ir, d


def test_the_cut_keeps_the_person_and_drops_the_wall_behind_them():
    ir, d = room()
    out = people.cut_picture(ir, d, NEAR, 3.0, kernel=5, fill=0)
    assert (out[110:370, 210:290] == 200).all()
    assert (out[:90] == 0).all() and (out[:, :190] == 0).all()
    assert out.dtype == np.uint8 and out.shape == ir.shape


def test_a_pixel_in_range_beside_one_out_of_range_is_cut_by_the_kernel():
    ir, d = room()
    out = people.cut_picture(ir, d, NEAR, 3.0, kernel=5, fill=0)
    # the person's edge: the two columns inside it lie within the kernel's reach of the wall
    assert (out[200:300, 200:202] == 0).all() and (out[200:300, 202] == 200).all()
    assert (out[100:102, 250] == 0).all() and out[102, 250] == 200
    whole = people.cut_picture(ir, d, NEAR, 3.0, kernel=1, fill=0)
    assert (whole[100:380, 200:300] == 200).all()


def test_no_reading_is_outside_and_the_near_cuts_as_the_far_does():
    ir, d = room()
    d[200:203, 250] = 0                    # a hole in the person
    d[300, 220] = 300                      # nearer than the near
    out = people.cut_picture(ir, d, NEAR, 3.0, kernel=3, fill=0)
    assert (out[199:204, 249:252] == 0).all()
    assert (out[299:302, 219:222] == 0).all()
    assert out[250, 260] == 200


def test_the_fill_is_what_the_cut_leaves_and_the_picture_is_never_written():
    ir, d = room()
    before = ir.copy()
    grey = people.cut_fill(ir, "grey")
    assert grey == pytest.approx(float(ir.mean())) and people.cut_fill(ir, "black") == 0.0
    assert people.cut_fill(ir, "dark") == pytest.approx(grey / 2)
    out = people.cut_picture(ir, d, NEAR, 3.0, kernel=5, fill=grey)
    assert out[0, 0] == int(grey) and out[250, 250] == 200
    assert np.array_equal(ir, before) and out is not ir
    rgb = np.repeat(ir[..., None], 3, -1)
    cut = people.cut_picture(rgb, d, NEAR, 3.0, kernel=5, fill=0)
    assert cut.shape == rgb.shape and (cut[0, 0] == 0).all() and (cut[250, 250] == 200).all()


def test_the_cuts_limits_take_in_their_own_millimetre_and_no_other():
    d = np.array([[0, 1, 499, 500, 2000, 2001, 65535]], np.uint16)
    kept = lambda near, far: d[people.in_range(d, near, far, 1)].tolist()
    assert kept(0.5, 2.0) == [500, 2000]
    assert kept(0.4995, 2.0005) == [500, 2000]
    assert kept(0.0, 1e9) == [1, 499, 500, 2000, 2001, 65535]
    assert kept(3.0, 1.0) == [] and kept(70.0, 80.0) == []


def test_a_cut_of_a_whole_picture_costs_a_few_plain_ones_and_under_a_millisecond_on_a_mac():
    ir, d = room()
    lo, hi = NEAR * 1000.0, 3000.0

    def cost(work) -> float:
        t0 = time.perf_counter()
        work()
        return time.perf_counter() - t0

    # the best of several, in turn: a loaded machine slows some, and a slow one both alike
    cut, plain = (min(x) for x in zip(*(
        (cost(lambda: people.cut_picture(ir, d, NEAR, 3.0, kernel=7, fill=people.cut_fill(ir, "grey"))),
         cost(lambda: np.where((d > lo) & (d < hi), ir, np.uint8(90)))) for _ in range(20)), strict=True))
    assert cut < 6.0 * plain
    if sys.platform == "darwin":
        assert cut < 1e-3


# ---------------------------------------------------------------- the lift

@pytest.mark.parametrize("mirror", [True, False])
def test_a_joint_lands_where_the_cloud_puts_the_pixel_under_it(mirror):
    """The lift places a joint as `kinect.deproject` places the depth pixel
    the joint sits on, mirrored or not."""
    d = np.zeros((H, W), np.uint16)
    d[100:107, 300:307] = 2400
    look = skeleton.View(F, W, H, 2.0, mirror, 1)
    o = kinect.Options(mirror=mirror, centre=2.0, step=1, near=NEAR, far=FAR)
    pts, _ = kinect.deproject(d, F, o)
    want = pts[(103 - 100) * 7 + (303 - 300)]
    xy = np.full((people.NP, 2), ((303 + 0.5) / W, 1.0 - (103 + 0.5) / H))
    got = people.lift([people.Pose(xy, np.ones(people.NP))], d, look, NEAR, FAR,
                      people.Settings(min_joints=1))
    assert len(got) == 1 and got[0].ok.all()
    assert np.allclose(got[0].points[0], want, atol=1e-4)


def test_the_models_y_runs_up_from_the_bottom():
    poses, d = scene((0.0, 2.5))
    f = people.lift(poses, d, LOOK, NEAR, FAR)[0]
    assert f.points[people.P["nose"], 1] > f.points[people.P["l_ankle"], 1]
    assert np.allclose(f.points[f.ok], cloud_of(sensor_joints(0.0, 2.5))[f.ok], atol=0.02)


def test_a_joints_depth_is_the_median_of_its_window_with_no_reading_skipped():
    d = np.zeros((H, W), np.uint16)
    win = d[97:104, 197:204]
    win[:] = 2000
    win[0, :] = 0                       # a row with no reading
    win[1, 0] = 3900                    # one far outlier
    got = people.window_depths(d, np.array([200]), np.array([100]), 7)
    assert got[0] == pytest.approx(2000.0)
    assert np.isnan(people.window_depths(d, np.array([20]), np.array([20]), 7)[0])


def test_a_window_past_the_pictures_edge_is_cut_by_it():
    d = np.zeros((H, W), np.uint16)
    d[0:2, 0:2] = 1500
    assert people.window_depths(d, np.array([0]), np.array([0]), 7)[0] == pytest.approx(1500.0)


def test_a_joint_is_dropped_when_unsure_unread_out_of_range_or_off_the_body():
    p = sensor_joints(0.0, 2.5)
    d = paint(np.zeros((H, W), np.uint16), p)
    pose = pose_of(p)
    conf = pose.confidence.copy()
    conf[people.P["nose"]] = 0.2                                   # unsure
    u, v = np.rint(pixels_of(p)[people.P["l_ankle"]]).astype(int)
    d[v - 6:v + 7, u - 6:u + 7] = 0                                # no reading under it
    u, v = np.rint(pixels_of(p)[people.P["r_wrist"]]).astype(int)
    d[v - 6:v + 7, u - 6:u + 7] = 4200                             # the wall behind it
    f = people.lift([people.Pose(pose.points, conf)], d, LOOK, NEAR, FAR)[0]
    dropped = {n for n, ok in zip(people.POSE_JOINTS, f.ok, strict=True) if not ok}
    assert dropped == {"nose", "l_ankle", "r_wrist"}
    assert np.isnan(f.points[~f.ok]).all() and (f.confidence[~f.ok] == 0).all()
    far = people.lift([pose], d, LOOK, NEAR, 2.0)                  # everyone past `far`
    assert far == []


def test_a_person_needs_enough_joints():
    p = sensor_joints(0.0, 2.5)
    d = paint(np.zeros((H, W), np.uint16), p)
    conf = np.zeros(people.NP)
    conf[:5] = 0.9
    assert people.lift([people.Pose(pose_of(p).points, conf)], d, LOOK, NEAR, FAR) == []
    conf[:6] = 0.9
    assert len(people.lift([people.Pose(pose_of(p).points, conf)], d, LOOK, NEAR, FAR)) == 1


def test_a_joint_off_the_picture_or_never_found_is_dropped_without_error():
    poses, d = scene((0.0, 2.5))
    xy = poses[0].points.copy()
    xy[people.P["l_wrist"]] = (1.3, 0.5)
    xy[people.P["r_wrist"]] = np.nan
    f = people.lift([people.Pose(xy, poses[0].confidence)], d, LOOK, NEAR, FAR)[0]
    assert not f.ok[people.P["l_wrist"]] and not f.ok[people.P["r_wrist"]]


def test_the_body_joints_come_from_the_models_with_the_head_falling_back_to_an_ear():
    poses, d = scene((0.0, 2.5))
    conf = poses[0].confidence.copy()
    conf[people.P["nose"]] = 0.0
    f = people.lift([people.Pose(poses[0].points, conf)], d, LOOK, NEAR, FAR)[0]
    pos, jc = people.body_joints(f)
    assert pos.shape == (len(JOINTS), 3)
    assert np.allclose(pos[J["head"]], f.points[people.P["l_ear"]])
    assert np.allclose(pos[J["pelvis"]], f.points[people.P["root"]])
    assert np.allclose(pos[J["r_knee"]], f.points[people.P["r_knee"]])
    assert (jc > 0).all()


# ---------------------------------------------------------------- identity and the filter

def test_each_person_keeps_their_number_when_the_model_changes_its_order():
    tracks = people.Tracks()
    poses, d = scene((-1.0, 2.5), (1.0, 3.0))
    a = tracks.step(people.lift(poses, d, LOOK, NEAR, FAR), 0.0, 0)
    poses2, d2 = scene((1.05, 3.0), (-0.95, 2.5))                     # swapped, and moved a little
    b = tracks.step(people.lift(poses2, d2, LOOK, NEAR, FAR), 1 / 30, 1)
    assert [p.id for p in a] == [1, 2] == [p.id for p in b]
    left = {p.id: float(p.joint("pelvis")[0]) for p in b}
    assert left[a[0].id] == pytest.approx(float(a[0].joint("pelvis")[0]), abs=0.1)
    assert all(p.state == "tracking" and p.seen == 2 for p in b)


def test_one_who_jumps_past_the_gate_is_someone_new_and_the_old_one_coasts_then_goes():
    s = people.Settings(coast_s=0.5)
    tracks = people.Tracks(s)
    poses, d = scene((0.0, 2.5))
    tracks.step(people.lift(poses, d, LOOK, NEAR, FAR), 0.0, 0)
    poses, d = scene((1.5, 2.5))
    now = tracks.step(people.lift(poses, d, LOOK, NEAR, FAR), 0.1, 1)
    assert [(p.id, p.state) for p in now] == [(1, "coasting"), (2, "tracking")]
    old = now[0]
    assert 0.0 < old.confidence < 0.8 and not old.joint_confidence.any()
    assert np.isnan(old.pixels).all() and np.isfinite(old.joint("neck")).all()
    later = tracks.step(people.lift(poses, d, LOOK, NEAR, FAR), 0.7, 2)
    assert [p.id for p in later] == [2]


def test_at_most_the_most_kept_and_the_surest_first():
    tracks = people.Tracks(people.Settings(max_people=2))
    poses, d = scene((-1.5, 3.0), (0.0, 3.0), (1.5, 3.0))
    poses[1] = people.Pose(poses[1].points, np.full(people.NP, 0.4))   # the least sure
    got = tracks.step(people.lift(poses, d, LOOK, NEAR, FAR), 0.0, 0)
    xs = sorted(float(p.joint("pelvis")[0]) for p in got)
    assert len(got) == 2 and xs == pytest.approx([-1.5, 1.5], abs=0.05)   # (mirrored: x flips)


def test_forget_starts_the_numbers_again():
    tracks = people.Tracks()
    poses, d = scene((0.0, 2.5))
    tracks.step(people.lift(poses, d, LOOK, NEAR, FAR), 0.0, 0)
    tracks.reset()
    assert tracks.step(people.lift(poses, d, LOOK, NEAR, FAR), 0.1, 1)[0].id == 1


def test_a_still_person_is_steadier_than_the_raw_joints_and_a_moving_one_is_followed():
    rng = np.random.default_rng(1)
    tracks = people.Tracks()
    raw, out = [], []
    for k in range(60):
        p = sensor_joints(0.0, 2.5)
        p[:, :2] += rng.normal(0.0, 0.01, (people.NP, 2))
        d = paint(np.zeros((H, W), np.uint16), p)
        f = people.lift([pose_of(p)], d, LOOK, NEAR, FAR)
        raw.append(f[0].points[people.P["l_wrist"]])
        out.append(tracks.step(f, k / 30, k)[0].joint("l_wrist"))
    assert np.std(np.array(out)[20:, 0]) < 0.6 * np.std(np.array(raw)[20:, 0])
    for k in range(60, 75):                                          # a step of 30 cm to the side
        poses, d = scene((0.3, 2.5))
        moved = tracks.step(people.lift(poses, d, LOOK, NEAR, FAR), k / 30, k)
    assert moved[0].id == 1
    assert float(moved[0].joint("pelvis")[0]) == pytest.approx(-0.3, abs=0.02)


def test_a_joint_the_model_missed_holds_where_it_was_with_no_confidence():
    tracks = people.Tracks()
    poses, d = scene((0.0, 2.5))
    first = tracks.step(people.lift(poses, d, LOOK, NEAR, FAR), 0.0, 0)[0]
    conf = poses[0].confidence.copy()
    conf[people.P["l_wrist"]] = 0.0
    now = tracks.step(people.lift([people.Pose(poses[0].points, conf)], d, LOOK, NEAR, FAR),
                      1 / 30, 1)[0]
    assert np.allclose(now.joint("l_wrist"), first.joint("l_wrist"))
    assert now.joint_confidence[J["l_wrist"]] == 0.0 and now.joint_confidence[J["r_wrist"]] > 0
    assert not now.joints.flags.writeable


def test_the_first_person_is_the_one_in_view_found_in_the_most_frames():
    a = NS(id=1, state="coasting", seen=900)
    b = NS(id=2, state="tracking", seen=40)
    c = NS(id=3, state="tracking", seen=40)
    flicker = NS(id=4, state="tracking", seen=2)       # found now and then: a chair
    stood = NS(id=9, state="tracking", seen=300)        # a person standing there, numbered later
    assert people.first([c, a, b]) is b                 # in view first, then the lower id on a tie
    assert people.first([flicker, stood, b]) is stood
    assert people.first([a]) is a
    assert people.first(()) is None


def test_a_person_is_read_as_a_fitted_body_is_by_the_body_mask():
    """A body mask's polygon is made from a person as from a fitted body."""
    poses, d = scene((0.0, 2.5))
    p = people.Tracks().step(people.lift(poses, d, LOOK, NEAR, FAR), 0.0, 0)[0]
    vp = np.eye(4)
    pts, strength, why = graph.body_polygon(p, 0, vp, np.eye(3), (0.0, 0.0, 1.0, 1.0), (100, 100))
    assert why == "" and pts is not None and len(pts) >= 4
    assert strength == pytest.approx(p.confidence)
