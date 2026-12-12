"""The shape catalogue: append-only indices, honest 3D or 4D, and what
shapeframe hands the scene pass."""

from __future__ import annotations

import dataclasses
import hashlib
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

from hyperspace import catalog, fractal, shapeframe
from hyperspace import geometry as G
from hyperspace import world as W
from hyperspace.view import SHAPE, ShapeState, ViewState, shape_of

TESTS = Path(__file__).parents[1]
GOLDEN = TESTS / "golden"
DIGESTS = GOLDEN / "shape_digests.json"
FLOW_SVG = TESTS / "fixtures" / "flow-mark.svg"
GEOMETRY_TRACES = sorted((GOLDEN / "geometry").glob("*.json"))
TRACE_OF = {json.loads(p.read_text())["index"]: p for p in GEOMETRY_TRACES}

CATALOG = list(range(26, len(G.SHAPES)))           # every solid, toy and compound shape past the first 26 shapes
SOLID_FAMILIES = ("Platonic solids", "Archimedean solids", "Catalan solids",
                  "Star polyhedra", "Compounds")
SOLIDS = [i for i in CATALOG if G.SHAPES[i].family in SOLID_FAMILIES]
COMPOUNDS = [i for i in CATALOG if G.SHAPES[i].family == "Compound shapes"]
BY_NAME = {s.name: i for i, s in enumerate(G.SHAPES)}
HEART = BY_NAME["Heart"]
THREE_D = [i for i, s in enumerate(G.SHAPES) if s.dims == 3]
FOUR_D = [i for i, s in enumerate(G.SHAPES) if s.dims == 4]
SNUB = BY_NAME["Snub icosidodecadodecahedron"]
FLOW_MARK = BY_NAME["Flow mark"]
FLOW_CAPS = BY_NAME["Flow capsules"]
WD, HT = 480, 320

# V, E, F of every solid: the textbook counts. A Kepler star or a spiked
# one is counted as what is seen: its visible surface, the buried core
# left out; a uniform star by its corners, its faces whole
COUNTS = {
    "Tetrahedron": (4, 6, 4), "Cube": (8, 12, 6), "Octahedron": (6, 12, 8),
    "Dodecahedron": (20, 30, 12), "Icosahedron": (12, 30, 20),
    "Cuboctahedron": (12, 24, 14), "Truncated octahedron": (24, 36, 14),
    "Rhombicuboctahedron": (24, 48, 26), "Snub cube": (24, 60, 38),
    "Icosidodecahedron": (30, 60, 32), "Truncated icosahedron": (60, 90, 32),
    "Rhombic dodecahedron": (14, 24, 12), "Rhombic triacontahedron": (32, 60, 30),
    "Small stellated dodecahedron": (32, 90, 60), "Great stellated dodecahedron": (32, 90, 60),
    "Moravian star": (50, 144, 96), "Starburst": (32, 90, 60),
    "Stella octangula": (8, 12, 8), "Five tetrahedra": (20, 30, 20),
    "Five cubes": (20, 60, 30), "Cube + octahedron": (14, 24, 14),
    "Dodecahedron + icosahedron": (32, 60, 32),
    "Snub icosidodecadodecahedron": (60, 180, 104),
}

FACE_COUNTS = {
    "5-cell": 10,
    "Tesseract": 24,
    "16-cell": 32,
    "24-cell": 96,
    "Rectified 5-cell": 30,
    "Cubic pyramid": 18,
    "3,3-duoprism": 15,
    "Icosahedral prism": 70,
    "Dodecahedral prism": 54,
    "120-cell": 720,
    "600-cell": 1200,
    "Clifford torus": 560,
}

