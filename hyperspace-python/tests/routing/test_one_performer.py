"""The referee: one performer per param, at the door and on every load."""

import json
import math

import pytest
from support.paired_axes import ScriptedPad, rig  # noqa: F401
from support.presses import deliver
from support.routing import legacy6_routes
from support.routing import rig as registry_rig

from hyperspace import loadable, routing
from hyperspace.loadable import LoadedPatch
from hyperspace.pads import lanes
from hyperspace.routing import Binding, Bindings, Owned, Router
from hyperspace.view import shape_of

UP_DOWN = "pair:hat.N/hat.S"
TARGET = "shape.1.speed"


def house(**kw) -> Bindings:
    t = Bindings.factory(**kw)
    t.set_routes(legacy6_routes())
    return t


def _hand_rig():
    r = registry_rig()
    router = Router(r.reg, Bindings())
    return r, router, router.table


def test_a_target_has_one_performer():
    """`add` on an owned target raises `Owned` carrying the owner and the
    row that asked, and the table is untouched; `replace_owner` swaps them
    and returns what it removed; a free target takes a row silently."""
    _r, _router, t = _hand_rig()
    first = t.add(Binding("hand:0", "shape.1.bright", "position"))
    second = Binding("hand:1", "shape.1.bright", "push", 0.5)
    with pytest.raises(Owned) as e:
        t.add(second)
    assert e.value.existing is first and e.value.new is second
    assert "shape.1.bright is already performed by hand 0 positions" in str(e.value)
    assert t.routes() == [first] and t.owner("shape.1.bright") is first
    assert [b for b in t.bindings if b.is_performer] == [first]
    # a different target is free; the same row again is its own owner
    t.add(Binding("hand:0", "shape.1.speed", "position"))       # one hand, two params
    assert t.replace_owner(first) is None
    assert t.replace_owner(second) is first
    assert t.routes_to("shape.1.bright") == [second] and t.owner("shape.1.bright") is second
    assert len(t.routes()) == 2
    # `bind` is the learn's door: the same referee
    with pytest.raises(Owned):
        t.bind(Binding("hand:2", "shape.1.bright", "position"))


def test_disabled_rows_own_nothing_and_waking_onto_a_taken_target_stays_off():
    _r, _router, t = _hand_rig()
    a = t.add(Binding("hand:0", "shape.1.bright", "position"))
    t.enable(a, False)
    assert t.owner("shape.1.bright") is None and not a.is_performer
    b = t.add(Binding("hand:1", "shape.1.bright", "push", 0.3))   # released: free to take
    with pytest.raises(Owned) as e:
        t.enable(a)                                            # waking: asks, stays off
    assert e.value.existing is b and not a.enabled
    t.enable(b, False)
    t.enable(a)                                                # free again: wakes
    assert a.enabled and t.owner("shape.1.bright") is a
    # a disabled row may join an owned target; a MIDI row is not a performer
    t.add(Binding("lane@analyzer:0", "shape.1.bright", "push", 0.2, enabled=False))
    t.add(Binding("cc:0:7", "shape.1.bright", "abs"))
    assert t.owner("shape.1.bright") is a


