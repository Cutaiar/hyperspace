"""A video soundtrack: read only when asked, decoded in the video time, held in a bounded window."""

from __future__ import annotations

import threading
import time
import tracemalloc

import av
import numpy as np
import pytest
from support.media_audio import RATE, WAIT_S, _peak_hz, _until, _write_clip

from hyperspace.media import proxy, video
from hyperspace.media.source import FETCHING, READY


@pytest.fixture(scope="module")
def pcm_clip(tmp_path_factory):
    """3 s, 44.1 kHz PCM stereo in a .mov: 440 Hz left, 880 Hz right."""
    return _write_clip(tmp_path_factory.mktemp("audio") / "tones.mov")


@pytest.fixture(scope="module")
def aac_clip(tmp_path_factory):
    """The same tones through AAC in an mp4."""
    return _write_clip(tmp_path_factory.mktemp("audio") / "tones.mp4", acodec="aac")


@pytest.fixture(scope="module")
def late_clip(tmp_path_factory):
    """The tones again, both streams' first pts at 2 s: `start_time` is 2 s
    on the audio and the video, the audio's duration 3 s."""
    return _write_clip(tmp_path_factory.mktemp("audio") / "late.mov", offset_s=2.0)


@pytest.fixture(scope="module")
def aoff_clip(tmp_path_factory):
    """The video from 0, the audio's first pts at 0.5 s: the track ends at 3.5 s of the clip."""
    return _write_clip(tmp_path_factory.mktemp("audio") / "aoff.mov", audio_offset_s=0.5)


@pytest.fixture(scope="module")
def gap_clip(tmp_path_factory):
    """3 s of 8 kHz mono in a .mkv, 440 Hz then 880 Hz from 1.5 s, with the
    audio frames of 1.0..1.5 s left out: a pts gap the container keeps."""
    return _write_clip(tmp_path_factory.mktemp("audio") / "gap.mkv", arate=8000,
                       tones=(440.0,), tone_at=(1.5, 880.0), drop=(1.0, 1.5))


@pytest.fixture(scope="module")
def long_clip(tmp_path_factory):
    """30 s of 8 kHz mono PCM: 300 Hz for 15 s, then 600 Hz."""
    return _write_clip(tmp_path_factory.mktemp("audio") / "long.mov", seconds=30.0,
                       arate=8000, tones=(300.0,), tone_at=(15.0, 600.0), video_too=False)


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
    decode is provably mid-loop."""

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


def test_nothing_is_read_until_something_asks_for_sound(pcm_clip, opened, monkeypatch):
    opens = []
    real = av.open

    def spy(*a, **kw):
        opens.append(a[0])
        return real(*a, **kw)

    monkeypatch.setattr(av, "open", spy)
    s = opened(pcm_clip, sound=False)
    assert _until(lambda: s.status == READY)
    time.sleep(0.05)
    assert s.audio.status == video.OFF and not s.audio.enabled
    assert not _audio_threads()
    assert opens == [str(pcm_clip)]                      # the picture's open, no other
    assert not s.audio.read(0, 512).any() and s.audio.nbytes == 0
    s.audio.enable()
    assert _until(lambda: s.audio.status == READY)
    assert opens == [str(pcm_clip)] * 2
    s.audio.disable()
    assert s.audio.status == video.OFF and s.audio.nbytes == 0 and s.audio.held is None
    assert not _audio_threads()
    s.audio.enable()
    assert _until(lambda: s.audio.status == READY)
    assert s.audio.held == pytest.approx((0.0, 3.0), abs=0.002)


def test_enable_before_open_decodes_at_open(pcm_clip):
    s = video.VideoSource("file:" + str(pcm_clip), pcm_clip)
    s.audio.enable()
    assert not _audio_threads() and s.audio.status == video.OFF
    try:
        s.open()
        assert _until(lambda: s.audio.status == READY)
    finally:
        s.close()


def test_enable_on_a_closed_source_starts_nothing(pcm_clip, opened):
    """`close` is for good: an `enable` after it starts no thread. `disable`
    is not: `enable` after it works."""
    s = opened(pcm_clip)
    assert _until(lambda: s.audio.status == READY)
    s.close()
    s.audio.enable()
    time.sleep(0.05)
    assert not _audio_threads() and s.audio._thread is None
    s.audio.disable()
    s.audio.enable()
    time.sleep(0.05)
    assert not _audio_threads()


def test_opening_the_soundtrack_never_blocks_the_caller(pcm_clip, opened, monkeypatch):
    """`open`, `want` and `read` return while `av.open` is still held shut:
    the state says so (nothing probed, nothing held), and the clock only
    has to beat the gate's own wait, which a blocked caller would sit out."""
    real = av.open
    gate = threading.Event()

    def slow(*a, **kw):
        gate.wait(WAIT_S)
        return real(*a, **kw)

    monkeypatch.setattr(av, "open", slow)
    t0 = time.monotonic()
    s = opened(pcm_clip)
    s.want(1.0)
    out = s.audio.read(RATE, 512)
    elapsed = time.monotonic() - t0
    assert not gate.is_set() and s.audio.status == FETCHING and not out.any()
    assert elapsed < WAIT_S / 2          # a caller that blocked on the open would wait WAIT_S
    gate.set()
    assert _until(lambda: s.audio.status == READY)