# name, V (corners), E of every shape by index: an index is identity, so a
# shape appended to the catalogue extends this list and none of it moves
FROZEN = [
    ('5-cell', 5, 10), ('3,3-duoprism', 9, 18), ('Cubic pyramid', 9, 20),
    ('Tesseract', 16, 32), ('Rectified 5-cell', 10, 30), ('4,8-duoprism', 32, 64),
    ('6,6-duoprism', 36, 72), ('16-cell', 8, 24), ('10,10-duoprism', 100, 200),
    ('Icosahedral prism', 24, 72), ('24-cell', 24, 96), ('Truncated tesseract', 64, 128),
    ('12,12-duoprism', 144, 288), ('Dodecahedral prism', 40, 80),
    ('20,20-duoprism', 400, 800), ('120-cell', 600, 1200), ('600-cell', 120, 720),
    ('Clifford torus', 512, 1024), ('Heart', 128, 192), ('Star', 20, 30),
    ('Rose', 186, 285), ('Torus', 512, 1024), ('Trefoil knot', 576, 1152),
    ('Starfruit', 522, 1080), ('Möbius strip', 320, 576), ('Klein bottle', 576, 1152),
    ('Tetrahedron', 4, 6), ('Cube', 8, 12), ('Octahedron', 6, 12), ('Dodecahedron', 20, 30),
    ('Icosahedron', 12, 30), ('Cuboctahedron', 12, 24), ('Truncated octahedron', 24, 36),
    ('Rhombicuboctahedron', 24, 48), ('Snub cube', 24, 60), ('Icosidodecahedron', 30, 60),
    ('Truncated icosahedron', 60, 90), ('Rhombic dodecahedron', 14, 24),
    ('Rhombic triacontahedron', 32, 60), ('Small stellated dodecahedron', 32, 90),
    ('Great stellated dodecahedron', 32, 90), ('Moravian star', 50, 144),
    ('Starburst', 32, 90), ('Stella octangula', 8, 12), ('Five tetrahedra', 20, 30),
    ('Five cubes', 20, 60), ('Cube + octahedron', 14, 24),
    ('Dodecahedron + icosahedron', 32, 60), ('Hopf fibration', 864, 864),
    ('Armillary sphere', 374, 384), ('Geodesic sphere', 92, 270),
    ('Sierpinski tetrahedron', 130, 384), ('Lissajous knot', 240, 240),
    ('Loxodrome', 240, 240), ('Orbit', 64, 64), ('Celestial tesseract', 912, 986),
    ('Celestial cube', 414, 486), ('Mysterium Cosmographicum', 744, 794),
    ('Snub 24-cell', 96, 432), ('Rectified 24-cell', 96, 288),
    ('Bitruncated 5-cell', 30, 60), ('Omnitruncated 5-cell', 120, 240),
    ('Grand antiprism', 100, 500), ('Disphenoidal 288-cell', 48, 336),
    ('Truncated 5-cell', 20, 40), ('Cantellated 5-cell', 30, 90),
    ('Runcinated 5-cell', 20, 60), ('Cantitruncated 5-cell', 60, 120),
    ('Runcitruncated 5-cell', 60, 150), ('Rectified tesseract', 32, 96),
    ('Truncated 16-cell', 48, 120), ('Cantellated tesseract', 96, 288),
    ('Runcinated tesseract', 64, 192), ('Bitruncated tesseract', 96, 192),
    ('Cantitruncated tesseract', 192, 384), ('Runcitruncated tesseract', 192, 480),
    ('Runcitruncated 16-cell', 192, 480), ('Omnitruncated tesseract', 384, 768),
    ('Truncated 24-cell', 192, 384), ('Cantellated 24-cell', 288, 864),
    ('Runcinated 24-cell', 144, 576), ('Bitruncated 24-cell', 288, 576),
    ('Cantitruncated 24-cell', 576, 1152), ('Rectified 600-cell', 720, 3600),
    ('Dual runcinated 5-cell', 30, 70), ('Grand 600-cell', 120, 720),
    ('Great 120-cell', 120, 720), ('Small stellated 120-cell', 120, 1200),
    ('Great grand stellated 120-cell', 600, 1200), ('3,4-duoprism', 12, 24),
    ('5,5-duoprism', 25, 50), ('3,8-duoprism', 24, 48), ('5,10-duoprism', 50, 100),
    ('8,8-duoprism', 64, 128), ('Pentagonal antiprism prism', 20, 50),
    ('Heptagonal antiprism prism', 28, 70), ('Octagonal antiprism prism', 32, 80),
    ('Icosidodecahedral prism', 60, 150), ('Truncated icosahedral prism', 120, 240),
    ('Flow mark', 130, 130), ('Flow capsules', 970, 2000), ('Octahedron flake', 85, 264),
    ('Menger sponge', 896, 1992), ('Cantor dust', 512, 660), ('Vicsek cross', 232, 456),
    ('Icosahedron flake', 104, 300), ('Sierpinski 5-cell', 65, 190),
    ('4D Cantor dust', 256, 480), ('4D Vicsek cross', 736, 1824),
    ('Snub icosidodecadodecahedron', 60, 180),
    ('Cinquefoil knot', 960, 1920), ('Septafoil knot', 1344, 2688),
    ('3,4-torus knot', 960, 1920), ('3,5-torus knot', 1200, 2400),
    ('Figure-eight knot', 960, 1920), ("Solomon's link", 1024, 2048),
    ('Borromean rings', 1536, 3072), ('Cabled trefoil', 1152, 2304),
    ('Clifford trefoil', 240, 240), ('Clifford cinquefoil', 240, 240),
    ('Spun trefoil', 706, 744),
]

CENTRES = {'4D Cantor dust': 'bcb46c9a5ad8230b',
           '4D Vicsek cross': 'dc7831f4db64e0b7',
           'Cantor dust': '331405ee337e3e3f',
           'Icosahedron flake': 'd9ec2cedc0408a22',
           'Menger sponge': '06277fa9731fb7d8',
           'Octahedron flake': '4cfe61fdeaa25614',
           'Sierpinski 5-cell': 'a142473a3c0bd242',
           'Sierpinski tetrahedron': '360aa265d3eff4d4',
           'Vicsek cross': '2f07b110eb4cf2e3'}


