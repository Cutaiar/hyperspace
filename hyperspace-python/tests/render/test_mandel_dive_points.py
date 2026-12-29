"""The Mandelbrot's dive points: every place the picker offers keeps its detail
to the deepest zoom, Snap lands on a point a dive can go into for ever, and both
write the file's own params and nothing saved of their own."""

from __future__ import annotations

import numpy as np
import pytest

from hyperspace import mandel as M
from hyperspace.fx import FxState, declare
from hyperspace.params import Registry

N = "mandel.1"
REPEATING = [p for p in M.DIVE_POINTS if p.name != "Classic seahorse"]


@pytest.fixture
def rig():
    """(the registry, the node's values) of one Mandelbrot node."""
    fx, reg = FxState(), Registry()
    declare(reg, fx, {N})
    return reg, fx.values[N]


def look(v: dict, zoom: float) -> tuple[float, float]:
    """(the share of the view that is inside, the spread of the counts outside)
    at `zoom` about the view's centre, by the perturbation twin."""
    q = complex(v["centre_x"], v["centre_y"])
    c, z0 = M.terms(q, v)
    ref = M.reference_orbit(complex(c), complex(z0), int(v["power"]), M.steps(v))
    off, s = M.offsets(32, 18, zoom), float(v["slice"])
    n, inside, _ = M.perturbed_counts(ref, (1.0 - s) * off, s * off, int(v["power"]),
                                      M.steps(v), dtype=np.complex128)
    return float(inside.mean()), float(np.ptp(n[~inside])) if (~inside).any() else 0.0


@pytest.mark.parametrize("point", M.DIVE_POINTS, ids=lambda p: p.name)
def test_picking_a_point_goes_there_and_the_picker_says_so(rig, point):
    reg, v = rig
    v.update(zoom=1e6, power=3, z0_x=0.2, pan_x=0.5, slice=0.4)
    i = 1 + M.DIVE_POINTS.index(point)
    reg[f"{N}.dive_at"].set(i)
    assert reg[f"{N}.dive_at"].value == i
    assert complex(v["centre_x"], v["centre_y"]) == point.at
    assert (v["zoom"], v["power"], v["z0_x"], v["pan_x"], v["iters"]) == (
        1.0, point.power, point.z0.real, 0.0, point.steps)
    assert v["slice"] == point.slice


@pytest.mark.parametrize("point", REPEATING, ids=lambda p: p.name)
def test_a_point_keeps_its_detail_to_the_deepest_zoom(rig, point):
    reg, v = rig
    reg[f"{N}.dive_at"].set(1 + M.DIVE_POINTS.index(point))
    for zoom in (1e5, 1e9, M.DEEPEST):
        inside, spread = look(v, zoom)
        assert inside < 0.1 and spread > 3.0, (zoom, inside, spread)


def test_free_moves_nothing_and_a_pan_off_a_point_reads_free(rig):
    reg, v = rig
    assert reg[f"{N}.dive_at"].value == 0
    reg[f"{N}.dive_at"].set(2)
    was = dict(v)
    reg[f"{N}.dive_at"].set(0)
    assert dict(v) == was
    v["centre_x"] += 1e-9
    assert reg[f"{N}.dive_at"].value == 0


VIEWS = {
    "the whole set": {},
    "the seahorse valley": {"centre_x": -0.75, "centre_y": 0.1, "zoom": 20.0},
    "a few digits of a spiral": {"centre_x": -0.761574, "centre_y": -0.0847596, "zoom": 1e3},
    "lost inside": {"zoom": 1e6},
    "deep in": {"centre_x": -0.743643887037151, "centre_y": 0.13182590420533,
                "zoom": 1e8, "iters": 4096.0},
    "a Julia set": {"slice": 1.0, "centre_x": 0.0},
    "a cubic": {"power": 3, "centre_x": 0.0, "centre_y": 0.6, "zoom": 3.0},
    "a tilt": {"slice": 0.5, "centre_x": 0.0, "centre_y": 0.6, "zoom": 3.0},
}


@pytest.mark.parametrize("view", VIEWS.values(), ids=VIEWS)
def test_snap_lands_where_a_dive_keeps_its_detail(rig, view):
    reg, v = rig
    v.update(view)
    zoom = v["zoom"]
    reg[f"{N}.dive_snap"].fire()
    assert v["zoom"] == zoom
    got = M.snap(v)
    assert got is not None and abs(got.by) > 1.0
    for deep in (max(zoom, 1e5), 1e9, 1e12):
        inside, spread = look(v, deep)
        assert inside < 0.2 and spread > 3.0, (deep, inside, spread)


def test_snap_stays_in_the_view_where_the_view_has_a_point():
    v = dict(FxState().values[N])
    v.update(VIEWS["a few digits of a spiral"])
    got = M.snap(v)
    off = abs(got.at - complex(v["centre_x"], v["centre_y"]))
    assert 0.0 < off < 0.5 * M.view_height(v["zoom"])


def test_snap_raises_steps_and_never_lowers_them(rig):
    reg, v = rig
    v.update(VIEWS["the seahorse valley"], iters=64.0)
    reg[f"{N}.dive_snap"].fire()
    assert 64 < v["iters"] <= M.SNAP_STEPS_MAX
    v.update(VIEWS["the seahorse valley"], iters=9000.0)
    reg[f"{N}.dive_snap"].fire()
    assert v["iters"] == 9000.0


def test_neither_is_saved_or_driven(rig):
    reg, _v = rig
    for key in M.EXTRAS:
        p = reg[f"{N}.{key}"]
        assert not p.persist and not p.modulatable
    assert not set(reg.snapshot()) & {f"{N}.{key}" for key in M.EXTRAS}


SETS = {
    "the Mandelbrot set": {},
    "a tilt": {"slice": 0.5, "c_x": -0.8, "c_y": 0.156},
    "z₀ off zero": {"z0_x": 0.4, "z0_y": 0.3},
    "a cubic Julia set": {"slice": 1.0, "power": 3, "c_x": 0.45, "c_y": 0.6},
    "the seventh power": {"power": 7},
}


@pytest.mark.parametrize("terms", SETS.values(), ids=SETS)
def test_next_goes_round_the_landmarks_of_the_set_as_it_is(rig, terms):
    reg, v = rig
    v.update(terms, zoom=1e6)
    seen = []
    for _ in range(3):
        reg[f"{N}.dive_next"].fire()
        seen.append((v["centre_x"], v["centre_y"]))
        assert v["zoom"] == 1e6 and all(v[k] == x for k, x in terms.items())
        for zoom in (1e6, 1e12):
            inside, spread = look(v, zoom)
            assert inside < 0.9 and spread > 3.0, (zoom, inside, spread)
    assert len(set(seen)) == 3


def test_next_comes_back_to_where_it_began(rig):
    reg, v = rig
    round_ = len(M.landmarks(v))
    reg[f"{N}.dive_next"].fire()
    first = (v["centre_x"], v["centre_y"])
    for _ in range(round_):
        reg[f"{N}.dive_next"].fire()
    assert (v["centre_x"], v["centre_y"]) == first
