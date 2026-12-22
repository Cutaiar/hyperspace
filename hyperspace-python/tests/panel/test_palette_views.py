"""The Palette strip's colour views: each draws, its one-param handles are
those params' controls, a drag or a click writes the bases as the sliders
would, a modulated param shows a ghost, the view settings stay out of a
patch, and every view fits the side pane at its narrowest."""

from __future__ import annotations

import math
from types import SimpleNamespace

import pytest
from imgui_bundle import imgui
from support.ui_pane import _focus_rig, _spills, _st
from support.ui_shell import build_rig

from hyperspace import fx, pinch, ui_palette
from hyperspace.fx import FxState
from panel._1 import hold, show_strip, strip

C, G = ui_palette.COMPRESS_KEY, ui_palette.GRADIENT_KEY
P = "palette.1."


def _show(r, d, mode: int, v: str) -> None:
    r.reg[P + "mode"].set(mode)
    views = ui_palette.GRADIENT_VIEWS if mode else ui_palette.COMPRESS_VIEWS
    r.panel.__dict__[G if mode else C] = views.index(v)
    d.run(d.wait(3))


def _drag(d, start, to, frames: int = 4) -> None:
    d.run(d.move(start), d.press(True), d.move(to, frames), d.press(False), d.park())


HANDLES = {
    (0, "wheel"): ["hue_from", "hue_to", "hue_turn", "sat_from", "sat_to", "val_from", "val_to"],
    (1, "dots"): ["anchors", "a1_val", "a4_val", "palette.dot.palette.1.4"],
    (1, "bar"): ["anchors", "a1_hue", "palette.sv.palette.1", "palette.stop.palette.1.3"],
    (1, "wheels"): ["anchors", "a1_val", "a2_val", "a3_val", "a4_val"],
}


@pytest.mark.parametrize("mode, v", list(HANDLES), ids=[v for _, v in HANDLES])
def test_each_view_draws_its_handles(tmp_path, monkeypatch, mode, v):
    with strip(tmp_path, monkeypatch, "palette.1") as (r, d, _st):
        _show(r, d, mode, v)
        for k in HANDLES[(mode, v)]:
            d.rect(k if k.startswith("palette.") else P + k)
        if mode:
            d.rect("palette.swatch.palette.1.0")
            assert P + "hue_from" not in d.rects
        else:
            assert P + "a1_hue" not in d.rects


@pytest.mark.parametrize("mode", [0, 1])
def test_the_sliders_view_is_the_old_strip(tmp_path, monkeypatch, mode):
    with strip(tmp_path, monkeypatch, "palette.1") as (r, d, _st):
        _show(r, d, mode, "sliders")
        for k in (["a1_hue", "a1_sat", "a4_val"] if mode else ["hue_from", "sat_to", "val_to"]):
            d.rect(P + k)
        assert not any(k.startswith(("palette.dot", "palette.sv", "palette.stop", "palette.swatch"))
                       for k in d.rects)


def test_a_rim_dot_sets_the_hue_end_it_is_dragged_to(tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, "palette.1") as (r, d, _st):
        r.reg[P + "hue_from"].set_value(90.0)
        _show(r, d, 0, "wheel")
        x, y = d.centre(P + "hue_from")        # at the top of the wheel: 90°
        cx = (d.rect(P + "hue_turn")[0] + d.rect(P + "hue_turn")[2]) / 2
        cy = (d.rect(P + "hue_turn")[1] + d.rect(P + "hue_turn")[3]) / 2
        assert x == pytest.approx(cx, abs=1.0) and y < cy
        rad = cy - y
        _drag(d, P + "hue_from", (cx - rad, cy))       # to the left: 180°
        assert r.reg[P + "hue_from"].base == pytest.approx(180.0, abs=3.0)
        assert r.reg[P + "hue_to"].base == pytest.approx(360.0)


def test_dragging_round_the_wheel_turns_the_slice(tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, "palette.1") as (r, d, _st):
        r.reg[P + "hue_from"].set_value(170.0)
        r.reg[P + "hue_to"].set_value(250.0)
        _show(r, d, 0, "wheel")
        x0, y0, x1, y1 = d.rect(P + "hue_turn")
        cx, cy, rad = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 3
        start = (cx + rad * math.cos(math.radians(-45)), cy - rad * math.sin(math.radians(-45)))
        end = (cx + rad * math.cos(math.radians(45)), cy - rad * math.sin(math.radians(45)))
        _drag(d, start, end, frames=6)
        assert r.reg[P + "hue_turn"].base == pytest.approx(90.0, abs=4.0)
        assert r.reg[P + "hue_from"].base == 170.0 and r.reg[P + "hue_to"].base == 250.0