def digest(i: int) -> dict:
    """What shape i draws, hashed: V, E, the face cycles, their
    triangulation and their UVs. Floats are rounded to 1e-9 first, so a
    last-bit libm difference between machines is not a change; integers
    are hashed as they are."""
    g = G.geom(i)
    h = hashlib.sha256()
    h.update((np.round(g["V"], 9) + 0.0).tobytes())
    h.update(g["E"].tobytes())
    h.update(json.dumps(G.faces(i)).encode())
    h.update(G.face_triangles(i).tobytes())
    h.update((np.round(G.face_uvs(i), 9) + 0.0).tobytes())
    return {"name": G.SHAPES[i].name, "n": g["n"], "m": g["m"],
            "faces": len(G.faces(i)), "sha256": h.hexdigest()}


# ------------------------------------------------- indices and construction

def test_shapes_are_appended_and_keep_their_indices():
    assert len(G.SHAPES) >= len(FROZEN)
    assert G.SHAPES[25].name == "Klein bottle" and G.SHAPES[26].name == "Tetrahedron"
    for i, (name, v, e) in enumerate(FROZEN):
        g = G.geom(i)
        assert G.SHAPES[i].name == name, i
        assert (g.get("corners", g["n"]), g["m"]) == (v, e), (i, name)
    # a compound shape comes after every shape it names
    for i in COMPOUNDS:
        assert all(G.shape_index(L.shape) < i for L in G.SHAPES[i].layers)


@pytest.mark.slow
@pytest.mark.parametrize("i", range(len(G.SHAPES)), ids=[s.name for s in G.SHAPES])
def test_every_shape_is_built_as_it_was_recorded(i):
    # a shape that changes on purpose: re-record its row in shape_digests.json
    # and its trace; a polytope's row must never move
    g = G.geom(i)
    if i in TRACE_OF:
        ref = json.loads(TRACE_OF[i].read_text())
        assert g["n"] == ref["n"] and g["m"] == ref["m"]
        V_ref = np.asarray(ref["V"]).reshape(-1, 4)
        np.testing.assert_allclose(g["V"], V_ref, rtol=0, atol=1e-12)
        E_ref = np.asarray(ref["E"], dtype=np.int32).reshape(-1, 2)
        np.testing.assert_array_equal(g["E"], E_ref)
    assert digest(i) == json.loads(DIGESTS.read_text())[str(i)]


@pytest.mark.parametrize("path", GEOMETRY_TRACES, ids=lambda p: p.stem)
def test_projection_matches(path):
    ref = json.loads(path.read_text())
    g = G.geom(ref["index"])
    w, h = ref["viewport"]["width"], ref["viewport"]["height"]
    for view in ref["views"]:
        px, py, pd = G.project(g["V"], view["ang"], view["yaw"], view["pitch"], w=w, h=h)
        # golden values passed through Float32Array: compare at that precision
        np.testing.assert_allclose(px, np.asarray(view["px"]), rtol=0, atol=1e-3)
        np.testing.assert_allclose(py, np.asarray(view["py"]), rtol=0, atol=1e-3)
        np.testing.assert_allclose(pd, np.asarray(view["pd"]), rtol=0, atol=1e-6)


@pytest.mark.slow
@pytest.mark.parametrize("name", FACE_COUNTS, ids=str)
def test_each_shape_keeps_its_face_count(name):
    assert len(G.faces(BY_NAME[name])) == FACE_COUNTS[name]


def test_each_fractals_cells_keep_their_order():
    """A saved dive's path indexes each fractal's `centres`: their order is a
    file format, held here whole."""
    got = {name: hashlib.sha256(np.round(f.centres, 6).astype("<f8").tobytes()).hexdigest()[:16]
           for name, f in fractal.FRACTALS.items()}
    assert got == CENTRES


def test_the_menu_holds_every_shape_once_by_kind():
    seen = [i for _, _, ids in catalog.menu() for i in ids]
    assert sorted(seen) == list(range(len(G.SHAPES)))
    for sec, fam, ids in catalog.menu():
        if sec != "Compound shapes":
            assert all(G.SHAPES[i].dims == int(sec[0]) for i in ids), fam
        assert all(G.SHAPES[i].family == fam for i in ids)
        assert ids == sorted(ids)                    # index order within a family
    sections = [sec for sec, _, _ in catalog.menu()]
    assert sections == sorted(sections, key=["4D", "3D", "Compound shapes"].index)


# ---------------------------------------------------------------- the solids

@pytest.mark.parametrize("i", SOLIDS, ids=lambda i: G.SHAPES[i].name)
def test_a_solid_has_its_textbook_counts(i):
    # V is its corners: a pentagram's crossings are face points, not corners
    g, F = G.geom(i), G.faces(i)
    assert (g.get("corners", g["n"]), g["m"], len(F)) == COUNTS[G.SHAPES[i].name]


