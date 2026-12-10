# Plan 102 — a slice mapped onto a 3D mesh from a known projector

**Proposed** (2026-12-10). Not built. Size **L**. Builds on the surfaces as they are
(`surfaces/3`: slices, pins, the spline grid, masks). Its own PR per phase.

## Why

To project onto a structure that is curved everywhere — a large tent, a tension structure,
a membrane roof — where no part is flat and the surface can fold so that one part of it
hides another from the projector. A corner pin needs flat regions. The spline grid can bend
onto a gentle curve by hand, but it is one sheet over the window: it cannot represent a
part of the surface hidden behind another, and at 16 × 16 cells it runs out on a large
structure.

The inputs are what a rigger and a designer already have: the structure's mesh (from the
fabric engineer's CAD, a scan, or Blender), the projector's position and orientation
(measured, or a target position and orientation), and its lens (throw ratio and lens shift
from the datasheet). From those, the output's picture lands on the structure by
construction, and the operator touches up what the measurements got wrong.

## What the code has now

- A slice is drawn one of two ways (ARCHITECTURE, "Drawing"): flat, per fragment through
  its pin's inverse homography; or, with a `grid`, as triangles (`surfaces.tessellate`)
  whose vertices carry a window position in px, a (u, v) on the slice and a homogeneous
  weight `w`, drawn by `MESH_VS` / `MESH_FS`, which sample the picture at (u, v) through
  the slice's `src` quad (`u_fwd`).
- `surfaces.evaluate` is the pin's homography plus the grid's offset at (u, v).
- The presenter draws step 6 into the bound framebuffer with no depth attachment
  (`Presenter._surface`, `_slice_by_slice`); `MESH_VS` writes z = 0.
- Cameras have a pose and a field of view across the shorter side, no lens shift
  (`view.CameraState`, `geometry.eye_matrix`). The surfaces leaf may not import `geometry`.
- `handmesh.read_glb` reads a glTF binary's JSON and buffer chunks; nothing reads a static
  mesh or an OBJ.
- No OpenCV: any solve is numpy.

The key fit: a mesh vertex seen through the projector gives exactly the vertex the mesh
shader already takes — window position from the projection, (u, v) from the mesh's
texture coordinates, `w` from the projection's clip w. The draw side changes only by
adding a depth test.

## The owner's decisions to take

1. **A mesh mapping is a slice whose pin is replaced** *(rec)*. A slice gains an optional
   `mapping`: a mesh, a projector pose and a lens. With a mapping, the slice's `dst` quad
   is unused and where (u, v) lands is the projection of the mesh's surface point at
   (u, v). Everything else a slice has stays: `src` (which part of the picture wraps the
   mesh), `name`, `on`, `feather`, its place in the draw order, and the display's masks
   after it. A display can mix mapped slices, warped slices and flat pins. Clearing the
   mapping gives back the pin.
