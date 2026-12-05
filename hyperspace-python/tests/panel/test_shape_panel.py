"""The shape node's panel: its sections, which rows show by what is on, and the fractal's
section only while the shape is a fractal."""

from __future__ import annotations

from hyperspace import ui_graph, ui_pane, ui_shape
from hyperspace.geometry import shape_index
from panel._1 import shape_page, shape_pane


def test_the_faces_opacity_shows_only_while_the_faces_are_on(tmp_path, monkeypatch):
    with shape_page(tmp_path, monkeypatch) as (r, d):
        r.reg["shape.1.faces"].set(False)
        d.run(d.wait(2))
        assert "shape.1.faces_opacity" not in d.rects
        r.reg["shape.1.faces"].set(True)
        d.run(d.wait(2))
        x0, _, x1, _ = d.rect("shape.1.faces_opacity")
        assert x1 - x0 > 100


def test_the_copies_rows_past_the_count_show_only_with_more_than_one(tmp_path, monkeypatch):
    with shape_page(tmp_path, monkeypatch) as (r, d):
        assert "view.inst_persp" in d.rects and "view.inst_layout" in d.rects
        r.reg["view.instances"].set(1)
        d.run(d.wait(2))
        assert "view.instances" in d.rects and "view.inst_fit" in d.rects
        assert "view.inst_layout" not in d.rects and "view.inst_persp" not in d.rects


def test_selecting_the_shape_shows_its_state_in_sections_under_the_wireframe(tmp_path,
                                                                             monkeypatch):
    with shape_pane(tmp_path, monkeypatch) as (r, d):
        assert ui_pane.showing(r.panel) == "selection"
        assert r.panel.graph_selected == "render:shape.1"
        assert ui_shape.shown(r.panel) == ("shape", "transform", "spin", "look", "copies")
        # every section's params, by id, in the pane
        for pid in ("shape.1.form", *ui_shape.TRANSFORM, *ui_shape.SPIN, "shape.1.bright",
                    "shape.1.depth4", "shape.1.points", "shape.1.lines", "shape.1.three_d",
                    "shape.1.screen_strokes", "shape.1.face_map", "view.instances"):
            d.rect(pid)                                     # drawn (raises if not)
        # the sections run top to bottom in their order
        tops = [d.rect(pid)[1] for pid in ("shape.1.form", "shape.1.position.x",
                                           "shape.1.plane.XY", "shape.1.bright",
                                           "view.instances")]
        assert tops == sorted(tops)
        # no section page and no "open on" chip: the panel is the shape's whole editor
        assert "graph.side.open" not in d.rects
        node = next(n for n in ui_graph.view_of(r.panel).nodes if n.id == "render:shape.1")
        assert ui_graph.home_page(node) is None
        assert ui_graph.kind_icon(node) == ui_graph.SHAPE_ICON


def test_the_fractal_section_shows_only_while_the_shape_is_a_fractal(tmp_path, monkeypatch):
    with shape_pane(tmp_path, monkeypatch) as (r, d):
        assert not ui_shape.is_fractal(r.panel)
        assert not any(pid in d.rects for pid in ui_shape.FRACTAL)
        r.reg["shape.1.form"].set(shape_index("Menger sponge"))
        d.run(d.wait(3))
        assert ui_shape.shown(r.panel) == ("shape", "transform", "spin", "look", "fractal",
                                           "copies")
        for pid in ui_shape.FRACTAL:
            d.rect(pid)
        assert d.rect("shape.1.face_map")[1] < d.rect("shape.1.frac_dive")[1] \
            < d.rect("view.instances")[1]
        r.reg["shape.1.form"].set(shape_index("24-cell"))
        d.run(d.wait(3))
        assert not any(pid in d.rects for pid in ui_shape.FRACTAL)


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
    with shape_page(tmp_path, monkeypatch) as (r, _d):
        r.reg["shape.1.form"].set(shape_index("Menger sponge"))
        assert ui_shape.fractal_lines(r.panel, None)[1:] == [
            "0 levels in · scale " + f"{r.reg['shape.1.scale'].value:.2f}",
            "outside: a grab holds the shape"]
        deep = SimpleNamespace(path=[0, 1], inside=True)
        assert ui_shape.fractal_lines(r.panel, deep)[0] == "Menger sponge"
        assert ui_shape.fractal_lines(r.panel, deep)[1].startswith("2 levels in")
        assert ui_shape.fractal_lines(r.panel, deep)[2] == "inside: a grab holds the space"


def test_a_select_on_the_shapes_panel_keeps_clear_of_every_label(tmp_path, monkeypatch):
    """The copies' selects and what the faces show, with every row up and the fractal's section
    drawn: each select's trigger ends before the next row's slider label (a binding menu's own
    target) begins, so a right-click on a label opens that label's param's menu."""
    from imgui_bundle import imgui

    from hyperspace.field import NAMES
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
        r.reg["view.instances"].set(12)
        r.reg["view.inst_layout"].set(NAMES.index("fcc"))
        r.reg["view.inst_motion"].set(1)
        d.run(d.wait(3))
        labels.clear()
        d.run(d.wait(1))
        assert {"view.inst_amp", "view.inst_rate", "shape.1.frac_dive"} <= set(labels)
        for pid in ("shape.1.face_map", "view.inst_layout", "view.inst_motion"):
            x0, y0, x1, y1 = d.rect(pid)
            for other, (lx0, ly0, lx1, ly1) in labels.items():
                if other != pid:
                    apart = lx1 <= x0 or lx0 >= x1 or ly1 <= y0 or ly0 >= y1
                    assert apart, (pid, other, (x0, y0, x1, y1), (lx0, ly0, lx1, ly1))
