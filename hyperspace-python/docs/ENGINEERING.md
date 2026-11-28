# Hyperspace — the manual

How to run, configure, operate and change the Python app. Structure — the
parts, the frame, the control model and who may write a parameter — is
[`ARCHITECTURE.md`](ARCHITECTURE.md); the reasons behind the choices are
[`DECISIONS.md`](DECISIONS.md) and [`DECISION-REGISTER.md`](DECISION-REGISTER.md);
setting up a new Mac is [`SETUP.md`](SETUP.md); what a person still has to
check by hand is [`TESTING-GUIDE.md`](TESTING-GUIDE.md) and
[`plans/11-hand-checks.md`](plans/11-hand-checks.md).

Contents: 1 Geometry · 2 Rendering · 3 Running it · 4 The home folder ·
5 `config.toml` · 6 The control window · 7 Keys and the gamepad · 8 The
APC40 · 9 Learn, Unbind and routing · 10 Loadable patches, shows and the bank ·
11 Undo · 12 Hands · 13 Audio · 14 Outputs · 15 Hot reload and the
watchdog · 16 Testing · 17 Known limits.

---

## 1. Geometry

**Shapes** (`geometry.py`). The slider index is the identity saved files
and the golden traces use, so the list is append-only and the vertex
order of the first eighteen never changes. `tests/test_golden.py` reads
this table and checks every V and E against the code, so keep it in this
form under this heading.

| # | Shape | Cells | V | E |
|---|---|---|---|---|
| 1 | 5-cell | 5 | 5 | 10 |
| 2 | 3,3-duoprism | 6 | 9 | 18 |
| 3 | Cubic pyramid | 7 | 9 | 20 |
| 4 | Tesseract | 8 | 16 | 32 |
| 5 | Rectified 5-cell | 10 | 10 | 30 |
| 6 | 4,8-duoprism | 12 | 32 | 64 |
| 7 | 6,6-duoprism | 12 | 36 | 72 |
| 8 | 16-cell | 16 | 8 | 24 |
| 9 | 10,10-duoprism | 20 | 100 | 200 |
| 10 | Icosahedral prism | 22 | 24 | 72 |
| 11 | 24-cell | 24 | 24 | 96 |
| 12 | Truncated tesseract | 24 | 64 | 128 |
| 13 | 12,12-duoprism | 24 | 144 | 288 |
| 14 | Dodecahedral prism | 32 | 40 | 80 |
| 15 | 20,20-duoprism | 40 | 400 | 800 |
| 16 | 120-cell | 120 | 600 | 1200 |
| 17 | 600-cell | 600 | 120 | 720 |
| 18 | Clifford torus (32×16) | — | 512 | 1024 |
| 19 | Heart | — | 128 | 192 |
| 20 | Star | — | 20 | 30 |
| 21 | Rose | — | 186 | 285 |
| 22 | Torus | — | 512 | 1024 |
| 23 | Trefoil knot | — | 576 | 1152 |
| 24 | Starfruit | — | 522 | 1080 |
| 25 | Möbius strip | — | 320 | 576 |
| 26 | Klein bottle | — | 576 | 1152 |

Cells "—" (`Shape.cells == 0`) marks a surface, not a polytope. It does
not mean 3D: the Clifford torus (18) is a surface native to 4D. Shapes
19–26 are surfaces from trig equations, each built with its own face
cycles.

**4D or 3D** (`Shape.dims`, 4 or 3; any other value raises — plan 28,
which replaced plan 22's lifts and masks). A shape says honestly what it
is:

| `Shape.dims` | Means | Shapes |
|---|---|---|
| 4 | real w-extent: a 4-polytope or a 4D surface. Every plane turns it, the W planes through w | 1–18, Hopf fibration, Celestial tesseract |
| 3 | a 3D shape at w = 0, nothing invented for a w it does not have. XY, XZ and YZ turn it; XW, YW and ZW — and whatever drives them — do nothing to it | Heart … Klein bottle, and the rest of the catalog |

`geometry.view_angles(i, ang)` returns `ang` itself for a 4D shape and,
for a 3D one, the view's 3D angles with every W angle at 0; nothing
writes the result back, so `ViewState.ang`, the integrator and every
`rot.*` param are untouched. A 3D shape's depth cue (`pd`: the line
fade, width and draw order) reads its depth toward the 3D camera —
`geometry.view_depth`, z after the camera's yaw and pitch — since its w
is 0. The cue spreads over the shape's own depth, nearest to farthest,
but never over less than `render.DEPTH_FLOOR` (0.05, in the shapes'
unit). That floor is for a shape with no depth toward the eye: a plane
figure facing it (the Flow mark at rest, the Orbit stood face-on) is cued
over 0.05 back from its nearest point, so it draws at full weight instead
of its dimmest. It sits under every real solid's thinnest (the Rose at
rest, 0.16). At rest only the Flow mark is thinner; through each plane
from rest in 5° steps only the Flow mark and the Orbit; over 40 random
poses of every shape none is. Every other pose draws as it always did,
and no corpus loadable patch's shape ever reaches it, so no golden frame moves
(decision register row 542;
`tests/test_render.py::test_a_shape_flat_toward_the_eye_draws_at_full_weight`,
`::test_only_a_plane_figure_is_thinner_than_the_depth_floor_at_rest`,
`::test_the_depth_floor_leaves_a_deep_shape_as_it_was`). On the VIEW page the header says 3D or 4D, the Shape menu lists
the 4D shapes and then the 3D ones under their own headings (the index
stays the identity), and the W plane keys dim while they can do nothing.

So a loadable patch on a 3D shape moves only through its 3D planes: in the test
corpus, `plasma-heart` (XZ, YZ), `spiral-silk` (YZ) and `inverse-halo`
(XZ) keep turning; their bass → W routes no longer move them.

Plan 22 lifted seven of these shapes into w (each builder took a lift of
its own parameters) and folded the Heart's W planes onto 3D planes, so
the bass bands, which drive the W planes, would move them without
flattening them. Plan 28 took both out: a 3D shape is simply 3D. The
Rose (0.16 deep) and the Möbius band (0.55 wide) keep the proportions
plan 22 gave them.

**The volume measures.** `project3(V, ang)` is the rotated, divided 3D
cloud the camera views. `volume_ratio(P)` is its smallest singular value
over its largest, centred: 1 a ball, 0 a plane or a line.
`sweep_ratios(i, plane, steps=72, pose=None)` measures it round one full
turn of one plane, the others at `pose`, through `view_angles` as the
renderer draws. `edge_on_share` is the share of face area drawn at under
a tenth of its 4D area, and `sweep_edge_on` its sweep.

**`VOLUME_FLOOR = 0.15`.** Every 4D shape keeps at least this ratio
through a full turn of each W plane, from rest and from `GENERIC_POSE`
(`tests/test_shapes4d.py::test_every_4d_shape_clears_the_volume_floor`):
cubic pyramid 0.30, 4,8-duoprism 0.53, dodecahedral prism 0.64, 5-cell
0.65, tesseract 0.94, Clifford torus 0.97, 24-cell, 120-cell and
600-cell 1.00 (single-plane sweeps reach the same worst case as 2000
random poses of all six planes). A 3D shape is the same at every W angle
(`::test_a_3d_shape_is_the_same_through_every_w_plane`).

**The turntable** (`tools/turntable.py`) is the same sweep with
pictures:

```bash
uv run python tools/turntable.py --prefix after              # every 4D shape, numbers and sheets
uv run python tools/turntable.py --prefix check --shapes 0-17 --no-png
```

It writes `<prefix>-ratios.json` / `.csv` (per shape, plane and pass:
the minimum ratio and its angle, the maximum edge-on share and its
angle) and one sheet per shape — rows XW, YW, ZW, `--frames` tiles
(12) across a turn, drawn offscreen by the real renderer, each tile
labelled with its angle and ratio, red under the floor — into
`docs/plans/assets/22-flat-shapes/`. A run overwrites files of the same
prefix there. `--shapes` takes indices (`18-24`, `17,21`); `--steps`
the sweep's resolution (72 = 5°).

**Faces.** A face of more than four corners that is not planar is
framed by its least-squares plane, where the outline stays simple and
the ear clip tiles it exactly; every planar face keeps its basis
(`geometry._face_xy`).

**The Klein bottle** (26). `_klein_xyz(u, v)` is the classic "bottle"
immersion, u ∈ [0, π], v ∈ [0, 2π): the body swells up from the base,
the neck curls over and comes back down through the body's side, where
in 3D the surface must cross itself — and does. The seam u = π meets
u = 0 with v flipped to π − v and welds by `kkey` like the Möbius
strip's: 37 × 16 samples, 36 × 16 vertices, 576 quads, every edge on two
faces, V − E + F = 0. It is centred on its bounding box
(`tests/test_shapes3d.py::test_the_klein_bottle_seam_welds_into_a_closed_grid`,
`::test_the_klein_bottle_crosses_itself_in_3d`).

**The catalog** (plan 28, an art-direction spike — see
[`plans/28-catalog-and-scenes.md`](plans/28-catalog-and-scenes.md)). After
the Klein bottle: closed 3D solids, mathematical toys, scenes, and every
4-polytope plan 22's shortlist drew or gave a recipe for
([`plans/22-polytope-shortlist.md`](plans/22-polytope-shortlist.md)) —
the 5-cell family through one `perm5` helper, the tesseract and 24-cell
families through `expand`, the snub 24-cell and grand antiprism, the
rectified 600-cell (the 600-cell's edge midpoints; its faces, the
slowest to build, take under a second), the disphenoidal 288-cell
(`edges_by_classes`: two edge lengths) and the dual runcinated 5-cell
(its cells' polar points), four star polychora on the 600-cell's and
120-cell's corners (`_star`: one distance class; the two with {5/2}
pentagram faces drawn as lines only, since a pentagram needs its edges'
crossings as points and `_star` adds none), and more duoprisms and prisms.
A solid's faces come from the polytope extraction; a star (a Kepler star
drawn as what shows: its spikes, the core buried; the snub
icosidodecadodecahedron with its faces whole) or a compound brings its own. A curve (the toys
with F 0) draws no points: its samples are not corners.

**The warm-up.** `geometry.warm_all`, started in `app.main` after the
startup loadable patch, builds every shape's `geom`, `faces`, `face_triangles`
and `face_uvs` on a daemon thread, the startup shape first, so the first
switch to a big shape does not stutter. Each shape has its own lock: a
frame that reaches a shape the warmer is on waits for it, one that wants
another builds it itself.

**Families and the Shape menu.** Every shape has a `Shape.family`, and
`geometry.MENU` orders them into the menu's sections: **4D** (regular
polytopes; the 5-cell, tesseract, 24-cell and 600-cell families;
Catalan duals; star polychora; prisms and pyramids; surfaces and
fibrations), **3D** (surfaces, Platonic, Archimedean and
Catalan solids, star polyhedra, compounds, mathematical toys, vector
marks) and **Scenes**. `geometry.menu()` lists them; within a family, index order.
The index stays the identity, so the menu's order never reaches a loadable patch
(`tests/test_catalog.py::test_the_menu_holds_every_shape_once_by_kind`).

| # | Shape | Family | F | V | E |
|---|---|---|---|---|---|
| 27 | Tetrahedron | Platonic solids | 4 | 4 | 6 |
| 28 | Cube | Platonic solids | 6 | 8 | 12 |
| 29 | Octahedron | Platonic solids | 8 | 6 | 12 |
| 30 | Dodecahedron | Platonic solids | 12 | 20 | 30 |
| 31 | Icosahedron | Platonic solids | 20 | 12 | 30 |
| 32 | Cuboctahedron | Archimedean solids | 14 | 12 | 24 |
| 33 | Truncated octahedron | Archimedean solids | 14 | 24 | 36 |
| 34 | Rhombicuboctahedron | Archimedean solids | 26 | 24 | 48 |
| 35 | Snub cube | Archimedean solids | 38 | 24 | 60 |
| 36 | Icosidodecahedron | Archimedean solids | 32 | 30 | 60 |
| 37 | Truncated icosahedron | Archimedean solids | 32 | 60 | 90 |
| 38 | Rhombic dodecahedron | Catalan solids | 12 | 14 | 24 |
| 39 | Rhombic triacontahedron | Catalan solids | 30 | 32 | 60 |
| 40 | Small stellated dodecahedron | Star polyhedra | 60 | 32 | 90 |
| 41 | Great stellated dodecahedron | Star polyhedra | 60 | 32 | 90 |
| 42 | Moravian star | Star polyhedra | 96 | 50 | 144 |
| 43 | Starburst | Star polyhedra | 60 | 32 | 90 |
| 44 | Stella octangula | Compounds | 8 | 8 | 12 |
| 45 | Five tetrahedra | Compounds | 20 | 20 | 30 |
| 46 | Five cubes | Compounds | 30 | 20 | 60 |
| 47 | Cube + octahedron | Compounds | 14 | 14 | 24 |
| 48 | Dodecahedron + icosahedron | Compounds | 32 | 32 | 60 |
| 49 | Hopf fibration | Surfaces and fibrations | 0 | 864 | 864 |
| 50 | Armillary sphere | Mathematical toys | 0 | 374 | 384 |
| 51 | Geodesic sphere | Mathematical toys | 180 | 92 | 270 |
| 52 | Sierpinski tetrahedron | Fractals | 256 | 130 | 384 |
| 53 | Lissajous knot | Mathematical toys | 0 | 240 | 240 |
| 54 | Loxodrome | Mathematical toys | 0 | 240 | 240 |
| 55 | Orbit | Mathematical toys | 0 | 64 | 64 |
| 56 | Celestial tesseract | Scenes | 84 | 912 | 986 |
| 57 | Celestial cube | Scenes | 66 | 414 | 486 |
| 58 | Mysterium Cosmographicum | Scenes | 50 | 744 | 794 |
| 59 | Snub 24-cell | 24-cell family | 480 | 96 | 432 |
| 60 | Rectified 24-cell | 24-cell family | 240 | 96 | 288 |
| 61 | Bitruncated 5-cell | 5-cell family | 40 | 30 | 60 |
| 62 | Omnitruncated 5-cell | 5-cell family | 150 | 120 | 240 |
| 63 | Grand antiprism | 600-cell family | 720 | 100 | 500 |
| 64 | Disphenoidal 288-cell | Catalan duals | 576 | 48 | 336 |
| 65 | Truncated 5-cell | 5-cell family | 30 | 20 | 40 |
| 66 | Cantellated 5-cell | 5-cell family | 80 | 30 | 90 |
| 67 | Runcinated 5-cell | 5-cell family | 70 | 20 | 60 |
| 68 | Cantitruncated 5-cell | 5-cell family | 80 | 60 | 120 |
| 69 | Runcitruncated 5-cell | 5-cell family | 120 | 60 | 150 |
| 70 | Rectified tesseract | Tesseract family | 88 | 32 | 96 |
| 71 | Truncated 16-cell | Tesseract family | 96 | 48 | 120 |
| 72 | Cantellated tesseract | Tesseract family | 248 | 96 | 288 |
| 73 | Runcinated tesseract | Tesseract family | 208 | 64 | 192 |
| 74 | Bitruncated tesseract | Tesseract family | 120 | 96 | 192 |
| 75 | Cantitruncated tesseract | Tesseract family | 248 | 192 | 384 |
| 76 | Runcitruncated tesseract | Tesseract family | 368 | 192 | 480 |
| 77 | Runcitruncated 16-cell | Tesseract family | 368 | 192 | 480 |
| 78 | Omnitruncated tesseract | Tesseract family | 464 | 384 | 768 |
| 79 | Truncated 24-cell | 24-cell family | 240 | 192 | 384 |
| 80 | Cantellated 24-cell | 24-cell family | 720 | 288 | 864 |
| 81 | Runcinated 24-cell | 24-cell family | 672 | 144 | 576 |
| 82 | Bitruncated 24-cell | 24-cell family | 336 | 288 | 576 |
| 83 | Cantitruncated 24-cell | 24-cell family | 720 | 576 | 1152 |
| 84 | Rectified 600-cell | 600-cell family | 3600 | 720 | 3600 |
| 85 | Dual runcinated 5-cell | Catalan duals | 60 | 30 | 70 |
| 86 | Grand 600-cell | Star polychora | 1200 | 120 | 720 |
| 87 | Great 120-cell | Star polychora | 720 | 120 | 720 |
| 88 | Small stellated 120-cell | Star polychora | 0 | 120 | 1200 |
| 89 | Great grand stellated 120-cell | Star polychora | 0 | 600 | 1200 |
| 90 | 3,4-duoprism | Prisms and pyramids | 19 | 12 | 24 |
| 91 | 5,5-duoprism | Prisms and pyramids | 35 | 25 | 50 |
| 92 | 3,8-duoprism | Prisms and pyramids | 35 | 24 | 48 |
| 93 | 5,10-duoprism | Prisms and pyramids | 65 | 50 | 100 |
| 94 | 8,8-duoprism | Prisms and pyramids | 80 | 64 | 128 |
| 95 | Pentagonal antiprism prism | Prisms and pyramids | 44 | 20 | 50 |
| 96 | Heptagonal antiprism prism | Prisms and pyramids | 60 | 28 | 70 |
| 97 | Octagonal antiprism prism | Prisms and pyramids | 68 | 32 | 80 |
| 98 | Icosidodecahedral prism | Prisms and pyramids | 124 | 60 | 150 |
| 99 | Truncated icosahedral prism | Prisms and pyramids | 154 | 120 | 240 |
| 100 | Flow mark | Vector marks | 5 | 130 | 130 |
| 101 | Flow capsules | Vector marks | 1040 | 970 | 2000 |
| 102 | Octahedron flake | Fractals | 0 | 85 | 264 |
| 103 | Menger sponge | Fractals | 0 | 896 | 1992 |
| 104 | Cantor dust | Fractals | 0 | 512 | 660 |
| 105 | Vicsek cross | Fractals | 0 | 232 | 456 |
| 106 | Icosahedron flake | Fractals | 0 | 104 | 300 |
| 107 | Sierpinski 5-cell | 4D fractals | 0 | 65 | 190 |
| 108 | 4D Cantor dust | 4D fractals | 0 | 256 | 480 |
| 109 | 4D Vicsek cross | 4D fractals | 0 | 736 | 1824 |
| 110 | Snub icosidodecadodecahedron | Star polyhedra | 104 | 60 | 180 |

**Fractals** (3D, appended after the vector marks; `fractal.py`). Shapes made of copies of
themselves — the Sierpinski tetrahedron (row 52), the octahedron and
icosahedron flakes (a copy at each corner), and three cuts of a cube into
27: the Menger sponge (the 20 on its corners and edges), Cantor dust (the
8 corners) and the Vicsek cross (the middle and the 6 face centres). The
row above is each one's first levels, what a thumbnail and `geom` hold;
on screen it is drawn for the frame, to the detail the zoom shows, and
`camera.zoom` never runs out on it (`fractal.step`). Its faces are every cell's, the
split ones too, so a face pattern or a picture wired into `shape.faces`
is drawn at every size, one inside another.

**4D fractals.** The **Sierpinski 5-cell**: a 5-cell at each corner of a
5-cell, the pyramid's elder (dimension ln 5 / ln 2 ≈ 2.32). Its zoom is a
scale in 4D, before the 4D divide — the shadow of a 4D fractal is not
self-similar, the fractal is — so the view dives toward the 4D origin and
re-roots there in all four coordinates (`Dive.w` beside `Dive.z`); what
comes near the 4D eye along w, or goes far from it, fades (`fractal.W_*`).
Two cuts of a tesseract into 81 follow it: **4D Cantor dust** (its 16
corners, dimension ≈ 2.52) and the **4D Vicsek cross** (its middle and its
8 cells' middles, dimension 2). A split of a tesseract adds hundreds of
edges, so they are drawn coarser than the rest (`Fractal.split`).

**Drawing a fractal** (plan 64). The renderer draws every shape through one
interface (`shapeframe.frame`); a fractal's provider walks the cells the eye
can see (`fractal.walk`: the cull, with the world's offset, and the split, on
the CPU), then draws them one of two ways, `view.frac_additive`:

- **sorted** (the default) makes the frame's geometry on the CPU
  (`fractal.geometry_of`) and the scene pass painter-sorts it as any
  shape's;
- **additive** uploads one row a cell (`fractal.instances`: its centre in
  the view, its radius, its alpha) and draws each mesh, uploaded once, per
  cell on the GPU (`fractal_gl.py`), unsorted, colour adding up.

The two place every point alike to float32's precision
(`tests/test_fractal_gpu.py`).

**Grabbing a fractal** (plan 64, part 2). While the whole shape fits the
rig's box the grip holds it as an object, as any shape. Once it doesn't, or
the view has gone into a cell, the fist holds the space: what the grip moves
is folded into the view, turning about the middle of the screen and
travelling through the fractal's own space (`fractal.fold_flight`). There is
no box and no shaped inertia then. The crossing redraws nothing, and the
view re-roots only inside. A loadable patch saved inside keeps the dive
(`"dive"`, row 889).

**Vector marks** (3D, after the prisms). A subject read from a vector
source instead of a formula: the Wispr Flow mark, five pill-shaped bars
taken from wisprflow.ai's SVG (`geometry.FLOW_BARS`, each bar's centre
and ends on the 28-unit artboard; `FLOW_R` their end radius). **Flow
mark** is the mark as drawn, five stadium outlines in the z = 0 plane,
one face each. **Flow capsules** lifts each bar into a capsule round its
own axis. Neither draws points. They need nothing of their own from the
renderer: the depth cue's floor keeps the flat mark at full weight
face-on (§1, the depth cue)
(`tests/test_catalog.py::test_the_flow_mark_is_five_stadia_as_the_svg_draws_them`,
`::test_the_flow_capsules_are_the_marks_bars_lifted`).
A browser prototype of their looks (flat ↔ capsules, materials,
textures, bars moving to audio) is in
[`prototypes/subjects/`](../../prototypes/subjects/).

**The snub icosidodecadodecahedron** (110, Star polyhedra, appended after
the fractals). The uniform star polyhedron U46, | 5/3 3 5: 60 corners,
180 edges and 104 faces — 80 triangles, 12 pentagons and 12 pentagrams,
four triangles, a pentagon and a pentagram at every corner. Its corners
are one corner's 60 turns by the icosahedral group (dodeca3's), and at
edge 2 that corner is (√(2 − ρ), √(ρ + φρ²), √(ρ − ρ²/φ)), ρ the plastic
number (`geometry.PLASTIC`, the real root of ρ³ = ρ + 1), so its
circumradius is ½√(ρ⁴ + 2) edges. Its edges are the pairs at that
length, not the shortest distance. Its faces are drawn whole and cross
each other, as a star's do; a pentagram is filled, its outline its five
tips and the five points where its edges cross (`_star_crossings`).
Those crossings are V's rows after its corners (`geom()["corners"]`):
faces use them, no edge does, and the renderer dots only the corners,
in a scene too (`_scene_style`). VIEW's header and the table above count
the corners as V
(`tests/test_catalog.py::test_the_snub_icosidodecadodecahedron_is_uniform`,
`::test_the_snub_icosidodecadodecahedron_is_sized_by_the_plastic_number`,
`::test_a_pentagram_face_is_filled_once`,
`tests/test_render.py::test_only_a_shapes_corners_are_dotted`).

**Scenes** (`Shape.layers`, `geometry.Layer`). A scene is several shapes
in one frame sharing a centre — a glome round a tesseract round a star.
Each layer names a shape and has its own scale, line / face / point
weights, line width, tint and **spin** (a multiple of the view's angles:
−1 counter-turns, 0 holds still). A layer keeps its shape's `dims`, so
a 3D star turns in 3D inside a tesseract turning in 4D; a scene is 4D
when any layer is.
`geometry.shape_view` is what the renderer projects through: one shape is
`project_h` at `view_angles` (the old path, to the bit); a scene projects
each layer at its own angles. The scene's geometry is its layers' rows in
order (`geom()["layers"]`, `["style"]`); its faces are the layers' own.
Each edge's line density is its own layer's, so a 864-edge glome thins
out without thinning the star inside it.

**The 3D switch** (`view.three_d`, VIEW page "3D"). Holds a 4D shape's
4D pose and turns it as a rigid 3D body. The renderer draws a 4D shape
as R(ang)·body — `ViewState.body` a 4×4 turn applied first, None for
none — and, while the switch holds it (`ViewState.held`), as T(ang)·body,
T the 3D planes alone (`view_angles(i, ang, flat=True)`). On the frame
the switch changes, `ViewState.integrate` folds the pose into the body so
it is the same either side: going on, body ← T(ang)ᵀ·R(ang)·body; going
off, body ← R(ang)ᵀ·T(ang)·body. While it holds, every corner keeps its
w, so the 4D divide scales it by a fixed factor and the 3D turn is
rigid; the W planes stop, and a route on a W angle moves nothing. Off,
the shape goes on in 4D from where it is. Nothing jumps either way
(`tests/test_shapes4d.py::test_the_3d_switch_never_jumps_on_or_off`,
`::test_while_it_holds_a_4d_shape_turns_rigidly_in_3d`). Holding the W
angles alone would not do: the engine turns the 3D planes before the W
planes, so a 3D turn under held W angles still moves w. `camera.reset`
and `rot.reset_w` take the body back out. A 3D shape is the same with
the switch on or off.

**A new shape** goes at the end of `SHAPES` (the index is its identity),
says whether it is 4D or 3D (`dims`), and gets a row in the V/E table
above. A 3D shape is built at w = 0; a 4D one must clear `VOLUME_FLOOR`
through each W plane. Record its digest with `uv run python
tests/test_shapes4d.py --record`, and say so in the commit; a polytope's
digest must never move.

## 2. Rendering

**The transform** (plan 26, one camera): the CPU rotates the shape in
4D across six planes (`rot.*`), projects 4D→3D and applies the
`camera.yaw` / `camera.pitch` turntable — the shape's world pose
(`geometry.world_points`); the vertex shaders take it to the screen
through one shared 4×4: the shape's world transform `u_model`
(`geometry.model_matrix`: `camera.zoom` a scale about the world origin,
then `camera.pan`) and the eye `u_vp` (`geometry.eye_matrix`). Edges are
quads expanded in the vertex shader from their two 3D ends, whose width
and alpha follow w-depth (the near half glows), with brightness
compensated for edge count so the 120-cell does not clip to a blob;
points are red quads, each a whole number of pixels across. Both carry a
real depth. `geometry.project` / `project_h`, the old CPU path to 2D,
stay the parity oracle.

**World objects** (plan 59, `world.py`): the shape and the two hands are
world objects, each with a **home** pose — the shape's is `camera.zoom` and
`camera.pan`, a hand's its tracked palm, through the ghost hands'
calibration — and an **offset** the world adds, drawn as home ∘ offset. The
shape's offset composes into `u_model` (`model_matrix(zoom, pan, offset)`)
on the one-copy path and a flat field with Fit off; while it is the identity
the matrix is built exactly as before. Bodies (velocity, drag), joints,
puppets and clipping are separate registries keyed by an object's id; the
world steps once a frame after the integrator (puppets, then fixed physics
steps of 1/960 s). **Reset world** (`world.reset`, the camera section) puts
every one home. Runtime state only — never saved, never undone.

