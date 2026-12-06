"""Each kind's normalised interface: norm, step, wrap and clamp, nudge and scale,
the has-predicate walk."""

import math

import pytest
from support.faces_view import copies_of
from support.params import make

from hyperspace.geometry import SHAPES
from hyperspace.view import shape_of


@pytest.fixture()
def rig(tmp_path):
    reg, view, *rest = make(tmp_path)
    # a file-path param: the registry declares no TEXT param of its own,
    # so the kind is held to its contract on one declared here
    view.test_file = ""
    reg.text("view.test_file", "Test file", lambda: view.test_file,
             lambda v: setattr(view, "test_file", v), group="view")
    return (reg, view, *rest)


def _frame(reg, *mods):
    """One frame: every source calls modulate, then the registry applies."""
    for p, u in mods:
        p.modulate(u)
    reg.apply()


def test_each_range_clamps_or_wraps_by_its_kind(rig):
    reg, view, *_ = rig
    inst = reg["instances.1.count"]
    inst.set_norm(1.0)
    assert copies_of(view).count == 4096 and isinstance(copies_of(view).count, int)
    inst.set_value(-5)
    assert copies_of(view).count == 0          # the floor is zero
    inst.step(3)
    assert copies_of(view).count == 3
    z = reg["shape.1.scale"]
    z.set_norm(0.5)  # log: halfway is the geometric middle — 1×, the range's ends about it
    assert shape_of(view).zoom == pytest.approx(math.sqrt(z.lo * z.hi)) == pytest.approx(1.0)
    z.set_value(1.0)
    assert z.norm == pytest.approx(math.log2(1.0 / z.lo) / math.log2(z.hi / z.lo))
    yaw = reg["shape.1.orientation.y"]
    yaw.set_value(math.pi + 0.5)  # wraps, never clamps
    assert shape_of(view).orientation[1] == pytest.approx(-math.pi + 0.5)
    # the pitch is a whole turn that wraps, so a stick or a drag held tumbles the shape round and
    # round on both axes
    pitch = reg["shape.1.orientation.x"]
    assert (pitch.lo, pitch.hi, pitch.wrap) == (-math.pi, math.pi, True)
    shape_of(view).orientation = [0.0, shape_of(view).orientation[1], 0.0]
    for _ in range(40):                   # a little over two whole turns, in steps
        pitch.nudge(0.35)
    assert shape_of(view).orientation[0] == pytest.approx(math.remainder(40 * 0.35, 2 * math.pi))
    pitch.set_value(-math.pi - 0.25)
    assert shape_of(view).orientation[0] == pytest.approx(math.pi - 0.25)
    # a lane rides a wrap param around the circle
    yaw.set_value(math.pi - 0.1)
    _frame(reg, (yaw, 0.1))                    # a tenth of a turn, across the seam
    expect = math.remainder(math.pi - 0.1 + 0.2 * math.pi, 2 * math.pi)
    assert shape_of(view).orientation[1] == pytest.approx(expect, abs=1e-6)
    assert yaw.base == pytest.approx(math.pi - 0.1)


def test_enum_toggle_and_trigger_norms_and_steps(rig):
    reg, view, _control, *_ = rig
    s = reg["shape.1.form"]
    assert s.names == [x.name for x in SHAPES]
    s.set_norm(1.0)
    assert shape_of(view).form == len(SHAPES) - 1
    s.step(1)  # clamps at the end
    assert shape_of(view).form == len(SHAPES) - 1
    s.cycle(1)  # cycle wraps
    assert shape_of(view).form == 0
    s.set_norm(0.0)
    s.step(-1)
    assert shape_of(view).form == 0
    assert s.text() == SHAPES[0].name
    f = reg["shape.1.faces"]
    assert not shape_of(view).faces
    f.toggle()
    assert shape_of(view).faces and f.norm == 1.0
    f.set_norm(0.0)
    assert not shape_of(view).faces
    f.step(1)
    assert shape_of(view).faces
    zw = reg["shape.1.plane.ZW"]
    zw.set(True)
    assert shape_of(view).planes[5] is True
    shape_of(view).orientation = [0.0, 1.0, 0.0]
    reg["shape.1.reset"].fire()
    assert shape_of(view).orientation[1] == 0.0
    shape_of(view).orientation = [0.0, 1.0, 0.0]
    reg["shape.1.reset"].set_norm(1.0)  # a note-on fires a trigger
    assert shape_of(view).orientation[1] == 0.0
    shape_of(view).orientation = [0.0, 1.0, 0.0]
    reg["shape.1.reset"].set_norm(0.0)  # a note-off does not
    assert shape_of(view).orientation[1] == 1.0


