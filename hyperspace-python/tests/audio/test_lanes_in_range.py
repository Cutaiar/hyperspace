# ruff: noqa: F811 — `fixture_wavs` is taken from support.analyzer as each test's argument
"""Every lane stays finite in [0, CEIL), quiet bands read 0, soft_ceil keeps loud louder."""

from pathlib import Path

import numpy as np
import pytest
from support.analyzer import fixture_wavs, frames, hold  # noqa: F401
from support.meta_controller import _pointed
from support.undo import boot

from hyperspace import bands
from hyperspace.analysis import Analyser
from hyperspace.analyzer import CURVES, Analyzer
from hyperspace.bands import CEIL
from hyperspace.offline import load_wav, run_wav
from hyperspace.routing import legacy_planedrive

FIXTURES = Path(__file__).parent.parent / "fixtures"


def settled(x: np.ndarray, t: np.ndarray) -> np.ndarray:
    return x[t >= 2.0]


@pytest.mark.parametrize("case", ["sixteen-bands-sweep", "gate-prover", "brickwalled", "sweep"])
def test_every_lane_stays_finite_and_below_the_ceiling(fixture_wavs, case):
    if case == "sixteen-bands-sweep":
        samples, sr = load_wav(fixture_wavs / "sweep.wav")
        an = Analyser(sr)
        a = Analyzer(an, layout={"bands": [
            {"f": 30 * 2 ** (k * 0.6), "q": 1.5, "curve": CURVES[k % 4].tag} for k in range(16)
        ]})
        assert a.n == 16 and len(a.lanes) == 16
        for chunk, dt in frames(samples, sr, 60):
            an.feed(chunk)
            lanes = a.step(dt)
            assert lanes.shape == (16,) and np.all(np.isfinite(lanes))
            assert lanes.min() >= 0 and lanes.max() < CEIL
        return
    r = run_wav(FIXTURES / f"{case}.wav")
    for key in ("inp", "out"):
        arr = r[key]
        assert np.all(np.isfinite(arr)), f"{case}:{key} has non-finite values"
        assert arr.min() >= 0, f"{case}:{key} went negative"
        assert arr.max() < bands.CEIL, f"{case}:{key} touched the asymptote"


def test_a_band_under_its_gate_reads_exactly_zero(fixture_wavs):
    """Driven bands move, empty bands sit at exactly zero."""
    r = run_wav(fixture_wavs / "gate-prover.wav")
    out = settled(r["out"], r["t"])
    assert out[:, 0].mean() > 0.5, "SUB must be driven by the 50 Hz tone"
    assert out[:, 4].mean() > 0.2, "UPR must be driven by the 3 kHz tone"
    for i, name in ((2, "MIDB"), (3, "MID"), (5, "AIR")):
        assert np.all(out[:, i] == 0.0), f"{name} must gate to exactly zero"
    # a gated band drives 0; the plane stops
    drive = np.array([legacy_planedrive(row) for row in out])
    for i in (2, 3, 5):
        plane = bands.BANDS[i].plane
        assert np.all(drive[:, plane] == 0.0)


def test_a_band_strip_value_moves_its_lane(tmp_path):
    """What a person sets on an analyzer node's band strip reaches it: more post-drive makes more lane."""
    tone = np.sin(2 * np.pi * 60.0 * np.arange(800) / 48_000.0).astype(np.float32)
    out = {}
    for at in (0.5, 1.5):
        x = _pointed(boot(tmp_path / f"home-{at}"))
        (lst,) = hold(x.one)
        post = x.one.reg["band.analyzer.0.post"]
        post.set(at)
        assert lst.chain.params[0].post == pytest.approx(at)
        for _ in range(40):
            lst.chain.an.feed(tone)
            lanes = lst.chain.step(1 / 60)
        out[at] = float(lanes[0])
    assert out[1.5] > out[0.5] > 0.0


def test_soft_ceil_is_the_identity_below_the_knee_and_rises_without_reaching_the_ceiling():
    xs = np.linspace(0, 30, 4000)
    ys = np.array([bands.soft_ceil(x, bands.KNEE, bands.CEIL) for x in xs])
    below = xs <= bands.KNEE
    np.testing.assert_array_equal(ys[below], xs[below])  # identity below the knee
    assert np.all(np.diff(ys) > 0), "must be strictly increasing"
    assert ys.max() < bands.CEIL, "asymptote is never reached"
