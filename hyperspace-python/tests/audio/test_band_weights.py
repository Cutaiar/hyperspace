"""Where a band listens: edges, curves, bins."""

import numpy as np
import pytest

from hyperspace.analysis import FFT_SIZE, Analyser
from hyperspace.analyzer import CURVES, Analyzer, centre_q, edges
from hyperspace.bands import BANDS, default_params
from hyperspace.control import SCENES_DIR
from hyperspace.library import scene_doc, slug

SR = 48_000.0


def scene(name: str) -> dict:
    return scene_doc(SCENES_DIR / f"{slug(name)}.json")


def tone(freq: float, seconds: float = 0.2, sr: float = SR) -> np.ndarray:
    t = np.arange(int(sr * seconds)) / sr
    return 0.5 * np.sin(2 * np.pi * freq * t)


def test_edges_and_centre_q_invert_each_other():
    for b in BANDS:
        f, q = centre_q(b.lo, b.hi)
        lo, hi = edges(f, q)
        assert lo == pytest.approx(b.lo, rel=1e-12) and hi == pytest.approx(b.hi, rel=1e-12)
        assert f == pytest.approx(np.sqrt(lo * hi))          # log midpoint
        assert hi - lo == pytest.approx(f / q)              # Q = f / bandwidth
    a = Analyzer(Analyser())
    assert a.edges(0) == pytest.approx((20, 60), rel=1e-12)
    assert a.spec[0].edges() == a.edges(0)


def test_each_curve_has_its_shape_and_mean_one_weights():
    """Peak 1 at the centre; edges are the half-power points (zero for TRI);
    RECT is flat inside and nothing outside."""
    a = Analyzer(Analyser())
    f, q = 1000.0, 1.0
    lo, hi = edges(f, q)
    for k, cv in enumerate(CURVES):
        a.set_band(0, f=f, q=q, curve=cv.tag)
        w = a.band_curve(0, [lo, f, hi, f * 8, f / 8])
        assert w[1] == pytest.approx(1.0)
        if cv.tag == "rect":
            assert list(w[:3]) == [1, 1, 1] and list(w[3:]) == [0, 0]
        elif cv.tag == "tri":
            assert w[0] == pytest.approx(0) and w[2] == pytest.approx(0)
        else:
            assert w[0] == pytest.approx(0.5) and w[2] == pytest.approx(0.5)
            assert w[3] < 0.01 and w[4] < 0.01
        # the FFT-bin weights: mean 1 over the support, never negative
        assert a.spec[0].curve == k
        assert np.mean(a._w[0]) == pytest.approx(1.0)
        assert np.all(a._w[0] >= 0)
        full = a.weights(0)
        assert len(full) == FFT_SIZE // 2 and full.sum() == pytest.approx(len(a._w[0]))


def test_the_curves_read_an_edge_tone_in_their_order():
    """A tone at a band's edge counts fully under RECT, half under GAUSS /
    BUTTER and not at all under TRI."""
    levels = {}
    for cv in CURVES:
        an = Analyser()
        a = Analyzer(an, layout={"bands": [{"f": 1000, "q": 1, "curve": cv.tag}]})
        lo, _hi = a.edges(0)
        an.feed(tone(lo, seconds=0.1))
        a.step(1 / 60)
        levels[cv.tag] = a.env[0]
    assert levels["rect"] > levels["gauss"] > levels["tri"]
    assert levels["rect"] > levels["butter"] > levels["tri"]


def test_a_band_narrower_than_a_bin_reads_the_nearest_bin():
    a = Analyzer(Analyser(), layout={"bands": [{"f": 25, "q": 20, "curve": "TRI"}]})
    assert a._wlo[0] == a._whi[0] == round(25 / (SR / 2 / (FFT_SIZE // 2)))
    assert list(a._w[0]) == [1.0]


def test_band_bins_round_like_the_reference_and_skip_dc():
    an = Analyser(48_000.0)                   # nyquist 24 kHz over 2048 bins: 11.72 Hz a bin
    assert an.band_bins(60, 160) == (5, 14)   # floor(5.12), ceil(13.65)
    assert an.band_bins(0, 5) == (1, 2)       # never bin 0, never fewer than two
    assert an.band_bins(20_000, 30_000) == (1706, 2047)


def test_balanced_is_the_default_strip_on_the_reference_edges():
    """The Balanced scene file is the same numbers as `default_params`, and
    its layout is the six reference bands."""
    from hyperspace import analyzer as A

    doc = scene("Balanced")
    rows = A.scene_rows(doc["values"])
    table = default_params()
    assert sorted(rows) == list(range(6))
    keys = ("fn", "trim", "pre", "post", "atk", "dec", "thr", "exp", "trn")
    for i, p in enumerate(table):
        for key in keys:
            assert rows[i][key] == getattr(p, key), f"band {i} {key}: {rows[i][key]} vs {getattr(p, key)}"
    lay = doc["layout"]["bands"]
    assert [r["name"] for r in lay] == [b.id for b in BANDS]
    for r, b in zip(lay, BANDS, strict=True):
        f, q = centre_q(b.lo, b.hi)
        assert r["f"] == pytest.approx(f) and r["q"] == pytest.approx(q)
