# ruff: noqa: F811 — `fixture_wavs` is taken from support.analyzer as each test's argument
"""The legacy six-band layout against the frozen reference chain and the recorded traces."""

import json
from pathlib import Path

import numpy as np
import pytest
from legacy_chain import LegacyChain  # tests/legacy_chain.py — the frozen reference
from support.analyzer import fixture_wavs, frames  # noqa: F401

from hyperspace import bands
from hyperspace.analysis import FFT_SIZE, SMOOTHING, Analyser
from hyperspace.analyzer import Analyzer, legacy_layout
from hyperspace.bands import default_params
from hyperspace.offline import load_wav, run_wav

GOLDEN = Path(__file__).parent.parent / "golden"
FIXTURES = Path(__file__).parent.parent / "fixtures"


def settled(x: np.ndarray, t: np.ndarray) -> np.ndarray:
    return x[t >= 2.0]


@pytest.mark.slow
@pytest.mark.parametrize("clip,fps,dyn", [
    ("gate-prover", 60, 1.0), ("brickwalled", 60, 1.0), ("sweep", 60, 1.0),
    ("brickwalled", 120, 0.0),
])
def test_the_legacy_layout_moves_bit_for_bit_like_the_reference_chain(fixture_wavs, clip, fps, dyn):
    """Legacy 6 reproduces the reference chain frame for frame — inp and out
    array_equal, no tolerance."""
    samples, sr = load_wav(fixture_wavs / f"{clip}.wav")
    old_an, new_an = Analyser(sr), Analyser(sr)
    old = LegacyChain(old_an)
    new = Analyzer(new_an, default_params(), layout=legacy_layout())
    old.dyn = new.dyn = dyn
    for chunk, dt in frames(samples, sr, fps):
        old_an.feed(chunk)
        new_an.feed(chunk)
        old.step(dt)
        lanes = new.step(dt)
        assert lanes is new.lanes and lanes is new.out
        assert np.array_equal(old.inp, new.inp)
        assert np.array_equal(old.out, new.out)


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