@pytest.mark.slow
@pytest.mark.parametrize("i", CATALOG, ids=lambda i: G.SHAPES[i].name)
def test_a_catalog_shape_is_well_formed(i):
    s, g = G.SHAPES[i], G.geom(i)
    V, E = g["V"], g["E"]
    if s.dims == 3:
        assert (V[:, 3] == 0).all(), "a 3D shape stays in w = 0"
    assert abs(np.linalg.norm(V, axis=1).max() - 1.0) < 1e-9
    assert (E[:, 0] != E[:, 1]).all()
    assert len({frozenset(e) for e in E.tolist()}) == g["m"]
    for cyc in G.faces(i):
        assert len(set(cyc)) == len(cyc) >= 3
    uv = G.face_uvs(i)
    assert uv.size == 0 or (uv.min() >= 0.0 and uv.max() <= 1.0)


@pytest.mark.parametrize("name", ["Tetrahedron", "Cube", "Octahedron", "Dodecahedron",
                                  "Icosahedron"])
def test_a_platonic_solid_is_regular(name):
    # one edge length, one face size, every corner on the sphere
    i = BY_NAME[name]
    g, F = G.geom(i), G.faces(i)
    V = g["V"]
    lens = np.linalg.norm(V[g["E"][:, 0]] - V[g["E"][:, 1]], axis=1)
    assert np.ptp(lens) < 1e-9
    assert len({len(c) for c in F}) == 1
    assert np.allclose(np.linalg.norm(V, axis=1), 1.0)


@pytest.mark.parametrize("name", ["Small stellated dodecahedron", "Great stellated dodecahedron",
                                  "Moravian star", "Starburst"])
def test_a_star_is_closed_like_a_sphere(name):
    # what shows of a star is one closed surface: every edge on two faces,
    # V - E + F = 2; its points on the circumsphere, its valleys inside it
    i = BY_NAME[name]
    g, F = G.geom(i), G.faces(i)
    count: dict = {}
    for c in F:
        for k in range(len(c)):
            e = frozenset((c[k], c[(k + 1) % len(c)]))
            count[e] = count.get(e, 0) + 1
    assert set(count.values()) == {2} and len(count) == g["m"]
    assert g["n"] - g["m"] + len(F) == 2
    r = np.linalg.norm(g["V"], axis=1)
    assert r.min() < 0.6 < r.max() == pytest.approx(1.0)


def test_a_kepler_star_is_spikes_on_its_buried_core():
    # the small stellated dodecahedron: 12 points at the icosahedron's
    # corners, 20 valleys at a buried dodecahedron's; the great stellated:
    # 20 points at the dodecahedron's, 12 valleys at an icosahedron's
    for name, points, valleys in (("Small stellated dodecahedron", 12, 20),
                                  ("Great stellated dodecahedron", 20, 12)):
        r = np.round(np.linalg.norm(G.geom(BY_NAME[name])["V"], axis=1), 9)
        assert sorted(np.unique(r, return_counts=True)[1].tolist()) == sorted([points, valleys])
        assert (r == 1.0).sum() == points


def _pentagram_edges(cyc: list, corners: int) -> list:
    """A pentagram face's edges: its outline runs tip, crossing, tip, ...,
    and an edge joins every other tip."""
    tips = [v for v in cyc if v < corners]
    assert len(tips) == 5 and tips == cyc[0::2]
    return [(tips[k], tips[(k + 2) % 5]) for k in range(5)]


def test_the_snub_icosidodecadodecahedron_is_uniform():
    # U46, | 5/3 3 5: 60 corners on the sphere, one edge length, and at
    # every corner the same six faces: four triangles, a pentagon, a
    # pentagram (3.3.3.5.3.5/3); every edge on two faces
    g, F = G.geom(SNUB), G.faces(SNUB)
    V, E, k = g["V"], g["E"], g["corners"]
    assert G.SHAPES[SNUB].family == "Star polyhedra" and G.SHAPES[SNUB].dims == 3
    assert np.allclose(np.linalg.norm(V[:k], axis=1), 1.0)
    lens = np.linalg.norm(V[E[:, 0]] - V[E[:, 1]], axis=1)
    assert np.ptp(lens) < 1e-12 and (E < k).all()
    assert Counter(len(c) for c in F) == {3: 80, 5: 12, 10: 12}
    around = [Counter() for _ in range(k)]
    sides: Counter = Counter()
    for c in F:
        for v in c:
            if v < k:
                around[v][len(c)] += 1
        pairs = (_pentagram_edges(c, k) if len(c) == 10
                 else [(c[j], c[(j + 1) % len(c)]) for j in range(len(c))])
        sides.update(frozenset(p) for p in pairs)
    assert all(a == {3: 4, 5: 1, 10: 1} for a in around)
    assert set(sides) == {frozenset(e) for e in E.tolist()} and set(sides.values()) == {2}


