"""Tapers: the position <-> value map every fader and saved depth is measured along."""

from __future__ import annotations

import itertools
import math

import pytest
from support.faces_view import copies_of
from support.params import make

from hyperspace import fx, tapers
from hyperspace.params import Kind, Registry

_SHIPPED = fx.FxState()


@pytest.fixture()
def rig(tmp_path):
    return make(tmp_path)


@pytest.fixture(scope="module")
def shipped() -> tuple[fx.FxState, Registry]:
    """The shipped effects declared once for the module, bound to `state.values`."""
    r = Registry()
    fx.declare(r, _SHIPPED)
    return _SHIPPED, r


def detent(r: Registry, state: fx.FxState, name: str, key: str) -> tuple[float, float]:
    """`key`'s value and one detent on, by the registry's own `Param.step`
    (the taper, log or linear, wrapped or not) — one down from the top,
    where a step up is a no-op. Leaves the value as it found it."""
    v = state.values[name]
    par = r[f"{name}.{key}"]
    before = v[key]
    par.step(1)
    if v[key] == before:
        par.step(-1)
    after = v[key]
    v[key] = before
    return before, after


@pytest.mark.parametrize("taper", [fx.T_SPEED, fx.amount_taper(2.0), fx.amount_taper(0.05),
                                   tapers.exp_signed(100, 160), tapers.exp_amount(3.1416, 8),
                                   "registry"],
                         ids=["speed", "amount 2", "amount 0.05", "signed 100/160", "amount π",
                              "every continuous param"])
