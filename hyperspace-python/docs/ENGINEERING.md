# Hyperspace — the manual

How to run, configure, operate and change the Python app. Structure — the
parts, the frame, the control model and who may write a parameter — is
[`ARCHITECTURE.md`](ARCHITECTURE.md); the reasons behind the choices are
[`DECISIONS.md`](DECISIONS.md), and every known shortcut is
[`DEBT.md`](DEBT.md);
setting up a new Mac is [`SETUP.md`](SETUP.md); what a person still has to
check by hand is [`TESTING-GUIDE.md`](TESTING-GUIDE.md) and
[`plans/11-hand-checks.md`](plans/11-hand-checks.md).

Contents: 1 Geometry · 2 Rendering · 3 Running it · 4 The home folder ·
5 `machine.json` · 6 The control window · 7 Keys and the gamepad · 8 The
APC40 · 9 Learn, Unbind and routing · 10 Loadable patches, the meta
controller and the bank ·
11 Undo · 12 Hands · 13 Audio · 14 Outputs · 15 Hot reload and the
watchdog · 16 Testing · 17 Known limits.

---

## 1. Geometry

**Shapes** (`geometry.py`). The slider index is the identity saved files
and the golden traces use, so the list is append-only and the vertex
order of the first eighteen never changes. `tests/render/test_shapes.py` reads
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

**4D or 3D** (`Form.dims`, 4 or 3; any other value raises). A shape says
honestly what it is:

| `Form.dims` | Means | Shapes |
|---|---|---|
| 4 | real w-extent: a 4-polytope or a 4D surface. Every plane turns it, the W planes through w | 1–18, Hopf fibration, Celestial tesseract |
| 3 | a 3D shape at w = 0, nothing invented for a w it does not have. XY, XZ and YZ turn it; XW, YW and ZW — and whatever drives them — do nothing to it | Heart … Klein bottle, and the rest of the catalog |

`geometry.drawn_angles(i, ang)` returns `ang` itself for a 4D shape and,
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
poses of every shape none is. Every other pose draws as it always did
(`tests/render/test_camera_and_pose.py::test_a_shape_flat_toward_the_eye_draws_at_full_weight`,
`::test_the_depth_floor_leaves_a_deep_shape_as_it_was`). On the shape's panel the head says 3D or 4D, the Shape menu lists
the 4D shapes and then the 3D ones under their own headings (the index
stays the identity), and the W plane keys dim while they can do nothing.

So a loadable patch on a 3D shape moves only through its 3D planes: its
bass → W routes do not move it. A 3D shape is simply 3D: none is lifted
into w. The Rose is 0.16 deep and the Möbius band 0.55 wide.

**The volume measures.** `project3(V, ang)` is the rotated, divided 3D
cloud the camera views. `volume_ratio(P)` is its smallest singular value
over its largest, centred: 1 a ball, 0 a plane or a line.
`sweep_ratios(i, plane, steps=72, pose=None)` measures it round one full
turn of one plane, the others at `pose`, through `drawn_angles` as the
renderer draws. `edge_on_share` is the share of face area drawn at under
a tenth of its 4D area, and `sweep_edge_on` its sweep.

**`VOLUME_FLOOR = 0.15`.** Every 4D shape keeps at least this ratio
through a full turn of each W plane, from rest and from `GENERIC_POSE`
(`tests/render/test_shapes.py::test_every_4d_shape_clears_the_volume_floor`):
cubic pyramid 0.30, 4,8-duoprism 0.53, dodecahedral prism 0.64, 5-cell
0.65, tesseract 0.94, Clifford torus 0.97, 24-cell, 120-cell and
600-cell 1.00 (single-plane sweeps reach the same worst case as 2000
random poses of all six planes). A 3D shape is the same at every W angle.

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
faces, V − E + F = 0. It is centred on its bounding box.

**The catalog** (an art-direction spike — see
[`plans/28-catalog-and-scenes.md`](plans/28-catalog-and-scenes.md)). After
the Klein bottle: closed 3D solids, mathematical toys, scenes, and every
4-polytope with a recipe —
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

**The shape store.** Building every shape's `geom`, `faces`,
`face_triangles` and `face_uvs` is about 7 s of Python, which on any thread
of the engine's process would keep the GIL from the frame thread. So
`shapestore.py` keeps them in `<home>/shape-cache/shapes.bin`.
`Deck.build(warm=True)`, as `app.main` calls it, opens the file
(`shapestore.start`: about 10 ms, before the first frame), and `geometry`'s
caches take each shape from it when the shape is first asked for (0.04 ms
for a typical one, 1 to 4 ms for the largest). A file that is missing,
damaged or not this code's (`shapestore.KEY`) is built again by a process of
its own at the lowest priority, which ends if the engine does; until it
lands, a shape a frame needs is built on the spot, under that shape's lock.

**Families and the Shape menu.** Every shape has a `Shape.family`, and
`catalog.TREE` orders them into the menu's sections: **4D** (regular
polytopes; the 5-cell, tesseract, 24-cell and 600-cell families;
Catalan duals; star polychora; prisms and pyramids; surfaces and
fibrations), **3D** (surfaces, Platonic, Archimedean and
Catalan solids, star polyhedra, compounds, mathematical toys, vector
marks) and **Scenes**. `catalog.menu()` lists them; within a family, index order.
The index stays the identity, so the menu's order never reaches a loadable patch
(`tests/render/test_shapes.py::test_the_menu_holds_every_shape_once_by_kind`).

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
themselves — the Sierpinski tetrahedron, the octahedron and
icosahedron flakes (a copy at each corner), and three cuts of a cube into
27: the Menger sponge (the 20 on its corners and edges), Cantor dust (the
8 corners) and the Vicsek cross (the middle and the 6 face centres). The
row above is each one's first levels, what a thumbnail and `geom` hold;
on screen it is drawn for the frame, to the detail the zoom shows, and
`shape.1.scale` never runs out on it (`fractal.step`). Its faces are every cell's, the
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

**Drawing a fractal**. The renderer draws every shape through one
interface (`shapeframe.frame`); a fractal's provider walks the cells the eye
can see (`fractal.walk`: the cull, with the world's offset, and the split, on
the CPU), then draws them one of two ways, `shape.1.frac_additive`:

- **sorted** (the switch off) makes the frame's geometry on the CPU
  (`fractal.geometry_of`) and the scene pass painter-sorts it as any
  shape's;
- **additive** (the default) uploads one row a cell (`fractal.cell_rows`: its centre in
  the view, its radius, its alpha) and draws each mesh, uploaded once, per
  cell on the GPU (`fractal_gl.py`), unsorted, colour adding up.

The two place every point alike to float32's precision
(`tests/render/test_fractal_cells.py`).

**Grabbing a fractal**. While the whole shape fits the
rig's box the grip holds it as an object, as any shape. Once it doesn't, or
the view has gone into a cell, the fist holds the space: what the grip moves
is folded into the view, turning about the middle of the screen and
travelling through the fractal's own space (`fractal.fold_flight`). There is
no box and no shaped inertia then. The crossing redraws nothing, and the
view re-roots only inside. A loadable patch saved inside keeps the dive
(`"dive"`).

**Vector marks** (3D, after the prisms). A subject read from a vector
source instead of a formula: the Wispr Flow mark, five pill-shaped bars
taken from wisprflow.ai's SVG (`geometry.FLOW_BARS`, each bar's centre
and ends on the 28-unit artboard; `FLOW_R` their end radius). **Flow
mark** is the mark as drawn, five stadium outlines in the z = 0 plane,
one face each. **Flow capsules** lifts each bar into a capsule round its
own axis. Neither draws points. They need nothing of their own from the
renderer: the depth cue's floor keeps the flat mark at full weight
face-on (§1, the depth cue)
(`tests/render/test_shapes.py::test_the_flow_mark_is_five_stadia_as_the_svg_draws_them`).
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
in a scene too (`Renderer.pose_shape`). The shape's panel's head and the table above count
the corners as V
(`tests/render/test_shapes.py::test_the_snub_icosidodecadodecahedron_is_uniform`,
`::test_a_pentagram_face_is_filled_once`,
`tests/render/test_scene_pass.py::test_only_a_shapes_corners_are_dotted`).

**Scenes** (`Shape.layers`, `geometry.Layer`). A scene is several shapes
in one frame sharing a centre — a glome round a tesseract round a star.
Each layer names a shape and has its own scale, line / face / point
weights, line width, tint and **spin** (a multiple of the view's angles:
−1 counter-turns, 0 holds still). A layer keeps its shape's `dims`, so
a 3D star turns in 3D inside a tesseract turning in 4D; a scene is 4D
when any layer is.
`geometry.shape_screen` is what the renderer projects through: one shape is
`project_h` at `drawn_angles` (the old path, to the bit); a scene projects
each layer at its own angles. The scene's geometry is its layers' rows in
order (`geom()["layers"]`, `["style"]`); its faces are the layers' own.
Each edge's line density is its own layer's, so a 864-edge glome thins
out without thinning the star inside it.

**The 3D switch** (`shape.1.three_d`, "3D" in the shape's panel's look). Holds a 4D shape's
4D pose and turns it as a rigid 3D body. The renderer draws a 4D shape
as R(ang)·body — `ViewState.body` a 4×4 turn applied first, None for
none — and, while the switch holds it (`ViewState.held`), as T(ang)·body,
T the 3D planes alone (`drawn_angles(i, ang, flat=True)`). On the frame
the switch changes, `ViewState.integrate` folds the pose into the body so
it is the same either side: going on, body ← T(ang)ᵀ·R(ang)·body; going
off, body ← R(ang)ᵀ·T(ang)·body. While it holds, every corner keeps its
w, so the 4D divide scales it by a fixed factor and the 3D turn is
rigid; the W planes stop, and a route on a W angle moves nothing. Off,
the shape goes on in 4D from where it is. Nothing jumps either way
(`tests/render/test_camera_and_pose.py::test_the_3d_switch_holds_w_and_turns_the_shape_rigidly`). Holding the W
angles alone would not do: the engine turns the 3D planes before the W
planes, so a 3D turn under held W angles still moves w. `shape.1.reset`
and `shape.1.reset_w` take the body back out. A 3D shape is the same with
the switch on or off.

**A new shape** goes at the end of `SHAPES` (the index is its identity),
says whether it is 4D or 3D (`dims`), and gets a row in the V/E table
above. A 3D shape is built at w = 0; a 4D one must clear `VOLUME_FLOOR`
through each W plane. Record its digest with `uv run python
tests/render/test_shapes.py --record`, and say so in the commit; a polytope's
digest must never move.

## 2. Rendering

**The transform** (one camera): the CPU rotates the shape in
4D across six planes (`shape.1.phase.*`, `shape.1.rate.*`), projects 4D→3D
and turns it by its pose's orientation (`shape.1.orientation.*`,
`geometry.model_points`); the vertex shaders take it to the screen
through the rest of its world pose `u_model` (`geometry.posed_model`:
its scale about the world origin, then its position, then the world's
offset on it) and the scene's camera `u_vp` (`geometry.eye_matrix`). Edges are
quads expanded in the vertex shader from their two 3D ends, whose width
and alpha follow w-depth (the near half glows), with brightness
compensated for edge count so the 120-cell does not clip to a blob;
points are red quads, each a whole number of pixels across. Both carry a
real depth. `geometry.project` / `project_h`, a CPU projection to 2D,
are the parity oracle.

**World objects** (`world.py`): every geometry node and camera is a world
object keyed by its node id, and the tracker's two palms are puppets; each
has a **home** pose — its node's (`World.sync`), a palm's the tracked palm
through the ghost hands' calibration — and an **offset** the world adds,
drawn as home ∘ offset (`World.placed`). The offset composes into `u_model`
in the world's axes (`world.aligned`, `geometry.posed_model`) for every
layout of copies; while it is the identity the matrix is the pose's scale
and position exactly. Bodies (velocity, drag), joints,
puppets and clipping are separate registries keyed by an object's id; the
world steps once a frame after the integrator (puppets, then fixed physics
steps of 1/960 s). **Reset world** (`World.reset`, under the grip's switch in HANDS) puts
every one home. Runtime state only — never saved, never undone.

**The hand rig** (`grip.py`; the HANDS page's **grip** section) moves
the shape's offset. It is a look's own: `grip.*` is saved in each loadable
patch, off in one that names none, and the deck on air is the one that acts.
Close the holding hand's clutch (its grab, or any lane address in **Clutch**)
and the shape hangs from the hand: at **Coupling** 1 welded, lower on a spring
from about 30 Hz down to 0.3 Hz with its damping falling too
(`world.spring_of`); open it and the shape flies on with the hand's velocity,
slowing at **Drag**, held whole inside what the eye sees (`World.box`, which
the renderer sets each frame from the camera output 1 shows).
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

**A camera** is a node, `camera.<n>`, wired into a scene's `camera` port (and
into a guide's or a hand mask's): a stored pose and a field of view,
`camera.<n>.fov` (47.6°, `geometry.EYE_FOV`, across the picture's shorter
side; 10–120°), its orbit placing it — `camera.<n>.distance` (3.78 shape
radii, `EYE_DISTANCE`; 1.5–40, log), `.yaw`, `.pitch` and `.target.*` about
the world origin by default. With `camera.<n>.fly` on, an aircraft writes
the pose instead (`flight.py`), flown by `camera.<n>.fly.*` inside a sandbox
sphere eased toward what the camera's scenes draw (`view.CameraState`). Its
params are the **loadable patch's** and modulatable: a lane breathes the
framing. A scene with no camera wired sees through the default camera
(`view.DEFAULT_CAMERA`). Its defaults are the meta controller's **reference
eye** too: the hands' calibration is fitted to them, never to a scene's
camera. The defaults reproduce `project_h`'s 3D divide: at zoom 1 and pan 0
every vertex lands within 2.3e-13 px of `project_h` in float64 and 1.1e-4 px
in float32, against a bar of half a pixel
(`tests/render/test_camera_and_pose.py::test_the_default_eye_lands_every_vertex_within_half_a_pixel_of_project_h`).
Clip planes 0.05 / 1000 (`EYE_NEAR` / `EYE_FAR`): depth only. An edge end
behind the eye is slid along the edge to just in front of it (`EYE_W`);
a point behind it is dropped — reachable only past zoom ≈ 3.8, where the
eye is inside the shape.

**Zoom and pan are the shape's, in the world.** `shape.1.scale` scales the
shape about the world origin: a scaled shape has its own perspective, and
copies (an instancing node's, `instances.<n>.count`) are copies in the
shape's own frame, a cell `render.CELL` apart before the zoom, which its
pose places. `shape.1.position.x/y/z` are in world units — shape radii, ±12
(`params.PAN_RANGE`), y positive down the screen. The migration tool
converts a file whose pan is still in logical px
(`tools/migration/loadables.py`, `pan_world`: divided by
`geometry.PAN_REF_PX` = 324, the default eye's px per unit at 1080p). The
mouse pans by cursor px / px-per-unit, through the camera of the scene
output 1 shows (`app._px_per_unit`, `Mouse.camera`), and the wheel zooms
about the point under the cursor. The ghost hands and a point cloud never
follow the shape's placement: only the shape moves.

**Strokes in world space or screen space** (`shape.1.screen_strokes`,
"Screen strokes" in the shape's panel's look, a performance switch, off by
default). Off — world space — the edges' width and the dots' radius are ×
`shape.1.scale`: strokes grow and shrink with the shape, a sub-pixel width
folding into alpha. On — screen space — they keep their pixel weight
whatever the zoom. At zoom 1 both draw the same frame byte for byte. One
line in `draw_shape` (`sz`); the hands' strokes never change with it.

**Depth.** A scene's target (`render.SceneTarget`) has a depth
attachment. The see-through shape is painter-sorted and never
depth-tested against itself; it is depth-tested against the solid
geometry already drawn (hands, a point cloud), and its visible surface —
fragments with alpha over `render.DEPTH_ALPHA` = 0.25 — is written to
depth after its colour (`Renderer._depth_pass`), so a hand can pass
between its edges.

**Faces** are the true 2-faces, translucent and painter-sorted, with
face-local UVs. `shaders/patterns.glsl` paints them: `vec4 pattern(int
mode, vec2 uv, float fid)` (`.rgb` the colour, `.a` the intensity; `uv`
face-local, (0.5, 0.5) the centre, circumradius 0.5; `fid` the face's
index). Seventeen patterns (`pattern.1.mode`, `params.PATTERNS` =
`patterns.NAMES`): FLAT, RINGS, PLAID, MOIRE, BLOOM, CAUSTIC, HEX,
SPIRAL, CELLS, PLASMA, WEAVE, EMBER, METER, PULSE, MARBLE, TRUCHET,
KALEIDO. Shared colour helpers (`hsv`, `pal`, `hue_rotate`, `luma`, `TAU`,
`PI`) are `shaders/_common.glsl`, prepended. Both files hot-reload on
save; a broken edit keeps the last good program and shows the GLSL error
on the pattern panel. The pattern's media layer (`pattern.1.media`: a
picture wired in, `media_alpha`, `media_scale`, `media_path`) is drawn over
it on each face. **Cut-through** (`output.1.cut_through`) matters only in
overlay mode.

**The eight pattern inputs** are `pattern.1.mod.0`–`.7`, the shader's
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
  the pattern panel takes the per-mode phrases (29 characters at most, so
  each fits a row).
- **In the shader** a mode reads its inputs only through the accessors
  `m_scale()` … `m_spread()` and the helpers on them; GLOW, HUE and
  COLOUR's grey end are one `finish()` over every mode, each term the
  identity at 1.0. Mode bodies are in `design()` or a function of their
  own (`meter`, `pulse`, …); `pattern()` is `finish(design(...))`.
- **`u_ptime`** is the patterns' clock: the renderer integrates wall
  seconds × SPEED (`Renderer._pattern_clock`), once per frame per pattern
  node, so a moving SPEED changes the rate and never jumps the phase.
  `u_time` (seconds since launch) is uploaded too; no mode reads it.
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
  `patterns.PATTERN_DEPTH` = 0.35 on a base of 1, so an input rises by
  0.35 × the band's out: about 1.1 for a quiet band, 1.35 at nominal,
  about 1.86 on a kick; at depth 1 a loud band would pin its input at 2.6.
- **Pictures.** `tools/pattern_sheet.py` draws a sheet per mode
  (`mode-NN-*`) and a sheet per input across every mode (`input-K-*`) into
  `docs/plans/assets/22-face-patterns/`; `tools/pattern_cost.py` times
  every mode offscreen against FLAT (`b3-cost.txt`; on software GL read
  the ratios only); `Renderer.pattern_tile(s, size, t_now, fid)` renders
  one face's pattern alone, for tools and tests.

**Instances** are an instancing node's, `instances.<n>`, wired between a
geometry (the shape, a point cloud) and a scene's `geometry`:
`instances.<n>.count`, 0–4096 on a count taper (every count to 64 one
detent apart, then 40 detents a doubling), copies laid out by `.layout`
and moved by `.motion` (still, circle, wave, ripple: `params.INST_MOTION`)
with `.amplitude` and `.rate`. At 0 the geometry draws nothing; the rest
of the frame carries on. The motion's phase is `.phase`, the rate
integrated by the host in `ViewState.integrate` (wrapped at 20π, a whole
period of every use: ph, 0.7·ph, 0.9·ph), not t × rate in the draw — so a
step on the rate changes how fast the field moves and never where it is;
it is a param with no base, never saved. `.levels` above 1 nests the field
in itself (`field.nested`): that many of it about its centre, each `.ratio`
the size of the one outside it, diving `.dive` levels a second, `.depth`
integrated like the phase. The media path (`pattern.1.media_path`, circle /
figure-8 / sway) reads its pattern's `media_phase`, `media_rate` integrated
the same way (wrapped at 2π). Like the turn's angles, the draw only reads
them (`field.field`, `Renderer._copies_of`, `_face_uniforms`). Every layout
is laid out in the geometry's own frame and placed by its pose
(`Renderer._copies_of`), so the grip's offset moves a field as it moves one
shape.

- *Flat layouts*, in the screen's plane: **GRID** (rows of ⌈√n⌉),
  **HEX** (a honeycomb spiral from the centre; a copy never moves as the
  count grows), **RING** (one circle, neighbours one cell apart).
- *3D lattices*, nearest neighbours one cell apart: **CUBIC**, **BCC**
  (body-centred), **FCC** (face-centred), **HCP** (hexagonal
  close-packed), **HEX PRISM** (stacked honeycombs) and **DIAMOND**
  (`field.NAMES`). The shape's orientation turns the lattice as it turns
  each copy; `.perspective` (0–1) is the field's own perspective —
  0 every copy one size, 1 the nearest drawn 2.5× the middle's. Far
  copies draw first and fade to a quarter. Fit off, a lattice grows as a
  ball from the centre; motion runs in 3D.
- `.spacing` (0.5–4 cells, log): the room between neighbours.
- **Fit** (`.fit`): every copy whole on the screen, none cut by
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
one does (~0.4 MB a frame) and copies wholly off screen are not drawn.
Edge widths and point sizes scale per copy and fold into alpha below a
pixel.

### The render graph

**The frame is a render graph** (`graph.py`): nodes with typed ports,
joined by the wires of the loadable patch's `graph` section, built once and
evaluated every frame. Nothing is drawn that a wire does not reach: an
empty section is the outputs alone, black (`graph.EMPTY`).

**A frame.** `Renderer.draw_outputs` (render.py) takes the views (one
`outputs.OutputDraw` per output; the first one's framebuffer sets the
frame's size, capped by the render cap, `outputs.capped`, and its sample
count). `Renderer._draw_frame` then, in order: ticks the effects folder
(`FxChain.tick`) and sets whether the ground is opaque; releases the sized
textures nothing asked for lately (`_prune_sized`); takes the graph
(`_graph_for`, below); moves every pattern node's clock; sets the world's
box; turns each delay's pair (`_turn_delays`: last frame's write becomes
what the delay reads); reads each switch's pick once (`Frame.selects`);
and evaluates the graph once over a `graph.Frame`, every node timed on the
GPU. Each output then hands its picture to its publishers (`_publish`).
Every exit, a raise included, binds the first output's target again, so a
failing node never strands a framebuffer.

**Building.** `graph.build_graph(views, wiring, …)` builds from the
renderer's `Wiring` (`Renderer.wiring`, set by the loaded patch's section:
`GraphSpec.wiring`): its `wires`, its hands nodes, composites, effect
slots, keys and clouds. Only nodes with a wire path to a sink port — an
output's, `output.all`'s or the canvas's (`graph.SINK_PORTS`) — are built
(`reaches`; a delay that feeds nothing so reached holds no buffer);
an effect fed by nothing is never built unless it is a generator
(`runs_unfed`: a file that takes no `image`, or a hook that says
`GENERATOR`). Then one `Shown` end per distinct picture an output or the
canvas takes, then one `Output` per view. `Graph.order` is dependency order
— a depth-first walk, dependencies first, ties in insertion order —
settled when the graph is built, never per frame. `Renderer._graph_for`
keeps the last graph and builds a new one only when something it was
built from changes: the number of views (`graph_key`), the wiring, the
wires' depths, the bus cuts, the effect files present
(`frozenset(FxState.specs)`) or which of them are generators. A new graph
fits the effects' pool to what it needs (`FxChain.fit_pool(Graph.pool)`)
and lets go of the hands' `Ghost`s, scene targets, face pictures and
pattern clocks it no longer holds.

