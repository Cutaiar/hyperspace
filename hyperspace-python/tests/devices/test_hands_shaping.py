"""The twelve palm axes shaped: rotations, dead zones, curves, envelopes,
springs; the pinch switches — fake hands, no SDK."""

import itertools
import math

import numpy as np
import pytest
from support.hands import DT, hand, make_app, rig, run

from devices._8 import FakeRouter, ax, tilt
from hyperspace import hands
from hyperspace.hands import HandSettings
from hyperspace.hands import signal as hs
from hyperspace.hands.leapwire import features
from hyperspace.params import Registry


@pytest.fixture()
def app(tmp_path):
    return make_app(tmp_path)


@pytest.mark.parametrize("side,thumb_up_normal,outward", [
    ("right", (-1.0, 0.0, 0.0), (1.0, 0.0, -1.0)),
    ("left", (1.0, 0.0, 0.0), (-1.0, 0.0, -1.0)),
])
def test_palm_rotations_read_zero_level_and_mirror_between_hands(side, thumb_up_normal, outward):
    f = features(hand())
    assert f["roll"] == pytest.approx(0) and f["pitch"] == pytest.approx(0)
    assert f["yaw"] == pytest.approx(0)
    assert (f["x"], f["y"], f["z"]) == (0.0, 200.0, 0.0)
    assert features(hand(direction=tilt(0.5)))["pitch"] == pytest.approx(math.degrees(0.5))
    # thumb-up roll and fingers-outward yaw increase on both hands
    assert features(hand(side, normal=thumb_up_normal))["roll"] == pytest.approx(90)
    d = np.array(outward) / np.linalg.norm(outward)
    assert features(hand(side, direction=tuple(d)))["yaw"] == pytest.approx(45)


def test_the_dead_zone_and_curve_shape_an_axis_and_keep_its_throw():
    for u in np.linspace(0, 1, 11):
        assert hs.shape(u, bipolar=True, deadzone=0, c=0) == pytest.approx(u)
        assert hs.shape(u, bipolar=False, deadzone=0, c=0) == pytest.approx(u)

    f = lambda u: hs.shape(u, bipolar=True, deadzone=0.2, c=0)
    assert f(0.5) == f(0.55) == f(0.45) == 0.5          # |d| = 0.1 < 0.2
    assert f(0.0) == 0.0 and f(1.0) == 1.0              # the ends still reach
    assert f(0.8) > 0.5 > f(0.2)

    f = lambda u: hs.shape(u, bipolar=False, deadzone=0.1, c=0)
    assert f(0.05) == 0.0 and f(0.1) == 0.0 and f(1.0) == 1.0
    assert f(0.55) == pytest.approx(0.5)

    f = lambda u: hs.shape(u, bipolar=True, deadzone=0, c=0.7)
    xs = np.linspace(0, 1, 101)
    ys = [f(x) for x in xs]
    assert all(b >= a for a, b in itertools.pairwise(ys))
    for x in xs:
        assert f(x) - 0.5 == pytest.approx(0.5 - f(1 - x), abs=1e-12)
    assert abs(f(0.6) - 0.5) < 0.1                    # + curve: fine near neutral


def test_attack_and_decay_are_separate_time_constants():
    y = 0.0
    for _ in range(60):                                 # 1 s at attack 1 s: 1 − 1/e
        y = hs.slew(y, 1.0, DT, attack=1.0, decay=0.1)
    assert y == pytest.approx(1 - math.exp(-1), abs=1e-6)
    for _ in range(6):                                  # 0.1 s at decay 0.1 s
        y = hs.slew(y, 0.0, DT, attack=1.0, decay=0.1)
    assert y == pytest.approx((1 - math.exp(-1)) * math.exp(-1), abs=1e-6)
    assert hs.slew(0.2, 0.9, DT, 0.0, 0.0) == 0.9       # 0 is instant


