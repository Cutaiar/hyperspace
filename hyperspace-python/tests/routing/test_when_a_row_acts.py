"""Dormancy: a row acts only while its source is live, its gate is open and its
target may be driven."""

# ruff: noqa: F811 — the fixtures are taken as arguments

import numpy as np
import pytest
from support.analyzer import feed, hold
from support.loadable import boot
from support.meta_controller import _pointed
from support.paired_axes import rig as paired_rig  # noqa: F401
from support.routing import rig
from support.undo import boot as deck_boot

from hyperspace.bands import CEIL
from hyperspace.motion import Motion
from hyperspace.routing import SCHEMA, Binding, Bindings, Router


def analyzer(band0: float) -> np.ndarray:
    """An analyzer's raw lanes: band 0 at `band0` of the ceiling, the rest at rest."""
    return np.array([band0 * CEIL, 0.0, 0.0])


def lanes_at_ceiling(n=64):
    """An analyzer's raw lanes, every one at its ceiling."""
    return np.full(n, CEIL)


def test_dormant_rows_move_nothing():
    r = rig()
    b = r.reg["shape.1.bright"]
    b.set_value(1.0)
    base = b.norm
    t = Bindings([
        Binding("lane@analyzer:0", "shape.1.bright", "push", 0.2),
        Binding("lane@analyzer:2", "shape.1.bright", "push", 5.0, enabled=False),   # off: owns nothing
        Binding("lane@analyzer:9", "shape.1.speed", "push", 5.0),                   # no such lane
        Binding("lane@analyzer:0", "band.select", "push", 5.0),                  # not modulatable
        Binding("lane@analyzer:0", "gone.param", "push", 5.0),                   # not a param
        Binding("ext:0", "shape.1.speed", "push", 5.0),                    # no feed yet
    ])
    router = Router(r.reg, t)
    r.chain.out[:] = CEIL                                              # u = 1 everywhere
    r.control.selb = 2
    speed = r.reg["shape.1.speed"].norm
    feed(router, r.chain)
    router.modulate()
    r.reg.apply()
    assert b.eff_norm == pytest.approx(base + 0.2, abs=1e-9)
    assert r.control.selb == 2 and not r.reg["band.select"].modulated
    assert not r.reg["shape.1.speed"].modulated
    # external lanes: a fed vector is a source like the analyzer's
    router.feed("ext", [0.5])
    router.modulate()
    r.reg.apply()
    assert r.reg["shape.1.speed"].eff_norm == pytest.approx(min(speed + 2.5, 1.0), abs=1e-9)
    router.feed("ext", None)
    router.modulate()
    r.reg.apply()
    assert not r.reg["shape.1.speed"].modulated


def test_a_route_on_an_unpublished_scheme_stays_in_the_table_and_moves_nothing(paired_rig):
    rig = paired_rig
    p = rig.reg["shape.1.bright"]
    data = {"schema": SCHEMA, "bindings": [
        {"source": "elsewhere:hat.N/hat.S", "target": p.id, "op": "push", "value": 0.5},
        {"source": "elsewhere:hat.N/hat.S", "target": "shape.1.speed", "op": "step", "value": 1.0}]}
    table = Bindings([Binding.from_json(d) for d in data["bindings"]])
    router = Router(rig.reg, table)
    assert router.lane("elsewhere:hat.N/hat.S")[1] == -1
    assert [b.source for b in table.bindings] == ["elsewhere:hat.N/hat.S"] * 2
    was = p.value
    router.modulate(dt=1 / 60)
    rig.reg.apply()
    assert p.value == was


