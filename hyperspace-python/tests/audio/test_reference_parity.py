# ruff: noqa: F811 — `fixture_wavs` is taken from support.analyzer as each test's argument
"""The legacy six-band layout against the frozen reference chain and the recorded traces."""

import json
from pathlib import Path

import numpy as np
import pytest
from legacy_chain import LegacyChain  # tests/legacy_chain.py — the frozen reference
from support.analyzer import fixture_wavs, frames  # noqa: F401

from hyperspace import analyzer_pool, bands
from hyperspace.analysis import FFT_SIZE, SMOOTHING, Analyser
from hyperspace.analyzer import Analyzer, legacy_layout
from hyperspace.bands import default_params
from hyperspace.offline import load_wav, run_wav

GOLDEN = Path(__file__).parent.parent / "golden"
FIXTURES = Path(__file__).parent.parent / "fixtures"


def settled(x: np.ndarray, t: np.ndarray) -> np.ndarray:
    return x[t >= 2.0]


# How far the analyzer may sit from the frozen reference chain, absolute, on
# inp and out. Measured over every case below: at most 6.3e-15 (inp and
# out), the trackers within 5e-15. The analyzer's arithmetic is numpy's over
# a band axis and its band power is linear, not a dB round trip, so the
# last bits differ and the chain's memory carries them on; the bound leaves
# room for another machine's libm, and a real change moves the lanes by
# many orders more (the regression test below).
PARITY_ATOL = 1e-12


def _drift(samples, sr, fps, dyn, frames_max=None, tweak=None) -> float:
    """The worst |reference − analyzer| over inp and out, legacy layout."""
    old_an, new_an = Analyser(sr), Analyser(sr)
    old = LegacyChain(old_an)
    new = Analyzer(new_an, default_params(), layout=legacy_layout())
    if tweak is not None:
        tweak(new)
    old.dyn = new.dyn = dyn
    worst = 0.0
    for k, (chunk, dt) in enumerate(frames(samples, sr, fps)):
        if frames_max is not None and k >= frames_max:
            break
        old_an.feed(chunk)
        new_an.feed(chunk)
        old.step(dt)
        lanes = new.step(dt)
        assert lanes is new.lanes and lanes is new.out
        worst = max(worst, float(np.abs(old.inp - new.inp).max()),
                    float(np.abs(old.out - new.out).max()))
    return worst


@pytest.mark.slow
@pytest.mark.parametrize("clip,fps,dyn", [
    ("gate-prover", 60, 1.0), ("brickwalled", 60, 1.0), ("sweep", 60, 1.0),
    ("brickwalled", 120, 0.0),
])
def test_the_legacy_layout_moves_like_the_reference_chain_within_the_parity_tolerance(
        fixture_wavs, clip, fps, dyn):
    """Legacy 6 follows the reference chain frame for frame: inp and out
    within PARITY_ATOL of it, on every frame of every golden clip."""
    samples, sr = load_wav(fixture_wavs / f"{clip}.wav")
    assert _drift(samples, sr, fps, dyn) <= PARITY_ATOL


def _off_by_one_bin(a: Analyzer) -> None:
    a._wlo[2] += 1                      # MIDB's support starts a bin high
    a._w[2] = a._w[2][1:]
    a._W = None


def _coefficient(monkeypatch):
    def tweak(_a):
        monkeypatch.setattr(analyzer_pool, "COUPLE", bands.COUPLE * 1.001)
    return tweak


@pytest.mark.parametrize("regression", ["band off by one bin", "coupling 0.1% off"])
def test_the_parity_tolerance_still_catches_a_real_regression(fixture_wavs, monkeypatch,
                                                              regression):
    """A band reading one bin off, or one coefficient a thousandth off,
    drifts from the reference by orders of magnitude more than PARITY_ATOL
    within a few seconds of the brickwalled clip."""
    samples, sr = load_wav(fixture_wavs / "brickwalled.wav")
    tweak = _off_by_one_bin if regression == "band off by one bin" else _coefficient(monkeypatch)
    assert _drift(samples, sr, 60, 1.0, frames_max=240) <= PARITY_ATOL
    assert _drift(samples, sr, 60, 1.0, frames_max=240, tweak=tweak) > 1e3 * PARITY_ATOL


@pytest.mark.parametrize("case", ["gate-prover-means", "brickwalled-sd-dyn1", "brickwalled-sd-dyn0"])
def test_the_legacy_layout_stays_close_to_the_recorded_reference_traces(fixture_wavs, case):
    """Settled means on gate-prover within 0.30 (gated bands exactly 0) and
    settled per-band sd on brickwalled within 0.08, at both dyn settings."""
    if case == "gate-prover-means":
        rows = [json.loads(line)
                for line in (GOLDEN / "audio" / "gate-prover-default.jsonl").read_text().splitlines()]
        ref = np.asarray(rows)
        ref_out = ref[ref[:, 1] >= 2.0][:, 8:14]  # settled, out channels
        r = run_wav(FIXTURES / "gate-prover.wav")
        ours = settled(r["out"], r["t"])
        for i in range(6):
            ref_m, our_m = ref_out[:, i].mean(), ours[:, i].mean()
            if ref_m == 0.0:
                assert our_m == 0.0, f"band {i}: reference gated, ours did not"
            else:
                assert abs(our_m - ref_m) < 0.30, f"band {i}: mean {our_m:.3f} vs reference {ref_m:.3f}"
        return
    trace, dyn = (("brickwalled-default.jsonl", 1.0) if case == "brickwalled-sd-dyn1"
                  else ("brickwalled-dyn0.jsonl", 0.0))
    rows = np.asarray(
        [json.loads(line) for line in (GOLDEN / "audio" / trace).read_text().splitlines()]
    )
    ref_sd = rows[rows[:, 1] >= 2.0][:, 8:14].std(axis=0)
    r = run_wav(fixture_wavs / "brickwalled.wav", fps=120, dyn=dyn)
    our_sd = settled(r["out"], r["t"]).std(axis=0)
    for i, band in enumerate(bands.BANDS):
        assert abs(our_sd[i] - ref_sd[i]) < 0.08, (
            f"{trace} {band.id}: sd {our_sd[i]:.3f} vs reference {ref_sd[i]:.3f}"
        )


def test_the_front_end_peaks_a_tone_in_its_bin_and_smooths_by_the_reference_constant():
    an = Analyser(48_000.0)
    tone = np.sin(2 * np.pi * 1000 * np.arange(FFT_SIZE) / 48_000.0)
    an.feed(tone)
    first = an.float_frequency_data()
    assert first.shape == (FFT_SIZE // 2,)
    assert int(np.argmax(first)) == round(1000 * FFT_SIZE / 48_000)   # bin 85
    assert first[1000] < first.max() - 60, "a Blackman window: the far bins sit far below"
    second = an.float_frequency_data()
    # s1 = (1 − τ)·|X|, s2 = τ·s1 + (1 − τ)·|X| — the ratio is the smoothing constant's
    assert second.max() - first.max() == pytest.approx(20 * np.log10(1 + SMOOTHING), abs=1e-9)
    assert SMOOTHING == 0.15