def test_the_return_spring_settles_bounces_and_stays_stable():
    y, v, peak = 1.0, 0.0, 1.0
    for _ in range(30):                                  # 0.5 s settle, no bounce
        y, v = hs.spring(y, v, 0.0, DT, 0.5, 0.0)
        peak = min(peak, y)
    assert abs(y) < 0.03 and peak > -1e-3               # there, and never past
    y, v, low = 1.0, 0.0, 1.0
    for _ in range(60):
        y, v = hs.spring(y, v, 0.0, DT, 0.5, 0.8)
        low = min(low, y)
    assert low < -0.1                                    # it rang through rest
    y, _ = hs.spring(1.0, 0.0, 0.0, 0.05, 0.05, 1.0)
    assert math.isfinite(y) and abs(y) < 2


def test_pinch_switches_are_a_debounced_schmitt_trigger_on_palm_relative_ratios():
    g, t = hands.Gate(), 0.0
    step = lambda d: g.step(d, t, close=0.3, open_=0.5, hold=0.0)
    assert not step(0.4)          # above close: still open
    assert step(0.25)             # closes
    assert step(0.4)              # between the two: hysteresis holds it shut
    assert not step(0.55)         # past release

    g = hands.Gate()
    close = {"close": 0.3, "open_": 0.5, "hold": 0.05}
    assert not g.step(0.1, 0.00, **close)     # edge starts timing
    assert not g.step(0.1, 0.02, **close)     # not held long enough
    assert g.step(0.1, 0.06, **close)         # held: it counts
    assert g.step(0.9, 0.07, **close)         # one stray open frame is ignored

    # the same gesture on a big and a small hand reads the same
    small = features(hand(tips=(10.0, 20.0, 30.0, 40.0), palm_w=80.0))
    big = features(hand(tips=(20.0, 40.0, 60.0, 80.0), palm_w=160.0))
    for f in hands.PINCHES:
        assert small[f"pinch_{f}"] == pytest.approx(big[f"pinch_{f}"])
    assert small["pinch_index"] == pytest.approx(0.125)
    assert small["pinch_pinky"] == pytest.approx(0.5)

    # pinch_gates off: no notes, zero lanes
    r = rig(pinch_gates=False)
    msgs = run(r, 2, hand(tips=(10.0, 10.0, 10.0, 10.0), palm_w=100.0))
    assert not any(m.note >= 100 and m.note < 120 for m in msgs if m.type == "note_on")
    assert r.io.lanes()[14:22] == [0.0] * 8


def test_the_feel_setup_round_trips_as_registry_params():
    s = HandSettings.from_config({})
    reg = Registry()
    hands.register(reg, s)
    hands.register(reg, s)                                   # idempotent
    assert not any(p.modulatable for p in reg.group("hands"))
    depth = reg["hands.learn_depth"]
    assert (depth.lo, depth.hi, depth.value, depth.text()) == (0.05, 1.0, 0.25, "0.25")
    snap = reg.snapshot("hands")
    assert snap["hands.learn_depth"] == 0.25
    reg["hands.right.pitch.curve"].set_value(-0.5)
    reg["hands.right.pitch.rest"].set(0)
    reg["hands.right.pitch.out"].set(hs.OUTS.index("pitch"))
    reg["hands.smooth"].set_value(3.0)
    depth.set_value(0.6)
    a = s.axes[10]
    assert (a.curve, a.rest, a.out, s.smooth) == (-0.5, "hold", "pitch", 3.0)
    assert s.learn_depth == 0.6 and reg.snapshot("hands")["hands.learn_depth"] == 0.6
    reg.restore(snap)
    assert (a.curve, a.rest, a.out, s.smooth) == (0.0, "return", "cc", 1.0)
    assert s.learn_depth == 0.25


