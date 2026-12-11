"""An effect param whose `@param` line says `knob` is drawn in the effect strip as a knob field, the
knob params of a run side by side, inside the pane at both its widths, and the knob keeps what a
strip slider has: a drag as one undo step, ⇧ fine, the menu, Learn, typing."""

from __future__ import annotations

import shutil

import pytest
from imgui_bundle import imgui
from support.ui_pane import _spills, _st

from hyperspace import ui, ui_fx, ui_graph, undo
from hyperspace.fx import FX_DIR, FxState
from hyperspace.learn import Learn
from hyperspace.params import Widget
from hyperspace.ui import Panel
from panel._1 import strip

WIDTHS = [pytest.param(ui_graph.SIDE_MIN, id="SIDE_MIN"), pytest.param(ui_graph.SIDE_W, id="SIDE_W")]

KNOBS = (
    ("blocks", "angle"), ("cellaction", "angle"), ("displace", "angle"), ("grow", "angle"),
    ("line", "angle"), ("shake", "angle"), ("wave", "angle"), ("hueturn", "turn"),
)

MIXED = (
    '// @label Mixed\n'
    'uniform float u_a; // @param 0 360 0 wrap knob "Hue a" first.\n'
    'uniform float u_b; // @param 0 6.2832 0 wrap knob "Angle b" second.\n'
    'uniform float u_c; // @param -1 1 0 knob "Bias" third.\n'
    'uniform float u_d; // @param 0 1 0.5 "Slide" a slider.\n'
    'uniform float u_e; // @param 0 360 0 wrap knob "Hue e" fourth.\n'
    'uniform float u_f; // @param 0 360 0 wrap knob "Hue f" fifth.\n'
    'uniform float u_g; // @param 0 360 0 wrap knob "Hue g" sixth.\n'
    'vec4 effect(vec2 uv) { return src(uv); }\n'
)


def mixed_dir(tmp_path):
    d = tmp_path / "fx"
    d.mkdir()
    shutil.copy(FX_DIR / "_lib.glsl", d / "_lib.glsl")
    (d / "mixed.glsl").write_text(MIXED)
    return d


@pytest.mark.parametrize("file, key", KNOBS)
def test_the_wrapping_angles_and_hues_are_knobs(file, key):
    st = FxState()
    p = next(p for p in st.specs[f"{file}.1"].params if p.key == key)
    assert p.knob and p.wrap


# ---- the run of knobs ----


def test_a_run_of_knob_params_is_one_row_and_anything_else_ends_it():
    knobs = {"a", "b", "c", "e", "f"}
    rows = [("a", ["a"]), ("b", ["b"]), ("c", ["c"]), ("d", ["d"]), ("e", ["e"]), ("f", ["f"]),
            ("p", ["a", "b"])]
    assert ui_fx.knob_runs(rows, lambda k: k in knobs) == [
        (ui_fx.KNOBS, ["a", "b", "c"]), ("d", ["d"]), (ui_fx.KNOBS, ["e", "f"]), ("p", ["a", "b"])]


def test_a_run_fills_the_rows_evenly_by_the_width():
    cell = 2 * (ui.KNOB_R + ui.KNOB_MARGIN) + 8 + ui_fx.KNOB_WORDS_MIN
    assert ui_fx.knobs_per_row(cell, 8, 1) == 1
    assert ui_fx.knobs_per_row(3 * cell + 16, 8, 5) == 3        # 3 + 2, not 3 + 1 + 1
    assert ui_fx.knobs_per_row(3 * cell + 16, 8, 4) == 2        # 2 + 2
    assert ui_fx.knobs_per_row(3 * cell + 16, 8, 2) == 2
    assert ui_fx.knobs_per_row(10.0, 8, 4) == 1