def test_a_gate_holds_a_row_shut_until_a_fed_source_opens_it(tmp_path):
    # a closed gate leaves the row unmodulated; opening lands the depth, closing returns the base
    reg = rig().reg
    table = Bindings()
    r = Router(reg, table)
    table.add(Binding("hand:0", "shape.1.bright", "push", 0.5, when="hand:2"))
    p = reg["shape.1.bright"]
    p.set_norm(0.25)
    r.feed("hand", [1.0, 0.0, 0.0])          # gate lane 2 is off
    r.modulate()
    reg.apply()
    assert not p.modulated                   # nothing held it: the base stands
    base = p.value
    r.feed("hand", [1.0, 0.0, 1.0])          # gate on: the depth lands
    r.modulate()
    reg.apply()
    assert p.modulated and p.value > base
    assert p.norm == pytest.approx(0.25)     # the base itself never moved
    r.feed("hand", [1.0, 0.0, 0.0])          # let go: back to the base
    r.modulate()
    reg.apply()
    assert not p.modulated and p.value == pytest.approx(base)
    # a lane gate is shut in both passes; a fed hand gate opens
    reg = rig().reg
    table = Bindings()
    r = Router(reg, table)
    b = Binding("hand:0", "shape.1.bright", "push", 0.5, when="lane@analyzer:1")
    table.add(b)
    r.feed("hand", [1.0])
    assert not r.gated(b)                 # never opens, whatever the lanes say
    b.when = "hand:0"
    assert r.gated(b)
    # a threshold lane is a trigger and a gate
    deck = boot(tmp_path)
    reg, router = deck.reg, deck.router
    router.table.add_modifier("threshold", ["lane@analyzer:0"], reg)
    feed(router, analyzer(0.0))
    router.modulate()
    assert router.lane_kinds["mod"][1] == "trigger"
    assert router.gates["mod"] == [(1, "mod 1 threshold")]
    b = Binding("lane@analyzer:1", "shape.1.speed", "push", 0.5, when="mod:1")
    assert not router.gated(b)
    feed(router, analyzer(0.9))
    router.modulate()
    assert router.feeds["mod"][1] == 1.0 and router.gated(b)


def test_a_route_onto_a_meta_or_unmodulatable_param_does_nothing_and_keeps_no_follower(tmp_path):
    p = _pointed(deck_boot(tmp_path / "home"))
    (node,) = hold(p.one)                 # the analyzer the desk's band.ctl.* stand for
    feel = Motion("follow", atk=0.2, rel=0.2)
    dt = 1 / 60
    for deck in (p.one, p.two):
        reg, router, table = deck.reg, deck.router, deck.table
        table.set_routes([])
        gain, thr = reg["output.dim"], reg["band.ctl.3.thr"]
        gain_was, thr_was, analyzer_thr = gain.value, thr.value, node.chain.params[3].thr
        table.bindings.append(Binding("lane@analyzer:0", "output.dim", "push", 1.0, motion=feel))
        table.bindings.append(Binding("lane@analyzer:3", "band.ctl.3.thr", "push", 1.0, motion=feel))
        for _ in range(3):
            feed(router, lanes_at_ceiling())
            router.modulate(dt)
            reg.apply()
        assert not gain.modulated and gain.value == gain_was
        assert not thr.modulated and thr.value == thr_was
        assert node.chain.params[3].thr == analyzer_thr == thr.value
        # a live row keeps its feel: it glides in from the base, and does again once re-enabled
        live = Binding("lane@analyzer:0", "shape.1.bright", "push", 0.5, motion=feel)
        table.add(live)
        bright = reg["shape.1.bright"]
        feed(router, lanes_at_ceiling())
        router.modulate(dt)
        reg.apply()
        first = bright.eff_norm - bright.norm
        assert 0.0 < first < 0.5
        for _ in range(30):
            feed(router, lanes_at_ceiling())
            router.modulate(dt)
            reg.apply()
        assert bright.eff_norm - bright.norm > first
        live.enabled = False
        feed(router, lanes_at_ceiling())
        router.modulate(dt)
        reg.apply()
        assert not bright.modulated
        live.enabled = True
        feed(router, lanes_at_ceiling())
        router.modulate(dt)
        reg.apply()
        assert bright.eff_norm - bright.norm == pytest.approx(first)
        assert not gain.modulated and not thr.modulated