**Evaluation.** `Graph.evaluate` runs each node once, in order — except a
node that makes its picture in `run` (`Node.MAKES`), an `Effect` or a
`DelayWrite` that no consumer pulls this frame. `Graph.pulled(frame)`
walks from every node with no readers and follows each switch's picked
input only (cached per tuple of picks, at most 256), so a branch behind
an unpicked input makes nothing and a channel only it reads is not
uploaded. What changes per frame and rebuilds nothing: each switch's
pick, each window's picture mute, whether each effect runs
(`FxState.live`), and whether the GRAPH page asks for the canvas.

**Made and painted pictures.** A node whose picture is a texture makes
it once a frame and hands it out by `image(frame)` (and `depth(frame)`
where it has one): in its `run` for a `MAKES` node (a scene, its cover,
a guide, a channel, the pattern), on the first ask for the rest (a
matte's or a hand mask's mask, a cut, a key, a resize). A composite, an effect, a switch and an end *paint*
into whatever framebuffer their consumer hands them (`paint(frame,
dst)`), so a chain of effects writes from one half-float texture into
the next and the last writes straight into the window: no 8-bit texture
quantises the picture between them. The default `Node.paint` shows the
node's texture 1:1, so any picture feeds any picture port. A node that
binds a texture of a painted node gets it made once a frame. Node methods
are `run`, `paint`, `draw`, `image`, `depth`, never `apply`, `modulate`,
`snapshot` or `set_value`, and `graph.py` imports moderngl and its sibling
render modules, never params, routing, library, loadable, undo, control,
app or ui
(`tests/graph/test_boundaries.py::test_graph_imports_only_the_render_stack_and_names_no_write`).

**Ports and wires.** A port has a type (`graph.PORT_TYPES`): `image` (a
premultiplied colour picture), `mask` (one channel: a pixel passes or
not), `geometry` (draw calls, drawn by the scene they go into), `field`
(a signed float value or pair at every pixel), `stack` (a delay's kept
frames), `camera`, and `value`, which no node publishes or reads (`# DEBT:
value-port-unbuilt`). A wire names a node's output (`from`) and an input
port (`to`, `<node>.<port>`); `graph.takes_of` and `makes_of` say what each
kind takes and makes (`WIRED_TAKES`, `WIRED_MAKES`). A wire is checked when
the section is read (`wire_error`) and refused in words: a wrong type, an
unknown node or port, two wires into one port (but `scene.geometry`,
which takes many), a loop not through a delay (`wire_loops`). Two types
convert one way only, where a picture is taken: a mask reads as white
where it passes (`MaskPicture`, named `<mask>(picture)`), a field as grey
about mid-grey, or its x in red and y in green (`FieldPicture`). A picture
into a mask port is refused with "put a matte between", into a field port
with "put a To field (tofield) between". A refused wire is a note on the
patch strip; the rest of the graph stands.

**The node kinds** a section may name are the keys of `graph.NODE_KINDS`,
the one place a kind is named; the node classes are graph.py's:

| Kind | Node (class) | Takes | Makes |
|---|---|---|---|
| `shape` | `shape.<n>` (`Shape`) | `faces` … `faces4` | geometry: the see-through 4D shape |
| `pattern` | `pattern.<n>` (`PatternNode`) | `media` | the face pattern as a picture |
| `hands` | `hands.<n>` (`Hands`) | — | geometry: the tracked hands, solid |
| `cloud` | `cloud.<n>` (`PointCloud`) | — | geometry: a device's points, solid |
| `instances` | `instances.<n>` (`Instances`) | `geometry` | geometry: copies of what it takes |
| `camera` | `camera.<n>` | — | a camera |
| `scene` | `scene`, `scene.2` … (`Scene`) | `geometry` (many), `camera` | a picture, and its pins `scene.cover` (a mask: the faces' coverage, `Cover`), `scene.depth`, `scene.relief` (the faces' height toward the eye, `Relief`) |
| `guide` | `hands.<n>.guide` (`HandsGuide`) | `hands`, `camera` | the hands' marks and the tethers' labels, a picture |
| `channel` | `channel.a` … (`MediaNode`) | — | a media channel fitted to the frame |
| `effect` | `<file>.<n>`, its slots `<file>.<n>.slot.<k>` (`Effect`, `FieldEffect`) | a slot: `image`, `aux`, and `field` / `stack` where its file takes them; the node: a field on a knob | a slot: a picture, or a field |
| `composite` | `composite.<n>` (`Composite`) | `under`, `over`, `depth` | `over` laid on `under` |
| `switch` | `switch.<n>` (`SwitchNode`) | `in1` … `in8` | the picked input |
| `delay` | `delay.<n>` (`Delay`, `DelayWrite`) | `image` | last frame's picture, and its stack |
| `resize` | `resize.<n>` (`ResizeNode`) | `image` | a crop at a size of its own |
| `matte` | `matte.<n>` (`MatteNode`) | `image` | a mask |
| `cut` | `cut.<n>` (`CutNode`) | `image`, `mask` | the picture cut by the mask |
| `segment` | `segment.<n>` (`SegmentNode`, `SegmentPin`) | `image` | its pins `.fg`, `.bg` (pictures) and `.mask` |
| `handmask` | `handmask.<n>` (`HandMaskNode`) | `hands`, `camera` | a mask: the polygon of the thumbs and index fingers |
| `bodymask` | `bodymask.<n>` (`BodyMaskNode`) | `cloud` | a mask: the polygon of a fitted body's joints |

