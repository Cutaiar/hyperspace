"""The spectrum history and band curves the band editor draws."""

import numpy as np
import pytest

from hyperspace import analyzer as A
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer

SR = 48_000.0


def tone(freq: float, seconds: float = 0.2, sr: float = SR) -> np.ndarray:
    t = np.arange(int(sr * seconds)) / sr
    return 0.5 * np.sin(2 * np.pi * freq * t)


def test_the_history_keeps_the_last_seconds_as_log_columns_one_per_tick():
    an = Analyser()
    a = Analyzer(an)
    spec, freqs = a.history()
    assert spec.shape == (A.HIST_T, A.HIST_F) and freqs.shape == (A.HIST_F,)
    assert freqs[0] == A.HIST_LO and freqs[-1] == pytest.approx(SR / 2)
    ratio = freqs[1:] / freqs[:-1]
    assert np.allclose(ratio, ratio[0])         # log-spaced
    assert np.all(spec == A.HIST_FLOOR)         # nothing written yet
    an.feed(tone(1000.0))
    for _ in range(30):
        a.step(1 / 60)                          # one column per frame at 60 fps
    spec, _ = a.history()
    assert a._hw == 30
    written = spec[-30:]
    assert np.all(spec[:-30] == A.HIST_FLOOR)
    assert np.all(written.max(axis=1) > A.HIST_FLOOR)   # every column carries signal
    peak = freqs[int(np.argmax(written[-1]))]
    assert 950 < peak < 1050                    # the tone sits where it should
    assert written.max() <= 0.0                 # 1/N-normalised FFT: never above 0 dB
    a.step(0.05)                                # a long frame repeats its column
    assert a._hw == 33
    a.step(1 / 60)
    assert a._hw == 34
    assert a.history()[0].dtype == np.float32


def test_band_curve_draws_a_bands_weighting_on_the_history_axis():
    a = Analyzer(Analyser())
    _spec, freqs = a.history()
    for i in range(a.n):
        w = a.band_curve(i, freqs)
        assert w.shape == freqs.shape and w.max() == 1.0 and w.min() == 0.0
        lo, hi = a.edges(i)
        inside = (freqs >= lo) & (freqs <= hi)
        assert np.all(w[inside] == 1.0) and np.all(w[~inside] == 0.0)
