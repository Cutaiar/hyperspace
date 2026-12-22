"""How far a term may move with the picture kept (`mandel.Reach`): to the nearest wall with
Lock on, less the deeper the view with it off, a little of the work a read."""

from __future__ import annotations

import time
from types import SimpleNamespace as NS

import pytest

from hyperspace import mandel as M
from hyperspace.view import EffectState

SPEC = NS(params=[NS(key=k, lo=lo, hi=hi) for k, lo, hi in (
    ("c_x", -2.0, 2.0), ("c_y", -2.0, 2.0), ("z0_x", -2.0, 2.0), ("z0_y", -2.0, 2.0), ("slice", 0.0, 1.0))])


def view(name: str, zoom: float, lock: int) -> EffectState:
    """The view a dive point gives, at `zoom`."""
    pt = next(p for p in M.DIVE_POINTS if p.name == name)
    c = pt.c or -0.8 + 0.156j
    return EffectState(centre_x=pt.at.real, centre_y=pt.at.imag, zoom=zoom, z0_x=pt.z0.real, z0_y=pt.z0.imag,
                       c_x=c.real, c_y=c.imag, slice=pt.slice, power=pt.power, iters=float(pt.steps), lock=lock)


def read(v: EffectState, now: float = 0.0) -> dict:
    """The reading of `v` once a round is done."""
    got = {}
    for i in range(500):
        got = M.reading(SPEC, v, now + 1.0 + i / 60.0)
        if v.reach.work is None:
            break
    return got


@pytest.mark.parametrize("name", ["Seahorse spiral", "Julia S spiral", "Tilt spiral"])
def test_with_the_lock_off_a_range_shrinks_as_the_zoom_grows(name):
    spans = [read(view(name, z, 0))["spans"] for z in (1e3, 1e6, 1e9)]
    for key in spans[0]:
        for side in (0, 1):
            far = [s[key][side] for s in spans]
            if spans[-1][key][side + 2] == M.END:       # the param's own end: no room that way
                continue
            assert far[0] > 5 * far[1] > 25 * far[2] > 0.0, (key, side, far)
            assert spans[-1][key][side + 2] == M.DRIFT


def test_with_the_lock_on_a_range_does_not_shrink_with_the_zoom():
    near, deep = (read(view("Julia S spiral", z, 1))["spans"]["c_x"] for z in (1e4, 1e9))
    assert deep[1] > near[1] / 2 > 0.0
    assert read(view("Julia S spiral", 1e9, 0))["spans"]["c_x"][1] < 1e-6 * deep[1]


@pytest.mark.parametrize("name, key, side", [
    ("Julia S spiral", "c_x", 1), ("Julia flower rings", "c_x", 1), ("Julia flower rings", "c_y", 0),
    ("Tilt spiral", "slice", 1), ("Seahorse spiral", "z0_x", 0)])
def test_with_the_lock_on_a_range_stops_short_of_the_wall_and_near_it(name, key, side):
    """The lock follows its landmark all through the range, and has lost it at twice that."""
    v = view(name, 1e6, 1)
    span = read(v)["spans"][key]
    assert span[side + 2] == M.WALL
    mark, at, i = M.centred(v), M.terms_of(v), M.TERM_KEYS.index(key)

    def held(far: float) -> bool:
        b = (*at[:i], at[i] + (1 if side else -1) * far, *at[i + 1:])
        return M._kept(M.follow(mark, at, b), v) is not None
    assert held(span[side] * 0.5) and held(span[side] * 0.999)
    assert not held(span[side] * 1.8)


def test_a_term_the_slice_ignores_is_idle_with_its_drive_and_has_no_range():
    julia, mandel, tilt = (read(view(n, 1e4, 0)) for n in ("Julia S spiral", "Seahorse spiral", "Tilt spiral"))
    assert set(julia["idle"]) == {"z0_x", "z0_y", "z0_drive_x", "z0_drive_y"}
    assert set(mandel["idle"]) == {"c_x", "c_y", "c_drive_x", "c_drive_y"}
    assert tilt["idle"] == []
    assert set(julia["spans"]) == {"c_x", "c_y", "slice"}
    assert set(mandel["spans"]) == {"z0_x", "z0_y", "slice"}
    assert set(tilt["spans"]) == {"c_x", "c_y", "z0_x", "z0_y", "slice"}


def test_a_view_on_no_landmark_gives_an_estimate_and_says_so():
    v = view("Julia S spiral", 1e3, 0)
    v["centre_x"] += 0.21 * M.view_height(1e3)
    got = read(v)
    assert v.reach.rough and got["says"] == M.SAYS_ROUGH
    assert 0.0 < got["spans"]["c_x"][1] <= M.view_height(1e3)
    assert 0.0 < got["spans"]["slice"][0] <= 2 * M.view_height(1e3)


def test_a_view_at_rest_costs_no_more_work(monkeypatch):
    v = view("Tilt spiral", 1e6, 1)
    want = read(v)["spans"]
    monkeypatch.setattr(M, "_newton", lambda *a, **k: pytest.fail("solved for again"))
    assert M.reading(SPEC, v, 1000.0)["spans"] == want


def test_a_read_does_a_share_of_the_work(monkeypatch):
    """Rounds are spread over reads: one stops at the first solve past its time, and one straight after
    another, a second panel's, does none."""
    solves = []
    real = M._newton
    monkeypatch.setattr(M, "_newton", lambda *a, **k: (solves.append(1), real(*a, **k))[1])
    clock = iter(x * M.REACH_MS / 4e3 for x in range(10 ** 6))      # each look at the clock is a quarter of a share
    monkeypatch.setattr(M, "time", NS(perf_counter=lambda: next(clock)))
    v = view("Tilt spiral", 1e6, 1)
    M.reading(SPEC, v, 0.0)
    first = len(solves)
    assert 0 < first <= 8 and v.reach.work is not None
    M.reading(SPEC, v, M.REACH_APART / 2)
    assert len(solves) == first
    M.reading(SPEC, v, M.REACH_APART * 2)
    assert len(solves) > first


def test_a_jump_to_another_view_shows_no_range_of_the_last():
    v = view("Tilt spiral", 1.0, 1)
    assert read(v)["spans"]
    v["zoom"] = 1e8
    real, M.REACH_MS = M.REACH_MS, 0.0
    try:
        assert M.reading(SPEC, v, 1000.0)["spans"] == {}
    finally:
        M.REACH_MS = real
    v["slice"] = 0.501                      # moved a little: the last ones stay while it works
    read(v, 2000.0)
    v["slice"] = 0.502
    real, M.REACH_MS = M.REACH_MS, 0.0
    try:
        assert M.reading(SPEC, v, 3000.0)["spans"]
    finally:
        M.REACH_MS = real


def test_a_wall_stays_where_it_is_as_a_term_nears_it():
    v = view("Julia S spiral", 1e6, 1)
    far = read(v)["spans"]["c_x"][1]
    v["c_x"] += far / 2
    v.reach.next = 1e9                      # before the next round
    assert M.reading(SPEC, v, 0.0)["spans"]["c_x"][1] == pytest.approx(far / 2)


def test_the_read_leaves_the_lock_as_it_was():
    v = view("Julia S spiral", 1e6, 1)
    read(v)
    assert v.held is None


@pytest.mark.slow
def test_a_rounds_cost_is_bounded():
    """Wall time, on whatever machine runs it: a generous bound on the whole of the dearest round."""
    v = view("Off-centre whorl", 1e8, 1)
    t = time.perf_counter()
    read(v)
    assert time.perf_counter() - t < 1.5
