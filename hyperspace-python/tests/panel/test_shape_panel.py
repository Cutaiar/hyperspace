"""The shape node's panel: its sections (the set-up ones folded), which rows show by what is
on, the fractal's section only while the shape is a fractal, and the control each param gets."""

from __future__ import annotations

import itertools

import pytest

from hyperspace import ui, ui_fields, ui_graph, ui_pane, ui_shape
from hyperspace.geometry import shape_index
from hyperspace.paramspec import HANDOFF_TURN
from panel._1 import shape_page, shape_pane

S = "shape.1"
MORPH_HEAD = "section.shape.1.morph"
FACES_HEAD = "section.shape.1.face pictures"


def unfold(d, *heads):
    for head in heads:
        d.run(d.click(head), d.park(), d.wait(2))


def test_the_faces_opacity_shows_only_while_the_faces_are_on(tmp_path, monkeypatch):
    with shape_page(tmp_path, monkeypatch) as (r, d):
        r.reg["shape.1.faces"].set(False)
        d.run(d.wait(2))
        assert "shape.1.faces_opacity" not in d.rects
        r.reg["shape.1.faces"].set(True)
        d.run(d.wait(2))
        x0, _, x1, _ = d.rect("shape.1.faces_opacity")
        assert x1 - x0 == pytest.approx(2 * ui.KNOB_R)
        # in the faces' column, beside the points' and the lines'
        points, lines = d.rect("shape.1.points_alpha"), d.rect("shape.1.lines_alpha")
        assert points[1] == pytest.approx(d.rect("shape.1.faces_opacity")[1])
        assert points[0] < lines[0] < x0


def test_selecting_the_shape_shows_its_state_in_sections_under_the_wireframe(tmp_path,
                                                                             monkeypatch):
    with shape_pane(tmp_path, monkeypatch) as (r, d):
        assert ui_pane.showing(r.panel) == "selection"
        assert r.panel.graph_selected == "render:shape.1"
        assert ui_shape.shown(r.panel, S) == ("shape", "transform", "spin", "look", "morph",
                                              "face pictures")
        # the set-up sections are folded until asked for
        assert not any(pid in d.rects for pid in
                       ui_shape.ids(S, (*ui_shape.MORPH, *ui_shape.FACES)))
        unfold(d, MORPH_HEAD, FACES_HEAD)
        # every section's params, by id, in the pane
        spin = [p for p in ui_shape.ids(S, ui_shape.SPIN)     # a free clock reads its speed
                if p not in ui_shape.ids(S, ("division", "lfo"))]
        for pid in ("shape.1.form", *ui_shape.ids(S, ui_shape.TRANSFORM), *spin, "shape.1.bright",
                    "shape.1.depth4", "shape.1.points", "shape.1.lines", "shape.1.three_d",
                    "shape.1.screen_strokes", "shape.1.morph", "shape.1.morph_time",
                    "shape.1.morph_mode", "shape.1.face_map", "shape.1.face_inputs"):
            d.rect(pid)                                     # drawn (raises if not)
        # the sections run top to bottom in their order
        tops = [d.rect(pid)[1] for pid in ("shape.1.form", "shape.1.position.x",
                                           "shape.1.plane.XY", "shape.1.bright",
                                           "shape.1.morph", "shape.1.face_map")]
        assert tops == sorted(tops)
        # its copies are an instancing node's: none of their controls here
        assert not any(pid.startswith("instances.") for pid in d.rects)
        # no section page and no "open on" chip: the panel is the shape's whole editor
        assert "graph.side.open" not in d.rects
        node = next(n for n in ui_graph.view_of(r.panel).nodes if n.id == "render:shape.1")
        assert ui_graph.home_page(node) is None
        assert ui_graph.kind_icon(node) == ui_graph.SHAPE_ICON


def test_the_fractal_section_shows_only_while_the_shape_is_a_fractal(tmp_path, monkeypatch):
    with shape_pane(tmp_path, monkeypatch) as (r, d):
        assert not ui_shape.is_fractal(r.panel, S)
        assert not any(pid in d.rects for pid in ui_shape.ids(S, ui_shape.FRACTAL))
        r.reg["shape.1.form"].set(shape_index("Menger sponge"))
        d.run(d.wait(3))
        assert ui_shape.shown(r.panel, S) == ("shape", "transform", "spin", "look", "morph",
                                              "face pictures", "fractal")
        for pid in ui_shape.ids(S, ui_shape.FRACTAL):
            d.rect(pid)
        assert d.rect(FACES_HEAD)[1] < d.rect("shape.1.frac_dive")[1]
        r.reg["shape.1.form"].set(shape_index("24-cell"))
        d.run(d.wait(3))
        assert not any(pid in d.rects for pid in ui_shape.ids(S, ui_shape.FRACTAL))


def test_a_click_on_a_shape_panel_control_writes_its_param(tmp_path, monkeypatch):
    with shape_pane(tmp_path, monkeypatch) as (r, d):
        was = bool(r.reg["shape.1.plane.XY"].base)
        d.run(d.click("shape.1.plane.XY"), d.park(), d.wait(1))
        assert bool(r.reg["shape.1.plane.XY"].base) is not was
        was = bool(r.reg["shape.1.rotate"].base)
        d.run(d.click("shape.1.rotate"), d.park(), d.wait(1))
        assert bool(r.reg["shape.1.rotate"].base) is not was


