"""The Mandelbrot's lock: as a term of the set moves, a deep view stays on its
landmark, for a knob and for a performer alike, and what is saved is a view on it."""

from __future__ import annotations

import math

import numpy as np
import pytest

from hyperspace import fx as fxmod
from hyperspace import mandel as M
from hyperspace.fx import FxState, declare
from hyperspace.params import Registry

N = "mandel.1"
DT = 1.0 / 60.0
NAMES = [p.name for p in M.DIVE_POINTS]


class Rig:
    def __init__(self, point: str, zoom: float, lock: int = 1):
        self.fx, self.reg = FxState(), Registry()
        declare(self.reg, self.fx, {N})
        self.v = self.fx.values[N]
        self.v["on"] = True
        self.reg[f"{N}.lock"].set(lock)
        self.reg[f"{N}.dive_at"].set(1 + NAMES.index(point))
        self.reg[f"{N}.zoom"].set(zoom)
        self.fx.advance(DT)

    def frame(self, **pushes) -> None:
        """One frame, each push an LFO's or a hand's offset on a term, as a share of its range."""
        for key, x in pushes.items():
            self.reg[f"{N}.{key}"].modulate(x)
        self.reg.apply()
        self.fx.advance(DT)

    def base(self, *keys) -> tuple:
        return tuple(self.reg[f"{N}.{k}"].base for k in keys)

    def alive(self) -> bool:
        """Whether the picture drawn has detail: not all inside, not one flat count."""
        v = M.shown(self.v)
        q = complex(v["centre_x"], v["centre_y"])
        c, z0 = M.terms(q, v)
        ref = M.reference_orbit(complex(c), complex(z0), int(v["power"]), M.steps(v))
        off, s = M.offsets(16, 9, v["zoom"]), float(v["slice"])
        n, inside, _ = M.perturbed_counts(ref, (1.0 - s) * off, s * off, int(v["power"]),
                                          M.steps(v), dtype=np.complex128)
        return bool((~inside).any()) and float(np.ptp(n[~inside])) > 3.0


MOVES = [("Seven-armed star", "z0_x", 0.3), ("Seven-armed star", "slice", 0.3),
         ("Julia star", "c_x", 0.2), ("Julia star", "slice", -0.2),
         ("Power 3 branch", "slice", 0.2), ("Tilt star", "c_y", 0.2)]


@pytest.mark.parametrize("zoom", [1e6, 1e12])
@pytest.mark.parametrize("point, key, far", MOVES, ids=lambda x: str(x))
def test_a_deep_view_keeps_its_detail_as_a_term_moves(point, key, far, zoom):
    r = Rig(point, zoom)
    p = r.reg[f"{N}.{key}"]
    at = p.base
    for i in range(1, 31):
        p.set(at + far * i / 30)
        r.frame()
        if i % 10 == 0:
            assert r.alive(), i
    assert r.v["zoom"] == zoom and r.v[key] == pytest.approx(at + far)


@pytest.mark.parametrize("point, key, far", MOVES[:4], ids=lambda x: str(x))
def test_without_it_the_same_move_loses_the_picture(point, key, far):
    r = Rig(point, 1e12, lock=0)
    centre = r.base("centre_x", "centre_y")
    p = r.reg[f"{N}.{key}"]
    p.set(p.base + far)
    r.frame()
    assert r.base("centre_x", "centre_y") == centre
    assert not r.alive()


def test_a_term_put_back_puts_the_view_back():
    r = Rig("Seven-armed star", 1e9)
    was = complex(*r.base("centre_x", "centre_y"))
    p = r.reg[f"{N}.slice"]
    for x in (0.05, 0.1, 0.2, 0.1, 0.0):
        p.set(x)
        r.frame()
    assert abs(complex(*r.base("centre_x", "centre_y")) - was) < 1e-3 * M.view_height(1e9)


def test_a_big_step_lands_on_the_same_landmark_as_small_ones():
    v = dict(FxState().values[N], **dict(zip(("centre_x", "centre_y"), (
        M.DIVE_POINTS[1].at.real, M.DIVE_POINTS[1].at.imag), strict=True)), zoom=1e9)
    mark = M.centred(v)
    at = M.terms_of(v)
    one = M.follow(mark, at, (*at[:4], 0.1, at[5]))
    for i in range(100):
        mark = M.follow(mark, (*at[:4], 0.001 * i, at[5]), (*at[:4], 0.001 * (i + 1), at[5]))
    assert abs(one.at - mark.at) < 1e-12


