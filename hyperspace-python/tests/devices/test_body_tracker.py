"""The body tracker on its own thread (`bodytrack.py`), and the devices that
feed it: a recording with its depth pictures (`devices.write_clouds`'
``depth``, ``view`` and ``accel``) and a Kinect (`kinect.KinectDevice`).
Every person here is synthetic (`skeleton.figure`), every home a scratch one.
"""

from __future__ import annotations

import numpy as np
import pytest

from devices._12 import FakeSensor, until
from hyperspace import bodytrack, devices, kinect, skeleton

AT = (0.0, -1.0, -0.5)
VIEW = {"focal": 575.0, "width": 640, "height": 480, "centre": 2.0, "mirror": 1, "step": 2}


def _frames(n: int = 4, **pose):
    """A person standing (raising the left arm as asked) seen `n` times:
    each frame's cloud and its depth picture at half size, as a recorder
    keeps it."""
    v = skeleton.View(mirror=True, centre=2.0)
    o = kinect.Options(mirror=True, centre=2.0, step=2, near=0.5, far=3.5)
    pts, pics = [], []
    for _ in range(n):
        d = skeleton.figure_depth(skeleton.figure(1.75, AT, mirror=True, **pose), v,
                                  floor=-1.0, wall=4.2)
        pts.append(kinect.deproject(d, 575.0, o)[0])
        pics.append(d[::2, ::2])
    return pts, pics


def test_a_recording_keeps_its_depth_pictures_view_and_gravity(tmp_path):
    """The depth pictures, how the clouds were made from them and the
    accelerometer's readings round-trip beside the points; a file with them
    is still version 1, with every key a reader that knows none of them
    reads as before."""
    pts, pics = _frames(2)
    p = devices.write_clouds(tmp_path / "body.npz", pts, 30, depth=pics, view=VIEW,
                             accel=[(0.0, 9.8, 0.1), None])
    f = devices.read_clouds(p)
    assert len(f) == 2 and f.picture(1).shape == (240, 320) and f.picture(1).dtype == np.uint16
    assert np.array_equal(f.picture(0), pics[0]) and f.depth.flags.writeable is False
    assert f.view == {k: float(v) for k, v in VIEW.items()}
    assert f.gravity(0) == (0.0, 9.8, 0.1) and f.gravity(1) is None
    with np.load(p) as z:
        assert int(z["version"]) == 1
        assert {"version", "rate", "offsets", "points"} <= set(z.files)
    plain = devices.read_clouds(devices.write_clouds(tmp_path / "plain.npz", pts, 30))
    assert plain.depth is None and plain.view is None and plain.picture(0) is None
    assert plain.gravity(0) is None


def test_a_recordings_depth_must_be_one_picture_a_frame(tmp_path):
    pts, pics = _frames(2)
    with pytest.raises(ValueError, match="one h×w picture"):
        devices.write_clouds(tmp_path / "a.npz", pts, 30, depth=pics[:1])
    with pytest.raises(ValueError, match="give the depth"):
        devices.write_clouds(tmp_path / "a.npz", pts, 30, view=VIEW)
    with pytest.raises(ValueError, match="view lacks step"):
        devices.write_clouds(tmp_path / "a.npz", pts, 30, depth=pics,
                             view={k: v for k, v in VIEW.items() if k != "step"})
    with pytest.raises(ValueError, match="accel"):
        devices.write_clouds(tmp_path / "a.npz", pts, 30, accel=[None])
    np.savez(tmp_path / "bad.npz", version=1, rate=30.0, offsets=[0, 0],
             points=np.zeros((0, 3), np.float32), depth=np.zeros((2, 4, 4), np.uint16))
    with pytest.raises(ValueError, match="one uint16 picture a frame"):
        devices.read_clouds(tmp_path / "bad.npz")


