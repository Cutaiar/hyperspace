"""The shape catalog as one graph: how the shapes of `geometry.SHAPES` are
grouped and how they are related.

Three kinds of edge, and nothing else, say where a shape sits:

- **member**: a shape is in one family (`geometry.Form.family`) and a
  family in one section (`TREE`). The Shape menu is this tree read in
  order (`menu`).
- **descent** (`DESCENT`, directed): one shape made from another by a
  named operation: truncate, rectify, stellate, a prism over it, a fractal
  of it, a compound of it. A compound shape descends from each shape it
  layers (`geometry.Form.layers`), which is read from the form and not
  stated again here. Descent has no cycle.
- **kin** (`KIN`, undirected): two shapes that are each other's dual, the
  same idea a dimension apart, or share a construction.

**Prominence** (`rank`) is read from the graph: a landmark (`LANDMARKS`,
the shapes a family is named for or grown from) is 3, any other shape
something descends from is 2, the rest 1.

A shape is named here by its `geometry.SHAPES` name; `links` resolves the
names to indices once. The index stays a shape's identity (a loadable
patch holds it): this module orders and relates shapes, it never renumbers
them.

Imports `geometry` only.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache

from . import geometry

MEMBER, DESCENT_KIND, KIN_KIND = "member", "descent", "kin"

# The group tree: sections, each a run of families, every shape in exactly
# one family.
TREE = (
    ("4D", ("Regular polytopes", "5-cell family", "Tesseract family", "24-cell family",
            "600-cell family", "Catalan duals", "Star polychora", "Prisms and pyramids",
            "Surfaces and fibrations", "Knots in 4D", "4D fractals")),
    ("3D", ("Surfaces", "Knots and links", "Platonic solids", "Archimedean solids",
            "Catalan solids", "Star polyhedra", "Compounds", "Mathematical toys", "Fractals",
            "Vector marks")),
    ("Compound shapes", ("Compound shapes",)),
)

# (parent, how the child is made from it, the children)
DESCENT = (
    # ---- the 5-cell and what is cut from it
    ("5-cell", "truncate", ("Truncated 5-cell",)),
    ("5-cell", "rectify", ("Rectified 5-cell",)),
    ("5-cell", "runcinate", ("Runcinated 5-cell",)),
    ("Truncated 5-cell", "bitruncate", ("Bitruncated 5-cell",)),
    ("Rectified 5-cell", "cantellate", ("Cantellated 5-cell",)),
    ("Rectified 5-cell", "truncate", ("Cantitruncated 5-cell",)),
    ("Runcinated 5-cell", "truncate", ("Runcitruncated 5-cell",)),
    ("Cantitruncated 5-cell", "runcinate", ("Omnitruncated 5-cell",)),
    ("5-cell", "fractal", ("Sierpinski 5-cell",)),
    # ---- the tesseract and the 16-cell
    ("Tesseract", "truncate", ("Truncated tesseract",)),
    ("Tesseract", "rectify", ("Rectified tesseract",)),
    ("Tesseract", "runcinate", ("Runcinated tesseract",)),
    ("Truncated tesseract", "bitruncate", ("Bitruncated tesseract",)),
    ("Rectified tesseract", "cantellate", ("Cantellated tesseract",)),
    ("Rectified tesseract", "truncate", ("Cantitruncated tesseract",)),
    ("Runcinated tesseract", "truncate", ("Runcitruncated tesseract", "Runcitruncated 16-cell")),
    ("Cantitruncated tesseract", "runcinate", ("Omnitruncated tesseract",)),
    ("16-cell", "truncate", ("Truncated 16-cell",)),
    ("16-cell", "rectify", ("24-cell",)),
    ("Tesseract", "fractal", ("4D Cantor dust", "4D Vicsek cross")),
    ("Tesseract", "widen a square", ("4,8-duoprism",)),
    # ---- the 24-cell
    ("24-cell", "truncate", ("Truncated 24-cell",)),
    ("24-cell", "rectify", ("Rectified 24-cell",)),
    ("24-cell", "runcinate", ("Runcinated 24-cell",)),
    ("Truncated 24-cell", "bitruncate", ("Bitruncated 24-cell",)),
    ("Truncated 24-cell", "alternate", ("Snub 24-cell",)),
    ("Rectified 24-cell", "cantellate", ("Cantellated 24-cell",)),
    ("Rectified 24-cell", "truncate", ("Cantitruncated 24-cell",)),
    # ---- the 120-cell and the 600-cell
    ("600-cell", "rectify", ("Rectified 600-cell",)),
    ("600-cell", "diminish", ("Snub 24-cell", "Grand antiprism")),
    ("600-cell", "stellate", ("Grand 600-cell",)),
    ("120-cell", "stellate", ("Small stellated 120-cell", "Great grand stellated 120-cell")),
    ("120-cell", "greaten", ("Great 120-cell",)),
    # ---- prisms, pyramids and duoprisms
    ("Cube", "pyramid", ("Cubic pyramid",)),
    ("Icosahedron", "prism", ("Icosahedral prism",)),
    ("Dodecahedron", "prism", ("Dodecahedral prism",)),
    ("Icosidodecahedron", "prism", ("Icosidodecahedral prism",)),
    ("Truncated icosahedron", "prism", ("Truncated icosahedral prism",)),
    ("3,3-duoprism", "more sides", ("3,4-duoprism", "5,5-duoprism")),
    ("3,4-duoprism", "more sides", ("3,8-duoprism", "4,8-duoprism")),
    ("5,5-duoprism", "more sides", ("5,10-duoprism", "6,6-duoprism")),
    ("6,6-duoprism", "more sides", ("8,8-duoprism",)),
    ("4,8-duoprism", "more sides", ("8,8-duoprism",)),
    ("5,10-duoprism", "more sides", ("10,10-duoprism",)),
    ("8,8-duoprism", "more sides", ("10,10-duoprism",)),
    ("10,10-duoprism", "more sides", ("12,12-duoprism",)),
    ("12,12-duoprism", "more sides", ("20,20-duoprism",)),
    ("20,20-duoprism", "the limit", ("Clifford torus",)),
    ("Pentagonal antiprism prism", "more sides", ("Heptagonal antiprism prism",)),
    ("Heptagonal antiprism prism", "more sides", ("Octagonal antiprism prism",)),
    # ---- surfaces, curves and knots
    ("Orbit", "sweep", ("Torus",)),
    ("Orbit", "rings", ("Armillary sphere", "Borromean rings")),
    ("Orbit", "fibre", ("Hopf fibration",)),
    ("Orbit", "three frequencies", ("Lissajous knot",)),
    ("Orbit", "hold a bearing", ("Loxodrome",)),
    ("Rose", "round a sphere", ("Starfruit",)),
    ("Möbius strip", "glue two", ("Klein bottle",)),
    ("Torus", "wind 2 by 3", ("Trefoil knot",)),
    ("Torus", "wind 3 by 4", ("3,4-torus knot",)),
    ("Torus", "wind 2 by 4", ("Solomon's link",)),
    ("Trefoil knot", "two more crossings", ("Cinquefoil knot",)),
    ("Cinquefoil knot", "two more crossings", ("Septafoil knot",)),
    ("3,4-torus knot", "one more turn", ("3,5-torus knot",)),
    ("Trefoil knot", "cable", ("Cabled trefoil",)),
    ("Trefoil knot", "spin", ("Spun trefoil",)),
    ("Clifford torus", "wind 2 by 3", ("Clifford trefoil",)),
    ("Clifford torus", "wind 2 by 5", ("Clifford cinquefoil",)),
    # ---- the Platonic solids and what is cut from them
    ("Tetrahedron", "rectify", ("Octahedron",)),
    ("Octahedron", "snub", ("Icosahedron",)),
    ("Cube", "rectify", ("Cuboctahedron",)),
    ("Octahedron", "rectify", ("Cuboctahedron",)),
    ("Octahedron", "truncate", ("Truncated octahedron",)),
    ("Cuboctahedron", "cantellate", ("Rhombicuboctahedron",)),
    ("Cube", "snub", ("Snub cube",)),
    ("Dodecahedron", "rectify", ("Icosidodecahedron",)),
    ("Icosahedron", "rectify", ("Icosidodecahedron",)),
    ("Icosahedron", "truncate", ("Truncated icosahedron",)),
    ("Icosahedron", "subdivide", ("Geodesic sphere",)),
    # ---- stars and compounds
    ("Dodecahedron", "stellate", ("Small stellated dodecahedron",)),
    ("Small stellated dodecahedron", "stellate", ("Great stellated dodecahedron",)),
    ("Rhombicuboctahedron", "spike", ("Moravian star",)),
    ("Icosahedron", "spike", ("Starburst",)),
    ("Tetrahedron", "compound", ("Stella octangula", "Five tetrahedra")),
    ("Cube", "compound", ("Five cubes", "Cube + octahedron")),
    ("Octahedron", "compound", ("Cube + octahedron",)),
    ("Dodecahedron", "compound", ("Dodecahedron + icosahedron",)),
    ("Icosahedron", "compound", ("Dodecahedron + icosahedron",)),
    # ---- fractals
    ("Tetrahedron", "fractal", ("Sierpinski tetrahedron",)),
    ("Octahedron", "fractal", ("Octahedron flake",)),
    ("Cube", "fractal", ("Menger sponge", "Cantor dust", "Vicsek cross")),
    ("Icosahedron", "fractal", ("Icosahedron flake",)),
    # ---- vector marks
    ("Flow mark", "revolve", ("Flow capsules",)),
)

# (a shape, what the two are to each other, the others)
KIN = (
    # ---- duals
    ("Cube", "dual", ("Octahedron",)),
    ("Dodecahedron", "dual", ("Icosahedron",)),
    ("Tesseract", "dual", ("16-cell",)),
    ("120-cell", "dual", ("600-cell",)),
    ("Cuboctahedron", "dual", ("Rhombic dodecahedron",)),
    ("Icosidodecahedron", "dual", ("Rhombic triacontahedron",)),
    ("Bitruncated 24-cell", "dual", ("Disphenoidal 288-cell",)),
    ("Runcinated 5-cell", "dual", ("Dual runcinated 5-cell",)),
    ("Grand 600-cell", "dual", ("Great grand stellated 120-cell",)),
    # ---- the same idea a dimension apart
    ("Tetrahedron", "a dimension apart", ("5-cell",)),
    ("Cube", "a dimension apart", ("Tesseract",)),
    ("Octahedron", "a dimension apart", ("16-cell",)),
    ("Dodecahedron", "a dimension apart", ("120-cell",)),
    ("Icosahedron", "a dimension apart", ("600-cell",)),
    ("Torus", "a dimension apart", ("Clifford torus",)),
    ("Trefoil knot", "a dimension apart", ("Clifford trefoil",)),
    ("Cinquefoil knot", "a dimension apart", ("Clifford cinquefoil",)),
    ("Small stellated dodecahedron", "a dimension apart", ("Small stellated 120-cell",)),
    ("Great stellated dodecahedron", "a dimension apart", ("Great grand stellated 120-cell",)),
    ("Sierpinski tetrahedron", "a dimension apart", ("Sierpinski 5-cell",)),
    ("Cantor dust", "a dimension apart", ("4D Cantor dust",)),
    ("Vicsek cross", "a dimension apart", ("4D Vicsek cross",)),
    # ---- a shared construction
    ("600-cell", "the same edges", ("Great 120-cell",)),
    ("Grand antiprism", "built of", ("Pentagonal antiprism prism",)),
    ("Hopf fibration", "its fibres tile", ("Clifford torus",)),
    ("Stella octangula", "its hull", ("Cube",)),
    ("Stella octangula", "its core", ("Octahedron",)),
    ("Cube + octahedron", "its core", ("Cuboctahedron",)),
    ("Cube + octahedron", "its hull", ("Rhombic dodecahedron",)),
    ("Dodecahedron + icosahedron", "its core", ("Icosidodecahedron",)),
    ("Dodecahedron + icosahedron", "its hull", ("Rhombic triacontahedron",)),
    ("Five tetrahedra", "its hull", ("Dodecahedron",)),
    ("Five cubes", "its hull", ("Dodecahedron",)),
    ("Great stellated dodecahedron", "the same points", ("Starburst",)),
    ("Snub cube", "chiral snubs", ("Snub icosidodecadodecahedron",)),
    ("Star", "a pentagram", ("Small stellated dodecahedron",)),
    ("Rose", "a plane curve, extruded", ("Heart", "Star")),
    ("Torus", "no boundary, χ = 0", ("Klein bottle",)),
    ("Trefoil knot", "the next knot", ("Figure-eight knot",)),
    ("Solomon's link", "links", ("Borromean rings",)),
    ("Lissajous knot", "a curve, knotted", ("Figure-eight knot",)),
    ("Loxodrome", "drawn on a sphere", ("Geodesic sphere",)),
)

# The shapes a family is named for or grown from.
LANDMARKS = frozenset({
    "5-cell", "Tesseract", "16-cell", "24-cell", "120-cell", "600-cell",
    "Tetrahedron", "Cube", "Octahedron", "Dodecahedron", "Icosahedron",
    "Torus", "Trefoil knot", "Klein bottle", "Hopf fibration", "Clifford torus", "Orbit",
})


@dataclass(frozen=True)
class Link:
    """One edge between two shapes, by index: `kind` descent (`a` the
    parent, `b` the child) or kin (`a` < `b`), and `how` in words."""
    kind: str
    a: int
    b: int
    how: str


def menu() -> list[tuple[str, str, list[int]]]:
    """(section, family, shape indices in index order) for every family of
    `TREE` that has shapes, in the tree's order."""
    shapes = geometry.SHAPES
    return [(sec, fam, [i for i, s in enumerate(shapes) if s.family == fam])
            for sec, fams in TREE for fam in fams
            if any(s.family == fam for s in shapes)]


