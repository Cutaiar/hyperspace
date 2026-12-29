# Plan 108 — Face turns: the Mac spike

**Status:** built on `claude/pensive-goodall-kg44au`, not yet run on the
Mac. The owner means to ship all three face turns behind the one selector
(`shape.<n>.face_turn`: fixed, upright, hand-off) if the Mac says the cost
is manageable. This plan is the run that decides it.

## Why

A picture on a 4D shape's faces snaps when the faces trade places as the
shape turns: the face that comes to the front shows the picture at its own
angle, not at the angle of the face it replaces. Three answers are built:

- **fixed** — each face's picture is fixed to the face (what there was);
- **upright** — every face's picture reads upright on screen, every pose:
  nothing snaps, but a picture turns on its face as the shape spins;
- **hand-off** — a face that is seen keeps its picture fixed; a face that
  is not turns, unseen, to match what the seen faces show, so it arrives
  lined up. See-through faces are "seen" by their depth cue; opaque faces
  by the pixels they cover in a small face-id pass, mixed by the faces'
  opacity.

What each costs, measured in a cloud session (Mesa's software rasteriser,
so the CPU figures are indicative and the GPU ones are not):

| shape (face triangles) | upright, CPU / pose | hand-off, CPU / pose | id pass |
|---|---|---|---|
| Tesseract (48) | +0.2 ms | +0.2 ms | not measurable here |
| 120-cell (2,160) | +0.7 ms | +0.7–1.4 ms | not measurable here |
| Rectified 600-cell (3,600) | +1.4 ms | +1.4 ms | not measurable here |

The CPU cost is paid once a pose, so once per camera. The id pass is one
more draw of the faces into a 96² target and a 36 KB read a frame, only
while opaque faces hand off. Its read is taken two frames after the draw
(a ring of three buffers), so it should never wait on the GPU — the one
claim here that only the Mac can check.

How well they line up, on a spinning tesseract (8 s, a picture of an
arrow; "jump" is how far the picture's angle moves where a face takes
over):

| | fixed | upright | hand-off |
|---|---|---|---|
| see-through, a new front face | 68° median, 140° worst | 0° | 11° median, 97° worst |
| opaque, a face coming on screen | 28° median, 170° worst | 0° | 8° median, 46° worst |
| opaque, a seen face's picture sliding | 0°/s | turns with the view | 0°/s median, 12°/s at the 90th percentile |

## What to run

On the Mac, from `hyperspace-python/`, the app closed:

1. `uv run python tools/face_turn_bench.py --json bench-lag2.json`
   — the default shapes at 1920×1080, every mode, the id read two frames
   late (the build's default).
2. `uv run python tools/face_turn_bench.py --lag 1 --json bench-lag1.json`
   — the same with the read one frame late.
3. The same two with `--samples 4` if the show runs multisampled.

Then in the app, the 120-cell and the Rectified 600-cell, faces on, a
picture wired into the faces, spinning in XW and YW:

4. Note SYSTEM's frame time on fixed, then on each of upright and
   hand-off, see-through and at `faces_opacity` 1.
5. Look at the hand-off at `face_settle` 0.15 (the default), 0.05 and
   0.5, see-through and opaque.

## What decides it

| | the question | passes if |
|---|---|---|
| G1 | the CPU cost | `pose` on upright and hand-off is within 1 ms of fixed on the Rectified 600-cell |
| G2 | the id pass on the GPU | `gpu` on hand-off, opaque less `gpu` on fixed, opaque is under 0.3 ms on every shape |
| G3 | the id read never waits | in the pipelined columns, hand-off, opaque's `p95` and `pose max` are within 1 ms of fixed, opaque's |
| G4 | the frame in the app | SYSTEM's frame time on hand-off, opaque is within 1 ms of fixed on the Rectified 600-cell |
| G5 | the look | the owner, at step 5: the hand-off reads as lined up and nothing seen swims |

- G1 fails: move `face_turns` and `turn_uv` into the face vertex shader
  (each vertex turns its own uv by an angle handed per face), or cache a
  face's turn while its pose barely moves.
- G2 fails: draw the id pass every second frame, or at 64².
- G3 passes at `--lag 1` too: keep 2 anyway unless the look at step 5 says
  the opaque hand-off lags. G3 fails at 2: try 3 (`--lag 3`).
- G5: the tuning is `face_settle` (a param), `HANDOFF_COVER_SEEN` (0.05:
  how much an opaque face must cover to be held) and `HANDOFF_FOCUS` (8:
  how sharply the target follows the front faces) in `render.py`.

## What integration still needs

Whatever the spike says, before the selector ships:

- the limits in `docs/DEBT.md` (`upright-faces-mesh-only`,
  `face-handoff-one-camera`): fractals are not turned; copies take the
  shape centre's turn; the hand-off is held per shape, not per camera; two
  opaque hand-off shapes share one id target; a held front face that turns
  over in 4D reads mirrored. The owner decides which of these block;
- the hand checks for the selector (the panel row, the settle row shown
  only on hand-off, a saved patch keeping `face_turn` and `face_settle`);
- a golden frame per mode once the Mac's goldens can record them.
