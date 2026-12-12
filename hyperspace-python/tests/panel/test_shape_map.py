"""The shape map: the catalog's graph laid out once and shown as the
atlas, the side pane's console and the shape node's own view."""

from __future__ import annotations

import numpy as np
import pytest
from imgui_bundle import imgui

from hyperspace import catalog, ui_graph
from hyperspace import ui_shape_map as M
from hyperspace.geometry import SHAPES, shape_index
from panel._1 import shape_pane

FORM = "shape.1.form"


@pytest.fixture(scope="module")
def m():
    return M.build(catalog.graph())


def _form(r) -> int:
    return int(r.reg[FORM].base)


def test_the_layout_is_the_same_each_time_and_no_two_glyphs_overlap(m):
    assert np.allclose(m.pos, M.build(catalog.graph()).pos)
    d = np.sqrt(((m.pos[:, None] - m.pos[None]) ** 2).sum(-1))
    np.fill_diagonal(d, 1e9)
    assert (d >= m.radius[:, None] + m.radius[None, :] - 1.0).all()


def test_every_palette_gives_each_family_a_colour(m):
    assert M.PALETTE in M.PALETTES
    for name in M.PALETTES:
        colors = M.family_colors(catalog.graph()["sections"], name)
        assert len(colors) == len(m.families), name
        assert all(len(c) == 3 and all(0.0 <= x <= 1.0 for x in c) for c in colors), name
    again = M.build(catalog.graph())
    M.repaint(again, "riso")
    assert [f.color for f in again.families] == M.family_colors(catalog.graph()["sections"], "riso")


