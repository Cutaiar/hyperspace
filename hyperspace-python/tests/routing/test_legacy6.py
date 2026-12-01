"""Legacy 6 parity: the factory lane routes drive the planes as the reference did."""

from types import SimpleNamespace as NS

import numpy as np
import pytest
from support.routing import rig

from hyperspace import routing
from hyperspace.bands import BANDS
from hyperspace.routing import PATTERN_DEPTH, ROT_DEPTH, Bindings, Router, legacy_planedrive

# lanes of a short band trace: some bands live, some gated to exactly 0.0
TRACE = [
    [0.5, 1.0, 0.0, 0.0, 2.0, 0.25],
    [0.0, 0.3, 1.5, 0.0, 0.0, 0.9],
    [1.2, 0.0, 0.0, 0.0, 0.7, 0.0],
    [0.0, 0.0, 0.0, 0.0, 0.0, 0.0],
]


def test_legacy6_routes_drive_the_reference_rate_and_a_gated_band_stops_its_plane():
    r = rig()
    table = Bindings.factory()
    table.set_routes(routing.legacy6_routes())
    router = Router(r.reg, table)
    rows = {b.target: b for b in table.routes()}
    for i, band in enumerate(BANDS):
        row = rows[f"rot.rate.{band.pl}"]
        assert row.source == f"lane:{i}" and row.op == "push"
        assert row.value == band.dir * ROT_DEPTH and row.scale == "master.gain"
        assert rows[f"pattern.mod.{i}"].source == f"lane:{i}"
        assert rows[f"pattern.mod.{i}"].value == PATTERN_DEPTH
    for band in BANDS:
        r.reg[f"rot.rate.{band.pl}"].set(0.0)       # the reference's base: nothing under the push
    now = 0.0
    for gain in (1.0, 2.0):
        r.reg["master.gain"].set(gain)
        for lanes in TRACE:
            now += 1 / 60
            router.modulate(NS(lanes=np.array(lanes)), 1 / 60, now)
            r.reg.apply()
            want = legacy_planedrive(lanes, gain)
            for i, band in enumerate(BANDS):
                got = r.reg[f"rot.rate.{band.pl}"].value
                if lanes[i] == 0.0:
                    assert got == 0.0, (band.pl, lanes, gain)    # a gated band stops its plane
                else:
                    assert got == pytest.approx(want[band.plane], rel=1e-9, abs=1e-12)
                # the pattern input rises by PATTERN_DEPTH x out on its base of 1
                assert r.reg[f"pattern.mod.{i}"].value == pytest.approx(
                    1.0 + PATTERN_DEPTH * lanes[i], rel=1e-9)