Every patch also has, unentered: the outputs `output.<n>` and `output.all`
(each takes `image`), `canvas` (takes `image`), and `ground` (a picture
that goes only into an output's port). The build adds nodes no section
names: a `KeyNode` after each keyed node, a `Shown` end per picture an
output shows, a `DelayWrite` per delay, the promotions above.

**The graph in a loadable patch** (`graph.read_graph`, `GraphSpec`,
`loadable.GraphSection`). The `graph` section is a wired frame: `"frame":
"wired"`, its `nodes` (one JSON object each, one per line) and its `wires`
(`{"from": …, "to": …}`, a wire into a knob with a `"depth"`), and
`"keys"` when a node is keyed. `tests/fixtures/presets/hands-glass-only.json`
is one; in part:

```json
"graph": {"frame": "wired",
 "nodes": [
  {"kind": "hands"},
  {"kind": "composite", "blend": "add"},
  {"kind": "effect", "file": "fade"},
  {"kind": "resize"},
  {"kind": "delay"},
  {"kind": "effect", "file": "trail"}
 ],
 "wires": [
  {"from": "shape.1", "to": "scene.geometry"},
  {"from": "hands.1", "to": "scene.geometry"},
  {"from": "scene", "to": "fade.1.slot.1.image"},
  {"from": "fade.1.slot.1", "to": "resize.1.image"},
  {"from": "resize.1", "to": "delay.1.image"},
  {"from": "delay.1", "to": "trail.1.slot.1.stack"},
  {"from": "composite.2", "to": "output.all.image"}
 ],
 "keys": ["fade.1.slot.1"]}
```

An entry declares a node (an unwired one is kept, faint on GRAPH, and
built nowhere); a wire naming a node declares it too. An entry carries only
what is structure: an effect's `file`, `instance` and `slots` (1–8), a
hands node's `instance` and `device`, a cloud's `device` and `crop`, a
composite's `blend`, a channel's letter. Everything else is a param in
`values` (an effect's on and mix, `hands.<n>.*`, `composite.<n>.*`); an
entry's hands `draw` is refused in words (`hands.<n>.draw` is the param). A
section this build cannot read — an unknown kind, a key a node does not
take, two nodes of one instance — is refused in words (`read_graph`),
never a crash. A save writes the section back in a fixed order. Undoing a
load puts the loaded patch's graph back before its values
(`library.Marks`).

**Node instances: the id rule** (`view.node_name`, `view.node_owner`,
pinned by `tests/graph/test_node_params.py`). A node is `<kind>.<n>`,
numbered from 1, and each of its params `<node id>.<key>`:
`switch.1.select`, `cloud.2.size`, `hands.2.style`, an effect node's
`acid.1.mix` (its kind its effect file). The first scene is named bare,
`scene` (`# DEBT: first-scene-is-named-bare`). Which node a param is of is
read off its id. A load sorts a node's ids in a loadable patch's `values`
against the graph it lands, so an id whose node is not in the graph is an
unknown id with a note. `fx.parse` refuses a `@param` key of digits
alone, and `FxState.load` an effect file whose stem has a dot or is digits
alone (`acid.2.glsl` would read as a node).

**Geometry and scenes.** A geometry node draws into whatever is bound, in
the scene's camera (the camera node wired into its `camera`, else the
default). A `Scene` draws its geometries into its own target (colour and
depth at the frame's size, output 1's sample count) and resolves it into a
texture: the solid ones first (hands, clouds, a cloud's copies: depth
written), then the see-through shape, painter-sorted and depth-tested
against them. A scene wired into a composite's `over` clears to
see-through, so the picture under it shows where it draws nothing. Two
scenes are two pictures of one world, each through its own camera.

**The hands** (`graph.Hands`, `hands.<n>` and its params `hands.<n>.on`,
`.style`, `.material`, `.draw`; §12) are `ghost.py`'s styles as geometry:
the Leap's millimetres go into the world through its calibration
(`devices.leap.calibration`, §12), fitted to the meta controller's
reference eye whatever the patch's camera. Each node is its own `Ghost`
(`Renderer.ghost_of`) following a hands device (its entry's `device`,
else the first the registry has). A frame's poses are settled once
(`Ghost.settle`) for every draw of them; `Ghost.draw_solid` draws them,
solid or as lines. The hands over a finished picture are the hands in a
scene of their own, laid over by a composite at its `over_alpha`; their
guide (`hands.<n>.guide`, `Ghost.draw_guide`, its params
`hands.<n>.guide.show` and `.tethers`) is a picture of its own a composite
lays over last. A draw that raises costs the frame nothing: the frame
goes on without the hands and `Ghost.error` says why.

**The point cloud** (`graph.PointCloud`). `app.main` hands the renderer
the device registry (`Renderer.cloud_source`). A cloud node is the patch's
own — added from GRAPH, `{"kind": "cloud", "device": <role>}` — naming the
device it draws by hand (nothing is picked when a device connects), and
drawn only where a wire puts it into a scene's `geometry`. It draws the
latest frame of `cloud:<role>` as one instanced quad per point — a hard
round dot, alpha 1, depth tested and written, a whole number of pixels
across — before the see-through shape. It is placed as the shape is
(`view.CloudState` is a `view.Placed`: `cloud.<n>.scale`,
`.position.*`, `.orientation.*`) and copied by an instancing node wired
after it. Its look: `.size` (radius, logical px, 0.5–12, 2), `.bright`
(0–2, 1), `.colors` (the source's colours, on; off or none, white). The
points are uploaded only when the cloud's (frame id, publish time) moves;
a node naming no device, or one not listed, draws nothing and says so on
GRAPH (`graph.cloud_said`). Its `crop` (`crops.py`) is applied to that
device's depth while the patch is on air (`graph.cloud_crops`).

**Composites** (`graph.Composite`, `composite.<n>`). `over` laid on
`under` (`Renderer.lay`), premultiplied, at `over`'s opacity ×
`composite.<n>.over_alpha`; `under` lies over the ground at
`composite.<n>.under_alpha`, and an unwired `under` is the ground. The
entry's `blend` (`graph.BLENDS`): `over`, `add`, `screen` (`src + dst·(1 −
src)`) or `depth` — over, but hidden where the picture on the `depth` port
(`scene.depth`) has a visible surface nearer the eye by more than
`render.LAYER_DEPTH_BIAS` = 0.05 shape radii (both depths linearised; the
scene's resolved from its MSAA target on the first ask,
`SceneTarget.depth_texture`). A raise laying `over` leaves `under` alone.

**Black is clear** (`graph.KeyNode`). A node named in the section's
`"keys"` has its dark parts made transparent: the build puts a `KeyNode`
after it, so every consumer reads it keyed (a channel is keyed in its own
fit pass). Its knobs are `<node>.key.*` (`view.key_state_id`,
`view.KeyState`): `measure` (peak or luma), `level`, `soft`, `ramp`,
`keep` (colour untouched, alpha from the ramp), `feather`, `invert`. It is
the picture's own transparency, not a mask.

**Masks.** A mask is a one-channel texture on its own wire, never a
picture's alpha. **A matte** (`MatteNode`) makes one from its `image`:
`matte.<n>.from` brightness (luma or peak), its coverage, or its closeness
to a keyed hue; `key`, `soft`, `invert`, `feather`. **A cut** (`CutNode`)
cuts its `image` by the mask on `mask` to transparent black, `amount` how
far, `invert`; with no mask, or one that makes nothing this frame, the
picture passes untouched. **A segment** (`SegmentNode`) cuts its `image`
into `segment.<n>.fg` and `.bg` by a matte, `.mask`: `mode` person (a
model's matte made off the frame thread by `Renderer.segmenter`, a
`segment.SegmentWorker`) or motion (a background model in GLSL that
learns a still thing in over `learn` seconds); subject is refused in
words (`# DEBT: segment-subject-mode`). **A hand mask** (`HandMaskNode`)
is the polygon its hands node's thumbs and index fingers make on screen
through its camera; **a body mask** (`BodyMaskNode`) the polygon a body
fitted to its cloud makes; each with `grow`, `feather`, `invert`, and
made, passing nothing, when there is no polygon. `scene.cover` is the
scene's faces again, solid. The passes are the renderer's
(`masks.MaskPasses`).

**Switches** (`graph.SwitchNode`, `switch.<n>`). Eight picture inputs
`in1` … `in8` and one out: the input `switch.<n>.select` picks (off,
1–8; a modulatable value, read once a frame: `ViewState.selects`, `Frame.selects`), passed
through at the size its consumer asks — no pass, no texture of its own.
Off, or picking an unwired input, it reads nothing: the faces show the
pattern, a composite's under the ground, an output its ground. Only the
picked input's branch runs (`Graph.pulled`); changing `select` rebuilds
nothing. A switch that picks a channel feeding `pattern.1.media` reads it
raw, as a wire straight in would.

**Sizes.** A picture is made once a frame per size its consumers ask
(`Node.size_for(port, frame)`): the frame's for an output, a composite or
an effect; `graph.FACE_PIC`² (1024²) for a shape's `faces`; a channel's own
for `pattern.<n>.media`. `Frame.at(size)` is the frame at another size,
with its own effect pool (`Renderer.pool_at`) and its data keyed `(name,
size)`, and a see-through ground: a picture made there has a face's
intensity for its alpha. A node with a size of its own (a delay's, a
resize's: `Node.own_size`) is fitted by cover into a consumer of another
size (`graph.OWN_FIT`, `Renderer._refit`). `Renderer._prune_sized` lets go
of a sized texture `render.SIZED_KEEP_FRAMES` (30) frames after the last
frame that asked for it.

**Where the faces get their picture.** `shape.<n>.faces` unwired is plain
faces; wired straight from a pattern node it draws the pattern per face
(no picture pass). Wired from anything else, the shape paints that picture
at `FACE_PIC`² before its scene's target is bound (`Renderer._face_picture`):
from a pattern through effects, the pattern is seeded into the first
half-float texture and the effects run in turn. `shape.<n>.face_map` (per
face, or screen) says how the faces show it, `face_inputs` how pictures on
`faces2` … `faces4` spread over them. A picture that reads nothing this
frame (a lost channel) leaves the faces the pattern for that frame, never
black. `pattern.<n>.media` wired straight from a channel is the raw
channel texture (`Renderer._channel_layer`); from a branch it is the
branch's picture at its head's size. `graph.source_into` and
`graph.channel_into` say which node or channel feeds a port, through a
switch's pick, for the pattern panel and Learn.

**The delay and the resize: feedback and the past** (`graph.Delay`,
`graph.ResizeNode`). **The delay** is last frame's picture (z⁻¹): the read
side of a half-float pair the renderer keeps under its name
(`Renderer.delay_pair`, `render.DelayPair`), written by its other half,
`DelayWrite` (the SYSTEM line `delay(write)`), and swapped at the start of
the next frame. So a loop through one is legal (`scene → delay →
shape.faces` is an infinite mirror) and a loop through none is refused when
the section is read, in words that say to wire it through a delay. It
reads nothing on the first frame and after a frame its input read nothing.
`delay.<n>.every` says how often it takes a picture (`view.DELAY_EVERY`:
every `frames` frames, `hz` a second, or 1/16 note to 4 bars at the
tempo), holding the last between; `delay.<n>.depth` (1–64) is how many it
keeps, newest first, for a reader of its **stack** (`stack.DelayStack`: a
2D texture array the pair's read side is copied into at the turn, made only
when a reader asks, `Renderer.delay_stack`; a deck's stacks hold at most
1 GiB, `stack.BUDGET`). **Read** (`read.glsl`) shows the frame `At` frames
back — a field on `At` is a slit-scan — and **Trail** (`trail.glsl`) lays
the kept frames over one another, oldest first, fading by age: a tracer.
Decay, mix and tint are effects or a composite after the delay (**Fade**,
`fade.glsl`, multiplies colour and alpha alike, a feedback loop's decay).
**The resize** crops and makes a picture at a size of its own, so a delay
fed through it holds a small buffer and an effect after it runs small:
`resize.<n>.size` (the long side, 16–2048 in powers of two; default 256),
`aspect` (`input`, `square`), `fit` (`cover`, `contain`, `stretch`),
`filter` (`linear`, with mipmaps past a 2× shrink, or `nearest`) and
`crop_x`, `crop_y`, `crop_w`, `crop_h` (the rect's centre and size,
normalised on the input, y from the top; past the edge is transparent). A
crop is a value: an LFO on it rebuilds nothing. A size is stepped, and a
route on it remakes what is held at that size at each step, bounded by
`SIZED_KEEP_FRAMES`.

**Fields** (`graph.FIELD`, `graph.FieldEffect`). An effect file that says
`// @makes field` makes a field: float32 at the frame's size, signed,
never premultiplied — a generator, a converter (**To field**,
`tofield.glsl`, from a picture) or an op on a field (`// @takes field
field`), its pass run once a frame when a consumer asks. A field goes into
an effect's `field` port, or onto a knob: a wire from a field into
`<effect>.<n>.<key>` makes that knob read `value + depth × field` at every
pixel (the wire's `depth`), on up to `fx.KNOB_UNITS` knobs of a node;
`fx.knob_refusal` says why a knob takes none.

**Outputs** (`graph.Output`, `graph.Shown`, `outputs.py`). An output takes
one picture, on its `image` port, and lays nothing over it. A window's
picture is its own wire (`output.<n>.image`), else what is wired into
`output.all.image`, carried by the meta controller's bus cable for that
window unless the loaded patch cuts it (`graph.window_ports`,
`graph.BusCuts`, the patch's `bus`). A wire from `ground` shows the ground.
Each distinct picture the outputs take is one end, `shown(<source>)`,
shared by every output showing it: it paints straight into its one user's
window when exactly one output takes it this frame at the frame's size,
unflipped, with no tap; else once into a frame texture
(`Renderer._frame_target`) every output of it shows. `Output.settle` is
the end an output shows this frame — none while its window's picture mute
(`outputs.Switches.picture`) is off, which rebuilds nothing. An output then
composes (`Renderer._compose`): the picture 1:1 or scaled into
`outputs.fit`'s rect with the rest its ground, its mirror, and the dim
(master × its own); an output in another window's context gets the same
steps as an `outputs.Handoff` for its `Presenter`. `canvas.image` is the
picture behind the GRAPH page's nodes (`graph.Canvas`), made only while the
page asks, and it never changes what a window shows. One output failing
records its error and the next carries on.

**GPU time per node** (`render.PassTimer`): one `GL_TIME_ELAPSED` query
around each node a frame (a node that runs several times is summed; one
that did not run counts 0; queries never nest), read 3 frames late
(`LAG`) so the CPU never waits on the GPU, kept as a rolling median over
60 frames (`WINDOW`) in `Renderer.stats["gpu_ms"]`, in the graph's
order: every node that times itself and every solid geometry a scene
draws (`Graph.timed`), plus each effect that ran a pass that frame
(`Graph.timed_in`). The SYSTEM page's deck card shows them as a bar, and
GRAPH's **gpu cost** chip marks each render node by its time. On Apple's
tile GPU a query is charged for whatever is flushed inside it, so the
split between nodes is indicative. Without timer queries
`stats["gpu_note"]` says why ("no GPU timer queries on this context …")
and the pixels are the same. The figures are GPU time, not the CPU's.

### Effects

**Effects** (`fx.py`). One GLSL file per effect in `shaders/fx/`
(`_lib.glsl` is shared and is no effect). **A new effect is a new `.glsl`
file, not Python**: every `// @param` uniform becomes `<file>.<n>.<key>` on
each node of the file, plus `on mix speed blend` per node; `// @mix
<value>` sets the default wet/dry (1 when absent); `// @blend` how its
output lands on its input (`fx.BLENDS`: mix, add, screen, multiply);
`// @family` its group in the effect picker; `// @takes <port> <type>` and
`// @makes field` its ports (`fx.ports`); `// @hook <name>` a Python half
(`fx.HOOKS`: the Mandelbrot, the dream, Flow, Accumulate, the Style, the
Transfer); `// @pair` and
`// @volume` two or three params drawn as one pad. There is no bypass or
mix over every effect. `// @order <n>` is read only by the migration
(`graphmigrate`), to place an old file's effect; where an effect sits is
its wires.

An effect node (`<file>.<n>`) holds the knobs; its **slots**
(`<file>.<n>.slot.<k>`, `"slots": k` on its entry, 1–8) are its pictures,
each an `Effect` node over its own `image` and `aux` with the node's one
set of knobs and one clock. A slot is **off** this frame when its node is
not `FxState.live` (switched off, or at mix 0) or its file never compiled:
it is read through — it paints its input straight into its consumer's
framebuffer, no pass, no texture. **On**, it paints its input into a
texture of the effects' pool and runs its pass (`FxChain.run_one`) from
there into its consumer's framebuffer; read by two nodes, its picture is
made once into a pool texture held for the frame and shown 1:1 into each.
The pool (`FxChain.pool`, sized by `Graph.pool`) is half-float textures:
none without an effect, two for straight runs (they alternate however long
the run), one more per held picture and per `aux` painted; a held texture
is never handed to a consumer that paints into it (`graph._spare`).
Switching an effect on or off changes no node and rebuilds nothing.

**Coarse and fine through tapers**: every effect's `speed` is on a signed
exponential taper (`fx.T_SPEED`: 401 detents, the stop in the middle, ±1×
140 steps out at 20 a doubling, ±8× at the ends, ±0.008× one step from the
stop — 0.05× is a third of the way up the positive half), and a `@param`
line flagged `amount` (`// @param 0 2 0.2 amount "Amount" …`: a float from
`lo` 0, neither `log` nor `wrap`) puts its param on a zero-safe log taper
(`fx.amount_taper`: 0 off, then ten doublings up to `hi`). The shape
params (`reach`, `scale`, `cells`, …) stay `log`, and `mix` linear. A
route's depth onto one of these is measured along the taper; the
migration tool converts an older file's (`tools/migration/retaper.py`).

**No shader multiplies time by a param.** `u_phase * u_drift` reads as a
rate, but `u_phase` is the integrated clock, so a knob step of Δdrift
shifts the field by `phase × Δdrift` — whole screens, hours into a set.
A rate-like param is integrated by the host instead: `// @clock
<uniform> <rate-param>[*<rate-param>…] [period]` at the top of an effect
file declares a phase `FxState.advance` moves every frame by `speed ×
<rate-param> × dt` (the rate is one of the file's own `@param` keys, or
a product of them, each once — warp's `drift*scale`, its scroll counted
in noise cells so a scale step re-zooms and slides nothing; the effect's
speed fader still scales it), wrapped to `[0, period)` when a period is
given (`tau` or a number; for a shader reading it through `sin` or
`fract`), running on when not (a scrolled noise field has no period).
fx.py declares the uniform beside `u_phase` (the file must not) and binds
it each pass. `// @clock <uniform> <spin> down <dive>` is a phase carried
down an endless zoom (`ladder.carried_step`). The phases live on
`FxState.clocks` (per instance; kept across an edit that keeps the clock).
`tests/shader_lint.py` is the detector — a product of a time symbol
(`u_time`, `u_phase`, `u_ptime`, a `@clock` uniform, or a local carrying
one) and a param symbol (an `@param` uniform, the patterns' `m_*()`
accessors, or a local carrying one), with every call but a constructor
opaque, so `u_amount * sin(u_phase)` is an amplitude and passes — and
`tests/render/test_effect_clocks_and_tapers.py` holds every shipped
effect file and the face programs to it, against an allowlist of exact
(shader, param) pairs. `pattern.1.media_rate` and `instances.<n>.rate` are
integrated Python-side (`ViewState.integrate`), and
`tests/render/test_field_of_copies.py` pins that render.py and field.py
read no rate. `tests/uv_flow.py` is the continuity harness: an effect run
over a UV-encoded source gives its sampling field exactly, and the mean
displacement between consecutive frames on the frame a param is stepped is
compared with the still frames' — bounded (the speed, a `@clock`) or a
jump (`u_phase * u_drift`).

**The palette** (`shaders/fx/palette.glsl`). Off and at `@mix 0` by
default, so switching it on changes nothing until its mix is raised.
`mode` is a `@param choice` (an enum, drawn as a picker). **compress** maps
the whole HSV cylinder onto the closed slice `hue_from` → `hue_to`
(degrees, up the wheel, through 360 when `to` < `from`; `from = to` one
hue, 0 → 360 the whole wheel) turned by `hue_turn` (added to both ends,
wraps — what a hand sweeping the hue rides), `sat_from` → `sat_to`,
`val_from` → `val_to`: saturation and value by a linear map, never a
clamp (`from > to` inverts); the hue by the triangle fold (red on
`from`, cyan on `to`, no seam) for arcs up to 180°, its peak sliding
towards the far red above that so 360° is the identity. The defaults are
the whole cylinder, so on at mix 1 changes nothing on an opaque ground
(on a see-through one the premultiplied colour is scaled by alpha once
more). The migration tool lifts a file with the fold's older ids
(`tools/migration/palettecompat.py`). **gradient** maps brightness through
the first `anchors` (2–4) of four anchor colours, `a1`–`a4` hue / sat /
val, a grey ramp by default. On a see-through ground the result is scaled
by the pixel's alpha. The `fx` group has no module presets
(`library.NO_PRESETS`). The effects folder is polled every 30 frames
(`fx.RELOAD_EVERY`); a parse error keeps the last version, a compile error
skips the pass.

**The dream** is an effect file (`shaders/fx/dream.glsl`, `// @hook
dream`, its Python half `dreamhook.py`): Deep Dream on whatever picture is
wired in. Its pass pulls the worker's newest result, submits its input
(read back once, at its own size: a resize before it sets the cost) when
the worker is free, and draws the result, or its input until the first
result lands. Its knobs are `dream.<n>.k` ("Hold": 1 dreams each picture
anew, lower keeps what it dreamed and dreams it again), `layer` (every conv
layer of VGG16 and every block of GoogLeNet, 25, `dreamhook.LAYERS`, with
words on each, `dreamhook.LAYER_INFO`), `steps`, `step` (strength × passes
held at or under 1.5 × Hold), `jitter` and `octaves`. The worker
(`dream.DreamWorker`, torch, MPS when available) runs on its own thread
while machine.json's `dream.enabled` is on; one instance holds it at a time,
and another, or any with no worker, passes its picture through and says
so. The weights (one file per net, VGG16 528 MB, GoogLeNet 50 MB) are read
from `weights_dir` (default `<library home>/weights`), then torch's hub
cache, and downloaded there on first use. A net is read once a run: every
layer of it is a cut of the same loaded stack, so a change between layers
of one net is instant.

**The Style** (`shaders/fx/style.glsl`, `// @hook style`, `stylehook.py`)
redraws a picture in the look of another: footage into `image`, a patch into
`aux`. The patch's shapes go into the picture's small and medium features; its
largest never change and none of the patch's layout shows. Its knobs:

| Knob | What it does | Where |
|---|---|---|
| `marks` (Mark size) | how large the marks are, 0.75 dense lines to 2.2 bold shapes: the size the patch is read at | worker |
| `medium`, `fine` | how much features of that size change, 0 to 1.5 | worker |
| `colour`, `light` | from the picture's own to the patch's | shader |
| `reach` | from where the picture has strong detail to everywhere | shader |
| `steady` | how much of the last result stays, moved as the picture moved | worker |
| `freeze` | keeps the look the patch has now | worker |
| `quality` | the sizes it draws at (`stylenet.SIZES`): its rate, and the marks | worker |

Bold patches with strong light against dark that fill the frame work best; thin
wireframes and small shapes on black give little. The worker
(`stylework.StyleWorker`) is a process, so its Python never holds the frame
thread's lock; its first picture starts it, which imports torch, and a minute
with none ends it. One instance holds it at a time; another, one with nothing
on `aux`, or any with no worker passes its picture through and says so, as it
says what it is downloading or why it failed, on its strip. The network is the
authors' own (Ghiasi and others, 2017); `styleweights` downloads their 600 MB
checkpoint on first use, keeps the 44 MB it needs as `style.npz` in
`weights_dir`, and needs no TensorFlow. `tools/style_bench.py` times it.

**The Transfer** (`shaders/fx/transfer.glsl`, `// @hook transfer`, `transferhook.py`)
redraws footage with Stable Diffusion while a patch pushes its light and dark:
footage into `image`, best a media channel playing a file and wired straight in, and the
live patch into `aux`. Say what the footage shows in **prompt**, turn **prepare the
clip** on and let it finish, then play the control. Before that it works too, slower:
each new frame of footage is prepared as it comes.

| Control | What it does | Prepares again |
|---|---|---|
| `amount` (Amount) | from the footage as it is to all of the change | no |
| `smoothing` | how much of the control's last picture stays | no |
| `scale` | how large the control lies on the footage: 1 is the whole of it once | no |
| `detail` | which of the control's shapes act, the broad or the fine | no |
| `material` | how closely new shapes are made of what the footage shows near them | no |
| `follow` | how far the control bends along the footage's own light and dark | no |
| `prompt` | what the footage shows | yes |
| `freedom` | how much the network may make up | yes |
| `quality` | its size and passes (`transfernet.AREA`): its rate | yes |

Set the prompt, Freedom and Quality on a paused frame, then prepare: each setting of them is
a set of prepared frames of its own, and one gone back to is still there. A clip's frames
are prepared at 8 a second of footage (`transferclip.PER_S`), about 33 MB each (18 at
fast), in `media-cache/transfer/`. `tools/transfer_bench.py` times both halves.

- **The strip** (`ui_fx.strip`) is a selected effect node's view in
  GRAPH's side pane: every param of that node, with where its path ends
  (`ui_fx.groups`) in its title's note, and the `why_idle` notice for a
  cause the strip does not show (Faces off). It packs params that share a
  stem and end `_lo`/`_hi` or `_hue`/`_sat`/`_val` onto one row
  (`ui_fx.strip_rows`), and the palette shows only its open mode's rows
  (`ui_fx.HIDDEN_BY_MODE`; the hidden ones stay routable). There is no
  page listing every effect.
- **Adding and wiring are on GRAPH.** The right-click picker adds an
  effect (`acid.2`, …) or a switch **unwired**, faint and "reaches
  nothing", where the menu opened. A free effect dropped on a picture
  cable is **inserted** into it — the cable's picture into its `image`
  port, its output on into the port the cable fed (`Edit.place_effect`;
  the cable's right-click menu offers "insert ▸"). While a node is dragged
  the canvas shows what letting go will do (`ui_graph.onto_plan`): the
  cable it will go onto — of those through its box, the one nearest its
  centre — is thick gold; every other cable dims. One it may not take dims
  with the rest, the reason beside the pointer; nothing lit, nothing
  happens. Two cables as near as each other open a chooser. An effect
  already wired only moves on the canvas; **⌘-drag** lifts it out of its
  chain onto the cable it is let go on (one undo step). A free modifier
  drops onto a route or a modifier input the same way. **Option-drag** on
  the background box-selects cables (a plain box selects nodes).

### Saving, new patches and golden frames

**Saving and migrating.** Every save is the newest schema,
`hyperspace.loadable/28` (`loadable.SAVE_SCHEMA`; `LoadedPatch.document`):
the wired frame the load or the GRAPH page landed (with nothing loaded,
the factory frame `framewords.factory_wiring()`), the node and canvas ids,
every value the registry holds, the `media` section, no retired id; loaded
and saved untouched again, a file is the same bytes. A load reads that one
schema and refuses any other whole, in words naming the tool
(`schema.refusal`, `schema.old_words`). **Migrating a library:**
`tools/migrate_library.py` (dry run by default; `--apply` backs the
library up to `~/Hyperspace/library-backup-<stamp>/` first, then rewrites
each loadable patch in place, atomically: lifted by `tools/migration/`
(`graphmigrate.migrate`, `migration.loadables.migrate`, which turn an old
look-back or dream into their parts: `graphmigrate.lookbacks`,
`graphmigrate.dreams`), then loaded and saved by the app
(`headless.resave`), written only where it loads, is a fixed point and
draws what the lifted file draws on the golden rig
(`golden_frames.picture`); `--force NAME` writes one anyway).

**A new loadable patch** (`LoadedPatch.new`) is the library's fresh values,
routes cleared, the desk written as the default patch layer
(`loadable.fresh_desk`), and the factory frame; it is named `untitled` and
dirty until saved. **The default patch** (`LoadedPatch.default`) is that
same look named `hypercube`, landed by `Deck.build` when the meta
controller names no startup patch (or names one that is gone), with no undo
step — so the app comes up on a tesseract turning in the scene instead of a
black frame. It is unsaved like a new patch but clean against the look it
just landed, so the dirty dot lights at the first move rather than at the
launch, and it carries **no layout**, so GRAPH lays every node out by its
cables (`ui_graph.tidy` forgets the stored positions for the same picture).
**A patch opened from no file is never saved over one**: while
`LoadedPatch.unsaved` stands — the blank patch and the launch's default —
the strip's save acts as the as chip and asks for a name
(`Library.unsaved`, read through the control API's `Surface.library`), so a
library that holds a `hypercube` (or an `untitled`) keeps it. The flag is
the landing's: the undo marks carry it (`library.Marks`), so undoing New
hands back a patch that has a file and its save writes that file.

**Golden frames** (`tools/golden_frames.py`, `tests/golden/frames/`).
Each fixture loadable patch under `tests/fixtures/presets/`
(`golden_frames.FIXTURE_LOADABLES`) is copied into a throwaway home and
loaded through the real `LoadedPatch`, with two synthetic hands
(`tests/fake_hands.py`: the left open, the right a fist) present through
the real `HandsIO`, the LFOs and the analyzer at rest, the dream off, and
drawn for 8 frames at 1/60 s on a pinned clock at 960×600, dpr 1, on two
outputs at once, the window's picture mute on and off (`STATES`); output
1 4× MSAA like the window. A golden is the SHA-256 of the full-resolution
RGBA frame, with a quarter-size PNG per distinct picture and the end each
output showed. `tests/render/test_golden_frames.py` compares every hash
exactly on the `GL_RENDERER` they were recorded on ("Apple M3 Max") and
skips with a note on any other renderer, or while no goldens are
recorded. The tool:

```bash
uv run python tools/golden_frames.py                          # diff against the goldens
uv run python tools/golden_frames.py --only cut-out,hands-glass-only # those fixtures only
uv run python tools/golden_frames.py --record                 # re-record every golden
uv run python tools/golden_frames.py --only hands-glass-only --record   # re-record those, keep the rest
uv run python tools/golden_frames.py --names                  # the fixtures' node names only
```

A diff that finds moved frames prints `MOVED …` per frame and writes a
contact sheet (golden | now | difference ×4) to
`docs/plans/assets/26-render-graph/golden-diff-<tag>.png`; it refuses to
diff on another renderer. Re-record only what a change moved, on the gate
Mac, and name each moved frame and its one reason in the commit and the
PR; a moved frame for a change that should move nothing means the change
is wrong.

## 3. Running it

```bash
cd hyperspace-python
uv sync                 # every dependency, torch for the dream included
uv run hyperspace       # the render window and the control window
```

Two windows open: the **render window** (pure output, for the projector
or the glass; the mouse turns the target, ⇧-drag or right-drag pans, scroll zooms
about the cursor) and the **control window** (the panel, the desk
diagram, the cheat sheet). Keys work from both, and from every extra
render output; while a text field in the panel is being typed into, keys
go to the field. More render outputs come from the display rows (§14).

- **Quit:** Esc or Q, or close any window. **Ctrl-C** in the terminal is
  the same quit: the frame it is on finishes and the one teardown runs —
  the window placement saved, every adapter and the audio stream closed,
  the windows destroyed. It never raises `KeyboardInterrupt` through the
  frame. A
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
  hung show into a wait with nothing behind it (as on a
  `pthread_mutex_lock` deadlock). The cost is that a SIGTERM skips the
  teardown; a Ctrl-C does not, and Ctrl-C is how a set ends.
  `tests/contracts/test_kept_for_other_parts.py` holds both halves, in CI's merge gate.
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

**Controllers on another computer.** What is plugged into a second computer
plays the engine on the first. Both need this repository at the same build,
with `tools/build_channel.sh` run, and the same network; use a cable where a
delay matters. Once: on the engine's SYSTEM page press *Pair a computer*, and at
the other type the line it shows (`hyperspace sources pair <computer> <code>`).
Then, whenever it should play, run `hyperspace sources run` there, and leave it
running: it finds the engine again by itself after either restarts. Its desks,
pads, hands, Kinects, sound inputs and cameras are listed beside this computer's own; a sound input's
name ends in where it is (`Microphone@studio`). It does not run beside an engine on
the same computer, which reads that hardware itself. The engine is heard at TCP
ports 47800, and 47801 while a code is shown: a firewall has to let those in.

`uv run hyperspace --laptop` (or `--single`) opens output 1 as a plain
window on this screen and no later output, and leaves the display rows and
the window memory alone (`config.laptop`; SETUP).

## 4. The home folder

Everything the app writes lives in two places: the **home**,
`$HYPERSPACE_HOME` (default `~/Hyperspace`), created on the first launch,
holds this Mac's own files; the **library** holds the loadable patches and
the groups, and is the folder `library.path` in the home's `machine.json`
names — typically a cloud-synced one shared with someone (see "The shared
library" below). With no `library.path` there is no library: nothing lists
and every save is refused in words; the home is never a library. Nothing
ships with the app: every file in the library is yours. All formats are
plain JSON with a `schema` string, and the library is watched: edit a file
in an editor (or let a cloud client sync one in) while the app runs and the
loaded patch follows within a couple of seconds. In code, `Library.home` is
the library root and `Library.machine` the home.

**The library** (`Library.home`):

| Path | What it is | Format |
|---|---|---|
| `loadable/<slug>.json`, `loadable/<folder>/…/<slug>.json` | Your loadable patches (§10), in folders you make in Finder if you like: one in `loadable/party/` is named `party/<its name>`. A hidden folder (`.cache`) is not read. `<slug>.png` beside one is its thumbnail. | `hyperspace.loadable/28` |
| `patches/<slug>.json`, `patches/<folder>/<slug>.json` | Your spawnable patches and groups: GRAPH nodes and their boundary, spawned into a loadable patch, never loaded, and a group's analyzers (`analyzers`, §13). Written only by **save as patch…** / **update patch**. Module presets are patches of one param group, in `patches/<group>/` (`patches/band/`). | `hyperspace.patch/18` |
| `playlists/<slug>.json` | The playlists. | `hyperspace.playlist/1` |
| `media/` | The shared media (§5, "Media"). | any picture or video |

**The home** (`Library.machine`; never in a shared folder):

| Path | What it is | Format |
|---|---|---|
| `machine.json` | This Mac's state, a namespace per owner (`machinestore.py`, §5): the meta controller (`meta`: its values, pads, rows, players, analyzers, groups, own devices), this Mac's device settings (`devices`: the Leap's options and calibration, the display rows and surfaces), the config (`library.path`, `output`, `record`, `dream`, `trackpad`, `totem`, `segment`, `poi`), and what this Mac remembers (`library`: the recent patches and what a launch opens; `panel`; `windows`; `publish`: which outputs this Mac sends over NDI, §5 "Media"). | `hyperspace.machine/1` |
| `navigation.json` | The panel's navigation rows where they differ from its factory rows (`ui_nav.py`). | `hyperspace.navigation/1` |
| `trash/<group>/[<folder>/]<slug>.<YYYYMMDD-HHMMSS>.json` | This Mac's trash: copies of library files taken before an overwrite, delete or rename, under the folder each came from (`trash/loadable/party/…`). Never in the shared folder, never watched. | as the original |
| `stall.log` | The watchdog's log (§15). | text |
| `weights/` | The dream's, the Style's and the Transfer's pretrained network weights, downloaded on first use. | binary |
| `media/` | This Mac's media files, ids `local:<relative path>` (the shared ones are `<library>/media/`). Subfolders are groups. | any picture or video |
| `media-cache/thumbs/`, `media-cache/proxies/` | 160 px thumbnails and the MJPEG scrub proxies of clips ≤ 600 s, keyed by id + size + mtime. Never in the shared folder; safe to delete (made again). | PNG, MJPEG |
| `media-cache/transfer/<clip and settings>/` | A clip's frames as the Transfer's network prepared them, 8 a second, about 33 MB each; the clips least lately used go past `transfer.cache_gb`. Safe to delete (made again). | torch |
| `shape-cache/shapes.bin` | Every shape's built geometry (`shapestore.py`, §1), about 6 MB, under a key of the code that builds it. Safe to delete (built again, off the engine). | its own (`shapestore.FORMAT`) |
| `ndi/ndi-config.v1.json` | Written only when the `ndi` device's settings list `extra_ips`; NDI reads it through `NDI_CONFIG_DIR`. | NDI's JSON |

An older build's files — `config.toml`, `bindings.json`, `hands.json`,
`players.json`, `<library>/installs/`, `<library>/devices.json`,
`displays.json`, `surfaces.json` — are read by nothing in the app.
`tools/migrate_library.py --apply`, run once on each Mac, lifts them into
`machine.json` and the library's current schemas; the app refuses an old
file in words naming that tool.

### What the app may rewrite, move or delete

| File | When | Kept first |
|---|---|---|
| `loadable/<name>.json`, `patches/<name>.json`, `patches/<group>/<name>.json` | A save over it, ⇧F1–F8, × in the PRESETS browser or its patches list, a rename, **update patch**. Never a load or a spawn. | A copy in this Mac's `trash/<group>/[<folder>/]`. A save goes on if the copy fails (and says so); a × or a rename is refused. A save that writes the same text adds nothing. |
| `<group>/…` | Restore from the trash. | Nothing to keep: a restore never writes over a file — a taken name restores as the next free name. |
| this Mac's `trash/**` | **Empty trash.** | **Nothing. Emptying the trash is the one action in the app that keeps no copy.** It deletes exactly the files its popup lists as this Mac's, after a second click. |
| `machine.json` | The meta controller's namespace `SAVE_S` (2 s) after its last change and at quit (`metastore.Saver`); its rows (`meta.desk`) when they change; the players at a move; a device setting or display row when it changes; the windows at every quit and Cmd+R; the recent patches at a patch load or save; a panel setting changed. | Nothing (machine state). A file of another schema is never written over. |

Every library write is atomic: the text goes to a dot-named temp file
beside the target (never `*.json`) and replaces it in one step, so a cloud
client never syncs a half-written loadable patch. `machine.json` is written
the same way, under a lock, one namespace merged into what the file holds.

### The trash

`library.to_trash` copies a file exclusively (a second copy in the same
second gets `-2`, `-3`), so nothing in the trash is ever overwritten.
The trash is **this Mac's**: `<home>/trash/`, even though the library is a
shared folder, so a × on one Mac never syncs a copy to the other. A copy
sits under the folder it came from
(`trash/loadable/party/trip.20261102-221500.json`). Restore from the
PRESETS page's trash popup — back into that folder, the next free name if
the name is taken there — or copy a file back into
`<library>/<group>/[<folder>/]` under its plain name.

### The shared library

`library.path` points the library at a folder of its own — typically one
in a cloud drive (Dropbox, iCloud Drive, Google Drive, Syncthing; the app
does not care which) that two people share, so a loadable patch either of
them saves shows up on the other's machine. The home's files stay in the
home. `tools/move_library.py DEST` copies an existing library into the
folder once (never over a file) and prints the `library.path` line to put
in `machine.json`; [SETUP.md](SETUP.md) has the steps.

- **Missing folder.** If the folder is not there at launch (a drive not
  mounted, a typo), the app never creates it and never falls back: a
  warning says so, the SYSTEM page's library line reads "not found, saves
  are off" in red, nothing lists, and every save, delete, rename or
  restore is refused with "shared library not found at … — not saved".
  Fix the folder or the path and restart.
- **Conflict copies.** When both machines save the same loadable patch while one
  is offline, the cloud client keeps both, e.g.
  `hi-frek (Dan's conflicted copy 2026-10-14).json` with the same name
  inside. The file whose stem is the name's slug keeps the name; the other
  is listed under its file stem. Load both, keep one, delete the other.
- **History.** The cloud service keeps file versions; there is no git in
  the library (a `.git` inside a cloud folder is a known corruption risk).
- **iCloud / Dropbox.** Mark the folder "Keep Downloaded" / "Available
  offline": an evicted file is invisible to the app.
- **Both Macs on one library run the newest build.** Every save is the
  newest schema — a loadable patch `hyperspace.loadable/28`, a patch
  `hyperspace.patch/18` — and the app reads those only: an older file is
  refused whole, in words naming `tools/migrate_library.py`, and left as it
  is; a newer one says to update this build. To move a whole library —
  **both Macs updated together, a backup first** —
  `uv run python tools/migrate_library.py` (a dry run: every loadable
  patch's check and what each step would write), then `--apply`: it backs
  the library up to `~/Hyperspace/library-backup-<stamp>/` and this Mac's
  machine files to `~/Hyperspace/machine-backup-<stamp>/`, lifts this
  Mac's old files into `machine.json`, measures the unmarked route depths
  along the effect tapers, lifts every older patch and module preset, and
  writes every loadable patch — every folder down — as `/28`, each checked
  to load, to be a fixed point and to draw what the lifted file draws. The
  steps that lift each schema live in `tools/migration/`, and the app
  imports none of them.

## 5. `machine.json`

This Mac's state, one file in the home (`machinestore.py`): schema
`hyperspace.machine/1`, a namespace per owner (`machinestore.OWNERS`).
There is one reader (`machinestore.read`: lenient, never raises — no file,
a file that does not parse or a namespace that is not an object is an empty
namespace) and one writer (`machinestore.write`, `keep`: one owner's keys
merged into its namespace under a lock, every other namespace as the file
has it). A file of another schema is never written over, and its words name
`tools/migrate_library.py`. Nothing is cached: each read opens the file.
**A hand edit is for when the app is closed**: the app writes its own
namespaces while it runs, and its next write of one may go over an edit
made meanwhile.

| Namespace | Owner | What it holds |
|---|---|---|
| `library` | `library.py`, `config.py` | `path` (the library folder, config); `recent_patches`, `launch_opens` (what this Mac remembers) |
| `panel` | `ui_pane.py` | the panel's settings (GRAPH's side-pane width, whether it is open) |
| `windows` | `placement.py` | where the control window and each render output were at the last quit (§14) |
| `meta` | `metastore.py`, `routing.py`, `players.py` | the meta controller (below) |
| `devices` | `devicesettings.py`, `displays.py`, `surfacelist.py` | this Mac's device settings, by role (below) |
| `computers` | `computers.py` | `paired`: public key → name, the computers whose controllers, Kinects and sound inputs play here; `engine`: `host`, `key` and `name` of the one this computer's play (§3). The secret key is not here but in `<home>/computer.key`, mode 0600: whoever has that file is this computer, so never copy it |
| `publish` | `media/publish.py` | `ndi`: output number → the NDI sender name this Mac last chose on OUTPUT, "" off (`load_here`, `save_here`; §5, "Media") |
| `output`, `record`, `dream`, `style`, `trackpad`, `totem`, `segment`, `poi` | `config.py` | the config (below) |

### The meta controller: `meta`

The meta controller is per Mac and saves itself (`metastore.py`): there is
no Save for it and nothing to open. `library.MetaState` (`lib.meta_state`)
holds it as it runs; the main thread offers its state as often as it likes
(`metastore.Saver.offer`), and a worker writes it through
`machinestore.write` `metastore.SAVE_S` (2 s) after the last change, so a
burst of edits is one write; `flush` writes what waits at quit. The frame
thread never touches the disk. A write that fails is kept and tried again.
Its keys (`metastore.KEYS`):

| Key | What it holds |
|---|---|
| `values` | the shared meta params' bases (tempo, the hands' feel, the analyzers' tuning `band.<id>.*`, output), id → value |
| `modules` | each shared meta group's module preset, by name or inline |
| `bank` | the desk's pads: `library.SLOTS` (24) loadable patch names or null, written as far as the last filled one |
| `startup` | the loadable patch Home and a launch bring up, or null |
| `plays` | the playlist a launch starts, or null |
| `layout` | GRAPH's positions of the meta controller's nodes |
| `analyzers` | the analyzers by id, each `{"source", "taps", "name"}`: `source` a device catalog role, `taps` `[channel, gain]` pairs (§13) |
| `groups` | each spawned group's meta members, by the group's patch name, `{"patch", "members", "name"}` (`groupmeta.py`) |
| `bridge`, `osc`, `midi_out` | its own devices: the bridge's keys, and each OSC and MIDI-out device's by role (below) |
| `clouds` | each recorded point cloud's keys by role (kind `cloud`; DEBT `clouds-in-the-meta-controller`) |

Two more keys are written by their own owners, never by the saver:
`meta.desk`, the meta controller's rows — keys, the gamepad's buttons, the
APC40's invariant and global-layer rows, Learn sink's sink rows
(`routing.DeskPlace`, `routing.DESK`; factory rows from
`hyperspace/bindings.default.json`, schema `hyperspace.bindings/18`); and
`meta.players`, who holds which controller and each player's duty
(`players.py`, `players.KEY`), written only when someone moves or registers
a player. Undo of the meta controller is its own stack (`undo.push_meta`,
`MetaState.mark`). A key that is missing or does not read as its type is its
empty value: a fresh Mac starts on the defaults.

### Device settings: `devices`

Facts about one physical unit on this Mac, keyed by role
(`devicesettings.py`). A unit's settings are its catalog model's
`defaults` with this Mac's entry laid over them, key by key
(`devicesettings.settings`); `devicesettings.keep` writes only what differs
from the default. None is ever needed to make a device work, and none says
whether a device exists.

```json
"devices": {
  "leap":       {"mode": "screentop",
                 "calibration": {"schema": "hyperspace.hands/3", "axes": {}, "box": {}, "units": {}}},
  "ddj-flx4":   {"idle": {"lights": "ddj-flx4", "after": 30}},
  "kinect-one": {"pipeline": "auto"},
  "ndi":        {"extra_ips": ["192.168.1.50"]},
  "displays":   {"TV #2": {"target": "output.2", "fullscreen": true, "flip_x": false, "flip_y": false}},
  "surfaces":   {}
}
```

- `devices.leap` holds the Leap's options (`hands/core.py` `DEFAULTS`:
  `mode`, `dofs`, `out`, `channel`, `cc`, `presence`, `note`,
  `min_confidence`, the pinch keys, `tape`) and its whole calibration,
  `devices.leap.calibration` (a `hyperspace.hands/3` document, read and
  written through `devicesettings.Place` as a file would be; §12).
- `devices.displays` is the display rows (`displays.py`, §14);
  `devices.surfaces` each display's projection surface (`surfacelist.py`).
  Both are written through a `metastore.Saver` with the `devices` owner.
- A MIDI desk's keys: `profile` (`"apc40"`, or `"generic"` — the
  catalog's default for any desk but the APC40), `idle` (its idle lights,
  [SETUP](SETUP.md)). A pad's: `light` (`"#rrggbb"`), `player` (0–5),
  `hid`, `usb`, `tape`. A Kinect v2's: `pipeline` (`"auto"`: OpenCL, then
  the CPU). The app's own `ndi`: `enabled` (Find NDI's switch) and
  `extra_ips` (senders on another subnet).

### The config: `output`, `record`, `dream`, `style`, `trackpad`, `totem`, `segment`, `poi`, `library.path`

Read at a launch by `config.load` (`config.SECTIONS`), each key checked:
every key has a default (`config.DEFAULTS`, `config.SCREEN`; the totem's,
the poi's and the segment's in their modules), a value of the wrong kind is
its default with a note on stderr and the SYSTEM page — never a dead
launch — and a namespace holds only what differs on this Mac. The SYSTEM
page shows the notes but edits none of the keys (DEBT
`config-keys-not-on-the-system-page`): set them in `machine.json` with the
app closed. `config.py` still reads an older `config.toml` for
`tools/migrate_library.py` alone (DEBT `config-toml-reader`).

```json
"library": {"path": ""},
"output": {
  "overlay": false,
  "monitor": -1,
  "control_monitor": -1,
  "fullscreen": false,
  "on_start": false,
  "passthrough": true,
  "bg": 0.0,
  "alpha": 1.0,
  "keep_awake": true,
  "render": "1080p",
  "flip_x": false,
  "flip_y": false,
  "syphon": "",
  "ndi": "",
  "window": true,
  "unplug_hold_s": 3.0,
  "screens": {"1": {"name": "glass", "monitor": 1, "fullscreen": true,
                    "picture": true, "dim": 1.0, "flip_x": false, "flip_y": false,
                    "syphon": "", "ndi": "", "window": true}}
},
"record": {"folder": ""},
"dream": {"enabled": true, "device": "auto", "precision": "fp32", "weights_dir": ""},
"style": {"enabled": true, "device": "auto", "precision": "fp32", "weights_dir": ""},
"trackpad": {"multitouch": false},
"segment": {"backend": "auto", "weights_dir": "", "device": "auto"}
```

- `library.path`: `""` is no library; `~` is expanded and a relative path
  is relative to the home; anything but text is `""` with a note.
- `output`: `overlay` allows overlay mode at all (false: the render window
  is always opaque and T does nothing); `monitor` / `control_monitor` the
  screen each window opens on — a name (`"MStar"`, `"MStar #2"`) or an
  index, −1 where it was last; `render` the render cap (`"full"`,
  `"1440p"`, `"1080p"`, `"720p"`); `keep_awake` keeps the Mac out of the
  screensaver and sleep while the app runs; `syphon` / `ndi` publish
  output 1 under that name; `unplug_hold_s` how long a window waits for its
  display to come back (`hotplug.py`). `bg`, `alpha`, `on_start` and
  `passthrough` are overlay's.
- `output.screens`: optional, one object per render output by its number
  from 1, at most four (`outputs.MAX_OUTPUTS`); a gap in the numbers ends
  the list there. With it, output 1's entry gives `monitor` and
  `fullscreen` (the scalar ones are ignored with a note); `overlay`,
  `on_start`, `passthrough`, `bg` and `alpha` stay scalar and are output
  1's alone. `dim` under 0.1 is 0.1, with a note. An unknown key in an
  entry is a note. `monitor`, `control_monitor`, `fullscreen` and `screens`
  only **seed** the display rows (`devices.displays`), the first launch
  whose store holds none; from then on the rows say (§14).
- `record.folder`: where a recording of output 1 is saved (`""`: the
  library's).
- `dream`: `enabled` (false: torch is never imported), `device` (`"auto"`
  is MPS when there, else the CPU; `"mps"`, `"cpu"`), `precision`
  (`"fp32"` or `"fp16"`), `weights_dir` (`""` is `<home>/weights`).
- `style`: as `dream`'s; `device` `"auto"` is an AMD or NVIDIA GPU, else
  Apple's, else the CPU (`"cuda"` is AMD's too: ROCm's torch calls it that).
  Its process starts with its first picture, so enabled it costs nothing
  until a Style draws.
- `transfer`: as `style`'s; `precision` starts at `"fp16"`; `cache_gb` (40) is the
  most its prepared clips take on disk.
- `trackpad.multitouch`: every trackpad contact from a private framework,
  so the GRAPH canvas pans and zooms from one gesture; off, the public
  scroll and pinch stand.
- `segment`: `backend` (`"auto"`: Vision on macOS, else torch; `"vision"`,
  `"torch"`), the torch backend's `weights_dir` and `device`.
- `totem`, `poi`: the totem's and the poi's own keys (`totem.py`,
  `poi.py`).

### Media

Pictures, videos and live feeds go onto channels, each named by a letter
(`media.channels.CHANNELS`; which a deck has is its patch's graph's). A
source is picked into a channel's bin from the channel's side pane on
GRAPH: an empty cell opens the source picker.

- **Folders.** `<library>/media/` is the shared folder (in the cloud
  folder, so both Macs see a file dropped into it; with no `library.path`
  there is none) and `<home>/media/` is this Mac's. Both are scanned
  every 2 s: a dropped file appears without a relaunch, a removed one is
  `missing`, a cloud placeholder is `fetching`. A file added from anywhere
  (**Add file…**) is `file:<absolute path>`; **Copy to shared** turns it
  into `shared:`. A loadable patch that names a `local:`, `file:` or live source
  this Mac lacks loads, shows black for it, and the footer's **N channels
  missing media** lists it.
- **Formats.** Stills: png, jpg, webp, bmp, tiff, heic. Video: mp4, mov,
  m4v, webm, mkv, avi, gif (see `media.adapters.VIDEO_EXT`).
  Files are decoded to at most 1920×1080, live feeds to 1280×720.
  There is no sound.
- **Live feeds** are the app's own devices, always listed
  (`detected.OWN`): `ndi` (its device setting `extra_ips`,
  `["10.0.0.5"]`, for a sender on another subnet, is written to
  `<home>/ndi/ndi-config.v1.json` before NDI's program (`ndisource`) loads `cyndilib`; unverified
  against a real second subnet, and a change after NDI was first loaded
  needs a restart), `syphon` and `camera` (macOS asks for the camera on the
  first open; a refusal is `error: camera permission (System Settings ▸
  Privacy & Security ▸ Camera)`). NDI over a venue's Wi-Fi is hungry (full
  NDI ~100 Mb/s at 1080p): bring your own router.
- **Publishing.** `"syphon": "<server name>"` and `"ndi": "<sender name>"`
  in the `output` namespace or an `output.screens` entry publish that
  output's picture (a window at the render cap, `output.render`);
  `"window": false`
  on a later output makes it publish-only (no window). Output 1 always
  has a window. One SYSTEM line per publisher: `ndi out <name> — 60 fps,
  readback 4.0 ms`, in the warning colour with the error on a failure.
- **One Mac's output in the other's graph**, from the panel, no edit, no
  restart. On the sending Mac: OUTPUT ▸ **Send output 1** — an NDI sender
  named `<this Mac> out 1` opens on the next frame (`publish.ask_ndi` →
  `take_ask` in `app._draw_render`); the choice is this Mac's own, in
  the `publish` namespace of `<home>/machine.json` — `publish.ndi`, output
  number → sender name, "" off — written by `media/publish.save_here`
  through `machinestore.keep` (on the pool, never the frame) and read at
  launch by `load_here`; it stands over the `output` namespace's `ndi`
  (`apply_here`). A publish-only output keeps the namespace's
  word. On the receiving Mac: click an empty bin cell in a channel's side
  pane, and on the picker's Live tab press **Find NDI** — it switches the
  app's own `ndi` receiver on in this Mac's device settings
  (`devices.ndi.enabled`); `ndi:<other Mac> out 1` lists within a second or
  two.
  Click it to put it in the cell, and the channel's node on GRAPH is
  the other Mac's picture — wire it like any media. Both Macs on one
  wired router: ~100 Mb/s at 1080p.
- **The GRAPH canvas as a source.** The source picker's Live tab lists
  `panel:graph`, a source of the panel's own (`media.panel`): the node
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
  changes every frame costs no GL object. With the panel hidden (GRAPH
  not drawn) the last frame holds 1 s, then the channel reads black and
  the source says `off page` (read from the panel's own `canvas_px`; its
  picker row's tooltip says why; `lost` is for a page that draws and a
  tap that gets nothing, a minimised window); back on the page it is
  `ready` on the first frame. `replay.py` checks the
  backend's private names it replays with when imported (uv.lock pins
  imgui_bundle).
- **Dependencies** (all in the default install, imported only when a
  source opens): `av` (PyAV, bundles FFmpeg), `pillow-heif`,
  `syphon-python[opengl]` and `pyobjc-framework-avfoundation` (macOS
  only), `cyndilib` (its macOS wheel carries `libndi`; check the NDI SDK's
  licence before shipping a build). A live kind whose library is missing
  says so in its status (`cyndilib not installed`) instead of raising.
- **Both Macs on the newest build**: a loadable patch's media section is
  in every save, and an older build refuses the file by the ladder's
  words (§4, "The shared library").

### Devices

**Devices are detected, never listed.** Nothing on disk says which
devices exist. Every supported device type is a `Model` in the catalog
(`devicecatalog.py`, `devicecatalog.MODELS`: the pads of `pads/models.py`,
`apc40`, `ddj-flx4`, `blackhole-16ch`, `kinect-360`, `kinect-one`), and
each bus has a generic model (`devicecatalog.GENERIC`: midi, pad, audio,
camera, display), so any MIDI port, pad, audio input, camera or display is
a device; USB has none, so a USB device no record names is not one.
`devicecatalog.recognise` gives a found unit its model and `role_of` its
role: **a device's role is what it is, the same on every Mac** — a specific
model's role, or for a generic one the slug of the unit's name (a slug a
model or a player already uses takes its bus as a prefix, `midi-p2`). The
second unit of a role is `<role>-2` (`devicecatalog.seat`).

**Detection** (`detected.py`). `detected.Detector` looks every
`detected.LOOK_S` at which sources are there: each bus is looked at by the
program that reads it (`sourcewatch.PROGRAMS`), never by the engine. Seats: a MIDI
port keeps the seat it took for the run, an Xbox 360 Kinect is seated by
its place in libusb's order (libfreenect's index), an Xbox One Kinect by
its USB serial. An entry is the role, the kind, what tells the device
which unit it is (a MIDI port's name, a pad's `controller`, a Kinect's
`index` or `serial`), over this Mac's settings for the role
(`devicesettings.settings`).

**What the registry watches** is `detected.DeviceSet` (the registry's
`store`): the app's own devices (`detected.OWN`: `ndi`, `syphon`, `camera`,
`control`, the server every source comes in by, which no setting turns off), the meta controller's own devices (the bridge, each OSC,
MIDI-out and cloud device: `MetaState.device_entries`), the detected units,
then the meta controller's analyzers and the audio interfaces they tap.
Every `devices.WATCH_FRAMES` frames the registry asks it whether anything
changed (`DeviceRegistry.watch`) and applies the new list: an unchanged
entry keeps its device, a changed one is closed and opened again, a new one
opens. A list with an entry that will not check is one note, "devices: the
list not applied — … — the old list stands", and nothing changes.
**Plugged in is on**: unplugged, a unit's entry stays for the run, its
device says `lost`, its GRAPH node greys and the rows on it rest until it
is back. A launch lists what is plugged in then.

**The Leap is listed while Ultraleap's service sees a tracker**, which its
program (`leapsource`) asks; its options and calibration are
`devices.leap`. The catalog has no Scarlett or Volt record; they
run as generic audio inputs. **A new device type is a catalog record from
a real probe**: `tools/device_probe.py` prints what each bus reports
(`--out FILE` writes it too), and the records and
`tests/fixtures/devices/found.json` come from those prints on the Macs,
never from guesses; `tests/devices/test_device_catalog.py` holds the
records' rules (unique roles, a kind the registry opens, no two specific
models matching one found unit).

