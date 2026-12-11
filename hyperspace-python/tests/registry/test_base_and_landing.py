"""Base and effective: modulate, apply, let go, folding object writes, non-finite
values, detents vs modulation, discrete hysteresis."""

import math

import pytest
from support.faces_view import copies_of
from support.params import make
from support.undo import SETTLE, boot, frames

from hyperspace import writes
from hyperspace.view import shape_of


@pytest.fixture()
def rig(tmp_path):
    return make(tmp_path)


def _frame(reg, *mods):
    """One frame: every source calls modulate, then the registry applies."""
    for p, u in mods:
        p.modulate(u)
    reg.apply()


def test_a_non_finite_offset_is_dropped_and_named_and_the_base_stands(rig):
    """A non-finite offset is dropped (and named on `reg.nonfinite`); the value
    stays the base, and the next clean frame is clean."""
    from hyperspace.tapers import clamp

    assert clamp(math.nan, 0.0, 1.0) == 0.0
    assert clamp(math.inf, 0.0, 1.0) == 1.0 and clamp(-math.inf, 0.0, 1.0) == 0.0
    reg, *_ = rig
    speed, shape, inst = reg["shape.1.speed"], reg["shape.1.form"], reg["instances.1.count"]
    base_speed, base_shape, base_inst = speed.base, shape.base, inst.base
    for p in (speed, shape, inst):
        p.modulate(math.nan)
    inst.modulate(math.inf)
    reg.apply()                                   # no ValueError: NaN to integer
    assert sorted(reg.nonfinite) == ["instances.1.count", "shape.1.form", "shape.1.speed"]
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
    b = reg["shape.1.bright"]
    b.set_value(1.0)
    base_norm = b.norm
    _frame(reg, (b, 0.25))
    assert b.modulated
    assert shape_of(view).bright != 1.0
    assert reg.snapshot(ids={"shape.1.bright"}) == {"shape.1.bright": 1.0}   # the base, not the lane
    assert b.base == 1.0 and b.norm == base_norm          # the setting is untouched
    assert shape_of(view).bright == pytest.approx(b.taper.map((base_norm + 0.25) * b.taper.steps))
    assert b.value > 1.0 and b.eff_norm > b.norm
    # two sources sum; the result clamps at the top of the throw
    _frame(reg, (b, 0.5), (b, 0.5))
    assert shape_of(view).bright == b.taper.map(b.taper.steps)
    # nothing calls this frame: the object gets the base back
    _frame(reg)
    assert not b.modulated and shape_of(view).bright == 1.0


def test_every_setter_writes_the_base_and_every_reader_shows_it_under_a_source(rig):
    reg, view, *_ = rig
    b = reg["shape.1.bright"]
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
    assert shape_of(view).bright == b.taper.map(50)


def test_a_write_to_the_object_behind_a_modulated_param_folds_into_the_base(rig):
    """The rotation integrator adds to ang every frame; a lane adds a phase offset."""
    reg, view, *_ = rig
    ph = reg["shape.1.phase.XY"]
    shape_of(view).ang[0] = 0.0
    _frame(reg, (ph, 0.25))                    # a quarter turn of offset
    assert shape_of(view).ang[0] == pytest.approx(math.pi / 2)
    shape_of(view).ang[0] += 0.1                         # the integrator's step, written raw
    _frame(reg, (ph, 0.25))
    assert shape_of(view).ang[0] == pytest.approx(math.pi / 2 + 0.1)
    _frame(reg)                                # offset removed: only the spin remains
    assert shape_of(view).ang[0] == pytest.approx(0.1)
    # any other raw write to a modulated object is taken as a delta too —
    # in the param's normalized (here: log) space, so the base moves by the
    # same ratio the object did. Absolute writes belong to set()/restore().
    b = reg["shape.1.bright"]
    b.set_value(1.0)
    _frame(reg, (b, 0.1))
    before = b.eff_norm
    shape_of(view).bright = 2.0
    _frame(reg, (b, 0.1))
    assert b.norm == pytest.approx(b._norm_of(1.0) + b._norm_of(2.0) - before, abs=1e-9)


