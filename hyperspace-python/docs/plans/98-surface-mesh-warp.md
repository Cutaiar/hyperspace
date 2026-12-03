# Plan 98 — a slice bent onto a curved surface: the mesh warp

**Built** (2026-11-30): the four recommendations below taken, each a DECISIONS row marked
rec; the bump is `surfaces/3`. A vertex carries the pin's homogeneous weight and (u, v) in
place of a bilinear `src`, so a grid that bends nothing draws exactly as the pin. The
projector's handles are capped at 128 (DEBT `surface-warp-marks-cap`). Size **M–L**. Needs
[plan 97](97-surface-slices.md) landed (and so 96). Its own PR.

## Why

To project onto surfaces that are not flat (a column, a dome, a curtain, a car's panel),
and to correct a projector lens's barrel bend, which a corner pin cannot straighten.

## What 96 and 97 leave

Slices: a `src` quad in the picture, a `dst` quad on the window, drawn per fragment through
an exact inverse homography, in list order, with feathered edges, under the display's masks.

A homography has an exact inverse per pixel; a curved warp has none in closed form. So this
plan changes **how a warped slice is drawn**: as a mesh of small triangles with source
coordinates at each vertex, rather than by inverting per fragment.

## The owner's decisions to take

1. **A warp is a grid on a slice, on top of its pin** *(rec)*: a slice keeps its four `dst`
   corners (the pin), and an optional `grid` of control points stored as offsets from where
   the pin puts them. Clearing the grid gives back the pin. Resetting the pin moves the grid
   with it.
2. **The curve between control points is a smooth spline** *(rec: Catmull-Rom across the
   grid, so the surface passes through every point you place)*, not a straight bilinear
   patch. Bilinear is offered as a per-slice choice for faceted shapes.
3. **The grid's size changes without losing the shape** *(rec)*: going from 3×3 to 5×5
   resamples the current curve into the new points.
4. **The next schema version** (`surfaces/3` if plan 97 bumped to `/2`, else `/2`), for the
   `grid` field: an older build reads the newer file and never writes it, as `displays.py` treats a newer file. Both Macs should be on this build before anyone
   warps.

## The model

A slice gains an optional `grid`: `{"cols": c, "rows": r, "curve": "spline" | "linear",
"offsets": [[dx, dy] × (c+1)(r+1)]}` in window fractions, row by row from the top. 1 ≤ c, r
≤ 16. The model adds `evaluate(slice, u, v) → (x, y)` (the pin's homography of (u, v),
plus the interpolated offset), and `resample(grid, c, r)`. Both are pure numpy and tested
without GL.

## The stage

- A slice with no grid draws exactly as in 96 and 97 (the per-fragment homography). Every
  96/97 test stands.
- A slice with a grid is tessellated on the CPU when it changes (cached by the surface's
  generation and the window size): each grid cell is subdivided into 8×8 quads. Each vertex
  is at `evaluate(u, v)` in window px, with `src` coordinates from bilinear (u, v) across
  the slice's `src` quad. It is uploaded as one vertex buffer and index buffer on the
  presenter's context (vertex arrays are per context, so it is the presenter's own) and
  drawn with `MESH_VS` / `MESH_FS`.
- Linear interpolation of `src` across each small triangle is the one approximation. At
  8×8 per cell the error is well under a pixel for a reasonable bend. A test holds it to
  that against `evaluate` on a known curve.
- The slice's feather in mesh mode is a ramp in (u, v) near its border, carried as a vertex
  attribute, not the distance to a quad.
- Mipmaps and anisotropy as in 96, judged by the mesh's smallest cell scale.
- Cost: at 16×16 cells × 64, under 33k triangles per warped slice, built only on an edit.

## The editor

- Per slice: **warp** with cols × rows (default 3×3), spline or linear, **clear warp**.
- Grid handles on the wall canvas and on the projector. Click to select, ⇧-click or box to
  select several, drag or nudge them together (arrow 1 px, ⇧ 10 px).
- Select a whole row or column by clicking its line. Spread or squeeze the selection about
  its centre (⌘-drag).
- The test pattern's grid matches the warp grid, so a bend in the projected lines shows
  where a point is off.
- Changing cols or rows resamples (decision 3).

## Build order

1. Model: `grid`, the new version's read and write, refusals, `evaluate`, `resample`; pure tests (a zero
   offset grid is the pin exactly; the spline passes through every control point;
   resampling a curve keeps it within a tolerance).
2. Stage: tessellation, buffers, mesh shaders, feather in (u, v), mipmaps; GL tests (a zero
   grid draws as the per-fragment pin within one level of rounding; a known bend lands known
   pixels; a reload and a resize rebuild the buffers).
3. Editor: grid handles, multi-select, row/column, spread, resample.
4. Docs: ARCHITECTURE (two ways a slice is drawn), DECISIONS rows, hand checks.

## Size

**M–L**: about 2,000–2,500 lines with tests. The mesh maths and drawing are about a third.
The editor is the larger part: multi-select, rows and columns, and resampling are where the
time goes. The schema bump and its reader are small.

## Hand checks

- A test grid projected onto a cylinder reads straight from where the audience stands after
  a 5×3 warp.
- A projector's barrel bend straightened on a flat wall with a 3×3 warp.
- Going from 3×3 to 5×5 keeps the shape; clearing the warp leaves the pin.
- Frame time unchanged with three warped slices (the mesh is built on an edit only).

## Not in this plan

Edge blending across projectors, warping from a scanned 3D model or camera-based automatic
calibration (structured light), and a warp that moves with time (a modulated surface).
