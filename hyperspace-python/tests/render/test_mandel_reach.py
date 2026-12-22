"""How far a term may move with the picture kept (`mandel.Reach`): to the nearest wall with
Lock on, less the deeper the view with it off, measured only once the view has rested."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest

from hyperspace import mandel as M
from hyperspace import mandelnative
from hyperspace.view import EffectState

SPEC = NS(params=[NS(key=k, lo=lo, hi=hi) for k, lo, hi in (
    ("c_x", -2.0, 2.0), ("c_y", -2.0, 2.0), ("z0_x", -2.0, 2.0), ("z0_y", -2.0, 2.0), ("slice", 0.0, 1.0))])
FRAME = 1.0 / 60.0


def view(name: str, zoom: float, lock: int) -> EffectState:
    """The view a dive point gives, at `zoom`."""
    pt = next(p for p in M.DIVE_POINTS if p.name == name)
    c = pt.c or -0.8 + 0.156j
    return EffectState(centre_x=pt.at.real, centre_y=pt.at.imag, zoom=zoom, z0_x=pt.z0.real, z0_y=pt.z0.imag,
                       c_x=c.real, c_y=c.imag, slice=pt.slice, power=pt.power, iters=float(pt.steps), lock=lock)


class Clock:
    """Reads of one node's strip, a frame apart."""

    def __init__(self, v: EffectState):
        self.v, self.now = v, 100.0

    def read(self) -> dict:
        self.now += FRAME
        return M.reading(SPEC, self.v, self.now)

    def rest(self) -> dict:
        """Read until the view is measured whole."""
        for _ in range(2000):
            got = self.read()
            if self.v.reach.done == self.v.reach.seen:
                return got
        raise AssertionError("never measured")


def read(v: EffectState) -> dict:
    return Clock(v).rest()


def far(v: EffectState, got: dict, key: str, side: int) -> float:
    """How far `key` may go down (0) or up (1)."""
    return abs(got["spans"][key][side] - v[key])


@pytest.fixture()
def solves(monkeypatch):
    """Every point solved for, and every step of the search for the view's landmark."""
    out = []
    real, look = M._newton, M._centred
    monkeypatch.setattr(M, "_newton", lambda *a, **k: (out.append("solve"), real(*a, **k))[1])
    monkeypatch.setattr(M, "_centred", lambda v: (out.append("look"), look(v))[1])
    march = mandelnative.march
    monkeypatch.setattr(mandelnative, "march", lambda *a: (out.append("march"), march(*a))[1])
    return out


@pytest.mark.parametrize("name", ["Seahorse spiral", "Julia S spiral", "Tilt spiral"])
def test_with_the_lock_off_a_range_shrinks_as_the_zoom_grows(name):
    views = [view(name, z, 0) for z in (1e3, 1e6, 1e9)]
    got = [read(v) for v in views]
    for key in got[0]["spans"]:
        for side in (0, 1):
            if got[-1]["spans"][key][side + 2] == M.END:        # the param's own end: no room that way
                continue
            a, b, c = (far(v, g, key, side) for v, g in zip(views, got, strict=True))
            assert a > 5 * b > 25 * c > 0.0, (key, side)
            assert got[-1]["spans"][key][side + 2] == M.DRIFT


def test_with_the_lock_on_a_range_does_not_shrink_with_the_zoom():
    a, b, free = view("Julia S spiral", 1e4, 1), view("Julia S spiral", 1e9, 1), view("Julia S spiral", 1e9, 0)
    near, deep = far(a, read(a), "c_x", 1), far(b, read(b), "c_x", 1)
    assert deep > near / 2 > 0.0
    assert far(free, read(free), "c_x", 1) < 1e-6 * deep


@pytest.mark.parametrize("name, key, side", [
    ("Julia S spiral", "c_x", 1), ("Julia flower rings", "c_x", 1), ("Julia flower rings", "c_y", 0),
    ("Tilt spiral", "slice", 1), ("Seahorse spiral", "z0_x", 0)])
def test_with_the_lock_on_a_range_stops_short_of_the_wall_and_near_it(name, key, side):
    """The lock follows its landmark all through the range, and has lost it well inside three times as far."""
    v = view(name, 1e6, 1)
    got = read(v)
    assert got["spans"][key][side + 2] == M.WALL
    mark, at, i, reach = M.centred(v), M.terms_of(v), M.TERM_KEYS.index(key), far(v, got, key, side)

    def held(share: float) -> bool:
        b = (*at[:i], at[i] + (1 if side else -1) * share * reach, *at[i + 1:])
        return M._kept(M.follow(mark, at, b), v) is not None
    assert held(0.5) and held(0.999)
    assert not held(2.6)


