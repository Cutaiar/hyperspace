"""The motion kernels (pole, follow, spring, Follower, response, settle), the
perceptual spring, and the feel a route row or the pad runs them with."""

# ruff: noqa: F811

import math

import pytest
from support.analyzer import feed
from support.presses import deliver

import hyperspace.gamepad as gp
from hyperspace import motion
from hyperspace.motion import OFF, Follower, Motion, follow, pole, spring
from hyperspace.params import Registry
from hyperspace.routing import Binding, Bindings, Router, Sources

from ._5 import DT, YAW, ScriptedPad, copy_rig  # noqa: F401
from ._5 import motion_rig as rig  # noqa: F401


def _spring(hz: float, damp: float) -> Motion:
    """A spring by the kernel's numbers, in the perceptual knobs it stores."""
    dur, bounce = motion.spring_feel(hz, damp)
    return Motion("spring", dur=dur, bounce=bounce)


def _run(hz, damp, dt, t_end=3.0):
    x, v, xs = 0.0, 0.0, []
    for _ in range(round(t_end / dt)):
        x, v = spring(x, v, 1.0, dt, hz, damp)
        xs.append(x)
    return xs


def test_pole_and_follow_are_the_analyzers_arithmetic_to_the_bit():
    x, tgt, dt, tau = 0.3, 0.9, DT, 0.05
    assert pole(x, tgt, dt, tau) == x + (tgt - x) * (1 - math.exp(-dt / tau))
    assert pole(x, tgt, dt, 0.0) == tgt
    assert follow(0.2, 0.8, DT, 0.01, 1.0) == pole(0.2, 0.8, DT, 0.01)
    assert follow(0.8, 0.2, DT, 0.01, 1.0) == pole(0.8, 0.2, DT, 1.0)
    # a stick at 0.5: pushed down (away) is attack, let go (toward rest) is release
    assert follow(0.5, 0.0, DT, 0.01, 1.0, rest=0.5) == pole(0.5, 0.0, DT, 0.01)
    assert follow(0.0, 0.5, DT, 0.01, 1.0, rest=0.5) == pole(0.0, 0.5, DT, 1.0)
    assert follow(1.0, 0.5, DT, 0.01, 1.0, rest=0.5) == pole(1.0, 0.5, DT, 1.0)


@pytest.mark.parametrize("damp", [0.2, 1.0, 2.5])
def test_spring_is_exact_stable_and_seamless_at_critical(damp):
    fine, coarse = _run(2.0, damp, 1 / 240), _run(2.0, damp, 1 / 30)
    assert coarse[-1] == pytest.approx(fine[-1], abs=1e-9)
    assert coarse[14] == pytest.approx(fine[14 * 8 + 7], abs=1e-9)   # t = 0.5 s
    x, v = spring(0.0, 0.0, 1.0, 10.0, 2.0, damp)                    # one huge step
    assert x == pytest.approx(1.0, abs=1e-6) and abs(v) < 1e-4
    if damp < 1.0:
        assert max(_run(2.0, damp, DT)) > 1.3
    else:
        assert max(_run(2.0, damp, DT)) <= 1.0 + 1e-12
    if damp == 1.0:
        # critical arrives sooner than over-damped
        assert _run(2.0, 1.0, DT, 0.3)[-1] > _run(2.0, 2.5, DT, 0.3)[-1]
        a = spring(0.0, 0.0, 1.0, 0.1, 2.0, 1.0)
        for d in (1 - 1e-5, 1 + 1e-5):
            b = spring(0.0, 0.0, 1.0, 0.1, 2.0, d)
            assert b[0] == pytest.approx(a[0], abs=1e-4)


def test_a_follower_lands_once_settled():
    f, m = Follower(1.0), Motion("follow", atk=0.0, rel=0.05)
    for _ in range(200):
        f.step(0.5, DT, m, rest=0.5)
    assert f.x == 0.5 and f.v == 0.0                  # exactly: nothing keeps writing