def test_replace_owner_is_the_one_door_onto_a_taken_target():
    """Every *Replace* — a new route, a held learn, a row retargeted, a
    row waking — is `replace_owner`. It removes whoever owns the target
    *at commit*, not whoever did when the question was asked: a row that
    landed while the prompt was up goes too, and exactly one owner
    remains. A row already in the table is retargeted / woken in place."""
    _r, _router, t = _hand_rig()
    first = t.add(Binding("hand:0", "shape.1.bright", "position"))
    # a new row (add_route / a learn), with the race: the owner changed
    # after the question was asked
    asked = Binding("lfo:0", "shape.1.bright", "push", 0.5)
    t.remove(first)
    other = t.add(Binding("lane@analyzer:2", "shape.1.bright", "push", 0.1))
    assert t.replace_owner(asked) is other                             # whoever holds it now
    assert t.owner("shape.1.bright") is asked and [b for b in t.bindings if b.is_performer] == [asked]
    # a retarget in place: `b` keeps its identity, gains the target
    mover = t.add(Binding("hand:3", "shape.1.speed", "position"))
    assert t.replace_owner(mover, target="shape.1.bright") is asked
    assert mover.target == "shape.1.bright" and t.owner("shape.1.bright") is mover
    assert t.owner("shape.1.speed") is None and t.routes() == [mover]
    # a retarget onto a free target is a plain move; onto its own, nothing
    assert t.replace_owner(mover, target="shape.1.depth4") is None
    assert mover.target == "shape.1.depth4" and t.replace_owner(mover) is None
    # a wake in place: the sleeping row comes on, the owner goes
    sleeper = t.add(Binding("hand:5", "shape.1.depth4", "push", 0.2, enabled=False))
    assert t.owner("shape.1.depth4") is mover
    assert t.replace_owner(sleeper) is mover
    assert sleeper.enabled and t.owner("shape.1.depth4") is sleeper and mover not in t.bindings
    # a table built by hand with two owners: the impossible remains, and says so
    t.bindings += [Binding("hand:1", "view.zoom", "position"), Binding("hand:2", "view.zoom", "position")]
    with pytest.raises(Owned):
        t.replace_owner(Binding("hand:6", "view.zoom", "position"))
    # the edit cleared the notices, as any edit does
    assert t.dropped == [] and t.notes == []


def test_a_load_keeps_the_first_performer_and_lists_the_rest_as_dropped(tmp_path):
    r = registry_rig(tmp_path=tmp_path, full=True)
    router = Router(r.reg, house())
    d = tmp_path / "loadable"
    d.mkdir()
    (d / "twice.json").write_text(json.dumps({
        "schema": loadable.SAVE_SCHEMA, "name": "twice", "values": {}, "routes": [
            Binding("hand:7", "shape.1.bright", "position").to_json(),
            Binding("hand:1", "shape.1.bright", "position", when="hand:14").to_json()]}))
    assert LoadedPatch(r.lib, r.reg, router).load("twice") == []   # a gate is no exemption
    assert [b.source for b in router.table.routes()] == ["hand:7"]
    assert [b.source for b, _ in router.table.dropped] == ["hand:1"]
    router.table.remove(router.table.routes()[0])
    assert router.table.dropped == []


def test_a_file_load_keeps_pole_rows_and_a_pair_route_both_acting(rig, tmp_path):  # noqa: F811
    path = tmp_path / "with-pair.json"
    path.write_text(json.dumps({"schema": routing.SCHEMA, "profile": "apc40", "bindings": [
        {"source": "hat:N", "target": "shape.1.bright", "op": "step", "value": 3.0},
        {"source": UP_DOWN, "target": TARGET, "op": "step", "value": 1.0}]}))
    table = Bindings.load(path)
    assert {b.source for b in table.bindings} >= {"hat:N", UP_DOWN}
    # a patch's route on a mapped pole, as a load sets it
    rig.table.set_routes([Binding(UP_DOWN, TARGET, "push", 0.5)])
    assert rig.table.owner(TARGET).source == UP_DOWN
    assert any(b.source == "hat:N" for b in rig.table.bindings)
    # the pole's step row and the pair's route both act on one press
    bright, speed = rig.reg["shape.1.bright"], rig.reg[TARGET]
    pad = ScriptedPad()
    pad.frame()
    deliver(rig.router, pad, 0.0)
    rig.router.modulate(dt=1 / 60)
    rig.reg.apply()
    bright0, speed0 = bright.position(), speed.value
    pad.frame(hat=lanes.HAT_UP)
    deliver(rig.router, pad, 0.1)
    rig.router.modulate(dt=1 / 60)
    rig.reg.apply()
    assert bright.position() != bright0
    assert speed.value != speed0