def test_a_term_the_slice_ignores_is_idle_with_its_drive_and_has_no_range():
    julia, mandel, tilt = (read(view(n, 1e4, 0)) for n in ("Julia S spiral", "Seahorse spiral", "Tilt spiral"))
    assert set(julia["idle"]) == {"z0_x", "z0_y", "z0_drive_x", "z0_drive_y"}
    assert set(mandel["idle"]) == {"c_x", "c_y", "c_drive_x", "c_drive_y"}
    assert tilt["idle"] == []
    assert set(julia["spans"]) == {"c_x", "c_y", "slice"}
    assert set(mandel["spans"]) == {"z0_x", "z0_y", "slice"}
    assert set(tilt["spans"]) == {"c_x", "c_y", "z0_x", "z0_y", "slice"}


def test_a_view_on_no_landmark_has_no_range_and_says_so():
    v = view("Julia S spiral", 1e3, 0)
    v["centre_x"] += 0.21 * M.view_height(1e3)
    got = read(v)
    assert got["spans"] == {} and got["says"] == M.SAYS_ROUGH


def test_nothing_is_measured_until_the_view_has_rested(solves):
    c = Clock(view("Tilt spiral", 1e6, 1))
    for _ in range(int(M.REACH_REST / FRAME) - 1):
        c.read()
    assert solves == []
    c.rest()
    assert solves


@pytest.mark.parametrize("key, step", [("c_x", 1e-5), ("zoom", 1e5), ("centre_x", 1e-9), ("iters", 1.0)])
def test_nothing_is_measured_while_a_base_moves(solves, key, step):
    c = Clock(view("Tilt spiral", 1e6, 1))
    c.rest()
    solves.clear()
    for _ in range(120):
        c.v[key] += step
        c.read()
    assert solves == []


def test_a_view_at_rest_is_measured_once(solves):
    c = Clock(view("Tilt spiral", 1e6, 1))
    want = c.rest()["spans"]
    solves.clear()
    assert all(c.read()["spans"] == want for _ in range(200)) and solves == []


def test_a_round_is_spread_over_reads_and_dropped_when_it_is_overtaken(solves, monkeypatch):
    monkeypatch.setattr(mandelnative, "LIB", None)      # compiled, a round is one call
    clock = iter(x * M.REACH_MS / 4e3 for x in range(10 ** 6))      # each look at the clock is a quarter of a share
    monkeypatch.setattr(M, "time", NS(perf_counter=lambda: next(clock)))
    c = Clock(view("Tilt spiral", 1e6, 1))
    while c.v.reach is None or c.v.reach.work is None:
        c.read()
    before = len(solves)
    c.read()
    assert 0 < len(solves) - before <= 8
    M.reading(SPEC, c.v, c.now + M.REACH_APART / 2)     # a second panel's read, straight after
    after = len(solves)
    c.v["c_x"] += 1e-4
    c.read()
    assert c.v.reach.work is None and len(solves) == after


def test_a_turned_term_keeps_its_own_ends_and_the_others_go_until_it_rests():
    c = Clock(view("Tilt spiral", 1e6, 0))
    whole = c.rest()["spans"]
    c.v["c_x"] += (whole["c_x"][1] - c.v["c_x"]) / 2
    assert c.read()["spans"] == {"c_x": whole["c_x"]}
    c.v["c_y"] += 1e-9                              # two at once, as a square's drag: neither is known
    assert c.read()["spans"] == {}


def test_the_lock_moving_the_centre_after_a_term_keeps_that_terms_ends():
    c = Clock(view("Julia S spiral", 1e6, 1))
    whole = c.rest()["spans"]
    c.v["c_x"] += 0.01
    c.v["centre_x"] += 0.003
    assert c.read()["spans"] == {"c_x": whole["c_x"]}


def test_a_dive_under_the_lock_keeps_the_ranges_without_measuring_again(solves):
    c = Clock(view("Julia S spiral", 1e4, 1))
    want = c.rest()["spans"]
    solves.clear()
    for _ in range(60):
        c.v["zoom"] *= 1.2
        assert c.read()["spans"] == want
    c.rest()
    assert solves == []


def test_a_landmark_the_steps_cannot_take_to_the_deepest_zoom_is_measured_for_each(monkeypatch):
    monkeypatch.setattr(M, "SNAP_STEPS_MAX", 300)
    v = view("Julia flower rings", 1e4, 1)
    v["iters"] = 1500.0
    c = Clock(v)
    assert c.rest()["spans"] and not c.v.reach.spans["c_x"].deep
    c.v["zoom"] *= 1.5
    assert c.read()["spans"] == {}


def test_with_the_lock_off_a_dive_hides_the_ranges():
    c = Clock(view("Julia S spiral", 1e4, 0))
    assert c.rest()["spans"]
    c.v["zoom"] *= 1.01
    assert c.read()["spans"] == {}


def test_the_read_leaves_the_lock_as_it_was():
    v = view("Julia S spiral", 1e6, 1)
    read(v)
    assert v.held is None