def test_a_pentagram_face_is_filled_once():
    # a pentagram's outline is its five tips and the five crossings of its
    # edges, a simple decagon: the triangles cover the star once (its area,
    # inner pentagon and all), its crossings lie on its edges, and the
    # crossings are face points only, joined by no edge
    g, F, T = G.geom(SNUB), G.faces(SNUB), G.face_triangles(SNUB)
    V, k = g["V"][:, :3], g["corners"]
    assert g["n"] == k + 60 and (g["E"] < k).all()
    for fi, c in enumerate(F):
        if len(c) != 10:
            continue
        tips = V[c[0::2]]
        r = np.linalg.norm(tips - tips.mean(axis=0), axis=1)[0]
        star = 5 * r * r / G.PH2 * np.sin(np.pi / 5)       # tips plus the inner pentagon
        tris = T[T[:, 3] == fi][:, :3]
        area = sum(np.linalg.norm(np.cross(V[b] - V[a], V[d] - V[a])) / 2 for a, b, d in tris)
        assert area == pytest.approx(star, rel=1e-9)
        for a, b in _pentagram_edges(c, k):
            on = [x for x in c[1::2]
                  if np.linalg.norm(np.cross(V[b] - V[a], V[x] - V[a])) < 1e-9]
            assert len(on) == 2                              # each edge crosses two others


def test_dual_compounds_cross_at_their_edges_midpoints():
    for name in ("Cube + octahedron", "Dodecahedron + icosahedron"):
        g = G.geom(BY_NAME[name])
        V, E = g["V"], g["E"]
        mids = (V[E[:, 0]] + V[E[:, 1]]) / 2
        keys = [G.kkey(m) for m in mids]
        # every midpoint is shared by exactly one edge of the other solid
        assert all(keys.count(k) == 2 for k in keys), name


def test_the_hopf_fibration_lies_on_the_3_sphere_in_linked_great_circles():
    i = BY_NAME["Hopf fibration"]
    g = G.geom(i)
    assert G.SHAPES[i].dims == 4 and G.faces(i) == []
    assert np.allclose(np.linalg.norm(g["V"], axis=1), 1.0)
    # each fibre is a great circle: its 36 points span a plane through 0
    for k in range(0, g["n"], 36):
        P = g["V"][k:k + 36]
        assert np.linalg.svd(P, compute_uv=False)[2] < 1e-9


def _bars(V: np.ndarray, faces: list) -> list:
    """Each bar's (x centre, width, height), left to right."""
    out = []
    for c in faces:
        P = V[np.asarray(c)]
        out.append((P[:, 0].mean(), np.ptp(P[:, 0]), np.ptp(P[:, 1])))
    return sorted(out)


def _svg_boxes(path: Path) -> list[tuple[float, float, float, float]]:
    """Each path's box (x0, y0, x1, y1) in the SVG, left to right: the
    mark's paths use only absolute M, C, H, V and Z, and a cubic's control
    points lie inside the box of a stadium's quarter arcs, so every point
    named counts."""
    boxes = []
    for d in re.findall(r' d="([^"]+)"', path.read_text()):
        xs, ys, x, y = [], [], 0.0, 0.0
        for cmd, args in re.findall(r"([MCHVZ])([^MCHVZ]*)", d):
            v = [float(t) for t in re.findall(r"-?\d*\.?\d+", args)]
            if cmd in "MC":
                for k in range(0, len(v), 2):
                    x, y = v[k], v[k + 1]
                    xs.append(x)
                    ys.append(y)
            elif cmd == "H":
                for x in v:
                    xs.append(x)
                    ys.append(y)
            elif cmd == "V":
                for y in v:
                    xs.append(x)
                    ys.append(y)
        boxes.append((min(xs), min(ys), max(xs), max(ys)))
    return sorted(boxes)


def test_the_flow_mark_is_five_stadia_as_the_svg_draws_them():
    # five bars of one width on one pitch, their heights the SVG's: the
    # two outer bars tallest, then the middle one, the two short ones equal
    g = G.geom(FLOW_MARK)
    V, F = g["V"], G.faces(FLOW_MARK)
    assert all(G.SHAPES[i].dims == 3 and G.SHAPES[i].family == "Vector marks"
               for i in (FLOW_MARK, FLOW_CAPS))
    assert len(F) == 5 and (V[:, 2] == 0).all() and g.get("curve")
    bars = _bars(V, F)
    widths = [b[1] for b in bars]
    assert np.ptp(widths) < 1e-9
    assert np.ptp(np.diff([b[0] for b in bars])) < 1e-3          # one pitch
    h = [b[2] / widths[0] for b in bars]                          # height in widths
    svg = [(y1 - y0) / (2 * G.FLOW_R) for _, y0, _, y1 in _svg_boxes(FLOW_SVG)]
    assert h == pytest.approx(svg, abs=1e-3)
    assert h[0] == pytest.approx(h[4], abs=0.01) and h[1] == pytest.approx(h[3])
    assert h[0] > h[2] > h[1]


# ------------------------------------------------------------------- compound shapes

