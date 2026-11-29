"""Base and effective: modulate, apply, let go, folding object writes, non-finite values,
detents vs modulation, discrete hysteresis."""

import math

import pytest

from hyperspace import undo, writes
from hyperspace.params import Registry
from hyperspace.routing import Bindings
from registry._1 import frame as _frame
from registry._1 import modulation_rig  # noqa: F401 — the `rig` fixture


def test_a_non_finite_offset_is_dropped_and_named_and_the_base_stands(rig):
    """A non-finite offset is dropped (and named on `reg.nonfinite`); the value
    stays the base, and the next clean frame is clean."""
    from hyperspace.tapers import clamp

    assert clamp(math.nan, 0.0, 1.0) == 0.0
    assert clamp(math.inf, 0.0, 1.0) == 1.0 and clamp(-math.inf, 0.0, 1.0) == 0.0
    reg, *_ = rig
    speed, shape, inst = reg["view.speed"], reg["view.shape"], reg["view.instances"]
    base_speed, base_shape, base_inst = speed.base, shape.base, inst.base
    for p in (speed, shape, inst):
        p.modulate(math.nan)
    inst.modulate(math.inf)
    reg.apply()                                   # no ValueError: NaN to integer
    assert sorted(reg.nonfinite) == ["view.instances", "view.shape", "view.speed"]
    assert speed.value == pytest.approx(base_speed)
    assert shape.value == base_shape and inst.value == base_inst
    for p in (speed, shape, inst):
        p.modulate(0.0)
    reg.apply()                                   # a clean frame
    assert reg.nonfinite == []
    assert math.isfinite(speed._base) and shape.value == base_shape
    reg.apply()                                   # the sources left: the base comes back
    assert speed.value == pytest.approx(base_speed) and not speed.modulated


def test_offsets_sum_on_the_base_and_letting_go_writes_the_base_back(rig):
    reg, view, *_ = rig
    b = reg["view.bright"]
    b.set_value(1.0)
    base_norm = b.norm
    _frame(reg, (b, 0.25))
    assert b.modulated
    assert b.base == 1.0 and b.norm == base_norm          # the setting is untouched
    assert view.bright == pytest.approx(b.taper.map((base_norm + 0.25) * b.taper.steps))
    assert b.value > 1.0 and b.eff_norm > b.norm
    assert view.bright != 1.0
    # a snapshot saves the base, not the modulated value
    assert reg.snapshot(ids={"view.bright"}) == {"view.bright": 1.0}
    # two sources sum; the result clamps at the top of the throw
    _frame(reg, (b, 0.5), (b, 0.5))
    assert view.bright == b.taper.map(b.taper.steps)
    # nothing calls this frame: the object gets the base back
    _frame(reg)
    assert not b.modulated and view.bright == 1.0
    # the first modulate adopts what the object holds
    view.bright = 2.0
    b.modulate(0.0)
    assert b.modulated and b.base == pytest.approx(2.0)
    reg.apply()
    reg.apply()
    assert not b.modulated and view.bright == pytest.approx(2.0)


def test_every_setter_writes_the_base_and_every_reader_shows_it_under_a_source(rig):
    reg, view, *_ = rig
    b = reg["view.bright"]
    b.set_value(1.0)
    _frame(reg, (b, 0.1))
    b.set_norm(0.2)                            # a fader / MIDI knob while modulated
    assert b.norm == pytest.approx(0.2)        # …lands on the base
    _frame(reg, (b, 0.1))
    assert b.eff_norm == pytest.approx(0.3, abs=1.5 / b.steps)
    b.step(10)
    assert b.position() == 30
    b.set(b.taper.map(50))                     # raw set() too
    assert b.position() == 50
    assert b.text() == b.fmt(b.taper.map(50))  # the readout shows the setting
    _frame(reg)
    assert view.bright == b.taper.map(50)


def test_a_write_to_the_object_behind_a_modulated_param_folds_into_the_base(rig):
    """The rotation integrator adds to ang every frame; a lane adds a phase offset."""
    reg, view, *_ = rig
    ph = reg["rot.phase.XY"]
    view.ang[0] = 0.0
    _frame(reg, (ph, 0.25))                    # a quarter turn of offset
    assert view.ang[0] == pytest.approx(math.pi / 2)
    view.ang[0] += 0.1                         # the integrator's step, written raw
    _frame(reg, (ph, 0.25))
    assert view.ang[0] == pytest.approx(math.pi / 2 + 0.1)
    _frame(reg)                                # offset removed: only the spin remains
    assert view.ang[0] == pytest.approx(0.1)
    # any other raw write to a modulated object is taken as a delta too —
    # in the param's normalized (here: log) space, so the base moves by the
    # same ratio the object did. Absolute writes belong to set()/restore().
    b = reg["view.bright"]
    b.set_value(1.0)
    _frame(reg, (b, 0.1))
    before = b.eff_norm
    view.bright = 2.0
    _frame(reg, (b, 0.1))
    assert b.norm == pytest.approx(b._norm_of(1.0) + b._norm_of(2.0) - before, abs=1e-9)


class _Box(writes.Observed):
    a = 0.0


def _lane_rig():
    """One linear 0..1 param on an observed box, and an undo stack over it."""
    box, reg = _Box(), Registry()
    reg.continuous("x.a", "A", *writes.cell(box, "a"), group="view")
    return box, reg, undo.Undo(reg, Bindings([]))


