"""Closing sources, the mixer and the workers within the one exit deadline."""

from __future__ import annotations

import threading
import time

import av
import numpy as np
import pytest
from support.media_audio import WAIT_S, _until, _write_clip
from support.media_channels import EIGHT, FakeOpener, Here
from support.media_mixer import opened as opened_stream
from support.media_mixer import rig

from hyperspace.media import folder as mf
from hyperspace.media import pool, proxy, video
from hyperspace.media.channels import Channels
from hyperspace.media.source import FETCHING, READY


def state(*files, **kw):
    op = FakeOpener(**kw)
    return Channels(Here(*files), opener=op, letters=EIGHT), op


@pytest.fixture(scope="module")
def pcm_clip(tmp_path_factory):
    """3 s, 44.1 kHz PCM stereo in a .mov: 440 Hz left, 880 Hz right."""
    return _write_clip(tmp_path_factory.mktemp("audio") / "tones.mov")


@pytest.fixture(scope="module")
def long_clip(tmp_path_factory):
    """30 s of 8 kHz mono PCM: 300 Hz for 15 s, then 600 Hz."""
    return _write_clip(tmp_path_factory.mktemp("audio") / "long.mov", seconds=30.0,
                       arate=8000, tones=(300.0,), tone_at=(15.0, 600.0), video_too=False)


@pytest.fixture(scope="module")
def long_gop_clip(tmp_path_factory):
    """20 s of 1280x720 with one keyframe: a seek near the end decodes ~600 frames."""
    p = tmp_path_factory.mktemp("long") / "gop.mp4"
    with av.open(str(p), "w") as out:
        s = out.add_stream("libx264", rate=30)
        s.width, s.height, s.pix_fmt = 1280, 720, "yuv420p"
        s.options = {"g": "1000", "preset": "ultrafast", "crf": "30"}
        rng = np.random.default_rng(0)
        base = rng.integers(0, 255, (720, 1280, 3), np.uint8)
        for i in range(600):
            for pk in s.encode(av.VideoFrame.from_ndarray(np.roll(base, i, 1), format="rgb24")):
                out.mux(pk)
        for pk in s.encode():
            out.mux(pk)
    return p


@pytest.fixture
def opened():
    made = []

    def make(path, cache=None, sound=True):
        s = video.VideoSource("file:" + str(path), path, cache=cache)
        made.append(s)
        s.open()
        if sound:
            s.audio.enable()
        return s

    yield make
    for s in made:
        s.close()


@pytest.fixture
def small_window(monkeypatch):
    """A 4 s window that moves after 1 s, so the 30 s clip is a long film."""
    monkeypatch.setattr(video, "AUDIO_WINDOW_S", 4.0)
    monkeypatch.setattr(video, "AUDIO_RECENTRE_S", 1.0)


class _Gate:
    """`av.AudioResampler` with a gate in `resample`: the first call sets
    `inside` and waits for `release`, so a test can act while a window
    decode is provably mid-loop. `calls` counts every `resample`."""

    def __init__(self, monkeypatch):
        self.inside = threading.Event()
        self.release = threading.Event()
        self.calls = 0
        real = av.AudioResampler
        gate = self

        class Gated:
            def __init__(self, *a, **kw):
                self._r = real(*a, **kw)

            def resample(self, fr):
                gate.calls += 1
                if not gate.inside.is_set():
                    gate.inside.set()
                    gate.release.wait(WAIT_S)
                return self._r.resample(fr)

        monkeypatch.setattr(av, "AudioResampler", Gated)


def _audio_threads():
    return [t for t in threading.enumerate() if t.name.startswith("media-audio-")]


def _video_threads():
    return [t for t in threading.enumerate() if t.name.startswith("media-video-")]


@pytest.fixture
def mk(tmp_path):
    made = []

    def make(shared=True):
        f = mf.MediaFolder(tmp_path / "lib" / "media" if shared else None,
                           tmp_path / "home" / "media", tmp_path / "home" / "media-cache")
        made.append(f)
        return f
    yield make
    for f in made:
        f.stop()


def test_closing_the_channels_closes_every_source_and_a_later_poll_opens_nothing():
    m, op = state("shared:x.png", "shared:y.png", thread=True)
    for c in "abc":
        m.assign(c, 0, "shared:x.png")
    m.assign("d", 0, "shared:y.png")
    m.poll(1 / 60, 0.0)
    assert op.opens == 4
    m.close()
    assert op.closes == 4
    assert all(ch.source is None for ch in m.channels.values())
    assert not [t for t in threading.enumerate() if t.name.startswith("media-fake-")]
    m.poll(1 / 60, 0.1)                        # a stray frame after close opens nothing
    assert op.opens == 4