**The hand rig** (plan 60, `grip.py`; the HANDS page's **grip** section) moves
the shape's offset. It is a look's own: `grip.*` is saved in each loadable
patch, off in one that names none, and the deck on air is the one that acts.
Close the holding hand's clutch (its grab, or any lane address in **Clutch**)
and the shape hangs from the hand: at **Coupling** 1 welded, lower on a spring
from about 30 Hz down to 0.3 Hz with its damping falling too
(`world.spring_of`); open it and the shape flies on with the hand's velocity,
slowing at **Drag**, held whole inside what the eye sees (`World.box`).
**Shaped inertia**: while the other hand's clutch is closed, the line between
the palms makes the shape heavier (Shape > 0) or lighter about that line,
ratio 0.25–4, and as it opens that inertia is locked into the shape, which
then precesses and nutates as a real rigid body (its angular momentum is what
the physics carries). **Skater**: a change of inertia keeps the momentum, so
hands apart slow a spin. A new look (a load, a deck switch) starts with the
shape springing home. Routes can read `grip:held`, `grip:flying`,
`grip:speed` and `grip:spin`. A turned 3D shape sorts and shades by its turned
depth (`geometry.turned_depth`). Fit and the 3D lattices take no offset, so
the grip moves nothing there.

**The eye** is a fixed perspective camera on the world's +z axis looking
at the origin: `eye.fov` (47.6°, `geometry.EYE_FOV`, across the
picture's shorter side; 10–120°) and `eye.distance` (3.78 shape radii,
`EYE_DISTANCE`; 1.5–40, log), on the CAMERA page in its one
section. Since plan 43 C2 they are the **loadable patch's** — with `camera.*` the
one orbit camera (group `eye`, a patch group: a load lands the
framing) — and modulatable: a lane breathes the framing (register rows
555, 574). The defaults are the meta controller's **reference eye** too: the hands'
calibration is fitted to them, never to the loadable patch's eye. The defaults are
`project_h`'s old 3D divide: at zoom 1 and pan 0 every vertex lands
within 2.3e-13 px of `project_h` in float64 and 1.1e-4 px in float32,
against a bar of half a pixel
(`tests/test_camera.py::test_the_default_eye_lands_every_vertex_within_half_a_pixel_of_project_h`).
Clip planes 0.05 / 1000 (`EYE_NEAR` / `EYE_FAR`): depth only. An edge end
behind the eye is slid along the edge to just in front of it (`EYE_W`);
a point behind it is dropped — reachable only past zoom ≈ 3.8, where the
eye is inside the shape.

**Zoom and pan are the shape's, in the world.** `camera.zoom` scales the
shape about the world origin (the whole-frame 2D zoom is gone): a scaled
shape has its own perspective, and copies (`view.instances`) are copies
in the world, a cell `render.CELL` = 2.4 radii apart before the zoom.
`camera.pan.x/y` are in world units — shape radii, ±12
(`params.PAN_RANGE`), y positive down the screen as it always was. A
loadable patch, camera module or `camera/default.json` without `"units":
{"camera.pan": "world"}` stored logical px: `params.pan_world` divides
them by `geometry.PAN_REF_PX` = 324 (the default eye's px per unit at
1080p, the render cap and the party projector) at load, so an old
loadable patch sits where it did on the 1080p projector (nearer the centre on a
smaller window); every save writes the marker, and the schema stays
`hyperspace.preset/2`. The mouse pans by cursor px / px-per-unit and the
wheel zooms about the point under the cursor (`app._px_per_unit`). The
ghost hands and a point cloud never follow `camera.*`: only the shape
moves.

**Strokes in world space or screen space** (`view.screen_strokes`,
"Screen strokes" on the VIEW page, a performance switch, off by
default; the owner's toggle of 2026-10-14). Off — world space — the
edges' width and the dots' radius are × `camera.zoom`, the pre-plan-26
feel: strokes grow and shrink with the shape, a sub-pixel width folding
into alpha. On — screen space — they keep their pixel weight whatever
the zoom. At zoom 1 both draw the same frame byte for byte. One line in
`draw_scene` (`sz`); the hands' strokes never change with it.

**Depth.** The scene's target (`render.SceneTarget`) has a depth
attachment. The see-through shape is painter-sorted as always and never
depth-tested against itself; it is depth-tested against the solid
geometry already drawn (hands, a point cloud), and its visible surface —
fragments with alpha over `render.DEPTH_ALPHA` = 0.25 — is written to
depth after its colour (`Renderer._depth_pass`), so a hand can pass
between its edges.

**Faces** are the true 2-faces, translucent and painter-sorted, with
face-local UVs. `shaders/patterns.glsl` paints them: `vec4 pattern(int
mode, vec2 uv, float fid)` (`.rgb` the colour, `.a` the intensity; `uv`
face-local, (0.5, 0.5) the centre, circumradius 0.5; `fid` the face's
index). Seventeen patterns (`view.pattern`, `params.PATTERNS` =
`patterns.NAMES`): FLAT, RINGS, PLAID, MOIRE, BLOOM, CAUSTIC, HEX,
SPIRAL, CELLS, PLASMA, WEAVE, EMBER, METER, PULSE, MARBLE, TRUCHET,
KALEIDO. Shared colour helpers (`hsv`, `pal`, `hue_rotate`, `luma`, `TAU`,
`PI`) are `shaders/_common.glsl`, prepended. Both files hot-reload on
save; a broken edit keeps the last good program and shows the GLSL error
on the FACES page. The **bitmap** layer textures faces from a file; a bad
file leaves the plain faces. **Cut-through** matters only in overlay
mode.

**The eight pattern inputs** are `pattern.mod.0`–`.7`, the shader's
`u_mod[8]`: range 0–2.6, **1.0 the pattern as designed**. Each means one
kind of change on every pattern, so a route that feels right on one
reads the same on the next:

| k | Input | Registry label | 0 | 1 | 2.6 | Shader | Factory source |
|---|---|---|---|---|---|---|---|
| 0 | SCALE | Pattern scale | small and many (0.59×) | as designed | big and few (2.3×) | `k_size()` | SUB |
| 1 | GLOW | Pattern glow | dim (0.3× light) | as designed | white-hot (2.4×) | `finish()` | BASS |
| 2 | WARP | Pattern warp | straight | as designed | heavily warped | `warp(p, own)` | MIDB |
| 3 | SPEED | Pattern speed | frozen | as designed | 2.6× as fast | `u_ptime` (the renderer's) | MID |
| 4 | COLOUR | Pattern colour | grey | as designed | more hues, stronger | `finish()`, `spread_hue()` | UPR |
| 5 | SHARP | Pattern sharp | soft and broad | as designed | thin and crisp | `sharpen()`, `k_edge()` | AIR |
| 6 | HUE | Pattern hue | half a turn back | as designed | four fifths of a turn on | `finish()` | — (an LFO) |
| 7 | SPREAD | Pattern spread | every face in unison | as designed | each face its own phase and colour | `face_rad`, `face_turn`, `face_gold`, `face_k1` | — (a macro or knob) |

The order is for the factory routes, lane *i* → input *i*: the sub
swells, the kick flashes, the low mids bend, the mids set the pace, the
upper mids flare the colour, the air sharpens. A straight design stays
straight from WARP 0 to 1 and bends above 1; a design whose faces play
in unison stays in step from SPREAD 0 to 1 and parts above. GLOW keeps
30% of the light at 0. BLOOM has seven petals, SPIRAL five arms and
KALEIDO six wedges, whatever the inputs. FLAT reads none.

- **`hyperspace/patterns.py`** is where the convention lives, as data,
  importing nothing: `INPUTS` (`name`, `meaning`, `why`), the index
  constants `SCALE` … `SPREAD`, `MODES` (`name`, `about`, and `does`: what
  each input does in that mode in a few words, `""` where it reads none),
  `NAMES`, `effect(mode, k)`, `ignores(mode)`, `label(k)` and `tip(k)`.
  `params` takes the mode names and each input's label and tip from it;
  the FACES page takes the per-mode phrases (29 characters at most, so
  each fits a row).
- **In the shader** a mode reads its inputs only through the accessors
  `m_scale()` … `m_spread()` and the helpers on them; GLOW, HUE and
  COLOUR's grey end are one `finish()` over every mode, each term the
  identity at 1.0. Mode bodies are in `design()` or a function of their
  own (`meter`, `pulse`, …); `pattern()` is `finish(design(...))`.
- **`u_ptime`** is the patterns' clock: the renderer integrates wall
  seconds × SPEED (`Renderer._pattern_clock`), once per frame, so a
  moving SPEED changes the rate and never jumps the phase. `u_time`
  (seconds since launch) is still uploaded; no mode reads it.
- **`u_levels[8]`, `u_nlevels`** are the analyzer's lanes, out / CEIL
  (0–1, low band first), and how many there are (0 with no audio): the
  app sets `Renderer.bands` each frame (`app._bands`). Read them through
  `band(i)`, an if-chain, never `u_levels[i]` (a constant index on every
  compiler). Only METER and PULSE do; every other mode is moved by the
  music only through its routed inputs.
- **A new mode** is a case in `design()` (or a function of its own) that
  reads the inputs only through the accessors and helpers, **plus** a
  `Mode` entry at the end of `patterns.MODES` — appended, never inserted,
  since a loadable patch holds the mode as an index — with its one line and
  eight phrases. The tests hold the shader's cases, accessors and header
  to the table.
- **Checking the shader.** `uv run python tools/check_glsl.py` compiles
  the face, seed and tile shaders exactly as `render.py` assembles them
  with the Khronos reference compiler, `glslangValidator` (on the PATH;
  `glslang-tools` on Debian), which holds `#version 330` to the letter.
  It is an extra net: Mesa (the tests' driver) and glslang are both more
  lenient than Apple's GL in places, so only a launch on the Mac proves
  a mode compiles there.
- **The factory depth.** The factory lane → pattern routes push at
  `routing.PATTERN_DEPTH` = 0.35 on a base of 1, so an input rises by
  0.35 × the band's out: about 1.1 for a quiet band, 1.35 at nominal,
  about 1.86 on a kick; at depth 1 a loud band pinned its input at 2.6.
- **Pictures.** `tools/pattern_sheet.py` draws a sheet per mode
  (`mode-NN-*`), a sheet per input across every mode (`input-K-*`) and the
  old modes (`before-NN-*`) into `docs/plans/assets/22-face-patterns/`;
  `tools/pattern_cost.py` times every mode offscreen against FLAT
  (`b3-cost.txt`; software GL: ratios only — MARBLE is the dearest,
  4.19× FLAT on the 600-cell); `tools/faces_page_shots.py` shoots the
  FACES page from a hidden real window. `Renderer.pattern_tile(s, size,
  t_now, fid)` renders one face's pattern alone, for tools and tests.

**Instances** (`view.instances`, 0–4096 on a count taper: every count
to 64 one detent apart, then 40 detents a doubling): copies laid out by
`view.inst_layout` and moved by `view.inst_motion` (STILL, ORBIT, WAVE,
RIPPLE) with `inst_amp` and `inst_rate`. At 0 nothing is drawn but the
ground, the echoes, the effects and the hands carry on. The motion's
phase is `view.inst_phase`, `inst_rate` integrated by the host in
`ViewState.integrate` (wrapped at 20π, a whole period of every use: ph,
0.7·ph, 0.9·ph), not t × rate in the draw — so a step on the rate changes
how fast the field moves and never where it is (register row 578, K3);
the media path (`view.media_mode`, orbit / figure-8 / sway) reads
`view.media_phase`, `media_rate` integrated the same way (wrapped at 2π).
Neither is a param or saved; like the turn's angles, the draw only reads
them (`field.field`, `Renderer._legacy_field`, `_face_uniforms`).

- *Flat layouts*, in the screen's plane: **GRID** (rows of ⌈√n⌉),
  **HEX** (a honeycomb spiral from the centre; a copy never moves as the
  count grows), **RING** (one circle, neighbours one cell apart).
- *3D lattices*, nearest neighbours one cell apart: **CUBIC**, **BCC**
  (body-centred), **FCC** (face-centred), **HCP** (hexagonal
  close-packed), **HEX PRISM** (stacked honeycombs) and **DIAMOND**.
  The camera's yaw and pitch turn the lattice as they turn each copy;
  `view.inst_persp` (Field depth, 0–1) is the field's own perspective —
  0 every copy one size, 1 the nearest drawn 2.5× the middle's. Far
  copies draw first and fade to a quarter. Fit off, a lattice grows as a
  ball from the centre; motion runs in 3D.
- `view.inst_spacing` (0.5–4 cells, log): the room between neighbours.
- **Fit** (`view.inst_fit`): every copy whole on the screen, none cut by
  its edge. A grid or honeycomb takes the rows and columns that give a
  copy the most room at the screen's aspect (a full rectangle when one is
  nearly as roomy — 12 is 4 × 3 at 16:9; a part row is centred) and
  partitions the screen into even cells, a copy in each. Zoom past 1
  snaps to whole cells — the screen shows k columns by j rows, its edges
  on cell boundaries — and pan moves the window a whole cell at a time;
  zoom below 1 shows the whole field. A ring or a lattice is framed whole
  and centred (a lattice as a brick of the screen's shape); zoom past 1
  magnifies it. One copy with Fit on fills the screen.

The copies are GPU instances (`field.py` places them, `render.py` draws
them): the shape is projected once a frame and each copy is one vec4 —
its centre, scale and alpha — so 4096 copies of the 120-cell upload what
one does (~0.4 MB a frame; 100 copies were 28 MB before) and copies wholly
off screen are not drawn. Edge widths and point sizes scale per copy and
fold into alpha below a pixel.

**The frame is a render graph** (`graph.py`, plan 26). `Renderer.draw_outputs`
settles the frame's size under the render cap, ticks the effect folder,
then builds or reuses the graph for this frame's outputs and evaluates
it; each render output gets its picture (§14). The node kinds:

| Kind | Classes (node names) | Takes | Makes |
|---|---|---|---|
| **Geometry** | `Shape` (`shape`), `Hands` (`ghost`, `ghost.2` …), `PointCloud` (`cloud`, `cloud.2` …) | its params | draw calls in the shared camera; no framebuffer of its own |
| **Scene** | `Scene` (`scene`) | any number of geometries (`geometry`, `geometry.2` … ports) | one colour + depth target: the solid geometries first (the hands, a cloud: depth written), then the see-through shape, painter-sorted and depth-tested against them |
| **Layer** | `HandsLayer` (`hands`, `hands.2`), `Readout` (`readout`), `Cover` (`cover`) | one geometry (the cover: the scene) | its own target: the hands alone with their own colour and depth; the guide and tethers' labels; the faces' coverage mask (`mask`) |
| **Composite** | `Composite` (`composite(scene+hands)`, `composite(hands)`, `composite(history)`) | `under`, `over` (and the scene's `depth`) | `over` laid on `under`: over, add or depth-aware |
| **Effect** | `Effect` (`acid`, `acid.2`, `palette` … in the scene's pipeline; `acid(scene+hands)`, `acid(hands)` in the others) | an image | one effect instance's pass (`fx.FxChain.run_one`) over its input; off this frame, its input read through (plan 30) |
| **Pipeline end** | `Fx` (`fx`, `fx(scene+hands)`, `fx(hands)`) | an image (the last effect of its run) | where the pipeline's picture lands: straight into its one output, or once into a frame texture; the stand-down, the error path |
| **History** | `History` (`history`), `Capture` (`capture`) | an image (+ the cover) | the echoes and the dream laid over its input; the capture into the ring, once a frame after every pipeline |
| **Output** | `Output` (`output.1` …) | `image`, `hands`, `readout`, `depth` | `Renderer._compose`: fit, flips, the hands over, the readout, the dim — or the five-step `outputs.Handoff` for a later output |

Ports are typed (`image`, `mask`, `geometry`, and `value`, declared and
used by no node: below); the graph refuses a wrong
type, an unknown port, a dependency outside the graph and a duplicate
name when it is built. A Scene or Layer *makes* a texture
(`image(frame)`, and `depth`); History, Composite and an Effect *paint*
(`paint(frame, dst)`) into the framebuffer their consumer hands them, so
the look-back composites straight into the first effect's half-float
input and the last effect writes straight into the window — no texture
quantises the picture between them. A pipeline's end (`Fx`) decides where the picture
lands: straight into its one output when that output is at the frame's
size, unflipped and on this context; otherwise once into a frame texture
every output of it shows. Node methods are `run`, `paint`, `draw`,
`image`, `depth`, never `apply`, `modulate`, `snapshot` or `set_value`,
and `graph.py` imports `moderngl`, `numpy`, `geometry` and `outputs` only
(`tests/test_graph.py::test_graph_imports_only_the_render_stack_and_names_no_write`).

**Evaluation.** `Graph.order` is dependency order — a depth-first walk,
dependencies first, ties in insertion order — computed when the graph is
built, never per frame; `Graph.evaluate` runs every node once.
`Renderer._graph_for` keeps the last graph and builds a new one
(`graph.default_graph`) only when its key changes: each output's scene /
hands / through switches (`graph_key`), the renderer's `Wiring` (below;
its placements included), the roles of the listed `cloud` devices and
the effect files present (`frozenset(fx.state.specs)`: an instance or a
file changed; an order change no longer exists, plan 33). What is per
frame: whether an effect of a run is on (`frame.fx_on`: a placed effect
does not count), which inputs each switch picks (`Frame.selects`), whether
each effect runs, and whether a hand drew decide which pipeline end each
output takes (`Output.settle`); a pipeline no output takes is skipped and
its nodes read 0 ms. Evaluating the frame this way moved no pixel of A0's
427 goldens. (Since plan 28 the *modulation* is a graph evaluated in
dependency order too, in `Router.modulate`: ARCHITECTURE §2.) For one default
output the order is `shape → ghost → scene → cover → hands → history →
plasma → acid → kaleido → … → hueturn → palette → fx → capture →
output.1`: one effect node per instance in the run the loadable patch wires from
`frame` to `fx.image` (plan 33; in wire order, on or off), and none for an
effect the graph does not wire.

**The default graph** is today's frame, wired from each output's
switches: **scene** on, its `image` is the SCENE chain (`history → the
effects' run → fx`);
**hands** on, the hands' layer is laid over at the output, and its
readout on top; **through** with scene and hands, the layer is
composited onto the history before the effects (`composite(scene+hands)
→ fx(scene+hands)`), or with the scene off, alone through them
(`composite(hands) → fx(hands)`). With no effect on, or no hand drawn,
a through pipeline stands down for its fallback with the layer over
(`Fx.fallback`, `Output.settle`) — `outputs.route`'s table, as wiring.
The capture takes the scene. The renderer's `Wiring` (`graph.Wiring`,
`Renderer.wiring`, default today's) changes the rest, renderer-wide:

- `hands`: `layer` (today) or `scene` — the hands drawn inside the scene,
  solid; an output showing the scene shows them there (its hands switch
  then wires only the readout), and an output with the scene off still
  gets the layer. So the same hands can be in the scene on the projector
  and a clean layer on the glass. Inside the scene the hands are at full
  opacity (`ghost.alpha` sets only the layer; at 0 the hands are drawn
  nowhere), and the guide and tethers stay the readout, laid on at the
  outputs.
- `blend`: `over`, `add` or `depth` — how the layer is laid on. Depth-aware
  drops a layer texel where the scene's visible surface is nearer by more
  than `render.LAYER_DEPTH_BIAS` = 0.05 shape radii (both depths
  linearised; the scene's resolved out of its MSAA target on the first
  ask, `SceneTarget.depth_texture`). A later output's presenter lays a
  depth-aware layer plain over.
- `history`: `scene` (today) or `scene+hands` — the capture takes the
  layer laid on the scene (`composite(history)`); with the hands in the
  scene, the scene already holds them.
- `draw` and `extra`: the first hands node drawn `solid` or as `lines`,
  and the hands nodes after it (below).

Nothing in the app sets `Wiring` but a loadable patch's `graph` section. The
OUTPUT page's "shows:" line says it in words ("scene + hands: in the
scene as lines", "· depth-aware"), its hover the loaded graph in one
line, and the LOOKBACK page "history: the scene · with the hands"
(`graph.hands_words`, `graph_words`, `history_words`).

**The hands** (`graph.Hands`, the `ghost.*` params' node) are `ghost.py`'s
five styles as geometry in the shared camera: `ghost.shared_camera`
takes the Leap's millimetres into the world through the calibration in
`hands.json` (§12) — fitted to the meta controller's reference eye, whatever the
loadable patch's (plan 43 C2, row 575) — and the eye. A frame's poses are settled
once (`Ghost.settle`) for every draw of them: hands drawn **in the scene**
go through the loadable patch's eye and scale with the shape as it zooms; a
**hands layer** is drawn through the reference eye (`Settled.layer`) and
keeps its size on screen. A hands node is timed by its
consumer: inside a scene its draw is its own SYSTEM line (`ghost`); its
layer's draw is the layer's line (`hands`).

**The graph in a loadable patch** (`graph.read_graph`, `GraphSpec`,
`loadable.GraphSection`). A loadable patch may carry a `graph` section, before
`values`: the nodes that differ from the default graph, one JSON object
each, one per line. `tests/fixtures/presets/hands-lines.json` (a test
fixture) puts the hands in the scene as lines
and the history on the scene with the hands:

```json
"graph": {"nodes": [
 {"kind": "hands", "into": "scene", "draw": "lines"},
 {"kind": "history", "holds": "scene+hands"}
]}
```

| Kind | Keys | Left out |
|---|---|---|
| `hands` | `instance` (1, 2 …), `into` (`layer` / `scene`), `draw` (`solid` / `lines`), `laid` (`over` / `add` / `depth`, only on the node that makes the layer) | hands 1, a solid layer laid over |
| `effect` | `file`, `instance` (2 or more; 1 allowed when placed), `after` or `into` (a node's name: below) | every effect file once, in the chain |
| `history` | `holds` (`scene` / `scene+hands`) | the scene |
| `composite` (plan 28 N4) | `instance` (1, 2 …), `blend` (`over` / `add` / `depth`) | none: built only once a wire feeds it |

The kinds are `graph.NODE_KINDS` — the one place a kind is named. No
section, or `{"nodes": []}`, is the default graph; nothing that is a
param goes in it (an effect's on / mix / order, `ghost.*`, `dream.*` stay
in `values` or the show); a save writes it back in a fixed order. A
section this build cannot read — an unknown kind, a key a node does not
take, a value out of its choices, two nodes of one instance, two layers
— is a note on the preset strip and the default graph, and the section is
kept as the file had it and written back on save. (A placement it cannot
honour costs only that effect its place: below.) A point cloud is not a
kind here: clouds follow the device list (below), and `{"kind":
"cloud"}` is an unknown kind (plan 28 added none). Since plan 28 the
section may also carry a `wires` list (below). Undoing a load puts the
loaded patch's graph back before its values (`library.Marks`).

**Two of a node.** `{"kind": "effect", "file": "acid", "instance": 2}`
adds a second acid: the effect `acid.2` in `FxState`
(`set_instances`), its params `fx.acid.2.*` ("Acid 2 mix", performance
params in the loadable patch's `values`), its own clock and place in the chain,
on the acid file's one compiled program. `{"kind": "hands", "instance":
2}` adds a second hands node `ghost.2`: its own `Ghost`
(`Renderer.ghost_of`) over its own state, its own patch params
`ghost.2.on/alpha/guide/tethers/style` (`ghost.2.on` starts off; the state
follows the room's one `ghost.mirror`, LY1),
its layer `hands.2` and its lone readout `readout.2`. Every `into:
"scene"` node is in the scene; the `into: "layer"` node (else the first)
makes the one layer, laid on the outputs without the hands in their
scene. An old show's `ghost.<n>.*` ids are held back and kept by a save; its look
still lands (`old_look`). Only `ghost.<n>.mirror` is read by nothing, and the show
says so at open if it differs from `ghost.mirror` (row 773). `draw: "lines"` draws a style's meshes as their
triangles' edges, one pixel wide (`ctx.wireframe`); the guide stays
solid.

**The effect nodes** (`graph.Effect`, plan 30 D0). Every effect instance
is an image node: one `image` port in, an image out, its params
`fx.<name>.*`, its pass `FxChain.run_one` on the file's one compiled
program (hot reload as before). Each pipeline's chain is a **run** of
them, one per instance in `Wiring.run` — every instance of the run, on or
off — between the pipeline's source and its end, so switching an effect
on or off changes no node and rebuilds nothing. Whether an effect runs is
asked once a frame (`Effect.on`: `FxState.live(name)` — `fx.on`, `fx.mix`,
its own `on` and `mix`, and that it compiled; no target, no order). **Off**, it is read through: it
paints its input straight into its consumer's framebuffer and its
`image` is its input's — no pass, no texture. **On**, it paints its
input into a texture of the effects' pool and runs its pass from there
into its consumer's framebuffer; read by two nodes, its picture is made
once into a pool texture held for the frame and shown 1:1 into each.
The pool (`FxChain.pool`, `Graph.pool`) is the chain's half-float
textures: none without an effect node, two for straight runs (they
alternate however long the run), one more per held picture; a held
texture is never handed to a consumer that paints into it
(`graph._spare`, `Effect._make(frame, avoid=dst)`). `FxChain.fit_pool`
releases it when a new graph needs fewer. The pipeline's **end**, `Fx`,
keeps the old node's name and jobs: it moves the clocks once a frame,
paints its input, counts `chain_runs`, and decides where the picture
lands (above). The faces' effect chain that plan 30 left inside the shape's
face drawing (`render.face_fx`, `FxChain.run`) is gone (plan 33): the
faces' effects are nodes on a branch into `shape.faces`.

**Placement** (plan 30 D1). An effect entry may say where it sits:
`after` a node — on that node's picture, every consumer of it reading
the effect — or `into` one — on that node's `image` input alone; one of
the two, never both. A placed entry may name instance 1 (the file
itself, then out of the chain). The proof fixtures (test fixtures):

```text
{"kind": "effect", "file": "palette", "after": "hands"}                  // palette-hands.json
{"kind": "effect", "file": "palette", "into": "output.2"}                // palette-glass.json
{"kind": "effect", "file": "acid", "instance": 2, "after": "scene"}      // acid-scene.json
```

- **The names** (`graph.placement_error`): `scene`, `hands`, `hands.<n>`,
  `history`, `output.<n>` and an effect instance this build has (a file
  on disk, or an extra instance the same section declares). `into`
  takes only the history, an output or an effect (the scene's and a
  layer's inputs are geometry); `after: "output.<n>"` means `into`; an
  effect never sits after or into itself.
- **Refusals** — both keys, a non-string (`null` included), a name
  outside the vocabulary, a loop of placed effects
  (`graph.placement_loops`, at read and again at build) — are a note on
  the preset strip ending "; the default placement" (`graph: palette
  after 'teapot' — this build places after scene, hands, hands.2 …,
  history, output.1 …, or an effect; the default placement`): that effect
  goes back to the chain at its order, the rest of the graph lands, and
  the section is kept as written (`GraphSpec.notes`).
- **Dormant.** A placement on a node the built graph lacks this frame
  (no hands layer, output 3 with two outputs, an output showing nothing,
  a file not on disk) builds no node and says why in `Graph.dormant`
  (`palette after hands — no hands layer this frame`); it never falls
  back into the chain, and the OUTPUT page lists it under the output
  blocks (`dormant: …`).
- **How it sits.** A placed effect is not in the run. After the scene or
  a layer it folds that texture once in its own `run`, before any
  pipeline paints, into a held pool texture every consumer reads; on a
  layer its pass keeps the ground see-through (`run_one(…, opaque=0)`),
  it is laid on at the layer's `ghost.alpha` with the layer's depth, and
  the layer's readout is split always (the guide and labels are never
  folded). Into an output, the output folds the frame texture it settled
  on (`Output.folds`) and that pipeline is never painted direct. After
  the history or an effect of the run it paints like any effect (one
  placed node per pipeline after a run's effect). `after` leaves the
  ports that read something else of the node alone (`Node.REFS`). A
  presenter is handed the folded hands or frame — possibly a half-float
  pool texture (the `Handoff` docstring). `frame.fx_on` is "an effect
  of a chain run is on" (`Graph.placed_names` left out), so a placed
  effect alone bends no pipeline: a through output stands down.
- **The words.** The OUTPUT "shows:" line adds the placements on what
  each output shows (`· palette on this output only`), its hover the
  graph line (`graph: palette on the hands`, `graph: acid ×2 · acid 2
  before the history`, or the dormant words), and the LOOKBACK line those
  on the history's way (`history: the scene · acid 2 before the
  history`) — `graph.placement_words`, `output_placement_words`,
  `history_words`, `graph_words(spec, dormant)`. The FX page's group
  headers say where an effect ends (`ui_fx.groups`: `→ faces`, `→ output 2`).

**The wire list; outputs as nodes** (plan 28 N4). A section may carry
`wires` beside `nodes`, one `{"from": "<node>", "to": "<node>.<port>"}`
per line, kept in the file's order:

```json
"graph": {"nodes": [
 {"kind": "hands", "into": "scene", "draw": "lines"},
 {"kind": "hands", "instance": 2}
],
"wires": [
 {"from": "hands.2", "to": "output.2.hands"}
]}
```

`from` is a node's one output — `scene`, `hands`, `hands.<n>`,
`history`, an effect instance (`palette`, `acid.2`), a composite; `to`
is one of the ports a loadable patch may wire: `output.<n>.image`, `.hands`,
`.readout`, `history.image`, an effect's `image`, a composite's `under`
/ `over` (`graph.WIRE_TAKES`; geometry and mask ports are typed but not
wireable — a hands node's place stays its `into`). D1's placements are
the same wires written short (`after X` = `X → E.image`, `into Y` = `E
→ Y.image`); a section with only those is still written short, byte for
byte, and one read as wires is written as wires. **An output is a
node**: a wire into `output.<n>.image` shows that picture through the
output's own end (`graph.Wired`, `wire(output.<n>)` on SYSTEM), ignoring
its scene and through switches; into `.hands` it lays that node over
(depth-aware when the blend says so; on a through output it replaces the
switch's hands, which the effects then no longer bend); into `.readout`
that layer's guide. **An output no wire names keeps the meta controller's
switches** — the meta controller's, not the look's — and a load never writes a
switch. The wires ride in `Wiring.wires`, so `Renderer._graph_for`
rebuilds when they change. A refused wire (a port of another type, a
node or port that does not exist, two wires into one port, the history
into `.hands`, a loop) is a note — `graph: wire ghost → output.1.image —
ghost makes geometry, output.1.image takes a picture; the default
wiring` — and that port keeps its default; the rest stands and the
section is kept as written. A malformed wire is an unreadable section
(the default graph). A wire on a node this frame lacks is dormant and
said. The canvas edits it (§6, the GRAPH page). An older build refuses
the `wires` key, and D1's keys, and opens such a loadable patch as the default
graph with a note (register row 277).

**The `VALUE` port** (`graph.VALUE = "value"`, plan 30 D2): a fourth port
type, a scalar or small float vector a node publishes once a frame, for
the palette's two designed ports — a value out (the slice's hue, sat
and val ends, the anchors) for a lights sink (plan 29), and an
image-in `sample` port that would set its params from a bitmap. **No
node publishes or reads one**
(`tests/test_graph_effects.py::test_the_value_port_type_exists_and_no_node_uses_it`);
`modgraph.RENDER_VALUE` names it on the modulation side.

**The point cloud** (`graph.PointCloud`, plan 26 A4b; plan 93: the
show's node). `app.main` hands the renderer the device registry
(`Renderer.cloud_source`). A cloud node is the loadable patch's own —
added from GRAPH (scene ▸ point cloud), `{"kind": "cloud", "device":
<role>}`, `cloud`, `cloud.2` … — naming the device it draws by hand
(device ▸ on its node; nothing is picked when a device connects), and in a
scene only where a wire puts it into `scene.geometry`. It draws the latest
frame of `cloud:<role>` as one instanced quad per point through the eye — a
hard round dot, alpha 1, depth tested and written, a whole number of
pixels across — before the see-through shape, so a dot in front of an edge
hides it and an edge in front of a dot is drawn over it. It is a shape
with only vertices: its pose is the shape's (`cloud.yaw`, `.pitch` —
`geometry.turn_matrix`, the shape's turntable — `.pan.x`, `.pan.y` in
world units, y down, and `cloud.scale` as its zoom) and so are its copies
(`cloud.instances` and `cloud.inst_*`, laid out by `Renderer._copies_of`,
one draw per copy, its brightness × the copy's alpha). Its look: `.size`
(radius, logical px, 0.5–12, 2), `.scale` (0.01–10, 0.3: the fixture knot
at about the shape's size), `.bright` (0–2, 1), `.colors` (the source's
colours, on; off or none, white). Each cloud's params are its own
(`params.declare_clouds`: `cloud.size`, `cloud.2.size` …), declared as the
graph names it, the pose and copies by the shape's own helpers. The points
are uploaded only when the cloud's (frame id, publish time) moves; a node
naming no device, or one not listed, draws nothing and says so on GRAPH
(`graph.cloud_said`). A loadable patch from before `/13` is read with a
cloud node and wire per cloud device this Mac lists that its scene drew,
a cut wire staying cut (`graphmigrate.thirteen`).

In the frame's terms: the face picture (only while an effect is aimed at
the faces, made by the shape before the scene's target is bound) → the
scene → the coverage mask (when the look-back occludes) → the hands'
layer → the look-back composite → the frame's effects → the capture →
each output's picture, the hands over it, the readout and the master
dim. With the look-back, effects and ghost off and the dim at full, the
output is bit-identical to the scene pass alone. The renderer re-binds
its target on every exit, a raise included, so a failing node never
strands a framebuffer.

**The look-back** (`lookback.py`, LOOKBACK page) keeps an atlas of
downsampled echoes of past frames and one dream buffer, and composites
the scene over its own wake. **ECHOES**: brightness (`dream.echo_mix`),
fade time (`fade`, seconds), count (`echoes`), time apart (`gap`,
seconds), thumbnails, and how far back the trail reaches; echo time is
in seconds, so a trail is the same at 60 and 120 Hz. **DREAM**: the
worker's status, the layer as one menu (every conv layer of VGG16 and
every block of GoogLeNet, 25, grouped by net shallow → deep, each with a
short description and a longer one on hover — `lookback.LAYER_INFO`),
brightness (`mix`), speed (`k`, shown as frames to halve), strength
(`step`), passes (`steps`), linger (`mask_decay`), jitter, scales
(`octaves`), hue, saturation, tint, tint from, tint hue, tint sat, and a
swatch of the tint. **BOTH**: darken, contrast, shape hides (`occlude`),
detail (`res`). The page uses short labels; ROUTING, learn lines and the
desk use the registry's ("Echo time apart", "Dream speed"). All
`dream.*` params are presettable and modulatable except `gap`, `res` and
`layer`.

**The dream worker** (`dream.py`, torch, MPS when available) runs a few
gradient-ascent steps per submitted echo on its own thread; `submit`
never blocks and the latest result wins; `step × steps / k` is clamped so
a loadable patch cannot run away. The weights (one file per net, VGG16 528 MB or
GoogLeNet 50 MB, whichever net the layer belongs to) are read from
`weights_dir`, then torch's hub cache, and downloaded there on first use.
A net is read once a run: every layer of it is a cut of the same loaded
stack, so a change between layers of one net is instant (the first layer
of a net takes about 1.5 s for VGG16). The deepest layers cost about half
again what conv3_3 does per frame and say "slower" in the menu.
If the worker cannot start, the reason is on the SYSTEM page, the
LOOKBACK page and the red banner, and the look-back runs echoes only; a
loadable patch that asks for the dream with no worker is a warning, once.

**Effects** (`fx.py`, FX page, GRAPH). One GLSL file per effect in
`shaders/fx/` — acid, blend, deconverge, displace, doublevision, edges,
fade (wave 0 E1, 2026-11-02: the whole premultiplied picture, colour and
alpha, times its level — the feedback starter's decay), fractals,
glimmer, hueturn, kaleido, palette, plasma, tripcolour, warp, wobble,
zoomblur (`_lib.glsl` is shared). **A new effect is a new `.glsl` file, not
Python**: every `// @param` uniform becomes `fx.<file>.<key>`, plus
`on mix speed blend` per effect (plan 33 removed `order` and `target`);
`// @mix <value>` sets the effect's default wet/dry (1 when absent);
`fx.on` bypasses every effect and `fx.mix` scales them. **Coarse and
fine through tapers** (wave 0 T1, register row 561): every effect's
`speed` is on a signed exponential taper (`fx.T_SPEED`: 401 detents, the
stop in the middle, ±1× 140 steps out at 20 a doubling, ±8× at the ends,
±0.008× one step from the stop — 0.05× is a third of the way up the
positive half, where on the linear −8 … +8 it was under one MIDI step), and
a `@param` line flagged `amount` (`// @param 0 2 0.2 amount "Amount" …`:
a float from `lo` 0, neither `log` nor `wrap`) puts its param on a
zero-safe log taper (`fx.amount_taper`: 0 off, then ten doublings up to
`hi`). The fourteen amount-type params PR #304 calmed carry the flag; the
shape params (`reach`, `scale`, `cells`, …) stay `log`, and `mix` linear.
A route's depth onto one of these is measured along the taper, so an
older file's depths are converted at load (`params.retaper_depths`, the
marker `units["fx.depth"]`) and **the owner runs
`tools/retaper_routes.py` on the library before the next show** (below). `// @order <n>`
is still parsed (`EffectSpec.order`) and read only by `graphmigrate`, to
give an old loadable patch's effect without a saved order its place in that
loadable patch's run; where an effect sits now is its wires. A new effect file
needs no `@order`.

**No shader multiplies time by a param** (the owner, 2026-11-02, after
the 2026-10-30 show; register row 560). `u_phase * u_drift` reads as a
rate, but `u_phase` is the integrated clock, so a knob step of Δdrift
shifts the field by `phase × Δdrift` — whole screens, hours into a set.
A rate-like param is integrated by the host instead: `// @clock
<uniform> <rate-param>[*<rate-param>…] [period]` at the top of an effect
file declares a phase `FxState.advance` moves every frame by `speed ×
<rate-param> × dt` (the rate is one of the file's own `@param` keys, or
a product of them, each once — warp's `drift*scale`, its scroll counted
in noise cells so a scale step re-zooms and slides nothing; the effect's speed
fader still scales it, as it scaled `u_phase`), wrapped to `[0, period)`
when a period is given (`tau` or a number; for a shader reading it
through `sin` or `fract`), running on like `u_phase` when not (a scrolled
noise field has no period). fx.py declares the uniform beside `u_phase`
(the file must not) and binds it each pass; while the knob is still the
clock equals what `u_phase * u_drift` was, so a port changes no picture
at rest. The phases live on `FxState.clocks` (per instance; kept across
an edit that keeps the clock; made on first use after a hot reload, as
`_t_last` is). `tests/test_shader_time_lint.py` (`tests/shader_lint.py`)
holds every shipped effect file and the face programs to the rule — a
product of a time symbol (`u_time`, `u_phase`, `u_ptime`, a `@clock`
uniform, or a local carrying one) and a param symbol (an `@param`
uniform, the patterns' `m_*()` accessors, or a local carrying one), with
every call but a constructor opaque, so `u_amount * sin(u_phase)` is an
amplitude and passes — with an allowlist of today's offenders as exact
(shader, param) pairs — after K2 (row 577: warp and tripcolour ported)
only the RINGS pattern × `m_colour`, which K4 takes out. K3
(`view.media_rate`, `view.inst_rate`) was Python-side, outside the lint —
`ViewState.integrate` moves `media_phase` and `inst_phase`, and
`tests/test_view_phase.py` pins that render.py and field.py read no rate
and measures a field-rate step against one frame's motion (row 578). `tests/uv_flow.py` is the
continuity harness: an effect run over a UV-encoded source gives its
sampling field exactly, and the mean displacement between consecutive
frames (an optical-flow proxy with the flow known) on the frame a param
is stepped is compared with the still frames' — bounded (the speed, a
`@clock`) or a jump (`u_phase * u_drift`, about 15 px at amount 2 against
a drift of 0.05 px a frame, an hour in); `tests/test_fx_clock.py` proves
it on a synthetic pair and on K2's ports (warp's drift and tripcolour's
pulse step continuously an hour in; warp's scale re-zooms by the size of
the step, the same at any hour). The harness stands each `@clock` where
the hour at the run's knobs left it.

**The palette** (plan 24, `shaders/fx/palette.glsl`, `@order 95` (read only by the migration, which puts it last in an old loadable patch's run),
so, unplaced, last in the chain, after the look-back and before the dim — and
before the hands unless an output sends them through the effects; plan
30: a loadable patch's graph may place it on the hands' layer only, one output
only, or the scene before the history). Off and at `@mix 0` by default, so switching it on changes
nothing until its mix is raised. `mode` is a `@param choice` (an enum,
drawn as a picker). **compress** (plan 30 N8, the owner's colour
compression) maps the whole HSV cylinder onto the closed slice `hue_from`
→ `hue_to` (degrees, up the wheel, through 360 when `to` < `from`;
`from = to` one hue, 0 → 360 the whole wheel) turned by `hue_turn`
(added to both ends, wraps — what a hand sweeping the hue rides),
`sat_from` → `sat_to`,
`val_from` → `val_to`: saturation and value by a linear map, never a
clamp (`from > to` inverts); the hue by the triangle fold (red on
`from`, cyan on `to`, no seam) for arcs up to 180°, its peak sliding
towards the far red above that so 360° is the identity. The defaults are
the whole cylinder, so on at mix 1 changes nothing on an opaque ground
(on a see-through one the premultiplied colour is scaled by alpha once
more). A document with the fold's old ids (`centre`/`width`,
`sat_lo`/`_hi`, `val_lo`/`_hi`) — values, routes, desk rows, macros — is
read as the slice on load (`palettecompat.palette_slice`, a leaf, from
`LoadedPatch.load_doc` and `library._module_values`; a row on the centre
goes to `hue_turn`). **gradient** maps brightness through the
first `anchors` (2–4) of four anchor colours, `a1`–`a4` hue / sat / val,
a grey ramp by default.
On a see-through ground the result is scaled by the pixel's alpha. A
palette is kept in a loadable patch's values, or in a patch with its node (plan
40); until plan 40 a saved palette was an `fx` module preset, and the fx
module presets (`library/fx/*.json`) are retired (D6: no factory folder,
no strip on the FX page, `library.RETIRED_MODULES`; an old
`<library>/fx/` folder is ignored, its files untouched). The effects folder
is polled every 30 frames; a parse error keeps the last version, a compile
error skips the pass.

- **The page** (plan 33, rows 341 and 348): a browser of the effect nodes
  in the loaded graph, not a place structure lives. Bypass (`fx.on`) and
  mix (`fx.mix`) at the head. `ui_fx.groups(spec)` lists every effect
  instance, grouped by where its path ends: **Run** (in wire order),
  **→ faces**, **→ pattern media**, **→ backdrop**, **→ output N**,
  **→ <effect> aux**, any other end (the history, a D1 `after`), and
  **reaches nothing** last; an effect that ends in two places is listed
  under each. A row is the name (click to open its strip), an `on`
  check, a small `mix` and one state word: `running`, `off`, the
  `why_idle` reason ("the whole stack is bypassed", "FX mix is at 0",
  "its mix is at 0", "it ends on the faces, and Faces is off", "reaches
  nothing") or `error: …`. The `→ faces` header carries `fx.face_map`.
  Below the list, **Show on GRAPH** (`ui_graph.select_effect`) selects and
  centres the node, and the open **strip** is every param of that node
  (`ui_fx.strip`). The selection, `Panel.fx_selected`, is one name shared
  with GRAPH's side pane and saved nowhere. The strip packs params that
  share a stem and end `_lo`/`_hi` or `_hue`/`_sat`/`_val` onto one row
  (`ui_fx.strip_rows`), and the palette shows only its open mode's rows
  (`ui_fx.HIDDEN_BY_MODE`; the hidden ones stay routable). With nothing in
  the graph: "no effects in the graph — add one on GRAPH (right-click the
  canvas)". The page adds, removes, wires and reorders nothing; the chip
  grid and its drag, the placed grid, the order slider, the ONTO chips and
  the faces row are gone.
- **Adding, wiring and ordering are on GRAPH.** The right-click picker
  adds an effect (`acid.2`, …) or a switch **unwired**, faint and "reaches
  nothing", where the menu opened. A free effect dropped on a picture
  cable is **inserted** into it — the cable's picture into its `image`
  port, its output on into the port the cable fed (`Edit.place_effect`;
  the cable's right-click menu offers "insert effect ▸ <file>"). While a
  node is dragged the canvas shows what letting go will do
  (`ui_graph.onto_plan`): the cable it will go onto — of those through
  its box, the one nearest its centre — is thick gold; every other cable
  dims (a spotlight: picture cables are
  already red, trigger cables orange). One it may not take dims with the
  rest, the reason beside the pointer, which otherwise says what letting
  go does; nothing lit, nothing happens. Two cables as near as each other open a chooser. An effect
  already wired only moves on the canvas; **⌘-drag** lifts it out of its
  chain: it lights a cable as a free one does, and let go on it moves
  there (one undo step: reordering the run). Without ⌘ the pointer says
  "hold ⌘" from the moment the drag starts, and nothing dims. A
  free modifier drops onto a route or a modifier input the same way, and
  deleting a modifier wires what fed it on to what it fed.
  **Option-drag** on the background box-selects cables (a plain box
  selects nodes; the two are never selected together). Deleting a run cable lifts the effect it
  led into; deleting the last `frame → fx.image` is refused. An instance 1
  taken out of the run is kept unwired (`{"kind": "effect", "file": f}`),
  faint, and the section saves `/5`.
- **Where the faces get their picture.** `shape.faces` unwired, or wired
  straight from `pattern`, draws the pattern per face as before. Wired
  from `pattern` through effects, the pattern is painted into the first
  half-float texture, the effects run in turn and the last writes the
  1024² `face_pic` (`graph.FACE_PIC`); wired from anything else that
  picture is `u_pic`. `fx.face_map` (per face, or screen) says how the
  faces show it. The faces are translucent, so an effect reads faint
  there; Brightness lifts them. With a picture wired in, every face
  shows face 0's pattern phase; the echoes and the dream carry the
  faces' picture, never the frame's effects. The faces' effects are graph
  nodes: SYSTEM times each one on its own line, and a source that reads
  nothing (a lost channel) makes the faces show the pattern for that
  frame.
- **Where the pattern's media layer and the backdrop get theirs.**
  `pattern.media` wired straight from a channel is the raw channel
  texture (`Renderer._channel_layer`), as `view.media` was; from a branch
  it is the branch's picture at its head's size. `backdrop.image` wired
  straight from a channel is plan 32's `MediaNode` under the scene; from
  a branch it is laid under the scene in `grounded` at the frame size with
  `backdrop.alpha` applied (`Composite(under_alpha_of="backdrop_alpha")`).
  `view.media` and `backdrop.channel` are not params; `graph.source_into`
  and `graph.channel_into` read which channel a port is fed, through a
  switch's pick, for the FACES and MEDIA pages and Learn.

**The switch** (plan 33, rows 350 and 352; `graph.SwitchNode`,
`params.declare_switches`). Kind `switch`, instances `switch`, `switch.2`
(the naming rule below). Eight `IMAGE` inputs `in1` … `in8` and one out;
its picture is the selected input's, passed through at the size its
consumer asks: no pass, no texture of its own, a cut. `switch[.n].select`
is an enum (off, 1–8, modulatable, group `switch`) declared per switch
the graph names and saved with the loadable patch's values; the picks live in
`ViewState.switch` and reach the frame as `Frame.selects`. **Only the
selected input runs:** `Graph.pulled(frame)` walks from every node with
no readers and follows each switch's pick only (cached per tuple of picks,
at most 256); `Graph.evaluate` skips `run` for a `MAKES` node or an
`Effect` that is not pulled, and a channel no pulled path reads is not
uploaded. Changing `select` rebuilds nothing. A pick of off, or of an
unwired input, reads nothing: the faces show the pattern, the backdrop
nothing. A switch that picks a channel feeding `pattern.media` reads it
raw, as a wire straight in would. The switch sits in GRAPH's MEDIA area.

**Branches and sizes** (plan 33). A picture is made once a frame per
**size** its consumers ask: the frame-size consumers (an output, a
composite, the backdrop, the history, `fx`, an `aux`) the frame's,
`shape.faces` 1024², `pattern.media` its head's own. `Frame.at(size)` is
the frame at another size, with its own pool (`Renderer.pool_at`) and
data keyed `(name, size)`; `Node.size_for(port, frame)` says what a port
asks. `Graph.at_frame` stops an effect only the faces read from being
folded at the frame's size too. Once a frame `Renderer._prune_sized`
releases any pool or sized texture the last frame did not use. A wired
effect's clock advances in frames its picture is not made (as a placed
effect's always did), so it can jump phase when it comes back; an
effect behind an unselected switch input stands still.

**Loadable patches and the free graph** (plan 33, rows 343 and 346–347;
`hyperspace/graphmigrate.py`, `loadable.py`). **Load:** `LoadedPatch.load_doc`
runs `graphmigrate.migrate(doc, specs, desk=)` on every document. A
section with no `frame`/`fx.image` run is given one: the effects that are
`on` and either at `mix > 0` or driven by a route, desk row, macro,
modifier or step (`graphmigrate.targets`), in `(@order or saved order,
name)` order; the effects aimed at the faces as `pattern → … →
shape.faces`; `view.media = k` and `backdrop.channel = k` as channel
wires; a route onto either as a switch with the old pick and the rows
retargeted to `switch.select`. An effect left out was off, so the
picture is the same; one something drives says so in a load note. (Until
plan 40, loading an fx module replaced the loaded graph's run with it —
`graphmigrate.module_runs`, `LoadedPatch._fx_module`; the fx module presets
are retired and those are gone. A reusable run is a patch now: §6, "Groups
and patches".) Switching on an effect that is in no run adds nothing to
the picture.
**Save:** always `hyperspace.preset/6` since row 394 (below, "Presets and
the wired frame"). Until then plan 33 wrote the lowest schema that lost
nothing — `/5` only for a graph `/4` could not say, else the section
stripped of the free graph's words and the retired values laid back so an
untouched `/2`–`/4` loadable patch saved byte-identical; that save side
(`schema_of`, `needs_free`, `legacy_section`, `legacy_values`,
`with_retired`, `reordered`) is gone. The bytes those older builds wrote
(`tests/fixtures/plan33-v4-saves/`, `plan35-v5-saves/`) are kept as old
files to load. A person's own loadable patch that drives a channel choice loads
with a switch.

**Loadable patches and the wired frame** (plan 35, rows 372–393;
`graphmigrate.py`, `loadable.py`, `graph.py`). **The marker.** A graph
section that says `"frame": "wired"` is a wired frame: its nodes and
wires are everything the renderer builds (`graph.build_graph`), and the
key is the section's own marker (`read_graph` knows no schema). Every
readable section becomes one on load: `LoadedPatch.load_doc` runs
`graphmigrate.migrate`, which runs plan 33's steps, then `renamed`, then
`wired_section`, and writes the frame `frame_wires` gives (today's frame
for the default switches) once into `output.all`. A window's mutes are
not in the file. `backdrop.history` is retired into the capture wire
(`lookback.capture`); a route or desk row on it is dropped with a note.
**The ids** are renamed in one table (`graph.NEW_IDS` / `OLD_IDS`,
`new_id` / `old_id`): `ghost` → `hands`, the hands layer → `hands.layer`,
`readout` → `hands.guide`, `history` → `lookback`, `media.<c>` →
`channel.<c>`, `output.N.readout` → `output.N.guide`, `eye` → `camera`.
**Params keep their ids** (`ghost.*`, `dream.*`, `media.<c>.*`, `eye.*`;
`graph.param_prefix` maps a node to its prefix), so no route, desk row or
binding moves. Old ids are read for good; an old id in a wired frame is
refused in words, and saved canvas positions follow the rename
(`graphmigrate.renamed_layout`; a dissolved node's position — `render:frame`,
`render:fx`, `render:capture` … — is dropped, so a re-read is the
identity). **Save (row 394, the owner, 2026-10-25: "anytime we update a
schema, both machines will comply with that"):** every performance loadable patch
save is `hyperspace.preset/6` (`loadable.WIRED_SCHEMA`; `LoadedPatch.document`)
in today's words — the wired frame the load or the GRAPH page landed (with
nothing loaded, the factory frame `graphmigrate.wired_of(Wiring())`),
today's node and canvas ids, every value the registry holds (the media
family, the envelopes and the sequencer included), the `media` section,
no retired id. An untouched `/2`–`/5` file therefore saves as `/6`, and
the `/6` is a fixed point: loaded and saved untouched again it is the same
bytes (`tests/test_graph_free.py::test_every_old_loadable_saves_as_six_and_is_a_fixed_point`,
every corpus loadable patch and fixture, `/2` to `/6`, the older builds'
recorded saves among them), drawing exactly its goldens
(`tests/test_golden_frames.py::test_every_preset_resaved_as_six_draws_its_goldens`).
Every reader stays: `VERSIONS = (2, 3, 4, 5, 6)`, each migrated on load.
What wrote older words — D1's lowest-schema rule (`schema_of`), R10's
round trip (`unwired`, `legacy_section`, `legacy_values`, `with_retired`,
`with_history`), R15's old canvas ids (`old_layout`) — is removed. **An
older build refuses a `/6` file by the ladder's words**, so both Macs run
the newest build (row 394 assumes it). **Migrating a library:**
`tools/migrate_library.py` (dry run by default; `--apply` backs the
library up to `~/Hyperspace/library-backup-<stamp>/` first, then rewrites
each loadable patch in place, atomically, through `headless.resave` — the app's
own load and save — only where it loads, its `/6` is a fixed point and it
draws the same picture on the golden rig (`golden_frames.picture`);
`--force NAME` writes one anyway). **A new loadable patch**
(`LoadedPatch.new`) is the library's fresh values, routes cleared, the desk
written as the default patch layer (`fresh_desk()`), and
`{"frame": "wired"}`; it is named `untitled` and dirty until saved. **Tools:**
`tools/golden_frames.py` writes each golden state as the output's own
wires with the mutes all on; `--signatures` adds a missing case to
`tests/fixtures/frame-signatures.json` from `build_graph` alone (never
re-records an existing one), and `--names` rewrites only the fixtures'
recorded node names and asserts the `goldens` list is unchanged.
`tools/calm_lanes.py` (2026-11-02) held every loadable patch's band routes to
`learn.LANE_DEPTH` as springs, once. `tools/retaper_routes.py` (wave 0
T1) measures every route depth, `set` value and macro base subscriber
onto an effect's `speed` or `amount` param along the new tapers, once —
in the library's loadable patches, patches and desk templates and in the machine
home's `bindings.json` (a show holds no rows): a dry run by default,
every change worked out before anything is written; `--write` backs the
library up to `~/Hyperspace/library-backup-<stamp>/` first (and
`bindings.json` beside itself, as the app does), then rewrites each file
as the app writes its kind, naming every row that moved and every row
left (a value that is not a number). **The owner runs it on the library
before the next show**, both Macs on this build; until then an old file
is converted at every door it comes in by — a loadable patch load, a template's
expansion, `Library.read_patch`, `Bindings.from_json` — and nothing is
lost.

**Feedback: the delay, the echoes and the resize** (plan 34, rows
353–371; `graph.Delay`, `graph.EchoNode`, `graph.ResizeNode`,
`params.declare_resizes`). Four node kinds, each added on GRAPH
(right-click ▸ pictures ▸ **delay** / **resize**, look-back ▸ **echo.k** /
**dream**) and saved as an entry in the section (`{"kind": "delay"}`,
`{"kind": "echo", "index": k}`, `{"kind": "dream"}`), instance names
`delay`, `delay.2` …. **The delay** is last frame's input (z⁻¹): a
half-float picture the renderer keeps under its name, at its input's own
size, so a loop drawn through one is legal (`scene → delay →
shape.faces` is an infinite mirror) and a loop through none is refused when
the section is read, in words that say to wire it through a delay. It has
no params: a decay, mix or tint is an effect or a composite after it. It
reads nothing on the first frame and after a frame its input read
nothing, and the faces then show the pattern. SYSTEM times it as
`delay(write)`. **The echoes** are the look-back's commits as pictures,
`echo.1` the newest, to `echo.32`; at the ring's size, cadence
(`dream.gap`) and 8 bits, which the node's words say; **the ring keeps
capturing for one with the look-back off**, and an echo past what the ring
holds, or one after `dream.res` changed, reads nothing for a frame or
more. `dream` is the dreamed picture, "no dream worker: reads nothing"
without the worker. **The resize** crops and makes a picture at a size of
its own, so a delay fed through it holds a small buffer and an effect after
it runs small. **`resize[.n].*` are a loadable patch's values** (group `resize`,
declared from the section's entries, kept while the entry is, all
modulatable, in no module): `size` (the long side, 16–2048 in powers of
two; default 256), `aspect` (`input`, `square`), `fit` (`cover`,
`contain`, `stretch`), `filter` (`linear`, with mipmaps past a 2× shrink,
or `nearest`) and `crop_x`, `crop_y`, `crop_w`, `crop_h` (the rect's
centre and size, normalised on the input, y from the top; past the edge is
transparent). A crop is a value: an LFO on it rebuilds nothing. A size is
stepped, and a route on it remakes the delay pair and the effect pools
after the resize at each step, bounded by `SIZED_KEEP_FRAMES`. A loop
drag on GRAPH is refused red in `LOOP_FACES`, `LOOP_BACKDROP` or (any
other loop in a wired frame) `LOOP_PLAIN`. **Both Macs:** a graph with
a delay, resize, echo or dream saves `/6` like every loadable patch (row 394),
which a plan 33/34 build refuses; both run the newest build. No factory
loadable patch has a delay, resize, echo or dream. The nodes' internals (`delay(write)`) are not on the canvas.

**Node instances: the naming rule** (plan 26 A0; `params.instance_id`,
`params.instance_of`, pinned by `tests/test_params.py`). A render node's
params are `<node>.<key>`, where `<node>` is the node's prefix —
`fx.<file>` for an effect, `ghost` for the hands, `dream` for the
look-back. **The first instance of a node keeps today's ids**
(`fx.acid.mix`, `ghost.alpha`, `dream.mix`). Only an extra instance is
marked, and the marker is its number, 2 or more, as a segment **right
after the prefix**: `fx.acid.2.mix`, `ghost.2.alpha`, `dream.3.mix`.
The marker is never a new first segment: the first segment is the
group, the group decides whether a param is in a loadable patch (`part_of`),
and an extra instance belongs where its first does. So a graph with one
instance of everything — every loadable patch and binding written before the
graph — never migrates. No effect file and no param key may be purely
decimal, or it would read as a marker.

The rule as built (plan 26 A4): `fx.<file>.<n>.*` for an effect (the
effect named `acid.2` in `FxState`), `ghost.<n>.*` for a hands node,
its layer `hands.<n>` and readout `readout.<n>` (node names, not param
prefixes), and a point cloud's nodes `cloud.<n>` (`cloud.<n>.*`, plan 93). No `dream` instance exists yet. A load sorts the instance ids
in a loadable patch's `values` (`params.is_instance_id`) against the graph it
lands, so an id whose node is not in the graph is an unknown id with a
note. `fx.parse` refuses a `@param` key of digits alone, and
`FxState.load` an effect file whose stem has a dot or is digits alone
(`acid.2.glsl` would read as an instance). The pipeline nodes
`fx(scene+hands)` and `composite(hands)` are names only, never param
prefixes.

**GPU time per node** (`render.PassTimer`): one `GL_TIME_ELAPSED` query
around each node a frame (a node that runs several times is summed; one
that did not run counts 0; queries never nest), read 3 frames late
(`LAG`) so the CPU never waits on the GPU, kept as a rolling median over
60 frames (`WINDOW`) in `Renderer.stats["gpu_ms"]`, in the graph's
order. The SYSTEM page shows "gpu per node, ms (median of the last
frames):" and one line per node (`Graph.timed`: every node that times
itself and every solid geometry a scene draws) plus, since plan 30, one
per effect that ran a pass that frame (`Graph.timed_in(frame)`, from
`frame.stats["effects"]`: `acid`, `hueturn` …, a placed one under its
source); a node that leaves the graph, or an effect switched off, leaves
the list a few frames later. The pipeline end's own `fx` line reads 0.00:
it runs no pass of its own, and its effects' time is on their lines. On
Apple's tile GPU a query is charged for whatever is flushed inside it,
so the per-effect split is indicative (party-acid: the old `fx` line
0.225 ms, the effects' lines summing to 0.078–0.089 ms; the frame's
wall time 1.34 → 1.44 ms median, about +0.1 ms, within the base's
spread but not nothing). Without timer queries `stats["gpu_note"]` says
why ("gpu: no GPU timer queries on this context …") and the pixels are
the same. Apple's driver reads some tiny nodes as 0.00; the figures are
GPU time, not the CPU's.

**Golden frames** (`tools/golden_frames.py`, `tests/golden/frames/`).
Every corpus loadable patch (`golden_frames.CORPUS_LOADABLES`: the twenty-four
loadable patches the build shipped until 2026-10-28, kept as test data under
`tests/corpus/presets/`) is copied into a throwaway home and loaded
through the real `LoadedPatch`, with two synthetic hands
(`tests/fake_hands.py`: the left open, the right a fist) present or
absent through the real `HandsIO`, the ghost on, the LFOs and the
analyzer at rest (never stepped, never fed), the dream off, the loadable patch's
own look-back kept, and drawn for 8 frames at 1/60 s on a pinned clock at
960×600, dpr 1: the eight `Switches` states as eight outputs of one
frame (output 1 4× MSAA like the window); `solo` (output 1 alone, drawn
direct) and, for the loadable patches with an effect on,
`solo-scene+hands+through`; party-trip once at 3840×2160 (2×, 1080p
logical) under the 1080p cap; the other wirings (`in-scene/…`,
`depth/…`, `history+hands/…`); the fixture loadable patches, hands present, in
the eight states (`FIXTURE_LOADABLES`: `hands-lines` and plan 30's three
placements, `palette-hands`, `palette-glass`, `acid-scene`, and plan
28's two wire fixtures, `hands-glass-only` and `wired-outputs`); and a
recorded cloud listed in a scratch config (`cloud/…`). A golden is the
SHA-256 of the full-resolution RGBA frame, with a quarter-size PNG per
distinct picture and the route each state reached (a wired output's
route reads `none`, with a `"wired"` key naming its source): **789
goldens, 195 distinct pictures** on 2026-11-06 (556 before plan 30, which recorded 24
for its fixtures, and plan 28's N4 16 for its own; neither moved one
recorded before it), recorded on `GL_RENDERER` "Apple
M3 Max" (GL_VERSION "4.1 Metal - 90.5"). `tests/test_golden_frames.py`
compares every hash exactly there and skips with a note on any other
renderer. The tool:

```bash
uv run python tools/golden_frames.py                          # diff; "all <n> frames match their goldens (…)"
uv run python tools/golden_frames.py --only party-trip,legacy6 # those presets only
uv run python tools/golden_frames.py --record                 # re-record every golden
uv run python tools/golden_frames.py --only hands-lines --record   # re-record those, keep the rest
```

A diff that finds moved frames prints `MOVED …` per frame and writes a
contact sheet (golden | now | difference ×4) to
`docs/plans/assets/26-render-graph/golden-diff-<presets or all>.png`; it
refuses to diff on another renderer. Re-record only what a change moved,
on the gate Mac, and name each moved frame and its one reason in the
commit and the PR; a moved frame for a change that should move nothing
means the change is wrong. Which WPs moved which frames, and why, is in
[`plans/26-render-graph.md`](plans/26-render-graph.md) (plan 30's and
plan 28's, none: [`plans/30-shader-nodes.md`](plans/30-shader-nodes.md),
[`plans/28-node-editor.md`](plans/28-node-editor.md)).

## 3. Running it

```bash
cd hyperspace-python
uv sync                 # every dependency, torch for the dream included
uv run hyperspace       # the render window and the control window
```

Two windows open: the **render window** (pure output, for the projector
or the glass; the mouse orbits, ⇧-drag or right-drag pans, scroll zooms
about the cursor) and the **control window** (the panel, the desk
diagram, the cheat sheet). Keys work from both, and from every extra
render output; while a text field in the panel is being typed into, keys
go to the field. More render outputs come from `[[output.screens]]` (§14).

- **Quit:** Esc or Q, or close any window. **Ctrl-C** in the terminal is
  the same quit: the frame it is on finishes and the one teardown runs —
  the window placement saved, every adapter and the audio stream closed,
  the windows destroyed. It never raises `KeyboardInterrupt` through the
  frame (2026-11-11: it used to, mid-draw, and left all of that open). A
  further Ctrl-C two seconds on exits at once, code 130, and the first one
  arms a five-second kernel alarm so a teardown that wedges cannot hold the
  process either — unless something that called `main` had a deadline of its
  own running, since `SIGALRM` is one timer for the whole process and
  theirs is not ours to cancel. `app._install_quit_signals`, `_arm_hard_exit`,
  `_restore_quit_signals` (which hands SIGINT back, for `tools/` that call
  `main` and go on working).
- **SIGTERM is the kernel's**, and nothing in the app may take it: a
  Python handler runs only where the interpreter reaches a check point, so
  a main thread wedged in a driver call takes no signal at all — and that
  is exactly when `kill` has to work. Handling it would turn one kill on a
  hung show into a wait with nothing behind it (measured 2026-11-11, on a
  `pthread_mutex_lock` deadlock). The cost is that a SIGTERM skips the
  teardown; a Ctrl-C does not, and Ctrl-C is how the show ends.
  `tests/test_quit_signal.py` holds both halves, in CI's merge gate.
- **Restart in place:** Cmd+R or the SYSTEM page's *Restart process*
  (`os.execv`: same PID, same terminal). Every open adapter (MIDI, the
  bridge, the hands, the dream worker) and then the
  audio stream are closed first, best effort, so a broken port never
  blocks an exit.
- **The cheat sheet** (`ui.CHEATSHEET`, the canonical list of keys) is
  off at every launch: `/` (or `?`), the gamepad's MENU or the APC40's
  DETAIL shows it.

Environment variables:

| Variable | Effect |
|---|---|
| `HYPERSPACE_HOME` | The home folder (§4). Default `~/Hyperspace`. |
| `HYPERSPACE_FRAMES` | Run that many frames, then exit (a windowed smoke test). |
| `PYGLFW_LIBRARY` | Which GLFW dylib to load; `app.py` sets it to the bundled one when unset. |
| `LEAPSDK_INSTALL_LOCATION` | Read by Ultraleap's `leap` package when the hand-tracking software is not at its default path (see SETUP). |

## 4. The home folder

Everything the app writes lives in two places that are one folder unless
you say otherwise: the **home**, `$HYPERSPACE_HOME` (default
`~/Hyperspace`), created on the first launch, holds this machine's own
files; the **library** holds the loadable patches and shows. The library is the
home too, unless `[library] path` in `config.toml` points it at another
folder — typically a cloud-synced one shared with someone (see "The
shared library" below). The library has one tier (2026-10-28): nothing
ships with the app, every file in it is yours. All formats are plain JSON with a `schema`
string, and the library is watched: edit a file in an editor (or let a
cloud client sync one in) while the app runs and the loaded patch or show
follows within a couple of seconds. In code, `Library.home` is the library
root and `Library.machine` the home.

**The library** (`Library.home`):

| Path | What it is | Format |
|---|---|---|
| `presets/<slug>.json`, `presets/<folder>/…/<slug>.json` | Your loadable patches (§10), in folders you make in Finder if you like (plan 48): one in `presets/party/` is named `party/<its name>`. A hidden folder (`.cache`) is not read. | `hyperspace.preset/10` (every save, plan 44 D3; older ones are read and migrated on load) |
| `projects/<slug>.hyp.json` | Your shows (the code calls them projects): the meta controller, the pads, `startup`. | `hyperspace.project/3` (plan 44 D3; a `/2` is read once, kept as `.bak-v2-look` beside it at its first write) |
| `patches/<slug>.json` | Your patches (plan 40): a group of GRAPH nodes and its boundary, spawned into a loadable patch, never loaded. Written only by **save as patch…** / **update patch**. | `hyperspace.patch/1` |
| `<group>/<slug>.json` | Module presets, one registry group each (`band/`, `dream/`, `hands/`, `view/` …). An `fx/` folder from before plan 40 is ignored: the fx module presets are retired (`library.RETIRED_MODULES`). | `hyperspace.preset/1` |
| `trash/…` | Only in a library from before plan 48: the trash every Mac shared. Listed at the foot of the trash popup (marked old); a restore copies a file back and leaves it there; never written, never emptied by the app — clear it in Finder. | as the original |

**The home** (`Library.machine`; never in a shared folder):

| Path | What it is | Format |
|---|---|---|
| `config.toml` | The meta controller's settings (§5). Optional. | TOML |
| `bindings.json` | The meta controller's controls only: keys, gamepad, and the APC40's invariant and global-layer rows. Delete it to get `hyperspace/bindings.default.json` back. | `hyperspace.bindings/3` |
| `hands.json` | The hands' calibrated ranges and the interaction box (§12). | `hyperspace.hands/2` |
| `windows.json` | Where the control window and each render output were at the last quit (§14). Machine-specific; safe to delete. | `hyperspace.windows/1` |
| `ui.json` | This Mac's panel settings: the GRAPH page's side-pane width (`graph.side_w`, PR #266), written when its grip is let go. Safe to delete. | plain JSON |
| `last_show` | One line: the file name of the show opened last on this machine. | text |
| `trash/<group>/[<folder>/]<slug>.<YYYYMMDD-HHMMSS>.json` | This Mac's trash (plan 48): copies of library files taken before an overwrite, delete or rename, under the folder each came from (`trash/presets/party/…`). Never in the shared folder, never watched. | as the original |
| `stall.log` | The watchdog's log (§15). | text |
| `weights/` | The dream's pretrained network weights, downloaded on first use. | binary |
| `media/` | This Mac's media files, ids `local:<relative path>` (plan 32; the shared ones are `<library>/media/`). Subfolders are groups. | any picture or video |
| `media-cache/thumbs/`, `media-cache/proxies/` | 160 px thumbnails and the MJPEG scrub proxies of clips ≤ 600 s, keyed by id + size + mtime. Never in the shared folder; safe to delete (made again). | PNG, MJPEG |
| `ndi/ndi-config.v1.json` | Written only when an `ndi` device lists `extra_ips`; NDI reads it through `NDI_CONFIG_DIR`. | NDI's JSON |

A `midi_map.json` or `config.toml` left in the working directory from an
old build is copied in on the first run; a `midi_map.json` in the home is
read once, only when `bindings.json` does not exist yet. A `bindings/`
folder of old routing loadable patches is no longer read.

### What the app may rewrite, move or delete

| File | When | Kept first |
|---|---|---|
| `presets/<name>.json`, `patches/<name>.json`, `<group>/<name>.json` | A save over it, ⇧F1–F8, × on the PRESETS page (its list or its patches fold), a rename, **update patch**. Never a load or a spawn. | A copy in this Mac's `trash/<group>/[<folder>/]`. A save goes on if the copy fails (and says so); a × or a rename is refused. A save that writes the same text adds nothing. |
| `projects/<show>.hyp.json` | A pad change, save; a rename of a loadable patch it names. Never a load. | The first write that puts a loadable patch past slot 8: `<show>.hyp.json.bak-v2-bank8`; the first write over a show holding the stick spring's old ids: `.bak-v2-spring`; the first write over a show holding the eye (plan 43 C2: the loadable patches' now): `.bak-v2-eye` — no copy, no write. A rename: a copy in `trash/projects/`. |
| `bindings.json` | At launch, when a newer build adds factory rows (the bank pads, OVERDUB, the clip-stop row, Home, the undo keys) where the control or key is free. A row you changed is left as you had it. | `bindings.json.bak-v<schema>` (`.bak-v3` for today's files; a dated name if that exists, never over any `.bak-*`). No copy, no rewrite: the table runs from memory for the meta controller and the next launch tries again. |
| `hands.json` | A calibration sweep or "reset ranges". A schema-1 file is read as it is and never rewritten at launch. | The first rewrite of a schema-1 file: `hands.json.bak-v1`. |
| `<group>/…` | Restore from the trash. | Nothing to keep: a restore never writes over a file — a taken name restores as the next free name. |
| this Mac's `trash/**` | **Empty trash.** | **Nothing. Emptying the trash is the one action in the app that keeps no copy.** It deletes exactly the files its popup lists as this Mac's, after a second click; the library's old trash is left. |
| `windows.json`, `last_show` | Every quit and Cmd+R / every show load and save as. | Nothing (machine state). |

Every library write is atomic: the text goes to a dot-named temp file
beside the target (never `*.json`) and replaces it in one step, so a cloud
client never syncs a half-written loadable patch.

### The trash

`library.to_trash` copies a file exclusively (a second copy in the same
second gets `-2`, `-3`), so nothing in the trash is ever overwritten.
The trash is **this Mac's** (plan 48): `<home>/trash/`, the machine
home, even when `[library] path` puts the library in a shared folder, so
a × on one Mac never syncs a copy to the other. A copy sits under the
folder it came from (`trash/presets/party/trip.20261102-221500.json`).
Restore from the PRESETS page's **trash (n) ▸** popup — back into that
folder, the next free name if the name is taken there — or copy a file
back into `<library>/<group>/[<folder>/]` under its plain name. A
`trash/` left in the shared library by an older build is listed after
this Mac's, marked old; a restore copies the file back and leaves it there — the app never writes to it or
empties it.

### The shared library

`[library] path` (plan 25) points the library at a folder of its own —
typically one in a cloud drive (Dropbox, iCloud Drive, Google Drive,
Syncthing; the app does not care which) that two people share, so a
loadable patch either of them saves shows up on the other's machine. The machine
files above stay in the home. Unset or `""` is the home, as always.
`tools/move_library.py DEST` copies an existing library into the folder
once (never over a file) and prints the two lines to add;
[SETUP.md](SETUP.md) has the steps.

- **Missing folder.** If the folder is not there at launch (a drive not
  mounted, a typo), the app never creates it and never falls back: a
  warning says so, the SYSTEM page's library line reads "NOT FOUND, saves
  are off" in red, nothing lists, and every save, delete, rename or
  restore is refused with "shared library not found at … — not saved".
  Fix the folder or the path and restart.
- **Conflict copies.** When both machines save the same loadable patch while one
  is offline, the cloud client keeps both, e.g.
  `hi-frek (Dan's conflicted copy 2026-10-14).json` with the same name
  inside. The file whose stem is the name's slug keeps the name; the other
  is listed under its file stem. Load both, keep one, delete the other.
- **History.** The cloud service keeps file versions; there is no git in
  the library (the old home-as-git switch and the repo's snapshot
  folder were removed in plan 25 — a `.git` inside a cloud folder is a
  known corruption risk).
- **iCloud / Dropbox.** Mark the folder "Keep Downloaded" / "Available
  offline": an evicted file is invisible to the app.
- **Both Macs on one library run the newest build** (row 394, the
  owner's 2026-10-25 decision). Every save is **`hyperspace.preset/10`**
  (plan 44 D3: `/9`'s eye and pose, and the hands' and clouds' looks in
  `values`, the bus cuts in `bus`, no `modules`, no `desk_template`) and
  every show **`hyperspace.project/3`**; an older build refuses them with
  "schema … is not a hyperspace.preset" (or "newer than this build")
  rather than load them and strip what it does not know on its next save.
  This build reads every older schema (`/2`–`/9`, a `/2` show) and
  migrates it on load (an old loadable patch takes the eye, the hands' and clouds'
  looks and the bus cuts its old show held). To move a whole library at
  once — **between shows, both Macs updated together, a backup first** —
  `uv run python tools/migrate_library.py` (a dry run: the meta controller's show and
  its eye, looks and cuts, the retaper, every loadable patch's round-trip picture),
  then `--apply`: it backs the library up to
  `~/Hyperspace/library-backup-<stamp>/`, measures the unmarked route
  depths along the effect tapers first (wave 0 T1, register row 561),
  writes every loadable patch — every folder down — as `/10` with the show's eye,
  looks and cuts (one pass: a library not yet at `/9` takes that step in
  the same load), and rewrites every show as `/3` (`.bak-v2-look` beside a
  `/2`, `.bak-v2-eye` beside a `/3` that still held the eye).

| Schema | What it added | Read | Written |
|---|---|---|---|
| `hyperspace.preset/2` | the loadable patch (plan 13) | migrated to `/7` on load | never |
| `/3`, `/4` | the envelopes and the sequencer (plan 31); media (plan 32) | migrated to `/7` on load | never |
| `/5`, `/6` | the free graph (plan 33); the wired frame in the new ids (plan 35) | migrated to `/7` on load | never |
| `/7` | the frame that says everything (plan 36) | as it is, the eye filled in (`graphmigrate.nine`) | never |
| `/8` | `groups` (plan 40) | as it is, the eye filled in | never |
| **`/9`** | the one orbit camera: `eye.*` in `values`, the spin's `pose` (plan 43 C2) | as it is | **every save** |

The macro candidates to audition (plan 22) are in the owner's library;
[`plans/22-macro-candidates.md`](plans/22-macro-candidates.md) says what
each macro is meant to do.

## 5. `config.toml`

Optional, in the home. Every key has a default; `hyperspace/config.py`
(`DEFAULTS`, `SCREEN`) and `hyperspace/hands/core.py` (`DEFAULTS`) are the
source. A file that does not parse keeps the defaults and shows its error
on the SYSTEM page; a value of the wrong kind is its default with a note
on stderr and the SYSTEM page — never a dead launch.

```toml
[[devices]]             # the meta controller's devices (plan 27, devices.py), one table each, in poll order
role = "apc40"          # the name rows and the SYSTEM page use; unique; no ":"
kind = "midi"           # midi · gamepad · hands · bridge · midi-out · osc · cloud
enabled = true          # false: listed as `off`, nothing opened, its adapter never imported
port = "APC40"          # …then the kind's own keys (below)

[midi]                  # the MIDI table: still read when there is no [[devices]] list
enabled = true          # false: no MIDI at all (Learn's menus still work)
# port = "APC40"        # substring of the port name; unset = the profile's ("APC40")
profile = "apc40"       # device profile: hyperspace/apc40.py, or "generic" (generic.py)
map = "midi_map.json"   # an old map, read once when bindings.json does not exist

[output]                # output 1 and the control window
overlay = false         # true allows overlay mode; false: always opaque, T does nothing
monitor = -1            # the render window's screen (and fullscreen's): a name ("MStar", "MStar #2") or an index; -1 = where it was last
control_monitor = -1    # the control window's screen: a name or an index; -1 = where it was last
fullscreen = false
on_start = false        # launch straight into overlay (needs overlay = true)
passthrough = true      # overlay: clicks go to the window underneath
bg = 0.0                # overlay: ground, 0 see-through … 1 black
alpha = 1.0             # overlay: whole-window opacity
unplug_hold_s = 3.0     # how long a window waits for its display to come back (hotplug.py)

[[output.screens]]      # optional; one table per render output, at most 4 (§14)
name = "glass"
monitor = 1
fullscreen = true
scene = true            # launch values of this output's switches
hands = true
through = false
dim = 1.0               # under 0.1 is 0.1, with a note

[gamepad]
enabled = true          # an Xbox-layout pad over GLFW; inert when absent
usb = true              # no pad in GLFW: look for a wired Xbox 360 pad over libusb

[bridge]                # the analyzer's lanes out / external lanes in (bridge.py)
enabled = false
out = "IAC"             # port substring for the lanes out ("" = none)
in = ""                 # port substring for lanes in ("" = none); never the bus `out` uses
encoding = "pitch"      # "pitch": lane i → pitch bend on channel+i; "cc14": CC pairs
channel = 0             # 0-based
cc = 16                 # cc14: first MSB controller (0–31)
rate = 100              # messages a second per lane at most (0 = every frame)
send = ["lane:*"]       # "lane:*", "lane:3", "param:<id>", in lane order — read once,
                        # into bindings.json's sink rows (§13)
in_lanes = 16

[dream]                 # the look-back's dream worker (dream.py, torch)
enabled = true          # false: torch is never imported
device = "auto"         # "auto" (MPS when there, else CPU), "mps", "cpu"
precision = "fp32"      # or "fp16"
weights_dir = ""        # "" = <home>/weights

[hands]                 # Ultraleap hands (hands/)
enabled = false         # true opens the tracker; off, `leap` is never imported
mode = "desktop"        # camera looks up; "screentop" looks down; "hmd"
dofs = ["x", "y", "z", "roll", "pitch", "yaw"]   # per hand; also grab, pinch,
                        # grab_angle, pinch_mm, pinch_index … pinch_pinky
out = "Hyperspace Hands"   # MIDI out for a DAW: port substring, else a new virtual port ("" = none);
                           # becomes the `hands-daw` midi-out entry at load (§12)
channel = 16            # 1-based
cc = 102                # left hand cc…cc+n−1, right cc+n…cc+2n−1
presence = true         # a note on/off as each hand enters / leaves
note = 120              # left hand's presence note; right is note+1
min_confidence = 0.1
calibration = "hands.json"   # relative to the home
pinch_gates = true      # the eight thumb-to-finger switches
pinch_notes = true      # each as a note on/off to the DAW
pinch_note = 100        # left index…pinky = note…note+3, right note+4…note+7
tape = ""               # a recorded hand tape to play instead of the camera

[library]
path = ""               # "" = the home; else the shared library folder (§4)
```

Rules worth knowing:

- An `[overlay]` section is the old name of `[output]`: still read,
  merged under `[output]` (which wins), with a note asking for the rename.
- A `monitor` that is not a number, or an index no connected screen has,
  is −1 with a note (but see §14 for later outputs).
- With an `[[output.screens]]` list, output 1's entry supplies `monitor`
  and `fullscreen`; the scalar ones are ignored with a note. `overlay`,
  `on_start`, `passthrough`, `bg` and `alpha` stay scalar and belong to
  output 1 alone. An unknown key in an entry is a note; entries past the
  fourth are dropped.
- `[library] path` is expanded (`~`) and a relative path is relative to
  the config's folder; anything but text is `""` with a note. A leftover
  `git` key in `[library]` is ignored with a note asking you to remove it.
- `[hands] calibration` and `tape` are relative to the config's folder.

### Media

Plan 32. Pictures, videos and live feeds go onto eight channels (`a`–`h`);
the MEDIA page is where they are picked, and
[`plans/32-media-channels.md`](plans/32-media-channels.md) is the design
as built.

- **Folders.** `<library>/media/` is the shared folder (the plan 25 cloud
  folder, so both Macs see a file dropped into it; with no `[library]
  path` there is none) and `<home>/media/` is this Mac's. Both are scanned
  every 2 s: a dropped file appears without a relaunch, a removed one is
  `missing`, a cloud placeholder is `fetching`. A file added from anywhere
  (**Add file…**) is `file:<absolute path>`; **Copy to shared** turns it
  into `shared:`. A loadable patch that names a `local:`, `file:` or live source
  this Mac lacks loads, shows black for it, and the MEDIA page's banner
  lists it.
- **Formats.** Stills: png, jpg, webp, bmp, tiff, heic. Video: mp4, mov,
  m4v, webm, mkv, avi, gif (see `media.adapters.VIDEO_EXT`).
  Files are decoded to at most 1920×1080, live feeds to 1280×720.
  There is no sound.
- **Live feeds** are `[[devices]]` entries; the factory template lists all
  three, commented: `kind = "ndi"` (optional `extra_ips = ["10.0.0.5"]` for
  a sender on another subnet; it is written to `<home>/ndi/ndi-config.v1.json`
  before `cyndilib` loads, which has not been verified against a real second
  subnet, and a change after NDI was first loaded needs a restart),
  `kind = "syphon"` and `kind = "camera"` (macOS asks for the camera on the
  first open; a refusal is `error: camera permission (System Settings ▸
  Privacy & Security ▸ Camera)`). NDI over a venue's Wi-Fi is hungry (full
  NDI ~100 Mb/s at 1080p): bring your own router.
- **Publishing.** `syphon = "<server name>"` and `ndi = "<sender name>"`
  on `[output]` or an `[[output.screens]]` entry publish that output's
  picture (a window at the render cap, `[output] render`); `window = false`
  on a later output makes it publish-only (no window). Output 1 always
  has a window. One SYSTEM line per publisher: `ndi out <name> — 60 fps,
  readback 4.0 ms`, in the warning colour with the error on a failure.
- **One Mac's output in the other's graph** (2026-11-22), from the panel,
  no config edit, no restart. On the sending Mac: MEDIA ▸ Live ▸ **Send
  output 1** — an NDI sender named `<this Mac> out 1` opens on the next
  frame (`publish.ask_ndi` → `take_ask` in `app._draw_render`); the choice
  is this Mac's own, in `<home>/publish.here.json`, and stands over
  config.toml's `ndi` at the next launch. A publish-only output keeps
  config.toml's word. On the receiving Mac: MEDIA ▸ Live ▸ **Find NDI** —
  puts a `kind = "ndi"` entry in the device list both Macs share (once),
  on for this Mac; `ndi:<other Mac> out 1` lists within a second or two.
  Pick it, click a channel's bin cell, and the channel's node on GRAPH is
  the other Mac's picture — wire it like any media. Both Macs on one
  wired router: ~100 Mb/s at 1080p.
- **The GRAPH canvas as a source** (2026-11-02). The MEDIA page's Live
  tab lists `panel:graph` without a `[[devices]]` entry: the node
  editor's view — output 1 behind it, the faded ground, the grid, the
  nodes and the cables — as a picture. Put it in a channel's bin and wire
  the channel wherever a picture goes; onto the backdrop behind the very
  canvas it shows is a one-frame echo, and meant. It is drawn by
  draw-list replay (`replay.py`): after the control window's own imgui
  render, the one draw list the page window owns (the backdrop, the
  editor and its nodes all land on it; `ImDrawList._owner_name` names it,
  `Panel.canvas_px` records it) is drawn again with the backend's program
  into `outputs.CanvasTap`, projected so the canvas rect fills the
  texture — so the details side pane (a child window's list), menus,
  popups, tooltips and the held PROJECTOR inset (the foreground list)
  are never in it. One exception is cut out by index: imgui draws a
  child window's decorations (its ground, border and scrollbar) on the
  parent's list inside `begin_child`, so the page notes the indices the
  pane's took and the replay skips them (`replay.spans`). The tap is the canvas's framebuffer size, at most
  1280 px on the long side (the projection is scaled, nothing is
  blitted), alpha set to 1 after. Cost: nothing unless a channel polls
  the source that frame (`CanvasTap.want` / `take`, as the preview's);
  then one pass over the frame's draw lists and the canvas's triangles
  drawn once more (a few thousand vertices), plus a `glFlush`. The tap
  is a small pool of textures and each grab goes into one no frame
  holds: a frame carries a lease on its texture (`outputs.Lease`,
  `MediaFrame.lease`) for exactly as long as it lives, so a channel at
  rate 0 holding the frame it showed (`channels._freeze`) holds a
  texture no later grab writes and no canvas resize frees — however
  many readers grab on beside it, each at full rate — and lets it go
  with the frame. With every reader live the pool is two textures
  written in turn; it grows by one per frame held and shrinks back. A
  grab that fails part way publishes nothing (the last frame stands),
  and a minimised window (an empty framebuffer, which the backend skips
  before scaling the clip rects) draws nothing. `media_tex` wraps the
  frame's texture as any `TEX_2D` GPU frame, one wrapper per distinct
  texture (name, size and the tap's generation of it — a texture made
  anew under a reused name is a new GL object with default sampler
  state, `MediaFrame.tex_gen`) shared by every channel, so a name that
  changes every frame costs no GL object. Off the GRAPH page the last
  frame holds 1 s, then the channel reads black and the source says
  `off page` (read from the panel's own `canvas_px`; its row on MEDIA
  says why — being on MEDIA is one such time; `lost` is for a page that
  draws and a tap that gets nothing, a minimised window); back on the
  page it is `ready` on the first frame. `replay.py` checks the
  backend's private names it replays with when imported (uv.lock pins
  imgui_bundle).
- **Dependencies** (all in the default install, imported only when a
  source opens): `av` (PyAV, bundles FFmpeg), `pillow-heif`,
  `syphon-python[opengl]` and `pyobjc-framework-avfoundation` (macOS
  only), `cyndilib` (its macOS wheel carries `libndi`; check the NDI SDK's
  licence before shipping a build). A live kind whose library is missing
  says so in its status (`cyndilib not installed`) instead of raising.
- **Both Macs on the newest build** (row 394): every loadable patch saves
  `hyperspace.preset/6` — the free graph (plan 33), feedback (plan 34),
  the wired frame and its renamed node ids (plan 35) and the media section
  (plan 32) all in it — and an older build refuses it by the ladder's
  words. See "Presets and the wired frame" in §2. A pre-plan-32 loadable patch's
  `view.bmp_*` values are dropped on load with a note
  (`bitmap file <path> is no longer read: put it on a media channel`); put
  the picture on a channel instead. The APC40's knob 7 still moves the faces'
  media opacity.

### The device list

**Since wave 5 CT1 the list lives in `<library>/devices.json`, shared by both Macs,
and is set from the player board: a new controller waits in the tray until it's
dragged to a player. On or off is each Mac's, in `<home>/devices.here.json`, by a chip on
the same board. What follows is the seed, read once per Mac and then not at all; RT1
retires it. `devicelist.py` has the rules.**

Every input and output is a `[[devices]]` entry (plan 27). Without a
list, nothing changes: the four device tables above — `[gamepad]`,
`[midi]`, `[hands]`, `[bridge]`, with their defaults — become the
equivalent entries at load, in that order, as roles `pad`, `apc40` (the
MIDI profile's name), `leap` and `bridge` (`config._translate`), with
**one note per table the file holds** ("config: [midi] is now a
[[devices]] entry (role = 'apc40', kind = 'midi') — see config.py"),
on stderr and the SYSTEM page, until the file is renamed. With a list,
the list says, and each of those tables left in the file is ignored
with a note ("config: [[devices]] is listed, so [midi] is ignored — its
midi entry says"). The first entry of each of those kinds is folded back
into its table (`cfg["midi"]`, `cfg["hands"]`, …), so code that still
reads them reads the entry. `[dream]` stays a table: it is a worker, not
a device. Today's meta controller as a list (this exact block equals the old tables,
`tests/test_devices.py::test_todays_meta_as_a_devices_list_equals_the_old_tables`):

```toml
[[devices]]
role = "pad"
kind = "gamepad"

[[devices]]
role = "apc40"
kind = "midi"
port = "APC40"

[[devices]]
role = "leap"
kind = "hands"
enabled = false

[[devices]]
role = "bridge"
kind = "bridge"
enabled = false
```

Every entry has `role` (required, unique, no `:`), `kind` (required)
and `enabled` (true unless false; anything else is true with a note), and
then its kind's own keys, each defaulting as the old table does
(`config._kind_defaults`) — except `osc` and `cloud`, which have no old
table: their defaults live in `osc.py` (`DEFAULT_HOST`, `DEFAULT_PORT`,
`TIMEOUT_S`, `Layout`) and `devices.CloudDevice`, and config passes their
keys through unchecked:

| Kind | Its keys (defaults) |
|---|---|
| `midi` | `port` (a substring; required for `generic`), `profile` (`"apc40"` or `"generic"`), `map` |
| `gamepad` | `usb` (`true`; the one USB reader is lent to the first `usb = true` pad with no GLFW joystick), `joystick` (none: the next free GLFW joystick; `0`–`15` pins that index — anything else is a note and dropped) |
| `hands` | the whole `[hands]` table (`hands/core.py` `DEFAULTS`); a relative `calibration` or `tape` is the config's folder's |
| `bridge` | `out` (`"IAC"`), `in` (`""`), `encoding` (`"pitch"`), `channel` (0), `cc` (16), `rate` (100), `send` (`["lane:*"]`, read once into sink rows, §13), `in_lanes` (16) |
| `midi-out` | `port` (required), `virtual` (`true`: make a virtual port of that name when none matches), `carries` (a hands role whose DAW messages it sends), `encoding`, `channel`, `cc`, `rate` (its sink rows' wire, as the bridge's; `config.MIDI_OUT`) |
| `osc` | `host` (`"0.0.0.0"`), `port` (9000), `axes` (OSC addresses, `["/x", "/y"]`; none by default), `hits` (addresses; none), `rest` (a number, or a table per address; 0), `range` (`[0, 1]`), `timeout` (5 s), `hold` (`true`) — checked by `osc.Layout` when the device opens |
| `cloud` | `file` (required; relative to the home), `rate` (the file's), `loop` (`true`) |

A missing or bad `role`, a role listed twice, or no `kind` drops the
entry with a note; an unknown kind is kept as an `error: unknown kind
'x'` line. A kind's keys are checked when the device opens: a bad value
is an `error: …` line on SYSTEM and one note, never a dead launch.
**`[hands] out`** — on the old table or on a hands entry — becomes a
`midi-out` entry right after the first enabled hands entry (`role =
"hands-daw"`, `port` = the old `out`, `carries` = the hands' role),
unless the list already has a `midi-out` carrying that role; one note
only when the file wrote `out` itself (`config._daw`).

**The list is watched.** Every 30 frames (`devices.WATCH_FRAMES`) the
registry looks at `config.toml`'s mtime; when it moved it re-reads the
device list only (`config.read_devices`; nothing else in the file is
re-applied). A parse error or an entry that would be dropped is one note
— "config: [[devices]] not applied — … — the old list stands" — and
nothing changes; otherwise an unchanged entry keeps its device, a
changed one is closed and opened again ("devices: apc40 changed —
reopened"), a new one opens ("added"), one that left closes ("removed").
Everything else in `config.toml` still needs a relaunch.

**A device that fails** to open (a missing tape or recording, a busy UDP
port, a bad key) is an `error: …` line and one note, tried again every
2 s five times, then every 10 s, and comes up with no relaunch; one whose
hardware is simply absent is `lost` and looks for it itself. A device
that raises on a frame shows the error on its line and the hot-reload
toast; the frame and every other device go on. The registry claims
(scheme, role), not scheme (plan 27 B6): **two pads** both open — the
first enabled `gamepad` entry is the primary (its rows unqualified,
`pad:A`, `axis:LX`), each later one publishes under its role
(`pad@p2:A`, `axis@p2:LX`) — but two enabled entries of a kind that
cannot qualify are not: a second hands device is `error: feeds 'hand',
which leap already feeds — not opened` (two Leaps are plan 29's). Each
pad reads its own controller: the next present GLFW joystick no other
pad has taken, in list order, or the entry's `joystick = n`; one whose
joystick leaves is `lost` and takes the next free one that appears (a
pinned one waits for its index; two entries pinned to one index: the
second is dropped with a note). **The libusb reader is one, lent, not
owned** (`gamepad.Claims.lend`): each poll it goes to the pad holding it
while that pad has `usb` on and no GLFW joystick (sticky), else to the
first `usb = true` pad in list order with no GLFW joystick; a pad that
finds a GLFW joystick hands it back that poll. So the Bluetooth pad
plus the wired Afterglow work with both entries at the default `usb =
true`: the Bluetooth pad's line says `glfw 0  ·  usb: lent to p2`. The
reader closes when the last pad that could borrow it closes.

**A recorded point cloud** (`kind = "cloud"`, `file =
"clouds/knot.npz"`): a `devices.write_clouds` file (version-1 `.npz`:
`rate`, ragged `offsets`, `points`, optional `colors`) played at its own
rate against the frame clock (`loop = false` holds the last frame). It
publishes a `devices.PointCloud` — read-only N×3 float32 points, `t`, a
counting `frame`, `bounds`, optional colours — on the registry as
`cloud:<role>` (`DeviceRegistry.clouds`), never through the router;
the renderer's point-cloud node draws it in the scene (§2, "The point
cloud").
`tools/cloud_fixture.py`
writes the test fixture `tests/fixtures/clouds/knot.npz`.

## 6. The control window

The panel is built to be read from a few feet back in a dark room. It
is GRAPH, always drawn, and a side pane that shows one view at a time at
its full height (plan 49, then 2026-11-07: `ui_pane.SECTIONS`): the
selection, or one section. A row of chips over the body brings each up —
the selection and the six sections no node leads to, then a **sections**
chip whose menu holds the other eleven — and a chip shows a red dirty dot
where its group has moved off its loaded patch. `ui.page` is the view, by
index into `ui.PAGE_KEYS` (GRAPH's slot the selection), so ⌘[ / ⌘] step
back and forward through every view, the selection's with the node it showed; a section scrolls in its own body
(2372 × 900 is the control size, `app.CONTROL_SIZE`).
The window is two 4:3 panes: the panel opens at `ui.panel_w`, leaving
the desk diagram left of it a 4:3 slice of the height and the panel
the rest (never under `ui.PANEL_W`, 540). On a screen narrower than
that the window opens as wide as the screen (`placement.default_rect`),
the panel at 540 and the desk takes what is left.

| Page | What is on it |
|---|---|
| OUTPUT | The master dim; one block per render output (scene / hands / through ticks, its dim, what it shows in words); the screen and fullscreen of output 1; overlay and its click-through, ground and opacity (greyed, with the reason, unless `[output] overlay = true`). |
| VIEW | The cell-count readout and shape name, the shape, the six rotation planes, points / lines / rotate / faces, brightness, speed, 4D depth, instances (0–4096) with Fit beside it and, above one copy, the field rows: layout, motion, amp, rate; spacing, and a lattice's field depth; the six plane rates. |
| FACES | Faces, cut-through and the pattern mix; every pattern as a chip with a live swatch; the pattern on show and its line, ‹ ›; the eight pattern inputs by name, each with what it does on this pattern and what drives it (below). |
| BITMAP | A bitmap textured onto the faces: file, opacity, scale, mode. |
| CAMERA | Zoom (0.005–200×, log, so 1× sits at the knob's noon — far enough out to frame a field of thousands), yaw, pitch, pan, reset. |
| LOOKBACK | The look-back switch and three sections: ECHOES, DREAM, BOTH (§2). |
| FX | The effect stack (§2). |
| AUDIO | Listen to mic / Listen to video sound (the media mix, plan 45 V3; while on, a line under it says off air reacts, row 790) / Load track / Stop, the device and **rescan**, the transport, the master faders (gain, dynamics, trim). |
| ANALYZER | Under its head, ANALYZER TUNING: the analyzer's scene and Reset all, the meters, the band editor (spectrogram with the bands over it, the selected band's strip). |
| ROUTING | One page over the loaded preset: a pointer to GRAPH (where the routes and the modifiers are edited since plan 28 N7), desk rows, macros, the meta controller's MIDI rows read-only, the sinks, and a filter (§9). |
| GRAPH | Both graphs on one canvas — devices, the analyzer, LFOs, modifiers, macros, params under their render nodes, the render graph, the outputs — laid out in titled areas by concern, every node collapsed by default, one wire a node pair, the idle macros off the canvas; the routes and the modifiers are edited here (below). |
| LFO | The tap-tempo clock and the LFOs (four by default, up to 16: `+ lfo`, `×`; above four all but the open strip fold to a line; plan 31). |
| SEQ | The step sequencer (plan 31, `ui_seq.py`): run · span · restart, length and swing; the 5 × 8 grid in the APC40's LED colours (the playhead's column in red, columns past the length dimmed); each lane's select, mute and envelope; a strip per envelope, one open, `+ env` for extras. |
| HANDS | The tracker, the box, the axes and their setup, feel and calibration, the ghost hands (§12). |
| PRESETS | The preset strip (◀ name ● ▶ · new · save · as…), every loadable patch as a list filling the page (click loads; rename, ×), the trash at its foot, your patches under **patches** (rename and ×; a click spawns nothing — spawn is GRAPH's, plan 40), and one line for the show: its name ●, open ▾, save, as…, new (§10). |
| SYSTEM | Cheat sheet and desk-diagram switches, Restart process, hot reload status, the library path, config errors and notes, the dream worker's state, the stall log's line; **devices**: one line per `[[devices]]` entry — `role · kind · status · n sources · last` (MIDI: the port, its binding count, the last message; the pad's road and its GLFW joystick (`glfw 1`, plan 27 B6); the hands' tracker; a sink's `n sinks`, port and what it sent), `error:` lines in the warning colour; **midi**: knob smoothing, the desk log, the learn line; **gamepad**: the sticks' feel (a spring's loadable patch beside it: snappy, smooth, bouncy, wobbly, lazy or custom, each drawn as its curve in the list), its knobs — attack and release, or a spring's perceptual duration and bounce — and beside them the feel's shape (how it carries a jump, a picture of the knobs) over the feel working live: the stick that moved most lately, as read (dim) and after the feel (white), over the last few seconds (`ui_feel.py`). |

**The FACES page** (`ui_patterns.py`), top to bottom:

- **Faces**, **Cut-through** and the pattern **mix**.
- **The patterns**: a chip per pattern, four to a row, each with a small
  live swatch of that pattern on the inputs as they are now; the one on
  show is solid red. Hover: the pattern's one line. Click: show it (one
  undo step). Right-click: `view.pattern`'s menu, to learn a knob that
  steps the patterns. The renderer draws the swatches, one a frame, only
  while the page is open (`Renderer.want_swatches`).
- **The pattern on show**: its name and its line, ‹ › at the right (round
  the ends). While `patterns.glsl` does not compile the line is the GLSL
  error (in full on hover; the last good version keeps drawing); while
  Faces is off it is "Faces is off" and a **faces on** chip.
- **INPUTS · <PATTERN>** with **all neutral** (every input back to 1.0, one
  undo step), and the pattern group's preset strip.
- **Eight inputs, two lines each.** First: the name, what it does on this
  pattern, and at the right what drives it — "SUB pushes +0.35", "K3 sets
  it", "macro.4 sets its base", "(off)" — a link to ROUTING filtered to
  that input. An input nothing drives offers **+ SUB** … **+ AIR**
  (inputs 0–5), **+ LFO 1** (HUE) or **+ LFO 2** (SPREAD): a click adds a
  push route at the factory depth into the loaded patch and stays on
  FACES; ⌘Z takes it back. Second: the slider (`base → effective` while
  driven, a white bar at the effective value) and a **1** chip back to
  neutral. On FLAT every row reads "FLAT reads no input", dimmed but
  live.
- A faint last line: "right-click an input: learn a knob or a hand".

Its fit at the control size is held by
`tests/test_ui_patterns.py::test_the_page_fits_with_every_row_driven_and_flat_or_the_longest_mode`,
in the bundled fonts' metrics, which are the Mac's too (§16).

**The GRAPH page** (`ui_graph.py` over the model `graphview.py`, plan
28; `imgui_bundle.imgui_node_editor`, its settings file off). One canvas
for the modulation and the render graph, rebuilt from the live table,
registry, Router, device registry and render graph whenever one changes
(`graphview.key`), its readings refreshed each frame. ROUTING and GRAPH
show one table: GRAPH edits the routes and the modifiers, ROUTING keeps
the desk, the macros, the meta controller's rows and the sinks until it is
retired (plan 28 N7, the owner's decision of 2026-10-20).

- **Collapsed by default** (N7). Every node starts collapsed: its title
  and at most five short lines (`graphview.summary`: "137 ports · 97
  patched", its loudest patched port "> right y 0.83", its layer, "51
  params · 32 patched", a modifier's kind and output, a macro's knob), no
  row per port, an ``in`` stub at the left of its title and an ``out``
  stub at its right. Its **+** expands it (N2's ports: **patched only**
  in the head's canvas menu and the node's own **all ports / patched only** chip within;
  its port groups fold); **−** collapses it; that menu's **expand all** /
  **collapse all** does every node. Which nodes are expanded is UI state
  only (not in the loadable patch or the show; every node collapsed at launch).
- **One wire a node pair** (N7). While either end is collapsed, every
  value and trigger cable from one node to another is one wire
  (`graphview.VBundle`, `graphview.wiring`) from stub to stub: coloured
  by what it carries (trigger only when all are), 2.5 px plus 0.5 px a
  cable up to 7 px, faint while every cable is dormant. Hover: "<n>
  cables: <source port> → <param>, …" (ten, then "+ k more"). Selected,
  the side pane lists its rows (each route as ROUTING's row); Delete is
  refused: "expand a node to edit its cables". Both ends expanded, the
  real cables. Render cables stay one each, ending on a collapsed node's
  stub. On party-trip at 960 × 900: 64 wires for 238 cables, 1.27 ms.
- **Patching a collapsed node** (N7): drag a cable onto its stub; let go
  and pick one of its ports from the menu (only what `Edit.refusal` lets
  through), and it lands through `Edit.connect` as any drag. Right-click
  a node: expand / collapse and **learn ▸** its params, by group.

- **By concern** (N9, the owner's decision of 2026-10-20). The auto
  layout lays the canvas in five areas, left to right, each titled
  faintly on the canvas behind its boxes (30 canvas units, kept 18 px on
  screen zoomed out, no wider than the area): **CONTROLLERS** (devices,
  keys, placeholders, a desk template), **AUDIO** (the analyzer and the
  band, tempo, master, audio and band-scene params; **OTHER** — the
  loadable patch, ui and desk params, the missing ones — under it in its
  column), **MODULATION** (LFOs, modifiers, macros), **GEOMETRY** (the
  shape, the hands, a cloud, the eye, and the scene, cover and hands'
  layer that draw them) and **SHADERS** (capture, history, effects,
  composites, outputs last), the render nodes by their depth within
  theirs and every other area by its own depth (an LFO or macro fed by
  nothing first, a modifier one past what feeds it), the shaders' chain
  wrapped in rows of four — so every wire runs left to right but a row's
  return. One table, `graphview.AREA`. The head's areas menu
  (**CONTROLLERS · AUDIO · MODULATION · GEOMETRY · SHADERS**) and a click
  on a canvas title frame that area. A title stays 18 px on screen
  zoomed out, never under 12 px, a short word (CTRL, MOD …) when the
  long one will not fit before the next. A node with nothing in
  and nothing out (`graphview.is_idle`: a macro with no label and no
  subscriber, an LFO or a group node no cable reaches, a lost or off
  device, an effect switched off that no cable reaches — the chain then
  shows a half-faint through wire over it, which Delete only explains;
  never a modifier, the analyzer or another render node) is not drawn: its
  area shows one small box ("8 idle macros · 3 idle LFOs") whose **+**
  draws them under it to patch one; the picker still offers every idle
  macro. The head counts "31 nodes (22 idle)" on party-trip.
- **Nodes**, left to right: each listed device by role — the APC40 as
  *apc40* (every control, the invariant ones first) and *apc40 (SHIFT)*
  (the global layer's, faint unless SHIFT is latched), the hands folded
  as axes, pinches, grab, presence, dance; a device the meta controller lacks a grey
  placeholder named by role, its cables waiting; a loadable patch's desk template
  one collapsed node (**+** opens it); the keys; the analyzer (a port per
  band); each LFO (its knobs as input ports); the modifiers; the macros
  (bus nodes); a node per param group no render node owns (`tempo`,
  `master` …); the render nodes with their params as input ports
  (`graphview.OWNERS`: `view` / `rot` / `pattern` on `shape`, `fx.acid.*`
  on `acid`, `dream.*` on `history`, `camera.*` on `eye`); the outputs.
- **Ports and cables.** A param has a round `mod` stub (one performer: a
  route's solid cable) and a square `base` stub (the setters: desk, pad
  and key rows, faint; a macro's base subscriber), and a `depth` stub
  while a route lands on it. Render cables join typed image / geometry /
  mask ports. Colour by kind, thickness by reading, faint when dormant.
  Hover: from → to, the reading, the depth, the `scale` and the gate; a
  cable a loop keeps off says so.
- **The head** (row 1160): the deck row; **patches**; the **areas** menu; the **canvas**
  menu (**expand all** / **collapse all**, **patched only**, **patch only**,
  **output behind**, tint cables, gpu cost — its chip's words are what is on);
  **Turbo Tidy** — every node collapsed, the idle lines shut, every position
  forgotten (one undo step), laid out again in the areas and the canvas
  framed on them; it says "laid out 31 nodes in 6 areas, every one
  collapsed · 22 idle off the canvas", or "already tidy" — and,
  only while something is selected on a page narrower than 720 px,
  **details beside** / **details below** (where the selection's pane
  goes; CONTROLS at 540 px puts it under the canvas, a page 720 px wide
  beside); then the counts (nodes, wires drawn, cables, live) and the
  last edit's or refusal's words.
- **Selection**: a route shows its ROUTING row, a bundle its rows, an
  effect's node its FX strip, a modifier's node the MODIFIERS strip's
  editor for it, stacked (`ui_routing.modifier_block`: inputs, params,
  live output, × remove).
- **Editing the modulation.** Drag a source onto a `mod` stub: the route
  a Learn would make (push or position, `learn.row_for`), Replace / Keep
  if the param is taken. A desk control onto a `base` stub: a desk learn
  (a patch-layer row); a pad button: the pad learn's meta row. A
  macro onto `base` or a `depth` stub: a subscriber. A lane onto a
  modifier's `in`: its input. Drag from a patched input pin to another
  input pin to move a cable's end. Refused in words on the head: "a hand
  sets no base; aim at mod", "a macro sets a base or scales a depth; aim
  at base or a depth stub", "keys are the session's rows: map them on
  ROUTING", a SHIFT-node port into `base`. A free modifier let go over a
  cable is inserted into it (or a cable's right-click **insert ▸**).
- **Editing the render graph**: an image cable between two ports is a
  wire in the loadable patch (§2), red with the file's words while it is wrong;
  a geometry cable from a hands node into the scene or layer sets its
  `into`.
- **Right-click**: on a `mod` stub, the param menu's Learn items (Learn
  desk, hand ▸, pad, a role, sink) — the completed row is a cable next
  frame; on a cable, insert, **starters ▸** (a picture cable: tracers,
  tracers + dream, dream on a picture and, wave 0 E1, **feedback** — a
  delay loop with a blend spliced onto it, a `fade` at
  `graphview.FEEDBACK_LEVEL` its decay, many allowed) and delete; on a
  node, delete (a modifier, a macro, an extra effect / hands node /
  composite), `draw solid` / `draw lines`, `laid over` / `add` / `depth`,
  and on a picture node **add feedback after** (the loop on the cable out
  of it, laid under the node's box; a submenu per port when it feeds
  several, disabled with why when it feeds nothing:
  `ui_graph.add_feedback_after`, `node_below`); on the canvas, the picker:
  **modifier ▸** a kind, **effect ▸** a file, **hands**, **composite**,
  **macro ▸** an idle one. Delete takes the selection: a meta row's
  cable and the meta controller's nodes are refused in words; a default render cable
  too. Every edit is one undo step and dirties the loadable patch.
- **Positions**: where a node is dropped is saved — in the loadable patch's
  `layout` for the look's nodes (modifiers, macros, render nodes,
  patch groups, the template), in the show's for the meta controller's
  (devices, the analyzer, LFOs, outputs, shared meta groups); an unplaced
  node takes its column by kind (a collapsed node its lines' height).
  SYSTEM shows `graph draw: X ms median (N nodes, M cables)` (1.27 ms on
  party-trip at 960 × 900, collapsed; 2.66 ms with every node expanded;
  N2's page drew 2.3–2.8 ms).
- **The editor context** is held on the panel (a hot reload of
  `ui_graph` keeps it) and destroyed on quit and ⌘R before imgui; no
  `NodeEditor.json` is written.

**Groups and patches** (plan 40; `graphview.VGroup`, `ui_graph._group_node`,
`_region`, `_group_side`; `patches.py`; register rows 501–536).

- **Group.** With two or more nodes selected, the canvas's and a node's
  right-click menu offer **group N nodes** (`Edit.group`, one undo step).
  What a group may hold is `patches.select`'s rule, the same one a lift
  uses: effects, composites, switches, delays, resizes, copies, extra
  hands, mattes, cuts, segments, modifiers, LFO and envelope voices,
  macros — never the frame's singletons, an output, the camera, a cloud, a
  media channel or the sequencer, each refused in words on the head
  ("scene is the frame's; left out"). A node in another group moves, said;
  a group never holds a group. The group is `group.<n>` (one past the
  highest), named "group n", saved in the loadable patch's `groups` (`/8`).
- **Folded** (the default, D4): one node at its members' top-left with no
  position of its own — its name, "group · n nodes · from <patch>", its
  status line (`devices.want_words` over the rows on its members:
  "waits for apc40 (lost): K1"), plan 37's thumbnail of its last picture
  outlet, then its pins: one typed pin per picture cable crossing in or
  out, an out pin per member lane leaving, one row per member param a meta controller
  row or crossing route lands on and per member modifier input read from
  outside (`VGroup.ports`, `ends`, `real`). Its internal cables are not
  drawn — **the one sanctioned exception to "no hidden edges"**; every
  crossing cable is re-ended at a pin, so folded drawn + hidden = open =
  ungrouped (`graphview.wiring(folded=)`). A drag onto a pin lands on the
  member's pin behind it (`real_pin`); a drop on the plain stub is refused
  in words. The head's "N hidden" counts folded members.
- **Open** (`+`; `−` folds; both one undo step and a loadable patch edit): the
  members at their own positions inside a tinted region drawn under them
  on the canvas's draw list, its title an editor node over the band so it
  can be dragged (the members follow live, `_place_groups`; one step on
  release). A member dropped wholly outside the region it had leaves the
  group; several dropped out together are one step; the last to leave
  removes the group. A member deleted while grouped leaves the list at the
  next save (`LoadedPatch.live_groups`).
- **The group's menu**: open / fold, rename… (the side pane's name field),
  **save as patch…**, **update patch** (a group spawned from one), ungroup
  (`Edit.ungroup`: the list goes, every node and cable stays). Delete on a
  group node is refused in words.
- **The side pane** of a selected group: the name, its provenance, the
  status, a chip per member (a click opens the group and selects it), the
  boundary in words, the rows kept by the loadable patch, and the chips **wire as
  saved** (a spawned group with open pins; free ports only, refused in
  words otherwise, one step), **save as patch…** and **update patch**,
  with the name / note form.
- **The browser**: **patches**, GRAPH's head's first chip after the hold
  chips, opens the list (every patch, by name), each
  line its name, note and boundary in words ("in: picture · out: picture ·
  wants: K1, right hand y"); a click spawns at the canvas's centre, and
  the canvas's right-click picker has **spawn ▸** at the click. A line
  dragged out of the list lights the nearest picture cable it can splice
  into (one inlet and one outlet of the cable's type; the section's cables,
  not the meta controller's bus), and letting go splices it in (`Edit.splice`). The
  list is re-read when the library's poll hands back a new listing.
- **Spawn** (`ui_graph.spawn` → `patches.spawn` → `Edit.spawn`): fresh ids
  by the instance rule (`acid` → `acid.2`), `mod.<next>`, the banks' next
  voices (envelopes from 6), a free macro; the landing goes through the
  doors in load order as one undo step, folded, its host ports open pins
  ("in · open (was scene)") for the meta controller, the rename map on the hover
  ("spawned as acid → acid.2"). With conflicts, **the sheet** (in
  `ui_routing.modal`, ahead of Replace / Keep): one row per conflict, each
  on the patch to start, **keep all existing** / **take all**, the patch's
  wants, **Spawn** / **Cancel**; `Learn.hold` while it is up. A row the
  loadable patch keeps lands in the group's `kept_by_host` and is said ("K1 kept
  by the preset"). After the landing the head says what its rows wait for
  ("waits for leap (not in this rig): right hand y"). No file is written.
- **Save as patch** (`Edit.save_patch` → `patches.lift` over
  `LoadedPatch.parts()` → `Library.save_patch`): refused on a member a patch
  may not hold or on another patch's name; writes
  `<library>/patches/<slug>.json` and nothing else; sets the group's
  `patch` (one step).
- **The wants chip.** GRAPH's head and the PRESET strip show **N devices
  missing** when a device the loaded patch's rows name is lost, off or
  not in the meta controller, its hover one line per role ("apc40 (lost): K1, K2, …");
  SYSTEM lists "wanted by the preset: leap — not in this rig; 3 rows wait".
  `devices.wants` is asked once a frame for all three
  (`ui_graph.panel_wants`). The footer says a device's coming and going
  ("apc40 connected — n controls live", "apc40 lost — n controls wait").

Every page that is a registry group carries a preset strip for its
module presets — except FX since plan 40: the fx module presets are
retired, so `ui_loadable.strip` draws nothing for that group.

**Widgets.** A fader fills red from its origin to its value. A param a
performer (a hand, a band, an LFO) is driving shows its *setting* as the
handle and the effective value as a white ghost bar, and its hover names
the performer. Right-click any param, a row's label or an analyzer meter
for the menu (§9).

**The footer**, on every page: the frame rate; one message slot; `dim
40%` (or `dim black`) in the warning colour while the master dim is under
full; "· output 2 black" while an output shows nothing for another
reason; the show's name and its unsaved mark. The message slot shows the
newest line for 4 s (`ui.MESSAGE_S`): an undo's status, the library's
status and warnings ("saved TRIP 2 → F6", "F6: an empty slot"), what a
learn or unbind did, and — while nothing newer is up — an armed learn's
line or a picked desk control's line in red (a click on it cancels).

**The red banner** across the bottom of the control window names a live
render error or render stall, a render error that recovered, the
watchdog's warnings and why the dream worker is off; what is not live
stays until **dismiss**.

**The desk diagram** (`ui_desk.py`) draws the APC40 in the control
window's bottom-left, lit exactly as the device is, from the table — so
it works with no device. With the panel hidden (H, the APC40's DEVICE
ON/OFF, or the chip in the desk's header) it fills the control window.
Once it is big enough every lit control carries what it does (the
param's label, a bank pad's loadable patch name, a step's amount); bright ink is
the layer that is up, grey an invariant control.

**Click a desk control, then a param.** A left click on a control in the
diagram picks it: it is framed on the desk and on its ROUTING line, and
every page but ROUTING is dimmed and takes no input except a click on a
param, which puts the control on that param in the loaded patch (one
undo step). A pick lets go by itself after 20 s with no click
(`ui_desk.PICK_S`), or on a click on it, the desk's empty ground or the
footer line. No click maps until the mouse has moved 12 px from the click
that picked. An invariant control, or any control while SHIFT is
latched, is picked only to show its line; the header says why. With
"Learn desk" armed, a click on the diagram completes the learn as a
knob would. **While a mappable control is picked, the desk offers this
loadable patch's params** (plan 24) in a list on its empty ground under the
transport row (`ui_desk.OFFER`, which covers no control), ranked by
`learn.ranked` in four tiers — routed (a route or macro moves it), moved
(its base is off the group default), on (it belongs to an effect, the
look-back, the faces, the points or the lines, and that is on), on the
desk — never offering one the loadable patch cannot show (`learn.cannot_show`).
A chip, "all params ▾" ("all ▾" on the small desk), opens the same list
and a menu per group of the rest. A click on an item maps the control
there through `Learn.map_picked`, the same road as a click on a page.

## 7. Keys and the gamepad

Every key and pad button is a row in `bindings.json` (factory rows in
`hyperspace/bindings.default.json`), so each rebinds there; the five
loop keys — Cmd+R, ↑, ↓, Esc, Q (`app.LOOP_KEYS`) — are the app's own.

| Key | Does |
|---|---|
| ← → | previous / next shape |
| Space | pause / resume rotation |
| P / L / F | points / lines / faces |
| 1–6 | toggle planes XY XZ YZ XW YW ZW |
| ↑ ↓ | 4D depth (hold accelerates) |
| [ ] · , . | brightness down / up · speed down / up |
| M | microphone on / off |
| K · 0 | play / pause the track · restart it |
| R | reset the view and camera |
| F1–F8 · ⇧F1–F8 | load pad 1–8 · save the live state as that pad's loadable patch |
| B · ⇧B | tap tempo · the global LFO trigger |
| Cmd+Z or Ctrl+Z · with ⇧ | undo · redo |
| Home (fn ← on a laptop) | home: load the show's startup loadable patch |
| H · / or ? | hide / show the panel · the cheat sheet |
| T · G | overlay on / off (only with `[output] overlay = true`) · overlay click-through |
| Cmd+R · Esc / Q | restart · quit |

**A press fires only its own chord**: a row fires when its modifiers are
exactly the held ones that some row on that key names (`SHIFT`, `SUPER`,
`CONTROL`), so ⌘⇧Z redoes and does not also undo; a modifier no row on
the key names is ignored.

**Gamepad** (Xbox layout, Bluetooth or USB; `gamepad.py` keeps its own
button map; the factory rows in `bindings.default.json`): A faces · Y
lines · B points · X screen strokes · d-pad ↑↓ brightness, ← / → free ·
BACK, held, the base chase (`deck.chase`, plan 52) · LB / RB previous / next shape · left stick orbit, its click
resets the camera · right stick ↕ zoom, ↔ the spin of the W planes, its
click resets the 4D spin · LT / RT 4D depth out / in. START and Share, on a
pad that has one, are free; Learn pad puts anything on them. Hold-to-save
is the Edge's alone (register row 724). (2026-10-29: the walk left B / X, where a
stray thumb threw the look away; speed left the pad.)

**The pad diagram** (`ui_pad.py`) draws that, live, instead of asking
anyone to trust this table: the pad at the top of the desk's column —
the switch is on the SYSTEM page, off at every launch — every control
where it sits on the device, lit where a row maps it and, once a unit is
40 × 28 px, carrying what it does. A grey label is one of the six axes
with no route on it, where the app's own hand is (orbit, zoom, the 4D
spin, the depth); a bright one is a row of `bindings.json`. The live pad
shows through it — a held button fills red, each stick sits in its well,
each axis fills its lane — and the picture is the same with no pad
plugged in. It is read-only: the hover names the control, its param and
its source, and Learn pad (right-click a param) is still the way onto a
control.

**The pad is a device** (plan 27): a `[[devices]] kind = "gamepad"`
entry (`role = "pad"` from the old `[gamepad]` table). It finds a pad
itself every poll — GLFW first, then a wired 360 pad over libusb with
`usb = true` — so absent it is `lost`, never an error; ⌘R and quit
close it, stopping the USB reader (`Pad.close`). In the scene-setter
slot it is polled, offered to an armed **Learn pad**
(`gamepad.learn_from`), delivers its rows (`Router.pad`: the `axis`
lanes fed, with names, labels and rests from `gamepad.publish`, then the
button and d-pad rows), then runs the sticks' default camera job
(`gamepad.steer`): every stick or trigger no route names moves its
camera param through `nudge` / `scale`, through the pad's feel
(`desk.pad.*`, SYSTEM → gamepad). **Several pads** (plan 27 B6): each
`gamepad` entry is a pad device reading its own controller (§5). The
first enabled one is the primary: the factory pad rows, every row
written before B6 and the sticks' camera job are its. A second pad
(`role = "p2"`) feeds `axis@p2` and fires only `pad@p2:…` / `hat@p2:…`
rows; it starts with none and gets them from Learn pad (which completes
on whichever pad moves) or ROUTING, where its axes are listed as
`axis@p2 left stick X`; its unrouted sticks do nothing. One feel for
every pad. Its SYSTEM line names the joystick it reads (`glfw 1`).

**A phone, or any OSC sender** (plan 27, `osc.py`): one `[[devices]]
kind = "osc"` entry, no code. Its role is its scheme: `axes = ["/x",
"/y"]` are the sources `phone:x`, `phone:y` (the address without its
`/`; `/1/fader3` is `phone:1/fader3`), routable like a hand axis and
offered on ROUTING; `hits = ["/hit"]` are buttons, `phone:hit`, whose
rows act when the velocity (the message's first number, 0–1, or 1 with
none) is above 0 — `abs` lands the velocity, `momentary` holds a toggle
until a 0 comes. An axis's value is the message's first number mapped
from `range` (default `[0, 1]`) and clamped; until a message arrives it
reads nothing, so no route moves at launch. The line reads `connected`
while a message came within `timeout` (5 s), `lost` otherwise; while
lost the axes hold their values unless `hold = false`. **Learn phone**
on a param's menu takes the next fader moved a quarter of its travel (a
route) or button pressed (a meta row). The socket (UDP, `0.0.0.0:9000`
by default) is read without a thread in the scene-setter slot, at most
512 datagrams a frame; a datagram that is not OSC is counted on the line;
a port another program holds is an `error:` line, retried until it
frees. macOS asks once whether Python may accept incoming connections:
allow it. A role that is a row kind or a built-in scheme (`cc`, `pad`,
`lane`, `lfo`, `cloud`, …) is refused on open. Only a message's first
number is read; there is no OSC output yet.

**The sticks as dials** (a prototype — [`plans/28-gamepad-dial.md`](plans/28-gamepad-dial.md)).
Each stick is also read as a clock face of eight sectors, `N` straight up
then clockwise to `NW`: the angle picks the sector, the distance from
centre (0 at rest, 1 at the rim, the deadzone cut on the distance) is how
far that sector's lane reads. The lanes are `axis:L.N` … `axis:L.NW` and
`axis:R.N` … `axis:R.NW`, resting at 0, so a `push` route on one adds
nothing while the stick is let go. A route on any dial lane takes its
whole stick off the camera job. Two readings, per stick: **petal** (hard
sectors, the whole push to the one pointed into, a sticky border) and
**blend** (each lane a triangle about its own direction, so a sweep round
the rim crossfades one route into the next).

**The readings are the loadable patch's** (`pad.dial.left` / `pad.dial.right`, group
`pad`, `params.PATCH_GROUPS`; rows 729–730): saved in its `values` and put back by its
load, like its routes, since a reading changes what those routes do. **Swap dials**
(`pad.dial.swap`) trades them, an edit undo takes back. Every `Deck`'s registry holds its
own (`params.declare_dial`, in `build_registry`, so with a pad or without), and **a pad
reads the `Deck` it drives**: `PadDevice.poll` hands it that deck's `Registry.dial_modes`
through its pointer each frame. So a load on the deck off air changes nothing a pad on
air reads, and a pad moved across reads the other deck's from the next frame.
The first enabled gamepad entry's `dial_left` / `dial_right` (`[[devices]]`, or the old
`[gamepad]` table) are the launch readings (`app._dial_launch`,
`MetaRegistry.dial_launch`): where each deck starts, so the fresh values, so what a
loadable patch that names none gets. Read at launch: an edit waits for the next one, and
another pad's are said and not read.

**Where they show**: the GRAPH page's pad node. Selected, its details draw the pad's
picture, then both sticks' faces, each sector filled to how far it reads and named by its
route's param, and the two readings and the swap: the panel's deck's. A pad on the other
deck moves no face and the details say so (`Panel.pad_reads_here`). Under `DIAL_WIDE`, the
pane's width, a face has its legend under it. On the pad's picture (there and in the
floating pad window) a stick a route reads as a dial shows its eight sectors in its well,
and its X and Y read "Left dial · petal" in grey instead of the orbit they no longer
drive. SYSTEM keeps the sticks' feel, the meta controller's. The DIAL loadable patch
(`tests/corpus/presets/dial.json`; copy it into your library's `presets/`) fills both
clocks. With a Learn armed for the pad, a stick that already has a dial route learns the
sector it points into.

## 8. The APC40

Plug in an Akai APC40 (mk1) and it is found by name on launch and after
an unplug. On open it is put in Alternate Ableton Live mode (every LED
and knob ring is the host's); on close it is put back to generic mode.
The protocol, the default map (`DEFAULT_MAP`) and the glyphs are
`hyperspace/apc40.py`. `uv run python tools/midi_probe.py [port]`
echoes what a controller sends and lights an APC40, without the app.

**Glyphs** (`apc40.LAYOUT`), used on ROUTING rows, learn messages and the
diagram: K1–K8 track knobs, D1–D8 device knobs, S1–S8 track faders, SM
master fader, X crossfader, C cue knob, Gr·c the button field (rows 1–5
clip launch, 6 clip stop, 7 track select, 8 activator, 9 solo, 10
rec-arm; column 9 scene launch 1–5, STOP ALL, MASTER select), B1–B22 the
other buttons, ⇧ SHIFT. Akai's name is in each hover.

**Two layers under a latched SHIFT.** SHIFT's LED is lit while the
**global** layer (the meta controller's) is up; otherwise the **patch** layer
(the loaded patch's own desk) is up. A control the up layer does not map
is dark and does nothing. **Invariant** controls mean the same on both
layers; none of them can be learned, mapped by a click or unbound, a
loadable patch's desk row on one is dropped at load with a note, and each keeps
doing its job while a learn is armed.

| Control | Layer | Does |
|---|---|---|
| SM | invariant | master gain (the audio drive) |
| X (crossfader) | invariant | **master dim**: left black, right full |
| Clip row 1 (G1·1–8) | invariant | pads 1–8 (as F1–F8) |
| Clip rows 4–5 (G4·*, G5·*) | invariant | pads 9–16 and 17–24 |
| Clip stop 8 (G6·8) | invariant | **SAVE**: held, a bank pad's tap saves into its slot (lit while held) |
| Clip stops 1–7 (G6·1–7) | free | nothing by default (dark); Learn them for toggles |
| Scene launch 1–4 (G1·9–G4·9) | invariant | points, lines, faces, rotate (each LED the live state) |
| OVERDUB | invariant | **home** (lit while the show names a startup loadable patch) |
| QUANT | invariant | next filled pad |
| SHIFT | invariant | latch the global layer |
| TAP TEMPO · NUDGE + / − · METRONOME | invariant | tap · shift the downbeat by a hundredth of a beat · the global LFO trigger (blinks on the beat) |
| PLAY · STOP · REC · CLIP/TRACK | invariant | track play · stop · microphone · restart the track |
| Track select · solo · rec-arm (G7, G9, G10; columns 1–6) | invariant | select that band · step its transfer function · reset it |
| ◀ ▶ | invariant | previous / next band |
| STOP ALL | invariant | Reset the analyzer |
| DEVICE ON/OFF · DETAIL | invariant | panel · cheat sheet |
| MASTER select · PAN | invariant | overlay · overlay click-through |
| SEND B | both (the adapter's, not a row) | **FINE**: held, every knob moves its param a tenth as far (lit while held); let go, each knob carries on from its param. A row put on SEND B takes it over |
| D1–D8 | global | the selected band's strip: trim, contrast, transient, pre, post, attack, decay, threshold |
| K1–K5 | global | hand steadiness, response, catch, the selected axis's return, BPM (K6–K8 dark) |
| S1–S6 · S7 · S8 | global | band 1–6 post-drive · master dynamics · master trim (`apc40.SHIFT_FADERS`) |
| Clip row 2 · row 3, columns 1–3 | global | analyzer scenes 1–8 · 9–11 |
| K1–K8 | loadable patch (factory default) | brightness, speed, instances, pattern mix, field amp, field rate, bitmap opacity, zoom |
| D1–D4 | loadable patch (factory default) | 4D depth, camera yaw, camera pitch, pattern (D5–D8 dark) |
| S1–S8 | loadable patch | the loadable patch's own fader rows; **none by default**, so dark unless the loadable patch binds one |
| C (cue knob) | loadable patch | step the shape, one click a shape |
| Activator (G8), columns 1–6 | loadable patch | toggle planes ZW, XW, YW, XY, XZ, YZ |
| Row 3, columns 5–8 | loadable patch | field motion STILL, ORBIT, WAVE, RIPPLE |
| Scene launch 5 (G5·9) | loadable patch | reset view |
| ▲ ▼ | loadable patch | brightness up / down |

The patch rows above are what a fresh loadable patch starts with
(`apc40.SCENE` on D1–D4); a factory or user loadable patch with knobs of its own
replaces all eight device knobs, and a loadable patch with an empty desk has
every patch-layer control dark. D4 steps through the seventeen
patterns, which show only where faces are drawn. **The track faders are
the loadable patch's** (plan 24): a loadable patch binds them in its desk like the knobs
(`loadable.track_fader(k, target)`), nothing is inherited, and a loadable patch
that binds none leaves them dark. A loadable patch file from before plan 24 may
still carry four scene-launch toggle rows; a load drops exactly those
four without a note (`routing.TOGGLE_DESK_ROWS`), and any other loadable patch
row on an invariant control with the usual note.

**Desk templates** (plan 24). A template is a named binding set,
`<library>/desk/<slug>.json` (`{"schema": "hyperspace.desk/1", "name",
"note"?, "desk": [rows]}`), read by `Library.desk_template`; they sit
in the library, so a shared `[library] path` shares them. A loadable patch that
says `"desk_template": "<name>"` keeps only its overrides in `"desk"`: a
row replaces every template row on the same control, and `{"source": …,
"dark": true}` leaves a template control unmapped. A load expands it
(`preset.expand_desk`: the template's rows not overridden, then the
overrides); a save writes the name and the rows that differ from the
template as the load read it (`compact_desk`), so a template edited on
disk reaches every loadable patch that uses it at its next load and never turns
into overrides. A missing template is a note and the overrides alone. A
loadable patch with no `desk_template` loads and saves as before. No UI writes a
template yet; `preset.template_doc` and a text editor do.

**The coverage report.** `uv run python tools/desk_coverage.py` loads
every loadable patch in a scratch home and marks each of the patch layer's 38
controls (D1–D8, K1–K8, S1–S8 and the factory map's other patch-layer
controls) **mapped**, **dark** or **dead** — a row whose param the
loadable patch cannot show (`learn.cannot_show`: a pattern knob with the faces
off, a bitmap knob with no bitmap, an effect's knob with it off, …). It
writes [`plans/assets/24-party-fixes/desk-coverage.md`](plans/assets/24-party-fixes/desk-coverage.md);
`--check` says whether that file is stale, `--stdout` prints it, and
`--library DIR` prints a report that adds that library's loadable patches and
templates (copied, never written; the committed file is untouched). The
owner's bar for the authoring pass is at most four dark or dead per
loadable patch; today no loadable patch meets it.

**Bank pad lights** (rows 1, 4, 5): green while its loadable patch is the loaded
one, amber while its slot holds another loadable patch (velocity 5, Akai's
"yellow"; `apc40.filled_of`), dark when empty. The diagram draws amber at
half strength with the loadable patch's name.

**Save on the desk: the two-handed save** (plan 24). Hold **SAVE**
(track 8's clip stop, `apc40.SAVE`) and tap a bank pad (clip rows 1, 4
and 5), on either layer: the live state is saved as a **new** user
loadable patch named from the loaded one with the next free number (moo → moo
2; with nothing loaded, PRESET 1; it never overwrites a file), it
becomes the loaded patch and goes into
*that* pad's slot, and the show is written at once ("saved TRIP 2 →
F6", or "→ slot 10"); the pad blinks for 1.5 s (`midi.BLINK_S`). **A
filled pad takes the new loadable patch too**: the slot points at it, and the
loadable patch it named keeps its file and stays in the list, unpadded ("… (TRIP
2 is still in the preset list)"). Nothing is overwritten and nothing
goes to the trash (`library.Project.save_into`). The tap never loads the
pad; SAVE alone does nothing. SAVE is a `momentary` row on the meta controller
param `desk.save`, lit while held: it is never latched or learned, a
reconnect lets go of it, and where the owner's `bindings.json` already
holds clip stop 8 it is not added and every launch says so. **Holding an
empty bank pad** for 0.6 s (`midi.HOLD_S`) still saves into it the same
way (`Project.save_empty`); holding a filled pad just loads it. To free
a pad, right-click its slot on the PRESETS page → **free this pad
(keeps the loadable patch)**. (Until 2026-10-09 the clip-stop row was a SAVE AS
bar into the next empty slot.)

**Every load relights the whole desk** (plan 24). On a loadable patch load, and
at power-up, every control of the layout that no active row draws is
sent dark (`MidiIO._dark_desk`), not only those a row once named, so a
light another program left on goes out.

**The desk log** (SYSTEM page, under **midi**, the fold "desk log"):
the last twenty presses (`midi.DESK_LOG_SIZE`), newest first, each with
the time, the control ("G1·5 (clip 1·5)"), what it did ("Preset →
TRIP", "nothing (no row on the preset layer)", "saved into slot 15: TRIP
2", "held: nothing saved (a filled pad only loads)") and the layer it
was read on ([preset], [global], or [both] for an invariant control).
Button presses, holds that fired and two-handed saves are logged; knob
and fader moves are not. It is in memory only.

**Knobs and faders.** The track and device knobs are endless encoders:
the app sets their position with the ring's CC, so a knob continues from
its ring after a layer switch or a loadable patch load. The faders are real pots
with **soft pickup**: after a change they do nothing until moved through
the param's value. **A load lets go of every fader the new loadable patch
binds**, so each picks up from the new loadable patch; a fresh row starts from
where its fader physically is (the last value it sent), so a fader
already on the value catches on its first move. The meta controller's faders —
the crossfader, MASTER and the band strip under SHIFT — keep their catch
through a load unless the load moved their param, so they carry on from
where they are. **On a layer switch** each layered fader starts again
from where it physically is and is caught only when its param already
sits there, so a fader moved on one layer never jumps the other layer's
param (the loadable patch's on S1–S8, the band's under SHIFT). A fader not moved
since launch or a reconnect has no position, and catches only on a move
that lands on the value. A fader moved while its row is disabled, or
while an armed learn takes its messages, picks up again from where it is
(`MidiIO._passed_over`) rather than jumping. An older `bindings.json`
moves its eight invariant track-fader rows to the SHIFT layer once,
with a backup (`routing.FADER_SHIFT_ROWS`).

**Knob smoothing** (`desk.slew`, "Knob smoothing", SYSTEM page under
**midi**; off to 250 ms; the running app starts at **80 ms**,
`routing.SLEW_DEFAULT_S`, unless the show saved its own value). A knob
or fader row with op `abs` on a continuous, non-integer param glides to
each new value over that long instead of landing a detent at a time, and
comes to rest on the same detent it would have. Not smoothed: the cue
knob and every other relative row, buttons, and an `abs` row on an enum,
toggle, trigger or whole-number param. A value set meanwhile by anything
else stands and the glide stops; a loadable patch load ends every glide but a
shared meta param's; off, an unplug or a quit lands every value at once. The
setting is saved with the show, never with a loadable patch, and is on no knob.

**Reconnect.** With no desk connected the app looks for it every 2 s,
all night (`midi.RECONNECT_S`, row 791), so a desk back from any absence
is found as fast. Meanwhile its SYSTEM line reads `lost` and its rows wait; when it
comes, it gets its power-up and every light. `enabled = false` on its
entry (or `[midi] enabled = false` in the old form) stops all of it.

**Several desks** (plan 27). Each `[[devices]] kind = "midi"` entry is a
desk of its own — its `role`, its `port` and its `profile`: `apc40`, or
`generic` (`generic.py`: plain CC, note and pitch; the app sends it
nothing at all; every CC absolute with soft pickup, a note a toggle;
no layout, so its line counts 0 sources; the entry must name a `port`).
`bindings.json`'s top-level `"profile"` only says which profile its
unqualified rows were written for; the entry's profile is the desk's.
**One desk owns the unqualified rows** — every row in `bindings.json`
and in every loadable patch before plan 27 (`cc:0:48`): the first MIDI entry
whose profile is `bindings.json`'s (`apc40`), else the first MIDI entry
listed (`DeviceRegistry.midi_roles`). **Any other desk's rows carry its
role** after `@` on the kind — `cc@launch:0:21`, `note@launch:0:40`,
`pitch@launch:3` (`routing.QUALIFIER`) — and Learn desk writes that form
for you; ROUTING and the footer say "MIDI CC 21 ch1 on launch". A knob
on one desk never moves another desk's row. **SHIFT** (`desk.shift`) is
the owning desk's latch; every other desk has a layer of its own
(`Bindings.layer_of(role)`), the patch layer, and no SHIFT — so with
the APC40 on SHIFT a second desk's rows still act and a learn on it
still lands; a loadable patch load drops every desk to the patch layer; a
layer switch re-arms only that desk's faders. A desk learn replaces the
param's knob on the same desk only (one knob per param per desk). The
on-screen desk, the desk log and the panel's knob hints are the first
open MIDI desk's (`ui_desk.py` draws the APC40 only): list the APC40
first. A second APC40-profile desk gets its power-up and the lights of
its own rows but no SHIFT.

**Macros** (`macro.1`–`macro.8`) are knobs with subscribers: each
subscriber sets a param's base or scales a route's depth over its own
`from → to`. A hand on a macro moves only the depths.

## 9. Learn, Unbind and routing

The control model — the parameter registry, bases and effective values,
routes (`push` / `position`), one performer per param, the referee — is
[ARCHITECTURE.md](ARCHITECTURE.md) §3. What follows is
how it is operated.

**The right-click menu** opens on a param's widget, on a row's label and
on every analyzer meter. It lists what is bound — the loadable patch's desk rows
("K2 (track knob 2)"), each route in words ("R height pushes +0.45"), the
meta controller's rows dim — then:

- **Learn desk** — wherever a desk row can go, device plugged in or not.
  Completed only by the desk: a knob, a button, a fader, or a click on
  the diagram. The invariant controls keep working meanwhile (a fader
  moves, a bank pad loads — the learn then lands in the loadable patch just
  loaded). With SHIFT latched any other control is refused in words
  and the learn stays armed: unlatch and the same learn lands.
- **Learn hand ▸ left / right** — only with a tracker, on a param a hand
  can drive (not a setting such as `ghost.mirror`), for the sides the
  meta controller's axes have. Completed only by an axis of that hand; the other
  hand and the desk do their own jobs meanwhile.
- **Learn pad** — while a pad is connected, wherever Learn desk is: a
  button or the d-pad makes a meta row in `bindings.json` (written
  at once), a stick or a trigger a route in the loadable patch (§7).
- **Learn <role>** — on a modulatable param, for any other listed device
  that feeds (plan 27; an OSC phone: "Learn phone"): completed only by
  that device — an OSC fader moved a quarter of its travel lands a
  route, a button a meta row. What the menu offers is "desk" plus the
  devices' `wants` (`Learn.wants`).
- **Learn sink ▸** `<role>:<channel>` — on any param but a trigger, for
  every sink port the meta controller lists (`bridge:3 · pitch ch4`): sends the
  param's effective value out on that port (§13). It lands at once, as a
  meta row in `bindings.json` — no question, no undo step, no loadable patch
  dirt — and takes the port from whatever sent on it before.
- **Cancel learn** while this param is armed.
- **Unbind** — shown only when there is something to remove; a submenu
  ("desk — K2", "route — R height, LFO 1", "both") when there are both.
  Removes the loadable patch's desk rows and every route on the param, as one
  undo step; never a meta row.
- The hand rows' "Gate: … ▸" and "Route a lane here…".

**A learn writes into the loaded patch** — never `bindings.json` — and
lights its dirty dot until a save. A desk learn makes a patch-layer row;
the line says what let go ("learned view.bright ← D3 (device knob 3)
(into the preset); K1 let go"). A hand learn makes a route naming the
axis by name (`hand:right.pitch`), so a meta controller that reorders `[hands] dofs`
keeps its loadable patches; a name the meta controller lacks is dormant. What it lands as:
a tilt, or a sideways or in/out move on an axis whose "Centred" is on,
**pushes** by `hands.learn_depth` (default 0.25, 0.05–1, HANDS page,
saved with the show) — it adds to the setting and is nothing while the
hand is level; height pushes onto a range centred on zero (a rate, an
angle, a pan, hue) and is the fader (`position`) on anything else; a
toggle, list, trigger or whole-number param always gets the fader. A
learn takes that axis's other routes with it (the line says "moved
from …"; one ⌘Z puts them back). An armed learn never times out.

**The ROUTING page** is one page over the loaded preset: its head (the
loadable patch, its dirty dot, save / as…, which desk layer is up), then a
pointer line, "routes and modifiers: the GRAPH page" (a click opens
GRAPH: since plan 28 N7 the routes and the MODIFIERS strip are drawn and
edited there, ROUTING's own `_row` in GRAPH's side pane; their functions
stay in `ui_routing`; while the filter holds text its red count takes the
pointer's place), the desk with its dark controls, the macros and
their subscribers, the meta controller's MIDI rows read-only, and the **sinks**
(plan 27: each sink row with a checkbox and a ×, both writing
`bindings.json`). "Route a lane here…" adds its route and opens GRAPH. A
route's source list (its row's combo) is the analyzer's lanes, LFO 1–4,
then each listed device's sources in the `[[devices]]` order
(`Router.schemes()`; a scheme a route names is offered too). **The
filter** (on the pointer line) keeps only the lines that contain every
typed word, matched anywhere — a desk line's glyph, Akai's name and
target; a macro's id, label and subscribers; a meta controller or sink row. It is UI state:
not saved, no undo step, empty at launch, left alone by a loadable patch load;
its × and a click on a desk control clear it. A route's `scale` can only
be a shared meta param, which it only reads. No route lands on a meta controller
param at all (register row 743): the target combo does not offer one,
and the param's menu says why.

**The order the routes run in** (plan 28 N0). `Router.modulate` runs
the table as a graph (`modgraph.py`, ARCHITECTURE §2), each node after
everything it reads: the LFOs step inside it, a `scale`, a macro's depth
or an LFO knob a route moves lands before the route that reads it, so an
LFO on another LFO's depth, a macro scaling a push or a hand on a
modifier's release act **the same frame** — there is no one-frame lag.
A **loop** through no delay modifier (`lfo:0 → lfo.2.rate` and `lfo:1 →
lfo.1.depth`; an LFO pushing its own depth) keeps its last cable in table
order off: a warning line under ROUTING's head names it, `loop: lfo:0 →
lfo.2.rate → lfo:1 → lfo.1.depth → lfo:0 needs a delay — lfo:1 →
lfo.1.depth is off until it has one`; the row stays in the table (its
checkbox still on) and in the file, and the rest runs. Put a `delay`
modifier in the loop and it runs, one frame late.

**Modifiers** (plan 28 N1, `modifiers.py`): value nodes between a source
and a route, saved in the loadable patch beside its routes (never in
`bindings.json`). Each publishes a lane `mod:<n>` that a route sources
like any other.

| Kind | Inputs | Params (default) | Out |
|---|---|---|---|
| `curve` | 1 | `shape` −1…1 (0 straight; + slow to start, − fast), `invert` | value |
| `scale` | 1 | `mul` −4…4 (1), `offset` −1…1 (0), `clamp` (on) | value |
| `smooth` | 1 | `attack` 0…2 s (0.05), `release` 0…4 s (0.35), `spring` (off: a spring at ω = 1/attack) | value |
| `combine` | 2 | `how` add · mul · min · max · cross, `balance` (0.5, the crossfade) | value |
| `threshold` | 1 | `on` 0.6, `off` 0.4, `hold` 0…2 s (0.1): 1 on the rising edge for the hold | trigger (also a gate) |
| `delay` | 1 | — | last frame's input |

Their params `mod.<n>.<p>` are patch params (the `mod` group),
routable and modulatable. A modifier whose input is not live (a hand out
of the box, a device the meta controller lacks, no input picked) is **dormant**: its
lane reads absent, so a route on it lets go and the base returns.
Removing one leaves the routes on its lane, dormant; ids are one past
the highest (`mod.1`, `mod.2` …). (A desk template carried them once:
plan 44 D3 retired the templates.)

**The MODIFIERS strip** (`ui_routing.modifiers`; since plan 28 N7 not
drawn on ROUTING — a modifier is added from GRAPH's right-click picker
and edited in GRAPH's side pane, the strip's own block stacked): a
kind combo and **+ modifier**; per modifier `MOD n`, its kind, a combo
per input (the route sources and the other modifiers' lanes), its live
output ("dormant" while not live) and ×, then its params as ordinary
widgets (right-click for Learn); a smooth's block, stacked, ends in its
feel's shape and its feel working live — its input as read, its output
after the feel (`ui_feel.py`, `modifiers.smooth_motion`). Each add, remove, input picked and
param drag is an undo step. "Right hand energy, smoothed, times band 0,
into acid mix": + smooth on `hand R energy`; + combine on `mod 1 smooth`
and `0 sub`, how mul; + route from `mod 2 combine` onto `fx.acid.mix`.
On GRAPH (§6): the picker's smooth and combine, cables into their
inputs (or onto their collapsed stubs, picking the input), the combine's
how in its side pane, a cable from it onto acid's `fx.acid.mix` mod.

## 10. Loadable patches, shows and the bank

A **loadable patch** (`presets/<slug>.json`) is one whole performance moment —
a complete look (plan 43): the patch groups' values (`view rot
camera eye pattern dream fx media backdrop … lfo env seq macro pad mod`,
`params.PATCH_GROUPS`; the eye since C2), the spin's pose (`pose`,
right after `values`: the six `rot.phase.*`, `view.body` folded in — a
load sets the turn there; a file without one leaves it spinning), the
performer routes, the
desk's patch layer, the macros and the module labels — and, when it has
them, a `graph` section (§2: its nodes and, since plan 28, its `wires`),
its `modifiers` (after `routes`: one entry each, `{"id": "mod.1",
"kind": "smooth", "in": ["hand:right.energy"], "attack": 0.05,
"release": 0.6}`, its params at their bases; no `mod.*` id in `values`)
and its `layout` (last: `{"<node id>": [x, y]}` for the GRAPH page's
nodes the loadable patch holds, whole canvas units, sorted, written only for a
node dropped by hand). None of the three is written when empty, so a
loadable patch without them saves byte for byte as before, and none bumps the
schema. The show keeps the meta controller's nodes' positions in its own `layout`.
Since plan 40 a loadable patch may end with `groups` (after `layout`, one group a
line: `{"id": "group.1", "name": "acid wash", "patch": "acid-wash",
"nodes": ["render:acid.2", "mod.3"], "open": false}`, and a
`kept_by_host` list when a spawn's sheet kept rows for the loadable patch); it is
written only when a group exists (§6, "Groups and patches"). Since plan
44 D3 a loadable patch may hold `bus` (`{"cut": [{"from", "to"}, …]}`: the meta controller's
cables from All outputs into a window, or a cloud's into the scene, that
this loadable patch cuts — none is every cable standing), written only when
something is cut, in the dirty dot and the load's undo step. Every save
is `hyperspace.preset/10` (§4).
A build from before plans 28 and 30 ignores `modifiers` and `layout` with no
note and **drops them when it saves**, and opens a `graph` with wires or
placements as the default graph with a note: keep both Macs of a shared
library on the same build (register row 277). **A load replaces all of
it** — every patch param lands from the file or the value its
object was built with (plan 44 D3: never a group's `default.json`), every
route and patch-layer row is replaced, the bus cuts are the file's — and
never touches a shared meta param (`tempo hands band master scene audio
output overlay ui desk`, and `ghost.mirror`; the eye left this list in
plan 43 C2, the hands' and clouds' looks in plan 44 D3): a tapped BPM, the
hands' feel and the mirror survive any loadable patch; the ghost hands' look is
the loadable patch's. Anything a file names that it may not (a meta controller id, an unknown
id, a route onto a param that is not modulatable, a desk row on an
invariant control, a route onto a modifier the file does not hold, a
`mod.*` id in `values`, an unreadable `layout` entry) is dropped with a
note and the file is left as it is.

**One tier** (2026-10-28, the owner's: "no factory presets, nothing
hidden, nothing dim, nothing I cannot delete"). Nothing ships with the
app. Every loadable patch in the library is yours — listed, loaded, renamed and
trashed alike — and a fresh library is empty: the app starts on a blank
loadable patch (`new`) in an unsaved show. The twenty-five loadable patches the build
used to ship (TUMBLE, FACES, BIG BLUE WAVE, legacy6, seq-demo…), their
generator and the `party` / `house` shows left the app that day; the
files live on only as the golden frames' corpus (`tests/corpus/`, §16)
and nothing in the app reads them. The eleven band **scenes** are code
data (`hyperspace/scenes/band/`, §13), not loadable patches.

**Folders** (plan 48, stage 1). Make folders under `presets/` in Finder
and move loadable patches into them; the app lists every folder down (hidden ones
skipped) and names a loadable patch in one by its folder: `presets/party/trip.json`,
whose own `name` is `TRIP`, is `party/TRIP` in the list, on the strip,
on a pad and in a show's bank (a top-level loadable patch's name is bare, as
before, so every older show reads unchanged). The file keeps only its
own name; the folder is where it is. **save** writes back to the file
the loadable patch came from; **as…** writes the name you type, into its folder
if it has one (`party/NEW`, made if need be); a new loadable patch grown from
the loaded one — the two-handed save, `preset.save_new`, an empty pad's
hold — lands beside it, in its folder; **rename** keeps the folder (its
field holds the name alone). Moving a loadable patch between folders, and making
or renaming a folder, is Finder's until stage 2; a folder left empty
stays.

A **show** (`projects/<slug>.hyp.json`; the code says *project*) is the
room the loadable patches play in: the meta controller's values, the module presets of
the shared meta groups (the band layout and scene), the **pads** (the bank,
below) and a `startup` loadable patch (`hyperspace.project/3`, plan 44 D3: the bus
cuts are each loadable patch's now, §2; an old show's are handed to old loadable patches). A launch opens the show opened last (`last_show`) if
its file is there; otherwise, and on **new**, an unsaved show called
`untitled` with every pad empty, which **save** writes into the library.

**The pads** (the bank: twenty-four loadable patch names, `library.SLOTS`) are
the desk's. The APC40's clip row 1 loads pads 1–8 (F1–F8 too), clip rows
4–5 pads 9–24. ⇧F1–F8 save the live state as that pad's loadable patch
(`PRESET <n>` for an empty one); on the desk, hold **SAVE** and tap a pad,
or hold an empty pad, to save a **new** loadable patch into it (§8). QUANT and
the gamepad's B step to the next **filled** pad; a learned step or knob
on `preset.select` also skips empty ones. An empty pad or a name with no
file loads nothing and says so ("slot 13: an empty slot"). A show file
holds the bank only as far as its last filled pad, never fewer than eight
entries, and **a load never rewrites a show**. A pad change is written to
the show the moment it happens and is not an undo step. Nothing on the
panel assigns a pad: the page shows no pads (below).

**Home** — the Home key or the APC40's OVERDUB loads the show's `startup`
loadable patch, as a load like any other (one undo step, "home → moo"). A show
that names none loads nothing and says so ("home: this show names no
startup preset"). Nothing on the panel sets `startup` since 2026-10-28:
a show file keeps what it says, a new show says nothing.

**The PRESETS page** (`ui_loadable.page`), top to bottom: **the loadable patch
strip** — ◀ the loaded patch's name ● ▶ (the name is a readout; the
arrows step the list by name), **new** (a blank preset: default values,
shape → scene → All outputs, named `untitled` and dirty until saved),
**save** (over the loaded patch's file; on `untitled` it asks for a
name) and **as…**; **the list** — every loadable patch by name, case folded,
filling the page (never shorter than three rows, scrolling past the room
it has), the loaded one selected, a folder's loadable patch drawn `party / TRIP`
with the folder dim: a click loads, **rename** turns the
row into a name field, **×** sends the file to this Mac's trash; **trash (n) ▸**
at the list's foot, only while the trash holds something — every file in
it, newest first, each with **restore**, then (when the shared library
still has an old trash) one dim line saying how many of the rows are
from it, then **empty trash…**, which
asks "delete N files for good? — click again" for 4 s and empties this
Mac's only; **patches ▸**,
folded — every patch, rename and × (a patch is spawned on GRAPH, never
loaded here); **show** — one line saying what a show is ("the desk's
pads, the session, the rig's wires"), then its name ● (red while it
differs from its file), **open ▾** (your shows), **save**, **as…**,
**new**; then the library's warning, error and status lines. Nothing
drops down but **open ▾**, nothing is dim, no row is special.

**The dirty dot** (`ui.dirty_dot`) is a red disc on every strip, on
ROUTING's head and on a section's header; while there is something to save the
save chip is solid red. It compares the live state with the loaded
loadable patch or show within undo's float tolerance, so a performer's round-off
lights nothing. Nothing asks before a save.

**× and rename** work on every loadable patch. × copies the file to the trash
first and refuses the delete if it cannot (a full disk never makes a
delete unrecoverable); pads that name it keep the name, and the line says
what still points at it, so a restore makes them work again. **rename**
renames the file, the name inside and every show that names it (each
copied to the trash first; a taken name is refused). Neither is an undo
step: the trash is their net.

**Module presets** (one group each, `hyperspace.preset/1`) replace only
their group; each module's strip is on its own page (band on AUDIO,
patterns on FACES…) with its popup list, save, as… and reset — the
PRESETS page shows none of them. The analyzer's **scenes** are not module
loadable patches since 2026-10-28: they are the eleven files under
`hyperspace/scenes/band/`, read by the scene combo (§13); a band preset
you save is yours, in `band/`, and never stands in for a scene.

## 11. Undo

Cmd+Z or Ctrl+Z undoes; with ⇧, redoes (`undo.py`). The footer says what
it did ("undid Brightness 2.00× → 2.96×", "nothing to undo").

**A step** is one gesture — a slider drag, a desk knob turn, a typed
value, a toggle, a key or pad press that sets something, a mouse orbit,
an edit on ROUTING — or one replacing action: a loadable patch load by any road,
a show load or new show, home, a module preset load or reset, a learn
landing, an Unbind, a ×, Replace in the Replace / Keep prompt. Once a
frame `Undo.tick` compares a fingerprint of what the user sets; a change
opens a step that closes after **0.4 s of quiet** (`undo.SETTLE_S`), so a
slider moved within 0.4 s of a load joins the load's step. The stack
keeps 100 steps; a launch starts empty.

**Watched:** the base of every persisted param that is not an alias, a
trigger or in the `tempo` group — performance and meta controller alike, the
camera included — and the loaded patch's routes, patch layer and
macros.

**Not a step:** a performer (a hand, a band, an LFO writes an offset,
never the base); the rotation phases; the tempo (a tap is never undone);
triggers; selections and panel state (`band.select`, `Panel.fx_selected`,
`preset.select`, `desk.shift`, `ui.*`); the transport; the meta controller's output
settings (screen, fullscreen, overlay, the master dim, every
`output.N.*` switch); `bindings.json`'s meta rows; a band added,
removed or moved (a step's band strips land only on the layout they were
taken on); a save, a delete, a pad change (their net is the trash and
the show file).

**A restore** puts back only what differs, through `Param.set` and the
table's own calls: undoing one slider sets one param — no load runs, the
desk layer stays, faders keep their catch, LFOs keep their phase. Undoing
a load also puts back what the library calls loaded, so the PRESETS page
names the earlier loadable patch and **save** writes that one. A restore writes
no file. The band strips' 8-second "Reset all → Undo" is separate.

## 12. Hands

Ultraleap hands (`hyperspace/hands/`), off until the hands entry says
`enabled = true` (`[[devices]] kind = "hands"`, or the old `[hands]`
table). Each hand gives its palm's pose — six axes by default, from the
features in `hands/core.py` (`FEATURES`: x y z in mm, roll pitch yaw in
degrees, grab, pinch, grab angle, pinch distance, four thumb-to-finger
ratios) — plus eight pinch switches. Each axis is calibrated, smoothed,
shaped (dead zone, curve), enveloped (attack, decay), sprung back to a
rest value when the hand leaves and glided back onto it when it returns
(Catch). Inside the app the axes are `hand:<side>.<name>` sources for
routes; outside they go to a MIDI port for a DAW (`[hands] out`).
`uv run python tools/hands_probe.py` shows every axis live without the
app (`--calibrate 20` runs the sweep, `--solo right.pitch` sends one axis
to the DAW).

**On the device registry** (plan 27). The hands are a device:
`hands/device.py`'s `HandsDevice` owns the `HandsIO` (it and
`hands/panel.py` are the only files of the package that know the host;
`core.py`, `signal.py`, `tape.py` import nothing from it). It makes the
instrument's one call, `HandsIO.poll(dt, learn, router)`, in the
registry's feed slot — after the audio step, before the LFOs — which
reads the tracker, feeds `hand` and `hands`, completes a hand Learn and
makes the frame's DAW messages. Its SYSTEM line counts the instrument's
lanes as sources (42 with six axes a hand) and reads `connected` while
the tracker gives frames, `lost` while it connects, and the tracker's
own words otherwise (`error: no camera`, `error: service lost`) — the
Leap SDK's thread reconnects by itself. A hands entry whose `open`
fails (a missing tape) is retried on the registry's schedule. **The DAW
out is a sink**: `HandsIO` opens no MIDI port; its messages wait in
`HandsIO.outbox` and the `hands-daw` device (`kind = "midi-out"`,
derived from `out` at load, §5) carries them after `reg.apply`
(`HandsIO.carry`), looks for a lost port again on the MIDI schedule, and
on its return sends `HandsIO.resync()` first, so the DAW catches up with
where the hands are. Its line: `hands-daw · midi-out · connected · 0
sources · 0 sinks · Hyperspace Hands · leap's DAW out · cc 102 = 64
ch16`.

**The HANDS page** (`hands/panel.py`): the setup strip (a setup is every
per-axis and global hand setting, a module preset of the `hands` group);
the status (tracker, each hand — ● in the box, ◌ tracked but outside it,
○ not seen — the DAW port, the last MIDI sent); the pinch switches with
their live gaps; the box from above with a height gauge; one row per
axis (click to edit); the selected axis's transfer plot and settings
(invert, centred, dead zone, curve, attack, decay, on exit, rest,
return, bounce, MIDI out, mirror, solo); **feel & calibration** —
steadiness, response, catch, MIDI rate, hysteresis, pinch thresholds,
**Learn depth**, **calibrate 20 s**, **reset ranges**; and, under the
box, the ghost hands: the **Ghost hands** tick; while it is on,
**Opacity** and a **more ▸** chip on its line and **Style** and
**Guide** on the next. **more ▸** opens Mirror, Tethers (with a guide
on) and the ghost's notes — an error, or the unmeasured-mode note; while
there is one the chip reads **! more ▸** in the warning colour and its
hover says it. A narrower panel wraps a group onto the next line.
Beside the axis rows, a column shows the dance sources and the grab
(below) live, hollow while one reads nothing, its address and value on
hover.

**The dance sources and the grab** (plan 24, `hands/core.py`). Beside
the twelve axes, each hand publishes `hand:<side>.curl.thumb` …
`.curl.pinky` (how bent each finger is: the summed bend of its joints),
`.spread` (the index–pinky fan in the palm's plane; a fist reads 0),
`.energy` (the mean speed of the palm and the five tips, quick up and
slow down) and `.flick` (a spike to the hit's strength when the fastest
tip passes 1500 mm/s, decaying over about 0.15 s; a lane until a trigger
kind exists), and `hand:<side>.grab`, 1 while the hand is a fist (the
mean curl of the four fingers through a Schmitt gate: closes past 0.65,
opens under 0.45, 0.05 s debounce). A second scheme, `hands:`, has
`hands:gap` (the palms' distance) and `hands:twist` (the right roll less
the left, 0.5 for mirror-image hands), live only with both hands in.
Curl, spread and the grab need the skeleton; energy and flick fall back
to the palm. Every range and time constant is a constant in the `DANCE`
block of `hands/core.py`, tuned on synthetic hands. The `hand` vector is
the axes, two presence lanes, the eight pinches, then the sixteen dance
lanes, then the two grabs (40 with six axes a hand), so no older lane
index moves; `Layout` holds every index and count. The published gates
are the pinches then the two grabs. The new sources are picked on
ROUTING (source or gate combo); a hand Learn still offers only the
axes, none of them goes to the DAW port, and none has settings of its
own.

**The interaction box.** A hand counts only while its palm is inside a
box in the camera's millimetres (x across, y up, z toward the
performer), one box for both hands. A hand outside it is **absent to
everything**: its routes let go and the settings return that frame, its
switches drop, its presence note goes off, its ghost fades. A hand that
is in stays in until its palm is 15 mm past a face. The **calibrate 20 s**
sweep sets the box and every axis's range: the box is where the palms
went (2nd–98th percentile) plus 40 mm; a direction swept less than 12 cm
is left open and the note says so. The box is off during the sweep, so
calibrate with nobody else in view. **reset ranges** opens the box and
restores the default ranges. There is no other control; `hands.json`
can be edited by hand: `"box": {"x": [lo, hi], "y": [lo, hi], "z":
null}`, `null` meaning open; a pair that is not two finite numbers with
lo < hi opens that coordinate with a note.

**Ghost hands** (`ghost.py`): both tracked hands drawn over the render,
following the skeleton raw (no smoothing), a display only.

| Param | Default | Notes |
|---|---|---|
| `ghost.on` | off | modulatable |
| `ghost.alpha` | 0.6 | modulatable |
| `ghost.mirror` | off | flip left for right (a mirror or a Pepper's Ghost glass) |
| `ghost.guide` | OFF | OFF · BESIDE · ON HAND: per hand, a ball per axis, an arc per rotation, the pinch beads and a grab ring; what a route reads is bright, the rest grey |
| `ghost.tethers` | off | with a guide: a line from each routed mark to a label naming the params it drives |
| `ghost.style` | HANDS | HANDS (capsules), JOINTS (beads), PALMS (an orb that swells as the hand opens, a ring, a spoke), CAGE (a wire octahedron), MARIONETTE (fingertips on strings from a bar) |

All six are in the `ghost` group, a patch group since plan 44 D3:
the hands' look is the loadable patch's, saved and landed with it — but for
`ghost.mirror`, a shared meta key (`params.SHARED_META_KEYS`): the room's, saved
with the show, never moved by a loadable patch. `mirror`, `guide`, `tethers` and `style` are
settings — a hand learn onto one is refused in words, and a loadable patch's
route onto one is dropped at load. The ghost hands are drawn in the
shape's camera (plan 26, §2): the eye, and the calibration in
`hands.json` — `"units": {"mm": null, "origin": null, "tilt": 32.0}`,
"from the box" by default, which fits the padded box (or, with no box,
the calibrated ranges) into a 16:9 picture of the meta controller's reference eye (the default eye, whatever the loadable patch's: plan 43 C2), seen from 32°
above; an `mm` or `origin` written there wins. `hands.json` is
`hyperspace.hands/3`; an older file is kept as `hands.json.bak-v2` before
the first rewrite. A hand leaving fades out over 0.3 s and one coming
back fades in over 0.1 s. Desktop is
the only tracking mode whose axes have been measured; with `screentop`
or `hmd` and the ghost on, the HANDS page says so (in **! more ▸**). Where the hands show
on each output, and whether the effects bend them, is §14.

**Without a camera.** `tools/hands_tape.py record <file>` keeps a few
seconds of real frames as a tape; `[hands] tape = "<path>"` (with
`enabled = true`) plays one in the app instead of the camera; `shots`,
`synth`, `styles` and `info` render, make or describe tapes. A missing
or malformed tape is a note on the SYSTEM and HANDS pages.

## 13. Audio

**Sources** (`audio.py`). Nothing captures at launch. **A capture
device**: M or *Listen to mic*; mono, 48 kHz. The device combo lists
every input; a loopback driver (BlackHole, Soundflower, anything named
"loopback") is recognised by name, pre-selected, and labelled `System ·
…` — that is how the Mac's own output is captured (SETUP). **rescan**
reads the device list again. **A file** (*Load track*; wav, mp3, flac,
ogg): played through an output stream at the track's rate, the analyser
built at that rate. Pause keeps the stream running on silence, so the
bands decay on their own time; K plays / pauses, 0 restarts. Stopping a
capture lets every lane go at once.

**The chain** (`analyzer.Analyzer`; `bands.py` holds the constants and
shapers): N bands (1–16), each a centre frequency, a Q and a weighting
curve (rect, triangular, gaussian, butterworth). Per band:

```
FFT bins → weighted power under the band's curve → dB → u (1.0 nominal)
  ├─ LEVEL: attack / decay envelope → peak / valley window + gate
  │         → upward expansion about the band's running mean   (contrast)
  └─ TRANSIENT: fast env − slow env, peak-normalised            (transient)
  → blend → harmonic coupling → soft ceiling          ← the INPUT meter (white)
  → pre-drive → soft ceiling → transfer function → post-drive → soft ceiling
                                                      ← the OUTPUT meter (red)
  → lane i
```

The chain ends at the lanes; a lane reaches a rotation plane or anything
else only as a route. Nothing hard-clamps: three soft ceilings bend from
1.25 towards 2.6. The FFT is 4096 points, Blackman window, smoothing
0.15 (the band envelopes do the smoothing). Harmonic coupling boosts a
band by its coherence with the next band up — a proxy, not true
harmonic detection. `master.dyn` scales the dynamics recovery (valley
tracker, expansion, transient path), which brings back motion a limiter
took from a brickwalled master; it runs to 4×. A meter column pinned
near the ceiling for half a second lights a blinking annunciator.

**Input trim** (`band.{i}.trim`, `master.trim`; off, then −60 to +12 dB)
is applied before the trackers and again after them, because the
window normaliser removes any static gain in front of it. **AUTO /
MANUAL** (`band.{i}.norm`, the chip on the strip): AUTO, the default, is
the reference chain, where trim is not monotonic through the useful
range; MANUAL bypasses the window, expansion and warm-up for that band,
so its level is the envelope and the trim a plain gain — at the cost of
the dynamics recovery. `uv run python tools/trim_sweep.py --manual`
prints a sweep.

**Thirteen transfer functions**: LIN SQRT SQ CUBE CURV GATE INV HOLD STAC
CHOP TREM S&H SLEW (CHOP, TREM and S&H run at fixed rates, not the
tempo clock).

**Eleven scenes**: Balanced, Kick & Sizzle, Glacial Drift, Strobe Cage,
Bass Engine, Air & Lace, Inverse World, Percussive, Tremolo Web,
Harmonic Bloom, Slow Bass / Fast Air. A scene is a band document shipped
with the code (`hyperspace/scenes/band/*.json`, `control.SCENES_DIR`),
never a library loadable patch since 2026-10-28 — a band preset you save is yours
alone. The scene combo, the APC40's scene pads and
**Reset** re-tune the bands you have from the scene; the band preset
strip loads a file whole, layout included. **Reset all** relabels to
**Undo** for 8 s.

**Faders** are integer positions on tapers that map exactly both ways
(`tapers.py`): logarithmic for gains and time constants, linear where
the quantity is already even; the tag is in each knob's tooltip.

**The tempo clock** (LFO page; B or TAP TEMPO taps, NUDGE shifts the
downbeat) drives the four LFOs. It syncs to nothing outside the app.

**The bridge** (`[[devices]] kind = "bridge"`, or the old `[bridge]`
table; `bridge.py`) sends the lanes (or any param) out as 14-bit MIDI —
pitch bend per channel, or CC pairs — rate-limited and only on change,
and turns the same messages coming in on `in` into `ext:<i>` sources for
routes, published with labels ("ext 0" …) and rests (0). Use two buses:
IAC echoes. It is one device with two halves: in the feed slot it
receives and publishes `ext`; after `reg.apply` it sends its **sink
rows** (`bridge.Sender`: quantise, change-gate, rate-limit, encode), so
what goes out is this frame's effective value. Its SYSTEM line: `bridge ·
bridge · connected · 16 sources · 2 sinks · IAC Driver Bus 1 · pitch, 16
lanes · 41 sent`.

**Sink rows** (plan 27). What a sink sends is rows in `bindings.json`
(the meta controller's: sinks are meta controller), `{"source": "param:view.bright",
"target": "bridge:6", "op": "send"}` — a source `param:<id>` (the
param's effective norm), `lane:<i>` (the lane as a route reads it) or
`lane:*` (every lane from the row's channel on), a target `<role>:<k>`
(the sink's lane k: with `encoding = "pitch"` the pitch bend on channel
`channel + k + 1`, with `cc14` the CC pair `cc + k` / `cc + k + 32`). An
explicit row wins its channel over a `lane:*`; a trigger or an unknown id
sends 0. Make one with the param menu's **Learn sink ▸**, or on ROUTING →
sinks; a sink row is never a performer, never in a loadable patch, never asks
Replace / Keep, and Unbind never removes it. **The old `send` list
becomes rows once**: the first launch an entry with a `send` list (the
bridge's default `["lane:*"]` included) is on and its role has no sink
row, the list is written into `bindings.json` (slot k → `<role>:k`;
`lane:*` takes the default layout's six channels before the next entry)
with one note — "bindings: [bridge] send is now sink rows in
bindings.json (lane:* → bridge:0, param:view.bright → bridge:6) — the
rows say from here on; edit them on ROUTING (sinks)" — and the file's
top-level `"sinks_seeded": ["bridge"]` marks it done, so rows you delete
never come back and `send` is not read again. To translate an edited
`send`, remove the role from `"sinks_seeded"`. A `midi-out` entry is a
sink alone: its own port (§12) and its own sink rows on its role.

**A video's soundtrack** (plan 45 V1; heard through the mixer since V2). A video on
a channel can decode its audio track to memory beside its picture —
**once something asks for sound** (`Soundtrack.enable()`, which V2's
play-audio toggle will call; until then no thread, no open, no read: a
window decode demuxes the video's packets too, so an unheard track would
read the whole clip for nothing). `VideoSource.audio` is a `Soundtrack`
on a thread of its own (`media-audio-<name>`), float32 stereo at 48 kHz
whatever the file (mono on both sides at −3 dB, surround downmixed),
always from the original file (a scrub proxy is MJPEG with no audio). **The media transport is the one
clock and the sound is its slave**: the soundtrack follows the same
`want(t)` the picture does and has no clock or playhead of its own; a
later PR reads it at the transport's position, so scrub, reverse and
rate will sound like tape. A track of 120 s or less is held whole (its
thread then ends); a longer one as a 120 s window around the position,
decoded into one buffer (46 MB for a two-hour film, 92 MB while a window
is re-made as the position moves; a decode the transport has left behind
is abandoned, one that fails leaves the old window and is tried again
after a 1 s move). `status` reads `fetching` whenever the transport is
outside what is held, `ready` only inside it. A file with no track
is silence, with no line in the log. `src.audio.read(at, n)` is the API
the mixer consumes: (n, 2) float32 from sample `at`, zeros where nothing
is held, never blocking. [`plans/45-video-audio.md`](plans/45-video-audio.md).

**The media mixer** (plan 45 V2, `media/mixer.py`). Tick a channel's
`audio` (`media.<c>.audio`; MEDIA, on the selected channel's source line,
or the channel node's side pane on GRAPH) and its video's sound plays at
the channel's `gain` (`media.<c>.gain`: off, then −30…+6 dB, unity at
the notch). One output stream, 48 kHz stereo, on the default output
device, opened the first time any channel's sound is on (opened again
5 s after it fails or the device goes away) and left open until quit;
unticking lets the video's samples go half a second later; SYSTEM's `media sound` line says whether it is open, how many
channels play and how many underruns PortAudio reported. Each frame the
channels hand it the playhead their transports were just stepped to, and
it reads there — it keeps no position of its own, and the audio and
display clocks are never locked, so even at rate 1 expect an occasional
click (a block repeated or skipped) until V4 reads sequentially and slews
toward the transport; at any other rate it stutters, and a hold, a `once`
clip parked at its end and reverse are silent (varispeed is V4's). Two loud channels summed clip at
full scale; the gains are there for it. The analyzer's own WAV playback
(`audio.py`) is a separate stream and untouched; the analyzer listening
to the mix is V3's.

## 14. Outputs

**A display can come and go with no restart** (`hotplug.py`, rows 813–816): which display shows what is its row's (`displays.py`), and what's below about the config is its seed. A row's target acts at once. A display gone has its window hidden at once and closed after `[output] unplug_hold_s`, and its job comes back with it.

**One output** by default: the render window, from `[output] monitor` /
`fullscreen`. **Several** from `[[output.screens]]` (§5), up to four
(`outputs.MAX_OUTPUTS`), numbered by their place in the list whether or
not they opened. Output 1 is transparent only with `[output] overlay = true`,
sets the frame's size and paces the loop (its swap waits for its screen; later
outputs' swaps do not). Later outputs are opaque, never overlay, and
their screen and fullscreen come only from the config (the OUTPUT page's
Screen and Fullscreen rows move output 1). A later output whose
`monitor`, index or name, finds no connected screen **is not opened**,
with a note ("output 2 (projector): monitor = 2, but 2 screens are
connected (0–1) — not opened"); output 1 always opens. A later output of another shape
shows the whole frame letterboxed, the hands registered on it. Each
later output is drawn from the shared textures in its own context
(`outputs.Presenter`); a failing present marks that output and the rest
go on.

**The picture depends on no display** (SC3a, rows 781–784). A hidden 64×64 window,
the *root* (`app._root_window`), holds the renderer's context and is destroyed only
at exit, last. The frame goes to `outputs.Root.frame`, an `Offscreen` at output 1's
framebuffer size, or the last known while it has no window; **every** output's window,
output 1's too, shows it through a `Presenter`. No window has MSAA. The frame's 4× is
the renderer's own framebuffers' (`render.SceneTarget`), and the number comes from
`outputs.FRAME_SAMPLES`, since an `Offscreen` would say 0
(`tests/test_root_frame.py::test_the_frame_keeps_its_msaa_with_no_multisampled_window`).
`pacing.Pacer`: the first live window in slot order has swap interval 1, the others
0, and its swap is the frame's last; with none live, no display connected, or nothing
swapped this frame, a 60 Hz timer. Under any swap a **floor**, a fixed 240 Hz on
average with a burst of 8 frames free, so a swap that doesn't wait (a locked Mac, a
window occluded from birth, a sleeping display) can't run the loop away, and a healthy
loop, however uneven its frames, never waits. It believes no display's refresh (row 782).
**A window swaps only a whole picture it was just given:** a draw or present that raises,
or a view that caught a draw's error, leaves it on its last frame, and output 1's present raising reaches `RenderWatch.failed`, the red
banner, after the others had their picture. A window closes
in this order, or a release can reach the wrong context's objects: that window current,
its presenter released, destroyed, then `Pacer.choose` between frames (SC3b, which adds
the closing at run time; `tests/test_root_frame.py`'s `close_output`). Creating one
costs 35–50 ms, once.

**Per-output switches** (`overlay.register_switches`): `output.N.scene`,
`output.N.hands`, `output.N.through` ("Hands through effects") and, with
two or more outputs or a lone entry whose `dim` is under 1,
`output.N.dim` (multiplied by the master dim). They are **meta settings**:
set from the config entry at every launch and Cmd+R (defaults scene on,
hands on, through off, dim 1), never saved, never in a loadable patch, show or
undo step; a switch flipped mid-set lasts until the restart. They can be
learned onto a desk button. What every output draws through is the
loaded patch's one camera (plan 43 C2): the window is the meta controller's, the
framing is the look's — and so (plan 44 D3) are the bus cuts: which of the
meta controller's cables from All outputs reach a window is the loaded patch's
(`LoadedPatch.bus`); a window the loadable patch wires that this rig has not open is
asked for in words (`graphview.wanted_windows`, `WINDOW_WANTED`).

| Scene | Hands | Through | The output shows |
|---|---|---|---|
| on | on | off | the scene with its effects, the hands clean on top (default) |
| on | on | on | the scene and the hands, both through the effects |
| on | off | — | the scene with its effects |
| off | on | off | the hands alone on the ground |
| off | on | on | the hands alone, through the effects |
| off | off | — | black |

"Hands shown" also needs `ghost.on` and a hand drawn this frame; with no
effect on, "through" changes nothing. The echoes and the dream do not
hold the hands unless a loadable patch's graph wires the history to the scene
with the hands (§2). With the guide on, its gauges and labels are drawn over
the hands after the effects, so they are never bent. The OUTPUT page
says in words what each output shows ("scene + hands through the
effects · 64%", "black — the scene is off and no hand shows").

**The master dim** (`output.dim`, the crossfader, the OUTPUT page's first
row) multiplies the finished frame — scene, look-back, effects and
hands — on every output: 0 black, 1 full. It is a meta setting: not
saved, not modulatable, not in any loadable patch, show or undo step, so every
launch starts at full. On an opaque ground the ground stays opaque black;
in overlay the render fades off the desktop.

**Overlay** is possible only with `[output] overlay = true`; without it
the render window is always opaque and T, MASTER select and the panel's
toggle do nothing (the OUTPUT page greys it and says why). With it, T
puts output 1 over the desktop: no frame, above everything, clearing to
see-through, clicks passing through (G or PAN takes them back);
`output.bg` and `output.alpha` set the ground and opacity. The
`overlay.*` ids are aliases of `output.*`.

**A screen by name** (`placement.match`, row 771): `monitor` and
`control_monitor`, and `monitor` on a `[[output.screens]]` entry, may
give a screen's exact whole name, case and all: "TV" does not find
"TV Samsung". Two screens of one name are two screens: "MStar #2" is the
second of them, counted left to right across the desk by the monitor's
frame rather than in the window system's order, so a replug can't swap
them. A Mac's own " (n)" isn't counted, so "DELL #2" works when it lists
"DELL (1)" and "DELL (2)". "MStar" alone on two is the first, with a note
naming both; "MStar #1" on a twin alone uses it, with a note every launch
(row 772). `placement.labels` gives the word for each screen. An index
still works. A name becomes an index once, at the launch
(`placement.settle`, `app._slots`): `Output.monitor` and `Slot.monitor`
stay indices at runtime until SC3b.

**Where windows open** (`placement.py`): a configured `monitor` /
`control_monitor` first, then `windows.json` (the last quit's
rects — always the plain window's, never a fullscreen cover), else the
render window top-left of the primary screen and the controls flush
right; two later outputs with no memory open 40 px apart. A remembered
rect is used only when enough of it is on a connected screen; otherwise
the default spot, with a note. `windows.json` is written on quit and
Cmd+R only.

## 15. Hot reload and the watchdog

**Hot reload** (`hotreload.py`). Save a module on `hotreload.MODULES`
while the app runs and live objects pick up the new code in place; a
broken save keeps the last good version and shows the error on the
SYSTEM page. `app.py`, `hotreload.py`, `offline.py` and `watchdog.py`
are cold: changing them needs Cmd+R. A changed `__init__` does not
re-run on live objects. Shaders (`patterns.glsl`, `_common.glsl`,
`shaders/fx/`) and the library's JSON files reload too. Plan 28's
modules are on the list in dependency order: `modifiers` after
`motion`, `modgraph` before `routing`, `graphview` after `osc`, `ui_graph`
before `ui`; `ui_feel`, the live feel plots, before `ui_routing`. A reload of `ui_graph` keeps the GRAPH page's editor
context (it is held on the panel, not in the module), so the page goes
on drawing with its zoom and selection. The deck (`deck.py`, plan 44
D1) is on the list after `learn`, before `midi`: a save re-classes the
live `Deck` and its objects come from `Deck.targets()`, which `main`'s
target list takes first, then the meta controller's. `Deck.build` runs once at
launch, so a change to it — or a field added to a live object — needs
Cmd+R, not a save. A reload of `media/mixer.py` keeps the
media sound playing: the live mixer is re-classed by `MediaState` and
the stream's callback reaches the new code through the class; adding
the module itself needed a restart.

A hot class adds nothing to the layout over another hot class: it declares no
`__slots__` over one, and it isn't slotless over one that declares slots, because it
would gain a `__dict__` (`__slots__ = ()` is fine). Python refuses to re-class such an
object once the base has reloaded (`object layout differs`). `DeckLibrary` and
`DeckProject` share another object's `__dict__` and must keep their own fields
out of it, so they take slots from a base in cold `hot_slots.py`. A refusal strands
nothing: every other target is re-classed and its hook runs, `error` names each
class refused with its count, and the next save tries again. `tests/test_hot_reload_app.py`
holds the rule on every real class in a hot module, and runs a save through the
real swap in the real app; `tools/drive_hot_reload.py` is how to see one, and
`tools/app_driver.py` keeps stepping across a reload (row 802).

**The watchdog** (`watchdog.py`) appends to `<home>/stall.log` a `===
<kind>` header — the time, the loaded patch, what happened — and every
thread's stack, for:

- `stall` — no frame completed for 2 s;
- `render error` — the render draw raised (the panel lives on; the
  render window holds its last frame), once per distinct error;
- `render stall` — no render output presented for 2 s while the loop
  runs (minimised, occluded, another Space…), with the window's state;
- `warning` — one output not presenting while another does, an output's
  present that raised, or a loadable patch asking for the dream with no worker;
- `stranded target` — a frame that began on an offscreen framebuffer;
- `non-finite` — a param that dropped a NaN or inf.

`kill -USR1 <pid>` dumps every thread on demand, and a stall that holds
the GIL is caught by faulthandler's timer. The SYSTEM page shows the
log's line once it has entries. Nothing in the watchdog can stop the
show: a log that will not open is kept as an error and the loop goes on.

## 16. Testing

```bash
uv run pytest -q          # the fast tier, in parallel
uv run pytest --all -q    # every tier: golden, slow, live
uv run ruff check .
```

**Last measured, 2026-11-06, at 8977705 (one line, changed only by the orchestrator, so parallel PRs don't conflict here):** `--collect-only` 6,753 fast tier and 6,976 with `--all` (`golden` 144, `slow` 44, `live` 36; one test is in two tiers); `fast-tier.sh -rs --durations=10`, `6750 passed, 3 skipped` in 133 s on a shared "Apple M3 Max"; CI's `Fast tier` step on `ubuntu-24.04`, about four minutes; `--all` not yet timed.

`fast-tier.sh` is `~/.claude/handoffs/wave4/fast-tier.sh`: `pytest -q -n 4` behind two
machine-wide slots. A bare `uv run pytest -q` (`-n auto`, sixteen workers) has not been
timed at this size, because a shared Mac doesn't run one. (The ~17 s and ~55 s this section
gave until 2026-11-06 were `-n auto` on a suite of about 3,940 tests.)

**The `--all` that the orchestrator runs records its durations.** It adds
`--durations=60` to `fast-tier.sh --all -rs`, and its summary line, wall time and slowest
list go in the merge body or the PR body, **never in a commit on the PR**: a commit moves
the head that CI just vouched for. The orchestrator updates the line above, with the date
and head, in the next docs commit that lands anyway. Plan 58 §6's "cheaper goldens" waits
on this figure, and conftest's tier tables are re-measured from the same list.

- Tiers: `golden`, `slow`, `live` and `sweep` are markers `tests/conftest.py`
  applies by name (see "Running the automated tests" in
  `TESTING-GUIDE.md`); the default run is `-n auto` without them. Run
  `--all` before a merge and after touching rendering or loadable patches.
  `sweep` (row 870) is a test that walks a whole library of content (every
  effect, knob, shape or corpus loadable patch), a soak, or a finished
  migration's old-way check: worth running while that content changes, not
  on every merge. `pytest -m sweep` runs that tier alone. A contract any PR
  can break (the watch list, the walls, the words, a registration) stays in
  the fast tier, however it is spelled.
- **The suite is audited for what it proves, not how much of it there is.**
  `.claude/workflows/test-audit.js` cuts tests that add nothing a kept test doesn't
  already prove: one Sonnet auditor per cluster of about 250 tests proposes, two skeptics
  (what each assertion checks; why the test exists) must both uphold every cut, and a cut
  lands only if `tools/suite_audit.py check` shows the cluster's surviving tests still
  reach every line of `hyperspace/` its old ones did. The facts it starts from (every
  test's tier, the docs that name it, its coverage footprint) are `tools/suite_audit.py`'s;
  its findings go in `docs/TEST-AUDIT-<yyyy-mm>.md`.
- **One tier at a time on a shared Mac** (row 589). Every xdist worker
  that imports torch holds about 1 GB, and `-n auto` is sixteen of them
  on the M3 Max: two or three `--all` runs from parallel sessions took
  the machine to 140 GB on 2026-11-01. A Claude Code session that is not the one
  merging runs the fast tier with a few workers (`-n 4`), one run at a
  time, and leaves `--all`, the goldens and `tests/test_media_live.py`
  to whoever merges.
- **A builder's last check may be CI rather than a machine slot** (row 770). Push, then
  `python3 tools/wait_green.py <pr> <head>`, plain `python3` because it is standard library
  only and `uv run`'s own failure codes would read as its codes. It waits for that head's
  newest `tests` run and exits 0 only if that run finished with success. 2: it finished
  any other way, skipped included. 3: the PR's head isn't the one given or moved during the
  wait; it is read again on every poll, since a push cancels the old head's run
  (`cancel-in-progress`). 4: no run appeared in 10 minutes. 5: still going 30 minutes after
  it appeared. 6: `gh` gave no answer, at the first read or for 5 minutes in a row, with
  `gh`'s own stderr shown. 1: bad arguments, a head under 7 characters, or `--help`. It
  only waits and it merges nothing, with two `gh` reads and no other way out
  (`tests/test_wait_green.py`). `main` has no required checks, so `gh pr merge --auto`
  merges at once: whoever merges waits first, and then merges by hand. CI is ruff, the type
  ratchet and the fast tier on Linux, so it sees no golden, no `slow`, `live` or `sweep` test
  and no Mac GL (`sweeps.yml` runs the sweeps beside it, below, and this waits for none of it). A PR
  that touches the render path, the loader or `graphmigrate` still gets the orchestrator's
  `--all`, and a builder reports "CI green at <head>" as that, not as a run of the fast tier.
- **CI is fanned out for the time between merges** (row 870). `tests.yml` runs five
  jobs at once, each on its own runner (free on a public repository; a run holds five
  of the account's twenty concurrent jobs): `lint and types` (ruff, then the ratchet's
  one real pyright run, `test_no_new_complaint_in_the_app`, which the shards deselect)
  and `fast tier 0` to `3`; then `tests`, the name a ruleset on `main` can require (the
  single job had it), green only when all five are. `tools/ci_shard.py files <i> 4` splits the test files four
  ways by the seconds CI took on each (`tests/ci_durations.json`), so the shards end
  together; a file the timings don't name counts as their median. Before its run, a
  shard collects its files in four processes (`ci_shard.py prewarm`): on a fresh
  checkout pytest rewrites the asserts of every test module it imports, and each xdist
  worker did all of it for itself, about 20 s of every start. In every run, conftest
  hands out the tests the timings name as 1 s or more first, so a long test never
  starts last with the other workers idle. The shards upload their JUnit reports on
  each push to `main`; when a shard runs long, `python3 tools/ci_shard.py durations
  junit-*.xml` rewrites the timings. `sweeps.yml` runs the `sweep` tier on a runner of
  its own when a PR touches what it walks (its `paths:`, held to conftest's list by
  `tests/test_ci_layout.py`) and after every push to `main`; it shows on the PR as its
  own check, and `wait_green.py` doesn't wait for it. `wait_green.py` polls every 5 s.
  The system libraries come from a cache keyed on their list
  (`.github/actions/setup`, which every job of both workflows runs).
- **A hung test fails by name.** pyproject's addopts carry
  `--dist load --timeout=120 --max-worker-restart=4` and its ini key
  `timeout_method = "thread"`. **Workers use the thread method, a
  serial run the signal method** (conftest's `pytest_configure`, unless
  the run names one: `--timeout-method` or `-o timeout_method=`). A test blocked inside a C call (`glfw.init()`, a
  camera, audio or HID open) never returns to Python, so a signal
  handler never runs; the thread method's watchdog dumps every
  thread's stack and `os._exit`s its whole process, which xdist
  reports as "worker 'gwN' crashed while running '<test>'". In a
  serial run (`-n0`, the debugger's mode) that would end the run with
  no summary, so there the signal method fails the test and goes on
  (a `sleep(130)` under `-n0 --timeout=5`: "1 failed, 2 passed"; with
  `--timeout-method=thread` named, the process ended with no summary).
  The slowest fast-tier test takes about 7 s (7.28 s, 2026-11-06), far under the limit.
- **The restart cap, measured** (2026-11-02, `-n 2`, one test that
  `os._exit`s and forty quick ones; "default" is xdist's own cap,
  `-n` × 4):

  | `--dist` | the crashing test | `--max-worker-restart=0` | default restarts |
  |---|---|---|---|
  | `loadgroup` | ungrouped | 1 failed, 11 passed: 29 never ran | stalled, killed after 60 s |
  | `loadgroup` | in an `xdist_group` | 1 failed, 11 passed: 29 never ran | stalled, killed after 60 s |
  | `load` | ungrouped | 1 failed, 14 passed: 26 never ran | 1 failed, 40 passed |
  | `load` | in an `xdist_group` | 1 failed, 14 passed: 26 never ran | 1 failed, 40 passed |

  With the cap a dead worker's queue is lost under either scheduler;
  without it `load` hands the queue to the replacement and `loadgroup`
  stalls (`sample` showed the replacement waiting on its channel for
  work, not in a modal, after the reopen-windows alert below was
  cleared). Under `loadgroup` (wave 1) the cap was 0: any crash ended
  the run and left the dead worker's queue unrun (an `--all` with a
  crash of `test_segment.py::test_vision_frees_each_jobs_memory` said
  "4297 passed" against 4902). **Since row 605 (2026-11-03) the
  scheduler is `load` with a cap of 4**: a crash or a hang costs its
  one test and the replacement takes the queue; a fifth ends the run
  (re-measured, `--dist load`: cap 0 "1 failed, 30 passed" at `-n 2`
  and "1 failed, 31 passed" at `-n 4`; cap 4 "1 failed, 40 passed" at
  both; six crashing tests under cap 4 at `-n 2` "6 failed, 39
  passed", the run ended, one test lost after the fifth crash). So a
  run that crashed still shows a count to compare with a clean run's,
  and a recurring hang ends it rather than stalling it.
- **What opens the real app's windows is `live`** (row 802): they take the focus on a
  Mac on every run, so it's for `--all`, which CI doesn't run. Its fast-tier
  guard has to stand alone, as `test_every_class_in_a_hot_module_can_be_re_classed_after_a_reload`
  does for `test_a_save_reaches_every_live_object_of_the_real_app`.
- **Live tests take turns, across workers and across processes.**
  `--dist load` hands a test to any worker, so nothing in xdist keeps
  two `live` tests of one run apart (the old `xdist_group("live")` only
  worked under `loadgroup`, and is gone): conftest's
  `pytest_runtest_protocol` wrapper holds an `fcntl.flock` on
  `$TMPDIR/hyperspace-tests-live-<uid>.lock` (`tests/live_lock.py`) for each
  live test's whole protocol (setup, call, teardown), for two workers of
  one run and for two runs (two sessions, two worktrees) alike. It is
  the outer wrapper (tryfirst), outside pytest-timeout's, so **the wait
  is not timed**: a test gets its 120 s after its turn comes. The holder
  writes `<run id>:<pid>` (xdist's `testrunuid`, or `pid-<n>` serially)
  into the file once it holds the lock, and clears it before letting
  go, so an empty file under a held lock is a holder that names no run
  (an older build's). A waiter waits **without bound behind a live
  worker of its own run** (that holder's own timeout bounds each turn,
  so a run never skips its own live tests), at most `live_lock.WAIT_S`
  (60 s) behind another run's holder ("another test run holds the live
  devices (<id>) past 60 s") and `live_lock.RUN_WAIT_S` (90 s) behind
  one that names no run, or names this run with a pid that is gone ("a
  test run that names no run id …"); each holder's time is counted on
  its own, and the skip happens in `pytest_runtest_setup`. A live test
  its skip / skipif marks skip, or one with a fixture wider than the
  test, takes no turn at all (an `importorskip` or a fixture's skip
  cannot be known before setup: those still queue once). The kernel
  drops the lock when a worker dies. `-m live -n 4` under `load`: "35
  passed in 39.34s" (measured with the earlier, timed wait: the longest
  22.8 s). `tests/test_live_lock.py` proves it with two processes, with
  an inner `-n 2 --dist load` run whose two live tests run one after
  the other (without the run's id the second skipped), and with a test
  that waits 2 s for its turn under `--timeout=1` and passes. A live
  test may not use a fixture wider than the test (module, class,
  package or session scoped, bar pytest's own deviceless ones): it
  would be set up before the lock, outside it, so `pytest_runtest_setup`
  fails that test by name before any fixture is set up (after its skip
  marks: a skipped one is a skip, not an error), without taking the
  lock (`_wide_fixtures`; under xdist too, the rest of the run goes on,
  and a deselected test is never looked at); none does today. The file is
  per account (`hyperspace-tests-live-<uid>.lock`); a lock file that
  cannot be opened or locked is a skip with the reason, never an error.
  The folder is `tempfile.gettempdir()`, so a Claude Code session whose `TMPDIR`
  differs (a sandbox that sets its own) gets a different lock file and
  does not take turns with the others.
- **Why `glfwInit()` hangs on the Mac, and the recovery.** A sample of
  a bare `glfw.init()` ends in `_glfwInitCocoa` → `[NSApplication run]`
  → the reopen AppleEvent →
  `-[NSPersistentUIRestorer promptToIgnorePersistentStateWithCrashHistory:]`
  → `-[NSAlert runModal]`. macOS shows every new Python GUI process
  (bundle `org.python.python`) a hidden "Python quit unexpectedly while
  reopening windows" alert, because an earlier process died with a
  window open (a memory kill, or the thread timeout's `os._exit`), and
  the new process waits in that modal forever. Any worker that dies with
  a GLFW window open arms the alert again, which is one more reason live
  tests take turns. So a test that opens a real GLFW window asks for
  the `gl_window_ok` fixture (both do:
  `test_ui_pad.py::test_the_drawings_show_upright_through_real_gl`,
  which stays in the fast tier so CI checks the orientation under
  Xvfb, and `test_media_live.py::test_syphon_loopback`):
  `tests/gl_probe.py` runs `glfw.init()` in a child process with an
  8 s cap, once per worker, and the test skips with the reason when
  the child does not answer (SIGTERM, then SIGKILL a second later), when
  `glfw.init()` says no, or when the child fails (its stderr in the
  reason). The child is started with `-ApplePersistenceIgnoreState YES`
  on its argv (NSUserDefaults' argument domain, this process only;
  nothing is written), meant to keep it from restoring or offering to
  restore saved windows, and from leaving saved state behind when it is
  killed at the cap. Neither was tested: that needs the alert armed on
  purpose in the owner's saved state. What was checked: the probe still
  answers (0.2 s) and `defaults read org.python.python` is unchanged. To find a stuck process: `ps`,
  then `sample <pid>` (main thread in CFRunLoop / `mach_msg`). To
  recover, move
  `~/Library/Saved Application State/org.python.python.savedState`
  aside, then run
  `defaults write org.python.python ApplePersistenceIgnoreState -bool YES`.

- Every test runs against its own temporary home: `tests/conftest.py`
  sets `HYPERSPACE_HOME` to the test's `tmp_path` in `os.environ`
  itself, so no test can read or write `~/Hyperspace`.
- No test reaches the machine's MIDI: the autouse fixture
  `_no_real_midi` makes the port lists empty and every open raise,
  unless a test patches `mido` itself.
- No test reads the machine's GLFW joysticks: the autouse fixture
  `_no_real_joysticks` makes `glfw.joystick_present` say no and the
  GUID, buttons, hats and axes empty, unless a test patches the getter
  itself. Before `glfw.init()` the real getters say nothing anyway;
  after a real-GL test in the same worker has called it, they read the
  Mac's pad on index 0 (a Joy-Con (L) on 2026-11-03), and
  `test_pads_hid.py::test_an_xbox_pad_has_no_extras_and_a_simple_report_none`,
  which faked the buttons but not the GUID, read the Joy-Con's model and
  failed after `test_ui_pad.py::test_the_drawings_show_upright_through_real_gl`
  (row 606). The source is fixed too: a test that calls `glfw.init()`
  calls `glfw.terminate()` when it is done (that test does now); the
  guard stays as the belt.
- The fast tier skips three tests on the Mac (2026-11-06, `-rs`):
  `tests/test_hands_tape.py::test_every_recorded_tape_replays_through_the_ghost`,
  because no real hand tape has been recorded into
  `tests/fixtures/hands/` (`tools/hands_tape.py record` on the rig);
  one in `tests/test_paired_axes.py` ("no Model.layout on this base (#365)");
  and the face shaders' reference-compiler test where `glslangValidator`
  is not installed.
- The parity net: `tests/golden/` traces recorded from the retired HTML
  app (`tools/record_golden.py`, which needs Playwright's Chromium) hold
  geometry exact and the audio chain's behaviour; `tests/legacy_chain.py`
  is a frozen copy of the reference chain that the analyzer's "Legacy 6"
  layout must match bit for bit. Re-freeze it only when the maths
  changes on purpose.
- GL and imgui run headless: every shape renders offscreen, every panel
  page draws and fits, every factory effect compiles. Extra windows and
  screens are fake GLFW window systems (`tests/test_app_boundary.py`).
  `HYPERSPACE_FRAMES=n uv run hyperspace` is a windowed smoke run.
- Driving the panel: `tests/ui_driver.py` clicks, picks from combos and
  types into sliders through imgui's own input queue, finding each
  control by its id (`view.inst_fit`), not by where it was drawn —
  `tests/test_ui_driver.py` on the headless rig. `tools/app_driver.py`
  runs the same actions in the real app, from a seeded fresh home, and
  captures both windows (`tools/drive_instances.py`, a demo script). The
  `drive-the-app` skill (`.claude/skills/`) is the how-to for a demo or a
  look by eye, and why not Dear ImGui's Test Engine.
- The patterns: `tests/test_patterns.py` holds the shader to
  `patterns.py`'s table and checks every input moves every mode;
  `test_the_face_shaders_pass_the_reference_compiler` runs
  `glslangValidator` and skips where it is missing.
- The fonts: the panel draws only the faces in `hyperspace/fonts/`
  (Inter Medium for words, Inter Bold for the tracked labels, JetBrains
  Mono SemiBold for numbers, DejaVu Sans merged behind all three for
  the symbols they lack; its README has sources and licences), never a
  system font, so a fit test measures the same on the Mac and in CI and
  holds every line whole everywhere. A fit test that breaks is fixed in
  the layout, not loosened.
- The golden frames: `tests/test_golden_frames.py` compares 789
  (2026-11-06) full-resolution frames — every corpus loadable patch in every output state,
  hands absent and present, the other wirings, the fixture loadable patches and a
  recorded cloud — to the byte, on `GL_RENDERER` "Apple M3 Max" only
  (anywhere else it skips with a note). `tools/golden_frames.py` diffs
  them and writes a contact sheet of what moved; `--record` re-records
  (`--only` a few loadable patches). How, when and why to re-record: §2, "Golden
  frames". The render graph's own tests: `tests/test_graph.py`,
  `tests/test_camera.py`, `tests/test_hands_node.py`,
  `tests/test_graph_json.py`, `tests/test_cloud_node.py`,
  `tests/test_stroke_space.py`.
- The modulation graph and the node editor (plan 28), all headless:
  `tests/test_modgraph.py` (the sort, the loops, the edges the design
  names, a param applied once a frame), `tests/test_modifiers.py` (each
  kind on a scripted input, the loadable patch key, templates, undo, the
  MODIFIERS strip), `tests/test_graphview.py` (the model with no imgui,
  and the page drawn once on the real `imgui_node_editor` under the test
  imgui harness), `tests/test_graph_edit.py` (every edit through the
  page's functions — no test can drag a mouse on the widget),
  `tests/test_graph_wires.py` (the wire list, outputs as nodes, the
  canvas's render edits) and `tests/test_graphview_devices.py` (the
  APC40's two nodes, templates, placeholders). **The equivalence test**,
  `tests/test_routing.py::test_every_factory_loadable_lands_the_same_values_one_frame_earlier`,
  plays every corpus loadable patch with a synthetic hand tape through the base
  build's `modulate` (kept verbatim as `_lagged_modulate`) and through
  today's, and asserts every modulatable param identical or exactly as
  many frames earlier as the base was late.
- A test-order dependence from before plan 28:
  `tests/test_app_boundary.py::test_a_broken_adapter_is_a_note_not_a_crash`
  fails when `tests/test_dream.py` runs before it (its
  `monkeypatch.setitem(sys.modules, "hyperspace.dream", …)` is bypassed
  once `hyperspace.dream` is an attribute of the package). The full
  suite's alphabetical order hides it; it reproduces on the base build.
- The shapes: `tests/test_shapes4d.py` holds every shape to its
  recorded digest (`tests/golden/shape_digests.json`, floats rounded to
  1e-9) and every 4D shape to `VOLUME_FLOOR` through each W plane;
  `tools/turntable.py` draws the same sweeps (§1).
- Fixtures: `tests/fixtures/` holds the test-only loadable patches, templates
  and palettes a test copies into a scratch library (plan 24's
  `desk-trust/`, `desk-faders/`, `desk-templates/`, `dance-sources/`,
  `grab-follow/` and `palettes/`, plan 27's `osc/` and `clouds/`, plan
  26's `presets/hands-lines.json` and `camera/`, plan 30's
  `presets/palette-hands.json`, `palette-glass.json`, `acid-scene.json`,
  plan 28's `presets/hands-glass-only.json`, `wired-outputs.json` and
  `modifiers/`, and `macro-candidates/`). The folder
  is gitignored at the repo root, so a new fixture is added with
  `git add -f`. No test proves a mechanism by editing a corpus loadable patch.
- The desk coverage report: `tests/test_desk_coverage.py` regenerates
  `docs/plans/assets/24-party-fixes/desk-coverage.md` with
  `tools/desk_coverage.py` and fails when the committed file differs by
  a byte; after a change to a desk, a loadable patch or `learn.cannot_show`, run
  `uv run python tools/desk_coverage.py` and commit the report
  (`--check` tells you whether it is stale).
- Import boundaries are tests: the core never imports `midi`, `bridge`
  or `dream`; importing `app` imports none of `midi`, `bridge`, `dream`,
  `osc`, `leap`, `torch`, `pythonosc` (`devices.py` imports each inside
  its device's `open`); `hands/core.py`, `hands/signal.py`, `lfo.py`,
  `tempo.py`, and `undo.py` import nothing from the package; only
  `osc.py` and `devices.kinds()` name the OSC device; `library.py` never
  imports `config`.
- The devices: `tests/test_devices.py` (the protocol and the registry
  over fakes), `tests/test_device_inputs.py` (two desks, the pad and the
  hands on the registry, over a fake MIDI bus), `tests/test_sinks.py`,
  `tests/test_osc.py` (`pythonosc`'s client to 127.0.0.1 on a port the
  device bound itself) and `tests/test_clouds.py`.
  `tests/test_app_boundary.py`'s `ORDER` pins the three device slots.

### Doc tails

`DECISION-REGISTER.md`, `DECISIONS.md`, `plans/11-hand-checks.md` and
`plans/README.md` merge by union (`.gitattributes` at the repo's root, plan 58 H1):
two PRs that each add a row at the tail merge clean, both rows kept. Most replayed
conflicts were these files, not code.

- **What it costs.** Git no longer stops two PRs that took one number, so
  `tests/test_doc_numbers.py` does: register rows and sections, hand-check group
  letters and check numbers each unique. Take the next free number after merging main.
- **What it can't see.** Two PRs that edit one prose line keep both versions, so read
  the merged preamble of a doc you edited. Each side's added lines stay in one block,
  but a line both ends share, usually the blank between them, is kept once.
- **What a section can lose.** `tests/test_doc_numbers.py` also fails on a heading with
  nothing under it, two "Judge it." lines under one heading, a row with no section or a
  section with no row, a table row's cell count, and a check outside a lettered group.
  **Row 819's audit, 2026-11-07: keep the union with this test.** In 86 merges where both
  sides appended, siblings at one tail cost blank lines and no text. The one loss, 770's
  and 771's, was #411's review commit deleting from its own section to the file's end; the
  union then hid that from a merge that would have stopped on it. So edit your section up
  to the next heading, never to the end of the file, and read a tail's `-` lines in your
  diff: a removed line you didn't write is the warning. Per-row section files would end
  this, at 800 files and a conflict for every open PR: only if a merge itself loses text.
- **Order.** Rows land in merge order. `uv run python tools/sort_register.py` puts the
  register back; it changes no text.
- **A branch from before `.gitattributes`.** `git merge` reads the attribute from the
  tree you're on, so merging main into such a branch still conflicts. Run
  `git checkout origin/main -- .gitattributes` first.
- **On GitHub.** The server doesn't honour the attribute, on `main` or not: its merge API
  and a PR's mergeable state both said conflict on a pair that merges clean locally
  (retested 2026-11-06 with it on `main`). So a PR showing a conflict in these files
  alone needs main merged locally and pushed; union resolves them with no hand work.

### CI

`.github/workflows/tests.yml` runs on every pull request and every push
to `main`: one job, `tests`, on `ubuntu-24.04` — `uv sync --locked`,
`uv run ruff check .`, then the fast tier under Xvfb with
`--dist load --timeout 120 --max-worker-restart=4` (pytest-timeout: a
hung test fails alone and names itself instead of stalling its worker;
a crashed worker's queue goes to its replacement, up to four, then the
run ends — row 605) — the same values pyproject's addopts carry, with
the thread method, so the explicit flags are redundant but consistent.
The fast tier takes about four minutes on four cores (§16's last-measured line).

- **What it leaves out.** `UV_NO_GROUP="hands dream"`: no Ultraleap SDK
  to build `leapc-cffi` against, and Linux torch wheels pull gigabytes
  of CUDA no fast-tier test imports. `[tool.uv] dependency-metadata`
  states `leapc-cffi`'s metadata, so `uv lock` needs no SDK either. The
  same run on a Linux machine:

  ```bash
  sudo apt-get install libasound2-dev libportaudio2 libgl-dev xvfb glslang-tools
  export UV_NO_GROUP="hands dream"
  uv sync --locked
  xvfb-run -a uv run pytest -q --timeout 120
  ```

  A Claude Code cloud session makes the same machine at start
  (`.claude/hooks/session-start.sh`): the libraries, the sync, a display
  on `:99`, and `UV_NO_GROUP` kept for the session.

- **Linux, not macOS.** A `macos-15` job was tried (2026-10-29): its GL
  is "Apple Software Renderer" (no GPU in the runner's VM), it has no
  Ultraleap SDK, and about fifty tests hung there to the 120 s timeout,
  30+ minutes against Linux's 2.5. Runners cost nothing on a public
  repository; the time and the hangs decided it. GL on Linux
  is Mesa's software rasteriser, llvmpipe. What only the Mac can judge
  skips or loosens itself, narrowly: the golden frames (`Apple M3 Max`
  only), `test_render.py::test_render_performance` (a frame-rate floor
  needs a GPU; it skips on a software rasteriser), the fit tests above,
  and `test_outputs.same_bytes`, which holds two pictures byte for byte
  on Apple's GL and within one step elsewhere. Every 1:1 read is a
  `texelFetch`, exact on every driver; llvmpipe still moves an effect's
  own pass by a step: it filters in 32-bit float, so a picture held in a
  half-float pool texture rounds twice on its way to RGBA8 where one
  painted straight there rounds once, and it interpolates `v_uv` a
  rounding apart on a multisampled target.
- **GL memory.** The `ctx` fixture (`tests/conftest.py`) is a context
  per test, released after it. A `Renderer` has no release, so what a
  test builds lives as long as its context; one context per module grew
  an xdist worker past 4 GB on llvmpipe (which holds textures in the
  process) and the kernel killed it. Per test, a worker peaks near 1 GB.
  `test_golden_frames.py` and `test_graph_frame.py` keep their own
  module-scoped context for their module-scoped rigs.
- **The type ratchet** (row 788). A new pyright complaint fails, an old
  one doesn't: `tools/type_ratchet.py` counts them against
  `tools/type_baseline.json` by file and rule, under `[tool.pyright]`
  (pyright pinned exactly in the dev group). It holds in the fast tier,
  `tests/test_type_ratchet.py::test_no_new_complaint_in_the_app`, so CI
  holds it with no step of its own. It takes 12 to 22 s of one worker on
  the Mac (13.38 s in a full `-n 4` fast tier of 137.78 s), about 3 s of
  that tier's wall time by division, not measured apart.
  `uv run python tools/type_ratchet.py` lowers the baseline where errors
  went (commit it), on a full sync only; `--check` writes nothing;
  `--accept` takes a split that leaves every rule's total level;
  `--raise-baseline` is the one way up, and the PR says why. Pyright reads the source and opens no GL.
- **Making it blocking** is a setting on `main`, not a file: Settings →
  Rules → Rulesets → New branch ruleset, target `main`, "Require status
  checks to pass", add `tests` (or Settings → Branches → a protection
  rule for `main` → "Require status checks to pass before merging" →
  `tests`).

What only a person at the machine can check is
[`TESTING-GUIDE.md`](TESTING-GUIDE.md) and the numbered list in
[`plans/11-hand-checks.md`](plans/11-hand-checks.md).

## 17. Known limits

- **A screen plugged in after launch is not used** until a relaunch
  (Cmd+R): a later output that did not open stays closed, and output 1's
  configured screen stays −1 for the run.
- **Frame pacing with two screens has never been observed by a person.**
  Output 1 waits for its screen and later outputs do not; whether that
  paces the loop on two real screens, and whether a non-waiting
  fullscreen output tears, is unknown. **A window on a 60 Hz display here
  swaps at 120** (measured on this Mac, row 782: macOS's swap doesn't follow the
  window's own display), so the floor believes no display's refresh.
- **With no desk connected the app keeps looking** — every 2 s. A look
  makes no client (`midiports`, audit R15, closed) and costs about 0.25 ms
  a pair of ports on the frame thread; `enabled = false` on the desk's
  entry (or `[midi] enabled = false`) stops it.
- **At most one hands node makes the layer.** Since plan 28 a loadable patch's
  `graph` section can wire which output gets which hands node and which
  effects it alone takes (§2, the wire list); an output no wire names
  keeps the meta controller's switches.
- **No mouse drag on the GRAPH page has been tested**: the tests drive
  its functions and draw the real widget headless, never a real drag
  (plan 28's hand checks 247–258).
- **A build from before plans 28 and 30 loses this build's `modifiers` and
  `layout` on a save** and opens a wired or placed `graph` as the
  default graph: both Macs sharing a library must run the same build.
- **Media (plan 32)**: two Macs sharing a library must both run the build
  that writes `hyperspace.preset/4`; Resolume and TouchDesigner have never
  sent us or received a frame, `extra_ips` is unverified, the phone's own
  page is V2, and output 1 cannot be publish-only (see "Media" in §4 and
  the plan's "Known rough edges").
- **The golden frames prove pixels only on "Apple M3 Max"**; on any
  other Mac the test skips.
- **On a 3D shape, the W planes' readouts keep counting**: `rot.phase.*`
  and ROUTING show the W planes turning though the shape does not; only
  the VIEW page's dimmed W keys say they do nothing.
- **`patterns.glsl` on Apple's GL is unverified**: it was checked only
  in a container with Mesa (hand check 121). The FACES page's fit is
  held in the bundled fonts, the same on the Mac (§16).
- The amber "filled" pad light and the save-as blink use Akai's
  documented velocities and have not been confirmed on an APC40 mk1.
- **A display coming and going** (`hotplug.py`, audit P6) has only met a virtual display on a locked Mac: hand check 629 is a real cable.
