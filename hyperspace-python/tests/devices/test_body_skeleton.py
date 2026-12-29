"""One person's skeleton fitted to a Kinect-like cloud (`skeleton.py`).

Every cloud here is a synthetic person: a posed tube figure
(`skeleton.figure`) drawn into a depth picture as the sensor would see it
(`skeleton.figure_depth`) and deprojected by the Kinect's own `deproject`,
so the true joints are known exactly. The figure stands 2.5 m from the
sensor on a floor a metre below it, with a wall behind outside `far`.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from hyperspace import kinect
from hyperspace import skeleton as S

AT = (0.05, -1.0, -0.5)
FLOOR = -1.0


def _view(mirror: bool = True) -> S.View:
    return S.View(mirror=mirror, centre=2.0)


def _cloud(truth, mirror: bool = True, floor=FLOOR, wall=4.2):
    """The depth picture and the cloud a sensor would make of `truth`."""
    v = _view(mirror)
    d = S.figure_depth(truth, v, floor=floor, wall=wall)
    o = kinect.Options(mirror=mirror, centre=2.0, step=2, near=0.5, far=3.5)
    pts, _ = kinect.deproject(d, v.focal, o)
    return pts, d, v


def _track(poses, mirror: bool = True, **kw):
    sk = S.Skeleton()
    out = []
    for i, truth in enumerate(poses):
        if truth is None:
            out.append(sk.step(np.zeros((0, 3), np.float32), i / 30, i))
            continue
        pts, d, v = _cloud(truth, mirror, **kw)
        out.append(sk.step(pts, i / 30, i, depth=d, view=v))
    return sk, out


def _err(body, truth) -> np.ndarray:
    return np.linalg.norm(np.asarray(body.joints, np.float64) - truth, axis=1)


# ---------------------------------------------------------------- the synthetic person

def test_a_synthetic_person_is_seen_on_its_tubes_surfaces():
    """Every point the sensor would see of the figure lies on one of its
    tubes' surfaces (or the floor), within the depth's millimetre and the
    spheres the tubes are drawn as."""
    truth = S.figure(1.75, AT, mirror=True, raise_l=80)
    pts, _, _ = _cloud(truth, floor=None, wall=None)
    assert len(pts) > 3000
    rad = S.TUBE_R * 1.75
    a, b = truth[S.TUBE_A], truth[S.TUBE_B]
    t = np.clip(((pts[:, None] - a[None]) * (b - a)[None]).sum(2)
                / ((b - a) ** 2).sum(1)[None], 0, 1)
    near = a[None] + t[..., None] * (b - a)[None]
    gap = np.abs(np.linalg.norm(pts[:, None] - near, axis=2) - rad[None]).min(axis=1)
    assert np.percentile(gap, 99) < 0.006


def test_a_figure_is_posed_as_asked():
    """`figure` is the rest pose turned joint by joint: an arm raised 90°
    to the side is level with its shoulder, a step swings a knee forward,
    and the person's left is at +x unmirrored, −x mirrored."""
    rest = S.figure(1.8)
    assert np.allclose(rest, S.rest_pose(1.8))
    assert rest[S.J["head"], 1] == pytest.approx(0.935 * 1.8)
    up = S.figure(1.8, raise_l=70)
    assert up[S.J["l_wrist"], 1] == pytest.approx(up[S.J["l_shoulder"], 1], abs=0.08)
    st = S.figure(1.8, step_r=40)
    assert st[S.J["r_knee"], 2] > 0.2 and st[S.J["l_knee"], 2] == pytest.approx(0.009, abs=0.01)
    assert S.figure(1.8)[S.J["l_wrist"], 0] > 0 > S.figure(1.8, mirror=True)[S.J["l_wrist"], 0]


# ---------------------------------------------------------------- isolate and reduce

def test_the_floor_is_dropped_and_the_largest_blob_kept():
    """The floor (a wide band at the bottom) goes; a second, smaller thing
    standing apart goes; what is left is the person, as voxel centroids
    whose counts add up to the person's points."""
    truth = S.figure(1.75, AT, mirror=True)
    pts, _, _ = _cloud(truth)
    box = np.random.default_rng(1).uniform((1.0, -0.9, -0.8), (1.25, -0.4, -0.6), (400, 3))
    red = S.reduce(np.vstack([pts, box]))
    assert red.floor == pytest.approx(FLOOR, abs=0.03)
    assert 200 < len(red.centroids) < 1000
    assert red.counts.sum() == len(red.points)
    assert red.points[:, 0].max() < 0.8                       # the box is gone
    lo, hi = red.extent
    assert hi == pytest.approx(truth[S.J["head"], 1] + S.TUBE_R[1] * 1.75, abs=0.03)
    assert lo > FLOOR + S.FLOOR_CLEAR - 0.01