def test_the_brightness_bar_sets_the_range(tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, "palette.1") as (r, d, _st):
        _show(r, d, 0, "wheel")
        x, y = d.centre(P + "val_to")
        lo, _ = d.centre(P + "val_from")
        _drag(d, P + "val_to", (lo + (x - lo) * 0.5, y))
        assert r.reg[P + "val_to"].base == pytest.approx(0.5, abs=0.03)


def test_a_dot_sets_its_colours_hue_and_saturation(tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, "palette.1") as (r, d, _st):
        _show(r, d, 1, "dots")
        cx, cy = d.centre("palette.dot.palette.1.4")     # every default colour is grey: the centre
        _drag(d, "palette.dot.palette.1.4", (cx + 40, cy))
        assert r.reg[P + "a4_hue"].base == pytest.approx(0.0, abs=2.0) or \
            r.reg[P + "a4_hue"].base == pytest.approx(360.0, abs=2.0)
        assert r.reg[P + "a4_sat"].base > 0.2
        assert r.reg[P + "a3_sat"].base == 0.0


def test_the_bar_edits_the_stop_picked(tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, "palette.1") as (r, d, _st):
        _show(r, d, 1, "bar")
        d.run(d.click("palette.stop.palette.1.2"), d.park())
        _x0, y0, x1, _y1 = d.rect("palette.sv.palette.1")
        d.run(d.click((x1 - 1, y0 + 1)), d.park())        # top right: full saturation and brightness
        assert r.reg[P + "a2_sat"].base == pytest.approx(1.0, abs=0.02)
        assert r.reg[P + "a2_val"].base == pytest.approx(1.0, abs=0.02)
        assert r.reg[P + "a1_sat"].base == 0.0
        d.rect(P + "a2_hue")                                # the strip is now stop 2's hue


def test_a_grading_wheel_tints_with_its_puck_and_brightens_with_its_ring(tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, "palette.1") as (r, d, _st):
        r.reg[P + "anchors"].set_value(3)
        _show(r, d, 1, "wheels")
        cx, cy = d.centre(P + "a2_val")
        _drag(d, (cx, cy), (cx, cy - 20))                   # up: 90°
        assert r.reg[P + "a2_hue"].base == pytest.approx(90.0, abs=3.0)
        assert r.reg[P + "a2_sat"].base > 0.2
        x0, _y0, x1, _y1 = d.rect(P + "a2_val")
        ring = (x1 - x0) / 2 - ui_palette.RIM_PAD + ui_palette.RIM_GAP
        _drag(d, (cx, cy - ring), (cx, cy - ring))          # the ring's top: half its sweep
        assert r.reg[P + "a2_val"].base == pytest.approx(
            (ui_palette.RING_START - 90.0) / ui_palette.RING_SWEEP, abs=0.03)


def test_four_grading_wheels_stack_two_by_two(tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, "palette.1") as (r, d, _st):
        _show(r, d, 1, "wheels")
        (x1, y1), (x2, y2), (x3, y3), (x4, y4) = (d.centre(f"{P}a{i}_val") for i in range(1, 5))
        assert y1 == y2 < y3 == y4 and x1 == x3 < x2 == x4


def test_a_swatch_loads_four_colours(tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, "palette.1") as (r, d, _st):
        r.reg[P + "anchors"].set_value(2)
        _show(r, d, 1, "wheels")
        d.run(d.click("palette.swatch.palette.1.1"), d.park())
        _name, stops = ui_palette.SWATCHES[1]
        assert r.reg[P + "anchors"].base == 4
        for i, (h, s, v) in enumerate(stops):
            got = [r.reg[f"{P}a{i + 1}_{k}"].base for k in ("hue", "sat", "val")]
            assert got == pytest.approx([h, s, v], abs=1e-3)


def test_a_modulated_hue_end_shows_a_ghost(tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, "palette.1") as (r, d, _st):
        _show(r, d, 0, "wheel")
        r.panel.ghosts = 0
        base = r.reg[P + "hue_from"].base
        hold(r.reg, {P + "hue_from": 0.3})
        d.run()
        assert r.reg[P + "hue_from"].base == base
        assert r.panel.ghosts > 0


def test_the_view_settings_are_the_panels_own_and_no_param(tmp_path):
    with build_rig(tmp_path) as r:
        assert not [p.id for p in r.reg if "palette_" in p.id and "view" in p.id]
        assert ui_palette.view(r.panel, 0) == ui_palette.COMPRESS_VIEWS[0]
        assert ui_palette.view(r.panel, 1) == ui_palette.GRADIENT_VIEWS[0]