def test_a_response_is_the_kernel_stepped_once_over_the_whole_time():
    sp, fo = _spring(2.0, 0.5), Motion("follow", atk=0.1, rel=0.4)
    assert motion.response(sp, 0.3) == pytest.approx(spring(0.0, 0.0, 1.0, 0.3, 2.0, 0.5)[0])
    assert motion.response(fo, 0.3) == pytest.approx(1 - math.exp(-0.3 / 0.1))
    # home: back toward rest on the release
    assert motion.response(fo, 0.3, x=1.0, target=0.0) == pytest.approx(math.exp(-0.3 / 0.4))
    assert motion.response(OFF, 0.3) == 1.0 and motion.response(sp, 0.0) == 0.0
    # and it is what a Follower stepping frame by frame lands on
    f = Follower()
    for _ in range(30):
        f.step(1.0, DT, sp)
    assert f.x == pytest.approx(motion.response(sp, 30 * DT), abs=1e-9)


def test_settle_is_when_a_jump_stays_within_the_band():
    fo = Motion("follow", atk=0.1, rel=0.4)
    assert motion.settle(fo) == pytest.approx(0.1 * math.log(1 / motion.BAND))
    assert motion.settle(fo, home=True) == pytest.approx(0.4 * math.log(1 / motion.BAND))
    for m in (_spring(1.5, 0.3), _spring(1.5, 1.0),
              _spring(1.5, 2.5)):
        st = motion.settle(m)
        tail = [abs(motion.response(m, st + k * 0.01) - 1) for k in range(200)]
        assert max(tail) <= motion.BAND + 1e-9              # stays in, from then on
        assert abs(motion.response(m, st * 0.9) - 1) > motion.BAND or m.damp >= 1
    assert motion.settle(_spring(4, 1)) < motion.settle(_spring(1, 1))
    assert math.isinf(motion.settle(_spring(2.0, 0.0)))
    assert motion.settle(OFF) == 0.0


def test_duration_and_bounce_are_exactly_a_frequency_and_a_damping_ratio():
    assert motion.spring_hz(0.5, 0.0) == (2.0, 1.0)              # no bounce: critical
    assert motion.spring_hz(0.5, 0.3) == pytest.approx((2.0, 0.7))
    assert motion.spring_hz(0.5, -0.5) == pytest.approx((2.0, 2.0))   # creeps
    for dur, bounce in ((0.3, 0.15), (1.2, 0.0), (0.8, -0.4), (2.0, 0.9)):
        assert motion.spring_feel(*motion.spring_hz(dur, bounce)) == \
            pytest.approx((dur, bounce))
    m = Motion("spring", dur=0.5, bounce=0.3)
    assert (m.hz, m.damp) == pytest.approx((2.0, 0.7))
    # no frequency is no motion, both ways: duration 0
    assert motion.spring_feel(0.0, 0.7) == (0.0, pytest.approx(0.3))
    assert motion.spring_hz(0.0, 0.3)[0] == 0.0
    # every spring the old Hz knob reached (0.1–12 Hz) is a duration the panel holds
    assert motion.DUR_MIN <= 1 / 12 and 1 / 0.1 <= motion.DUR_MAX
    assert Motion().hz == pytest.approx(1.5) and Motion().damp == pytest.approx(0.6)


# ---- the router ----

def _push(rig, motion_=None, src="lfo:0"):
    rig.table.add(Binding(src, "instances.1.amplitude", "push", 1.0, rest=0.5, motion=motion_))
    return rig.reg["instances.1.amplitude"]


def _frame(rig, u, scheme="lfo", dt=DT):
    rig.router.feed(scheme, [u])
    rig.router.modulate(dt)
    rig.reg.apply()


def test_a_row_without_motion_pushes_at_once(rig):
    p = _push(rig)
    base = p.norm
    _frame(rig, 0.8)
    assert p.eff_norm == pytest.approx(min(1.0, base + 0.3))