def test_a_text_param_is_inert_on_every_numeric_surface(rig):
    reg, view, *_ = rig
    p = reg["view.test_file"]
    p.set("/tmp/x.png")
    assert view.test_file == "/tmp/x.png" and p.text() == "/tmp/x.png"
    assert p.norm == 0.0
    p.set_norm(1.0)
    p.step(3)
    p.toggle()
    p.modulate(0.5)
    reg.apply()
    assert view.test_file == "/tmp/x.png" and not p.modulated


def test_nudge_and_scale_move_the_base_and_return_what_they_applied(rig):
    """In the param's own units, on the base, wrapped or clamped, returning what
    was applied — and never snapped to a detent, so a tapered param takes a
    fraction of a step per frame and adds it up."""
    reg, view, *_ = rig
    yaw, zoom, inst = reg["shape.1.orientation.y"], reg["shape.1.scale"], reg["instances.1.count"]
    # wrap: the whole delta always lands
    yaw.set_value(math.pi - 0.1)
    assert yaw.nudge(0.3) == 0.3
    assert shape_of(view).orientation[1] == pytest.approx(-math.pi + 0.2)
    # clamp: what the stop let through
    zoom.set_value(zoom.hi - 1.0)
    assert zoom.nudge(5.0) == pytest.approx(1.0) and shape_of(view).zoom == zoom.hi
    assert zoom.scale(2.0) == pytest.approx(1.0) and shape_of(view).zoom == zoom.hi
    zoom.set_value(2.0)
    assert zoom.scale(1.5) == pytest.approx(1.5) and shape_of(view).zoom == pytest.approx(3.0)
    assert zoom.nudge(-0.5) == pytest.approx(-0.5) and shape_of(view).zoom == pytest.approx(2.5)
    # a ratio means nothing across zero: yaw's range does, a base of 0 does
    assert yaw.scale(2.0) == 1.0 and shape_of(view).orientation[1] == pytest.approx(-math.pi + 0.2)
    zoom.set_value(zoom.lo)
    assert zoom.scale(2.0) == pytest.approx(2.0)          # lo is above zero: fine
    # an integer range stays integer
    inst.set_value(4)
    assert inst.nudge(0.4) == 0 and copies_of(view).count == 4
    assert inst.nudge(0.6) == 1 and copies_of(view).count == 5
    # a tapered param: 20 sub-detent nudges add up to one detent's move
    d = reg["shape.1.depth4"]
    d.set_position(80)
    one = d.taper.map(81) - d.taper.map(80)
    for _ in range(20):
        d.nudge(one / 20)
    assert shape_of(view).depth4 == pytest.approx(d.taper.map(81), rel=1e-9) and d.position() == 81
    d.nudge(one / 20)
    assert shape_of(view).depth4 > d.taper.map(81)                    # raw: not parked on the detent
    with pytest.raises(TypeError):
        reg["shape.1.form"].nudge(1)
    # while a source holds the param, nudge and scale write the base — a
    # tapered one at a continuous position, so sub-detent moves still add
    # up — and the offset rides on top through apply()
    zoom, d = reg["shape.1.scale"], reg["shape.1.depth4"]
    zoom.set_value(1.0)
    d.set_position(80)
    one = d.taper.map(81) - d.taper.map(80)                  # a detent, in depth units
    for _ in range(10):
        zoom.scale(1.1)
        d.nudge(one / 20)
        zoom.modulate(0.1)
        d.modulate(0.1)
        reg.apply()
    assert zoom.base == pytest.approx(1.1 ** 10, rel=1e-9)
    assert zoom.eff_norm == pytest.approx(zoom.norm + 0.1, abs=1e-9)
    want = d.taper.map(80) + one / 2                         # linear in value: half a detent
    assert d.base == pytest.approx(want, rel=1e-9)
    assert 80.0 < d.norm * d.steps < 81.0                    # a continuous position
    assert shape_of(view).depth4 == pytest.approx(d.taper.map(d.norm * d.steps + 16), rel=1e-9)  # + 0.1 × 160
    reg.apply()                                              # the source lets go
    assert shape_of(view).zoom == pytest.approx(1.1 ** 10, rel=1e-9)
    assert shape_of(view).depth4 == pytest.approx(want, rel=1e-9)