def test_a_familys_territory_holds_its_shapes_and_no_other_familys(m):
    def inside(poly, p):
        a, b = poly, np.roll(poly, -1, axis=0)
        cross = (b[:, 0] - a[:, 0]) * (p[1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (p[0] - a[:, 0])
        return bool((cross >= -1e-6).all() or (cross <= 1e-6).all())

    for k, fam in enumerate(m.families):
        assert all(inside(fam.hull, m.pos[i]) for i in fam.members), fam.name
        assert not any(inside(fam.hull, m.pos[i]) for i in range(m.n) if m.family[i] != k), fam.name


def test_a_shapes_lineage_is_its_ancestors_descendants_and_kin(m):
    idx = shape_index
    nodes, links = M.trace(m, idx("Cuboctahedron"))
    assert {idx("Cube"), idx("Octahedron"), idx("Tetrahedron"), idx("Rhombicuboctahedron"),
            idx("Moravian star"), idx("Rhombic dodecahedron")} <= nodes
    assert idx("Snub cube") not in nodes                    # the cube's other child: no kin of it
    assert all(m.links[k][0] == M.KIN or {m.links[k][1], m.links[k][2]} <= nodes for k in links)


def test_an_arrow_key_walks_to_a_shape_that_way_and_stays_where_none_lies(m):
    for i in range(m.n):
        for way in ((1.0, 0.0), (-1.0, 0.0), (0.0, 1.0), (0.0, -1.0)):
            j = M.step(m, i, way)
            if j != i:
                assert float((m.pos[j] - m.pos[i]) @ np.array(way)) > 0.0
    left = int(np.argmin(m.pos[:, 0]))
    assert M.step(m, left, (-1.0, 0.0)) == left


def test_every_shape_can_be_walked_to_with_the_arrow_keys(m):
    seen, todo = {0}, [0]
    while todo:
        i = todo.pop()
        for way in ((1.0, 0.0), (-1.0, 0.0), (0.0, 1.0), (0.0, -1.0)):
            j = M.step(m, i, way)
            if j not in seen:
                seen.add(j)
                todo.append(j)
    assert seen == set(range(m.n))


def test_the_search_answers_by_name_family_and_symbol_the_named_first(m):
    assert M.matches(m, "") == []
    assert m.names[M.matches(m, "cube")[0]] == "Cube"
    assert {m.names[i] for i in M.matches(m, "platonic")} == {
        "Tetrahedron", "Cube", "Octahedron", "Dodecahedron", "Icosahedron"}
    assert m.names[M.matches(m, "{4,3,3}")[0]] == "Tesseract"
    assert M.matches(m, "no such shape") == []


def test_the_node_view_sets_the_shape_among_its_nearest_relations(m):
    i = shape_index("Cube")
    pos, radius, links = M.ego(m, i, (238.0, 134.0))
    shown = [j for j in range(m.n) if abs(pos[j, 0]) < 119 and abs(pos[j, 1]) < 67]
    assert i in shown and 1 < len(shown) <= 1 + 3 * M.EGO_EACH
    assert radius[i] == max(radius[shown])
    assert all(i in (m.links[k][1], m.links[k][2]) for k in links)
    assert all(pos[j, 0] < pos[i, 0] for j, _ in m.parents[i] if j in shown)
    assert all(pos[j, 0] > pos[i, 0] for j, _ in m.children[i] if j in shown)


def test_the_console_takes_the_shape_clicked_and_the_arrows_walk_the_graph(tmp_path, monkeypatch):
    with shape_pane(tmp_path, monkeypatch) as (r, d):
        m = M.model(r.panel)
        start = _form(r)
        near = next(j for j in sorted(M.linked(m, start))
                    if M.NODE.format(FORM, j) in d.rects)
        d.run(d.click(M.NODE.format(FORM, near)), d.wait(3))
        assert _form(r) == near
        d.run(d.move(f"{FORM}.map"), d.wait(2))
        for key, way in M.ARROWS:
            want = M.step(m, _form(r), way)
            d.run(d.key(key), d.wait(3))
            assert _form(r) == want


def test_the_atlas_opens_takes_a_click_searches_and_closes_on_enter(tmp_path, monkeypatch):
    with shape_pane(tmp_path, monkeypatch) as (r, d):
        assert M.atlas_state(r.panel) is None
        d.run(d.click(f"{FORM}.atlas.open"), d.park(), d.wait(4))
        assert M.atlas_state(r.panel) is not None
        ico = shape_index("Icosahedron")
        d.run(d.click(M.NODE.format(M.KEY, ico)), d.park(), d.wait(3))
        assert _form(r) == ico and M.atlas_state(r.panel) is not None    # a click leaves it open
        d.run(d.click(M.SEARCH), d.type("klein"), d.key(imgui.Key.enter), d.wait(3))
        assert SHAPES[_form(r)].name == "Klein bottle"
        assert M.atlas_state(r.panel) is not None                         # the search's Enter leaves it open
        d.run(d.key(imgui.Key.enter), d.wait(3))
        assert M.atlas_state(r.panel) is None
        assert SHAPES[_form(r)].name == "Klein bottle"


def test_esc_backs_out_of_the_atlas_a_step_at_a_time(tmp_path, monkeypatch):
    with shape_pane(tmp_path, monkeypatch) as (r, d):
        esc = imgui.Key.escape
        d.run(d.click(f"{FORM}.atlas.open"), d.park(), d.wait(4))
        s = M.atlas_state(r.panel)
        assert s["zone"] == "map"
        d.run(d.key(imgui.Key.slash), d.wait(3))
        assert s["zone"] == "search"
        d.run(d.type("klein"), d.wait(2), d.key(esc), d.wait(3))
        assert s["zone"] == "map" and s["query"] == "klein"                # out of the field, the words kept
        assert M.atlas_state(r.panel) is not None
        d.run(d.key(esc), d.wait(3))
        assert s["query"] == "" and M.atlas_state(r.panel) is not None     # then the words go
        d.run(d.key(esc), d.wait(3))
        assert M.atlas_state(r.panel) is None                              # then the atlas


def test_tab_moves_the_keys_between_the_atlas_search_and_its_map(tmp_path, monkeypatch):
    with shape_pane(tmp_path, monkeypatch) as (r, d):
        d.run(d.click(f"{FORM}.atlas.open"), d.park(), d.wait(4))
        s, m = M.atlas_state(r.panel), M.model(r.panel)
        d.run(d.key(imgui.Key.tab), d.wait(3))
        assert s["zone"] == "search"
        start = _form(r)
        d.run(d.type("x"), d.key(imgui.Key.right_arrow), d.wait(3))
        assert _form(r) == start                                           # typed in: the arrows are the field's
        d.run(d.key(imgui.Key.tab), d.wait(3))
        assert s["zone"] == "map" and s["query"] == "x"
        want = M.step(m, start, (1.0, 0.0))
        d.run(d.key(imgui.Key.right_arrow), d.wait(3))
        assert _form(r) == want != start


def test_the_console_holds_the_keys_from_a_click_until_esc_and_the_node_stays_selected(tmp_path, monkeypatch):
    with shape_pane(tmp_path, monkeypatch) as (r, d):
        m = M.model(r.panel)
        start, node = _form(r), r.panel.graph_selected
        assert node is not None
        way = next(w for _, w in M.ARROWS if M.step(m, start, w) != start)
        key = next(k for k, w in M.ARROWS if w == way)
        d.run(d.move(f"{FORM}.map"), d.wait(2), d.key(key), d.wait(3))
        assert _form(r) == start                                           # hovered only: not its keys
        d.run(d.click(f"{FORM}.map"), d.wait(2), d.key(key), d.wait(3))
        walked = _form(r)
        assert walked == M.step(m, start, way)
        d.run(d.key(imgui.Key.escape), d.wait(3))
        assert r.panel.graph_selected == node                              # Esc let go of the console only
        d.run(d.key(key), d.wait(3))
        assert _form(r) == walked


def test_the_atlas_picker_gives_the_families_the_palette_clicked(tmp_path, monkeypatch):
    with shape_pane(tmp_path, monkeypatch) as (r, d):
        d.run(d.click(f"{FORM}.atlas.open"), d.park(), d.wait(4))
        m = M.model(r.panel)
        assert [f.color for f in m.families] == M.palette_colors(m, M.PALETTE)
        for name in M.PALETTES:
            d.run(d.click(M.PALETTE_ID.format(name)), d.park(), d.wait(2))
            assert [f.color for f in m.families] == M.palette_colors(m, name), name
            assert M.atlas_state(r.panel) is not None


def test_the_shape_nodes_chip_switches_its_body_to_the_map(tmp_path, monkeypatch):
    with shape_pane(tmp_path, monkeypatch) as (r, d):
        st = ui_graph._state(r.panel)
        node = next(n for n in ui_graph.view_of(r.panel).nodes if n.id == "render:shape.1")
        assert ui_graph.has_map(node) and not ui_graph.map_shown(st, node)
        assert ui_graph.toggle_map(st, node) is True
        d.run(d.wait(3))                                    # drawn as the map: no error
        assert ui_graph.map_shown(st, node)
        assert ui_graph.toggle_map(st, node) is False
