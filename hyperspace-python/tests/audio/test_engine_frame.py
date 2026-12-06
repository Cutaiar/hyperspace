# ruff: noqa: F811 — `fake_sd` is support.audio's fixture, taken as each test's argument
"""The ring, the once-a-frame drain and step, and what the engine publishes."""

import numpy as np
import pytest
from support.analyzer import engine
from support.audio import FakeStream, fake_sd  # noqa: F401
from support.audio_mix import Sine
from support.media_mixer import DT, opened, rig

from hyperspace.analysis import FFT_SIZE, Analyser
from hyperspace.audio import AudioEngine, Bus
from hyperspace.media import mixer as M
from hyperspace.routing_sources import Sources


def heard(n=1, amp=0.5, amp_r=None):
    """`n` channels heard, each a `Sine`."""
    m, _, f = rig(*(f"shared:{c}.mp4" for c in "ab"[:n]))
    m.poll(DT, -DT)                           # the sources open (nothing heard yet)
    for c in "ab"[:n]:
        m.channels[c].source.audio = Sine(amp, amp_r)
        m.channels[c].play_audio = True
    return m, f


def test_the_bus_copies_wraps_and_keeps_the_newest_under_overflow():
    r = Bus(1, 8, 1.0)
    r.push(np.array([1.0, 2.0, 3.0]))
    assert list(r.drain()[:, 0]) == [1.0, 2.0, 3.0]
    assert len(r.drain()) == 0
    r.push(np.arange(10.0))  # overflow: only the last 8 survive
    assert list(r.drain()[:, 0]) == list(np.arange(2.0, 10.0))


@pytest.mark.usefixtures("fake_sd")
def test_blocks_pushed_before_a_drain_arrive_distinct_and_in_order():
    m, f = heard(1, amp=0.5)
    a = AudioEngine()
    a.start_mix(m.mixer)
    m.poll(DT, 0.0)
    s = opened(m, f)
    first = s.pull().mean(axis=1)             # the mixer's `_mono` is reused for both
    m.channels["a"].gain = 0.25               # another block (a 1500 Hz frame repeats whole)
    m.poll(DT, 0.1)
    second = s.pull().mean(axis=1)
    assert not np.allclose(first, second)
    got = a._bus.drain()[:, 0]
    assert len(got) == 2 * M.BLOCK
    np.testing.assert_allclose(got[: M.BLOCK], first, atol=1e-6)
    np.testing.assert_allclose(got[M.BLOCK:], second, atol=1e-6)


def test_the_analyser_keeps_the_most_recent_fft_size_samples():
    an = Analyser()
    an.feed(np.ones(100))
    assert an._buf[-100:].all() and not an._buf[:-100].any()
    an.feed(np.full(FFT_SIZE + 10, 2.0))
    assert an._buf.shape == (FFT_SIZE,) and (an._buf == 2.0).all()


def test_callbacks_only_fill_the_ring_and_the_frame_step_runs_the_analyzer(fake_sd, monkeypatch):
    a, lst = engine()
    assert a.start_mic(2)
    stream = FakeStream.opened[-1]
    assert stream.running and stream.device == 2 and stream.samplerate == 48_000.0 and stream.channels == 2
    assert a.on and a.mode == "mic" and a.label == "System · BlackHole 2ch" and a.rate == 48_000.0
    n = 4800
    tone = np.sin(2 * np.pi * 1000 * np.arange(n) / 48_000.0)
    stream.push(tone)                         # the callback only copies into the ring
    assert a._bus.avail == n
    fed = []
    monkeypatch.setattr(Analyser, "feed", lambda self, x: fed.append(len(x)))
    stepped = []
    a.pool.step = lambda members, power, rows, scales, dt: stepped.extend(
        dt for m in members if m is lst.chain)
    a.step(1 / 60)
    assert fed == [n] and a._bus.avail == 0   # the frame loop drains the ring…
    assert stepped == [1 / 60]                # …and runs the analyzer, once per frame
    a.step(1 / 60)
    assert fed == [n] and stepped == [1 / 60] * 2, "an empty ring still steps the analyzer"


def test_each_frame_the_engine_names_the_lanes_by_band_and_publishes_no_rests():
    a, lst = engine()
    sources = Sources()
    a.publish(sources)
    assert sources.labels["lane@analyzer"] == lst.chain.band_names
    assert not sources.rests.get("lane@analyzer")
    lst.chain.set_band(0, name="thump")
    lst.chain.add_band(f=5000, name="hiss")
    a.publish(sources)
    assert sources.labels["lane@analyzer"] == lst.chain.band_names
    assert sources.labels["lane@analyzer"][0] == "thump" and "hiss" in sources.labels["lane@analyzer"]
    assert len(sources.labels["lane@analyzer"]) == lst.chain.n == 7
    assert "lane@analyzer" not in sources.rests
