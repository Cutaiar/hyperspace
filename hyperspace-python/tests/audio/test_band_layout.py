# ruff: noqa: F811 — `fixture_wavs` is taken from support.analyzer as each test's argument
"""The band layout: save and load, add, remove, move, retune, coupling order, curve tags
and the saved indices."""

import numpy as np
import pytest
from support.analyzer import fixture_wavs, frames  # noqa: F401

from hyperspace import analyzer as A
from hyperspace.analysis import Analyser
from hyperspace.analyzer import CURVES, RECT, Analyzer, curve_index, legacy_layout
from hyperspace.bands import BANDS, NORMS, SHAPERS, Params, default_params
from hyperspace.offline import load_wav


def test_a_layout_round_trips_and_a_bad_one_is_refused():
    a = Analyzer(Analyser())
    lay = a.layout()
    assert [r["name"] for r in lay["bands"]] == [b.id for b in BANDS]
    assert all(r["curve"] == "rect" for r in lay["bands"])
    a.set_band(1, curve="gauss", name=None)     # tags are case-insensitive
    a.add_band(f=3000, q=2, curve="TRI")
    lay = a.layout()
    assert "name" not in lay["bands"][1] and lay["bands"][1]["curve"] == "gauss"
    b = Analyzer(Analyser(), layout=lay)
    assert b.layout() == lay and b.n == 7 and b.band_names == a.band_names
    for i in range(b.n):
        assert (b._wlo[i], b._whi[i]) == (a._wlo[i], a._whi[i])
        assert np.array_equal(b._w[i], a._w[i])
    for bad in ({"bands": []}, {"bands": [{"f": 100, "q": 1}] * 17}):
        with pytest.raises(ValueError):
            Analyzer(Analyser(), layout=bad)
    with pytest.raises(ValueError):
        Analyzer(Analyser(), default_params(), layout={"bands": [{"f": 100, "q": 1}]})


def test_apply_layout_keeps_trackers_and_strips_of_bands_that_keep_their_index():
    a = Analyzer(Analyser())
    a.env[:] = 0.4
    a.params[3].pre = 2.5
    a.apply_layout({"bands": [{"f": 100, "q": 1}, {"f": 400, "q": 1}, {"f": 1600, "q": 1},
                              {"f": 6400, "q": 1}, {"f": 12800, "q": 2}]})
    assert a.n == 5 and np.all(a.env == 0.4) and a.params[3].pre == 2.5
    assert a.band_names == ["100 Hz", "400 Hz", "1.6 kHz", "6.4 kHz", "12.8 kHz"]
    a.apply_layout({"bands": [{"f": 100, "q": 1}] * 7})
    assert a.n == 7 and a.env[6] == 0.0 and a.params[6].pre == 1
    fresh = [Params(0, 0, 1, 1, .01, .1, .1, .5, .5) for _ in range(2)]
    a.st[0]["h"] = 1.0
    a.apply_layout({"bands": [{"f": 100, "q": 1}, {"f": 200, "q": 1}]}, params=fresh)
    assert a.params == fresh and a.st == [{}, {}]


def test_adding_removing_and_moving_bands_leaves_every_other_band_alone():
    a = Analyzer(Analyser())
    a.env[:] = np.arange(6) / 10
    v = a.layout_version
    i = a.add_band()                            # widest gap: between UPR and AIR
    assert a.n == 7 and i == 5 and a.layout_version == v + 1
    assert 2190 < a.spec[5].f < 7484 and a.spec[5].curve == RECT
    assert a.params[5] == Params(0, 0, 1, 1, 0.050, 0.300, 0.075, 0.80, 0.22)
    assert a.env[5] == 0.0 and a.env[6] == 0.5   # AIR's tracker moved with it
    assert a.band_names[6] == "air" and a.st[6] == {}
    assert a._next[4] == 5 and a._next[5] == 6

    a.remove_band(5)
    assert a.n == 6 and list(a.env) == list(np.arange(6) / 10)
    assert a.band_names == [b.id for b in BANDS]

    a.move_band(0, 5)                           # SUB to the end of the strip
    assert a.band_names[-1] == "sub" and a.env[-1] == 0.0 and a.env[0] == 0.1
    assert a._next[5] == 0                      # SUB still couples to BASS (now index 0)
    assert a._next[4] == 4                      # AIR (now index 4) couples to itself

    for _ in range(6, A.N_MAX):
        a.add_band()
    assert a.n == A.N_MAX
    with pytest.raises(ValueError):
        a.add_band()
    while a.n > 1:
        a.remove_band(0)
    with pytest.raises(ValueError):
        a.remove_band(0)