def test_the_router_gets_the_hands_layout_and_rests_follow_the_setup(app):
    r = rig()
    router = FakeRouter()
    run(r, 1, hand(), router=router)
    lay = r.io.layout
    assert router.labels["hand"] == lay.names and router.gates["hand"] == lay.gates
    assert router.names["hand"] == lay.index                 # name → lane
    assert r.io.lane_names == lay.names
    # every lane has one address name: the axes as dofs spells them, the
    # presence lanes, the pinch switches, the dance sources, the grabs
    assert lay.addresses == hands.addresses(r.s.axes) == hands.default_addresses()
    assert lay.index == {n: i for i, n in enumerate(lay.addresses)} and len(lay.index) == 46
    assert lay.index["right.roll"] == ax(r, "right.roll")
    assert lay.index["left.present"] == lay.presence["left"]
    assert lay.index["right.pinch.index"] == r.io.gate_lane("right", "index")
    assert [r.io.address(i) for i in (0, 11, 13, 21)] == [
        "hand:left.x", "hand:right.yaw", "hand:right.present", "hand:right.pinch.pinky"]
    rests = router.rests["hand"]
    assert len(lay.names) == len(rests) == len(r.io.lanes()) == lay.n == 46
    # the index maps agree with the vector lanes() fills
    lanes = r.io.lanes()
    assert lanes[lay.presence["right"]] == 1.0 and lanes[lay.presence["left"]] == 0.0
    assert all(lay.gate[(s, f)] == r.io.gate_lane(s, f) for s in hands.SIDES
               for f in hands.PINCHES)
    assert lay.gates == [(lay.gate[(s, f)], lay.names[lay.gate[(s, f)]])
                         for s in hands.SIDES for f in hands.PINCHES] + [
        (lay.grab[s], lay.names[lay.grab[s]]) for s in hands.SIDES]
    run(r, 3, hand(), router=router)
    assert router.labels["hand"] == lay.names and router.rests["hand"] == rests
    assert router.names["hand"] == lay.index
    assert [s for s, _ in router.fed].count("hand") == 4  # feed is every frame
    r.s.axes[ax(r, "left.y")].rest_value = 0.3        # the setup moved a rest
    run(r, 1, hand(), router=router)
    assert router.rests["hand"] != rests
    assert router.rests["hand"][ax(r, "left.y")] == 0.3
    # a router that lost the layout (a fresh one) gets it again
    fresh = FakeRouter()
    run(r, 1, hand(), router=fresh)
    assert fresh.labels["hand"] == lay.names and fresh.rests["hand"] == router.rests["hand"]
    assert fresh.names["hand"] == lay.index
    # a router with no `names` (one that resolves none) still gets the rest
    bare = FakeRouter()
    del bare.names
    run(r, 1, hand(), router=bare)
    assert bare.labels["hand"] == lay.names and not hasattr(bare, "names")

    # the real router is offered the switches as gates, and the lanes' rests
    r = rig()
    run(r, 1, hand(), router=app.router)
    gates = app.router.gates["hand"]
    assert len(gates) == 10
    assert gates[0] == (r.io.gate_lane("left", "index"), "L ind")
    assert gates[7] == (r.io.gate_lane("right", "pinky"), "R pin")
    assert gates[-1] == (r.io.layout.grab["right"], "R grab")
    lanes = r.io.lanes()
    assert all(0 <= i < len(lanes) for i, _ in gates)
    # each lane rests at the axis's configured rest value (0.5 centred, 0
    # for height by default), the switches at 0, so a push row centred on it
    # never sees a push from an absent hand
    rests = app.router.rests["hand"]
    assert len(rests) == len(lanes)
    assert rests[:len(r.s.axes)] == [a.rest_value for a in r.s.axes]
    assert rests[r.io.axis("left.x")] == 0.5 and rests[r.io.axis("left.y")] == 0.0
    assert rests[len(r.s.axes):] == [0.0] * 28 + [0.5] * 6    # the room lanes rest level
    r.s.axes[r.io.axis("left.y")].rest_value = 0.2                     # the setup says so
    run(r, 1, hand(), router=app.router)
    assert app.router.rests["hand"][r.io.axis("left.y")] == 0.2
    assert app.router.rest_of(f"hand:{r.io.axis('right.roll')}") == 0.5
