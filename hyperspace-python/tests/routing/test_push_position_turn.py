"""The three performer ops a route does in the modulation pass: push, position, turn."""

# ruff: noqa: F811 — the fixtures are taken as arguments

import math

import pytest
from support.analyzer import feed
from support.pad_learn import ScriptedPad
from support.pad_learn import rig as pad_rig  # noqa: F401
from support.presses import deliver
from support.routing import rig

import hyperspace.gamepad as gp
from hyperspace.bands import CEIL
from hyperspace.players import Duty
from hyperspace.routing import TURN_GRACE_S, TURN_OP, Binding, Bindings, Router
from hyperspace.view import shape_of

from ._1 import DT, GRAB, YAW, players_rig, turning  # noqa: F401


def test_a_push_adds_depth_times_deflection_from_the_rest_the_source_publishes(pad_rig):
    r = rig()
    p = r.reg["shape.1.bright"]
    p.set_value(1.0)
    base = p.norm
    t = Bindings([Binding("hand:0", "shape.1.bright", "push", 0.4, rest=0.5)])
    router = Router(r.reg, t)
    router.feed("hand", [0.5])                                       # idle: a no-op
    router.modulate()
    r.reg.apply()
    assert p.modulated and p.eff_norm == pytest.approx(base) and shape_of(r.view).bright == 1.0
    router.feed("hand", [1.0])                                       # full swing: +depth/2
    router.modulate()
    r.reg.apply()
    assert p.eff_norm == pytest.approx(base + 0.2, abs=1e-9) and p.base == 1.0
    router.feed("hand", [0.0])
    router.modulate()
    r.reg.apply()
    assert p.eff_norm == pytest.approx(base - 0.2, abs=1e-9)
    t.mods()[0].scale = "shape.1.speed"                                 # scale on the depth
    shape_of(r.view).speed = 0.5
    router.modulate()
    r.reg.apply()
    assert p.eff_norm == pytest.approx(base - 0.1, abs=1e-9)
    router.feed("hand", None)                                        # gone: the base
    router.modulate()
    r.reg.apply()
    assert not p.modulated and shape_of(r.view).bright == 1.0
    # no rest of its own: the source's, as its adapter publishes it this frame
    auto = Binding("hand:0", "shape.1.bright", "push", 0.4)
    assert auto.rest is None and "rest" not in auto.to_json()
    router = Router(r.reg, Bindings([auto]))
    router.rests["hand"] = [0.5]
    router.feed("hand", [0.5])
    router.modulate()
    r.reg.apply()
    assert p.modulated and p.eff_norm == pytest.approx(base)          # idle at 0.5
    router.rests["hand"] = [0.2]                                      # the setup moved rest
    router.modulate()
    r.reg.apply()
    assert p.eff_norm == pytest.approx(base + 0.4 * 0.3, abs=1e-9)    # 0.5 is a push now
    auto.rest = 0.5                                                   # the row's own number
    router.modulate()
    r.reg.apply()
    assert p.eff_norm == pytest.approx(base)
    lane = Binding("lane@analyzer:1", "shape.1.bright", "push", 0.2)              # nothing published: 0
    assert router.rest_of(lane.source) == 0.0
    # rests are read through rest_of
    router = Router(r.reg, Bindings())
    assert router.rest_of("lane@analyzer:0") == 0.0 and router.rest_of("hand:3") == 0.0
    router.rests["hand"] = [0.5, 0.0, 0.5]
    assert router.rest_of("hand:0") == 0.5 and router.rest_of("hand:1") == 0.0
    assert router.rest_of("hand:9") == 0.0 and router.rest_of("hand:x") == 0.0
    # a dial route pushes its param from the base
    pad, rt = ScriptedPad(), pad_rig.router
    gp.publish(rt)
    pad_rig.table.add(Binding("axis:L.E", "instances.1.amplitude", "push", 1.0))
    assert gp.claims(rt.claimed("axis")) == {gp.AX_LX, gp.AX_LY}
    assert rt.describe(pad_rig.table.owner("instances.1.amplitude")).startswith("left dial E")
    amp = pad_rig.reg["instances.1.amplitude"]
    amp_base = amp.value
    pad.frame()
    deliver(rt, pad)
    rt.modulate()
    pad_rig.reg.apply()
    assert amp.value == pytest.approx(amp_base)                  # at rest: the base
    pad.frame(axes=[0.5 + 0.5 * gp.DEADZONE, 0.0, 0.0, 0.0, -1.0, -1.0])   # halfway right
    deliver(rt, pad)
    rt.modulate()
    pad_rig.reg.apply()
    assert amp.value == pytest.approx(amp_base + 0.5 * (amp.hi - amp.lo))


def test_an_analyzer_lane_is_read_as_lane_over_ceil():
    r = rig()
    b = r.reg["shape.1.bright"]
    b.set_value(1.0)
    base = b.norm
    router = Router(r.reg, Bindings([Binding("lane@analyzer:1", "shape.1.bright", "push", 0.2)]))
    r.chain.out[:] = 0
    r.chain.out[1] = 1.3
    r.chain.gain = 2.0                 # the analyzer's gain is not in the lane
    feed(router, r.chain)
    router.modulate()
    r.reg.apply()
    assert b.modulated and b.norm == base
    assert b.eff_norm == pytest.approx(base + 0.2 * 1.3 / CEIL, abs=1e-9)
    router.table.mods()[0].scale = "band.analyzer.gain"                     # …unless a row asks
    feed(router, r.chain)
    router.modulate()
    r.reg.apply()
    assert b.eff_norm == pytest.approx(base + 0.2 * 1.3 * 2.0 / CEIL, abs=1e-9)
    router.table.mods()[0].scale = "no.such.param"                   # dormant
    feed(router, r.chain)
    router.modulate()
    r.reg.apply()
    assert not b.modulated and shape_of(r.view).bright == 1.0
    router.table.mods()[0].scale = None
    feed(router, r.chain)
    router.modulate()
    r.reg.apply()
    assert b.modulated
    feed(router, None)             # no audio: the lane is not a source
    router.modulate()
    r.reg.apply()
    assert not b.modulated and shape_of(r.view).bright == 1.0