@pytest.mark.parametrize("mode, v", list(HANDLES), ids=[v for _, v in HANDLES])
def test_each_view_fits_the_pane_at_its_narrowest(tmp_path, monkeypatch, mode, v):
    st = FxState()
    stand_in = SimpleNamespace(fx=SimpleNamespace(state=st, error=lambda n: ""))
    with build_rig(tmp_path, renderer=stand_in) as r:
        st.set_node_counts({})
        fx.declare(r.reg, st)
        d = _focus_rig(r, monkeypatch, "min")
        show_strip(monkeypatch, r.panel, "palette.1")
        r.reg[P + "mode"].set(mode)
        views = ui_palette.GRADIENT_VIEWS if mode else ui_palette.COMPRESS_VIEWS
        r.panel.__dict__[G if mode else C] = views.index(v)
        d.run(d.wait(4))
        first = HANDLES[(mode, v)][0]
        d.rect(P + first)
        spills = _spills(d, _st(r))
        assert not spills, sorted(spills)


@pytest.mark.parametrize("hf, ht, turn_deg, moved, want", [
    (0.0, 360.0, -30.0, "hue_to", 330.0),       # a whole wheel: back from the end
    (0.0, 360.0, 30.0, "hue_from", 30.0),       # forward from the start
    (200.0, 200.0, 30.0, "hue_to", 230.0),      # one hue: forward opens its end
])
def test_two_hue_ends_on_one_spot_move_the_end_the_drag_goes(tmp_path, monkeypatch, hf, ht,
                                                              turn_deg, moved, want):
    with strip(tmp_path, monkeypatch, "palette.1") as (r, d, _st):
        r.reg[P + "hue_from"].set_value(hf)
        r.reg[P + "hue_to"].set_value(ht)
        _show(r, d, 0, "wheel")
        x0, y0, x1, y1 = d.rect(P + "hue_turn")
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        x, y = d.centre(P + "hue_from")
        rad = math.hypot(x - cx, y - cy)
        to = (cx + rad * math.cos(math.radians(hf + turn_deg)),
              cy - rad * math.sin(math.radians(hf + turn_deg)))
        _drag(d, (x, y), to, frames=6)
        other = "hue_from" if moved == "hue_to" else "hue_to"
        assert r.reg[P + moved].base == pytest.approx(want, abs=3.0)
        assert r.reg[P + other].base == {"hue_from": hf, "hue_to": ht}[other]


def test_a_double_click_takes_a_grading_wheels_tint_out(tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, "palette.1") as (r, d, _st):
        r.reg[P + "anchors"].set_value(3)
        _show(r, d, 1, "wheels")
        cx, cy = d.centre(P + "a2_val")
        at = (cx + 15, cy - 15)
        d.run(d.click(at), d.click(at), d.park())
        assert r.reg[P + "a2_sat"].base == 0.0


def test_a_saved_swatch_keeps_its_number_of_colours(tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, "palette.1") as (r, d, _st):
        r.reg[P + "anchors"].set_value(3)
        _show(r, d, 1, "dots")
        d.run(d.click("save these"), d.park())
        d.run(d.click("palette.swatch.palette.1.0"), d.park())       # four colours
        assert r.reg[P + "anchors"].base == 4
        d.run(d.click(f"palette.swatch.palette.1.{len(ui_palette.SWATCHES)}"), d.park())
        assert r.reg[P + "anchors"].base == 3


@pytest.mark.parametrize("key", ["a1_sat", "a1_val", "a1_hue"])
def test_a_modulated_stop_shows_a_ghost_in_the_bar(tmp_path, monkeypatch, key):
    with strip(tmp_path, monkeypatch, "palette.1") as (r, d, _st):
        _show(r, d, 1, "bar")
        r.panel.ghosts = 0
        hold(r.reg, {P + key: 0.3})
        d.run()
        assert r.panel.ghosts > 0


# ---- two fingers on the trackpad ----

def _swipe(d, at, dx: float, dy: float, frames: int = 5) -> None:
    """Fingers moving (dx, dy) a frame on screen: the wheel scrolls the other way."""
    d.run(d.move(at), d.wait(2), d.scroll(-dx, -dy, frames), d.park(), d.wait(30))