**Kinds** (`devices.kinds`): `midi`, `gamepad`, `hands`, `bridge`,
`midi-out`, `osc`, `cloud`, `kinect`, `kinect2`, `ndi`, `syphon`, `camera`,
`audio-in`, `analyzer`, `control`. Every entry is checked as
`deviceentry.checked` checks one: `role` (unique, no `:`), `kind`,
`enabled` (true unless false), then its kind's own keys filled from their
defaults (`deviceentry.kind_defaults`); `osc` and `cloud` keys pass through
and are checked when the device opens (`osc.Layout`,
`devices.CloudDevice`):

| Kind | Its keys (defaults) |
|---|---|
| `midi` | `port` (the unit's), `profile` (`"apc40"` or `"generic"`), `idle` |
| `gamepad` | `controller` (the unit's), `usb` and `hid` (`true`: it may take a wired 360 pad; one read by hidapi), `light`, `player`, `tape` |
| `hands` | `hands/core.py` `DEFAULTS` |
| `bridge` | `out` (`"IAC"`), `in` (`""`), `encoding` (`"pitch"`), `channel` (0), `cc` (16), `rate` (100), `send` (`["lane@analyzer:*"]`, read once into sink rows, §13), `in_lanes` (16) |
| `midi-out` | `port` (required), `virtual` (`true`: a virtual port of that name when none matches), `carries` (a hands role whose DAW messages it sends), `encoding`, `channel`, `cc`, `rate` (its sink rows' wire, as the bridge's; `deviceentry.MIDI_OUT`) |
| `osc` | `host` (`"0.0.0.0"`), `port` (9000), `axes` (OSC addresses; none), `hits` (addresses; none), `rest` (a number, or one per address; 0), `range` (`[0, 1]`), `timeout` (5 s), `hold` (`true`) |
| `cloud` | `file` (required; relative to the home), `rate` (the file's), `loop` (`true`) |
| `ndi` | `extra_ips` (`[]`) |
| `audio-in` | `device` (by name), `channels` (0: all), `rate` (0: the capture rate) |
| `analyzer` | `source` (a catalog role), `taps` (`[[1, 1.0]]`), `name` (`""`: its role) |

**The meta controller's own devices** are set in `meta` with the app
closed: `meta.bridge` (one object; none is no bridge), `meta.osc` and
`meta.midi_out` (role → keys), `meta.clouds` (role → keys). A hands
device's `out` becomes a `midi-out` entry right after it (`role =
"hands-daw"`, `carries` = the hands' role) unless one carries that role
already (`config._daw`).

**A device that fails** to open (a missing tape or recording, a busy UDP
port, a bad key) is an `error: …` tile and one note, tried again every
2 s five times, then every 10 s, and comes up with no relaunch; one whose
hardware is simply absent is `lost` and looks for it itself. A device
that raises on a frame shows the error on its tile and the hot-reload
toast; the frame and every other device go on. The registry claims
(scheme, role), not scheme: **two pads** both open — the one player 1
holds is the primary (its rows unqualified, `pad:A`, `axis:LX`), another
player's publishes under that player's name (`pad@p2:A`, `axis@p2:LX`,
`players.py`) — but two enabled entries of a kind that cannot qualify are
not: a second hands device is `error: feeds 'hand', which leap already
feeds — not opened`. Each pad reads its own controller; one whose joystick
leaves is `lost` and takes the next free one that appears. Every pad there is
is lent, not owned (`padlink.PadHub`): an entry keeps the one it has while
that is there, else takes the first free one its `controller` names. So a
Bluetooth pad and a wired Afterglow work side by side.

**A recorded point cloud** (kind `cloud`, `meta.clouds`, `file =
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
its full height (`ui_pane.SECTIONS`): the
selection, or one section. A row of chips over the body brings each up —
the selection and the five sections no node leads to (`ui_pane.TABS`:
patches, audio, routing, players, system), then a **sections** chip whose
menu holds the other three (`ui_pane.MENU`: seq, hands, output) — and a chip shows a red dirty dot
where its group has moved off its loaded patch. `Panel.page` is the view, by
index into `ui.PAGE_KEYS` (GRAPH's slot the selection), so ⌘[ / ⌘] step
back and forward through every view, the selection's with the node it showed; a section scrolls in its own body
(2372 × 900 is the control size, `app.CONTROL_SIZE`).
The window is two 4:3 panes: the panel opens at `ui.panel_w`, leaving
the desk diagram left of it a 4:3 slice of the height and the panel
the rest; the desk's column takes at most half (`ui.COLUMN_MAX`) and
the panel beside it is never under `ui.PANEL_W`. On a screen narrower
than the control size the window opens as wide as the screen
(`placement.default_rect`).

GRAPH is the page (`ui_graph.page`); everything else is a view in its
side pane. The sections, by their chips' words (`ui_pane.SECTIONS`; each
is drawn by the `Panel._page_<key>` of its `ui.PAGE_KEYS` key):

| Section | What is on it |
|---|---|
| GRAPH | Not a section: the page itself. Both graphs on one canvas — devices, analyzers, LFOs, modifiers, macros, params under their render nodes, the render graph, the outputs — laid out left to right by their cables, every node collapsed by default, one wire a node pair, the idle macros off the canvas; the routes, the modifiers and the render graph are edited here (below). The tempo is on its head (`ui_tempo`). |
| selection | What is selected on the canvas (`ui_graph._side`): a node's param rows and its own view. The shape's panel and the faces pattern's panel (below); an effect node's strip (`ui_fx.strip`, §2); an analyzer's bands, meters, spectrogram and band strip (`ui_analyzers`); an LFO's rate, scope and output (`ui_lfo`); a route's or a modifier's rows. Nothing selected, an empty view. |
| patches | `Panel._page_loadable` (`ui_loadable.page`): the preset strip (the loaded patch's name ● · new · save · as), the library's warning and error lines, and the browser: every loadable patch as a thumbnail grid by folder (a click loads it on the deck off air), the spawnable patches (rename and ×; spawned on GRAPH, never loaded here) and the trash (§10). The meta controller has no line here: it saves itself. |
| seq | The step sequencer (`ui_seq.py`): run · span · restart, length and swing; the 5 × 8 grid in the APC40's LED colours (the playhead's column in red, columns past the length dimmed); each lane's select, mute and envelope; a strip per envelope, one open, `+ env` for extras. |
| hands | The tracker, the box, the axes and their setup, feel and calibration, the ghost hands (`hands/panel.py`, §12). |
| routing | One page over the loaded patch (`ui_routing.page`): its head (name, dirty dot, save / as, the desk's layer and SHIFT's latch, the last learn and load notes), a pointer to GRAPH (where the routes and the modifiers are edited), the desk rows, the macros, the meta controller's MIDI rows read-only, and a filter (§9). |
| audio | Listen to mic / Listen to video sound (the media mix; while on, a line under it says off air reacts) / Load track / Stop, the device and **rescan**, the channel, the transport. |
| output | The master dim; the display rows, one per connected display: its target, fullscreen, flips and surface (§14); one block per render output (its picture mute, its dim, what it shows in words); **Send output N** over NDI (`ui_media.ndi_send_row`); a window the loaded patch wants that this Mac has not open; the render cap; overlay and its click-through, ground and opacity. |
| system | Status cards (`ui_system.page`): the loud lines (a failed hot reload, a restart needed, the shared library missing, the config unread, the dream worker off); **Performance** (the frame, the decks' GPU per node, the panel's own cost, the vision workers); **devices**: a tile per listed device — its role, its state as a word in a chip (`connected`, `lost`, `off`, `error`), its kind and its last words — analyzers inside their source's tile, a device the loaded patch wants that is not set up a dashed tile; **outputs** published out and the media mixer; **MIDI desk**: knob smoothing, the learn, the desk log; **gamepad**: the sticks' feel and its shape over the feel working live (`ui_feel.py`); **setup & files**: the switches, Restart process, what a launch opens, the library path, a meta controller save that failed, the config's notes. |
| players | The player select screen (`ui_players.py`): ON AIR and OFF AIR lanes, a token per player with the controllers it holds; the mouse moves players between lanes and controllers between players, each move one undo step on the meta controller's stack. |

The other keys of `ui.PAGE_KEYS` (`view`, `faces`, `media`, `camera`,
`lookback`, `fx`, `analyzer`, `playlist`, `fractal`) are retired slots kept
so a binding's stored index still names a slot; each shows the selection
(`ui_pane.section_of`).

**Choosing a control.** A new control is chosen for its value, never left to
the default:

| The value | The control | How an effect file says it |
|---|---|---|
| An amount, size, rate, time, angle or hue | A knob | `knob` on its `@param` line |
| A position: two params that are one place | An XY square, a knob an axis | `@pair`; three, `@volume` |
| On or off | A switch | `@param choice [off\|on]` |
| One of a few | A picker, with pictures where they help | `@param choice [a\|b\|c]` |
| An action that happens once | A button | an extra of its Python half (`fx.extras`) |
| A level that is mixed against others | A fader: a node's Mix, an audio strip | built in; not for a new param |

- **A slider is an exception to argue for** in the change that adds it. "The
  panel drew it that way" is no argument: `Widget.SLIDER` is still what a param
  gets when it says nothing (DEBT `sliders-in-older-strips`).
- **An XY square is for a position only.** Its axes read x and y, so two
  amounts put on one lose their names.
- **Group by purpose.** Past about five controls, set the strip out in sections
  (`SECTIONS` in the effect's Python half, drawn by `ui_sections`): what is
  played live first, set-up last and folded, two knobs to a row, a pair that
  belongs together side by side. The section's risk word must be true of
  everything in it.
- **Fewer is better.** A control that hardly changes the picture is a constant.
- **Look before proposing.** Draw the real panel with the control in it and
  judge it at the side pane's width: labels whole, the main control first,
  nothing to scroll past that is not needed.

The Mandelbrot's strip (`mandel.SECTIONS`) and the clock's controls
(`ui_clock`) are the ones to copy.

**The shape's panel** (`ui_shape.py`: a shape node selected on GRAPH,
under its wireframe), top to bottom (`ui_shape.SECTIONS`): **shape** (the
cell count, the shape's names, the shape menu and the atlas chip);
**transform** (position x / y, scale, yaw, pitch, reset); **spin** (the six
planes, play, the 4D reset, speed, each plane's rate and phase); **look**
(brightness, 4D depth, points / lines / faces / 3D, the opacities, screen
strokes, what the faces show and how several pictures spread over them);
**fractal**, only on a fractal; then any other param of the node. A
shape's copies are its instancing node's (§2, "Instances").

**The pattern panel** (`ui_pattern.py`: the faces pattern node `pattern.1`
selected on GRAPH), top to bottom:

- The pattern **mix**, under the pattern group's preset strip.
- **The patterns**: a chip per pattern, four to a row, each with a small
  live swatch of that pattern on the inputs as they are now; the one on
  show is solid red. Hover: the pattern's one line. Click: show it (one
  undo step). Right-click: `pattern.1.mode`'s menu, to learn a knob that
  steps the patterns. The renderer draws the swatches, one a frame, only
  while the panel is shown (`Renderer.want_swatches`).
- **The pattern on show**: its name and its line, ‹ › at the right (round
  the ends). While `patterns.glsl` does not compile the line is the GLSL
  error (in full on hover; the last good version keeps drawing); while
  Faces is off it is "Faces is off" and a **faces on** chip.
- **INPUTS · <PATTERN>** with **all neutral** (every input back to 1.0, one
  undo step).
- **Eight inputs, two lines each.** First: the name, what it does on this
  pattern, and at the right what drives it — "SUB pushes +0.35", "K3 sets
  it", "macro.4 sets its base", "(off)" — a link to ROUTING filtered to
  that input. An input nothing drives offers **+ SUB** … **+ AIR**
  (inputs 0–5), **+ LFO 1** (HUE) or **+ LFO 2** (SPREAD): a click adds a
  push route at the factory depth into the loaded patch and stays on
  the pattern panel; ⌘Z takes it back. Second: the slider (`base → effective` while
  driven, a white bar at the effective value) and a **1** chip back to
  neutral. On FLAT every row reads "FLAT reads no input", dimmed but
  live.
- **media**: the layer over the pattern, the picture wired into
  `pattern.1.media`: its alpha, size, path, amp and rate, each under its name.
- Any other param of the node (a keyed node's black is clear) under **other**.
- A faint last line: "right-click an input: learn a knob or a hand".


**The GRAPH page** (`ui_graph.py` over the model `graphview.py`, plan
28; `imgui_bundle.imgui_node_editor`, its settings file off). One canvas
for the modulation and the render graph, rebuilt from the live table,
registry, Router, device registry and render graph whenever one changes
(`graphview.key`), its readings refreshed each frame. ROUTING and GRAPH
show one table: GRAPH edits the routes and the modifiers, ROUTING keeps
the desk, the macros, the meta controller's rows and the sinks until it is
retired.

- **Collapsed by default** (N7). Every node starts collapsed: its title
  and at most five short lines (`graphview.summary`: "137 ports · 97
  patched", its loudest patched port "> right y 0.83", its layer, "51
  params · 32 patched", a modifier's kind and output, a macro's knob), no
  row per port, an ``in`` stub at the left of its title and an ``out``
  stub at its right. Its **+** expands it: its ports in one view, a section per port
  group (`graphview.sections`), each folded to its header ("buttons
  (17)") and its patched ports until its header is clicked. A section is
  an accordion: its header a chevron (right folded, down open) and its
  words on a band of its own, its port rows on a darker band, both the
  node's full width (`ui_graph._section_head`, `_section_bands`); a port in no
  group (an output, a picture port) is always drawn. An input's name
  sits beside its pins on the left, an output's ends at its pin on the
  right. A pin is lit (filled, in its
  wire's colour) only while a wire drawn this frame ends on it
  (`ui_graph.lit_pins`); unlit, it is an outline. **−**
  collapses it; that menu's **expand all** /
  **collapse all** does every node. Which nodes are expanded is UI state
  only (not in the loadable patch or the meta controller; every node collapsed at launch).
- **One wire a node pair** (N7). While both ends are collapsed, every
  value and trigger cable from one node to another is one wire
  (`graphview.VBundle`, `graphview.wiring`) from stub to stub: coloured
  by what it carries (trigger only when all are), 2.5 px plus 0.5 px a
  cable up to 7 px, faint while every cable is dormant, dark stripes
  leaning across it, flush with its edges (`ui_graph.stripes`; not
  drawn zoomed out) so it never reads
  as a single cable. Hover: "<n>
  cables: <source port> → <param>, …" (ten, then "+ k more"). Selected,
  the side pane lists its rows (each route as ROUTING's row); Delete is
  refused: "expand a node to edit its cables". One end expanded, each
  cable leaves that node's own port and ends on the collapsed node's
  stub, an ordinary cable (hover, select, Delete); several cables from
  one port to one node are one wire on that port. An expanded node's
  stubs are unlit. Both ends expanded, the real cables. Render cables
  stay one each, ending on a collapsed node's stub. On party-trip at 960 × 900: 64 wires for 238 cables, 1.27 ms.
- **Patching a collapsed node** (N7): drag a cable onto its stub; let go
  and pick one of its ports from the menu (only what `Edit.refusal` lets
  through), and it lands through `Edit.connect` as any drag. Right-click
  a node: expand / collapse and **learn ▸** its params, by group.

- **The layout.** The auto layout lays the canvas out by its cables
  alone (`ui_graph_layout.flow`): a node one column past the deepest node
  feeding it, so every wire runs left to right but a loop's closing one.
  The canvas has no areas and draws no titles; a node's title band is
  coloured by what kind of node it is (`ui_graph.node_hue`). A node with nothing in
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
  as axes, pinches, grab, presence, dance; a device unplugged greyed, and
  one the loaded patch wants that is not listed on this Mac a grey
  placeholder named by role, its cables waiting; the keys; each analyzer
  (a port per band); the meta controller's groups, whatever patch is
  loaded; each LFO (its knobs as input ports); the modifiers; the macros
  (bus nodes); a node per param group no render node owns (`tempo`,
  `master` …); the render nodes with their params as input ports
  (`graphview.OWNERS`: `view` / `rot` / `pattern` on `shape`, `acid.1.*`
  on `acid`, `dream.*` on `history`, `camera.*` on `eye`); the outputs.
- **Ports and cables.** A param has a round `mod` stub (one performer: a
  route's solid cable) and a square `base` stub (the setters: desk, pad
  and key rows, faint; a macro's base subscriber), and a `depth` stub
  while a route lands on it. Render cables join typed image / geometry /
  mask ports. Colour by kind, thickness by reading, faint when dormant.
  Hover: from → to, the reading, the depth, the `scale` and the gate; a
  cable a loop keeps off says so.
- **The head**: the deck row; **patches**; the **canvas**
  menu (**expand all** / **collapse all** — C collapses, ⇧C expands — **patch only**,
  tint cables, gpu cost — its chip's words are what is on);
  **Turbo Tidy** — every position
  forgotten (one undo step), every node laid out again by its cables at the size it has (an expanded
  node stays expanded); it says "laid out 31 nodes · 22 idle off the canvas", or "already tidy" — and,
  only while something is selected on a page narrower than 720 px,
  **details beside** / **details below** (where the selection's pane
  goes; CONTROLS at 540 px puts it under the canvas, a page 720 px wide
  beside); then the counts (nodes, wires drawn, cables, live) and the
  last edit's or refusal's words.
- **Selection**: a route shows its ROUTING row (every control under its label,
  its set-up folded: `ui_routing._route_row`), a bundle its rows, an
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
  a geometry cable from a hands node into a scene's `geometry` puts the
  hands in that scene.
- **Right-click**: on a `mod` stub, the param menu's Learn items (Learn
  desk, hand ▸, pad, a role, sink) — the completed row is a cable next
  frame; on a cable, insert, **starters ▸** (a picture cable: tracers,
  tracers + dream, dream on a picture and **feedback** — a
  delay loop with a blend spliced onto it, a `fade` at
  `graphview.FEEDBACK_LEVEL` its decay, many allowed) and delete; on a
  node, delete (a modifier, a macro, an extra effect / hands node /
  composite), a composite's `laid over` / `laid add` / `laid depth` /
  `laid screen`, a point cloud's **device ▸**, an effect's **add slot** /
  **remove slot k**, black is clear on a picture node, and on a picture node **add feedback after** (the loop on the cable out
  of it, laid under the node's box; a submenu per port when it feeds
  several, disabled with why when it feeds nothing:
  `ui_graph.add_feedback_after`, `node_below`); on the canvas, the picker:
  **modifier ▸** a kind, **effect ▸** a file, **hands**, **composite**,
  **macro ▸** an idle one. Delete takes the selection: a meta row's
  cable and the meta controller's nodes are refused in words; a default render cable
  too. Every edit is one undo step and dirties the loadable patch.
- **Positions**: where a node is dropped is saved — in the loadable patch's
  `layout` for the look's nodes (modifiers, macros, render nodes,
  patch groups), in the meta controller's (`meta.layout`) for its own
  (devices, the analyzers, LFOs, outputs, shared meta groups); an unplaced
  node takes its column by kind (a collapsed node its lines' height).
  SYSTEM shows `graph draw: X ms median (N nodes, M cables)` (1.27 ms on
  party-trip at 960 × 900, collapsed; 2.66 ms with every node expanded;
  N2's page drew 2.3–2.8 ms).
- **The editor context** is held on the panel (a hot reload of
  `ui_graph` keeps it) and destroyed on quit and ⌘R before imgui; no
  `NodeEditor.json` is written.

**Groups and patches** (`graphview.VGroup`, `ui_graph._group_node`,
`_region`, `_group_side`; `patches.py`).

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
  "waits for apc40 (lost): K1"), a thumbnail of its last picture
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
  ("waits for leap (not set up on this Mac): right hand y"). No file is written.
- **Save as patch** (`Edit.save_patch` → `patches.lift` over
  `LoadedPatch.parts()` → `Library.save_patch`): refused on a member a patch
  may not hold or on another patch's name; writes
  `<library>/patches/<slug>.json` and nothing else; sets the group's
  `patch` (one step).
- **The wants chip.** GRAPH's head and the PRESET strip show **N devices
  missing** when a device the loaded patch's rows name is lost, off or
  not listed on this Mac, its hover one line per role ("apc40 (lost): K1,
  K2, …"); SYSTEM draws each as a dashed tile ("leap (not set up on this
  Mac)").
  `devices.wants` is asked once a frame for all three
  (`ui_graph.panel_wants`). The footer says a device's coming and going
  ("apc40 connected — n controls live", "apc40 lost — n controls wait").

Every page that is a registry group carries a preset strip for its
module presets — except FX: the fx module presets are
retired, so `ui_loadable.strip` draws nothing for that group.

**Widgets.** A fader fills red from its origin to its value. A param a
performer (a hand, a band, an LFO) is driving shows its *setting* as the
handle and the effective value as a white ghost bar, and its hover names
the performer. Right-click any param, a row's label or an analyzer meter
for the menu (§9).

**The footer**, on every page: the frame rate; one message slot; `dim
40%` (or `dim black`) in the warning colour while the master dim is under
full; "· output 2 black" while an output shows nothing for another
reason; the loaded patch's name and its dirty dot. The message slot shows the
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
loadable patch's params** in a list on its empty ground under the
transport row (`ui_desk.OFFER`, which covers no control), ranked by
`learn.ranked` in four tiers — routed (a route or macro moves it), moved
(its base is off the group default), on (it belongs to an effect, the
the faces, the points or the lines, and that is on), on the
desk — never offering one the loadable patch cannot show (`learn.cannot_show`).
A chip, "all params ▾" ("all ▾" on the small desk), opens the same list
and a menu per group of the rest. A click on an item maps the control
there through `Learn.map_picked`, the same road as a click on a page.

## 7. Keys and the gamepad

Every key and pad button is one of the meta controller's rows
(`meta.desk`; factory rows in `hyperspace/bindings.default.json`), so each
rebinds there; the five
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
| Home (fn ← on a laptop) | home: load the meta controller's startup patch |
| H · / or ? | hide / show the panel · the cheat sheet |
| T · G | overlay on / off (only with `output.overlay` true) · overlay click-through |
| Cmd+R · Esc / Q | restart · quit |

**A press fires only its own chord**: a row fires when its modifiers are
exactly the held ones that some row on that key names (`SHIFT`, `SUPER`,
`CONTROL`), so ⌘⇧Z redoes and does not also undo; a modifier no row on
the key names is ignored.

**Gamepad** (Xbox layout, Bluetooth or USB; `gamepad.py` keeps its own
button map; the factory rows in `bindings.default.json`): A faces · Y
lines · B points · X screen strokes · d-pad ↑↓ brightness, ← / → free ·
BACK, tapped or held, the base chase (`deck.chase`: a freeze of what the pad is pushing; an Edge's back and Fn buttons too) · LB / RB previous / next shape · left stick turn, its click
resets the camera · right stick ↕ zoom, ↔ the spin of the W planes, its
click resets the 4D spin · LT / RT 4D depth out / in. START and Share, on a
pad that has one, are free; Learn pad puts anything on them. Hold-to-save
is the Edge's alone. Nothing on B or X walks the library, where a stray
thumb would throw the look away, and no pad control sets the speed.

**The Edge's D-pad fades patches** (register row 1199), its own layout alone, as
hold-to-save is: ← / → (`preset.fade.prev` / `preset.fade.next`) load the patch one
step from the one **on air** in the PATCHES list onto the deck off air, then run the
crossfader across on their own, over `output.xfade_s` — the one fade in the app, a
press of GRAPH's **fade**. The step is from what the room sees, so press after press
goes on through the list rather than back to where it came from, and the fade starts
at the first frame after that deck's warm draw (`Fade.warm`), as the playlist's does.
A press is refused, said, while the crossfader is away from its ends or a fade is
running (`DeckInstall._landing`, as a bank pad's load is), and ↑ / ↓ stay the
brightness every pad has. No other pad walks patches: row 723 stands for them.

**The pad diagram** (`ui_pad.py`) draws that, live, instead of asking
anyone to trust this table: the pad at the top of the desk's column —
the switch is on the SYSTEM page, off at every launch — every control
where it sits on the device, lit where a row maps it and, once a unit is
40 × 28 px, carrying what it does. A grey label is one of the six axes
with no route on it, where the app's own hand is (turn, zoom, the 4D
spin, the depth); a bright one is one of the meta controller's rows. The live pad
shows through it — a held button fills red, each stick sits in its well,
each axis fills its lane — and the picture is the same with no pad
plugged in. It is read-only: the hover names the control, its param and
its source, and Learn pad (right-click a param) is still the way onto a
control.

**The pad is a device**, detected like any other (§5, "Devices"): a pad
its program sees (`padsource`) is listed under its catalog model's role (`xbox`,
`dualsense`, `edge`, `joycon-l` …, a second as `dualsense-2`), a wired 360
pad by its XInput interface on the USB bus (`x360`). Its device borrows its
own controller every poll, so unplugged it is `lost`, never an error; ⌘R and
quit give it back (`Pad.close`), its rumble stopped. In the scene-setter
slot it is polled, offered to an armed **Learn pad**
(`gamepad.learn_from`), delivers its rows (`Router.pad`: the `axis`
lanes fed, with names, labels and rests from `gamepad.publish`, then the
button and d-pad rows), then runs the sticks' default steering job
(`gamepad.steer`): every stick or trigger no route names moves its
camera param through `nudge` / `scale`, through the pad's feel
(`desk.pad.*`, SYSTEM → gamepad). **Several pads**: each is a pad
device reading its own controller (§5), and who plays which is the
PLAYERS section (`players.py`, `meta.players`). The pad player 1 holds is
the primary: the factory pad rows and the sticks' steering job are its. A
pad player 2 holds feeds `axis@p2` and fires only `pad@p2:…` /
`hat@p2:…` rows; it starts with none and gets them from Learn pad (which
completes on whichever pad moves) or ROUTING, where its axes are listed
as `axis@p2 left stick X`; its unrouted sticks do nothing. One feel for
every pad. Its SYSTEM tile names the pad it reads (`glfw 1: <name>`).

**A phone, or any OSC sender** (`osc.py`): one of the meta controller's
own devices, `meta.osc` by role (§5; [SETUP](SETUP.md) has a phone's),
no code. Its role is its scheme: `axes = ["/x",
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
a port another program holds is an `error:` tile, retried until it
frees. macOS asks once whether Python may accept incoming connections:
allow it. A role that is a row kind or a built-in scheme (`cc`, `pad`,
`lane`, `lfo`, `cloud`, …) is refused on open. Only a message's first
number is read; there is no OSC output yet.

**The sticks as dials** (a prototype).
Each stick is also read as a clock face of eight sectors, `N` straight up
then clockwise to `NW`: the angle picks the sector, the distance from
centre (0 at rest, 1 at the rim, the deadzone cut on the distance) is how
far that sector's lane reads. The lanes are `axis:L.N` … `axis:L.NW` and
`axis:R.N` … `axis:R.NW`, resting at 0, so a `push` route on one adds
nothing while the stick is let go. A route on any dial lane takes its
whole stick off the steering job. Two readings, per stick: **petal** (hard
sectors, the whole push to the one pointed into, a sticky border) and
**blend** (each lane a triangle about its own direction, so a sweep round
the rim crossfades one route into the next).

**The readings are the loadable patch's** (`pad.dial.left` / `pad.dial.right`, group
`pad`, `params.PATCH_GROUPS`): saved in its `values` and put back by its
load, like its routes, since a reading changes what those routes do. **Swap dials**
(`pad.dial.swap`) trades them, an edit undo takes back. Every `Deck`'s registry holds its
own (`params.declare_dial`, in `build_registry`, so with a pad or without), and **a pad
reads the `Deck` it drives**: `PadDevice.poll` hands it that deck's `Registry.dial_modes`
through its pointer each frame. So a load on the deck off air changes nothing a pad on
air reads, and a pad moved across reads the other deck's from the next frame.
The launch readings are `gamepad.DIAL_DEFAULT`, petal on the left and blend on the
right (`MetaRegistry.dial_launch`): where each deck starts, so the
fresh values, so what a loadable patch that names none gets.

**Where they show**: the GRAPH page's pad node. Selected, its details draw the pad's
picture, then both sticks' faces, each sector filled to how far it reads and named by its
route's param, and the two readings and the swap: the panel's deck's. A pad on the other
deck moves no face and the details say so (the `pad` read's `here`). Under `DIAL_WIDE`, the
pane's width, a face has its legend under it. On the pad's picture (there and in the
floating pad window) a stick a route reads as a dial shows its eight sectors in its well,
and its X and Y read "Left dial · petal" in grey instead of the turn they no longer
drive. SYSTEM keeps the sticks' feel, the meta controller's. With a Learn armed for the pad, a stick that already has a dial route learns the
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
| SM | invariant | **master dim**: down black, up full |
| X (crossfader) | invariant | the crossfader (`output.xfade`): deck 1 left, deck 2 right |
| Clip row 1 (G1·1–8) | invariant | pads 1–8 (as F1–F8) |
| Clip rows 4–5 (G4·*, G5·*) | invariant | pads 9–16 and 17–24 |
| Clip stop 8 (G6·8) | invariant | **SAVE**: held, a bank pad's tap saves into its slot (lit while held) |
| Clip stops 1–7 (G6·1–7) | free | nothing by default (dark); Learn them for toggles |
| Scene launch 1–4 (G1·9–G4·9) | invariant | points, lines, faces, rotate (each LED the live state) |
| OVERDUB | invariant | **home** (lit while the meta controller names a startup patch) |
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
the loadable patch's**: a loadable patch binds them in its desk like the knobs,
nothing is inherited, and a loadable patch that binds none leaves them dark. A
loadable patch that carries the four scene-launch toggle rows has exactly those
dropped at load without a note (`routing.TOGGLE_DESK_ROWS`), and any other
row on an invariant control with the usual note.

**Bank pad lights** (clip rows 1, 4, 5): green while its loadable patch is the loaded
one, amber while its slot holds another loadable patch (velocity 5, Akai's
"yellow"; `apc40.filled_of`), dark when empty. The diagram draws amber at
half strength with the loadable patch's name.

**Save on the desk: the two-handed save.** Hold **SAVE**
(track 8's clip stop, `apc40.SAVE`) and tap a bank pad (clip rows 1, 4
and 5), on either layer: the live state is saved as a **new** user
loadable patch named from the loaded one with the next free number (moo → moo
2; with nothing loaded, PATCH 1; it never overwrites a file), it
becomes the loaded patch and goes into
*that* pad's slot, and the meta controller's bank saves itself ("saved TRIP 2 →
F6", or "→ slot 10"); the pad blinks for 1.5 s (`midi.BLINK_S`). **A
filled pad takes the new loadable patch too**: the slot points at it, and the
loadable patch it named keeps its file and stays in the list, unpadded ("… (TRIP
2 is still in the preset list)"). Nothing is overwritten and nothing
goes to the trash (`MetaState.save_into`). The tap never loads the
pad; SAVE alone does nothing. SAVE is a `momentary` row on the meta controller
param `desk.save`, lit while held: it is never latched or learned, a
reconnect lets go of it, and where the meta controller's rows already
hold clip stop 8 it is not added and every launch says so. **Holding an
empty bank pad** for 0.6 s (`midi.HOLD_S`) still saves into it the same
way (`MetaState.save_empty`); holding a filled pad just loads it. Nothing
on the panel assigns or frees a pad; `meta.bank` in `machine.json`, edited
with the app closed, does.

**Every load relights the whole desk.** On a loadable patch load, and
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
(`MidiIO._passed_over`) rather than jumping.

**Knob smoothing** (`desk.slew`, "Knob smoothing", SYSTEM page under
**midi**; off to 250 ms; the running app starts at **80 ms**,
`routing.SLEW_DEFAULT_S`, unless the meta controller holds its own value). A knob
or fader row with op `abs` on a continuous, non-integer param glides to
each new value over that long instead of landing a detent at a time, and
comes to rest on the same detent it would have. Not smoothed: the cue
knob and every other relative row, buttons, and an `abs` row on an enum,
toggle, trigger or whole-number param. A value set meanwhile by anything
else stands and the glide stops; a loadable patch load ends every glide but a
shared meta param's; off, an unplug or a quit lands every value at once. The
setting is the meta controller's, never a loadable patch's, and is on no knob.

**Reconnect.** With no desk connected the app looks for it every 2 s,
all night (`midi.RECONNECT_S`), so a desk back from any absence
is found as fast. Meanwhile its SYSTEM tile reads `lost` and its rows wait; when it
comes, it gets its power-up and every light.

**Several desks.** Each MIDI unit plugged in is a desk of its own — its
role, its port and its `profile`: `apc40` (the APC40's catalog record), or
`generic` (any other desk, the DDJ-FLX4 among them; `generic.py`: plain
CC, note and pitch; the app sends it nothing but idle lights; a CC
absolute with soft pickup unless a learn reads it otherwise, a note a
toggle; no layout, so its tile counts 0
sources). A learn on such a desk hears the control first and writes the row
the way it spoke (`midi.heard_as`): `abs14` for a 14-bit pair, `rel64` or
`rel` for an encoder or jog, else `abs`. `meta.desk`'s top-level `"profile"` says which profile its
unqualified rows were written for; the unit's profile is the desk's.
**One desk owns the unqualified rows** — every row in `meta.desk` and in
every loadable patch that names no role (`cc:0:48`): the first MIDI desk
whose profile is `meta.desk`'s (`apc40`), else the first listed
(`DeviceRegistry.midi_roles`). **Any other desk's rows carry its role**
after `@` on the kind — `cc@launch-control-xl:0:21`,
`note@launch-control-xl:0:40`, `pitch@launch-control-xl:3`
(`routing.QUALIFIER`) — and Learn desk writes that form for you; ROUTING
and the footer say "MIDI CC 21 ch1 on launch-control-xl". A knob on one
desk never moves another desk's row. **SHIFT** (`desk.shift`) is the owning
desk's latch; every other desk has a layer of its own
(`Bindings.layer_of(role)`), the patch layer, and no SHIFT — so with the
APC40 on SHIFT a second desk's rows still act and a learn on it still
lands; a loadable patch load drops every desk to the patch layer; a layer
switch re-arms only that desk's faders. A desk learn replaces the param's
knob on the same desk only (one knob per param per desk). The on-screen
desk, the desk log and the panel's knob hints are the first open MIDI
desk's (`ui_desk.py` draws the APC40 only). A second APC40 (`apc40-2`) gets its
power-up and the lights of its own rows but no SHIFT.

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
meta controller's rows dim — then the Learn items. In the app they are one
**Learn** submenu: **Learn Player 1–4**, each listing by name the
controllers that player holds that can drive the param, and arming what only
that controller completes (`learn.only_want`); then **Any desk** and the
pad's pair learns. A panel with no meta controller lists the Learns flat, as
below; either way each kind of learn takes and lands what its entry says.

- **Learn desk** — wherever a desk row can go, device plugged in or not.
  Completed only by the desk: a knob, a button, a fader, or a click on
  the diagram. The invariant controls keep working meanwhile (a fader
  moves, a bank pad loads — the learn then lands in the loadable patch just
  loaded). With SHIFT latched any other control is refused in words
  and the learn stays armed: unlatch and the same learn lands.
- **Learn hand ▸ left / right** — only with a tracker, on a param a hand
  can drive (not a setting such as `hands.mirror`), for the sides the
  meta controller's axes have. Completed only by an axis of that hand; the other
  hand and the desk do their own jobs meanwhile.
- **Learn pad** — while a pad is connected, wherever Learn desk is: a
  button or the d-pad makes one of the meta controller's rows
  (`meta.desk`, written at once), a stick or a trigger a route in the
  loadable patch (§7).
- **Learn <role>** — on a modulatable param, for any other listed device
  that feeds (an OSC phone: "Learn phone"): completed only by
  that device — an OSC fader moved a quarter of its travel lands a
  route, a button a meta row. What the menu offers is "desk" plus the
  devices' `wants` (`Learn.wants`).
- **Learn sink ▸** `<role>:<channel>` — on any param but a trigger, for
  every sink port the meta controller lists (`bridge:3 · pitch ch4`): sends the
  param's effective value out on that port (§13). It lands at once, as one
  of the meta controller's rows in `meta.desk` — no question, no undo step,
  no loadable patch dirt — and takes the port from whatever sent on it
  before.
- **Cancel learn** while this param is armed.
- **Unbind** — shown only when there is something to remove; a submenu
  ("desk — K2", "route — R height, LFO 1", "both") when there are both.
  Removes the loadable patch's desk rows and every route on the param, as one
  undo step; never a meta row.
- The hand rows' "Gate: … ▸" and "Route a lane here…".

**A learn writes into the loaded patch** — never the meta controller's
rows — and
lights its dirty dot until a save. A desk learn makes a patch-layer row;
the line says what let go ("learned shape.1.bright ← D3 (device knob 3)
(into the preset); K1 let go"). A hand learn makes a route naming the
axis by name (`hand:right.pitch`), so a Mac that reorders the Leap's `dofs`
(`devices.leap`) keeps its loadable patches; a name the meta controller lacks is dormant. What it lands as:
a tilt, or a sideways or in/out move on an axis whose "Centred" is on,
**pushes** by `hands.learn_depth` (default 0.25, 0.05–1, HANDS page,
the meta controller's) — it adds to the setting and is nothing while the
hand is level; height pushes onto a range centred on zero (a rate, an
angle, a pan, hue) and is the fader (`position`) on anything else; a
toggle, list, trigger or whole-number param always gets the fader. A
learn takes that axis's other routes with it (the line says "moved
from …"; one ⌘Z puts them back). An armed learn never times out.

**The ROUTING page** is one page over the loaded preset: its head (the
loadable patch, its dirty dot, save / as, which desk layer is up), then a
pointer line, "routes and modifiers: on the canvas" (text, not a link:
the routes and the MODIFIERS strip are drawn and edited on GRAPH, ROUTING's own `_row` in GRAPH's side pane; their functions
stay in `ui_routing`; while the filter holds text its red count takes the
pointer's place), the desk with its dark controls, the macros and
their subscribers, the meta controller's MIDI rows read-only, and the **sinks**
(each sink row with a checkbox and a ×, both writing `meta.desk`). "Route a lane here…" adds its route and opens GRAPH. A
route's source list (its row's combo) is the analyzer's lanes, LFO 1–4,
then each listed device's sources in the registry's order
(`Router.schemes()`; a scheme a route names is offered too). **The
filter** (on the pointer line) keeps only the lines that contain every
typed word, matched anywhere — a desk line's glyph, Akai's name and
target; a macro's id, label and subscribers; a meta controller or sink row. It is UI state:
not saved, no undo step, empty at launch, left alone by a loadable patch load;
its × and a click on a desk control clear it. A route's `scale` can only
be a shared meta param, which it only reads. No route lands on a meta controller
param at all: the target combo does not offer one,
and the param's menu says why.

**The order the routes run in.** `Router.modulate` runs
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

**Modifiers** (`modifiers.py`): value nodes between a source
and a route, saved in the loadable patch beside its routes (never in
the meta controller's rows). Each publishes a lane `mod:<n>` that a route sources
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
the highest (`mod.1`, `mod.2` …).

**The MODIFIERS strip** (`ui_routing.modifiers`; not drawn on ROUTING — a modifier is added from GRAPH's right-click picker
and edited in GRAPH's side pane, the strip's own block stacked): a
kind combo and **+ modifier**; per modifier `MOD n`, its kind, a combo
per input (the route sources and the other modifiers' lanes), its live
output ("dormant" while not live) and ×, then its params as ordinary
widgets (right-click for Learn); a smooth's block, stacked, ends in its
feel's shape and its feel working live — its input as read, its output
after the feel (`ui_feel.py`, `modifiers.smooth_motion`). Each add, remove, input picked and
param drag is an undo step. "Right hand energy, smoothed, times band 0,
into acid mix": + smooth on `hand R energy`; + combine on `mod 1 smooth`
and `0 sub`, how mul; + route from `mod 2 combine` onto `acid.1.mix`.
On GRAPH (§6): the picker's smooth and combine, cables into their
inputs (or onto their collapsed stubs, picking the input), the combine's
how in its side pane, a cable from it onto acid's `acid.1.mix` mod.

## 10. Loadable patches, the meta controller and the bank

Two things are on the screen: **the meta controller** and **the patch**. A
patch — a loadable patch in `<library>/loadable/`, or a group or spawnable
patch in `<library>/patches/` — is saved when you save it. Everything else
saves itself, on this Mac. **Where state goes**: what must keep running when
the patch changes is the meta controller's (`meta`); what belongs to one
look is the patch's; a fact about one physical unit on this Mac is a device
setting (`devices`); to carry any of it to another Mac or keep it for later,
put it in a group. Whether a device exists is never stored.

A **loadable patch** (`loadable/<slug>.json`, `loadable.py`) is one whole
performance moment — a complete look: the patch groups' values
(`params.PATCH_GROUPS`), each shape's state (`state` → `shape.<n>`: its
spin's pose, which a load sets, its fractal settings and its dive), the
performer routes, the desk's patch layer, the macros and the module labels,
and, when it has them, a `graph` section (§2: its nodes and its `wires`),
its `modifiers` (after `routes`: one entry each, `{"id": "mod.1", "kind":
"smooth", "in": ["hand:right.energy"], "attack": 0.05, "release": 0.6}`,
its params at their bases; no `mod.*` id in `values`), its `layout` (`{"<node
id>": [x, y]}` for the GRAPH page's nodes it holds, whole canvas units,
written only for a node dropped by hand), its `groups` (one a line: `{"id":
"group.1", "name": "acid wash", "patch": "acid-wash", "nodes":
["render:acid.2", "mod.3"], "open": false}`, and a `kept_by_host` list when
a spawn's sheet kept rows for the loadable patch), its `bus` (`{"cut":
[{"from", "to"}, …]}`: the meta controller's cables from All outputs into a
window, or a cloud's into the scene, that it cuts — none is every cable
standing) and its `media` bins. None of those is written when empty. Every
save is `hyperspace.loadable/28` (§4). **A load replaces all of it** — every
patch param lands from the file or the value its object was built with,
every route and patch-layer row is replaced, the bus cuts are the file's —
and never touches a shared meta param (`params.SHARED_META_GROUPS`: tempo,
the hands' feel and `hands.mirror`, band, audio, output, overlay, ui, desk
…): a tapped BPM, the hands' feel and the mirror survive any loadable
patch; the hands' look is the loadable patch's. Anything a file names that
it may not (a meta controller id, an unknown id, a route onto a param that
is not modulatable, a desk row on an invariant control, a route onto a
modifier the file does not hold, a `mod.*` id in `values`, an unreadable
`layout` entry) is dropped with a note and the file is left as it is.

**One tier.** Nothing ships with the app. Every loadable patch in the
library is yours — listed, loaded, renamed and trashed alike — and a fresh
library is empty: the app starts on the default patch (§2). The analyzer's
band module presets are in the repository's `patches/band/` (§13), copied
into a library by `tools/copy_patches.py band`.

**Folders.** Make folders under `loadable/` in Finder and move loadable
patches into them; the app lists every folder down (hidden ones skipped)
and names a loadable patch in one by its folder:
`loadable/party/trip.json`, whose own `name` is `TRIP`, is `party/TRIP` in
the browser, on the strip and on a pad (a top-level loadable patch's name
is bare). The file keeps only its own name; the folder is where it is.
**save** writes back to the file the loadable patch came from; **as**
writes the name you type, in the folder the browser is in; a new loadable
patch grown from the loaded one — the two-handed save, `preset.save_new`,
an empty pad's hold — lands beside it, in its folder; **rename** keeps the
folder. Moving a loadable patch between folders, and making or renaming a
folder, is Finder's; a folder left empty stays.

**The meta controller** (`library.MetaState`, `lib.meta_state`; one per
deck as `DeckMetaState`) is the room the loadable patches play in: the
shared meta params' values, the module presets of the shared meta groups
(the band layout and scene), the **pads** (the bank, below), the `startup`
loadable patch, the playlist a launch starts, the analyzers and the groups
spawned, its own devices, its rows and its players. It is this Mac's and
saves itself into `machine.json`'s `meta` namespace (§5): there is no Save
for it, nothing to open, and no file of it in the library. A fresh Mac
starts it on the defaults. It still takes its state in an older install
file's shape (DEBT `meta-state-in-an-install-files-shape`).

**The pads** (the bank: twenty-four loadable patch names, `library.SLOTS`)
are the desk's. The APC40's clip row 1 loads pads 1–8 (F1–F8 too), clip
rows 4–5 pads 9–24. ⇧F1–F8 save the live state as that pad's loadable
patch (`PATCH <n>` for an empty one); on the desk, hold **SAVE** and tap
a pad, or hold an empty pad, to save a **new** loadable patch into it
(§8). QUANT and the gamepad's B step to the next **filled** pad; a learned
step or knob on `preset.select` also skips empty ones. An empty pad or a
name with no file loads nothing and says so ("slot 13: an empty slot"). A
pad change saves itself at once and is not an undo step; a load never
changes the bank. Nothing on the panel puts an existing patch on a pad or frees one; a
patch saved new from the patch card takes the next empty pad.

**Home** — the Home key or the APC40's OVERDUB loads the meta controller's
`startup` loadable patch, as a load like any other (one undo step, "home →
moo"; `MetaState.home`). A meta controller that names none loads nothing
and says so. Nothing on the panel sets `startup`; `meta.startup` in
`machine.json` holds it. What a launch opens is this Mac's choice (SYSTEM →
setup & files → **a launch opens**, `machine.json`'s
`library.launch_opens`): the startup
patch, the patch loaded or saved last here, or the start screen.

**The PRESETS page** (`ui_loadable.page`), top to bottom: **the preset
strip** — the loaded patch's name (a readout) ●, **new** (a blank patch:
default values, shape → scene → All outputs, named `untitled` and dirty
until saved), **save** (over the loaded patch's file; on a patch with no
file it asks for a name) and **as**; the library's warning and error lines,
only while it has one; then **the browser** (`ui_patch_browser.py`): the
loadable patches as a grid of thumbnails by folder, a click loading one on
the deck off air; at the right of its line, while any is saved, the
spawnable patches (rename and × on each — one is spawned on GRAPH, never
loaded here), and while the trash holds something, the trash: every file
in it, newest first, each with **restore**, then **empty trash…**, asked
twice in place, which empties this Mac's only. The meta controller has no
line here.

**The dirty dot** (`ui.dirty_dot`) is a red disc on every strip, on
ROUTING's head and on a section's header; while there is something to save
the save chip is solid red. It compares the live state with the loaded
loadable patch within undo's float tolerance, so a performer's round-off
lights nothing. Nothing asks before a save.

**× and rename** work on every loadable patch. × copies the file to the
trash first and refuses the delete if it cannot (a full disk never makes a
delete unrecoverable); pads that name it keep the name, and the line says
what still points at it, so a restore makes them work again. **rename**
renames the file, the name inside and every pad that names it (the file
copied to the trash first; a taken name is refused). Neither is an undo
step: the trash is their net.

**Module presets** (one param group each, a patch of that group in
`patches/<group>/`) replace only their group; each module's strip is on its
own page (band on the analyzer's pane, patterns on the pattern panel…) with
its popup list, save, as and reset — the PRESETS page shows none of them.
The analyzer's presets are band module presets like any other (§13).

## 11. Undo

Cmd+Z or Ctrl+Z undoes; with ⇧, redoes (`undo.py`). The footer says what
it did ("undid Brightness 2.00× → 2.96×", "nothing to undo").

**A step** is one gesture — a slider drag, a desk knob turn, a typed
value, a toggle, a key or pad press that sets something, a mouse turn,
an edit on ROUTING — or one replacing action: a loadable patch load by any road,
home, a module preset load or reset, a learn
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
triggers; selections and panel state (`band.select`, `Panel.graph_selected`,
`preset.select`, `desk.shift`, `ui.*`); the transport; the meta controller's output
settings (screen, fullscreen, overlay, the master dim, every
`output.N.*` switch); the meta controller's rows; a band added,
removed or moved (a step's band strips land only on the layout they were
taken on); a save, a delete, a pad change (their net is the trash and
the meta controller's own save). The meta controller's structural edits —
a group spawned or deleted, a player moved — are steps on its own stack
(`undo.push_meta`, `MetaState.mark`), which ⌘Z reaches over the meta
controller's sections.

**A restore** puts back only what differs, through `Param.set` and the
table's own calls: undoing one slider sets one param — no load runs, the
desk layer stays, faders keep their catch, LFOs keep their phase. Undoing
a load also puts back what the library calls loaded, so the PRESETS page
names the earlier loadable patch and **save** writes that one. A restore writes
no file. The band strips' 8-second "Reset all → Undo" is separate.

## 12. Hands

Ultraleap hands (`hyperspace/hands/`). The tracker is read by a program of
its own (`leapsource`) and listed while that sees one.
The Leap's options are this Mac's device settings, `devices.leap` in
`machine.json` (§5), over `hands/core.py`'s `DEFAULTS`. Each hand gives its palm's pose — six axes by default, from the
features in `hands/core.py` (`FEATURES`: x y z in mm, roll pitch yaw in
degrees, grab, pinch, grab angle, pinch distance, four thumb-to-finger
ratios) — plus eight pinch switches. Each axis is calibrated, smoothed,
shaped (dead zone, curve), enveloped (attack, decay), sprung back to a
rest value when the hand leaves and glided back onto it when it returns
(Catch). Inside the app the axes are `hand:<side>.<name>` sources for
routes; outside they go to a MIDI port for a DAW (`devices.leap.out`).
`uv run python tools/hands_probe.py` shows every axis live without the
app (`--calibrate 20` runs the sweep, `--solo right.pitch` sends one axis
to the DAW).

**On the device registry.** The hands are a device:
`hands/device.py`'s `HandsDevice` owns the `HandsIO` (it and
`hands/panel.py` are the only files of the package that know the host;
`core.py`, `signal.py`, `tape.py` import nothing from it). It makes the
instrument's one call, `HandsIO.poll(dt, learn, router)`, in the
registry's feed slot — after the audio step, before the LFOs — which
takes the tracker's newest frame, feeds `hand` and `hands`, completes a hand Learn and
makes the frame's DAW messages. Its SYSTEM tile counts the instrument's
lanes as sources (42 with six axes a hand) and reads `connected` while
the tracker gives frames, `lost` while it connects, and the tracker's
own words otherwise (`error: no camera`, `error: service lost`) — the
Leap SDK's thread reconnects by itself. A hands device whose `open`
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

**The dance sources and the grab** (`hands/core.py`). Beside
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
restores the default ranges. There is no other control; the
calibration, `devices.leap.calibration` in `machine.json`, can be edited by
hand with the app closed: `"box": {"x": [lo, hi], "y": [lo, hi], "z":
null}`, `null` meaning open; a pair that is not two finite numbers with
lo < hi opens that coordinate with a note.

**The drawn hands** (`ghost.py`): both tracked hands drawn by a loadable
patch's hands nodes, following the skeleton raw (no smoothing), a display
only. Each hands node's look is patch params, `hands.<n>.*` (`ghost.register`),
saved and landed with the loadable patch; its guide is a node of its own,
`hands.<n>.guide.*`:

| Param | Default | Notes |
|---|---|---|
| `hands.<n>.on` | on | modulatable |
| `hands.<n>.style` | BONES | HANDS (capsules), JOINTS (beads), PALMS, CAGE, MARIONETTE, MESH, LEAP HAND, LOW POLY, BONES (`ghost.STYLES`) |
| `hands.<n>.material` | PLAIN | PLAIN, BONE, GLASS, EMBER (`ghost.MATERIALS`) |
| `hands.<n>.draw` | SOLID | SOLID, or LINES: the same meshes' edges |
| `hands.<n>.guide.show` | OFF | OFF · BESIDE · ON HAND: per hand, a ball per axis, an arc per rotation, the pinch beads and a grab ring; what a route reads is bright, the rest grey |
| `hands.<n>.guide.tethers` | off | with a guide: a line from each routed mark to a label naming the params it drives |

Only `on` is modulatable; `style`, `material`, `draw` and the guide's are
settings — a hand learn onto one is refused in words, and a loadable
patch's route onto one is dropped at load. How opaque the hands are laid
over a picture is the composite's that lays them
(`composite.<n>.over_alpha`). **The mirror** (`hands.mirror`, flip left for
right for a mirror or a Pepper's Ghost glass) is the room's: a shared meta
param, the meta controller's, never moved by a loadable patch; every hands
node follows it (`hands.room.declare_mirror`). The hands are drawn in the
shape's camera (§2): the eye, and the calibration's `"units": {"mm": null,
"origin": null, "tilt": 32.0}` — "from the box" by default, which fits the
padded box (or, with no box, the calibrated ranges) into a 16:9 picture of
the meta controller's reference eye, seen from 32° above; an `mm` or
`origin` written there wins. The calibration is `hyperspace.hands/3`; any
other document is not read and never written over, and
`tools/migrate_library.py` lifts an older one. A hand leaving fades out
over 0.3 s and one coming back fades in over 0.1 s. Desktop is the only
tracking mode whose axes have been measured; with `screentop` or `hmd` and
the hands drawn, the HANDS page says so. Where the hands show on each
output is the loaded patch's wiring (§2, §14).

**Without a camera.** `tools/hands_tape.py record <file>` keeps a few
seconds of real frames as a tape; `devices.leap.tape` (`"<path>"`) plays one
instead of the camera; `shots`,
`synth`, `styles` and `info` render, make or describe tapes. A missing
or malformed tape is a note on the SYSTEM and HANDS pages.

## 13. Audio

**Sources** (`audio.py`). Nothing captures at launch. **A capture
device**: M or *Listen to mic*; mono, 48 kHz. The device combo lists
every input; a loopback driver (BlackHole, Soundflower, anything named
"loopback") is recognised by name, pre-selected, and labelled `System ·
…` — that is how the Mac's own output is captured (SETUP). **rescan**
reads the capture devices again. **A file** (*Load track*; wav, mp3, flac,
ogg): played through an output stream at the track's rate, the analyser
built at that rate. Pause keeps the stream running on silence, so the
bands decay on their own time; K plays / pauses, 0 restarts. Stopping a
capture lets every lane go at once.

**Analyzers and interfaces.** An analyzer (kind `analyzer`) listens to
one source's channels — the AUDIO page's capture, or an audio interface by
its catalog role (kind `audio-in`) — through its taps (`[channel, gain]`,
1-based), and publishes its own lanes, `lane@<id>:<i>`. Analyzers are the
meta controller's (`meta.analyzers`, their tuning `band.<id>.*` in
`meta.values`), so they run whatever patch is loaded; an interface is
listed by the analyzers that tap it. An analyzer's name, channels and delete
are on its interface's pane on GRAPH (`ui_interface.py`), its bands on its
own (`ui_analyzers.py`). **Groups carry them between Macs**: a spawnable
patch's `analyzers` key, id → `{"source", "taps", "name", "tuning"}`
(`groupmeta.py`). Spawning lands each under its id with its tuning as
values (`groupmeta.land`) and records the group in `meta.groups`; deleting
the group takes its members out, the rows on their lanes resting
(`groupmeta.remove`, one undo step); **update patch** writes the members
back as they run, tuning included (`groupmeta.members_doc`). **Ids are the
contract with patches** (`lane@kick:2`): a respawn lands the same ids and
replaces whatever the meta controller had under them, without asking.
GRAPH draws the meta controller's groups whatever patch is loaded.
`groupmeta.refusals` says why a group's analyzers would not land, and
`tools/group_check.py <file>` asks it, with no device plugged in. A group's
older `devices` key still lands as analyzers (`graphview.land_spawn_devices`,
DEBT `spawn-device-fields-beyond-an-analyzers`).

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
harmonic detection. An analyzer's dynamics (`band.<id>.dyn`) scales the recovery (valley
tracker, expansion, transient path), which brings back motion a limiter
took from a brickwalled master; it runs to 4×. A meter column pinned
near the ceiling for half a second lights a blinking annunciator.

**Input trim** (`band.<id>.<i>.trim`, `band.<id>.trim`; off, then −60 to +12 dB)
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

**Analyzer presets** are band module presets in the library
(`patches/band/`), loaded whole, layout included, by the band strip. The
repository's `patches/band/` holds eleven — Balanced, Kick & Sizzle,
Glacial Drift, Strobe Cage, Bass Engine, Air & Lace, Inverse World,
Percussive, Tremolo Web, Harmonic Bloom, Slow Bass / Fast Air — that
`tools/copy_patches.py band` copies in. The APC40's clip rows 2–3 under
SHIFT open the first eleven of the band presets' list (`band.preset`),
STOP ALL CLIPS reloads the current one (`band.reload`, undone by undo),
and a band's **Reset** puts its strip back to the current preset's.

**Faders** are integer positions on tapers that map exactly both ways
(`tapers.py`): logarithmic for gains and time constants, linear where
the quantity is already even; the tag is in each knob's tooltip.

**The tempo clock** (LFO page; B or TAP TEMPO taps, NUDGE shifts the
downbeat) drives the four LFOs. It syncs to nothing outside the app.

**The bridge** (kind `bridge`, the meta controller's own device,
`meta.bridge` in `machine.json`, §5; `bridge.py`) sends the lanes (or any param) out as 14-bit MIDI —
pitch bend per channel, or CC pairs — rate-limited and only on change,
and turns the same messages coming in on `in` into `ext:<i>` sources for
routes, published with labels ("ext 0" …) and rests (0). Use two buses:
IAC echoes. It is one device with two halves: in the feed slot it
receives and publishes `ext`; after `reg.apply` it sends its **sink
rows** (`bridge.Sender`: quantise, change-gate, rate-limit, encode), so
what goes out is this frame's effective value. Its SYSTEM tile names the
port, the lanes, the sinks and how many messages it sent.

**Sink rows.** What a sink sends is the meta controller's rows in
`meta.desk` (sinks are the meta controller's), `{"source": "param:shape.1.bright",
"target": "bridge:6", "op": "send"}` — a source `param:<id>` (the
param's effective norm), `lane@<id>:<i>` (an analyzer's lane as a route reads it) or
`lane@<id>:*` (every lane of that analyzer from the row's channel on), a target `<role>:<k>`
(the sink's lane k: with `encoding = "pitch"` the pitch bend on channel
`channel + k + 1`, with `cc14` the CC pair `cc + k` / `cc + k + 32`). An
explicit row wins its channel over a `lane@<id>:*`; a trigger or an unknown id
sends 0. Make one with the param menu's **Learn sink ▸**, or on ROUTING →
sinks; a sink row is never a performer, never in a loadable patch, never asks
Replace / Keep, and Unbind never removes it. **The old `send` list
becomes rows once**: the first launch an entry with a `send` list (the
bridge's default `["lane@analyzer:*"]` included) is on and its role has no sink
row, the list is written into `meta.desk` (slot k → `<role>:k`;
`lane@<id>:*` takes the default layout's six channels before the next entry)
with one note — "bindings: [bridge] send is now sink rows in the meta
controller's rows (lane@analyzer:* → bridge:0, param:shape.1.bright →
bridge:6) — the rows say from here on; edit them on ROUTING (sinks)" — and
the rows' top-level `"sinks_seeded": ["bridge"]` marks it done, so rows you delete
never come back and `send` is not read again. To translate an edited
`send`, remove the role from `"sinks_seeded"`. A `midi-out` device
(`meta.midi_out`, by role) is a sink alone: its own port (§12) and its own
sink rows on its role.

**A video's soundtrack** (heard through the mixer). A video on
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

**The media mixer** (`media/mixer.py`). Tick a channel's
`audio` (`media.<c>.audio`: **sound**, in the channel node's side pane on
GRAPH) and its video's sound plays at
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

**Which display shows what is this Mac's**: a row per display, by its label
(`placement.labels`: its exact name, or its name and an ordinal across the
desk when two share one), in `devices.displays` (`displays.py`) — its target
(`output.N`, `control`, or nothing), fullscreen and flips. A display has one
target; a target may go to several displays; the control window goes to
one. The OUTPUT page's rows choose them (`ui_displays.py`), and a change
acts at once. `displays.wanted(rows, screens)` gives what should be open;
a launch (`app._windows`) and a running app (`hotplug.py`) act on it, so **a
display can come and go with no restart**: one gone has its window hidden
at once and closed after `output.unplug_hold_s`, and its job comes back
with it. The `output` namespace's `monitor`, `control_monitor`,
`fullscreen` and `screens` only seed the rows, the first launch whose store
holds none (`displays.seed_rows`); from then on they are not read for this,
and a note says so. Each display's projection surface is `devices.surfaces`
(`surfacelist.py`).

**One output** by default: the render window. **Several** from the rows
(or their seed, `output.screens`, §5), up to four (`outputs.MAX_OUTPUTS`).
`output.N` is the saved name wires and bus cuts use, so N never
renumbers. Output 1 is transparent only with `output.overlay` true, sets
the frame's size and paces the loop (its swap waits for its screen; later
outputs' swaps do not). Later outputs are opaque, never overlay. A later
output of another shape shows the whole frame letterboxed. Each output is
drawn from the shared textures in its own context (`outputs.Presenter`); a
failing present marks that output and the rest go on.

**The picture depends on no display.** A hidden 64×64 window,
the *root* (`app._root_window`), holds the renderer's context and is destroyed only
at exit, last. The frame goes to `outputs.Root.frame`, an `Offscreen` at output 1's
framebuffer size, or the last known while it has no window; **every** output's window,
output 1's too, shows it through a `Presenter`. No window has MSAA. The frame's 4× is
the renderer's own framebuffers' (`render.SceneTarget`), and the number comes from
`outputs.FRAME_SAMPLES`, since an `Offscreen` would say 0.
`pacing.Pacer`: the first live window in slot order has swap interval 1, the others
0, and its swap is the frame's last; with none live, no display connected, or nothing
swapped this frame, a 60 Hz timer. Under any swap a **floor**, a fixed 240 Hz on
average with a burst of 8 frames free, so a swap that doesn't wait (a locked Mac, a
window occluded from birth, a sleeping display) can't run the loop away, and a healthy
loop, however uneven its frames, never waits. It believes no display's refresh.
**A window swaps only a whole picture it was just given:** a draw or present that raises,
or a view that caught a draw's error, leaves it on its last frame, and output 1's present raising reaches `RenderWatch.failed`, the red
banner, after the others had their picture. A window closes
in this order, or a release can reach the wrong context's objects: that window current,
its presenter released, destroyed, then `Pacer.choose` between frames
(`tests/devices/test_display_hotplug.py::test_output_1_unplugged_hides_at_once_closes_in_order_after_the_hold_and_comes_back`). Creating one
costs 35–50 ms, once.

**Per-output switches** (`overlay.register_switches`): `output.N.picture`
(off: the window ignores the picture wired into it and shows its ground)
and, with two or more outputs or a lone entry whose `dim` is under 1,
`output.N.dim` (multiplied by the master dim). The hands over a picture
are the loaded patch's own nodes, with no switch here. They are **meta
settings**: set from the config at every launch and Cmd+R (defaults
picture on, dim 1), never saved, never in a loadable patch or an undo step;
a switch flipped mid-set lasts until the restart. They can be learned onto
a desk button. What every output draws through is the loaded patch's
camera: the window is the meta controller's, the framing is the look's —
and so are the bus cuts: which of the meta controller's cables from All
outputs reach a window is the loaded patch's (`LoadedPatch.bus`); a window
the loadable patch wires that this Mac has not open is asked for in words
(`graphview.wanted_windows`, `WINDOW_WANTED`). The OUTPUT page says in
words what each output shows.

**The master dim** (`output.dim`, the MASTER fader, the OUTPUT page's first
row) multiplies the finished frame — whatever is wired into the
output — on every output: 0 black, 1 full. It is a meta setting: not
saved, not modulatable, not in any loadable patch or undo step, so every
launch starts at full. On an opaque ground the ground stays opaque black;
in overlay the render fades off the desktop.

**Overlay** is possible only with `output.overlay` true; without it
the render window is always opaque and T, MASTER select and the panel's
toggle do nothing (the OUTPUT page greys it and says why). With it, T
puts output 1 over the desktop: no frame, above everything, clearing to
see-through, clicks passing through (G or PAN takes them back);
`output.bg` and `output.alpha` set the ground and opacity. The
`overlay.*` ids are aliases of `output.*`.

**A screen by name** (`placement.match`): `monitor` and
`control_monitor`, and `monitor` on an `output.screens` entry, may
give a screen's exact whole name, case and all: "TV" does not find
"TV Samsung". Two screens of one name are two screens: "MStar #2" is the
second of them, counted left to right across the desk by the monitor's
frame rather than in the window system's order, so a replug can't swap
them. A Mac's own " (n)" isn't counted, so "DELL #2" works when it lists
"DELL (1)" and "DELL (2)". "MStar" alone on two is the first, with a note
naming both; "MStar #1" on a twin alone uses it, with a note every launch. `placement.labels` gives the word for each screen. An index
still works. A name becomes an index once, at the launch
(`placement.settle`, `app._slots`).

**Where windows open** (`placement.py`): the display rows first, then
`machine.json`'s `windows` (the last quit's
rects — always the plain window's, never a fullscreen cover), else the
render window top-left of the primary screen and the controls flush
right; two later outputs with no memory open 40 px apart. A remembered
rect is used only when enough of it is on a connected screen; otherwise
the default spot, with a note. It is written on quit and
Cmd+R only.

## 15. Hot reload and the watchdog

**Hot reload** (`hotreload.py`). Save a module on `hotreload.MODULES`
while the app runs and live objects pick up the new code in place; a
broken save keeps the last good version and shows the error on the
SYSTEM page. `app.py`, `hotreload.py`, `offline.py` and `watchdog.py`
are cold: changing them needs Cmd+R. A changed `__init__` does not
re-run on live objects. Shaders (`patterns.glsl`, `_common.glsl`,
`shaders/fx/`) and the library's JSON files reload too. The modulation
modules are on the list in dependency order: `modifiers` after
`motion`, `modgraph` before `routing`, `graphview` after `osc`, `ui_graph`
before `ui`; `ui_feel`, the live feel plots, before `ui_routing`. A reload of `ui_graph` keeps the GRAPH page's editor
context (it is held on the panel, not in the module), so the page goes
on drawing with its zoom and selection. The deck (`deck.py`) is on the list after `learn`, before `midi`: a save re-classes the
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
`DeckMetaState` share another object's `__dict__` and must keep their own fields
out of it, so they take slots from a base in cold `hot_slots.py`. A refusal strands
nothing: every other target is re-classed and its hook runs, `error` names each
class refused with its count, and the next save tries again. `tests/contracts/test_kept_for_other_parts.py`
holds the rule on every real class in a hot module, and runs a save through the
real swap in the real app; `tools/drive_hot_reload.py` is how to see one, and
`tools/app_driver.py` keeps stepping across a reload.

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

`kill -USR1 <pid>` dumps every thread on demand (a dump cut short by a
thread that was ending is replaced by one taken a moment later), and a stall
that holds the GIL is caught by faulthandler's timer. The SYSTEM page shows the
log's line once it has entries. Nothing in the watchdog can stop the
show: a log that will not open is kept as an error and the loop goes on.

## 16. Testing

```bash
uv run pytest -q          # the fast tier, in parallel
uv run pytest --all -q    # every tier: fast, slow, live (golden frames are slow)
uv run ruff check .
```

**Measured:** `--collect-only` 6,753 fast tier and 6,976 with `--all`; the fast tier at `-n 4`, `6750 passed,
3 skipped` in 133 s on a shared "Apple M3 Max"; CI's `Fast tier` step on
`ubuntu-24.04`, about four minutes; `--all` not yet timed.

**On Linux** (a cloud session, CI) the GL tests need a display: run the fast tier as CI
does, from `hyperspace-python/`, with `xvfb-run -a uv run pytest -q` (CI's step in
`.github/workflows/tests.yml` adds `-s "-screen 0 1920x1080x24"`, `-rs`, `--dist load`,
`--timeout 120`, `--max-worker-restart=4` and shards the files). On a shared Mac, run it
with a few workers, `uv run pytest -q -n 4`.

**An `--all` before a merge records its durations.** Add `--durations=60` and `-rs`; its
summary line, wall time and slowest list go in the merge body or the PR body, **never in
a commit on the PR**: a commit moves the head that CI just vouched for. The measured line
above is updated from it in the next docs commit that lands anyway, and the tier markers
are re-measured from the same list.

- Tiers: `slow` and `live` are markers each test carries itself (see "Running the
  automated tests" in `TESTING-GUIDE.md`, which also says where the tests live); the
  default run is `-n auto` without them. `slow` is a second or more; CI's `sweeps`
  workflow runs it, less the `live` tests, beside the merge gate. `live` needs what only
  the Mac has and runs only in `--all`. Run `--all` before a merge and after touching
  rendering or loadable patches. A contract any PR can break (the watch list, the
  walls, the words, a registration) stays in the fast tier, however it is spelled.
- **A test stays when it protects an outcome that matters, and for no other reason.**
  `.claude/workflows/test-audit.js` judges the suite against the app as it is: per
  architecture part (§1 of ARCHITECTURE, plus `contracts`, the tests of the repository
  itself), a spec of the outcomes that matter is written from the code and the docs,
  never from the tests; a reader keeps, cuts (dead, history, detail, duplicate,
  insolvent) or marks for rewrite every test against it; two challengers check both
  sides, a cut restored only by a concrete break that would get past the kept tests;
  and a designer lays out `tests/<part>/` from the survivors, by topic, one test per
  outcome where it can. Each stage is its own agent type in `.claude/agents/test-*.md`.
  `tools/suite_audit.py` files each test under its part and validates every file an
  agent writes; its findings go in `docs/TEST-AUDIT-<yyyy-mm>.md`.
- **One tier at a time on a shared Mac**. Every xdist worker
  that imports torch holds about 1 GB, and `-n auto` is sixteen of them
  on the M3 Max: two or three `--all` runs from parallel sessions take
  the machine to 140 GB. A Claude Code session that is not the one
  merging runs the fast tier with a few workers (`-n 4`), one run at a
  time, and leaves `--all`, the goldens and `tests/media/test_live_feeds.py`
  to whoever merges.
- **A builder's last check may be CI rather than a machine slot**. Push, then
  `python3 tools/wait_green.py <pr> <head>`, plain `python3` because it is standard library
  only and `uv run`'s own failure codes would read as its codes. It waits for that head's
  newest `tests` run, and for its newest `sweeps` run where one ran, and exits 0 only if
  each finished with success. 2: one finished any other way, skipped included. 3: the PR's head isn't the one given or moved during the
  wait; it is read again on every poll, since a push cancels the old head's run
  (`cancel-in-progress`). 4: no run appeared in 10 minutes. 5: still going 30 minutes after
  it appeared. 6: `gh` gave no answer, at the first read or for 5 minutes in a row, with
  `gh`'s own stderr shown. 1: bad arguments, a head under 7 characters, or `--help`. It
  only waits and it merges nothing, with two `gh` reads and no other way out
  (`tests/contracts/test_wait_green.py`). `main` has no required checks, so `gh pr merge --auto`
  merges at once: whoever merges waits first, and then merges by hand. CI is ruff, the type
  ratchet and the fast tier on Linux, with the `slow` tests that are not `live` beside it
  (`sweeps.yml`, below), so it sees no `live` test and no Mac GL. A PR
  that touches the render path, the loader or `graphmigrate` still gets an `--all` from
  whoever merges, and a builder reports "CI green at <head>" as that, not as a run of the fast tier.
- **CI is fanned out for the time between merges**. `tests.yml` runs five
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
  junit-*.xml` rewrites the timings. `sweeps.yml` runs `pytest -m "slow and not live"` on
  a runner of its own, at the same time, on every PR that touches anything outside the docs
  and after every push to `main` (`tests/contracts/test_tiers_and_shards.py` holds its
  `-m`); `wait_green.py` waits for it whenever it ran, so a merge waits for the slower of
  the two. When it grows past the fast tier's time, shard it as `tests.yml` does.
  `wait_green.py` polls every 5 s.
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
  The slowest fast-tier test takes about 7 s, far under the limit.
- **The restart cap, measured** (`-n 2`, one test that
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
  cleared). Under `loadgroup` with a cap of 0, any crash ends
  the run and leaves the dead worker's queue unrun (an `--all` with a
  crash of `tests/render/test_segment_and_dream_workers.py::test_vision_frees_each_jobs_memory` said
  "4297 passed" against 4902). **The
  scheduler is `load` with a cap of 4**: a crash or a hang costs its
  one test and the replacement takes the queue; a fifth ends the run
  (re-measured, `--dist load`: cap 0 "1 failed, 30 passed" at `-n 2`
  and "1 failed, 31 passed" at `-n 4`; cap 4 "1 failed, 40 passed" at
  both; six crashing tests under cap 4 at `-n 2` "6 failed, 39
  passed", the run ended, one test lost after the fifth crash). So a
  run that crashed still shows a count to compare with a clean run's,
  and a recurring hang ends it rather than stalling it.
- **What opens the real app's windows is `live`**: they take the focus on a
  Mac on every run, so it's for `--all`, which CI doesn't run. Its fast-tier
  guard has to stand alone, as `test_every_class_in_a_hot_module_can_be_re_classed`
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
  22.8 s). `tests/contracts/test_live_lock.py` proves it with two processes, with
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
  the `gl_window_ok` fixture
  (`tests/media/test_live_feeds.py::test_a_real_syphon_server_is_read_without_upload` does):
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
  Mac's pad on index 0 (a Joy-Con (L), say), and
  `tests/devices/test_pads_sony.py::test_a_sony_pad_through_pad_reads_the_vocabulary_with_touch_and_motion`,
  which faked the buttons but not the GUID, read the Joy-Con's model and
  failed after a real-GL test. The source is fixed too: a test that calls `glfw.init()`
  calls `glfw.terminate()` when it is done (that test does now); the
  guard stays as the belt.
- The fast tier skips two tests on the Mac (`-rs`):
  `tests/devices/test_hand_tapes.py::test_handsio_plays_a_tape_instead_of_the_camera`,
  because no real hand tape has been recorded into
  `tests/fixtures/hands/` (`tools/hands_tape.py record` on the rig);
  and the face shaders' reference-compiler test where `glslangValidator`
  is not installed.
- The parity net: `tests/golden/` traces recorded from the retired HTML
  app (`tools/record_golden.py`, which needs Playwright's Chromium) hold
  geometry exact and the audio chain's behaviour; `tests/legacy_chain.py`
  is a frozen copy of the reference chain that the analyzer's "Legacy 6"
  layout must follow within the parity tolerance (DECISIONS, Audio). Re-freeze it only when the maths
  changes on purpose.
- GL and imgui run headless: every shape renders offscreen, every panel
  page draws and fits, every factory effect compiles. Extra windows and
  screens are fake GLFW window systems (`tests/host/test_windows_and_presenting.py`).
  `HYPERSPACE_FRAMES=n uv run hyperspace` is a windowed smoke run.
- Driving the panel: `tests/ui_driver.py` clicks, picks from combos and
  types into sliders through imgui's own input queue, finding each
  control by its id (`instances.1.fit`), not by where it was drawn —
  `tests/panel/test_widgets_write_the_base.py` on the headless rig. `tools/app_driver.py`
  runs the same actions in the real app, from a seeded fresh home, and
  captures both windows (`tools/drive_instances.py`, a demo script). The
  `drive-the-app` skill (`.claude/skills/`) is the how-to for a demo or a
  look by eye, and why not Dear ImGui's Test Engine.
- The patterns: `tests/render/test_face_patterns.py` holds the shader to
  `patterns.py`'s table and checks every input moves every mode;
  `test_the_face_shaders_pass_the_strict_compilers` runs
  `glslangValidator` and skips where it is missing.
- The fonts: the panel draws only the faces in `hyperspace/fonts/`
  (Inter Medium for words, Inter Bold for the tracked labels, JetBrains
  Mono SemiBold for numbers, DejaVu Sans merged behind all three for
  the symbols they lack; its README has sources and licences), never a
  system font, so a fit test measures the same on the Mac and in CI and
  holds every line whole everywhere. A fit test that breaks is fixed in
  the layout, not loosened.
- The golden frames: `tests/render/test_golden_frames.py` compares every fixture
  loadable patch's frames to the byte, on `GL_RENDERER` "Apple M3 Max" only
  (anywhere else, or with none recorded, it skips with a note).
  `tools/golden_frames.py` diffs them and writes a contact sheet of what
  moved; `--record` re-records (`--only` a few). How, when and why to
  re-record: §2, "Golden frames". The render graph's own tests: `tests/graph/test_rebuilds_and_mutes.py`,
  `tests/render/test_ghost_hands.py`, `tests/devices/test_hands_drawn.py`,
  `tests/graph/test_instances.py`, `tests/graph/test_point_cloud.py`,
  `tests/render/test_scene_pass.py`.
- The modulation graph and the node editor, all headless:
  `tests/routing/test_modulation_graph.py` (the sort, the loops, the edges the design
  names, a param applied once a frame), `tests/routing/test_modifiers.py` (each
  kind on a scripted input, the loadable patch key, undo, the
  MODIFIERS strip), `tests/panel/test_canvas.py` (the model with no imgui,
  and the page drawn once on the real `imgui_node_editor` under the test
  imgui harness), `tests/graph/test_editor_groups.py` (every edit through the
  page's functions — no test can drag a mouse on the widget),
  `tests/graph/test_editor_edits.py` (the wire list, outputs as nodes, the
  canvas's render edits).
- A test-order dependence:
  `tests/host/test_boundary.py::test_a_broken_adapter_is_a_note_not_a_crash`
  fails when `tests/render/test_segment_and_dream_workers.py` runs before it (its
  `monkeypatch.setitem(sys.modules, "hyperspace.dream", …)` is bypassed
  once `hyperspace.dream` is an attribute of the package). The full
  suite's alphabetical order hides it; it reproduces on the base build.
- The shapes: `tests/render/test_shapes.py` holds every shape to its
  recorded digest (`tests/golden/shape_digests.json`, floats rounded to
  1e-9) and every 4D shape to `VOLUME_FLOOR` through each W plane;
  `tools/turntable.py` draws the same sweeps (§1).
- Fixtures: `tests/fixtures/` holds the test-only loadable patches,
  patches, recordings and probes a test copies into a scratch library or
  reads (`presets/`, `patches/`, `modifiers/`, `macro-candidates/`,
  `desk-faders/`, `desk-findings/`, `dance-sources/`, `grab-follow/`,
  `osc/`, `clouds/`, `hands/`, `pads/`, `devices/found.json` — the units
  the device probe printed on the Macs — and the rest). Its `*.wav` files are
  generated on demand (`tools/gen_test_audio.py`) and gitignored.
  A test builds the loadable patch it needs; a fresh test home is empty
  (`conftest.boot_home` seeds nothing).
- Import boundaries are tests: the core never imports `midi`, `bridge`
  or `dream`; importing `app` imports none of `midi`, `bridge`, `dream`,
  `osc`, `leap`, `torch`, `pythonosc` (`devices.py` imports each inside
  its device's `open`); `hands/core.py`, `hands/signal.py`, `lfo.py`,
  `tempo.py`, and `undo.py` import nothing from the package; only
  `osc.py` and `devices.kinds()` name the OSC device; `library.py` never
  imports `config`.
- The devices: `tests/devices/test_device_catalog.py` (the catalog's records against
  `tests/fixtures/devices/found.json`), `tests/devices/test_detected.py` (detection, seats and the list the
  registry watches), `tests/devices/test_entries_and_list_changes.py`
  (the protocol and the registry over fakes), `tests/devices/test_schemes_and_ownership.py` (two desks, the pad and the
  hands on the registry, over a fake MIDI bus), `tests/devices/test_sinks.py`,
  `tests/devices/test_osc.py` (`pythonosc`'s client to 127.0.0.1 on a port the
  device bound itself) and `tests/devices/test_point_clouds.py`.
  `tests/host/test_boundary.py`'s `ORDER` pins the three device slots.
- This Mac's store and the meta controller: `tests/library/test_machine_store.py`
  (one reader, one merging writer), `tests/library/test_meta_controller_saves_itself.py`
  (`metastore.Saver`) and `tests/library/test_group_check.py` (`tools/group_check.py`).

### Benchmarks

Two, both run from `hyperspace-python/`, about a minute each and twice that
with `--ref`. Neither needs a library, a patch or a device set up, and neither
reads or writes this user's home. No engine may be running; close other heavy
work (Docker, a build) and be on power, or the numbers are that work's too.

| Changed | Run |
|---|---|
| the frame, the graph, effects, shapes, modulation, the panel, the wire | `uv run python tools/bench.py --ref main` |
| the dream, person mattes, body pose, cameras, Syphon, recording, or anything on Metal compute or the Neural Engine | `uv run python tools/bench_hw.py --ref main`, on the show Mac |

- **`--ref main`** runs this tree and `main` one after the other and prints
  `SLOWER` or `faster` for what changed past the noise. It is the comparison to
  put in a PR. `--save` and `--against` compare with an earlier run; `--only`
  runs some cases and `--list` names them.
- **`tools/bench.py`** is the standard one: the engine's and the panel's work a
  frame under thirteen generated patches. Off a Mac a software rasteriser
  draws, so only `--ref` means anything there, and only for the CPU's side.
- **`tools/bench_hw.py`** is the on-hardware check: each part's own job time
  and rate, what it costs the engine and the panel, and the load on the GPU and
  the Neural Engine. A part the Mac lacks is skipped with why, so read the
  `skipped` lines before calling a change checked. A cloud session cannot run
  it: say in the PR that it is still to run.
- **The exit code is not the verdict on speed.** 1 is a case that broke, 2 two
  runs that cannot be compared; `SLOWER` exits 0.

### Doc tails

`DECISION-REGISTER.md`, `DECISIONS.md`, `plans/11-hand-checks.md` and
`plans/README.md` merge by union (`.gitattributes` at the repo's root):
two PRs that each add a row at the tail merge clean, both rows kept. Most replayed
conflicts were these files, not code.

- **What it costs.** Git no longer stops two PRs that took one number, so
  `tests/contracts/test_doc_tails.py` does: register rows and sections, hand-check group
  letters and check numbers each unique. Take the next free number after merging main.
- **What it can't see.** Two PRs that edit one prose line keep both versions, so read
  the merged preamble of a doc you edited. Each side's added lines stay in one block,
  but a line both ends share, usually the blank between them, is kept once.
- **What a section can lose.** `tests/contracts/test_doc_tails.py` also fails on a heading with
  nothing under it, two "Judge it." lines under one heading, a row with no section or a
  section with no row, a table row's cell count, and a check outside a lettered group.
  **Keep the union with this test.** Where both sides of a merge append, siblings at one
  tail cost blank lines and no text. The one way to lose text is a commit that deletes from
  its own section to the file's end: the union then hides that from a merge that would
  have stopped on it. So edit your section up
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
  (with it on `main`). So a PR showing a conflict in these files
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

- **Linux, not macOS.** A `macos-15` job was tried: its GL
  is "Apple Software Renderer" (no GPU in the runner's VM), it has no
  Ultraleap SDK, and about fifty tests hung there to the 120 s timeout,
  30+ minutes against Linux's 2.5. Runners cost nothing on a public
  repository; the time and the hangs decided it. GL on Linux
  is Mesa's software rasteriser, llvmpipe. What only the Mac can judge
  skips or loosens itself, narrowly: the golden frames (`Apple M3 Max`
  only), the fit tests above,
  and `support.outputs.same_bytes`, which holds two pictures byte for byte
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
  `tests/render/test_golden_frames.py` keeps its own
  module-scoped context for its module-scoped rig.
- **The type ratchet**. A new pyright complaint fails, an old
  one doesn't: `tools/type_ratchet.py` counts them against
  `tools/type_baseline.json` by file and rule, under `[tool.pyright]`
  (pyright pinned exactly in the dev group). It holds in the fast tier,
  `tests/contracts/test_type_ratchet.py::test_no_new_complaint_in_the_app`, so CI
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

- **Frame pacing with two screens has never been observed by a person.**
  Output 1 waits for its screen and later outputs do not; whether that
  paces the loop on two real screens, and whether a non-waiting
  fullscreen output tears, is unknown. **A window on a 60 Hz display here
  swaps at 120** (measured on this Mac: macOS's swap doesn't follow the
  window's own display), so the floor believes no display's refresh.
- **The app looks for MIDI ports every 2 s**, desk or none. A look makes
  no client (`midiports`) and costs about 0.25 ms a pair of ports on the
  frame thread.
- **No mouse drag on the GRAPH page has been tested**: the tests drive
  its functions and draw the real widget headless, never a real drag.
- **Two Macs sharing a library must run the same build**: an older build
  refuses a file a newer one wrote.
- **Media**: Resolume and TouchDesigner have never sent us or received a
  frame, `extra_ips` is unverified, and output 1 cannot be publish-only
  (§5, "Media").
- **Bridge, OSC, MIDI-out and recorded clouds are set by hand** in
  `machine.json`'s `meta` with the app closed, and the config's keys the
  same way (DEBT `config-keys-not-on-the-system-page`,
  `clouds-in-the-meta-controller`).
- **The golden frames prove pixels only on "Apple M3 Max"**; on any
  other Mac the test skips.
- **On a 3D shape, the W planes' readouts keep counting**: `shape.1.phase.*`
  and ROUTING show the W planes turning though the shape does not; only
  the shape's panel's dimmed W keys say they do nothing.
- **`patterns.glsl` on Apple's GL is unverified**: it was checked only
  in a container with Mesa. The pattern panel's fit is
  held in the bundled fonts, the same on the Mac (§16).
- The amber "filled" pad light and the save-as blink use Akai's
  documented velocities and have not been confirmed on an APC40 mk1.
- **A display coming and going** (`hotplug.py`) has only met a virtual display on a locked Mac, never a real cable.