def test_retuning_a_band_keeps_its_trackers_and_recomputes_the_coupling():
    a = Analyzer(Analyser())
    a.env[:] = 0.7
    v = a.layout_version
    a.set_band(2, f=9000.0)                     # MIDB jumps above AIR
    assert np.all(a.env == 0.7) and a.layout_version == v
    assert a.band_names[2] == "midb"            # explicit names stay
    a.set_band(2, name=None)
    assert a.band_names[2] == "9.0 kHz"         # anonymous bands read their centre
    # coupling follows frequency order: … UPR → AIR (7.5k) → MIDB (9k) → itself
    assert a._next[4] == 5 and a._next[5] == 2 and a._next[2] == 2
    assert a._next[1] == 3 and a._next[3] == 4      # BASS → MID → UPR, MIDB skipped


def test_the_lanes_do_not_depend_on_the_strip_order(fixture_wavs):
    """Legacy 6 reversed in the strip gives the legacy lanes reversed —
    coupling reads by frequency order, not by index."""
    samples, sr = load_wav(fixture_wavs / "brickwalled.wav")
    lay = legacy_layout()
    rev = {"bands": list(reversed(lay["bands"]))}
    an1, an2 = Analyser(sr), Analyser(sr)
    fwd = Analyzer(an1, default_params(), layout=lay)
    bwd = Analyzer(an2, list(reversed(default_params())), layout=rev)
    for k, (chunk, dt) in enumerate(frames(samples, sr, 60)):
        if k > 240:
            break
        an1.feed(chunk)
        an2.feed(chunk)
        fwd.step(dt)
        bwd.step(dt)
        assert np.array_equal(fwd.out, bwd.out[::-1])
        assert np.array_equal(fwd.inp, bwd.inp[::-1])


def test_a_curve_reads_from_any_case_tag_a_curve_or_an_index_and_refuses_one_out_of_range():
    rect = CURVES.index(next(c for c in CURVES if c.tag == "rect"))
    for c in ("RECT", "rect", "Rect", CURVES[rect], rect):
        assert curve_index(c) == rect
    for i, cv in enumerate(CURVES):
        assert curve_index(cv.tag.upper()) == curve_index(cv) == curve_index(i) == i
    for bad in (len(CURVES), len(CURVES) + 5, -1):
        with pytest.raises(ValueError):
            curve_index(bad)
    # a name is shown as stored; an unnamed band reads its centre
    a = Analyzer(Analyser(), layout={"bands": [
        {"f": 440, "q": 1, "name": "Kick DRUM"}, {"f": 440, "q": 1}, {"f": 2500, "q": 1}]})
    assert a.spec[0].label == "Kick DRUM" and a.band_names[0] == "Kick DRUM"
    assert a.spec[1].label == "440 Hz" and a.band_names[1] == "440 Hz"
    assert a.spec[2].label == "2.5 kHz" and a.band_names[2] == "2.5 kHz"
    assert Analyzer(Analyser(), layout={"bands": [{"f": 440, "q": 1, "curve": "RECT"}]}).spec[0].curve == rect


def test_the_shaper_curve_and_norm_indices_keep_their_meaning():
    assert [s.tag for s in SHAPERS] == [
        "lin", "sqrt", "sq", "cube", "curv", "gate", "inv", "hold", "stac", "chop",
        "trem", "s&h", "slew", "sprg"]
    assert [c.tag for c in CURVES] == ["rect", "tri", "gauss", "butter"]
    assert NORMS == ["auto", "manual"]
