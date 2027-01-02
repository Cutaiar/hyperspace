"""The Kinect device (`kinect.py`): depth to points, the pictures it publishes, the
placement of a run, and a missing or silent sensor. No libfreenect and no hardware."""

from __future__ import annotations

import ctypes as C
import json
import shutil
import time
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest

from devices._12 import (
    F,
    FakeSensor,
    Lib,
    O,
    Steered,
    depth_at,
    device,
    live,
    program,
    until,
)
from hyperspace import devices, headless, kinect, kinectlink, kinectspec, kinectwire, library
from hyperspace.media.source import READY

PATCHES = Path(__file__).resolve().parents[2] / "loadable" / "kinect"


@pytest.fixture()
def lib(monkeypatch):
    lib = Lib()
    monkeypatch.setattr(kinectwire, "_load", lambda: lib)
    monkeypatch.setattr(kinectwire, "usb_cameras", lambda: [267])
    return lib


class Feed(Lib):
    """A libfreenect that delivers frames from inside its event pump, as the real
    one does: a depth picture every pump, and video ones while `video` is above 0."""

    def __init__(self):
        super().__init__()
        self.on_depth = self.on_video = None
        self.video = 0

    def _set_depth_callback(self, dev, cb):
        self.on_depth = cb

    def _set_video_callback(self, dev, cb):
        self.on_video = cb

    def _process_events_timeout(self, ctx, tv):
        time.sleep(0.004)
        if self.on_depth is not None:
            buf = (C.c_uint16 * (kinect.H * kinect.W))()
            buf[(240 * kinect.W) + 320] = 2000
            self.on_depth(None, C.cast(buf, C.c_void_p), 0)
        if self.video > 0 and self.on_video is not None:
            self.video -= 1
            buf = (C.c_uint8 * (kinect.H * kinect.W * 3))(*([9] * (kinect.H * kinect.W * 3)))
            self.on_video(None, C.cast(buf, C.c_void_p), 0)
        return 0


@pytest.mark.parametrize("entry", [
    {"near": 3, "far": 1}, {"near": -1}, {"step": 0}, {"step": 1.5}, {"index": True},
    {"far": float("inf")}, {"mirror": 1}, {"centre": "2"}])
def test_a_bad_kinect_entry_is_refused_by_name(entry):
    with pytest.raises(ValueError, match=next(iter(entry))):
        O.of(entry)


def test_a_pixel_becomes_the_point_it_was_seen_at():
    # the pinhole run backwards: the axis is (0, 0), an offset pixel is (u - cx)*z/f out,
    # up is up, and nearer is a larger z with `centre` at 0
    d = depth_at((240, 320, 2000), (240, 320 + 115, 2000), (240 - 115, 320, 1000))
    pts, cols = kinect.deproject(d, F, O(step=1, mirror=False))
    assert cols is None and pts.dtype == np.float32 and pts.flags.c_contiguous
    assert np.allclose(pts, [[0, 0.2, 1.0], [0, 0, 0], [0.4, 0, 0]], atol=1e-6)
    mirrored, _ = kinect.deproject(d, F, O(step=1))
    assert np.allclose(mirrored * [-1, 1, 1], pts)

    # no reading and out of range are dropped, the edges kept
    d = depth_at((0, 0, 0), (0, 2, 499), (0, 4, 500), (0, 6, 4500), (0, 8, 4501))
    pts, _ = kinect.deproject(d, F, O(step=1))
    assert np.allclose(2.0 - pts[:, 2], [0.5, 4.5])
    # `near = 0` still reads 0 as no reading
    assert len(kinect.deproject(depth_at(), F, O(step=1, near=0.0))[0]) == 0

    # a step samples pixels and moves none
    d = np.full((480, 640), 2000, np.uint16)
    full, _ = kinect.deproject(d, F, O(step=1))
    half, _ = kinect.deproject(d, F, O(step=2))
    assert len(full) == 480 * 640 and len(half) == 240 * 320
    assert np.allclose(half, full.reshape(480, 640, 3)[::2, ::2].reshape(-1, 3))

    # the colours are the points' own
    rgb = np.zeros((480, 640, 3), np.uint8)
    rgb[240, 320] = (255, 0, 51)
    _, cols = kinect.deproject(depth_at((240, 320, 2000)), F, O(step=2), rgb)
    assert np.allclose(cols, [[1.0, 0.0, 0.2]])