@pytest.mark.parametrize("i", COMPOUNDS, ids=lambda i: G.SHAPES[i].name)
def test_a_compound_shape_is_its_layers_in_order(i):
    s, g = G.SHAPES[i], G.geom(i)
    rows = g["layers"]
    assert len(rows) == len(s.layers)
    assert rows[0][0] == 0 and rows[-1][1] == g["n"]
    for (a, b, j, spin), L in zip(rows, s.layers):
        assert G.SHAPES[j].name == L.shape and spin == L.spin
        own = G.geom(j)["V"] * L.scale
        assert np.allclose(g["V"][a:b], own / max(x.scale for x in s.layers))
    # faces only from the layers that draw them
    assert len(G.faces(i)) == sum(len(G.faces(j)) for _, _, j, _ in rows
                                  if s.layers[[r[2] for r in rows].index(j)].faces > 0)


def test_a_compound_shape_turns_each_layer_at_its_own_angles():
    # a layer is drawn where its own shape would be, scaled, at its own
    # shape's angles (a 3D layer has no W turn) times its spin
    i = BY_NAME["Celestial tesseract"]
    g = G.geom(i)
    ang, yaw, pitch = [0.3, 0.7, 1.1, 0.5, 0.9, 1.3], 0.4, 0.25
    px, py, pd, _ = G.shape_screen(i, G.angles_spin(ang), G.turn_matrix(yaw, pitch))
    s = ShapeState.at(form=i, ang=ang, yaw=yaw, pitch=pitch)
    for got, want in zip(G.shape_screen(i, s.spin_matrix, s.turn()), (px, py, pd)):
        assert np.allclose(got, want)          # the spin set by angles: each layer its own
    for a, b, j, spin in g["layers"]:
        la = [x * spin for x in G.drawn_angles(j, ang)]
        qx, qy, qd, _ = G.project_h(g["V"][a:b], la, yaw, pitch)
        assert np.allclose(px[a:b], qx) and np.allclose(py[a:b], qy)
        if G.is_3d(j):
            qd = G.view_depth(g["V"][a:b], la, yaw, pitch)
        assert np.allclose(pd[a:b], qd)


def test_a_shape_that_is_not_a_compound_is_drawn_as_project_h():
    # shape_screen on one shape is project_h at drawn_angles, the depth cue
    # swapped for a 3D one: the parity oracle's path
    ang, yaw, pitch = [0.3, 0.1, 0.7, 0.2, 0.5, 0.9], 0.4, -0.2
    for i in (3, 18, 21, BY_NAME["Cube"]):
        V = G.geom(i)["V"]
        a = G.drawn_angles(i, ang)
        want = list(G.project_h(V, a, yaw, pitch))
        if G.is_3d(i):
            want[2] = G.view_depth(V, a, yaw, pitch)
        for got, w in zip(G.shape_screen(i, G.angles_spin(ang), G.turn_matrix(yaw, pitch)), want):
            assert np.allclose(got, w, rtol=1e-12, atol=1e-9)


# ------------------------------------------------------ 4D or 3D, honestly

def test_a_shape_is_4d_or_3d_and_a_3d_one_sits_at_w_0():
    assert all(s.dims == 4 for s in G.SHAPES[:18])
    assert all(s.dims in G.DIMS for s in G.SHAPES)
    # every 4D shape is in a 4D family of the menu, every 3D one in a 3D one
    for sec, _, ids in catalog.menu():
        if sec != "Compound shapes":
            assert {G.SHAPES[i].dims for i in ids} == {int(sec[0])}
    with pytest.raises(ValueError):
        dataclasses.replace(G.SHAPES[21], dims=5)
    # nothing invented for a fourth dimension it does not have
    for i in THREE_D:
        assert (G.geom(i)["V"][:, 3] == 0).all(), G.SHAPES[i].name


def test_drawn_angles_drop_the_w_turns_only_for_a_3d_shape():
    ang = [0.3, 0.1, 0.7, 0.2, 0.5, 0.9]
    for i in FOUR_D:
        assert G.drawn_angles(i, ang) is ang
    out = G.drawn_angles(HEART, ang)
    assert out == [0.3, 0.1, 0.7, 0.0, 0.0, 0.0]
    assert ang == [0.3, 0.1, 0.7, 0.2, 0.5, 0.9], "the view's angles are never written"
    # turned in a W plane alone it is where it was, whatever the angle
    V = G.geom(HEART)["V"]
    for a in np.linspace(0, 2 * math.pi, 13):
        for p in (3, 4, 5):
            ang = [0.0] * 6
            ang[p] = a
            assert np.array_equal(G.rotate4(V, G.drawn_angles(HEART, ang)), V)


@pytest.mark.slow
@pytest.mark.parametrize("i", FOUR_D, ids=lambda i: G.SHAPES[i].name)
def test_every_4d_shape_clears_the_volume_floor(i):
    # every polytope and the Clifford torus keep at least this much volume
    # through every W plane, from rest and from a generic pose
    for pose in (None, G.GENERIC_POSE):
        for plane in ("XW", "YW", "ZW"):
            assert G.sweep_ratios(i, plane, pose=pose).min() >= G.VOLUME_FLOOR, plane