@pytest.mark.slow
def test_closing_with_a_hung_source_returns_within_its_budget():
    m, _ = state("shared:x.mp4", "shared:y.mp4", close_s=float("inf"))
    m.assign("a", 0, "shared:x.mp4")
    m.assign("b", 0, "shared:y.mp4")
    m.poll(1 / 60, 0.0)
    t = time.perf_counter()
    assert m.close() is False
    assert time.perf_counter() - t < 2.0
    assert all(ch.source is None for ch in m.channels.values())


def test_the_exit_has_one_deadline():
    assert pool.left(1.5) == 1.5
    pool.begin_exit(0.2)
    try:
        assert pool.left(1.5) <= 0.2
        time.sleep(0.25)
        assert pool.left(1.5) == 0.0
    finally:
        pool.end_exit()
    assert pool.left(1.5) == 1.5


def test_no_worker_holds_quit(tmp_path):
    assert pool.submit(lambda: threading.current_thread().daemon).result(2)
    assert pool.submit_thumb(lambda: threading.current_thread().daemon).result(2)
    proxy.submit(tmp_path / "no-such-clip.mp4", tmp_path / "cache")
    assert proxy._exec is not None and all(t.daemon for t in proxy._exec.threads)


def test_the_folder_watch_stops_promptly(mk):
    f = mk()
    f.start(every=5.0)
    t = time.monotonic()
    f.stop()
    assert time.monotonic() - t < 1.0
    assert not any(th.name == "media-folder-watch" for th in threading.enumerate())
    pool.shutdown()


def test_closing_the_mixer_aborts_the_stream_and_lets_the_sound_go():
    m, _, f = rig("shared:a.mp4")
    m.channels["a"].play_audio = True
    m.poll(1 / 60, 0.0)
    s = opened_stream(m, f)
    assert m.close()
    assert s.aborted and s.closed and m.mixer.state == "closed" and m.mixer.voices == ()
    assert m.opener.closes == 1                 # the source's close ends its soundtrack


@pytest.mark.parametrize("hang", ["abort", "open"])
def test_the_mixer_close_holds_its_budget_whatever_hangs(hang):
    gate = threading.Event() if hang == "open" else None
    m, _, f = rig("shared:a.mp4", gate=gate)
    m.channels["a"].play_audio = True
    m.poll(1 / 60, 0.0)
    if hang == "abort":
        s = opened_stream(m, f)
        s.abort_s = 3.0
    t0 = time.monotonic()
    assert m.close(budget=1.0) is False
    assert time.monotonic() - t0 < 1.0 + 0.2
    assert m.mixer.state == "closed"
    if hang == "abort":
        assert m.mixer._stream is None
        return
    gate.set()                                  # the open returns after the exit
    deadline = time.monotonic() + 2.0
    while not f.made and time.monotonic() < deadline:
        time.sleep(0.01)
    time.sleep(0.05)
    assert f.made and f.made[0].aborted and f.made[0].closed
    assert m.mixer.state == "closed"
    m.poll(1 / 60, 1.0)                         # a closed state opens nothing
    assert f.calls == 1


def test_the_closer_gets_what_the_mixer_left_of_the_budget(monkeypatch):
    m, _, f = rig("shared:a.mp4")
    m.channels["a"].play_audio = True
    m.poll(1 / 60, 0.0)
    s = opened_stream(m, f)
    s.abort_s = 0.3
    seen = []
    monkeypatch.setattr(m, "drain", lambda timeout: seen.append(timeout) or True)
    assert m.close(budget=1.0)
    assert len(seen) == 1 and 0.5 <= seen[0] <= 0.72, seen


@pytest.mark.slow
def test_exit_cancels_a_running_proxy_and_leaves_no_temp_file(long_gop_clip, tmp_path):
    cache = tmp_path / "proxies"
    assert proxy.submit(long_gop_clip, cache)
    assert not proxy.submit(long_gop_clip, cache)   # already queued
    assert _until(lambda: any(t.name.startswith("media-proxy") for t in threading.enumerate()), 5.0)
    time.sleep(0.2)
    t0 = time.monotonic()
    proxy.cancel_all()
    assert time.monotonic() - t0 < 0.5
    assert _until(lambda: not any(t.name.startswith("media-proxy") for t in threading.enumerate()), 3.0)
    assert proxy.proxy_for(long_gop_clip, cache) is None
    assert not list(cache.glob("*"))
    assert not proxy._flags


def test_a_video_closes_its_picture_and_sound_threads(pcm_clip, long_clip, opened, small_window):
    s = opened(pcm_clip, sound=False)
    assert _until(lambda: s.status == READY)
    assert _video_threads()
    s.close()
    assert not _video_threads()
    s.close()                                                # twice is fine

    a = opened(long_clip)
    assert _until(lambda: a.audio.status == READY)
    assert _audio_threads()                                  # a long clip keeps following
    a.close()
    assert not _audio_threads()
    assert a.audio._thread is None
    a.close()                                                # twice is fine


