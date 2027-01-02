"""The people tracker on its own thread (`peopletrack.py`) over a stand-in
pose model, and the Kinect v2 that offers it pictures. Apple Vision itself
runs only in the live tests at the end, on a Mac."""

from __future__ import annotations

import sys
import threading

import numpy as np
import pytest

from devices._12 import FakeSensor, until
from hyperspace import kinect, kinect2, kinect2spec, people, peopletrack, skeleton

W, H, F = 640, 480, 575.0
LOOK = skeleton.View(F, W, H, 2.0, True, 2)


def person_at(x: float = 0.0, z: float = 2.5, size=(W, H)):
    """A pose model's answer for one person standing at `x` across, `z`
    away, and the depth under each of their joints."""
    w, h = size
    names = people.POSE_JOINTS
    ys = np.linspace(0.6, -0.9, len(names))
    xs = np.where([n.startswith("l_") for n in names], 0.15,
                  np.where([n.startswith("r_") for n in names], -0.15, 0.0))
    u = (xs + x) * F / z + w / 2
    v = h / 2 - ys * F / z
    d = np.zeros((h, w), np.uint16)
    for uu, vv in zip(np.rint(u).astype(int), np.rint(v).astype(int), strict=True):
        d[vv - 4:vv + 5, uu - 4:uu + 5] = int(z * 1000)
    xy = np.stack([(u + 0.5) / w, 1.0 - (v + 0.5) / h], -1)
    return people.Pose(xy, np.full(len(names), 0.9)), d


class FakePose:
    """A pose model that answers every picture with `poses`, or raises
    `fails` once; it records what it saw and on which thread it opened and
    closed."""

    name = "fake"

    def __init__(self, poses=(), fails: Exception | None = None):
        self.poses, self.fails = list(poses), fails
        self.device = "fake engine"
        self.seen: list[np.ndarray] = []
        self.opened: list[str] = []
        self.closed: list[str] = []

    def open(self):
        self.opened.append(threading.current_thread().name)

    def run(self, picture):
        self.seen.append(picture)
        if self.fails is not None:
            e, self.fails = self.fails, None
            raise e
        return list(self.poses)

    def close(self):
        self.closed.append(threading.current_thread().name)


def job(picture, depth, t=0.0, frame=0):
    return (picture, depth, t, frame, LOOK, 0.5, 4.5)


def test_the_tracker_runs_only_while_asked_and_keeps_only_the_newest_picture():
    now = [0.0]
    pose, d = person_at()
    model = FakePose([pose])
    tr = peopletrack.PeopleTracker("t", backend=lambda: model, clock=lambda: now[0], start=False)
    pic = np.zeros((H, W), np.uint8)
    tr.offer(pic, d, 0.0, 0, look=LOOK, near=0.5, far=4.5)
    assert tr._pending is None and not tr.wanted and model.seen == []
    tr.want()
    tr.offer(pic, d, 0.0, 0, look=LOOK, near=0.5, far=4.5)
    tr.offer(pic, d, 0.03, 1, look=LOOK, near=0.5, far=4.5)
    assert tr.drops == 1 and tr._pending[3] == 1
    got = tr.step_once(tr._pending)
    assert tr.people is got and len(got) == 1 and got[0].id == 1 and got[0].frame == 1
    assert tr.found == 1 and tr.runs == 1 and tr.device == "fake engine"
    now[0] = peopletrack.WANT_S + 0.1
    assert not tr.wanted


def test_the_tracker_finds_people_on_its_own_thread_and_outlives_a_bad_picture():
    pose, d = person_at()
    model = FakePose([pose], fails=RuntimeError("the model choked"))
    tr = peopletrack.PeopleTracker("t", backend=lambda: model)
    pic = np.zeros((H, W), np.uint8)
    try:
        tr.want()
        tr.offer(pic, d, 0.0, 0, look=LOOK, near=0.5, far=4.5)
        assert until(lambda: "choked" in tr.error)
        k = 1

        def found() -> bool:
            nonlocal k
            tr.want()
            tr.offer(pic, d, k / 30, k, look=LOOK, near=0.5, far=4.5)
            k += 1
            return bool(tr.people)

        assert until(found)
        assert tr.error == "" and tr.people[0].state == "tracking"
        assert model.opened == ["people-t"]
    finally:
        tr.close()
    assert model.closed == ["people-t"] and tr.people == ()


def test_a_model_that_cannot_run_says_why_and_finds_nobody():
    tr = peopletrack.PeopleTracker("t", backend=lambda: "no model here", start=False)
    tr.want()
    _, d = person_at()
    assert tr.step_once(job(np.zeros((H, W), np.uint8), d)) == ()
    assert tr.error == "no model here" and tr.runs == 0