def test_feet_are_not_a_floor():
    """With no floor in view, the lowest band is the feet: a few cells, not
    ground, so nothing is dropped as floor."""
    pts, _, _ = _cloud(S.figure(1.75, AT, mirror=True), floor=None)
    assert S.floor_height(pts.astype(np.float64), np.array([0.0, 1.0, 0.0])) is None
    assert S.reduce(pts).floor is None


def test_a_seat_with_legs_under_it_is_not_a_floor():
    """A wide flat band with much of the cloud below it — a seat over the
    person's legs — is not taken for the floor."""
    pts, _, _ = _cloud(S.figure(1.75, AT, mirror=True), floor=None)
    seat = np.random.default_rng(2).uniform((-1.0, -0.55, -1.2), (1.0, -0.53, -0.7), (3000, 3))
    both = np.vstack([pts, seat]).astype(np.float64)
    assert S.floor_height(both, np.array([0.0, 1.0, 0.0])) is None


def test_with_the_picture_the_person_is_kept_not_the_wall_behind():
    """A wall inside `far` is most of the cloud; with the depth picture the
    person, standing in front of it, is what is kept."""
    truth = S.figure(1.75, AT, mirror=True, raise_l=70)
    pts, d, v = _cloud(truth, wall=3.2)
    assert S.reduce(pts).points[:, 2].min() < -1.1          # without the picture: the wall
    red = S.reduce(pts, depth=d, view=v)
    assert 200 < len(red.centroids) < 1000
    assert red.points[:, 2].min() > -0.75                     # nothing of the wall (z −1.2)
    hand = truth[S.J["l_wrist"]]
    assert np.linalg.norm(red.points - hand, axis=1).min() < 0.06


def test_arms_reached_towards_the_sensor_stay_with_the_person():
    """Forearms held out in front of the chest are parts of their own on
    the depth picture (a jump to the chest behind them); they are in front
    of the kept part and touch it, so they join it."""
    truth = S.figure(1.75, AT, mirror=True, reach_l=90, reach_r=90)
    pts, d, v = _cloud(truth, wall=3.2)
    red = S.reduce(pts, depth=d, view=v)
    for w in ("l_wrist", "r_wrist"):
        assert np.linalg.norm(red.points - truth[S.J[w]], axis=1).min() < 0.06
    assert red.points[:, 2].min() > -0.75


def test_an_empty_room_is_no_person():
    """A room with nobody in it — a wall inside `far` and a box standing on
    the floor in front of it, both spanning or touching the room — keeps
    no point, and the skeleton finds no body."""
    v = _view()
    depth = np.full((v.height, v.width), 3200, np.uint16)
    depth[300:, :] = 2600                     # a low couch across the whole picture
    o = kinect.Options(mirror=True, centre=2.0, step=2, near=0.5, far=3.5)
    pts, _ = kinect.deproject(depth, v.focal, o)
    red = S.reduce(pts, depth=depth, view=v)
    assert len(red.centroids) == 0
    assert S.Skeleton().step(pts, 0.0, 0, depth=depth, view=v) is None
    wall = np.full((v.height, v.width), 3200, np.uint16)
    pts, _ = kinect.deproject(wall, v.focal, o)
    assert len(S.reduce(pts, depth=wall, view=v).centroids) == 0


def test_a_blob_bigger_than_a_person_is_cut_to_the_body_or_is_none():
    """When the kept blob runs into the room (a hand on a wide slab beside
    the person), a tracked body keeps to the points near where it was; a
    fresh tracker seeds nothing on it."""
    truth = S.figure(1.75, AT, mirror=True, raise_l=30)
    pts, _, _ = _cloud(truth, floor=None, wall=None)
    hand = truth[S.J["l_wrist"]]
    g = np.mgrid[0:1.8:0.01, -1.0:0.8:0.01].reshape(2, -1).T
    slab = np.c_[hand[0] - 0.02 - g[:, 0], g[:, 1], np.full(len(g), hand[2])]      # touches the hand
    both = np.vstack([pts, slab]).astype(np.float32)
    assert len(S.reduce(both).centroids) > S.CENTROIDS_MAX
    sk = S.Skeleton()
    for i in range(4):
        sk.step(pts, i / 30, i)
    b = sk.step(both, 4 / 30, 4)
    assert b.state == "tracking" and b.centroids < S.CENTROIDS_MAX
    assert _err(b, truth).mean() < 0.06
    assert S.Skeleton().step(both, 0.0, 0) is None