@pytest.mark.parametrize("kind", ["follow", "spring"])
def test_a_follow_or_spring_row_glides_and_settles(rig, kind):
    if kind == "follow":
        p = _push(rig, Motion("follow", atk=0.05, rel=0.5))
        p.set_norm(0.2)
        _frame(rig, 0.9)                     # one frame of attack from rest
        out = pole(0.5, 0.9, DT, 0.05) - 0.5
        assert p.eff_norm == pytest.approx(0.2 + out)
        for _ in range(60):
            _frame(rig, 0.9)
        assert p.eff_norm == pytest.approx(0.6, abs=1e-3)   # arrived
        _frame(rig, 0.5)                     # let go: release, slow
        assert p.eff_norm > 0.55
        for _ in range(600):
            _frame(rig, 0.5)
        assert p.eff_norm == pytest.approx(0.2)              # home, landed
    else:
        p = _push(rig, _spring(2.0, 0.2))
        p.set_norm(0.2)
        seen = []
        for _ in range(240):
            _frame(rig, 0.8)
            seen.append(p.eff_norm)
        assert max(seen) > 0.5 + 0.05        # past 0.2 + 0.3
        assert seen[-1] == pytest.approx(0.5, abs=1e-3)


def test_a_position_row_glides_in_from_the_base(rig):
    rig.table.add(Binding("lfo:0", "instances.1.amplitude", "position", 1.0,
                          motion=Motion("follow", atk=0.2, rel=0.2)))
    p = rig.reg["instances.1.amplitude"]
    p.set_norm(0.3)
    _frame(rig, 0.9)
    assert p.eff_norm == pytest.approx(pole(0.3, 0.9, DT, 0.2))


def test_a_row_that_stops_acting_glides_in_again_from_its_rest(rig):
    p = _push(rig, Motion("follow", atk=0.5, rel=0.5))
    p.set_norm(0.2)
    for _ in range(120):
        _frame(rig, 1.0)
    rig.router.feed("lfo", None)         # not live: the row lets go
    rig.router.modulate(DT)
    rig.reg.apply()
    assert p.eff_norm == pytest.approx(0.2)
    _frame(rig, 1.0)                     # back: glides in from the base again
    assert p.eff_norm == pytest.approx(0.2 + pole(0.5, 1.0, DT, 0.5) - 0.5)


# ---- the pad's feel ----

def test_an_axis_row_takes_its_tables_pad_feel_unless_it_has_its_own(rig):
    r, t = rig.router, rig.table
    b = Binding("axis:LX", "instances.1.amplitude", "push", 1.0)
    assert r.feel_of(b) == OFF
    t.pad_feel = Motion("follow", 0.0, 0.3)
    assert r.feel_of(b) == t.pad_feel
    assert r.feel_of(Binding("lfo:0", "instances.1.amplitude", "push")) == OFF
    b.motion = OFF                       # still: even the pad's off for this row
    assert r.feel_of(b) == OFF
    # each router reads the pad feel of its own table
    src = Sources()
    a = Router(Registry(), Bindings([]), sources=src)
    c = Router(Registry(), Bindings([]), sources=src)
    a.table.pad_feel = Motion("follow", atk=0.0, rel=0.4)
    assert a.source_feel("axis") == a.table.pad_feel and c.source_feel("axis") == OFF
    assert a.source_feel("hand") == OFF
    assert a.felt("axis", [1.0], 1 / 60) == [1.0]        # a's feel is on
    assert c.felt("axis", [1.0], 1 / 60) is None         # c's is off: its followers dropped
    # …c's, not a's: the steering job's followers are each router's own
    assert a.felt_lanes("axis") == [1.0]
    c.felt("axis", None, 0.0)                            # c's pad went away (`Router.pad`)
    assert a.felt_lanes("axis") == [1.0]
    assert a.felt("axis", [0.0], 1 / 60)[0] > 0.0        # a's follower kept its place
    assert "_felt" not in vars(a.sources)