def test_past_a_wall_the_view_cuts_to_another_landmark():
    """c walked into the main cardioid: the fixed point its Julia set winds round
    attracts there, so it is a landmark no more."""
    r = Rig("Julia flower rings", 1e8)
    p = r.reg[f"{N}.c_x"]
    at = p.base
    for i in range(1, 41):
        p.set(at + 0.2 * i / 40)
        r.frame()
    for _ in range(int(2 * M.HOLD_AGAIN / DT)):
        r.frame()
    assert r.alive()


def test_a_change_of_power_cuts_to_a_landmark_of_the_new_set():
    r = Rig("Seahorse spiral", 1e8)
    for power in (3, 5, 2):
        r.reg[f"{N}.power"].set(power)
        for _ in range(int(2 * M.HOLD_AGAIN / DT)):
            r.frame()
        assert r.alive(), power


@pytest.mark.parametrize("point, key", [("Seven-armed star", "slice"), ("Julia star", "c_x")])
def test_a_performer_rides_the_landmark_and_the_saved_view_stays(point, key):
    r = Rig(point, 1e9)
    keys = ("centre_x", "centre_y", key, "iters")
    saved = r.base(*keys)
    sign = -1.0 if saved[2] == 1.0 else 1.0
    for i in range(1, 41):
        r.frame(**{key: sign * 0.03 * (1.0 - math.cos(i / 5.0))})
        if i % 10 == 0:
            assert r.alive(), i
        assert r.base(*keys) == pytest.approx(saved, abs=1e-14)
    r.frame()
    assert M.shown(r.v) is r.v
    assert r.alive()


def test_a_knob_turned_under_a_performer_still_saves_a_view_on_the_landmark():
    r = Rig("Seven-armed star", 1e9)
    for i in range(1, 31):
        p = r.reg[f"{N}.slice"]
        if p._base is None:
            p.set(0.002 * i)
        else:
            p.nudge(0.002)
        r.frame(slice=0.03 * (1.0 + math.sin(i / 4.0)))
    assert r.base("slice")[0] > 0.01
    r.frame()
    r.frame()
    assert M.shown(r.v) is r.v and r.alive()


def test_a_centre_set_with_the_terms_is_left_where_it_was_put():
    """An undo or a load writes both at once."""
    r = Rig("Seven-armed star", 1e9)
    before = {k: r.reg[f"{N}.{k}"].base for k in ("centre_x", "centre_y", "slice")}
    r.reg[f"{N}.slice"].set(0.1)
    r.frame()
    assert r.v["centre_x"] != before["centre_x"]
    r.reg.restore({f"{N}.{k}": x for k, x in before.items()})
    r.frame()
    assert r.base(*before) == tuple(before.values())
    assert r.alive()


def test_the_whole_set_stays_where_it_is():
    r = Rig("Julia star", 1.0)
    was = r.base("centre_x", "centre_y")
    r.reg[f"{N}.c_x"].set(-0.5)
    r.frame()
    assert r.base("centre_x", "centre_y") == was


def test_a_pan_carries_on_while_a_term_moves():
    r = Rig("Seven-armed star", 1e6)
    r.reg[f"{N}.slice"].set(0.01)
    r.frame()
    held = r.v.held
    off = complex(*r.base("centre_x", "centre_y")) - held.mark.at
    r.reg[f"{N}.pan_x"].set(0.5)
    for i in range(30):
        r.reg[f"{N}.slice"].set(0.01 + 0.0005 * i)
        r.frame()
    now = complex(*r.base("centre_x", "centre_y")) - held.mark.at
    assert (now - off).real == pytest.approx(0.25 * M.view_height(1e6), rel=0.05)


def test_a_new_node_starts_with_it_on_and_an_older_file_loads_with_it_off():
    fx, reg = FxState(), Registry()
    declare(reg, fx, {N})
    assert reg[f"{N}.lock"].value == 1
    older = {f"{N}.zoom": 1e6, f"{N}.slice": 0.2, "acid.1.mix": 0.5}
    assert fxmod.unsaid(older) == {f"{N}.lock": 0}
    assert fxmod.unsaid({**older, f"{N}.lock": 1}) == {}
    assert fxmod.unsaid({"acid.1.mix": 0.5}) == {}
