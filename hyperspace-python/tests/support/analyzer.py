"""Analyzer test helpers: the generated audio fixtures and a frame iterator."""

import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).parent.parent.parent
FIXTURES = Path(__file__).parent.parent / "fixtures"


@pytest.fixture(scope="module")
def fixture_wavs():
    # (all three: another worker may be generating them; each lands whole)
    if not all((FIXTURES / n).exists() for n in ("gate-prover.wav", "brickwalled.wav",
                                                 "sweep.wav")):
        subprocess.run(
            [sys.executable, str(ROOT / "tools" / "gen_test_audio.py"), "--out", str(FIXTURES)],
            check=True,
        )
    return FIXTURES


def frames(samples: np.ndarray, sr: float, fps: float):
    hop = round(sr / fps)
    for start in range(0, len(samples) - hop, hop):
        yield samples[start : start + hop], hop / sr