def test_follow_moves_object_and_base_once_and_makes_no_undo_step():
    box, reg, stack = _lane_rig()
    p = reg["x.a"]
    box.a = 0.2
    stack.tick(0.0)
    stack.tick(10.0)
    stack.stack.clear()
    # unmodulated: object and base are the one value, moved once, and marked
    seen = writes.serial()
    p.follow(0.45)
    assert writes.serial() > seen
    assert box.a == 0.45 and p.base == 0.45 and not p.modulated
    p.modulate(0.0)
    p.apply()
    assert box.a == pytest.approx(0.45)             # nothing adopted twice
    p.apply()
    assert box.a == pytest.approx(0.45) and not p.modulated
    # modulated: both move by the same delta; the next landing adds the offset to the new base
    p.modulate(0.1)
    p.apply()
    assert box.a == pytest.approx(0.55) and p.base == pytest.approx(0.45)
    seen = writes.serial()
    p.follow(0.75)
    assert writes.serial() > seen
    assert box.a == 0.75 and p.base == pytest.approx(0.65)
    p.modulate(0.1)
    p.apply()
    assert box.a == pytest.approx(0.75)             # not 0.85: no double adoption
    p.apply()                                       # let go: the base has the move in it
    assert box.a == pytest.approx(0.65) and not p.modulated
    # a run of follows (a dive) opens no undo step
    p.follow(0.3)
    stack.tick(11.0)
    for k in range(20):
        p.follow(0.3 + 0.01 * k)
        stack.tick(11.5 + 0.05 * k)
    stack.tick(30.0)
    stack.tick(40.0)
    assert not stack.stack
    # while a setting made by hand is one
    p.set(0.9)
    stack.tick(41.0)
    stack.tick(50.0)
    assert len(stack.stack) == 1


def test_user_setters_snap_to_detents_and_modulation_does_not(rig):
    reg, view, *_ = rig
    b = reg["view.bright"]
    b.set_norm(0.5)
    assert b.position() == 50 and view.bright == b.taper.map(50)
    b.set_value(1.0)  # unity sits on the detent exactly
    assert b.position() == b.taper.unity and view.bright == 1.0
    b.set_value(999.0)  # clamped to the top of the throw
    assert b.position() == b.steps
    assert b.text() == "4.00×"
    # set_value lands between two detents on the nearer one
    mid = (b.taper.map(50) + b.taper.map(51)) / 2
    b.set_value(mid * 0.999)
    assert view.bright == b.taper.map(50)
    # modulation is float mapped, not detented: every tiny offset is a distinct value
    b.set_value(1.0)
    seen = set()
    for i in range(20):
        _frame(reg, (b, 0.001 * i))
        seen.add(view.bright)
    assert len(seen) == 20


def test_restore_lands_a_saved_continuous_value_raw(rig):
    reg, view, *_ = rig
    b = reg["view.bright"]
    odd = 1.0137                                   # between two detents
    assert b.taper.map(b.taper.unmap(odd)) != odd
    assert reg.restore({"view.bright": odd}) == []
    assert view.bright == odd and b.base == odd
    # under a performer the base keeps its place between detents
    _frame(reg, (b, 0.0))
    assert b.modulated and b.base == pytest.approx(odd, rel=1e-9)
    assert view.bright == pytest.approx(odd, rel=1e-9)
    _frame(reg)
    assert not b.modulated and view.bright == pytest.approx(odd, rel=1e-9)
    assert reg.snapshot(ids={"view.bright"})["view.bright"] == pytest.approx(odd, rel=1e-9)


def test_discrete_targets_follow_a_lane_with_hysteresis(rig):
    reg, view, *_ = rig
    f = reg["view.faces"]
    f.set(False)
    _frame(reg, (f, 0.5))
    assert view.faces is False                 # below ON
    _frame(reg, (f, 0.65))
    assert view.faces is True
    _frame(reg, (f, 0.5))
    assert view.faces is True                  # holds until below OFF
    _frame(reg, (f, 0.35))
    assert view.faces is False
    s = reg["view.shape"]
    s.set(0)
    n = s.steps
    _frame(reg, (s, 0.5 / n))                  # exactly half a choice: deadband holds
    assert view.shape == 0
    _frame(reg, (s, 0.7 / n))
    assert view.shape == 1
    _frame(reg, (s, 0.4 / n))                  # back inside the deadband: still 1
    assert view.shape == 1
    inst = reg["view.instances"]
    inst.set_value(1)
    _frame(reg, (inst, 2.0 / inst.steps))
    assert view.instances == 3 and isinstance(view.instances, int)
    _frame(reg)
    assert view.shape == 0 and view.instances == 1 and view.faces is False
    t = reg["camera.reset"]
    view.yaw = 1.0
    _frame(reg, (t, 0.3))
    assert view.yaw == 1.0
    _frame(reg, (t, 0.8))
    assert view.yaw == 0.0                     # fired
    view.yaw = 1.0
    _frame(reg, (t, 0.9))
    assert view.yaw == 1.0                     # still high: no second fire
    _frame(reg, (t, 0.3))
    _frame(reg, (t, 0.9))
    assert view.yaw == 0.0                     # re-armed below OFF, fired again