@pytest.mark.parametrize("width", WIDTHS)
def test_knob_params_sit_side_by_side_inside_the_pane(tmp_path, monkeypatch, width):
    with strip(tmp_path, monkeypatch, "mixed.1", fx_dir=mixed_dir(tmp_path)) as (r, d, _fx):
        _st(r)["side_w"] = width
        d.run(d.wait(4))
        (px, py), (pw, ph) = _st(r)["details_rect"]
        rects = {k: d.rect(f"mixed.1.{k}") for k in "abcdefg"}
        for k, (x0, y0, x1, y1) in rects.items():
            assert px <= x0 and x1 <= px + pw and py <= y0 and y1 <= py + ph, k
            if k != "d":
                assert x1 - x0 == pytest.approx(2 * ui.KNOB_R), k   # a knob, not a slider
        assert not _spills(d, _st(r))
        rows: dict[float, list[str]] = {}
        for k in "abc":
            rows.setdefault(round(rects[k][1]), []).append(k)
        assert max(len(v) for v in rows.values()) >= 2          # side by side
        # a b c are one run: a, b share a row's top; the slider is its own row below them
        assert rects["a"][1] == rects["b"][1]
        assert rects["d"][1] > max(rects[k][3] for k in "abc")
        assert rects["e"][1] > rects["d"][3]
        assert rects["e"][1] == rects["f"][1]
        assert rects["d"][3] - rects["d"][1] < 2 * ui.KNOB_R    # the slider is a slider


# ---- what a strip param has, on an effect knob ----

ANGLE = "wave.1.angle"


def test_an_effect_knob_drags_with_one_undo_step_and_fine_and_types(tmp_path, monkeypatch):
    with strip(tmp_path, monkeypatch, "wave.1") as (r, d, _fx):
        assert r.reg[ANGLE].widget is Widget.KNOB
        u = undo.Undo(r.reg, r.router.table)
        clock = [0.0]
        step = d.step

        def tick():
            step()
            clock[0] += 1 / 60
            u.tick(clock[0])
        d.step = tick
        p = r.reg[ANGLE]
        p.set_value(0.0)
        d.run(d.wait(40))
        u.clear()
        d.run(d.turn(ANGLE, 50, frames=10), d.park())
        assert p.base == pytest.approx(p.hi * 0.25, abs=0.05)     # a quarter of the 200 px throw
        d.run(d.wait(40))
        assert u.undo() and p.base == pytest.approx(0.0, abs=1e-6)
        assert not u.undo()                                        # one step, not one a frame
        d.run(d.turn(ANGLE, 50, frames=10, fine=True), d.park())
        assert p.base == pytest.approx(p.hi * 0.025, abs=0.01)    # ⇧: a tenth as far
        d.run(d.enter(ANGLE, 1.5), d.park())
        assert p.base == pytest.approx(1.5)
        assert not imgui.get_io().want_text_input


def test_an_effect_knob_has_the_menu_and_the_learn_frame_and_shows_a_lane(tmp_path, monkeypatch):
    opened: list[str] = []
    real = imgui.begin_popup_context_item

    def ctx(str_id=None, *a, **k):
        got = real(str_id, *a, **k)
        if got:
            opened.append(str_id)
        return got
    monkeypatch.setattr(imgui, "begin_popup_context_item", ctx)
    framed: list[tuple] = []
    real_frame = Panel._frame_item

    def note():
        lo, hi = imgui.get_item_rect_min(), imgui.get_item_rect_max()
        framed.append((lo.x, lo.y, hi.x, hi.y))
        return real_frame()
    monkeypatch.setattr(Panel, "_frame_item", staticmethod(note))
    with strip(tmp_path, monkeypatch, "wave.1") as (r, d, _fx):
        d.run(d.click(ANGLE, button=1), d.wait(1))
        assert f"##ctx.{ANGLE}" in opened
        d.run(d.key(imgui.Key.escape), d.park(), d.wait(1))
        r.panel.learn = Learn(r.reg, r.router.table, lane=r.router.lane)
        r.panel.learn.arm(ANGLE)
        d.run(d.wait(1))
        assert framed and framed[-1] == pytest.approx(d.rect(ANGLE))
        r.panel.learn = None
        said: list[str] = []
        real_text = ui_fx.ui_fields.text
        monkeypatch.setattr(ui_fx.ui_fields, "text",
                            lambda dl, x, y, h, s, *a: (said.append(s), real_text(dl, x, y, h, s, *a))[1])
        p = r.reg[ANGLE]
        p.set_value(1.0)
        p.modulate(0.1)
        r.reg.apply()
        d.run(d.wait(1))
        assert p.modulated
        assert any(s.startswith("→") for s in said)