def test_two_fingers_move_the_hue_end_under_the_cursor(tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, "palette.1") as (r, d, _st):
        r.reg[P + "hue_from"].set_value(0.0)
        r.reg[P + "hue_to"].set_value(90.0)
        _show(r, d, 0, "wheel")
        _swipe(d, d.centre(P + "hue_to"), -1.0, 0.0)     # at the top: left is counter-clockwise
        assert r.reg[P + "hue_to"].base > 95.0
        assert r.reg[P + "hue_from"].base == 0.0 and r.reg[P + "hue_turn"].base == 0.0


def test_two_fingers_away_from_the_dots_turn_the_slice(tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, "palette.1") as (r, d, _st):
        r.reg[P + "hue_from"].set_value(0.0)
        r.reg[P + "hue_to"].set_value(90.0)
        _show(r, d, 0, "wheel")
        x0, _y0, x1, y1 = d.rect(P + "hue_turn")
        _swipe(d, ((x0 + x1) / 2, y1 - 20), 1.0, 0.0)   # under the centre: right is counter-clockwise
        assert 0.0 < r.reg[P + "hue_turn"].base < 90.0
        assert r.reg[P + "hue_to"].base == 90.0


def test_two_fingers_move_the_brightness_end_under_the_cursor(tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, "palette.1") as (r, d, _st):
        r.reg[P + "val_to"].set_value(0.5)
        _show(r, d, 0, "wheel")
        _swipe(d, d.centre(P + "val_to"), 0.0, -1.0)     # up is more
        assert r.reg[P + "val_to"].base > 0.55
        assert r.reg[P + "val_from"].base == 0.0


def test_two_fingers_move_a_gradient_dot_in_two_dimensions(tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, "palette.1") as (r, d, _st):
        r.reg[P + "a2_hue"].set_value(0.0)
        r.reg[P + "a2_sat"].set_value(0.5)
        _show(r, d, 1, "dots")
        before = {k: r.reg[P + k].base for k in ("a1_hue", "a1_sat", "a3_hue", "a3_sat")}
        _swipe(d, d.centre("palette.dot.palette.1.2"), 0.0, -1.0)     # up from 0°: hue rises
        assert 0.0 < r.reg[P + "a2_hue"].base < 90.0
        assert r.reg[P + "a2_sat"].base > 0.5
        assert {k: r.reg[P + k].base for k in before} == before


def test_two_fingers_on_the_bar_pick_saturation_brightness_and_hue(tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, "palette.1") as (r, d, _st):
        r.reg[P + "a1_sat"].set_value(0.5)
        r.reg[P + "a1_val"].set_value(0.5)
        r.reg[P + "a1_hue"].set_value(100.0)
        _show(r, d, 1, "bar")
        _swipe(d, d.centre("palette.sv.palette.1"), 1.0, -1.0)
        assert r.reg[P + "a1_sat"].base > 0.5 and r.reg[P + "a1_val"].base > 0.5
        _swipe(d, d.centre(P + "a1_hue"), 0.0, 1.0)
        assert r.reg[P + "a1_hue"].base > 100.0


def test_two_fingers_push_a_grading_puck_or_turn_its_ring(tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, "palette.1") as (r, d, _st):
        r.reg[P + "anchors"].set_value(3)
        r.reg[P + "a2_sat"].set_value(0.0)
        r.reg[P + "a2_val"].set_value(0.5)
        _show(r, d, 1, "wheels")
        cx, cy = d.centre(P + "a2_val")
        _swipe(d, (cx, cy), 1.0, 0.0)
        assert r.reg[P + "a2_sat"].base > 0.0
        assert r.reg[P + "a2_hue"].base == pytest.approx(0.0, abs=1.0) or \
            r.reg[P + "a2_hue"].base == pytest.approx(360.0, abs=1.0)
        assert r.reg[P + "a2_val"].base == 0.5
        x0, y0, _x1, _y1 = d.rect(P + "a2_val")
        _swipe(d, (x0 + 4, y0 + 4), 0.0, -1.0)
        assert r.reg[P + "a2_val"].base > 0.5


def test_a_scroll_begun_off_a_view_stays_the_panes(tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, "palette.1") as (r, d, _st):
        r.reg[P + "a2_sat"].set_value(0.5)
        _show(r, d, 1, "dots")
        at = d.centre("palette.dot.palette.1.2")
        before = r.reg[P + "a2_hue"].base, r.reg[P + "a2_sat"].base
        g = ui_palette._gesture(r.panel)
        d.run(d.move(at), d.wait(2))
        g["key"], g["t"] = None, imgui.get_time()   # the pane's gesture, carrying the dot here
        d.run(d.scroll(0.0, -1.0, 3))
        assert (r.reg[P + "a2_hue"].base, r.reg[P + "a2_sat"].base) == before
        d.run(d.wait(30), d.scroll(0.0, -1.0, 3))   # fingers lifted: the next one is the dot's
        assert (r.reg[P + "a2_hue"].base, r.reg[P + "a2_sat"].base) != before