def test_frames_become_the_cloud_and_held_pictures_on_the_registry(monkeypatch):
    d1, d2 = depth_at((240, 320, 2000)), depth_at((240, 320, 2000), (0, 0, 1000))
    sensor = FakeSensor([(d1, None)])
    d = device(sensor)
    assert d.sources[0].address == "cloud:room" and d.feeds == ()
    d.open()
    try:
        assert until(lambda: d.status == "connected")
        d.poll(1 / 60, 7.0)
        assert d.cloud.n == 1 and d.cloud.t == 7.0 and d.cloud.frame == 0
        same = d.cloud
        d.poll(1 / 60, 8.0)
        assert d.cloud is same                    # no new frame: not uploaded again
        src = d.media_sources()["kinect:room/depth"]
        assert src.latest() is None               # nobody held it
        src.open()
        sensor.frames.append((d2, None))
        assert until(lambda: src.latest() is not None) and src.status == READY
        d.poll(1 / 60, 9.0)
        assert d.cloud.n == 2 and d.cloud.frame == 1
    finally:
        d.close()
    assert sensor.closed.is_set() and d.cloud is None and d.status == "lost"
    assert d.media_sources() == {}

    frame = (depth_at((240, 320, 2000)), None)
    monkeypatch.setattr(kinect.KinectDevice.__init__, "__kwdefaults__",
                        {"io": None, "sensor": lambda o: FakeSensor([frame])})
    reg = devices.DeviceRegistry([{"role": "room", "kind": "kinect"}], devices.Context())
    reg.open_all()
    try:
        assert until(lambda: reg.poll(1 / 60, 1.0) or "cloud:room" in reg.clouds)
        assert list(reg.media_feeds()) == ["kinect:room/depth"]
    finally:
        reg.close()
    assert reg.clouds == {}


def test_the_depth_and_video_pictures_are_drawn_as_their_mode(lib):
    px = kinect.depth_picture(depth_at((0, 0, 500), (0, 1, 4500)), O())
    assert px.shape == (480, 640, 4) and (px[..., 3] == 255).all()
    assert px[0, 639, 0] == 255 and px[0, 638, 0] == 40 and px[0, 0, 0] == 0

    s = kinectwire.Sensor(O(infrared=True))
    s.open()
    buf = (C.c_uint8 * (kinectspec.IR_H * kinect.W))(*([7] * (kinectspec.IR_H * kinect.W)))
    s._got_video(None, C.cast(buf, C.c_void_p), 0)
    assert s._rgb.shape == (kinectspec.IR_H, kinect.W) and s.frames["video"] == 1
    px = kinect._rgba(s._rgb, O())
    assert px.shape == (kinectspec.IR_H, kinect.W, 4) and px[0, 0, 0] == 7 and px[0, 0, 3] == 255


def test_a_colour_picture_is_published_once_and_a_silent_stream_let_go(lib, monkeypatch):
    """Colour that stops while depth goes on is not live: the same picture is never
    published again, and a stream silent for `QUIET_S` gives its last one up, so no
    moving point wears it."""
    depth, rgb = depth_at((240, 320, 2000)), np.full((480, 640, 3), 9, np.uint8)
    sensor = FakeSensor([(depth, None)])
    d = device(sensor, colors=True)
    d.open()
    try:
        assert until(lambda: d.status == "connected")
        src = d.media_sources()["kinect:room/color"]
        src.open()
        sensor.frames += [(depth, rgb), (depth, rgb), (depth, rgb)]
        assert until(lambda: (d.poll(1 / 60, time.monotonic()) or True)
                     and d.cloud is not None and d.cloud.frame == 3)
        assert src.latest().frame == 1
        sensor.frames.append((depth, rgb.copy()))
        assert until(lambda: src.latest().frame == 2)
    finally:
        d.close()

    feed = Feed()
    monkeypatch.setattr(kinectwire, "_load", lambda: feed)
    monkeypatch.setattr(kinectwire, "QUIET_S", 0.4)
    monkeypatch.setattr(kinectlink, "QUIET_S", 0.4)
    d = kinect.KinectDevice("room", {"colors": True}, program("kinect:0"))
    d.open()
    try:
        assert until(lambda: d.status == "connected")
        src = d.media_sources()["kinect:room/color"]
        src.open()
        feed.video = 3
        assert until(lambda: (d.poll(1 / 60, time.monotonic()) or True)
                     and src.latest() is not None)
        assert until(lambda: (d.poll(1 / 60, time.monotonic()) or True)
                     and d.cloud is not None and d.cloud.colors is not None)
        time.sleep(0.1)
        n = src.latest().frame                         # (one that gave way to a newer is not heard of)
        assert 1 <= n <= 3
        time.sleep(0.1)
        assert src.latest().frame == n                 # the one picture is not published again
        assert until(lambda: (d.poll(1 / 60, time.monotonic()) or True)
                     and d.cloud is not None and d.cloud.colors is None)
        assert src.latest().frame == n
    finally:
        d.close()


