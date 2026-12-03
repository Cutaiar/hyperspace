"""What a frame is, how it crosses threads, and the workers that do the slow jobs."""

from __future__ import annotations

import threading
import time

import numpy as np
import pytest
from PIL import Image

from hyperspace.media import folder as mf
from hyperspace.media import frame, pool, source
from hyperspace.media.folder import MediaFolder
from hyperspace.media.frame import MediaFrame, fit_within, to_rgba


def test_a_frame_carries_read_only_pixels_or_a_texture_exactly_one():
    f = MediaFrame(to_rgba(np.zeros((4, 6, 3), np.uint8)), 0.0, 0)
    assert f.size == (6, 4)
    assert f.pixels.shape == (4, 6, 4)
    assert (f.pixels[..., 3] == 255).all()
    with pytest.raises(ValueError):
        f.pixels[0, 0, 0] = 1

    t = MediaFrame(None, 0.0, 1, texture=7, tex_size=(32, 16))
    assert t.size == (32, 16)
    with pytest.raises(ValueError):
        MediaFrame(None, 0.0, 1)
    with pytest.raises(ValueError):
        MediaFrame(np.zeros((2, 2, 4), np.uint8), 0.0, 1, texture=3, tex_size=(2, 2))


@pytest.mark.parametrize("kind", ["float_rgb", "uint8_rgb", "uint8_rgba"])
def test_to_rgba_makes_opaque_uint8_from_each_input_kind(kind):
    if kind == "float_rgb":
        got, want = to_rgba(np.full((2, 2, 3), 0.5, np.float32)), (127, 128)
    elif kind == "uint8_rgb":
        got, want = to_rgba(np.full((2, 2, 3), 77, np.uint8)), (77,)
    else:
        src = np.full((2, 2, 4), 77, np.uint8)
        src[..., 3] = 255
        got, want = to_rgba(src), (77,)
    assert got.dtype == np.uint8 and got.shape == (2, 2, 4)
    assert got.flags.c_contiguous
    assert set(np.unique(got[..., :3])) <= set(want)
    assert (got[..., 3] == 255).all()


def test_fit_within_scales_down_to_the_cap_keeping_aspect_and_never_up():
    big = np.zeros((6000, 8000, 4), np.uint8)
    assert fit_within(big, frame.CAP_FILE).shape[:2] == (1080, 1440)
    small = np.zeros((50, 100, 4), np.uint8)
    assert fit_within(small, frame.CAP_FILE).shape[:2] == (50, 100)


def test_the_newest_frame_crosses_threads_never_torn():
    slot = source.Latest()
    assert slot.get() is None
    stop = threading.Event()

    def write():
        for i in range(2000):
            slot.put(MediaFrame(to_rgba(np.full((8, 8, 3), i % 256, np.uint8)), 0.0, i))
        stop.set()

    t = threading.Thread(target=write)
    t.start()
    seen = 0
    while not stop.is_set():
        f = slot.get()
        if f is not None:
            seen += 1
            assert (f.pixels[..., :3] == f.pixels[0, 0, 0]).all()
    t.join()
    assert slot.get().frame == 1999


def png(path, color=(200, 30, 30), size=(40, 20)):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path)
    return path


@pytest.fixture
def mk(tmp_path):
    made = []

    def make(shared=True):
        f = MediaFolder(tmp_path / "lib" / "media" if shared else None,
                        tmp_path / "home" / "media", tmp_path / "home" / "media-cache")
        made.append(f)
        return f
    yield make
    for f in made:
        f.stop()


def wait_for(cond, t=3.0):
    end = time.monotonic() + t
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_thumbnails_wait_on_their_own_short_queue_and_never_delay_the_pool(mk, monkeypatch):
    f = mk()
    png(f.local / "a.png")
    f.scan()
    made = []
    monkeypatch.setattr(mf.thumbs, "make", lambda p, out: made.append(p))
    gate = threading.Event()
    jobs = [pool.submit_thumb(gate.wait)]
    try:
        assert wait_for(lambda: jobs[0].running(), 1.0)
        jobs += [pool.submit_thumb(gate.wait) for _ in range(pool.THUMB_QUEUE + 4)]
        f.thumb("local:a.png")                               # the folder's ask joins the queue
        # a still's decode on the pool runs at once, behind no thumbnail
        assert pool.submit(lambda: "ran").result(1.0) == "ran"
        waiting = [j for j in jobs if not j.running() and not j.cancelled()]
        assert len(waiting) == pool.THUMB_QUEUE - 1          # with the folder's one: THUMB_QUEUE
        assert all(j.cancelled() for j in jobs[1:6])         # the oldest dropped
        assert made == []                                    # the folder's thumbnail waits its turn
    finally:
        gate.set()
    assert jobs[-1].result(2.0) is True
    assert wait_for(lambda: made)
