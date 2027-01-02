# ruff: noqa: F811 — `fake_sd` is support.audio's fixture, taken as each test's argument
"""The file transport."""

import numpy as np
import pytest
import soundfile as sf
from support.analyzer import engine
from support.audio import FakeStream, fake_sd  # noqa: F401

from hyperspace import audio as A
from hyperspace.audio import AudioEngine


@pytest.fixture
def track(tmp_path):
    sr = 44_100
    t = np.arange(sr * 2) / sr                # two seconds
    data = np.stack([np.sin(2 * np.pi * 220 * t), np.sin(2 * np.pi * 220 * t)], axis=1) * 0.5
    path = tmp_path / "tone.wav"
    sf.write(path, data, sr)
    return path, sr


def test_a_file_attaches_once_at_its_own_rate_with_its_duration(fake_sd, track, monkeypatch):
    path, sr = track
    a, lst = engine(sr=48_000.0)              # its analyzer idle, at the capture rate
    built = []
    real = A.Analyser
    monkeypatch.setattr(A, "Analyser", lambda rate: built.append(rate) or real(rate))
    assert a.start_file(path)
    assert built == [], "attaching builds no analyser"
    assert a.rate == sr and a.sr == 48_000.0
    stream = FakeStream.opened[-1]
    assert stream.samplerate == sr and stream.running
    assert a.on and a.mode == "file" and a.playing and a.label == "tone.wav"
    assert a.duration() == pytest.approx(2.0)
    stream.pull(4410)
    a.step(1 / 60)
    assert built and set(built) == {float(sr)}, "the analyzer follows at the track's rate"
    assert lst.an.sample_rate == sr and lst.chain.an is lst.an
    assert a.channels[("audio", 1)].an.sample_rate == sr


def test_a_stream_that_plays_at_once_after_the_mic_fills_the_files_own_bus(fake_sd, track, monkeypatch):
    path, _ = track
    a, _ = engine()
    assert a.start_mic(a.devices[0]["index"])
    heard = []

    def start(self):
        self.running = True
        heard.append(self.pull(64))           # PortAudio may call back before its start returns

    monkeypatch.setattr(FakeStream, "start", start)
    assert a.start_file(path), a.error
    assert len(heard) == 1 and a.mode == "file"


def test_the_position_counts_played_frames_and_loops(fake_sd, track):
    path, sr = track
    a = AudioEngine()
    a.start_file(path)
    stream = FakeStream.opened[-1]
    out = stream.pull(4410)
    assert np.allclose(out, a.track[:4410]) and a._bus.avail == 4410
    assert a.position() == pytest.approx(0.1)
    stream.pull(sr * 2)                       # past the end: the loop folds
    assert a.position() == pytest.approx(0.1)
    assert a._bus.avail == a._bus.cap, "the ring holds its last two seconds"


def test_pause_feeds_silence_and_freezes_the_position_until_play(fake_sd, track):
    path, _ = track
    a = AudioEngine()
    a.start_file(path)
    stream = FakeStream.opened[-1]
    stream.pull(4410)
    a.toggle_play()
    assert not a.playing and stream.running and not stream.closed, "pause tears nothing down"
    assert a.position() == pytest.approx(0.1)
    a._bus.drain()
    silence = stream.pull(1000)
    assert not silence.any() and a._bus.avail == 1000, "silence still reaches the chain — the bands decay"
    assert a.position() == pytest.approx(0.1)
    a.toggle_play()
    stream.pull(4410)
    assert a.position() == pytest.approx(0.2), "resumes where it paused"


def test_restart_returns_to_zero_keeping_play_or_pause(fake_sd, track):
    path, _ = track
    a = AudioEngine()
    a.start_file(path)
    stream = FakeStream.opened[-1]
    stream.pull(4410)
    a.restart()
    assert a.position() == 0.0 and a.playing
    a.toggle_play()
    stream.pull(4410)
    a.restart()
    assert a.position() == 0.0 and not a.playing