def test_a_relative_writer_on_the_base_holds_under_modulation():
    """Simulation 1 (the Param-level fact the writers rely on): a relative
    writer that reads the *base* and writes it back moves the base by exactly its delta while a performer rides on
    top — the offset never folds in. Reading the effective value instead
    is a runaway (+0.32 asked as +0.01 per frame)."""
    r = registry_rig()
    p = r.reg["shape.1.scale"]
    p.set_value(1.0)
    router = Router(r.reg, Bindings([Binding("hand:0", "shape.1.scale", "push", 0.3)]))
    router.feed("hand", [1.0])
    for _ in range(20):
        p.set_value(p.base * 1.01)            # the scroll wheel, on the base
        router.modulate()
        r.reg.apply()
    assert p.base == pytest.approx(1.01 ** 20, rel=1e-9)
    assert p.eff_norm == pytest.approx(p.norm + 0.3, abs=1e-9)
    router.feed("hand", None)
    router.modulate()
    r.reg.apply()
    assert shape_of(r.view).zoom == pytest.approx(1.01 ** 20, rel=1e-9)   # lands where the scroll put it


def test_two_position_rows_on_one_target_is_impossible():
    """Simulation 2: two `span` rows summed their departures — both hands
    at 0.2 read 0.00. The second row now raises; with one row the fader
    is where the hand is."""
    r, router, t = _hand_rig()
    p = r.reg["shape.1.bright"]
    p.set_norm(0.5)
    t.add(Binding("hand:0", "shape.1.bright", "position"))
    with pytest.raises(Owned):
        t.add(Binding("hand:1", "shape.1.bright", "position"))
    router.feed("hand", [0.2, 0.2])
    router.modulate()
    r.reg.apply()
    assert p.eff_norm == pytest.approx(0.2, abs=1e-3)


def test_a_knob_moves_the_return_value_under_a_hand():
    """Simulation 3: a learned hand's `drive` rewrote the base every frame,
    so the APC knob on the same param was dead. A MIDI `abs` row is a
    scene-setter, not a performer: it coexists with the hand's position
    row, moves the *base*, and the hand positions on top — the knob's
    value is what shows when the hand leaves."""
    r, router, t = _hand_rig()
    p = r.reg["shape.1.bright"]
    p.set_norm(0.5)
    hand = t.add(Binding("hand:0", "shape.1.bright", "position"))
    t.bind(Binding("cc:0:48", "shape.1.bright", "abs"))            # no Owned: not a performer
    assert t.owner("shape.1.bright") is hand and t.for_param("shape.1.bright").is_midi
    router.feed("hand", [0.8])
    router.modulate()
    r.reg.apply()
    assert p.eff_norm == pytest.approx(0.8, abs=1e-3) and p.norm == pytest.approx(0.5)
    p.set_norm(0.3)                                               # the knob turns
    router.modulate()
    r.reg.apply()
    assert p.norm == pytest.approx(0.3)                           # the base moved
    assert p.eff_norm == pytest.approx(0.8, abs=1e-3)             # the hand still positions
    router.feed("hand", [math.nan])                               # the hand leaves
    router.modulate()
    r.reg.apply()
    assert not p.modulated and p.norm == pytest.approx(0.3)       # the knob's value shows


def test_a_hand_cannot_own_a_target_twice():
    """Simulation 4: a hand `abs` row plus a hand `mod` row on one target
    doubled the reading (0.5 → 1.00). The second row raises whatever its
    op; the hand's 0.5 is 0.5."""
    r, router, t = _hand_rig()
    p = r.reg["shape.1.bright"]
    t.add(Binding("hand:0", "shape.1.bright", "position"))
    with pytest.raises(Owned):
        t.add(Binding("hand:0", "shape.1.bright", "push", 1.0))
    router.feed("hand", [0.5])
    router.modulate()
    r.reg.apply()
    assert p.eff_norm == pytest.approx(0.5, abs=1e-3)
