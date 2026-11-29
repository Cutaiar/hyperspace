"""Each kind's normalised interface: norm, step, wrap and clamp, nudge and scale, the has-predicate walk."""

import math

import pytest

from hyperspace.geometry import SHAPES
from registry._1 import frame as _frame
from registry._1 import modulation_rig  # noqa: F401 — the `rig` fixture


def test_each_range_clamps_or_wraps_by_its_kind(rig):
    reg, view, *_ = rig
    # integer and log ranges clamp; yaw wraps
    inst = reg["view.instances"]
    inst.set_norm(1.0)
    assert view.instances == 4096 and isinstance(view.instances, int)
    inst.set_value(-5)
    assert view.instances == 0          # the floor is zero
    inst.step(3)
    assert view.instances == 3
    z = reg["camera.zoom"]
    z.set_norm(0.5)  # log: halfway is the geometric middle — 1×, the range's ends about it
    assert view.zoom == pytest.approx(math.sqrt(z.lo * z.hi)) == pytest.approx(1.0)
    z.set_value(1.0)
    assert z.norm == pytest.approx(math.log2(1.0 / z.lo) / math.log2(z.hi / z.lo))
    yaw = reg["camera.yaw"]
    yaw.set_value(math.pi + 0.5)  # wraps, never clamps
    assert view.yaw == pytest.approx(-math.pi + 0.5)
    # pitch wraps over the top as yaw does
    pitch = reg["camera.pitch"]
    assert (pitch.lo, pitch.hi, pitch.wrap) == (-math.pi, math.pi, True)
    view.pitch = 0.0
    for _ in range(40):                   # a little over two whole turns, in steps
        pitch.nudge(0.35)
    assert view.pitch == pytest.approx(math.remainder(40 * 0.35, 2 * math.pi))
    pitch.set_value(-math.pi - 0.25)
    assert view.pitch == pytest.approx(math.pi - 0.25)
    # a wrap range modulates around the circle
    yaw = reg["camera.yaw"]
    yaw.set_value(math.pi - 0.1)
    _frame(reg, (yaw, 0.1))                    # a tenth of a turn, across the seam
    expect = math.remainder(math.pi - 0.1 + 0.2 * math.pi, 2 * math.pi)
    assert view.yaw == pytest.approx(expect, abs=1e-6)
    assert yaw.base == pytest.approx(math.pi - 0.1)


def test_enum_toggle_and_trigger_norms_and_steps(rig):
    reg, view, *_ = rig
    # enum
    s = reg["view.shape"]
    assert s.names == [x.name for x in SHAPES]
    s.set_norm(1.0)
    assert view.shape == len(SHAPES) - 1
    s.step(1)  # clamps at the end
    assert view.shape == len(SHAPES) - 1
    s.cycle(1)  # cycle wraps
    assert view.shape == 0
    s.set_norm(0.0)
    s.step(-1)
    assert view.shape == 0
    assert s.text() == SHAPES[0].name
    # toggles and triggers
    f = reg["view.faces"]
    assert not view.faces
    f.toggle()
    assert view.faces and f.norm == 1.0
    f.set_norm(0.0)
    assert not view.faces
    f.step(1)
    assert view.faces
    zw = reg["view.plane.ZW"]
    zw.set(True)
    assert view.planes[5] is True
    view.yaw = 1.0
    reg["camera.reset"].fire()
    assert view.yaw == 0.0
    view.yaw = 1.0
    reg["camera.reset"].set_norm(1.0)  # a note-on fires a trigger
    assert view.yaw == 0.0
    view.yaw = 1.0
    reg["camera.reset"].set_norm(0.0)  # a note-off does not
    assert view.yaw == 1.0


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
    reg, view, *_ = rig
    # nudge and scale move the base without a detent
    yaw, zoom, inst = reg["camera.yaw"], reg["camera.zoom"], reg["view.instances"]
    # wrap: the whole delta always lands
    yaw.set_value(math.pi - 0.1)
    assert yaw.nudge(0.3) == 0.3
    assert view.yaw == pytest.approx(-math.pi + 0.2)
    # clamp: what the stop let through
    zoom.set_value(zoom.hi - 1.0)
    assert zoom.nudge(5.0) == pytest.approx(1.0) and view.zoom == zoom.hi
    assert zoom.scale(2.0) == pytest.approx(1.0) and view.zoom == zoom.hi
    zoom.set_value(2.0)
    assert zoom.scale(1.5) == pytest.approx(1.5) and view.zoom == pytest.approx(3.0)
    assert zoom.nudge(-0.5) == pytest.approx(-0.5) and view.zoom == pytest.approx(2.5)
    # a ratio means nothing across zero: yaw's range does, a base of 0 does
    assert yaw.scale(2.0) == 1.0 and view.yaw == pytest.approx(-math.pi + 0.2)
    zoom.set_value(zoom.lo)
    assert zoom.scale(2.0) == pytest.approx(2.0)          # lo is above zero: fine
    # an integer range stays integer
    inst.set_value(4)
    assert inst.nudge(0.4) == 0 and view.instances == 4
    assert inst.nudge(0.6) == 1 and view.instances == 5
    # a tapered param: 20 sub-detent nudges add up to one detent's move
    d = reg["view.depth4"]
    d.set_position(80)
    one = d.taper.map(81) - d.taper.map(80)
    for _ in range(20):
        d.nudge(one / 20)
    assert view.depth4 == pytest.approx(d.taper.map(81), rel=1e-9) and d.position() == 81
    d.nudge(one / 20)
    assert view.depth4 > d.taper.map(81)                    # raw: not parked on the detent
    with pytest.raises(TypeError):
        reg["view.shape"].nudge(1)
    # under modulation they write the base
    zoom, d = reg["camera.zoom"], reg["view.depth4"]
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
    assert view.depth4 == pytest.approx(d.taper.map(d.norm * d.steps + 16), rel=1e-9)  # + 0.1 × 160
    reg.apply()                                              # the source lets go
    assert view.zoom == pytest.approx(1.1 ** 10, rel=1e-9)
    assert view.depth4 == pytest.approx(want, rel=1e-9)