def test_the_pad_feel_follows_its_knobs(rig):
    reg, t = rig.reg, rig.table
    assert t.pad_feel == OFF
    reg["desk.pad.feel"].set(motion.MODES.index("spring"))
    reg["desk.pad.duration"].set(0.25)
    reg["desk.pad.bounce"].set(0.3)
    reg["desk.pad.attack"].set(0.01)
    reg["desk.pad.release"].set(9.0)     # clamped to the throw
    assert t.pad_feel == Motion("spring", atk=0.01, rel=motion.REL_MAX, dur=0.25, bounce=0.3)
    reg["desk.pad.spring"].set(list(motion.SPRINGS).index("bouncy"))
    assert (t.pad_feel.dur, t.pad_feel.bounce) == motion.SPRINGS["bouncy"]


def test_a_stick_let_go_glides_home_through_its_route(rig):
    pad, r, t = ScriptedPad(), rig.router, rig.table
    t.pad_feel = Motion("follow", atk=0.0, rel=0.4)
    t.add(Binding("axis:LX", "instances.1.amplitude", "push", 1.0))
    p = rig.reg["instances.1.amplitude"]
    p.set_norm(0.2)
    pad.frame(axes=[1.0, 0, 0, 0, -1, -1])
    deliver(r, pad)
    r.modulate(DT)
    rig.reg.apply()
    assert p.eff_norm == pytest.approx(0.7)          # attack 0: there at once
    pad.frame()                                      # let go: the spring snaps it to 0
    deliver(r, pad)
    r.modulate(DT)
    rig.reg.apply()
    assert p.eff_norm == pytest.approx(0.2 + pole(0.5, 0.0, DT, 0.4))   # still most of the way out
    # the steering job's felt lanes: none with the feel off, the first value with it on
    t.pad_feel = OFF
    gp.publish(r)                        # the pad's names and rests
    assert r.felt("axis", [1.0, 0.5, 0.5, 0.5, 0.0, 0.0], DT) is None
    t.pad_feel = Motion("follow", atk=0.0, rel=0.4)
    out = r.felt("axis", [1.0, 0.5, 0.5, 0.5, 0.0, 0.0], DT)
    assert out[0] == 1.0
    out = r.felt("axis", [0.5, 0.5, 0.5, 0.5, 0.0, 0.0], DT)
    assert out[0] == pytest.approx(pole(1.0, 0.5, DT, 0.4))
    assert r.felt("axis", None, DT) is None and r.felt_lanes("axis") is None


# ---- copy on air to off air ----

def test_copy_on_air_to_off_air_carries_what_the_rows_remember(copy_rig):
    rig = copy_rig
    meta, one, two, r = rig.meta, rig.one, rig.two, rig.r
    one.router.names["hand"] = {YAW.partition(":")[2]: 0, "right.grab": 1}
    smooth = one.table.add_modifier("smooth", [YAW], one.reg, release=0.6)
    one.table.add(Binding(YAW, "shape.1.bright", "push", 1.0, motion=Motion("follow", atk=0.3, rel=0.3)))
    one.table.add(Binding(smooth.address, "shape.1.position.x", "push", 1.0))
    one.table.add(Binding(YAW, "shape.1.orientation.y", "turn", 1.0, when="hand:right.grab"))
    yaw = [0.0]

    def frame():
        r.t += DT
        r.clock.tick(r.t)
        one.router.feed("hand", [yaw[0], 1.0])
        for d in (one, two):
            feed(d.router, rig.chain)
            d.router.modulate(DT, r.t)
            d.reg.apply()

    for k in range(25):                  # mid-glide, the modifier remembering, the turn reading
        yaw[0] = 0.2 + 0.01 * k
        frame()
    meta.copy_on_air()
    ids = ("shape.1.bright", "shape.1.position.x", "shape.1.orientation.y")
    for k in range(10):                  # no restart: each deck carries on as the other does
        yaw[0] = 0.45 + 0.02 * k
        frame()
        for pid in ids:
            assert two.reg[pid].value == one.reg[pid].value, (pid, k)
    assert one.reg["shape.1.orientation.y"].base != 0.0