def test_a_view_holds_the_wheel_only_while_the_cursor_is_over_it(tmp_path, monkeypatch):
    owner = []
    real = ui_palette.body

    def body(panel, sel, mode):
        owner.append(imgui.internal.get_key_owner(imgui.Key.mouse_wheel_y))
        return real(panel, sel, mode)

    monkeypatch.setattr(ui_palette, "body", body)
    with strip(tmp_path, monkeypatch, "palette.1") as (r, d, _st):
        _show(r, d, 1, "dots")
        nobody = owner[-1]
        d.run(d.move(d.centre("palette.dot.palette.1.2")), d.wait(2))
        assert owner[-1] != nobody              # the pane under the wheel does not scroll
        d.run(d.move(d.centre(P + "a1_val")), d.wait(2))
        assert owner[-1] == nobody              # off the wheel the pane scrolls again


def test_a_pause_after_scrolling_the_pane_hands_the_next_swipe_to_the_view_under_the_cursor(
        tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, "palette.1") as (r, d, _st):
        imgui.get_io().display_size = imgui.ImVec2(1600, 500)
        r.reg[P + "a2_sat"].set_value(0.5)
        _show(r, d, 1, "dots")
        x0, _y0, x1, _y1 = d.rect("palette.dot.palette.1.2")
        d.run(d.move(((x0 + x1) / 2, 300)), d.wait(2))
        for _ in range(200):                    # the pane scrolls the dot up under the cursor
            d.run(d.scroll(0.0, -0.2))
            if d.centre("palette.dot.palette.1.2")[1] < 300:
                break
        before = r.reg[P + "a2_hue"].base, r.reg[P + "a2_sat"].base
        d.run(d.wait(20), d.scroll(0.0, -1.0, 4))   # a pause past the gesture's, then a swipe
        assert (r.reg[P + "a2_hue"].base, r.reg[P + "a2_sat"].base) != before


def test_a_swipe_from_hue_ends_on_one_spot_keeps_the_end_it_took(tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, "palette.1") as (r, d, _st):
        r.reg[P + "hue_from"].set_value(90.0)
        r.reg[P + "hue_to"].set_value(90.0)
        _show(r, d, 0, "wheel")
        d.run(d.move(d.centre(P + "hue_to")), d.wait(2),
              d.scroll(-0.2, 0.0, 2), d.scroll(0.2, 0.0, 4), d.park(), d.wait(30))
        moved = [k for k in ("hue_from", "hue_to") if r.reg[P + k].base != 90.0]
        assert len(moved) == 1


def test_two_fingers_on_a_pile_of_dots_move_the_one_on_top(tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, "palette.1") as (r, d, _st):
        for i in (1, 4):
            r.reg[P + f"a{i}_hue"].set_value(0.0)
            r.reg[P + f"a{i}_sat"].set_value(0.5)
        _show(r, d, 1, "dots")
        _swipe(d, d.centre("palette.dot.palette.1.4"), 0.0, -1.0)
        assert r.reg[P + "a4_hue"].base != 0.0
        assert (r.reg[P + "a1_hue"].base, r.reg[P + "a1_sat"].base) == (0.0, 0.5)


def test_two_fingers_on_brightness_ends_on_one_spot_move_the_one_on_top(tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, "palette.1") as (r, d, _st):
        r.reg[P + "val_from"].set_value(0.5)
        r.reg[P + "val_to"].set_value(0.5)
        _show(r, d, 0, "wheel")
        _swipe(d, d.centre(P + "val_to"), 1.0, 0.0)
        assert r.reg[P + "val_to"].base > 0.5 and r.reg[P + "val_from"].base == 0.5


def test_under_natural_scrolling_a_handle_still_goes_the_fingers_way(tmp_path, monkeypatch):
    monkeypatch.setattr(pinch, "_natural", True)     # the wheel's deltas turned round
    with strip(tmp_path, monkeypatch, "palette.1") as (r, d, _st):
        r.reg[P + "val_to"].set_value(0.5)
        _show(r, d, 0, "wheel")
        d.run(d.move(d.centre(P + "val_to")), d.wait(2), d.scroll(1.0, 0.0, 5), d.park(),
              d.wait(30))                            # fingers right
        assert r.reg[P + "val_to"].base > 0.55
