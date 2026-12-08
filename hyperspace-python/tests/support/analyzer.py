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


# the analyzer a migrated loadable patch holds (`tools/migration/analyzernodes.py`)
DEFAULT = "analyzer"


def engine(ident: str = DEFAULT, *, sr: float = 48_000.0, chain=None, live: bool = False):
    """An audio engine running one analyzer, `ident`, on the ``audio`` source,
    held by a lane layer of its own that the engine takes as the deck on air
    (`AudioEngine.on_air`), so it is the one a desk controls — and its
    `audio.Listener` (its `owner` that layer). `chain` (an `analyzer.Analyzer`)
    stands in for the listener's own; `live` marks its lanes live without a
    source stepping it, so `lanes_of` reads them."""
    from hyperspace.audio import AudioEngine
    from hyperspace.routing_sources import LaneLayer

    eng = AudioEngine(sr)
    layer = LaneLayer()
    eng.on_air = lambda: layer
    lst = eng.add_analyzer(ident, "audio", owner=layer)
    if chain is not None:
        lst.chain, lst.an = chain, chain.an
        eng.analyzers_changed()
    lst.live = live
    return eng, lst


def feed(target, lanes, ident: str = DEFAULT) -> None:
    """`lanes` fed as analyzer `ident`'s, ``lane@<ident>``, as
    `AudioEngine.publish` feeds them: raw analyzer output (0 … CEIL) — a
    vector, an `Analyzer`, or a `Listener` — normalised by CEIL; None lets
    them go. `target` is a router or its sources."""
    from hyperspace.bands import CEIL

    src = getattr(target, "sources", target)
    chain = getattr(lanes, "chain", lanes)
    vec = getattr(chain, "lanes", chain)
    src.feed(f"lane@{ident}", None if vec is None else np.asarray(vec, dtype=float) / CEIL)