@cache
def links() -> tuple[Link, ...]:
    """Every descent and kin edge between shapes, descent first: the stated
    ones in their order, then each compound shape's layers."""
    idx = geometry.shape_index
    out = [Link(DESCENT_KIND, idx(a), idx(b), how) for a, how, kids in DESCENT for b in kids]
    for i, s in enumerate(geometry.SHAPES):
        for name in dict.fromkeys(layer.shape for layer in s.layers):
            out.append(Link(DESCENT_KIND, idx(name), i, "layer"))
    for a, how, others in KIN:
        for b in others:
            lo, hi = sorted((idx(a), idx(b)))
            out.append(Link(KIN_KIND, lo, hi, how))
    return tuple(out)


@cache
def _ranks() -> tuple[int, ...]:
    parents = {ln.a for ln in links() if ln.kind == DESCENT_KIND}
    return tuple(3 if s.name in LANDMARKS else 2 if i in parents else 1
                 for i, s in enumerate(geometry.SHAPES))


def rank(i: int) -> int:
    """Shape `i`'s prominence: 3 a landmark, 2 a shape others descend from,
    1 the rest."""
    return _ranks()[i]


def graph() -> dict:
    """The whole catalog as one graph of plain values: ``sections``, each
    its ``name`` and ``families``, each its ``name`` and ``shapes`` (in
    index order: ``index``, ``name``, ``alias``, ``sym``, ``dims``,
    ``rank``); and ``links`` between shapes (``kind``, ``a``, ``b``,
    ``how``: `Link`)."""
    shapes = geometry.SHAPES
    sections: list[dict] = []
    for sec, fam, ids in menu():
        if not sections or sections[-1]["name"] != sec:
            sections.append({"name": sec, "families": []})
        sections[-1]["families"].append({"name": fam, "shapes": [
            {"index": i, "name": shapes[i].name, "alias": shapes[i].alias,
             "sym": shapes[i].sym, "dims": shapes[i].dims, "rank": rank(i)} for i in ids]})
    return {"sections": sections,
            "links": [{"kind": ln.kind, "a": ln.a, "b": ln.b, "how": ln.how} for ln in links()]}
