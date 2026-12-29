"""Video decode to the wanted time, and the scrub proxy."""

from __future__ import annotations

import threading
import time
from pathlib import Path

import av
import numpy as np
import pytest
from PIL import Image

from hyperspace.media import proxy, video
from hyperspace.media.source import READY


def _write_clip(path: Path, seconds=3, w=320, h=240, fps=30):
    with av.open(str(path), "w") as out:
        s = out.add_stream("libx264", rate=fps)
        s.width, s.height, s.pix_fmt = w, h, "yuv420p"
        s.options = {"crf": "10", "g": "30"}
        for i in range(seconds * fps):
            arr = np.full((h, w, 3), min(255, i * 2), np.uint8)
            for p in s.encode(av.VideoFrame.from_ndarray(arr, format="rgb24")):
                out.mux(p)
        for p in s.encode():
            out.mux(p)


@pytest.fixture(scope="module")
def clip(tmp_path_factory):
    p = tmp_path_factory.mktemp("clips") / "ramp.mp4"
    _write_clip(p)
    return p


@pytest.fixture
def opened():
    made = []

    def make(path, cache=None):
        s = video.VideoSource("file:" + str(path), path, cache=cache)
        made.append(s)
        s.open()
        return s

    yield make
    for s in made:
        s.close()


def _until(fn, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        v = fn()
        if v:
            return v
        time.sleep(0.01)
    return None


def _gray(s):
    f = s.latest()
    return None if f is None else int(f.pixels[f.pixels.shape[0] // 2, f.pixels.shape[1] // 2, 0])


def _wants_gray(s, t, gray, tol=4):
    s.want(t)
    return _until(lambda: _gray(s) is not None and abs(_gray(s) - gray) <= tol, 2.0)


@pytest.mark.parametrize("steps", [
    pytest.param([(1.5, 90)], id="want"),
    pytest.param([(1.0, 60), (1.5, 90), (1.5 + 0.7, 132)], id="forward-within-a-second-and-a-jump"),
    pytest.param([(2.5, 150), (0.2, 12)], id="seek-back"),
])
def test_want_lands_on_the_right_frame_forward_far_and_back(clip, opened, steps):
    s = opened(clip)
    for t, gray in steps:
        assert _wants_gray(s, t, gray)
    if steps == [(1.5, 90)]:
        assert s.latest().frame == 45


@pytest.mark.parametrize("kind", ["mp4", "gif"])
def test_a_video_and_a_gif_open_timed_with_their_length(clip, tmp_path, opened, kind):
    if kind == "mp4":
        s = opened(clip)
    else:
        p = tmp_path / "x.gif"
        ims = [Image.new("RGB", (32, 24), (i * 40, 0, 0)) for i in range(5)]
        ims[0].save(p, save_all=True, append_images=ims[1:], duration=100, loop=0)
        s = opened(p)
    assert _until(lambda: s.status == READY)
    assert s.timed
    if kind == "mp4":
        assert s.duration == pytest.approx(3.0, abs=0.1)
        assert s.fps == pytest.approx(30.0, abs=0.01)
    else:
        assert s.duration > 0
        assert _until(lambda: s.latest() is not None)


def test_a_truncated_video_is_an_error(clip, tmp_path, opened):
    p = tmp_path / "cut.mp4"
    p.write_bytes(clip.read_bytes()[: clip.stat().st_size // 2])
    s = opened(p)
    assert _until(lambda: s.status.startswith("error:"))
    assert s.latest() is None


def test_a_proxy_is_a_small_mjpeg_at_the_clips_rate(clip, tmp_path):
    out = proxy.make_proxy(clip, tmp_path)
    assert out == proxy.proxy_for(clip, tmp_path)
    assert not list(tmp_path.glob("*.tmp*"))
    with av.open(str(out)) as c:
        st = c.streams.video[0]
        assert st.codec_context.name == "mjpeg"
        assert st.average_rate == 30
        assert st.width <= 1280 and st.height <= 720


def test_a_proxy_is_made_once_and_used_on_reopen(clip, tmp_path, monkeypatch, opened):
    calls = []
    real = proxy.make_proxy

    def spy(path, cache, cancel=None):
        calls.append(path)
        return real(path, cache, cancel)

    monkeypatch.setattr(proxy, "make_proxy", spy)
    cache = tmp_path / "proxies"
    a = opened(clip, cache)
    assert _until(lambda: proxy.proxy_for(clip, cache))
    a.close()
    b = opened(clip, cache)
    assert _until(lambda: b.status == READY)
    assert len(calls) == 1
    assert b.read_path == proxy.proxy_for(clip, cache)
    assert b.read_path.suffix == ".mov"
    assert _wants_gray(b, 1.5, 90, tol=6)


def test_a_long_clip_gets_no_proxy(clip, tmp_path, monkeypatch, opened):
    real = video._probe
    monkeypatch.setattr(video, "_probe", lambda c, st: (601.0, real(c, st)[1]))
    s = opened(clip, tmp_path / "proxies")
    assert _until(lambda: s.status == READY)
    time.sleep(0.3)
    assert proxy.proxy_for(clip, tmp_path / "proxies") is None
    assert s.duration == 601.0


def test_a_cancelled_proxy_writes_nothing(clip, tmp_path):
    flag = threading.Event()
    flag.set()
    assert proxy.make_proxy(clip, tmp_path, flag) is None
    assert not list(tmp_path.glob("*"))