@pytest.mark.parametrize("pid", ["shape.1.bright", "shape.1.speed", "shape.1.depth4", "shape.1.scale"])
def test_a_position_row_spans_the_whole_throw_and_clamps_at_the_ends(pid):
    r = rig()
    p = r.reg[pid]
    p.set_norm(0.5)
    base = p.get()
    router = Router(r.reg, Bindings([Binding("hand:0", pid, "position")]))
    for u in (0.0, 0.37, 1.0):
        router.feed("hand", [u])
        router.modulate()
        r.reg.apply()
        assert p.eff_norm == pytest.approx(u, abs=0.5 / p.steps)   # read back on a detent
        assert p.get() == pytest.approx(p._value_of_norm(u))   # what a learned hand gives
        assert p.base == pytest.approx(base)
    router.feed("hand", [math.nan])                            # out of view: base returns
    router.modulate()
    r.reg.apply()
    assert p.get() == pytest.approx(base) and not p.modulated
    # depth is a fraction of the throw, and clamps
    t = Bindings([Binding("hand:0", pid, "position", 0.5)])
    router = Router(r.reg, t)
    router.feed("hand", [1.0])
    router.modulate()
    r.reg.apply()
    assert p.eff_norm == pytest.approx(0.5)
    t.mods()[0].value = 3.0
    router.modulate()
    r.reg.apply()
    assert p.get() == pytest.approx(p._value_of_norm(1.0))      # the stop at the far end
    if p.taper is not None:
        assert p.get() == pytest.approx(p.taper.map(p.taper.steps))
    assert Binding.from_json(Binding("hand:0", "x", "position").to_json()).op == "position"


@pytest.mark.parametrize(("pid", "start", "seam_end"), [
    ("shape.1.orientation.y", 0.95, 0.05),          # wraps past the seam
    ("shape.1.bright", 0.95, 1.0),          # clamps at the end stop
])
def test_a_turn_adds_the_shortest_change_wrapped_on_a_wrapping_param_and_clamped_elsewhere(
        pid, start, seam_end):
    r = rig()
    p = r.reg[pid]
    p.set_norm(start)
    row = Binding("hand:right.room.yaw", pid, TURN_OP, 1.0, when="hand:right.grab")
    router = Router(r.reg, Bindings([row]))
    router.names["hand"] = {"right.room.yaw": 0, "right.grab": 1}

    def frame(yaw, grab=1.0):
        router.feed("hand", [yaw, grab])
        router.modulate(1 / 60)
        r.reg.apply()

    frame(0.95)
    assert p.norm == pytest.approx(start)                  # the first acting frame only reads
    frame(0.05)                                            # across the seam: +0.1, not -0.9
    assert p.norm == pytest.approx(seam_end, abs=1e-9)
    frame(0.15)                                            # a plain step, the same way on
    after = p.norm
    assert after == pytest.approx(min(seam_end + 0.1, 1.0) if not p.wrap else seam_end + 0.1)
    frame(0.9, grab=0.0)                                   # the clutch opens: nothing moves
    assert p.norm == pytest.approx(after)
    frame(0.3)                                             # closing again only reads: no jump
    assert p.norm == pytest.approx(after)
    frame(0.2)                                             # then -0.1 the short way
    assert p.norm == pytest.approx(max(after - 0.1, 0.0) if not p.wrap else after - 0.1)


def test_a_turn_acts_on_its_players_deck_and_its_first_frame_there_only_reads(players_rig):
    rig = players_rig
    meta, one, two = turning(rig)
    rig.hands.yaw = 0.25
    rig.frame()                                 # its first frame only reads
    y1, y2 = one.reg["shape.1.orientation.y"].base, two.reg["shape.1.orientation.y"].base
    rig.hands.yaw = 0.30
    rig.frame()
    y1b = one.reg["shape.1.orientation.y"].base
    assert y1b != y1 and two.reg["shape.1.orientation.y"].base == y2      # on air: deck 1 only
    meta.move_player(2, Duty.OFF_AIR)
    rig.hands.yaw = 0.60                        # a long way, between frames
    rig.frame()
    assert one.reg["shape.1.orientation.y"].base == y1b    # dormant at once
    assert two.reg["shape.1.orientation.y"].base == y2     # its first frame there only reads
    rig.hands.yaw = 0.62
    rig.frame()
    assert one.reg["shape.1.orientation.y"].base == y1b and two.reg["shape.1.orientation.y"].base != y2


def test_a_turn_left_behind_closes_its_undo_step_on_its_own_deck(players_rig):
    rig = players_rig
    meta, one, _two = turning(rig)
    rig.hands.yaw = 0.25
    rig.frame()
    rig.hands.yaw = 0.30
    rig.frame()
    assert one.router.__dict__["_turn_held"]
    meta.move_player(2, Duty.OFF_AIR)
    rig.frame(round((TURN_GRACE_S + 0.1) / DT))
    assert not one.router.__dict__["_turn_held"]
    assert one.undo._kept is None
