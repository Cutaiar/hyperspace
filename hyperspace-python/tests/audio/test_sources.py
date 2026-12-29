# ruff: noqa: F811 — `fake_sd` is support.audio's fixture, taken as each test's argument
"""Switching source, failing to open, stopping."""

import numpy as np
import pytest
import soundfile as sf
from support.analyzer import engine
from support.audio import FakeStream, fake_sd  # noqa: F401

from hyperspace.audio import AudioEngine


def _failing_input(a, fake_sd, tmp_path):
    fake_sd.InputStream = lambda **kw: FakeStream(fail=True, **kw)
    assert not a.start_mic(0)
    assert "could not open input" in a.error and not a.on and a._stream is None


def _undecodable_file(a, fake_sd, tmp_path):
    bad = tmp_path / "notes.wav"
    bad.write_bytes(b"not audio")
    assert not a.start_file(bad)
    assert "could not decode notes.wav" in a.error and not a.on and FakeStream.opened == []


def _failing_output(a, fake_sd, tmp_path):
    sr = 44_100
    t = np.arange(sr * 2) / sr                # two seconds
    data = np.stack([np.sin(2 * np.pi * 220 * t), np.sin(2 * np.pi * 220 * t)], axis=1) * 0.5
    path = tmp_path / "tone.wav"
    sf.write(path, data, sr)
    fake_sd.OutputStream = lambda **kw: FakeStream(fail=True, **kw)
    assert not a.start_file(path)
    assert "could not open output" in a.error and a.track is None and not a.on


def test_switching_source_keeps_the_layout_strips_and_faders_with_fresh_trackers(fake_sd, tmp_path):
    eng, lst = engine()
    lst.chain.add_band(f=5000)
    lst.chain.params[0].atk = 0.123
    lst.chain.gain = 2.0
    for _ in range(3):
        eng.step(1 / 60)                       # nothing runs: the analyzer rests
    old = lst.chain
    old.warm = 30                              # trackers well under way
    sr = 44_100
    path = tmp_path / "tone.wav"
    sf.write(path, 0.5 * np.sin(2 * np.pi * 220 * np.arange(sr) / sr), sr)
    assert eng.start_file(path)                # another rate: the analyzer follows it
    FakeStream.opened[-1].pull(1000)
    eng.step(1 / 60)
    new = lst.chain
    assert new is not old and lst.an.sample_rate == sr and new.warm == 1, "fresh trackers"
    assert new.n == 7 and new.layout() == old.layout()
    assert new.params[0].atk == 0.123 and new.gain == 2.0

    a, lst = engine()
    lst.chain.gain, lst.chain.dyn, lst.chain.trim = 1.7, 0.4, -6.0
    lst.chain.params[2].atk = 0.111
    a.start_mic(0)
    a.step(1 / 60)
    assert (lst.chain.gain, lst.chain.dyn, lst.chain.trim) == (1.7, 0.4, -6.0)
    assert lst.chain.params[2].atk == 0.111


@pytest.mark.parametrize("failure", [_failing_input, _undecodable_file, _failing_output])
def test_a_source_that_cannot_open_leaves_the_engine_off_with_an_error(fake_sd, tmp_path, failure):
    a = AudioEngine()
    failure(a, fake_sd, tmp_path)


def test_stop_closes_the_stream_and_the_frame_step_does_nothing(fake_sd):
    a = AudioEngine()
    a.start_mic(0)
    stream = FakeStream.opened[-1]
    a.stop()
    assert stream.closed and not stream.running and not a.on and a.mode is None
    stepped = []
    a.pool.step = lambda members, power, rows, scales, dt: stepped.extend(members)
    a.step(1 / 60)
    assert stepped == [], "off: nothing steps, every lane row lets go"