2. **The lens is the datasheet's terms** *(rec)*: throw ratio (distance ÷ picture width),
   lens shift x and y (fractions of the picture's width and height, 0 = centred), square
   pixels, no lens distortion. The aspect is the window's. The alternative is raw
   intrinsics (fx, fy, cx, cy), which only a calibration tool produces. Residual lens
   distortion is left to the touch-up grid (decision 7).
3. **Units and frame are the mesh file's** *(rec)*: metres, glTF's y-up. The projector's
   position is in metres and its orientation is yaw, pitch and roll in degrees, in the
   mesh's frame, because that is what a rigger measures and types. Stored as typed.
4. **Mesh files live in the library** *(rec)*: `<library>/meshes/<name>.glb` or `.obj`,
   so both Macs see the same file. A static mesh: positions, `TEXCOORD_0` and triangles;
   every mesh primitive in the file merged, node transforms applied; no skin, no
   materials. A surface row names the file and records its content hash; a file that has
   changed since is drawn as it is now and said in words on the SURFACE page. OBJ is read
   too because it is what Rhino and most fabric-engineering tools export; it is about 60
   lines.
5. **Occlusion by a depth test against the mesh itself, from the projector** *(rec)*. A
   mapped slice is drawn into an offscreen target of the window's size with a depth
   attachment (colour plus cover), then mixed over the earlier slices like any other
   slice. Both faces of each triangle are drawn by default, since fabric is lit from
   either side; a per-slice **cull back faces** switch is there for a closed solid.
6. **UVs come from the file** *(rec)*. The designer decides how the 2D picture wraps the
   structure, in the tool they modelled it in. A mesh with no `TEXCOORD_0` (or OBJ `vt`)
   is refused in words. UVs must lie in the unit square; a UV seam is a seam in the
   picture, which is the designer's choice. Generating UVs ("as seen from a viewpoint")
   is not in this plan.
7. **Touch-up is the existing grid, over (u, v), after the projection** *(rec)*: a mapped
   slice may carry a `grid` whose offsets (window fractions) are added to the projected
   position, as they are added to the pin's today. The operator nudges with the editor
   they know. Nudges large enough to need a different pose belong to phase 4's solve,
   not the grid.
8. **The next schema version, `surfaces/4`**, for `mapping`. `tools/migrate_library.py`
   lifts a `/3` file (every slice gains no mapping). An older build reads a `/4` file as
   one it can't read and never writes over it, as with `/3`. Both Macs on this build
   before anyone maps.
9. **Pose from points, in this plan or the next** *(rec: in this plan, as its last
   phase)*. Measured poses are off by centimetres and tenths of a degree, which shows on
   a 20 m structure. With the lens known, four or more pairs (a known 3D point on the
   structure, and where it is on the projector) fix the pose. With six or more, the lens
   too. Solved in numpy (DLT for a start, then Levenberg–Marquardt on reprojection error).

## The model (`surfaces.py`, a leaf; a new leaf `meshfile.py`)

- `meshfile.py` (numpy and the standard library): `read(path) → MeshData` for `.glb` and
  `.obj` — positions (n, 3) float32, uvs (n, 2) float32, triangles (m, 3) uint32, a content
  hash, and the named nodes of a glb (empties called `anchor-*` and the like, for phase
  4's point picking). `handmesh.read_glb`'s chunk reader moves here and `handmesh` imports
  it, so there is one glb reader.
- `surfaces.Mesh`: a frozen, hashable value holding the arrays as bytes and the hash, so a
  `Slice` stays a frozen value and stays the presenter's cache key. `surfacelist` resolves
  a row's mesh name through `meshfile` and builds it; `outputs` still imports only
  `surfaces`.
- `surfaces.Projector(position, ypr, throw, shift)` and `surfaces.Mapping(mesh, projector,
  cull)`. `projector_matrix(projector, size) → 4×4` (view times an off-axis frustum),
  written in `surfaces`, since the leaf may not import `geometry`.
- `evaluate` for a mapped slice: the projection of the mesh's point at (u, v), plus the
  grid's offset. That point is found through the UV triangles (a lookup on the UV mesh),
  and may be hidden, so `evaluate` gives where it lands, not whether it is seen.
- `tessellate` for a mapped slice: the mesh's own vertices (no subdivision), each
  projected to window px with its uv and clip w, plus a depth. With a grid, its offset at
  each vertex's uv is added. A mesh's flat triangles map exactly: the projection of a
  flat triangle is a triangle with perspective-correct interpolation. How closely the
  mesh's facets follow the real fabric is the file's density, nothing here.
- `through` (window point → picture point) for a mapped slice: a CPU ray cast from the
  projector through the window point against the mesh, nearest hit, its uv through
  `src`. Used by the editor only, never per frame.

All of it pure numpy and tested without GL.

## The stage (`outputs.py`)

- A display with any mapped slice is drawn slice by slice (`_slice_by_slice`), as a warped
  one is now.
- A mapped slice: its triangles cached per (slice, window size) as now; drawn into a
  presenter-owned offscreen target (RGBA plus a cover channel, and a depth attachment,
  one per presenter, resized with the window), cleared, depth test on, back faces culled
  only when `cull` is set; then that target mixed over the bound framebuffer by its cover,
  the same dual-source arithmetic the slices use now.
- `MESH_VS` gains the vertex's depth (z) beside its w, so flat and warped slices are
  unchanged (z = 0, depth test off).
- Feather: the ramp in (u, v) near the UV square's border, as now. A mesh whose UVs do not
  reach the border has no feathered edge there; its silhouette against the projector is
  hard. A silhouette feather is not in this plan.
- Cost: a 100k-triangle mesh is one draw into a window-sized target, built on an edit
  only. Frame time should stay as with one warped slice; a hand check holds it.

## The editor (`ui_surface.py`)

- Per slice: **map onto mesh…** picks a file from `<library>/meshes/`, then fields for the
  projector's position (m), yaw / pitch / roll (°), throw ratio and lens shift x / y.
  **clear mapping** goes back to the pin.
- On the projector: the test card in UV (a grid with labelled cells), and the mesh's
  wireframe, so a misplaced projector or a coarse facet shows on the fabric.
- The touch-up grid works as now: **warp** on a mapped slice adds a grid over (u, v).
- On the editor's wall canvas: the projected mesh outline. A 3D view of the structure
  and the projector's frustum is not in this plan (it is what an operator would ask for
  next).
- Phase 4: **solve pose** — pick a named point from the file (or a mesh vertex by its
  index), drag a crosshair on the projector onto where that point really is, repeat for
  four or more; the residual per pair in px is shown; **apply** writes the solved pose
  (and lens, with six or more) into the fields. Undo as the surface page has it (DEBT
  `surface-undo`: there is none yet; the fields are the way back).

## Build order

1. **Model**: `meshfile` (glb and OBJ, named nodes, hash; `handmesh` moved onto it),
   `Mesh`, `Projector`, `Mapping`, `projector_matrix`, `evaluate` / `tessellate` /
   `through` for a mapped slice, `surfaces/4` read and write, refusals, the migration.
   Pure tests: a unit quad mesh with UVs equal to its corners, projected from straight on
   with no shift, lands where the pin with the same corners lands; lens shift moves the
   picture by the expected fraction; a vertex behind another along a ray is the one
   `through` does not return; a mesh with no UVs and UVs outside the unit square are
   refused in words.
2. **Stage**: the offscreen target with depth, `MESH_VS`'s depth, mixing, culling. GL
   tests: the unit quad drawn mapped matches the same quad drawn as a pin within one level
   of rounding; two overlapping sheets show only the nearer one's picture; a flat and a
   warped slice draw byte for byte as before (the existing goldens unmoved).
3. **Editor**: the mapping fields, the mesh picker, the UV test card and wireframe on the
   projector, the touch-up grid on a mapped slice.
4. **Pose from points**: named points, the crosshair pairing, the solve, residuals.
   Pure tests: a pose solved from the projections of known points is the pose they were
   projected with (to 1e-6), with noise added within a pixel's error.
5. **Docs**: ARCHITECTURE (three ways a slice is drawn; `meshfile` in the leaves),
   DECISIONS rows, DEBT for what is left (no silhouette feather, no generated UVs, no
   lens distortion model, no 3D view), hand checks.

## Size

**L**: about 3,000–3,500 lines with tests. The model and its tests are about a third, the
stage the smallest part, the editor the largest; the pose solve is about 500 of it and
can be its own PR.

## Hand checks

- A paper or fabric model of a curved shape, its mesh in Blender with UVs, a projector
  measured with a tape: the UV grid lands on the model, with an error the touch-up grid
  can take out.
- A fold: a sheet partly behind another from the projector shows the picture only on the
  front sheet, with no ghost of the hidden part's content.
- Two projectors on the same mesh and the same UVs: the picture is continuous across
  where they meet (overlap brightness is not handled: no edge blending yet).
- Pose from points: six points on the model, the solve's residuals under 2 px, the UV grid
  on it after.
- Frame time unchanged with one mapped slice of a 100k-triangle mesh.

## Not in this plan

Edge blending across projectors' overlaps, brightness compensation for grazing angles and
distance, lens distortion models, generated UVs, a silhouette feather, camera-based
automatic calibration (structured light), a mesh that moves, and rendering the 3D scene
itself from the projector's position (content that is correct from an audience's
viewpoint, rather than a picture wrapped onto the fabric).

## Open questions for the owner

- Which file formats the structure designers actually send (glb, OBJ, FBX, Rhino `.3dm`).
  The plan reads glb and OBJ; anything else is converted in Blender first.
- Whether projector poses will be measured (a total station, a tape) or only targeted. If
  only targeted, phase 4 is not optional.
- Whether a tent's interior and exterior are ever projected at once from opposite sides,
  which is two slices on two displays with the same mesh and `cull` off — supported as
  written, but worth a hand check on a real fabric.
