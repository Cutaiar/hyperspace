"""The Kinect video recorder's settings, its folder written and read back,
and the camera clock's summary."""

from __future__ import annotations

import numpy as np
import pytest

from tools import kinect_video_record as R


def test_a_sweep_setting_is_colour_auto_colour_at_an_exposure_or_infrared_at_a_brightness():
    assert R.Setting.parse("color:auto") == R.Setting("color")
    assert R.Setting.parse("color:2000") == R.Setting("color", 2000)
    assert R.Setting.parse("ir:1") == R.Setting("ir", ir=1)
    assert [R.Setting.parse(x).label for x in R.SWEEP.split(",")] == R.SWEEP.split(",")
    with pytest.raises(ValueError):
        R.Setting.parse("depth:3")


def test_video_shapes_follow_the_stream_and_the_resolution():
    assert R.video_shape("color", "medium") == (480, 640, 3)
    assert R.video_shape("ir", "medium") == (488, 640)
    assert R.video_shape("ir", "high") == (1024, 1280)


def test_frames_written_in_chunks_read_back_with_their_times_and_pixels(tmp_path):
    w = R.Writer(tmp_path, {"t0_monotonic": 100.0})
    pics = {}
    for n in range(R.CHUNK_FRAMES + 5):
        d = np.full((4, 5), n, np.uint16)
        v = np.full((4, 5, 3), n % 256, np.uint8)
        w.frame("depth", n, 100.0 + n / 30, 1000 * n, d, "color:2000", n / 30)
        w.frame("video", n, 100.01 + n / 30, 1000 * n + 7, v, "color:2000", n / 30)
        pics[n] = (d, v)
    w.note(101.0, "Lost 3 packets")
    w.close()
    r = R.Recording(tmp_path)
    assert r.header == {"t0_monotonic": 100.0}
    assert len(r.stream("depth")) == len(r.stream("video")) == R.CHUNK_FRAMES + 5
    assert {f["chunk"] for f in r.frames} == {0, 1}
    assert r.notes == [{"t": 101.0, "note": "Lost 3 packets"}]
    last = r.stream("video")[-1]
    assert last["ts"] == 1000 * (R.CHUNK_FRAMES + 4) + 7 and last["seg"] == "color:2000"
    np.testing.assert_array_equal(r.pixels(last), pics[R.CHUNK_FRAMES + 4][1])
    d, px = r.depth_near(100.0 + 3 / 30 + 0.004)
    assert d["n"] == 3 and px[0, 0] == 3


def test_the_clock_summary_unwraps_the_camera_clock_and_counts_frames_it_never_sent():
    tick = 2_000_000
    ts = [(4_290_000_000 + i * tick) % 2 ** 32 for i in range(60) if i != 20]
    frames = [{"t": 5.0 + (x if x > 1e9 else x + 2 ** 32) / 60e6 + (0.004 if i % 7 == 0 else 0),
               "ts": x} for i, x in enumerate(ts)]
    s = R.clock_summary(frames)
    assert s["ticks_a_frame"] == tick and s["camera_missed"] == 1
    assert s["camera_hz"] == pytest.approx(60e6, rel=1e-3)
    assert 3.5 < s["arrival_jitter_ms_p95"] < 4.5