def test_a_person_whose_head_leaves_the_picture_keeps_a_persons_height():
    """Standing close with the sensor tilted down, the head runs off the
    picture's top: the blob's top is not the head's, so the seed is sized at
    the default height on the soles, not shrunk to what is seen."""
    v = _view()
    truth = S.figure(1.75, (0.05, -0.55, 0.3), mirror=True)       # 1.7 m away, feet in view
    d = S.figure_depth(truth, v, floor=None, wall=None)
    o = kinect.Options(mirror=True, centre=2.0, step=2, near=0.5, far=3.5)
    pts, _ = kinect.deproject(d, v.focal, o)
    red = S.reduce(pts, depth=d, view=v)
    assert red.cut_top and not red.cut
    sk = S.Skeleton()
    sk.step(pts, 0.0, 0, depth=d, view=v)
    assert sk.height == pytest.approx(1.75, abs=0.12)


def test_a_person_whose_legs_leave_the_picture_is_hung_from_the_head():
    """Standing close, the legs run off the picture's bottom: the blob's
    height is not the person's. The seed takes the default height from the
    head down; the legs below the picture are unseen, not in empty air, so
    they are not pulled up into view."""
    truth = S.figure(1.75, (0.05, -1.0, 0.4), mirror=True)
    pts, d, v = _cloud(truth, floor=None)
    red = S.reduce(pts, depth=d, view=v)
    assert red.cut
    sk = S.Skeleton()
    for i in range(6):
        b = sk.step(pts, i / 30, i, depth=d, view=v)
    assert b.state == "tracking" and b.confidence > 0.6
    assert sk.height == pytest.approx(1.75, abs=0.12)
    top = ("head", "neck", "l_shoulder", "r_shoulder", "l_elbow", "r_elbow")
    assert max(_err(b, truth)[S.J[n]] for n in top) < 0.08
    assert b.joint("l_ankle")[1] < -0.7 and b.joint("r_ankle")[1] < -0.7


def test_up_from_the_accelerometer():
    """Gravity's reading gives up in the cloud's frame, signed towards +y,
    its x flipped with the mirror; a reading far from vertical or missing is
    no up at all."""
    assert S.up_from_accel(None, True) is None
    assert S.up_from_accel((0.0, 0.0, 0.0), True) is None
    assert np.allclose(S.up_from_accel((0.0, -9.8, 0.0), False), (0, 1, 0))
    tilt = (math.sin(0.3) * 9.8, math.cos(0.3) * 9.8, 0.0)
    assert S.up_from_accel(tilt, False)[0] < 0 < S.up_from_accel(tilt, True)[0]
    assert S.up_from_accel((9.8, 0.0, 0.0), False) is None


@pytest.mark.parametrize("accel, floor", [
    # a model 1414 tilted down 15°, 20° and 25°, its base rolled about 1.6°:
    # the reading, and the floor's normal fitted to the unmirrored cloud
    ((0.257, 9.288, -2.294), (-0.028, 0.980, 0.198)),
    ((0.238, 8.995, -3.272), (-0.027, 0.949, 0.315)),
    ((0.251, 8.687, -4.017), (-0.033, 0.925, 0.379)),
])
def test_up_from_the_accelerometer_is_the_real_floors_normal(accel, floor):
    """On the real sensor, up from the accelerometer is the floor's normal
    in the cloud, within the few degrees the assumed focal length tilts a
    plane by, the base's roll on the same side; mirrored, its x turns over."""
    f = np.asarray(floor) / np.linalg.norm(floor)
    up = S.up_from_accel(accel, False)
    assert math.degrees(math.acos(min(1.0, float(up @ f)))) < 4.0
    assert np.sign(up[0]) == np.sign(f[0]) and np.sign(up[2]) == np.sign(f[2])
    assert np.allclose(S.up_from_accel(accel, True), up * (-1, 1, 1))


# ---------------------------------------------------------------- each term alone

def _suggestions(truth, pose=None, **kw):
    pts, d, v = _cloud(truth, **kw)
    red = S.reduce(pts)
    sk = S.Skeleton()
    sk.height, sk.mirror = 1.75, True
    p = truth if pose is None else pose
    return sk._suggest(red, d, v, p, p, 1 / 30)