@pytest.mark.slow
def test_the_renderer_draws_a_3d_shape_without_its_w_turns():
    from hyperspace.render import render_offscreen

    def frame(i, plane=None):
        s = ViewState(nodes={SHAPE: ShapeState(form=i, playing=False)})
        shape_of(s).ang = [0.0] * 6
        if plane:
            shape_of(s).ang[G.PLANE_NAMES.index(plane)] = 1.1
        return render_offscreen(s, 96, 96)

    rest = frame(HEART)
    for plane in ("XW", "YW", "ZW"):
        assert np.array_equal(frame(HEART, plane), rest), plane
    assert not np.array_equal(frame(HEART, "XZ"), rest)
    # a 4D shape is turned by them
    assert not np.array_equal(frame(3, "XW"), frame(3))


@pytest.mark.slow
@pytest.mark.parametrize("i", range(len(G.SHAPES)), ids=[s.name for s in G.SHAPES])
def test_shape_renders(ctx, i):
    from hyperspace.render import render_offscreen

    s = ViewState(nodes={SHAPE: ShapeState.at(form=i, ang=[0.3, 0.7, 1.1, 0.5, 0.9, 1.3], yaw=0.4,
                                              pitch=0.25)})
    img = render_offscreen(s, 600, 400, ctx=ctx)
    assert ctx.error == "GL_NO_ERROR"
    assert img.shape == (400, 600, 3)
    assert img.max() > 0, "frame is entirely black"
    # red vertex pixels and white-ish edge pixels both present, but a
    # curve draws no points
    if not G.geom(i).get("curve"):
        assert (img[:, :, 0] > img[:, :, 1]).any(), "no red-dominant (vertex) pixels"


# ------------------------------------------------------- what shapeframe gives

def _turned(i: int, **kw) -> ViewState:
    s = ViewState(nodes={SHAPE: ShapeState.at(form=i, ang=[0.3, 0.1, 0.2, 0.4, 0.5, 0.6], yaw=0.4,
                                              pitch=0.2, faces=True, lines=True, points=True)})
    shape = shape_of(s)
    for k, v in kw.items():
        setattr(shape if hasattr(shape, k) else s, k, v)
    return s


def _offset():
    return W.Pose.turn3(W.qexp([0.2, -0.4, 0.3]), (0.3, -0.2, 0.5)).model3()


def _draw(ctx, s, world=None) -> bytes:
    from hyperspace.render import Renderer

    r = Renderer(ctx)
    r.world = world
    tex = ctx.texture((WD, HT), 4)
    dep = ctx.depth_texture((WD, HT))
    fbo = ctx.framebuffer(color_attachments=[tex], depth_attachment=dep)
    fbo.use()
    ctx.viewport = (0, 0, WD, HT)
    try:
        r.draw_shape(s, WD, HT, t_now=0.0)
        assert ctx.error == "GL_NO_ERROR"
        out = fbo.read(components=4) + dep.read()
        if shape_of(s).faces:
            r.scene.ensure((WD, HT), 0)
            r._draw_cover(WD, HT)               # the look-back's cover, too
            assert ctx.error == "GL_NO_ERROR"
        return out
    finally:
        for res in (fbo, tex, dep):
            res.release()


@pytest.mark.slow
@pytest.mark.parametrize("i", [i for i in range(len(G.SHAPES)) if fractal.spec_of(i) is None])
def test_the_provider_gives_a_fixed_shape_what_draw_shape_made(i):
    """Every field draw_shape computes for a fixed shape or a compound shape,
    byte for byte, from the same calls."""
    s = shape_of(_turned(i))
    sf = shapeframe.frame(s, WD, HT)
    P, w4, pd = G.shape_model(i, s.spin_matrix, s.turn(), d4=s.depth4)
    g = G.geom(i)
    assert sf.g is g
    assert np.array_equal(sf.P, P) and np.array_equal(sf.w4, w4) and np.array_equal(sf.pd, pd)
    assert sf.cue is None and sf.dens_m == g["m"] and sf.zoom_strokes and sf.walk is None
    assert sf.style is g.get("style")
    assert isinstance(shapeframe.provider(i), shapeframe.Compound if g.get("layers")
                      else shapeframe.Fixed)
    tris, uv, ta = sf.faces()
    assert tris is G.face_triangles(i) and ta is None
    assert np.array_equal(uv, G.face_uvs(i).reshape(-1, 3, 2))
    # with the world's offset: the 3D shapes' cue turned
    off = _offset()
    turned = shapeframe.frame(s, WD, HT, off)
    assert np.array_equal(turned.pd, G.turned_depth(i, P, pd, off))


@pytest.mark.slow
@pytest.mark.parametrize("i", [3, 10, next(i for i, x in enumerate(G.SHAPES)
                                             if x.family == "Compound shapes")])
def test_the_line_order_switch_leaves_a_fixed_shape_alone(ctx, i):
    """`shape.1.frac_additive` is a fractal's alone: a fixed shape's frame is
    the same bytes with it on."""
    shots = []
    for add in (False, True):
        shots.append(_draw(ctx, _turned(i, frac_additive=add, instances=3)))
    assert shots[0] == shots[1]


