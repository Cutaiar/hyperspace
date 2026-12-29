# Plan 96 — a display's surface: masks and the corner pin

**Building** (2026-11-30) on `claude/nice-gauss-d92fll`. Size **M**. The owner took the
five recommendations below on 2026-11-30. The first of three: 96 (masks and a
corner pin), [97](97-surface-slices.md) (several flat faces per projector),
[98](98-surface-mesh-warp.md) (mesh and curved warp). Each is its own PR, in that order. This
one adds the file, the stage and the editor the other two build on.

## Why

The owner wants to project onto real objects: to black out the parts of a projector's
picture that would spill off the object (masking), and to bend the picture so it lands
square on a surface the projector isn't square to (corner pinning).

## What the code has (read 2026-11-30)

- **Every window ends in one call.** Each window, output 1's included, is drawn by
  `Presenter.present(handoff, size)` (`outputs.py`), from `app._present` and its
  further displays (`_also_handoff`). Output 1's picture reaches its presenter whole, with
  the hands, mix and dim already in it. Later outputs get theirs as a `Handoff` the
  presenter composes: the ground, the frame, the hands, the readout, the mix, the dim
  (`Handoff` steps 1–5). So the last thing done before `swap_buffers` is always
  `Presenter.present`, on every window.
- **A display, not an output, is the physical projector.** An output may go to several
  displays (`Slot.also`, `Also`), and each display already has things of its own: its
  flips, its fullscreen (`displays.py` rows, keyed by display label, shared by both Macs in
  `<library>/displays.json` through `sharedfile`). Edited on the panel in the displays
  section (`ui_displays._row`).
- **Masks.** `masks.POLYGON_FS` already turns a polygon into a mask by signed distance,
  with grow, feather and invert (the hand mask's). It runs on the renderer's context and
  takes at most `MAX_POLYGON` (8) points.
- **Publishing.** Syphon and NDI are handed `Renderer._published(v)`: the output's handoff
  presented into a tap by the renderer's own `_tap_presenter`, not by any display's.
- **The render window's mouse** (`app.Mouse`, output 1) maps the cursor through the flips
  (`app.flipped`) before it orbits.

## The owner's decisions (2026-11-30: the recommendations, taken)

1. **A surface belongs to a display, not to an output, and is not a graph node.**
   *(rec)* It is the projector's: two projectors showing output 2 need two different pins.
   GRAPH's output node only says it ("2 displays · 1 pinned, masked"), and the editor is
   reached from the display's row. A graph node would have to belong to one output and
   would be saved in the loadable patch. A preset load would then move the calibration,
   which the rule for output switches already forbids (DECISIONS: "each output's switches
   are rig settings").
2. **It is kept in `<library>/surfaces.json`, next to `displays.json`, keyed the same way
   and merged the same way** *(rec)*: the same projector on either Mac lands the same,
   a later `at` wins per display, and an unreadable or newer file is never written over.
   The alternative is `<home>/surfaces.json` on each Mac, if the two Macs are never at the
   same venue.
3. **Published frames are before the surface** *(rec)*: Syphon and NDI carry the
   picture, not one projector's calibration. This needs no code, since `_tap_presenter` has
   no surface.
4. **Masks are drawn in the projector's space** *(rec)*, after the pin: you mask where light
   lands, whatever the warp does.
5. **`--laptop` reads no surfaces**, just as it reads no display rows.

## The model (`surfaces.py`, a leaf: no GL, no imgui, nothing of the package)

```json
{"schema": "surfaces/1",
 "displays": {"EPSON PJ #1": {
    "at": 1733000000.0,
    "on": true,
    "slices": [{"src": [[0,0],[1,0],[1,1],[0,1]],
                "dst": [[0.03,0.05],[0.97,0.02],[0.99,0.96],[0.01,0.99]]}],
    "masks": [{"points": [[0.1,0.1],[0.9,0.1],[0.5,0.9]],
               "feather": 6, "invert": false}]}}}
```

- Points are fractions of the display's window, **top-left origin, y down**, as the person
  sees the wall. A resolution change keeps the calibration.
- **A pin is one slice whose `src` is the whole picture.** The file and the stage take a
  list of slices from the start, so plan 97 needs no schema bump. This plan's editor makes
  and edits exactly one slice, and the reader accepts any number.
- `src` is in picture space (the frame), `dst` in window space; both are quads, in order
  TL, TR, BR, BL.
- The model holds `Surface`, `Slice`, `Mask` (frozen dataclasses), `read` / `text` (the
  `surfaces/1` shape, refusing in words a quad that is not four points, a self-crossing
  quad, a point far outside [−1, 2], or a mask under three points), `homography(src, dst)`
  (the 3×3 by the direct linear transform, in numpy), `identity(s)`, and `merged` (the
  later `at` per display, as `displays.merged`).
- `SurfaceList`, the store: `displays.DisplayList`'s shape on `sharedfile`: the worker,
  whole writes, `<home>/surfaces.last.json` while the library is away, `said` for the panel.
  No disk on the frame thread.

## The stage (in `Presenter`)

- `Handoff` gains `surface: Surface | None`. `app` sets it per window from the store, by
  the window's display label (`Slot.display`, `Also.display`), at present time, so
  promotions and hot-plug (`hotplug.Held`) carry nothing new.
- **None or identity: nothing changes.** `present` runs exactly as today, straight into the
  window. Every existing presenter test and golden frame stands untouched (the renderer is
  not changed at all).
- **Otherwise:** steps 1–5 go into a presenter-owned RGBA8 texture at the window's size (a
  framebuffer of the window's own context, made again on a resize). Then `SURFACE_FS`
  clears the window to the ground and draws each slice. Per fragment it takes the inverse
  homography of window px to `src` (exact perspective, no seams from splitting a quad into
  two triangles), and samples inside the slice. Each slice then multiplies by the display's
  mask texture.
- **Filtering:** when a slice shrinks the picture (its smallest scale under ~0.7), the
  texture's mipmaps are built that frame and it is sampled with anisotropy (moderngl
  `anisotropy = 16`). Otherwise linear, as now.
- **The mask texture is baked on a change, not every frame.** A one-channel texture at the
  window size, made from the display's masks (union, then each mask's invert) by a polygon
  pass with a larger point limit than the hand mask's (`MAX_SURFACE_POINTS`, 64), cached by
  the surface's generation and the window size.
