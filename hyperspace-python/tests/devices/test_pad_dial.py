"""A stick read as a dial: eight sectors clockwise from straight up, each lane
zero at rest and rising to one at the rim, petal (one sector, a sticky border)
or blend (neighbours crossfade)."""

import math

import pytest
from support.pad_learn import ScriptedPad

import hyperspace.gamepad as gp


def at(deg: float, r: float = 1.0) -> tuple[float, float]:
    """(x, y), right and up, of a stick `deg` clockwise from straight up."""
    t = math.radians(deg)
    return r * math.sin(t), r * math.cos(t)


def lane(name: str) -> int:
    return gp.LANES.index(name)


def test_sectors_run_clockwise_from_straight_up():
    for k, deg in enumerate(range(0, 360, 45)):
        vals, sector = gp.dial(*at(deg), "petal")
        assert sector == k and vals[k] == pytest.approx(1.0), gp.COMPASS[k]
    assert gp.COMPASS[gp.dial(1.0, 0.0)[1]] == "E"         # right is three o'clock


def test_every_dial_lane_is_zero_at_rest_and_rises_to_1_past_the_dead_zone():
    for mode in gp.DIAL_MODES:
        assert gp.dial(0.0, 0.0, mode) == ([0.0] * gp.DIAL, None)
        assert gp.dial(*at(30, gp.DEADZONE * 0.9), mode) == ([0.0] * gp.DIAL, None)
    half = gp.DEADZONE + 0.5 * (1 - gp.DEADZONE)
    assert gp.dial(*at(0, half))[0][0] == pytest.approx(0.5)
    assert gp.dial(1.0, 1.0)[0][1] == pytest.approx(1.0)    # a square gate's corner


def test_petal_gives_one_sector_with_a_sticky_border_and_blend_crossfades():
    vals, sector = gp.dial(*at(60, 0.8), "petal")
    assert sector == 1 and [v > 0 for v in vals].count(True) == 1

    # 22.5 degrees is the border between N and NE: held on N, a stick a little past it stays N,
    # one well past it is NE, and NE is as sticky back
    assert gp.dial(*at(25), "petal", held=0)[1] == 0
    assert gp.dial(*at(25), "petal", held=None)[1] == 1
    assert gp.dial(*at(35), "petal", held=0)[1] == 1
    assert gp.dial(*at(20), "petal", held=1)[1] == 1
    assert gp.dial(*at(-25), "petal", held=0)[1] == 0      # and across the wrap
    assert gp.dial(*at(-35), "petal", held=0)[1] == 7

    vals, _ = gp.dial(*at(0), "blend")
    assert vals[0] == pytest.approx(1.0) and sum(vals) == pytest.approx(1.0)
    vals, _ = gp.dial(*at(22.5), "blend")                    # halfway N to NE
    assert vals[0] == pytest.approx(0.5) and vals[1] == pytest.approx(0.5)
    vals, _ = gp.dial(*at(-11.25, 0.6), "blend")             # a quarter into NW
    assert vals[0] > vals[7] > 0 and sum(vals) == pytest.approx(gp.dial(*at(0, 0.6))[0][0])

    # the mode is per stick
    pad = ScriptedPad()
    pad.dial_modes = {"L": "blend", "R": "petal"}
    x, y = at(22.5)
    pad.frame(axes=[x, -y, x, -y, -1.0, -1.0])
    lanes = pad.lanes()
    assert lanes[lane("L.N")] == pytest.approx(0.5)          # blend: shared
    assert {lanes[lane("R.N")], lanes[lane("R.NE")]} == {0.0, 1.0}   # petal: one


def test_a_dial_lane_claims_its_whole_stick_and_follows_the_axes():
    assert gp.claims({lane("L.SW")}) == {gp.AX_LX, gp.AX_LY}
    assert gp.claims({lane("R.N"), gp.AX_LT}) == {gp.AX_RX, gp.AX_RY, gp.AX_LT}
    assert gp.dialed({lane("R.N"), gp.AX_LX}) == {"R"}

    pad = ScriptedPad()
    pad.frame(axes=[0.0, -1.0, 1.0, 0.0, -1.0, -1.0])      # left up, right to the right
    lanes = pad.lanes()
    assert len(lanes) == len(gp.LANES) == len(gp.LANE_RESTS) == len(gp.LANE_LABELS)
    assert lanes[lane("L.N")] == pytest.approx(1.0) and lanes[lane("R.E")] == pytest.approx(1.0)
    assert sum(lanes[6:]) == pytest.approx(2.0)
    pad.frame()
    assert pad.lanes()[6:] == [0.0] * len(gp.DIAL_LANES)