def test_the_fractal_words_say_how_deep_the_view_is_and_what_a_grab_holds(tmp_path,
                                                                          monkeypatch):
    from types import SimpleNamespace
    with shape_page(tmp_path, monkeypatch) as (r, d):
        r.reg["shape.1.form"].set(shape_index("Menger sponge"))
        d.run(d.wait(2))                    # the panel reads the engine a frame on
        assert ui_shape.fractal_lines(r.panel, S, None)[1:] == [
            "0 levels in · scale " + f"{r.reg['shape.1.scale'].value:.2f}",
            "outside: a grab holds the shape"]
        deep = SimpleNamespace(path=[0, 1], inside=True)
        assert ui_shape.fractal_lines(r.panel, S, deep)[0] == "Menger sponge"
        assert ui_shape.fractal_lines(r.panel, S, deep)[1].startswith("2 levels in")
        assert ui_shape.fractal_lines(r.panel, S, deep)[2] == "inside: a grab holds the space"


def test_a_select_on_the_shapes_panel_keeps_clear_of_every_label(tmp_path, monkeypatch):
    """What the faces show, with every row up and the fractal's section drawn: the select's
    trigger ends before the next row's slider label (a binding menu's own target) begins, so a
    right-click on a label opens that label's param's menu."""
    from imgui_bundle import imgui

    from hyperspace.ui import Panel

    labels: dict[str, tuple] = {}
    real = Panel._ctx_label

    def ctx_label(self, a):
        lo, hi = imgui.get_item_rect_min(), imgui.get_item_rect_max()
        labels[a.id] = (lo.x, lo.y, hi.x, hi.y)
        return real(self, a)
    monkeypatch.setattr(Panel, "_ctx_label", ctx_label)
    with shape_pane(tmp_path, monkeypatch) as (r, d):
        r.reg["shape.1.form"].set(shape_index("Menger sponge"))
        d.run(d.wait(3))
        unfold(d, MORPH_HEAD, FACES_HEAD)
        labels.clear()
        d.run(d.wait(1))
        assert {"shape.1.frac_dive"} <= set(labels)
        for pid in ("shape.1.face_map.0", "shape.1.morph_mode.0"):
            x0, y0, x1, y1 = d.rect(pid)
            for other, (lx0, ly0, lx1, ly1) in labels.items():
                if other != pid.rsplit(".", 1)[0]:
                    apart = lx1 <= x0 or lx0 >= x1 or ly1 <= y0 or ly0 >= y1
                    assert apart, (pid, other, (x0, y0, x1, y1), (lx0, ly0, lx1, ly1))


def test_the_spin_section_draws_its_rates_and_phases_as_knobs_two_to_a_row(tmp_path, monkeypatch):
    with shape_pane(tmp_path, monkeypatch) as (r, d):
        ids = (*ui_shape.ids(S, ui_shape.RATE_KEYS), *ui_shape.ids(S, ui_shape.PHASE_KEYS))
        assert all(ui_fields.is_knob(r.panel, pid) for pid in ids)
        rects = [d.rect(pid) for pid in ids]
        # the knob is the control's rect: round, not a slider's full-width track
        for x0, y0, x1, y1 in rects:
            assert x1 - x0 == pytest.approx(2 * ui.KNOB_R) and y1 - y0 == pytest.approx(2 * ui.KNOB_R)
        # each pair shares a row; the rows are a knob field apart, rates then phases
        for left, right in zip(rects[0::2], rects[1::2]):
            assert left[1] == pytest.approx(right[1]) and left[0] < right[0]
        tops = [rect[1] for rect in rects[0::2]]
        assert tops == sorted(tops)
        for above, below in itertools.pairwise(tops):
            assert below - above >= ui_fields.knob_field_h() - 1
        # inside the pane
        (px, _), (pw, _) = ui_graph._state(r.panel)["details_rect"]
        assert all(px <= rect[0] and rect[2] <= px + pw for rect in rects)


def test_the_amounts_are_knobs_and_the_unordered_choices_radio_selectors(tmp_path, monkeypatch):
    with shape_pane(tmp_path, monkeypatch) as (r, d):
        r.reg["shape.1.form"].set(shape_index("Menger sponge"))
        r.reg["shape.1.faces"].set(True)
        r.reg["shape.1.face_turn"].set(HANDOFF_TURN)
        d.run(d.wait(3))
        unfold(d, MORPH_HEAD, FACES_HEAD)
        for key in ("position.z", "scale", "bright", "depth4", "points_alpha", "lines_alpha",
                    "faces_opacity", "morph_time", "face_settle", "frac_dive", "frac_detail",
                    "frac_far", "frac_near"):
            x0, y0, x1, y1 = d.rect(f"{S}.{key}")
            assert x1 - x0 == pytest.approx(2 * ui.KNOB_R), key
            assert y1 - y0 == pytest.approx(2 * ui.KNOB_R), key
        for key, choices in (("morph_mode", 2), ("face_map", 2), ("face_inputs", 3),
                             ("face_turn", 3)):
            for i in range(choices):
                d.rect(f"{S}.{key}.{i}")
        d.run(d.click(f"{S}.face_inputs.2"), d.park(), d.wait(2))
        assert r.reg[f"{S}.face_inputs"].base == 2