def test_every_taper_round_trips_on_every_detent(taper, rig):
    """The law every taper keeps: unmap(map(p)) == p over the whole throw,
    and map is strictly increasing in a float position (a lane's). On a
    built registry every continuous param's position and norm round-trip."""
    if taper == "registry":
        reg = rig[0]
        for p in reg:
            if p.kind is not Kind.CONTINUOUS:
                continue
            for pos in range(0, p.steps + 1, max(p.steps // 25, 1)):
                p.set_position(pos)
                assert p.position() == pos, f"{p.id} walks sideways at {pos}"
                u = p.norm
                p.set_norm(u)
                assert p.norm == pytest.approx(u, abs=1e-12), p.id
            p.set_norm(0.0)
            assert p.position() == 0
            p.set_norm(1.0)
            assert p.position() == p.steps
        return
    for p in range(taper.steps + 1):
        assert taper.unmap(taper.map(p)) == p, p
    ys = [taper.map(k / 4) for k in range(4 * taper.steps + 1)]
    assert all(b > a for a, b in itertools.pairwise(ys))


def test_a_shipped_knob_default_sits_one_detent_from_its_neighbour(shipped):
    """`detent` is one detent everywhere: up one, or down one from the top
    (fade's level, palette's ends and its anchors sit there by default) —
    never two."""
    state, r = shipped
    fade = state.specs["fade.1"].params[0]
    assert fade.key == "level" and state.values["fade.1"]["level"] == fade.hi
    assert detent(r, state, "palette.1", "anchors") == (4, 3)
    for name, spec in state.specs.items():
        for p in spec.params:
            if p.choices:
                continue
            par = r[f"{name}.{p.key}"]
            before, after = detent(r, state, name, p.key)
            k0 = par.position()
            state.values[name][p.key] = after
            k1 = par.position()
            state.values[name][p.key] = before
            assert (k1 - k0) % par.steps in (1, par.steps - 1), (name, p.key, before, after)


def test_the_signed_taper_has_its_stop_in_the_middle_and_any_speed_lands_off_it():
    t = fx.T_SPEED
    assert t.steps == 2 * fx.SPEED_SIDE
    assert t.map(0) == -fx.SPEED_MAX and t.map(t.steps) == fx.SPEED_MAX
    assert t.map(fx.SPEED_SIDE) == 0.0 and t.unmap(0.0) == fx.SPEED_SIDE
    assert t.map(t.unity) == 1.0 and t.map(fx.SPEED_SIDE - fx.SPEED_UNITY) == -1.0
    # continuous through the stop: the ramp to the first step, no jump
    one = t.map(fx.SPEED_SIDE + 1)
    assert 0 < one < 0.01
    assert t.map(fx.SPEED_SIDE + 0.5) == pytest.approx(one / 2)
    assert t.map(fx.SPEED_SIDE - 0.5) == pytest.approx(-one / 2)
    # a tiny speed is not the stop (it lands one step out), a NaN is
    assert t.unmap(1e-6) == fx.SPEED_SIDE + 1 and t.unmap(-1e-6) == fx.SPEED_SIDE - 1
    assert t.unmap(math.nan) == fx.SPEED_SIDE


def test_the_amount_taper_is_hard_off_at_zero_and_any_amount_is_on():
    t = fx.amount_taper(2.0)
    assert t.steps == fx.AMOUNT_OCTAVES * tapers.OCT
    assert t.map(0) == 0.0 and t.map(t.steps) == 2.0
    assert t.map(1) == pytest.approx(2.0 * 2 ** ((1 - t.steps) / tapers.OCT))
    assert t.map(0.5) == pytest.approx(t.map(1) / 2)       # the ramp
    assert t.unmap(0.0) == 0 and t.unmap(-1.0) == 0 and t.unmap(math.nan) == 0
    assert t.unmap(1e-9) == 1                              # on, however little
    assert t.unmap(t.map(100)) == 100 and t.map(100) == pytest.approx(2.0 / 32)
    assert fx.amount_taper(2.0) is t                       # one per hi


def test_the_other_shapes_keep_their_ends():
    z = tapers.exp_zero(100, 160)
    assert z.map(0) == 0.0 and z.map(100) == 1.0
    assert z.unmap(0.0) == 0 and z.unmap(1e-9) == 1       # any positive value, one step up
    pure = tapers.exp_pure(60, 100)
    assert all(pure.map(p) > 0 for p in range(pure.steps + 1))
    assert pure.unmap(0.0) == 0 and pure.map(0) > 0       # never reaches 0
    db = tapers.T_TRIM
    assert db.map(0) == -math.inf and db.unmap(-math.inf) == 0
    assert math.isfinite(db.map(1))
    s = fx.T_SPEED                                         # a float position crosses the stop
    side = fx.SPEED_SIDE
    below, at, above = s.map(side - 0.25), s.map(side), s.map(side + 0.25)
    assert below < at == 0.0 < above
    assert above == pytest.approx(-below)
    d = tapers.T_DYN
    assert d.map(0) == 0.0
    assert d.map(1) == pytest.approx(0.06, abs=0.005)
    assert d.map(d.steps) == pytest.approx(4.0)


def test_a_count_taper_reaches_every_whole_count(rig):
    """The range is 0–4096 on a count taper — every count to 64 one detent
    apart, then 40 detents a doubling — whole numbers only, modulated or not."""
    from hyperspace.tapers import T_INSTANCES

    reg, view, *_ = rig
    inst = reg["instances.1.count"]
    assert (inst.lo, inst.hi) == (0, 4096) and inst.modulatable and inst.persist
    assert inst.taper is T_INSTANCES and inst.integer and inst.steps == 304
    assert copies_of(view).count == 1                      # the default stays 1
    inst.set_norm(0.0)                  # the knob's bottom, the slider's left end
    assert copies_of(view).count == 0 and isinstance(copies_of(view).count, int)
    assert inst.norm == 0.0
    inst.step(1)
    assert copies_of(view).count == 1
    for n in range(65):                 # every count to 64 is a detent
        inst.set_value(n)
        assert copies_of(view).count == n and inst.position() == n
    inst.step(40)                       # then 40 detents double it
    assert copies_of(view).count == 128
    counts = [T_INSTANCES.map(p) for p in range(inst.steps + 1)]
    assert counts == sorted(set(counts)) and counts[-1] == 4096
    assert all(T_INSTANCES.unmap(c) == p for p, c in enumerate(counts))
    assert all(isinstance(T_INSTANCES.map(p + 0.37), int) for p in range(0, 304, 7))
    # a lane rides it in whole copies
    inst.set_value(10)
    inst.modulate(0.1)
    inst.apply()
    assert isinstance(copies_of(view).count, int) and copies_of(view).count == T_INSTANCES.map(10 + 30)
    inst.apply()                        # the lane let go: the base comes back
    assert copies_of(view).count == 10
    # zero is a value like any other to a snapshot
    inst.set_value(0)
    snap = reg.snapshot("instances")
    inst.set_value(7)
    reg.restore(snap)
    assert copies_of(view).count == 0