def test_follow_moves_object_and_base_once_and_makes_no_undo_step(tmp_path):
    rig = boot(tmp_path / "home")
    reg, view = rig.reg, rig.view
    p = reg["shape.1.position.x"]
    p.set_value(1.0)
    frames(rig, SETTLE)
    rig.undo.clear()
    # unmodulated: the object and the base move together
    mark = writes.serial()
    p.follow(1.5)
    assert writes.serial() > mark
    assert shape_of(view).pan[0] == pytest.approx(1.5) and p.base == pytest.approx(1.5)
    assert not p.modulated
    # a run of follows (a dive) opens no undo step
    for _ in range(5):
        p.follow(p.value + 0.1)
    frames(rig, SETTLE)
    assert rig.undo.stack == [] and rig.undo.redos == []
    assert shape_of(view).pan[0] == pytest.approx(2.0) and p.base == pytest.approx(2.0)
    # modulated: the base takes the delta once; the next apply adopts nothing twice
    p.modulate(0.1)
    reg.apply()
    offset = shape_of(view).pan[0] - p.base
    assert p.modulated and offset == pytest.approx(2.4)
    mark = writes.serial()
    p.follow(shape_of(view).pan[0] + 0.5)
    assert writes.serial() > mark
    assert p.base == pytest.approx(2.5) and shape_of(view).pan[0] == pytest.approx(2.5 + offset)
    p.modulate(0.1)
    reg.apply()
    assert p.base == pytest.approx(2.5) and shape_of(view).pan[0] == pytest.approx(2.5 + offset)
    reg.apply()                                # the source lets go: the base has the move
    assert not p.modulated and shape_of(view).pan[0] == pytest.approx(2.5)
    frames(rig, SETTLE)
    assert rig.undo.stack == []


def test_user_setters_snap_to_detents_and_modulation_does_not(rig):
    reg, view, *_ = rig
    b = reg["shape.1.bright"]
    b.set_norm(0.5)
    assert b.position() == 50 and shape_of(view).bright == b.taper.map(50)
    b.set_value(1.0)  # unity sits on the detent exactly
    assert b.position() == b.taper.unity and shape_of(view).bright == 1.0
    b.set_value(999.0)  # clamped to the top of the throw
    assert b.position() == b.steps
    assert b.text() == "4.00×"
    b.set_value(1.0)
    seen = set()
    for i in range(20):
        _frame(reg, (b, 0.001 * i))
        seen.add(shape_of(view).bright)
    assert len(seen) == 20                      # every tiny offset is a distinct value


def test_restore_lands_a_saved_continuous_value_raw(rig):
    reg, view, *_ = rig
    b = reg["shape.1.bright"]
    saved = b.taper.map(50.4)                   # between two detents
    assert b.taper.map(50) < saved < b.taper.map(51)
    assert reg.restore({"shape.1.bright": saved}) == []
    assert shape_of(view).bright == saved and b.base == saved   # exactly, not the nearest detent
    _frame(reg, (b, 0.0))
    assert b.base == pytest.approx(saved, rel=1e-9)
    _frame(reg)
    assert shape_of(view).bright == pytest.approx(saved, rel=1e-9)


def test_discrete_targets_follow_a_lane_with_hysteresis(rig):
    reg, view, *_ = rig
    f = reg["shape.1.faces"]
    f.set(False)
    _frame(reg, (f, 0.5))
    assert shape_of(view).faces is False                 # below ON
    _frame(reg, (f, 0.65))
    assert shape_of(view).faces is True
    _frame(reg, (f, 0.5))
    assert shape_of(view).faces is True                  # holds until below OFF
    _frame(reg, (f, 0.35))
    assert shape_of(view).faces is False
    s = reg["shape.1.form"]
    s.set(0)
    n = s.steps
    _frame(reg, (s, 0.5 / n))                  # exactly half a choice: deadband holds
    assert shape_of(view).form == 0
    _frame(reg, (s, 0.7 / n))
    assert shape_of(view).form == 1
    _frame(reg, (s, 0.4 / n))                  # back inside the deadband: still 1
    assert shape_of(view).form == 1
    inst = reg["instances.1.count"]
    inst.set_value(1)
    _frame(reg, (inst, 2.0 / inst.steps))
    assert copies_of(view).count == 3 and isinstance(copies_of(view).count, int)
    _frame(reg)
    assert shape_of(view).form == 0 and copies_of(view).count == 1 and shape_of(view).faces is False
    t = reg["shape.1.reset"]
    shape_of(view).orientation = [0.0, 1.0, 0.0]
    _frame(reg, (t, 0.3))
    assert shape_of(view).orientation[1] == 1.0
    _frame(reg, (t, 0.8))
    assert shape_of(view).orientation[1] == 0.0                     # fired
    shape_of(view).orientation = [0.0, 1.0, 0.0]
    _frame(reg, (t, 0.9))
    assert shape_of(view).orientation[1] == 1.0                     # still high: no second fire
    _frame(reg, (t, 0.3))
    _frame(reg, (t, 0.9))
    assert shape_of(view).orientation[1] == 0.0                     # re-armed below OFF, fired again
