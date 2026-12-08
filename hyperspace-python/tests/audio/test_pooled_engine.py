"""The engine's analyzers run as one pool: one FFT per tapped channel, every
band of every analyzer in one step, a silent channel skipped — and each
analyzer moves as it would alone."""

import numpy as np
import pytest

from hyperspace import analyzer as A
from hyperspace import audio
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.analyzer_pool import SCRATCH, VECTOR
from hyperspace.audio import AudioEngine, Bus
from hyperspace.bands import SHAPERS
from hyperspace.routing_sources import LaneLayer

RATE = 48_000.0
DT = 1 / 60
BLOCK = 800
NEAR = 1e-9      # pooled against alone: last bits apart, never more
DECK = LaneLayer()   # the deck holding every analyzer here


def _signal(rng, n: int, channels: int) -> np.ndarray:
    t = np.arange(n)[:, None] / RATE
    hz = np.array([55.0, 900.0, 6000.0, 2500.0])[:channels]
    return 0.4 * np.sin(2 * np.pi * hz * t) * (1 + np.sin(2 * np.pi * 2 * t)) \
        + 0.02 * rng.standard_normal((n, channels))


def _alone(lst) -> Analyzer:
    """A standalone twin of a listener's analyzer: same layout and knobs."""
    a = Analyzer(Analyser(RATE), [type(p)(**vars(p)) for p in lst.chain.params],
                 layout=lst.chain.layout())
    a.dyn, a.trim = lst.chain.dyn, lst.chain.trim
    return a


def test_pooled_analyzers_move_like_each_one_stepped_alone():
    rng = np.random.default_rng(3)
    eng = AudioEngine(RATE)
    bus = Bus(3, RATE)
    eng.attach_bus("desk", bus)
    one = eng.add_analyzer("one", "desk", [1], owner=DECK)
    half = eng.add_analyzer("half", "desk", [[2, 0.5]], owner=DECK)
    mix = eng.add_analyzer("mix", "desk", [[1, 1.0], [3, 0.5]], owner=DECK)
    half.chain.add_band(f=3000)
    mix.chain.params[0].fn = 13                    # a spring: the shaper left scalar
    mix.chain.params[4].norm = 1
    twins = {lst.id: _alone(lst) for lst in (one, half, mix)}
    for k in range(240):
        block = _signal(rng, BLOCK, 3)
        if k == 120:                               # mid-run: a layout and a knob change
            for a in (one.chain, twins["one"]):
                a.add_band(f=12000)
            for a in (half.chain, twins["half"]):
                a.params[1].thr = 0.3
        bus.push(block)
        eng.step(DT)
        for lst in (one, half, mix):
            twin = twins[lst.id]
            twin.an.feed(lst.mono(block))
            twin.step(DT)
            assert lst.live
            np.testing.assert_allclose(lst.chain.lanes, twin.lanes, rtol=0, atol=NEAR)
            np.testing.assert_allclose(lst.chain.env, twin.env, rtol=0, atol=NEAR)


def test_analyzers_on_one_channel_share_its_transform(monkeypatch):
    eng = AudioEngine(RATE)
    bus = Bus(2, RATE)
    eng.attach_bus("desk", bus)
    eng.add_analyzer("sub", "desk", [1], owner=DECK)
    eng.add_analyzer("click", "desk", [[1, 2.0]], owner=DECK)
    eng.add_analyzer("off", "desk", [[2, 0.0]], owner=DECK)    # muted: no transform at all
    calls = []
    rfft = np.fft.rfft
    monkeypatch.setattr(np.fft, "rfft", lambda x, *a, **k: calls.append(1) or rfft(x, *a, **k))
    bus.push(_signal(np.random.default_rng(0), BLOCK, 2))
    eng.step(DT)
    assert len(calls) == 1 and list(eng.channels) == [("desk", 1)]


def test_a_silent_channel_skips_its_transform_and_its_analyzers_step_on_silence(monkeypatch):
    eng = AudioEngine(RATE)
    bus = Bus(2, RATE)
    eng.attach_bus("desk", bus)
    lst = eng.add_analyzer("room", "desk", [2], owner=DECK)
    twin = _alone(lst)
    rng = np.random.default_rng(1)
    calls = []
    rfft = np.fft.rfft
    monkeypatch.setattr(np.fft, "rfft", lambda x, *a, **k: calls.append(1) or rfft(x, *a, **k))
    for _ in range(30):                            # sound, then a second and a half of nothing
        block = _signal(rng, BLOCK, 2)
        bus.push(block)
        eng.step(DT)
        twin.an.feed(block[:, 1])
        twin.step(DT)
    quiet = np.zeros((BLOCK, 2))
    quiet[:, 1] = 10 ** ((audio.SILENT_DB - 6) / 20)  # under the floor, not zero
    skipped = 0
    for _ in range(90):
        calls.clear()
        bus.push(quiet)
        eng.step(DT)
        channel = eng.channels[("desk", 2)]
        skipped += channel.silent
        assert len(calls) == (0 if channel.silent else 1)
        twin.an.feed(quiet[:, 1])
        twin.step(DT)
        assert lst.live
        np.testing.assert_allclose(lst.chain.lanes, twin.lanes, rtol=0, atol=NEAR)
    assert skipped == 90 - round(audio.SILENT_S / DT) + 1
    calls.clear()
    bus.push(_signal(rng, BLOCK, 2))               # a sound wakes it at once
    eng.step(DT)
    assert not eng.channels[("desk", 2)].silent and len(calls) == 1