def test_the_tracker_fits_only_while_asked_and_keeps_only_the_newest():
    """Unasked, an offer is dropped and nothing runs. Asked, the newest
    offer replaces one still waiting (counted), and a fit publishes a body."""
    now = [0.0]
    tr = bodytrack.BodyTracker("t", clock=lambda: now[0], start=False, process=False)
    pts, _ = _frames(1)
    tr.offer(pts[0], 0.0, 0)
    assert tr._pending is None and not tr.wanted
    tr.want()
    tr.offer(pts[0], 0.0, 0)
    tr.offer(pts[0], 0.03, 1)
    assert tr.drops == 1 and tr._pending[2] == 1
    body = tr.step_once(tr._pending)
    assert tr.body is body and body.frame == 1 and body.state == "tracking"
    now[0] = bodytrack.WANT_S + 0.1
    assert not tr.wanted
    tr.reset()
    assert tr._forget
    tr.step_once((pts[0], 5.0, 2, None, None, None))
    assert not tr._forget and tr.body.state == "tracking"


@pytest.mark.parametrize("process", [True, False], ids=["in a process", "on its thread"])
def test_the_tracker_fits_off_the_frame_thread_and_survives_a_bad_frame(process):
    """Asked, the tracker fits each offered cloud — in a worker process of
    its own, or on its own thread — publishes a frozen body, says a bad
    frame's error and fits the next; closed, nothing is left running."""
    tr = bodytrack.BodyTracker("t", process=process)
    try:
        tr.want()
        tr.offer(np.zeros((5, 2)), 0.0, 0)              # not N×3: an error, said
        assert until(lambda: tr.error != "")
        pts, _ = _frames(1)
        tr.offer(pts[0], 0.1, 1)
        assert until(lambda: tr.body is not None, 20.0)
        assert tr.error == "" and tr.fits == 1
        assert tr.body.state == "tracking" and tr.body.joints.flags.writeable is False
        worker = tr._worker
        assert (worker is not None and worker.is_alive()) is process
    finally:
        tr.close()
    assert tr.body is None and tr._worker is None
    if process:
        assert not worker.is_alive()


@pytest.mark.slow
def test_a_recording_with_depth_is_fitted_as_it_plays(tmp_path):
    """A recorded person plays as a cloud device; asked for through the
    registry, its body is fitted on the tracker's thread from each frame's
    cloud, depth and gravity, and the registry says it. Asked of a role that
    is not a cloud, or not open, there is none."""
    pts, pics = _frames(6, raise_l=60)
    devices.write_clouds(tmp_path / "body.npz", pts, 30, depth=pics, view=VIEW,
                         accel=[(0.0, 9.8, 0.0)] * 6)
    rig = devices.DeviceRegistry([{"role": "rec", "kind": "cloud", "file": "body.npz"}],
                                 devices.Context(home=tmp_path))
    rig.open_all()
    try:
        assert rig.body("rec") is None                    # asked: nothing fitted yet
        assert rig.body("nobody") is None
        clock = [0.0]

        def played() -> bool:
            clock[0] += 1 / 60
            rig.poll(1 / 60, clock[0])
            return rig.body("rec") is not None

        assert until(played, 20.0)
        b = rig.body("rec")
        assert b is not None and b.mirror is True and b.state == "tracking"
        assert rig.get("rec").body is b
        truth = skeleton.figure(1.75, AT, mirror=True, raise_l=60)
        assert np.linalg.norm(b.joints - truth, axis=1).max() < 0.05
    finally:
        rig.close()


def test_a_kinect_offers_its_clouds_only_while_its_body_is_asked_for():
    """The Kinect's own thread offers each cloud with its depth picture and
    how it was made, but only while the body is wanted."""
    v = skeleton.View(mirror=True, centre=2.0)
    d = skeleton.figure_depth(skeleton.figure(1.75, AT, mirror=True), v, floor=-1.0)
    sensor = FakeSensor([(d, None)] * 3)
    dev = kinect.KinectDevice("room", {"far": 3.5}, sensor=lambda o: sensor)
    offered: list[tuple] = []
    dev.open()
    try:
        tr = dev.tracker
        tr.offer = lambda *a, **k: offered.append((a, k))
        assert until(lambda: dev._made_n >= 1)
        assert offered == []                              # nobody asked
        tr.want()
        sensor.frames += [(d, None)] * 2
        assert until(lambda: len(offered) >= 1)
        (cloud, _t, _n), kw = offered[0]
        assert cloud.shape[1] == 3 and kw["depth"] is not None
        assert kw["depth"].flags.writeable is False
        assert kw["view"].mirror is True and kw["view"].centre == 2.0 and kw["view"].step == 2
    finally:
        dev.close()
