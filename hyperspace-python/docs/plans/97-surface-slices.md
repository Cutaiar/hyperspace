# Plan 97 — several flat faces per projector

**Built** (2026-11-30): the four recommendations below taken, each a DECISIONS row marked rec;
the bump is `surfaces/2`. Reorder is by ↑ / ↓ per row, not a drag (DEBT
`surface-reorder-by-arrows`). Size **S–M**. Needs
[plan 96](96-surface-mask-and-corner-pin.md) landed. Its own PR.

## Why

To map a box (or any set of flat faces) with one projector: each face shows its own part of
the picture, squared onto that face.

## What 96 leaves

- The file already holds a list of slices per display (`surfaces/1`): each a `src` quad in
  the picture and a `dst` quad on the window. The presenter already draws any number of
  them, each through its own inverse homography, with the display's masks over all.
- 96's editor makes exactly one slice, with its `src` the whole picture.

So this plan is almost all editor. The renderer gains overlap order and per-slice
soft edges. The new fields below are optional with defaults. Without a schema bump, an older
96 build reads them as absent, draws the slices without them, and would drop them on its
next edit. Decision 3 settles whether to bump.

## The owner's decisions to take

1. **A slice's source is a quad in the picture, not only a rectangle** *(rec)*: a face may
   take a slanted part of the picture. Default for a new slice: a rectangle.
2. **Overlap: the later slice in the list is on top** *(rec)*; the list order is the draw
   order, and it can be dragged.
3. **Both Macs on one build before anyone edits a slice's new fields** (no bump), or a bump
   to `surfaces/2` with the older build refusing to write a newer file. *(rec: bump; it costs
   one reader case.)*
4. **Corners weld** *(rec)*: a box's faces share edges, so two slices' `dst` corners within
   a few px snap together and move as one until pulled apart with ⌥.

## The model

Each slice gains: `name` ("top", "left"), `on`, `feather` (px, its own `dst` edge softened,
for a face's border), and nothing else. Welds are not stored: they are found on each drag from
coincident points, so a file stays simple.

## The stage

- Slices drawn in list order, each `over` the last on the ground.
- A slice's `feather` softens its `dst` edge in the same pass (distance to the quad's edges
  in window px, as `POLYGON_FS` measures).
- A slice that is off or refused (crossing, degenerate after an edit) is skipped and named
  in the pane's words; the others still draw.

## The editor

- **Slice list** in the pane: add, duplicate, delete, rename, on/off, drag to reorder; the
  selected slice's handles shown (others faint).
- **Two canvases**: *source* (the picture, with the slice's `src` quad on it) and *wall*
  (the window, its `dst` quad). Select a slice in either.
- **Split helpers**: "split the picture in N across / down" makes N slices with rectangular
  sources side by side and their `dst` laid out the same, to drag onto the faces.
- **Weld** on the wall canvas (decision 4), nudge as in 96 (moves every welded corner).
- **Solo** a slice: the projector shows only it with the test pattern, to place one face at
  a time.
- Masks stay the display's (96's), drawn over every slice.

## Build order

1. Model fields, reader and its refusals; the bump if chosen; merge tests.
2. Stage: order, feather, skipped slices; GL tests (two overlapping slices, the later on top;
   a feathered edge's ramp; an invalid slice skipped and the rest drawn).
3. Editor: list, two canvases, split, weld, solo.
4. Docs: ARCHITECTURE's surface stage, DECISIONS rows, hand checks.

## Size

**S–M**: about 1,200 lines with tests, two-thirds of it the editor (two canvases, welding,
the list). The stage change is small because 96 already draws a list of slices.

## Hand checks

- Three faces of a box from one projector, each showing its own part of the picture,
  meeting at the box's edges with no gap and no double.
- Dragging a shared corner moves both faces' corners; ⌥ pulls them apart.
- Solo plus the test pattern lets one face be placed while the others are dark.

## Not in this plan

Curved or bent faces (98), a face's source taken from another output or another picture
(every slice samples its own display's output), and blending two projectors onto one face.