def test_off_a_mac_there_is_no_pose_model_and_the_reason_is_said(monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    assert peopletrack.pick_backend() == peopletrack.NO_VISION


def test_forget_gives_everyone_new_numbers():
    pose, d = person_at()
    pose2, d2 = person_at(1.5)
    tr = peopletrack.PeopleTracker("t", backend=lambda: FakePose([pose]), start=False)
    pic = np.zeros((H, W), np.uint8)
    tr.step_once(job(pic, d))
    tr._make = lambda: FakePose([pose2])
    tr._model = None
    assert [p.id for p in tr.step_once(job(pic, d2, 1.0, 1))] == [2]
    tr.reset()
    assert [p.id for p in tr.step_once(job(pic, d2, 1.1, 2))] == [1]


def test_a_device_reopening_keeps_the_settings_and_the_model_maker():
    model = FakePose()
    old = peopletrack.PeopleTracker("t", backend=lambda: model, start=False)
    old.settings.max_people = 2
    new = peopletrack.new_tracker(old, "t")
    assert new is not old and new.settings.max_people == 2 and new._make() is model


def test_the_model_is_handed_the_picture_cut_by_the_depth_and_the_lift_the_whole_depth(
        monkeypatch):
    pose, d = person_at()
    d[:40] = 6000                                   # a wall past the far, above them
    pic = np.full((H, W), 120, np.uint8)
    model = FakePose([pose])
    lifted: list[tuple] = []
    real = people.lift
    monkeypatch.setattr(people, "lift", lambda *a, **k: (lifted.append(a), real(*a, **k))[1])
    tr = peopletrack.PeopleTracker("t", backend=lambda: model, start=False)
    tr.settings.kernel, tr.settings.fill = 3, "black"
    got = tr.step_once((pic, d, 0.0, 0, LOOK, 0.5, 4.5))
    seen = model.seen[0]
    assert np.array_equal(seen, people.cut_picture(pic, d, 0.5, 4.5, 3, 0))
    assert (seen[:40] == 0).all() and seen.max() == 120 and (pic == 120).all()
    assert lifted[0][1] is d and len(got) == 1      # the lift reads the depth uncut
    assert tr.given == (seen, 0) and tr.cut_ms > 0

    tr.settings.cut_far = 7.0                       # this run's far, past the wall
    tr.step_once((pic, d, 0.03, 1, LOOK, 0.5, 4.5))
    assert (model.seen[1][5:35, 5:-5] == 120).all()
    assert lifted[1][4] == 4.5                      # the lift keeps the sensor's far
    tr.settings.fill = "grey"
    tr.settings.cut_far = None
    tr.step_once((pic, d, 0.06, 2, LOOK, 0.5, 4.5))
    assert (model.seen[2][:40] == 120).all()        # the picture's mean grey

    tr.settings.cut = False
    tr.step_once((pic, d, 0.1, 3, LOOK, 0.5, 4.5))
    assert model.seen[3] is pic and tr.cut_ms == 0.0


# ---------------------------------------------------------------- the Kinect v2

class FakeV2Sensor(FakeSensor):
    """A Kinect v2 sensor replaying (depth, infrared) pairs: the infrared is
    read with a depth only while `ir_wanted` (as `kinect2wire.Sensor`), and no
    video is shown."""

    def __init__(self, frames):
        super().__init__(frames)
        self.ir_wanted = False
        self.ir: np.ndarray | None = None

    def read(self):
        got = super().read()
        if got is None:
            return None
        depth, ir = got
        self.ir = ir if self.ir_wanted else None
        return depth, None


V2 = (kinect2spec.W, kinect2spec.H)


def _kinect2(frames, entry=None):
    """A Kinect v2 over a sensor replaying `frames`, its people found by a
    stand-in model answering with one person standing."""
    pose, _ = person_at(size=V2)
    model = FakePose([pose])
    sensor = FakeV2Sensor(frames)
    dev = kinect2.Kinect2Device("room", entry or {}, sensor=lambda o: sensor)
    dev.people_tracker = peopletrack.PeopleTracker("room", backend=lambda: model, start=False)
    return dev, sensor, model


def test_a_kinect2_offers_its_infrared_with_its_depth_only_while_asked():
    _, d = person_at(size=V2)
    w, h = V2
    ir = np.arange(h * w, dtype=np.uint32).astype(np.uint8).reshape(h, w)
    dev, sensor, _ = _kinect2([(d, ir)] * 3)
    offered: list[tuple] = []
    dev.open()
    try:
        pt = dev.people_tracker
        pt.offer = lambda *a, **k: offered.append((a, k))
        assert until(lambda: dev._made_n >= 1)
        assert offered == [] and sensor.ir_wanted is False        # nobody asked: no infrared read
        pt.want()
        sensor.frames += [(d, ir)] * 4
        assert until(lambda: len(offered) >= 1)
        assert sensor.ir_wanted is True
        (pic, depth, _t, _n), kw = offered[0]
        assert pic is ir
        assert depth.shape == (h, w) and depth.flags.writeable is False
        assert kw["look"].focal == F
        assert (kw["near"], kw["far"]) == (kinect2spec.Options().near, kinect2spec.Options().far)
    finally:
        dev.close()


def test_a_kinect2_s_people_are_found_from_its_frames_and_the_fit_is_not_asked():
    _, d = person_at(size=V2)
    ir = np.zeros(d.shape, np.uint8)
    dev, sensor, model = _kinect2([(d, ir)] * 2)
    dev.open()
    pt = dev.people_tracker
    try:
        def found() -> bool:
            pt.want()
            sensor.frames.append((d, ir))
            return bool(dev.people)

        assert until(found)
        assert dev.people[0].id == 1 and model.seen[0].shape == d.shape
        assert dev.body is None                               # the fit was never asked
    finally:
        dev.close()
    assert dev.people == ()


def test_holding_a_kinect2_s_people_picture_asks_for_the_people_and_shows_what_the_model_saw():
    _, d = person_at(size=V2)
    d[:30] = 6000                                   # past the far: cut
    ir = np.full(d.shape, 77, np.uint8)
    dev, sensor, model = _kinect2([(d, ir)] * 2)
    dev.open()
    try:
        src = dev.media_sources()["kinect2:room/people"]
        assert until(lambda: dev._made_n >= 1)
        assert not dev.people_tracker.wanted and src.latest() is None
        src.open()

        def shown() -> bool:
            sensor.frames.append((d, ir))
            return src.latest() is not None

        assert until(shown)
        px = src.latest().pixels
        assert px.shape == (*d.shape, 4) and (px[:30, ..., :3] == 77 // 2).all()
        saw = model.seen[-1]
        assert np.array_equal(px[..., 0], saw[:, ::-1] if dev.options.mirror else saw)
    finally:
        dev.close()


def test_the_360_finds_no_people():
    dev = kinect.KinectDevice("room", {})
    assert not hasattr(dev, "people_tracker")


# ---------------------------------------------------------------- Apple Vision, on a Mac

@pytest.mark.slow
@pytest.mark.live
@pytest.mark.skipif(sys.platform != "darwin", reason="Apple Vision is macOS only")
def test_vision_runs_on_the_neural_engine_on_grey_and_colour_and_finds_nobody_in_noise():
    b = peopletrack.pick_backend()
    assert isinstance(b, peopletrack.VisionPose), b
    b.open()
    try:
        assert b.device == "Neural Engine"
        rng = np.random.default_rng(0)
        assert b.run(rng.integers(0, 40, (424, 512), dtype=np.uint8)) == []
        assert b.run(rng.integers(0, 40, (480, 640, 3), dtype=np.uint8)) == []
    finally:
        b.close()


@pytest.mark.slow
@pytest.mark.live
@pytest.mark.skipif(sys.platform != "darwin", reason="Apple Vision is macOS only")
def test_vision_frees_each_runs_memory():
    """A thousand runs on the tracker's thread, once Vision is warm (its
    first thousand or so grow the process by about 15 MB, then stop), leave
    the process's memory where it was: without a pool round each, a run kept
    about 8 KB."""
    import resource

    b = peopletrack.pick_backend()
    assert isinstance(b, peopletrack.VisionPose), b
    tr = peopletrack.PeopleTracker("leak", backend=lambda: b)
    pic = np.random.default_rng(0).integers(0, 40, (424, 512), dtype=np.uint8)
    depth = np.zeros((424, 512), np.uint16)
    look = skeleton.View(366.8, 512, 424, 2.0, True, 2)
    try:
        def ran(n: int):
            start = tr.runs

            def more() -> bool:
                tr.want()
                if tr._pending is None:
                    tr.offer(pic, depth, 0.0, tr.runs, look=look, near=0.5, far=4.5)
                return tr.runs >= start + n
            assert until(more, 120.0), tr.error
        ran(1200)
        before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        ran(1000)
        grew = (resource.getrusage(resource.RUSAGE_SELF).ru_maxrss - before) / 1e6
        assert tr.error == "", tr.error
        assert grew < 3.0, f"1000 runs grew the process by {grew:.1f} MB"
    finally:
        tr.close()