- **Outside every slice:** the ground (black, or see-through on an overlay window).
- **Test pattern:** while the editor is open on a display, that window may show a
  procedural grid, crosshair and corner numbers (`TESTCARD_FS` in the presenter, no show
  needed) in place of the picture. It shows through the same slices and masks, so you
  align with it.
- **Handles:** while editing, the presenter draws the selected slice's corners and the mask
  points on the projector (small rings, the selected one filled) after the surface.
- `outputs.py` imports `surfaces` (a leaf). ARCHITECTURE's "`outputs.py` imports `moderngl`
  and `glsl` only" and `tests/test_outputs.py::test_outputs_imports_nothing_from_app_ui_or_params`
  move together to "and `surfaces`".

## The editor (`ui_surface.py`)

- The display's row in `ui_displays` gains **surface…** (with "pinned · 2 masks" beside it
  when set) and an **on** tick, which bypasses without forgetting.
- **surface…** opens a pane for that display, with a canvas in the window's aspect showing
  the window's picture (the GRAPH canvas's way of drawing a texture). On it:
  - **Pin**: four corner handles. Drag them; **arrow keys nudge the selected corner 1 px of
    the projector, ⇧ 10 px**. Nudging is how a corner meets a real edge. **Reset pin.**
  - **Masks**: add (click points, close on the first point or with Enter), select, move a
    point, insert a point on an edge (⌥-click), delete a point (⌫), delete a mask; feather
    (px) and invert per mask.
  - **Test pattern** tick (the projector shows the grid) and **handles on the projector**
    tick (default on while the pane is open).
  - The canvas mirrors itself when the display is flipped, so a drag goes the way the
    picture moves on the wall.
- Each edit writes the store (`set`), which the next frame presents. One undo stack is the
  meta controller's: a surface edit is a meta step, so ⌘Z inside the pane goes back a drag.
- `app.Mouse` and `flipped`: on output 1 the cursor is mapped through the inverse of the
  first display's surface before the flips, where it is inside a slice. Outside one it is
  ignored, as outside the window.

## Build order

1. `surfaces.py`: the model, read / text / merged, `homography` and its inverse, with
   pure tests (the corners map to the corners exactly; identity at the whole-window pin;
   refusals in words; the merge order on both sides).
2. `SurfaceList` on `sharedfile`, with tests: the library away, a bad file never written
   over, the later `at` wins, `--laptop` reads nothing.
3. The presenter stage: `Handoff.surface`, the texture, `SURFACE_FS`, the mask bake,
   mipmaps. GL tests on the test context: identity is byte-identical to no surface; a pin
   onto a known quad puts known pixels where expected; outside is the ground (opaque and
   see-through); a mask's inside and outside, and its feather ramp; a reload rebuilds the
   programs in their own context (`on_reload`); a resize remakes the texture and the mask.
4. `app` wiring: the store opened beside `DisplayList`, each window's handoff given its
   surface; publishing unchanged (a test that a pinned display's output publishes the
   unpinned picture); the mouse through the surface.
5. The editor, then GRAPH's words on an output node.
6. Docs: ARCHITECTURE (the surface stage under "Drawing", the file under the meta
   controller's files, the import rule), DECISIONS rows for 1–5 above, hand checks.

## Size

**M**: about 2,000 lines with tests. Roughly a quarter is the model and store (most of it
following `displays.py`), a quarter the presenter stage and its shaders, a third the editor,
and the rest tests and docs. The GPU work is small. The editor and the shared-file store are
where the time goes.

## Hand checks (only a person at a projector)

- A pin made on a projector aimed at a board at an angle lands the test grid square on the
  board; nudging moves one projector pixel.
- A feathered mask around an object leaves no light on the wall behind it, and the edge is
  soft.
- The hands and the crossfade stay inside the mask (they are in the picture before the
  surface).
- Quitting and relaunching, and switching Macs, keep the calibration; `--laptop` shows no
  surface.
- Syphon/NDI receivers see the unwarped picture.

## Not in this plan

Several slices in the editor (97), curved warps (98), edge blending between overlapping
projectors, colour or brightness correction per projector, and 3D projector calibration
onto a model.
