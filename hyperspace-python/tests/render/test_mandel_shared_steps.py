"""The steps a whole view takes alike are taken once (`mandel.shared_steps`), and the picture is
the one every pixel makes by itself."""

from __future__ import annotations

import math

import numpy as np
import pytest

from hyperspace import mandel as M

from ._13 import SEA, H, Rig, W, counts, mismatch, values

DEEP = {"centre_x": SEA.real, "centre_y": SEA.imag, "iters": 1500.0}
FAR = {"centre_x": -1.249533148609757, "centre_y": 0.02314335790183413, "zoom": 1e13, "iters": 2545.0}
JULIA = {"slice": 1.0, "centre_x": 0.1, "centre_y": 0.2, "c_x": -0.8, "c_y": 0.156, "zoom": 1e6, "iters": 1500.0}
INSIDE = {"centre_x": -0.1, "centre_y": 0.1, "zoom": 1e8, "iters": 2000.0}


def truth(view: dict) -> np.ndarray:
    """The view's counts with δ in float64 and no step shared."""
    v = values(**view)
    p, it, s = int(v["power"]), M.steps(v), float(v["slice"])
    ref = M.reference_orbit(*M.terms(complex(v["centre_x"], v["centre_y"]), v), p, it)
    dq = M.offsets(W, H, v["zoom"])
    n, inside, _ = M.perturbed_counts(ref, (1 - s) * dq, s * dq, p, it, dtype=np.complex128,
                                      periodic_eps=M.view_height(v["zoom"]) / H * M.PERIOD_EPS,
                                      settle=bool(v["interior"]))
    return n if v["interior"] else counts(n, inside)


@pytest.fixture
def both(ctx, monkeypatch):
    """The counts with the shared steps, without them, and how many there were."""
    r = Rig(ctx)
    r.v["lock"] = 0            # it moves the view as a term moves
    M.gl_of(r.chain).keep = False

    def go(**view):
        got = r.steps(**view)
        shared = r.stats["shared"]
        with monkeypatch.context() as m:
            m.setattr(M, "shared_steps", lambda ref, grow, p, iters, *_: M.Head(
                a=complex(grow[0]), a_saved=complex(grow[0]), est=float(iters)))
            want = r.steps(**view)
            assert r.stats["shared"] == 0
        return got, want, shared
    yield go
    r.release()


@pytest.mark.parametrize(("view", "least"), [
    (dict(DEEP, zoom=3e4), 0), (dict(DEEP, zoom=1e8), 10), (dict(DEEP, zoom=1e13), 300),
    (dict(DEEP, zoom=1e8, interior=1), 10), (dict(DEEP, zoom=1e8, slice=0.2), 10),
    (dict(DEEP, zoom=1e6, z0_x=0.02), 0), (JULIA, 0),
    (dict(FAR, z0_y=0.15), 140), (dict(FAR, z0_x=0.106, z0_y=0.106, interior=1), 600),
    (dict(INSIDE, interior=1), 10), (dict(INSIDE, skip=1), 10),
    ({"centre_x": 0.3, "centre_y": 0.5, "zoom": 1e8, "iters": 2000.0, "power": 5}, 10),
], ids=["shallow", "deep", "deepest", "coloured", "tilt", "z0", "julia", "one-colour", "one-colour-coloured",
        "inside", "inside-black", "power-5"])
def test_the_picture_is_as_near_the_exact_one_as_each_pixel_makes_alone(both, view, least):
    got, want, shared = both(**view)
    assert shared >= least
    exact = truth(view)
    assert mismatch(got, exact) <= mismatch(want, exact) + 0.005


def test_a_view_that_is_all_one_colour_takes_nearly_every_step_once(both):
    got, _, shared = both(**dict(FAR, z0_y=0.15))
    assert got.min() > 0 and np.ptp(got) < 0.1
    assert shared >= got.min() - 3


@pytest.mark.parametrize("n", [1, 8, 9, 24, 25, 200])
def test_the_saves_are_the_loops_own(n):
    lim, since, at, seen = 8, 0, 0, []
    for m in range(1, n + 1):
        seen.append((at, lim))
        since += 1
        if since == lim:
            at, since, lim = m, 0, lim * 2
    s, w = M._saves(n)
    assert list(zip(s.tolist(), w.tolist(), strict=True)) == seen


def test_the_growth_is_what_a_small_step_from_the_reference_grows_by():
    c, z0, p = 0.3 + 0.5j, 0.01 + 0.02j, 3
    for s in (0.0, 0.3, 1.0):
        dq = 1e-9 + 1e-9j
        a = M.reference_orbit(c, z0, p, 40)
        b = M.reference_orbit(c + (1 - s) * dq, z0 + s * dq, p, 40)
        grow = M.growth(a, p, s)
        n = min(len(a), len(b), len(grow)) - 1
        assert np.allclose((b - a)[1:n] / dq, grow[1:n], rtol=1e-4, atol=1e-5)


def test_nothing_is_shared_by_a_view_as_wide_as_the_set():
    ref = M.reference_orbit(-0.5 + 0j, 0j, 2, 200)
    got = M.shared_steps(ref, M.growth(ref, 2, 0.0), 2, 200, 1.5, 1e-4)
    assert got.steps == 0 and got.lim == 8 and got.est == 200.0 and math.isclose(got.a.real, 0.0)


def test_steps_just_under_a_half_are_the_whole_number_the_orbit_has(both):
    """float32 rounds 16.4999999 up to 16.5: the shader is handed the count, not the knob."""
    got, want, shared = both(centre_x=0.29, centre_y=0.0, zoom=1e10, iters=16.4999999, z0_x=0.0, z0_y=0.0, slice=0.0)
    whole, _, _ = both(iters=16.0)
    assert shared == 16
    assert np.array_equal(got, want) and np.array_equal(got, whole)