@pytest.mark.slow
@pytest.mark.parametrize("decode", ["picture", "sound"])
def test_close_mid_decode_is_quick(decode, request, opened, monkeypatch):
    if decode == "picture":
        s = opened(request.getfixturevalue("long_gop_clip"), sound=False)
        assert _until(lambda: s.status == READY, 5.0)
        s.want(19.9)
        time.sleep(0.05)   # let it start decoding forward from the single keyframe
        t0 = time.monotonic()
        s.close()
        assert time.monotonic() - t0 < 0.2
        assert not _video_threads()
        return
    request.getfixturevalue("small_window")
    gate = _Gate(monkeypatch)
    s = opened(request.getfixturevalue("long_clip"))
    assert gate.inside.wait(WAIT_S)
    assert _audio_threads() and s.audio.status == FETCHING   # inside, nothing published yet
    threading.Timer(0.05, gate.release.set).start()          # let the loop turn once more
    t0 = time.monotonic()
    s.close(timeout=WAIT_S)
    assert time.monotonic() - t0 < 0.2
    assert not _audio_threads()                              # the join returned with it gone
    assert gate.calls == 1                                   # no frame decoded past the stop
    assert s.audio.held is None                              # the window was never published


@pytest.mark.slow
def test_a_video_stuck_opening_never_jams_the_closer(monkeypatch, tmp_path):
    from hyperspace.media.video import VideoSource

    gate = threading.Event()
    monkeypatch.setattr(av, "open", lambda *a, **k: gate.wait() and None)
    op = FakeOpener()

    def opener(sid, resolver):
        if sid.endswith(".mp4"):
            return VideoSource(sid, tmp_path / "stuck.mp4")
        return op(sid, resolver)
    m = Channels(Here("shared:stuck.mp4", "shared:a.png", "shared:b.png"), opener=opener, letters=EIGHT)
    try:
        ch = m.channels["a"]
        ch.bin[:3] = ["shared:stuck.mp4", "shared:a.png", "shared:b.png"]
        m.poll(1 / 60, 0.0)
        time.sleep(0.05)                       # the video's thread is in av.open
        ch.slot = 1
        m.poll(1 / 60, 0.1)                    # the stuck video dropped
        ch.slot = 2
        m.poll(1 / 60, 0.2)                    # and the still after it
        t = time.perf_counter()
        assert m.drain(2.0)
        assert time.perf_counter() - t < 1.5 and op.closes == 1
    finally:
        gate.set()


def test_an_abandoned_thread_never_resumes_beside_a_new_one(pcm_clip, opened, monkeypatch):
    real = av.open
    gate = threading.Event()
    opens = []

    def slow(*a, **kw):
        opens.append(a[0])
        if len(opens) <= 2:                                  # the first video and audio opens hang
            gate.wait(WAIT_S)
        return real(*a, **kw)

    monkeypatch.setattr(av, "open", slow)
    s = opened(pcm_clip)
    assert _until(lambda: len(opens) == 2)
    old = _video_threads() + _audio_threads()
    s.close(0.05)                                            # gives up on both
    assert all(t.is_alive() for t in old)
    s.open()
    s.audio.enable()
    assert _until(lambda: len(opens) == 4)
    gate.set()                                               # the old opens return
    assert _until(lambda: not any(t.is_alive() for t in old))
    assert _until(lambda: s.status == READY and s.audio.status == READY)
    assert len(_video_threads()) == 1
    assert len(_audio_threads()) <= 1                        # whole: the new one may be done
    s.want(1.0)
    time.sleep(0.1)
    assert s.status == READY and s.audio.status == READY     # nothing stale wrote over them


def test_an_abandoned_decode_publishes_nothing(pcm_clip, opened, monkeypatch):
    inside, release = threading.Event(), threading.Event()
    real = video.Soundtrack._decode

    def held_up(self, *args):
        win = real(self, *args)
        inside.set()
        release.wait(WAIT_S)
        return win

    monkeypatch.setattr(video.Soundtrack, "_decode", held_up)
    s = opened(pcm_clip)
    old = _audio_threads()
    assert inside.wait(WAIT_S) and len(old) == 1
    s.audio.close(0.05)                                   # gives up on the thread mid-publish
    assert s.audio.held is None
    release.set()
    assert _until(lambda: not old[0].is_alive())
    assert s.audio.held is None and s.audio.status != READY


def test_opening_twice_starts_one_decode_thread(pcm_clip, opened):
    s = opened(pcm_clip, sound=False)
    s.open()
    assert len(_video_threads()) == 1