def _off_pose():
    """A pose a little away from the truth, where every term is active."""
    truth = S.figure(1.75, AT, mirror=True, raise_l=70, bend_r=40)
    pose = truth + np.random.default_rng(3).normal(0, 0.03, truth.shape)
    pose[S.J["l_knee"], 2] -= 0.08                       # a knee bent the wrong way
    pose[S.J["r_wrist"]] = pose[S.J["pelvis"]] + (0.0, 0.25, 0.12)     # into the torso
    s = _suggestions(truth, pose)
    s.previous = pose - 0.6 * (pose - truth)             # a fast move, for the speed limit
    s.dt = 0.002
    s.predicted = truth
    return pose, s


@pytest.mark.parametrize("term", S.TERMS, ids=lambda t: t.name)
def test_one_step_of_any_term_alone_lowers_its_cost(term):
    """Each term's Jacobian points downhill: one settle step on that term
    alone lowers its cost."""
    pose, s = _off_pose()
    r, _ = term.residuals(pose, s)
    assert len(r) and float(r @ r) > 0, f"{term.name} is idle here"
    _, costs = S.settle(pose, s, {term.name: 1.0}, 1, terms=(term,), max_step=0.02)
    assert costs[term.name] < 0.5 * float(r @ r)


@pytest.mark.parametrize("term", S.TERMS, ids=lambda t: t.name)
def test_every_terms_jacobian_is_its_residuals_slope(term, monkeypatch):
    """With its robust weights taken out (a loss with no cap), each term's
    Jacobian is a finite difference of its residuals in every joint it moves
    — the joints it measures from (the torso's axes for the limits and the
    rest pose) are held still, as a settle step holds them."""
    if hasattr(term, "sigma"):
        monkeypatch.setattr(term, "sigma", 1e9)
    pose, s = _off_pose()
    r, jac = term.residuals(pose, s)
    held = {"limits": (), "rest": ("pelvis", "neck", "l_shoulder", "r_shoulder", "l_hip", "r_hip")}
    held["limits"] = held["rest"]
    still = [S.J[n] for n in held.get(term.name, ())]
    eps = 1e-6
    for k in range(3 * S.NJ):
        if k // 3 in still:
            continue
        d = np.zeros((S.NJ, 3))
        d.flat[k] = eps
        rp, _ = term.residuals(pose + d, s)
        rm, _ = term.residuals(pose - d, s)
        assert len(rp) == len(r) == len(rm)
        assert np.allclose(jac[:, k], (rp - rm) / (2 * eps), atol=1e-4), (term.name, k)


def test_free_space_alone_pushes_an_arm_out_of_the_empty_air_in_front_of_the_torso():
    """An arm placed in front of the torso where the picture shows only the
    torso is in empty space: with free space and the bones alone, the
    settle moves it back, away from the sensor."""
    truth = S.figure(1.75, AT, mirror=True)
    pose = truth.copy()
    for j in ("r_elbow", "r_wrist"):
        pose[S.J[j]] = truth[S.J["pelvis"]] + (0.0, 0.15 if j == "r_elbow" else 0.0, 0.16)
    s = _suggestions(truth, pose)
    w = {"free space": 1.0, "bones": 50.0}
    r0, _ = S.FreeSpace().residuals(pose, s)
    p, _ = S.settle(pose, s, w, 10)
    r1, _ = S.FreeSpace().residuals(p, s)
    assert (r0 > 0).sum() > 4 and float(r1 @ r1) < 0.2 * float(r0 @ r0)
    assert p[S.J["r_wrist"], 2] < pose[S.J["r_wrist"], 2] - 0.05


def test_the_prediction_alone_is_where_the_settle_stays():
    """With only the prediction on, the settle lands on the predicted pose
    whatever the data say; with it off it has no say."""
    truth = S.figure(1.75, AT, mirror=True)
    pred = truth + (0.1, 0.0, 0.0)
    s = _suggestions(truth, truth)
    s.predicted = pred
    p, costs = S.settle(truth, s, {"prediction": 1.0}, 3)
    assert np.allclose(p, pred, atol=1e-6) and set(costs) == {"prediction"}
    p, costs = S.settle(truth, s, {"prediction": 0.0, "centroids": 1.0, "bones": 400.0}, 3)
    assert "prediction" not in costs


def test_the_bones_keep_their_lengths():
    """A settle never stretches a bone: lengths stay within a centimetre of
    the person's however the data pull."""
    _, out = _track([S.figure(1.75, AT, mirror=True, raise_l=40 + 4 * i) for i in range(6)])
    b = out[-1]
    p = np.asarray(b.joints, np.float64)
    ln = np.linalg.norm(p[S.TUBE_B] - p[S.TUBE_A], axis=1)
    assert np.abs(ln - S.LINK_LEN[: S.NT] * b.height).max() < 0.01


# ---------------------------------------------------------------- fitting people

