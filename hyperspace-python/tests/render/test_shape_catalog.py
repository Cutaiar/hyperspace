"""The shape catalog as one graph: every shape in one family, the links
between real shapes, descent without a cycle, and a glyph for each shape."""

from __future__ import annotations

import numpy as np

from hyperspace import catalog, glyphs
from hyperspace import geometry as G


def test_every_shape_is_in_exactly_one_family_of_the_tree():
    families = [fam for _, fams in catalog.TREE for fam in fams]
    assert len(families) == len(set(families))
    assert {s.family for s in G.SHAPES} <= set(families)


def test_a_link_joins_two_different_shapes_once():
    seen = set()
    for ln in catalog.links():
        assert ln.a != ln.b and 0 <= ln.a < len(G.SHAPES) and 0 <= ln.b < len(G.SHAPES)
        assert ln.kind in (catalog.DESCENT_KIND, catalog.KIN_KIND) and ln.how
        key = (ln.kind, ln.a, ln.b)
        assert key not in seen, (G.SHAPES[ln.a].name, G.SHAPES[ln.b].name)
        seen.add(key)
        if ln.kind == catalog.KIN_KIND:
            assert ln.a < ln.b


def test_descent_has_no_cycle():
    kids: dict[int, list[int]] = {}
    for ln in catalog.links():
        if ln.kind == catalog.DESCENT_KIND:
            kids.setdefault(ln.a, []).append(ln.b)

    def walk(i, above):
        assert i not in above, [G.SHAPES[j].name for j in above]
        for k in kids.get(i, ()):
            walk(k, above | {i})

    for i in range(len(G.SHAPES)):
        walk(i, frozenset())


def test_every_shape_is_related_to_another():
    linked = {i for ln in catalog.links() for i in (ln.a, ln.b)}
    assert linked == set(range(len(G.SHAPES)))


def test_a_compound_shape_descends_from_each_shape_it_layers():
    i = G.shape_index("Celestial cube")
    parents = {ln.a for ln in catalog.links()
               if ln.kind == catalog.DESCENT_KIND and ln.b == i and ln.how == "layer"}
    assert parents == {G.shape_index(layer.shape) for layer in G.SHAPES[i].layers}


def test_prominence_is_read_from_the_graph():
    assert catalog.rank(G.shape_index("Tesseract")) == 3              # a landmark
    assert catalog.rank(G.shape_index("Cuboctahedron")) == 2          # others descend from it
    assert catalog.rank(G.shape_index("Snub cube")) == 1


def test_the_graph_holds_every_shape_once_and_every_link():
    got = catalog.graph()
    shapes = [s for sec in got["sections"] for fam in sec["families"] for s in fam["shapes"]]
    assert sorted(s["index"] for s in shapes) == list(range(len(G.SHAPES)))
    assert all(s["name"] == G.SHAPES[s["index"]].name and s["rank"] == catalog.rank(s["index"])
               for s in shapes)
    assert [sec["name"] for sec in got["sections"]] == [sec for sec, _ in catalog.TREE]
    assert len(got["links"]) == len(catalog.links())


def test_a_glyph_is_the_shapes_edges_inside_its_cell():
    cube = glyphs.raster(G.shape_index("Cube"))
    assert cube.shape == (glyphs.CELL, glyphs.CELL) and cube.dtype == np.uint8
    assert cube.max() > 200 and 0.01 < (cube > 40).mean() < 0.35
    edge, faint = glyphs.INSET - 2, 16          # no line reaches the cell's rim
    assert cube[:edge].max() < faint and cube[-edge:].max() < faint
    assert cube[:, :edge].max() < faint and cube[:, -edge:].max() < faint
    assert not np.array_equal(cube, glyphs.raster(G.shape_index("Tesseract")))


def test_each_glyph_has_its_own_cell_of_the_atlas():
    count = len(G.SHAPES)
    cells = [glyphs.cell_uv(i, count) for i in range(count)]
    assert len(set(cells)) == count
    assert all(0.0 <= u0 < u1 <= 1.0 and 0.0 <= v0 < v1 <= 1.0 for (u0, v0), (u1, v1) in cells)
    assert glyphs.ATLAS_BYTES == glyphs.atlas_size(count)[0] * glyphs.atlas_size(count)[1] * 4


def test_the_glyph_cache_makes_nothing_until_asked_and_answers_none_until_made():
    cache = glyphs.ShapeGlyphs(ctx=None)
    assert cache.make() is False and cache.picture(0) is None and cache._thread is None