# V / E / F as the shortlist checked them against a convex hull
POLYTOPES = {
    "Snub 24-cell": (96, 432, 480, {3: 480}),
    "Rectified 24-cell": (96, 288, 240, {3: 96, 4: 144}),
    "Bitruncated 5-cell": (30, 60, 40, {3: 20, 6: 20}),
    "Omnitruncated 5-cell": (120, 240, 150, {4: 90, 6: 60}),
    "Grand antiprism": (100, 500, 720, {3: 700, 5: 20}),
    "Disphenoidal 288-cell": (48, 336, 576, {3: 576}),
    # the rest of it: every candidate its sheet drew and every form it gave
    # a recipe for (the star polychora as below)
    "Truncated 5-cell": (20, 40, 30, {3: 20, 6: 10}),
    "Cantellated 5-cell": (30, 90, 80, {3: 50, 4: 30}),
    "Runcinated 5-cell": (20, 60, 70, {3: 40, 4: 30}),
    "Cantitruncated 5-cell": (60, 120, 80, {3: 20, 4: 30, 6: 30}),
    "Runcitruncated 5-cell": (60, 150, 120, {3: 40, 4: 60, 6: 20}),
    "Rectified tesseract": (32, 96, 88, {3: 64, 4: 24}),
    "Truncated 16-cell": (48, 120, 96, {3: 64, 6: 32}),
    "Cantellated tesseract": (96, 288, 248, {3: 128, 4: 120}),
    "Runcinated tesseract": (64, 192, 208, {3: 64, 4: 144}),
    "Bitruncated tesseract": (96, 192, 120, {3: 32, 4: 24, 6: 64}),
    "Cantitruncated tesseract": (192, 384, 248, {3: 64, 4: 96, 6: 64, 8: 24}),
    "Runcitruncated tesseract": (192, 480, 368, {3: 128, 4: 192, 8: 48}),
    "Runcitruncated 16-cell": (192, 480, 368, {3: 64, 4: 240, 6: 64}),
    "Omnitruncated tesseract": (384, 768, 464, {4: 288, 6: 128, 8: 48}),
    "Truncated 24-cell": (192, 384, 240, {4: 144, 6: 96}),
    "Cantellated 24-cell": (288, 864, 720, {3: 288, 4: 432}),
    "Runcinated 24-cell": (144, 576, 672, {3: 384, 4: 288}),
    "Bitruncated 24-cell": (288, 576, 336, {3: 192, 8: 144}),
    "Cantitruncated 24-cell": (576, 1152, 720, {3: 192, 4: 288, 6: 96, 8: 144}),
    "Rectified 600-cell": (720, 3600, 3600, {3: 3600}),
    "Dual runcinated 5-cell": (30, 70, 60, {4: 60}),
    # the stars: faces where they are triangles or convex pentagons; a
    # {5/2} pentagram face needs its edges' crossings as points, which
    # `_star` does not add, so those two are drawn as lines
    "Grand 600-cell": (120, 720, 1200, {3: 1200}),
    "Great 120-cell": (120, 720, 720, {5: 720}),
    "Small stellated 120-cell": (120, 1200, 0, {}),
    "Great grand stellated 120-cell": (600, 1200, 0, {}),
    # its cheap extras: V = nm, E = 2nm for a duoprism; a prism of a solid
    # with (V, E, F) has (2V, 2E + V, 2F + E)
    "3,4-duoprism": (12, 24, 19, {3: 4, 4: 15}),
    "5,5-duoprism": (25, 50, 35, {4: 25, 5: 10}),
    "3,8-duoprism": (24, 48, 35, {3: 8, 4: 24, 8: 3}),
    "5,10-duoprism": (50, 100, 65, {4: 50, 5: 10, 10: 5}),
    "8,8-duoprism": (64, 128, 80, {4: 64, 8: 16}),
    "Pentagonal antiprism prism": (20, 50, 44, {3: 20, 4: 20, 5: 4}),
    "Heptagonal antiprism prism": (28, 70, 60, {3: 28, 4: 28, 7: 4}),
    "Octagonal antiprism prism": (32, 80, 68, {3: 32, 4: 32, 8: 4}),
    "Icosidodecahedral prism": (60, 150, 124, {3: 40, 4: 60, 5: 24}),
    "Truncated icosahedral prism": (120, 240, 154, {4: 90, 5: 24, 6: 40}),
}


@pytest.mark.parametrize("name", POLYTOPES, ids=str)
def test_a_shortlisted_polytope_has_the_measured_counts(name):
    i = BY_NAME[name]
    g, F = G.geom(i), G.faces(i)
    n, m, f, sizes = POLYTOPES[name]
    assert G.SHAPES[i].dims == 4
    assert (g["n"], g["m"], len(F)) == (n, m, f)
    assert dict(Counter(len(c) for c in F)) == sizes


if __name__ == "__main__" and "--record" in sys.argv:
    DIGESTS.write_text(json.dumps({str(i): digest(i) for i in range(len(G.SHAPES))},
                                  indent=1, ensure_ascii=False) + "\n")
    print("wrote", DIGESTS)
