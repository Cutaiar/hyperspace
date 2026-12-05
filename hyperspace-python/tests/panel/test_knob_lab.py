"""The knob lab: the rules its knobs turn by, and the window drawing and taking a drag without
touching a param."""

from __future__ import annotations

import math

import pytest
from imgui_bundle import imgui
from support.ui_shell import frame, rig  # noqa: F401

from hyperspace import ui_knob_lab, ui_knobs
from hyperspace.app import CONTROL_SIZE
from hyperspace.ui_knobs import Pickup


def test_the_throw_runs_clockwise_from_bottom_left_with_half_straight_up():
    assert ui_knobs.angle(0.5) == pytest.approx(1.5 * math.pi)          # up, y down
    assert ui_knobs.angle(1.0) - ui_knobs.angle(0.0) == pytest.approx(ui_knobs.SWEEP)
    assert math.sin(ui_knobs.angle(0.0)) > 0 and math.cos(ui_knobs.angle(0.0)) < 0
    assert ui_knobs.angle(-1.0) == ui_knobs.angle(0.0) and ui_knobs.angle(2.0) == ui_knobs.angle(1.0)


def test_a_log_taper_round_trips_and_puts_each_decade_an_equal_turn_apart():
    lo, hi = 20.0, 20000.0
    for v in (20.0, 63.0, 1000.0, 20000.0):
        assert ui_knobs.log_v(ui_knobs.log_t(v, lo, hi), lo, hi) == pytest.approx(v)
    assert ui_knobs.log_t(200, lo, hi) - ui_knobs.log_t(20, lo, hi) == pytest.approx(1 / 3)
    ticks = dict(ui_knobs.ticks(lo, hi))
    assert set(ticks) == {20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000}
    assert [v for v, named in sorted(ticks.items()) if named] == [20, 100, 1000, 20000]
    assert [ui_knobs.hz_label(v) for v in (20, 500, 2000, 20000)] == ["20", "500", "2k", "20k"]


def test_the_detent_holds_zero_across_its_dead_zone_and_still_reaches_both_ends():
    dz = 0.1
    assert ui_knobs.detent(0.0, dz) == 0.0
    assert ui_knobs.detent(0.099, dz) == 0.0 and ui_knobs.detent(-0.099, dz) == 0.0
    assert ui_knobs.detent(1.0, dz) == 1.0 and ui_knobs.detent(-1.0, dz) == -1.0
    assert ui_knobs.detent(0.55, dz) == pytest.approx(0.5)
    assert ui_knobs.detent(-0.55, dz) == pytest.approx(-0.5)
    assert ui_knobs.detent(3.0, dz) == 1.0


def test_a_stepped_knob_snaps_to_the_nearest_detent():
    assert [ui_knobs.snap(t, 6) for t in (0.0, 0.09, 0.11, 0.5, 0.95, 1.4)] == [0, 0, 1, 2, 5, 5]
    assert ui_knobs.step_t(5, 6) == 1.0 and ui_knobs.step_t(0, 1) == 0.0


def test_an_endless_value_wraps_into_one_turn_and_lights_one_segment():
    assert ui_knobs.wrap(2.25) == pytest.approx(0.25)
    assert ui_knobs.wrap(-0.25) == pytest.approx(0.75)
    assert ui_knobs.ring_index(0.0, 24) == 0
    assert ui_knobs.ring_index(-1 / 48, 24) == 23
    assert ui_knobs.ring_index(5.5, 24) == 12


def test_soft_pickup_follows_only_once_the_hardware_reaches_or_crosses_the_value():
    st = Pickup(value=0.5, hw=0.5, caught=True)
    st.recall(0.8)
    assert not st.caught
    st.move(0.6)
    assert st.value == 0.8 and not st.caught      # short of it: the value stays
    st.move(0.85)
    assert st.caught and st.value == 0.85        # crossed it: from here it follows
    st.move(0.3)
    assert st.value == 0.3
    st.recall(0.1)
    st.move(0.2)
    assert st.value == 0.1 and not st.caught
    st.move(0.1)
    assert st.caught                             # reached it exactly
    assert ui_knobs.catch(0.5, 0.4, 0.6, False) and not ui_knobs.catch(0.5, 0.6, 0.7, False)


def test_the_range_window_keeps_its_width_inside_the_throw():
    lo, hi = ui_knobs.window(0.2, 0.4, 0.1, 0.0)
    assert (lo, hi) == pytest.approx((0.3, 0.5))
    lo, hi = ui_knobs.window(0.7, 0.9, 0.5, 0.0)          # pushed past the top: slid back, not squeezed
    assert (lo, hi) == pytest.approx((0.8, 1.0))
    lo, hi = ui_knobs.window(0.4, 0.5, 0.0, -1.0)         # narrowed past nothing: the least width
    assert hi - lo == pytest.approx(0.02)
    lo, hi = ui_knobs.window(0.1, 0.9, 0.0, 5.0)          # widened past everything: the whole throw
    assert (lo, hi) == pytest.approx((0.0, 1.0))


def test_a_concentric_pair_splits_its_hit_at_the_inner_radius():
    assert ui_knobs.zone(0, 0, 10) == "inner" and ui_knobs.zone(6, 6, 10) == "inner"
    assert ui_knobs.zone(8, 8, 10) == "outer"


def test_the_lab_draws_every_knob_and_a_drag_turns_one_without_writing_a_param(rig, monkeypatch):  # noqa: F811
    from ui_driver import Driver

    panel = rig.panel
    imgui.get_io().display_size = imgui.ImVec2(*CONTROL_SIZE)
    panel.reg["ui.knob_lab"].set(True)
    bases = {p.id: p.value for p in panel.reg if p.id != "ui.knob_lab"}
    d = Driver(step=lambda: frame(panel))
    d.record(monkeypatch.setattr)
    d.run(d.wait(3))
    for key in ("taper", "bipolar", "mod", "mod.depth", "stepped", "endless", "pickup",
                "pair", "range", "m.8", "b.59"):
        d.rect(f"knoblab.{key}")
    lab = ui_knob_lab.lab_of(panel)
    x, y = d.centre("knoblab.endless")
    d.run(d.move((x, y)), d.press(True), d.move((x, y - 50), frames=5), d.press(False), d.park())
    assert lab.turns == pytest.approx(50 / ui_knobs.ui.KNOB_THROW, abs=0.02)
    x, y = d.centre("knoblab.bipolar")
    d.run(d.move((x, y)), d.press(True), d.move((x, y - 4), frames=2), d.press(False), d.park())
    assert lab.pan.raw > 0 and lab.pan.value == 0.0           # inside the dead zone: still centre
    assert {p.id: p.value for p in panel.reg if p.id != "ui.knob_lab"} == bases
    panel.reg["ui.knob_lab"].set(False)
    d.run(d.wait(1))
    assert "knoblab.taper" not in d.rects