def test_a_standing_person_is_found_in_one_frame():
    """From nothing, one frame seeds the skeleton upright on the blob, sizes
    it by the blob's height and settles it: every joint within 4 cm, the fit
    confident and tracking."""
    truth = S.figure(1.75, AT, mirror=True, raise_l=60)
    _, (b,) = _track([truth])
    assert b.state == "tracking" and b.confidence > 0.8
    assert _err(b, truth).max() < 0.04
    assert b.height == pytest.approx(1.75, abs=0.06)
    assert b.joints.flags.writeable is False and b.joints.dtype == np.float32
    assert b.frame == 0 and b.mirror is True


@pytest.mark.slow
@pytest.mark.parametrize("pose", [
    {"raise_l": 170, "raise_r": 170},
    {"reach_l": 90, "reach_r": 90},
    {"step_r": 60},
    {"raise_r": 100, "bend_r": 80},
], ids=["arms overhead", "arms forward", "a kick", "a bent arm out"])
def test_a_person_moving_into_a_pose_is_followed(pose):
    """A person moving from standing into a pose over a second is followed
    frame by frame: the joints within 6 cm on average once there, none
    beyond 15 cm."""
    n = 30
    poses = [S.figure(1.75, AT, mirror=True, **{k: v * min(1.0, i / 20) for k, v in pose.items()})
             for i in range(n)]
    _, out = _track(poses)
    errs = np.array([_err(b, t) for b, t in zip(out[-5:], poses[-5:], strict=True)])
    assert all(b.state == "tracking" for b in out[-5:])
    assert errs.mean() < 0.06 and errs.max() < 0.15


@pytest.mark.slow
def test_a_person_walking_across_is_followed():
    poses = [S.figure(1.75, (-0.6 + 1.2 * i / 30, FLOOR, -0.5), mirror=True,
                      step_l=25 * math.sin(i / 3), step_r=-25 * math.sin(i / 3))
             for i in range(30)]
    _, out = _track(poses)
    errs = np.array([_err(b, t) for b, t in zip(out[3:], poses[3:], strict=True)])
    assert np.percentile(errs, 95) < 0.07


@pytest.mark.slow
def test_the_mirror_keeps_the_persons_own_left():
    """The same person raising their left arm, mirrored or not: the joint
    called `l_wrist` is the raised one either way."""
    for mirror in (True, False):
        truth = S.figure(1.75, AT, mirror=mirror, raise_l=110)
        _, (b,) = _track([truth], mirror=mirror)
        assert b.mirror is mirror
        assert b.joint("l_wrist")[1] > b.joint("l_shoulder")[1] > b.joint("r_wrist")[1]
        assert _err(b, truth).max() < 0.05


@pytest.mark.slow
def test_a_missing_frame_is_coasted_through_and_a_person_leaving_fades():
    """One empty frame does not lose the person: the skeleton holds and
    picks up again. Gone for good, it fades out and then is no body at all;
    back, it is found again."""
    still = S.figure(1.75, AT, mirror=True, raise_l=60)
    poses = [still] * 4 + [None] + [still] * 3 + [None] * 25 + [still] * 2
    _, out = _track(poses)
    assert out[4].state == "tracking" and out[4].confidence < out[3].confidence
    assert out[5].state == "tracking" and _err(out[5], still).max() < 0.05
    gone = out[8:33]
    assert gone[0].state == "lost" or gone[0].confidence < 1.0
    assert gone[-1] is None
    conf = [b.confidence for b in gone if b is not None]
    assert conf == sorted(conf, reverse=True)
    assert out[-1].state == "tracking" and _err(out[-1], still).max() < 0.05


def test_no_person_is_no_body():
    sk = S.Skeleton()
    assert sk.step(np.zeros((0, 3), np.float32), 0.0) is None
    floor_only, _, _ = _cloud(S.figure(1.75, (0.0, FLOOR, -30.0), mirror=True))    # far behind the wall
    assert sk.step(floor_only, 0.1) is None


def test_each_terms_share_is_said_and_a_weight_of_zero_is_off():
    """After a settle the body says each active term's part of the cost
    (they sum to one); a term weighted 0 is not run and has no share."""
    truth = S.figure(1.75, AT, mirror=True)
    fit = S.Fit()
    fit.weights["rest"] = 0.0
    sk = S.Skeleton(fit)
    for i in range(3):
        pts, d, v = _cloud(truth)
        b = sk.step(pts, i / 30, i, depth=d, view=v)
    assert sum(b.shares.values()) == pytest.approx(1.0)
    assert "rest" not in b.shares and "centroids" in b.shares
    assert b.settle_ms > 0 and b.residual < 0.03