def test_an_analyzer_keeps_its_history_only_when_asked():
    eng = AudioEngine(RATE)
    bus = Bus(1, RATE)
    eng.attach_bus("desk", bus)
    lst = eng.add_analyzer("kick", "desk", owner=DECK)
    assert not lst.chain.show_history
    for _ in range(10):
        bus.push(_signal(np.random.default_rng(0), BLOCK, 1))
        eng.step(DT)
    assert np.all(lst.chain.history()[0] == A.HIST_FLOOR)
    lst.chain.show_history = True
    for _ in range(10):
        bus.push(_signal(np.random.default_rng(0), BLOCK, 1))
        eng.step(DT)
    assert lst.chain.history()[0].max() > A.HIST_FLOOR


@pytest.mark.parametrize("shaper", SHAPERS, ids=lambda s: s.tag)
def test_every_shaper_runs_over_arrays_as_it_runs_on_one_band(shaper):
    """The pooled form of each transfer function, scratch and all, against
    bands.SHAPERS' scalar one, over a few seconds of varied input."""
    rng = np.random.default_rng(7)
    sc = np.zeros((5, len(SCRATCH)))
    st = [{} for _ in range(5)]
    ix = np.arange(5)
    for _ in range(300):
        x = rng.uniform(0, 2.5, 5)
        dt = rng.uniform(0.004, 0.05)
        y = VECTOR[shaper.tag](sc, ix, x, dt)
        want = [shaper.f(st[k], float(x[k]), dt) for k in range(5)]
        np.testing.assert_allclose(y, want, rtol=0, atol=NEAR)


def test_a_mix_and_a_single_tap_on_one_channel_share_its_transform(monkeypatch):
    eng = AudioEngine(RATE)
    bus = Bus(2, RATE)
    eng.attach_bus("desk", bus)
    eng.add_analyzer("kick", "desk", [1], owner=DECK)
    eng.add_analyzer("both", "desk", [[1, 1.0], [2, 0.5]], owner=DECK)
    calls = []
    rfft = np.fft.rfft
    monkeypatch.setattr(np.fft, "rfft", lambda x, *a, **k: calls.append(1) or rfft(x, *a, **k))
    bus.push(_signal(np.random.default_rng(2), BLOCK, 2))
    eng.step(DT)
    assert len(calls) == 2, "one transform a channel, whoever reads it"


def test_a_quiet_channel_a_tap_lifts_is_never_skipped():
    eng = AudioEngine(RATE)
    bus = Bus(2, RATE)
    eng.attach_bus("desk", bus)
    eng.add_analyzer("plain", "desk", [1], owner=DECK)
    eng.add_analyzer("lifted", "desk", [[2, 32.0]], owner=DECK)
    quiet = np.full((BLOCK, 2), 10 ** ((audio.SILENT_DB - 1) / 20))
    for _ in range(90):
        bus.push(quiet)
        eng.step(DT)
    assert eng.channels[("desk", 1)].silent, "under the floor as heard: skipped"
    assert not eng.channels[("desk", 2)].silent, "×32 lifts it over the floor: heard"
    lst = eng.analyzer("plain", DECK)
    lst.chain.trim = 12.0
    lst.chain.params[0].trim = 12.0                # +24 dB in all: heard again at once
    bus.push(quiet)
    eng.step(DT)
    assert not eng.channels[("desk", 1)].silent


def test_a_hot_reload_reaches_the_pool_listeners_and_channels():
    eng = AudioEngine(RATE)
    bus = Bus(1, RATE)
    eng.attach_bus("desk", bus)
    lst = eng.add_analyzer("kick", "desk", [1], owner=DECK)
    bus.push(_signal(np.random.default_rng(4), BLOCK, 1))
    eng.step(DT)
    got = {(type(o).__name__, mod) for o, mod, _cls in eng.targets()}
    assert {("Pool", "analyzer_pool"), ("Listener", "audio"), ("Analyzer", "analyzer"),
            ("Params", "bands"), ("Channel", "audio"), ("Analyser", "analysis")} <= got
    assert all(type(o).__name__ == cls for o, _m, cls in eng.targets())
    assert eng.pool._edits is not None
    eng.pool.on_reload()
    assert eng.pool._edits is None and lst.chain.n == 6
    eng.step(DT)                                   # gathered again, trackers kept
    assert eng.pool._edits is not None
