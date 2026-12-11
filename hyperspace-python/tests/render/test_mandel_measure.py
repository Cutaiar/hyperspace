"""The Mandelbrot drive's measured rate."""

import math

import pytest

from hyperspace import mandel as M
from hyperspace.fx import FxState

JULIA = {"slice": 1.0, "centre_x": 0.0, "centre_y": 0.0, "zoom": 1.7, "c_x": -0.8, "c_y": 0.156,
         "iters": 300.0}


def values(**kw) -> dict:
    """The effect's defaults as FxState holds them, with `kw` over them."""
    v = dict(FxState().values["mandel.1"])
    v.update(kw)
    return v


def test_a_new_values_dict_never_takes_a_freed_ones_measure():
    """The measure is cached by the values dict's id, and a freed dict's id
    is handed to the next one: a stale entry under the new dict's id, left
    there as a freed dict would leave it, is not that dict's, and its drive
    moves at the rate measured for it."""
    spec = FxState().specs["mandel.1"]
    want = values(**dict(JULIA, c_drive_x=1.0))
    M.advance(spec, want, 1 / 60)
    v = values(**dict(JULIA, c_drive_x=1.0))
    M._sens[id(v)] = {"of": {}, "key": (int(v["power"]), float(v["slice"])), "t": 0.0,
                      "want": {"c_x": math.log(1e-6)}, "now": {"c_x": math.log(1e-6)}}
    M.advance(spec, v, 1 / 60)
    assert v["c_x"] - JULIA["c_x"] == pytest.approx(want["c_x"] - JULIA["c_x"], rel=1e-9)