def test_a_missing_busy_or_silent_sensor_is_said_and_tried_again(monkeypatch):
    # a busy sensor is said, and opening waits for nothing
    d = device(FakeSensor([], open_fault=kinect.Fault("another app holds the Kinect")))
    t = time.monotonic()
    d.open()
    assert time.monotonic() - t < 0.5
    try:
        assert until(lambda: d.status == "error: another app holds the Kinect")
    finally:
        d.close()

    # a sensor that stops is said, its cloud goes, and a second one brings it back
    monkeypatch.setattr(kinect, "RETRY_S", 0.3)
    f = (depth_at((240, 320, 2000)), None)
    first = FakeSensor([f], fault=kinect.Fault("the Kinect went away"))
    d = device(first, FakeSensor([f]))
    d.open()
    try:
        assert until(lambda: d.status == "error: the Kinect went away")
        d.poll(1 / 60, 1.0)
        assert d.cloud is None and until(first.closed.is_set)     # the worker closes it after saying
        assert until(lambda: d.status == "connected")
        d.poll(1 / 60, 2.0)
        assert d.cloud.frame == 1                 # ids count on, so the GPU takes it
    finally:
        d.close()

    # a silent sensor is closed, said, and a second one is opened and connects
    monkeypatch.setattr(kinect, "STALL_S", 0.05)
    monkeypatch.setattr(kinect, "RETRY_S", 0.05)
    silent, second = FakeSensor([]), Steered()
    d = device(silent, second)
    d.open()
    try:
        assert until(lambda: "stopped sending" in d.status)
        assert until(lambda: silent.closed.is_set())
        assert until(lambda: d.status == "connected")
        assert until(lambda: (d.poll(1 / 60, time.monotonic()) or True) and d.cloud is not None)
    finally:
        d.close()

    # a stream that starts silent is started again, the other left
    calls = []
    s = kinectwire.Sensor(O(colors=True))
    s._lib = NS(
        freenect_process_events_timeout=lambda c, tv: 0,
        freenect_stop_video=lambda d: calls.append("stop video") or 0,
        freenect_start_video=lambda d: calls.append("start video") or 0)
    now = time.monotonic()
    s._heard = {"depth": now, "video": now - kinectwire.QUIET_S - 0.1}
    assert s.read() is None
    assert calls == ["stop video", "start video"]
    s.read()
    assert len(calls) == 2
    s._lib.freenect_start_video = lambda d: -1
    s._heard["video"] = now - 10
    with pytest.raises(kinect.Fault, match="video start"):
        s.read()


def test_the_placement_changes_this_run_and_the_entry_stays():
    entry = {"role": "room", "kind": "kinect", "near": 0.5}
    d = kinect.KinectDevice("room", entry, sensor=lambda o: Steered())
    d.open()
    try:
        live(d)
        assert d.place(near=1.0, far=3.0, centre=1.5, step=4, mirror=False) == ""
        o = d.options
        assert (o.near, o.far, o.centre, o.step, o.mirror) == (1.0, 3.0, 1.5, 4, False)
        assert entry == {"role": "room", "kind": "kinect", "near": 0.5}     # never written
        assert "near" in d.place(near=9.0) and d.options.near == 1.0          # near < far, as the entry's
        assert "not a placement setting" in d.place(colors=True)
        assert d.options.colors is False
        assert until(lambda: d._fresh is not None and d._fresh[1].shape[0] == 1)    # 2 m, in 1–3
        assert d.place(near=2.5) == ""
        assert until(lambda: d._fresh[1].shape[0] == 0)                              # …and out of 2.5–3
    finally:
        d.close()
    d.open()                                                                  # opened again: the entry's
    try:
        assert d.options.near == 0.5 and d.options.step == 2
    finally:
        d.close()


@pytest.mark.parametrize("name", ["kinect-mirror", "kinect-body"])
def test_the_shipped_kinect_patches_open_with_no_note(tmp_path, name):
    patch = PATCHES / f"{name}.json"
    doc = json.loads(patch.read_text())
    folder = tmp_path / library.LOADABLE / "kinect"
    folder.mkdir(parents=True)
    shutil.copy(patch, folder / patch.name)
    app = headless.make_app(tmp_path)
    assert app.loaded_patch.load(f"kinect/{name}") == []
    assert not app.lib.warning
    live = {(b.source, b.target) for b in app.router.table.routes()}
    for row in doc["routes"]:
        assert (row["source"], row["target"]) in live, row
    for pid, value in doc["values"].items():
        assert app.reg[pid].base == pytest.approx(value), pid


@pytest.mark.slow
def test_the_telemetry_is_swapped_in_whole():
    d = device(Steered())
    d.open()
    try:
        live(d)
        one = d.telemetry
        assert until(lambda: d.telemetry is not one and d.telemetry.seq > one.seq)
        t = d.telemetry
        with pytest.raises(AttributeError):
            t.frames = 0                          # frozen
        assert until(lambda: d.telemetry is not t and d.telemetry.seq > t.seq)
    finally:
        d.close()
    assert not d.telemetry.live
