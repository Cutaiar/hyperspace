# ruff: noqa: F811 — `fixture_wavs` is taken from support.analyzer as each test's argument
"""AUTO and MANUAL normalisation per band."""

import importlib.util
import itertools
from pathlib import Path

import pytest
from support.analyzer import fixture_wavs  # noqa: F401

from hyperspace import analyzer as A
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.control import SCENES_DIR
from hyperspace.library import scene_doc, slug
from hyperspace.offline import load_wav

ROOT = Path(__file__).resolve().parents[2]


def scene(name: str) -> dict:
    return scene_doc(SCENES_DIR / f"{slug(name)}.json")


@pytest.mark.slow
def test_a_manual_band_takes_its_trim_as_a_plain_monotonic_gain(fixture_wavs):
    """Every band of the brickwalled master, settled, trim swept 0 to -20 dB
    in 2 dB steps: `out` never rises, and a 20 dB cut is felt."""
    spec = importlib.util.spec_from_file_location("trim_sweep", ROOT / "tools" / "trim_sweep.py")
    ts = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ts)
    samples, sr = load_wav(fixture_wavs / "brickwalled.wav")
    for band in range(6):
        outs = [ts.settled_out(samples, sr, band, float(t), manual=True)
                for t in range(0, -22, -2)]
        assert all(b <= a + 1e-9 for a, b in itertools.pairwise(outs)), (band, outs)
        assert outs[-1] < outs[0] - 0.2, (band, outs)


def test_auto_is_the_default_and_a_scene_without_norm_lands_auto():
    a = Analyzer(Analyser())
    assert all(P.norm == 0 for P in a.params)
    a.params[2].norm = 1
    a.apply_scene(scene("Balanced")["values"])
    assert all(P.norm == 0 for P in a.params)
    assert A.scene_strip({}, 2)["band.1.norm"] == 0
    a.apply_scene_band(3, {"norm": 1.0})
    assert a.params[3].norm == 1 and isinstance(a.params[3].norm, int)
