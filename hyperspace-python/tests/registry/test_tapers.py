"""Tapers: the position <-> value map every fader and saved depth is measured along."""

from __future__ import annotations

import itertools
import math

import pytest
from support.params import make

from hyperspace import fx, tapers
from hyperspace.params import Kind, Registry


def _taper_laws(taper):
    """unmap(map(p)) == p on every detent; map strictly increasing in a float position."""
    for p in range(taper.steps + 1):
        assert taper.unmap(taper.map(p)) == p, p
    ys = [taper.map(k / 4) for k in range(4 * taper.steps + 1)]
    assert all(b > a for a, b in itertools.pairwise(ys))


def _registry_laws(tmp_path):
    """norm -> set_norm -> norm is the identity on every detent of every continuous param."""
    reg = make(tmp_path)[0]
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


@pytest.mark.parametrize("subject", [fx.T_SPEED, fx.amount_taper(2.0), fx.amount_taper(0.05),
                                     tapers.exp_signed(100, 160), tapers.exp_amount(3.1416, 8),
                                     "registry"],
                         ids=["speed", "amount 2", "amount 0.05", "signed 100/160", "amount π",
                              "every registry param"])
def test_every_taper_round_trips_on_every_detent(subject, tmp_path):
    if isinstance(subject, str):
        _registry_laws(tmp_path)
    else:
        _taper_laws(subject)


# the shipped effects, declared once for the module (no GL)
_SHIPPED = fx.FxState()


@pytest.fixture(scope="module")
def shipped() -> tuple[fx.FxState, Registry]:
    r = Registry()
    fx.declare(r, _SHIPPED)
    return _SHIPPED, r


def detent(r: Registry, state: fx.FxState, name: str, key: str) -> tuple[float, float]:
    """`key`'s value and one detent on, by the registry's own `Param.step`
    (the taper, log or linear, wrapped or not) — one down from the top,
    where a step up is a no-op. Leaves the value as it found it."""
    v = state.values[name]
    par = r[f"fx.{name}.{key}"]
    before = v[key]
    par.step(1)
    if v[key] == before:
        par.step(-1)
    after = v[key]
    v[key] = before
    return before, after


def test_a_shipped_knob_default_sits_one_detent_from_its_neighbour(shipped):
    """`detent` is one detent everywhere: up one, or down one from the top
    (fade's level, palette's ends and its anchors sit there by default) —
    never two."""
    state, r = shipped
    fade = state.specs["fade"].params[0]
    assert fade.key == "level" and state.values["fade"]["level"] == fade.hi
    assert detent(r, state, "palette", "anchors") == (4, 3)
    for name, spec in state.specs.items():
        for p in spec.params:
            if p.choices:
                continue
            par = r[f"fx.{name}.{p.key}"]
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
    # exp_zero: hard off at 0, any positive value one step up
    z = tapers.exp_zero(80, 120)
    assert z.map(0) == 0.0 and z.unmap(0.0) == 0 and z.unmap(-1.0) == 0
    assert z.unmap(1e-9) == 1
    # exp_pure: never off, however far down the throw
    p = tapers.exp_pure(60, 100)
    assert all(p.map(k) > 0 for k in range(p.steps + 1))
    assert p.unmap(0.0) == 0 and p.map(0) > 0
    # lin_db: the bottom position is a true -inf, and -inf reads back as the bottom
    d = tapers.T_TRIM
    assert d.map(0) == -math.inf and d.unmap(-math.inf) == 0
    assert d.map(1) == tapers.T_TRIM_LO and d.map(d.steps) == tapers.T_TRIM_HI
    # exp_signed: a float position crosses the stop without a jump
    s = tapers.exp_signed(100, 160)
    one = s.map(161)
    assert s.map(160) == 0.0 and 0 < one < 0.05
    assert s.map(160.5) == pytest.approx(one / 2) and s.map(159.5) == pytest.approx(-one / 2)
    assert s.map(159.99) < 0 < s.map(160.01)
    # the dynamics taper spans 0.06x to 4x
    dyn = tapers.T_DYN
    assert dyn.map(0) == 0.0
    assert dyn.map(1) == pytest.approx(0.06, abs=0.01)
    assert dyn.map(dyn.steps) == pytest.approx(4.0)


def test_a_count_taper_reaches_every_whole_count(tmp_path):
    """Every count to 64 is a detent, then 40 detents a doubling, whole
    numbers only, modulated or not; zero survives a snapshot."""
    T_INSTANCES = tapers.T_INSTANCES
    reg, view, *_ = make(tmp_path)
    inst = reg["view.instances"]
    assert (inst.lo, inst.hi) == (0, 4096) and inst.modulatable and inst.persist
    assert inst.taper is T_INSTANCES and inst.integer and inst.steps == 304
    assert view.instances == 1                      # the default stays 1
    inst.set_norm(0.0)                  # the knob's bottom, the slider's left end
    assert view.instances == 0 and isinstance(view.instances, int)
    assert inst.norm == 0.0
    inst.step(1)
    assert view.instances == 1
    for n in range(65):                 # every count to 64 is a detent
        inst.set_value(n)
        assert view.instances == n and inst.position() == n
    inst.step(40)                       # then 40 detents double it
    assert view.instances == 128
    counts = [T_INSTANCES.map(p) for p in range(inst.steps + 1)]
    assert counts == sorted(set(counts)) and counts[-1] == 4096
    assert all(T_INSTANCES.unmap(c) == p for p, c in enumerate(counts))
    assert all(isinstance(T_INSTANCES.map(p + 0.37), int) for p in range(0, 304, 7))
    # a lane rides it in whole copies
    inst.set_value(10)
    inst.modulate(0.1)
    inst.apply()
    assert isinstance(view.instances, int) and view.instances == T_INSTANCES.map(10 + 30)
    inst.apply()                        # the lane let go: the base comes back
    assert view.instances == 10
    # zero is a value like any other to a snapshot
    inst.set_value(0)
    snap = reg.snapshot("view")
    inst.set_value(7)
    reg.restore(snap)
    assert view.instances == 0