@pytest.mark.parametrize("which, acodec, slack, hz_tol", [
    ("pcm_clip", "pcm", 64, 1.0),
    ("aac_clip", "aac", 2048, 2.0),
])
def test_a_track_decodes_to_stereo_float32_at_48k_with_its_tones(
        request, opened, which, acodec, slack, hz_tol):
    s = opened(request.getfixturevalue(which))
    a = s.audio
    assert _until(lambda: a.status == READY)
    if acodec == "pcm":
        assert a.rate == 48_000 and a.channels == 2
        assert a.duration == pytest.approx(3.0, abs=0.01)
        assert a.whole
        assert a.held == pytest.approx((0.0, 3.0), abs=0.002)
    assert abs(a.nbytes // 8 - 3 * RATE) <= slack        # 8 bytes a stereo sample
    if acodec == "pcm":
        out = a.read(0, 3 * RATE)
        assert out.dtype == np.float32 and out.shape == (3 * RATE, 2)
        assert out.flags.writeable
    out = a.read(RATE, RATE)                             # the second second
    assert _peak_hz(out[:, 0]) == pytest.approx(440.0, abs=hz_tol)
    assert _peak_hz(out[:, 1]) == pytest.approx(880.0, abs=hz_tol)
    if acodec == "pcm":
        assert np.abs(out).max() == pytest.approx(0.5, abs=0.02)


def _late_start(clip, opened):
    """Pts are the container's, the window is transport time: a file whose
    streams start at 2 s is the whole 3 s from sample 0."""
    a = opened(clip).audio
    assert _until(lambda: a.status == READY)
    assert a.duration == pytest.approx(3.0, abs=0.01)
    assert a.held == pytest.approx((0.0, 3.0), abs=0.002)
    out = a.read(2 * RATE, RATE)                         # the last second, in transport time
    assert _peak_hz(out[:, 0]) == pytest.approx(440.0, abs=1.0)
    assert _peak_hz(out[:, 1]) == pytest.approx(880.0, abs=1.0)


def _audio_after_video(clip, opened):
    """Audio from 0.5 s under video from 0 ends at 3.5 s, and the last
    half second is held."""
    a = opened(clip).audio
    assert _until(lambda: a.status == READY)
    assert a.duration == pytest.approx(3.5, abs=0.01)
    assert a.held == pytest.approx((0.0, 3.5), abs=0.002)
    assert not a.read(0, RATE // 4).any()                 # before the track: silence
    tail = a.read(3 * RATE, RATE // 2)                    # 3.0..3.5: the tail is there
    assert np.abs(tail).max() == pytest.approx(0.5, abs=0.02)
    assert _peak_hz(a.read(2 * RATE, RATE)[:, 1]) == pytest.approx(880.0, abs=1.0)


def _pts_gap(clip, opened):
    """Frames missing from 1.0 to 1.5 s read as silence there, and the 880 Hz
    that starts at 1.5 s is at 1.5 s."""
    a = opened(clip).audio
    assert _until(lambda: a.status == READY)
    assert a.duration == pytest.approx(3.0, abs=0.01)
    assert _peak_hz(a.read(0, RATE)[:, 0]) == pytest.approx(440.0, abs=1.0)
    hole = a.read(RATE + RATE // 20, RATE // 2 - RATE // 10)   # 1.05..1.45
    assert not hole.any()
    body = a.read(2 * RATE, RATE)
    assert _peak_hz(body[:, 0]) == pytest.approx(880.0, abs=1.0)
    level = np.abs(body).max()                                 # mono sits on both sides at -3 dB
    assert level == pytest.approx(0.5 / np.sqrt(2), abs=0.02)
    last = a.read(3 * RATE - RATE // 4, RATE // 4)             # 2.75..3.0 is still there
    assert np.abs(last).max() == pytest.approx(level, rel=0.05)


@pytest.mark.parametrize("fixture, check", [
    ("late_clip", _late_start),
    ("aoff_clip", _audio_after_video),
    ("gap_clip", _pts_gap),
])
def test_the_track_is_held_in_the_videos_time(request, opened, fixture, check):
    check(request.getfixturevalue(fixture), opened)


def test_a_video_without_sound_is_silence_and_says_nothing(tmp_path, opened, capsys):
    p = tmp_path / "mute.mp4"
    with av.open(str(p), "w") as out:
        v = out.add_stream("libx264", rate=30)
        v.width, v.height, v.pix_fmt = 64, 48, "yuv420p"
        for i in range(30):
            for pk in v.encode(av.VideoFrame.from_ndarray(
                    np.full((48, 64, 3), i, np.uint8), format="rgb24")):
                out.mux(pk)
        for pk in v.encode():
            out.mux(pk)
    s = opened(p)
    assert _until(lambda: s.audio.status == video.NO_AUDIO)
    assert _until(lambda: s.status == READY)              # the picture is unaffected
    assert s.audio.held is None and s.audio.nbytes == 0
    assert not s.audio.read(0, 1024).any()
    assert _until(lambda: not _audio_threads())           # its thread is done
    assert capsys.readouterr() == ("", "")


def test_the_soundtrack_reads_the_original_not_the_proxy(pcm_clip, tmp_path, opened):
    """A proxy is MJPEG with no audio; the track always comes from the file."""
    cache = tmp_path / "proxies"
    a = opened(pcm_clip, cache)
    assert _until(lambda: a.status == READY and a.audio.status == READY)
    assert _until(lambda: proxy.proxy_for(pcm_clip, cache))
    a.close()
    b = opened(pcm_clip, cache)
    assert _until(lambda: b.status == READY and b.audio.status == READY)
    assert b.read_path != pcm_clip and b.audio.path == pcm_clip
    assert _peak_hz(b.audio.read(RATE, RATE)[:, 0]) == pytest.approx(440.0, abs=1.0)


def test_read_is_zeros_outside_what_is_held_and_fills_the_callers_buffer(pcm_clip, opened):
    s = opened(pcm_clip)
    a = s.audio
    assert _until(lambda: a.status == READY)
    assert not a.read(-RATE, RATE).any()                 # before the start
    assert not a.read(10 * RATE, RATE).any()             # past the end
    tail = a.read(3 * RATE - 100, 200)                   # straddling the end
    assert tail.shape == (200, 2) and tail[:100].any() and not tail[100:].any()
    assert a.read(0, 0).shape == (0, 2)
    assert a.read(5, -3).shape == (0, 2)
    buf = np.full((400, 2), 7.0, np.float32)
    got = a.read(3 * RATE - 100, 200, out=buf)
    assert got.shape == (200, 2)
    assert np.array_equal(got, tail)
    assert np.array_equal(buf[:200], tail)               # written into the caller's buffer
    assert not got[100:].any() and (buf[200:] == 7.0).all()
    assert not a.read(10 * RATE, 300, out=buf).any() and (buf[300:] == 7.0).all()


def test_the_window_policy():
    w = video.AUDIO_WINDOW_S
    assert video.AUDIO_WINDOW_BYTES == int(w * RATE) * 2 * 4
    assert video.AUDIO_WINDOW_BYTES < 64 * 2**20                   # 46 MB a track
    assert video.audio_window(0.0, 30.0) == (0.0, 30.0)            # short: whole
    assert video.audio_window(29.0, w) == (0.0, w)                 # exactly the bound: whole
    assert video.audio_window(3600.0, 7200.0) == (3600.0 - w / 2, 3600.0 + w / 2)
    assert video.audio_window(0.0, 7200.0) == (0.0, w)             # pinned to the head
    assert video.audio_window(7200.0, 7200.0) == (7200.0 - w, 7200.0)   # and the tail
    assert video.audio_window(-5.0, 7200.0) == (0.0, w)
    assert video.audio_window(500.0, 0.0) == (500.0 - w / 2, 500.0 + w / 2)   # length unknown
    assert video.audio_window(0.0, 0.0) == (0.0, w)


@pytest.mark.parametrize("probed", [7200.0, 0.0], ids=["two-hours", "unknown-length"])
def test_what_is_held_is_bounded_whatever_the_clip_length(pcm_clip, opened, monkeypatch, probed):
    monkeypatch.setattr(video, "_audio_end", lambda c, st, o: probed)
    if probed:
        s = opened(pcm_clip)
        a = s.audio
        assert _until(lambda: a.status == READY)
        assert a.duration == 7200.0 and not a.whole
        assert a.nbytes <= video.AUDIO_WINDOW_BYTES
        assert a.held[0] == 0.0 and a.held[1] <= video.AUDIO_WINDOW_S
        return
    # with no length the window is 120 s, but a 3 s clip must not allocate
    # for it: the buffer starts small and doubles, and what is held is the 3 s.
    tracemalloc.start()
    try:
        s = opened(pcm_clip)
        a = s.audio
        assert _until(lambda: a.status == READY)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert not a.whole and a.held == pytest.approx((0.0, 3.0), abs=0.002)
    assert a.nbytes == 3 * RATE * 8
    assert peak < 4 * a.nbytes
    assert peak < 8 * 2**20
    assert _peak_hz(a.read(RATE, RATE)[:, 0]) == pytest.approx(440.0, abs=1.0)


def test_the_window_follows_the_transport(long_clip, opened, small_window):
    s = opened(long_clip)
    a = s.audio
    assert _until(lambda: a.status == READY)
    assert a.duration == pytest.approx(30.0, abs=0.01) and not a.whole
    assert a.held == pytest.approx((0.0, 4.0), abs=0.05)
    assert a.nbytes <= int(4.0 * RATE) * 8
    one = a.read(RATE, RATE)
    assert _peak_hz(one[:, 0]) == pytest.approx(300.0, abs=1.0)
    assert np.array_equal(one[:, 0], one[:, 1])              # mono, doubled
    s.want(20.0)                                             # a scrub far ahead
    assert _until(lambda: a.held is not None and a.held[0] > 17.0)
    assert a.held == pytest.approx((18.0, 22.0), abs=0.05)
    assert a.nbytes <= int(4.0 * RATE) * 8
    later = a.read(20 * RATE, RATE)
    assert _peak_hz(later[:, 0]) == pytest.approx(600.0, abs=1.0)
    assert not a.read(RATE, RATE).any()                      # the head is let go
    s.want(20.5)                                             # inside the window: no move
    time.sleep(0.15)
    assert a.held == pytest.approx((18.0, 22.0), abs=0.05)


def _far_scrub_is_fetching(long_clip, opened, monkeypatch):
    gate = threading.Event()
    calls = []
    real = video.Soundtrack._decode

    def slow_second(self, *args):
        calls.append(args[3])
        if len(calls) == 2:
            gate.wait(WAIT_S)
        return real(self, *args)

    monkeypatch.setattr(video.Soundtrack, "_decode", slow_second)
    s = opened(long_clip)
    a = s.audio
    assert _until(lambda: a.status == READY)
    s.want(20.0)
    assert _until(lambda: len(calls) == 2)
    assert a.status == FETCHING and a.held == pytest.approx((0.0, 4.0), abs=0.05)
    gate.set()
    assert _until(lambda: a.status == READY)
    assert a.held == pytest.approx((18.0, 22.0), abs=0.05)
    s.want(30.0)                                          # past the window's end
    assert a.status == FETCHING
    s.want(22.0)
    assert a.status == READY                              # the end is in


def _whole_track_end(pcm_clip, opened, monkeypatch):
    s = opened(pcm_clip)
    assert _until(lambda: s.audio.status == READY)
    s.want(3.0)
    assert s.audio.status == READY
    s.want(3.5)
    assert s.audio.status == FETCHING


@pytest.mark.parametrize("case", ["far-scrub", "whole-track-end"])
def test_the_track_is_fetching_outside_its_window_and_ready_inside(
        request, opened, monkeypatch, case):
    if case == "far-scrub":
        request.getfixturevalue("small_window")
        _far_scrub_is_fetching(request.getfixturevalue("long_clip"), opened, monkeypatch)
    else:
        _whole_track_end(request.getfixturevalue("pcm_clip"), opened, monkeypatch)


def test_a_far_scrub_abandons_the_window_being_decoded(long_clip, opened, small_window,
                                                        monkeypatch):
    """A decode checks where the transport is now, not only the stop flag, so
    a scrub across a long film never finishes a stale window first."""
    gate = _Gate(monkeypatch)
    results = []
    real = video.Soundtrack._decode

    def spy(self, *a):
        r = real(self, *a)
        results.append(None if r is None else (r.start / RATE, r.end / RATE))
        return r

    monkeypatch.setattr(video.Soundtrack, "_decode", spy)
    s = opened(long_clip)
    assert gate.inside.wait(WAIT_S)                          # mid-decode of 0..4
    s.want(25.0)
    gate.release.set()
    assert _until(lambda: s.audio.held is not None and s.audio.held[0] > 22.0)
    assert results[0] is None                                # the stale window was dropped
    assert s.audio.held == pytest.approx((23.0, 27.0), abs=0.05)
    assert all(r is None or r[0] > 22.0 for r in results)    # 0..4 was never published


def test_a_window_into_a_late_file_is_cut_in_transport_time(late_clip, opened, small_window,
                                                            monkeypatch):
    """A 4 s window from 0.5 s of a file whose pts start at 2 s holds
    transport seconds 0.5..3 (all the sound there is). The position is set
    before the sound is asked for, so the thread's first window is made there."""
    monkeypatch.setattr(video, "_audio_end", lambda c, st, o: 7200.0)   # a long film
    s = opened(late_clip, sound=False)
    s.want(2.5)                                           # the window is 0.5..4.5
    s.audio.enable()
    a = s.audio
    assert _until(lambda: a.held is not None)
    assert a.held == pytest.approx((0.5, 3.0), abs=0.05)
    assert a.status == READY
    out = a.read(2 * RATE, RATE)                          # 2..3: the tail is there, in time
    assert _peak_hz(out[:, 0]) == pytest.approx(440.0, abs=1.0)
    assert _peak_hz(out[:, 1]) == pytest.approx(880.0, abs=1.0)
    assert not a.read(0, RATE // 4).any()                 # before the window: silence
    assert not a.read(3 * RATE + 48, RATE // 4).any()     # past the track (a ms on): silence


def _whole_track_bad_first_window(pcm_clip, opened, monkeypatch, how):
    """A whole track's failed or empty first window keeps the thread alive and
    `want` waking it, so a move of a second tries again."""
    calls = []
    real = video.Soundtrack._decode

    def once_bad(self, container, stream, origin, a, b, stop):
        calls.append(a)
        if len(calls) == 1:
            if how == "fails":
                raise RuntimeError("a bad packet")
            return video._Window(0, np.zeros((0, 2), np.float32))
        return real(self, container, stream, origin, a, b, stop)

    monkeypatch.setattr(video.Soundtrack, "_decode", once_bad)
    s = opened(pcm_clip)
    a = s.audio
    want_status = "error:" if how == "fails" else video.NO_AUDIO
    assert _until(lambda: a.status.startswith(want_status))
    assert a.whole and a.held is None and _audio_threads()
    s.want(0.5)                                           # under a second: not yet
    time.sleep(0.1)
    assert len(calls) == 1
    s.want(1.5)                                           # the next move: retried
    assert _until(lambda: a.status == READY)
    assert a.held == pytest.approx((0.0, 3.0), abs=0.002)
    assert _until(lambda: not _audio_threads())           # and then, whole, the thread ends


def _window_fails(long_clip, opened, monkeypatch):
    """One window's error is that window's, not the track's."""
    calls = []
    real = video.Soundtrack._decode

    def flaky(self, container, stream, origin, a, b, stop):
        calls.append(a)
        if len(calls) == 2:
            raise RuntimeError("a bad packet")
        return real(self, container, stream, origin, a, b, stop)

    monkeypatch.setattr(video.Soundtrack, "_decode", flaky)
    s = opened(long_clip)
    a = s.audio
    assert _until(lambda: a.status == READY)
    s.want(20.0)
    assert _until(lambda: a.status.startswith("error:"))
    assert "a bad packet" in a.status
    assert a.held == pytest.approx((0.0, 4.0), abs=0.05)     # the old window stays
    assert _audio_threads()                                  # the thread goes on
    time.sleep(0.1)
    assert len(calls) == 2                                   # no retry while it sits
    s.want(20.5)                                             # under AUDIO_RETRY_S: not yet
    time.sleep(0.1)
    assert len(calls) == 2
    s.want(10.0)                                             # the next move retries
    assert _until(lambda: a.status == READY and a.held[0] > 7.0)
    assert a.held == pytest.approx((8.0, 12.0), abs=0.05)


def _window_empty(long_clip, opened, monkeypatch):
    """A decode with nothing in it leaves the old window and the status; the
    next move tries again."""
    calls = []
    real = video.Soundtrack._decode

    def hollow(self, container, stream, origin, a, b, stop):
        calls.append(a)
        if len(calls) == 2:
            return video._Window(round(a * RATE), np.zeros((0, 2), np.float32))
        return real(self, container, stream, origin, a, b, stop)

    monkeypatch.setattr(video.Soundtrack, "_decode", hollow)
    s = opened(long_clip)
    a = s.audio
    assert _until(lambda: a.status == READY)
    s.want(20.0)
    assert _until(lambda: len(calls) == 2)
    time.sleep(0.1)
    assert a.held == pytest.approx((0.0, 4.0), abs=0.05)   # the old window stays
    assert a.status == FETCHING                              # 20 is outside it
    s.want(10.0)
    assert _until(lambda: a.held is not None and a.held[0] > 7.0)
    assert a.held == pytest.approx((8.0, 12.0), abs=0.05)


@pytest.mark.parametrize("case", ["whole-fails", "whole-empty", "window-fails", "window-empty"])
def test_a_failed_or_empty_decode_keeps_what_is_held_and_retries_on_the_next_move(
        request, opened, monkeypatch, case):
    if case.startswith("whole"):
        _whole_track_bad_first_window(request.getfixturevalue("pcm_clip"), opened, monkeypatch,
                                      case.split("-")[1])
        return
    request.getfixturevalue("small_window")
    clip = request.getfixturevalue("long_clip")
    (_window_fails if case == "window-fails" else _window_empty)(clip, opened, monkeypatch)
