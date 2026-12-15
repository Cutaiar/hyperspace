# Mosh: datamosh on pictures

A codec moshes because it stores most frames as motion plus a small
correction, and a frame whose key frame is gone applies its motion to the
wrong picture. Hyperspace does the same with pictures, no codec involved:

- **Flow** measures the motion in a picture, frame to frame, as a field.
- **Mosh** keeps its own last frame (through a Delay into its stack port),
  drags it along that motion, and lets the source back in only where and as
  much as you say.

So it is a persistent picture moved by one picture's motion and refreshed by
a gate. The architecture is in `ARCHITECTURE.md` ("Flow and Mosh"); the
patches that show it are in `spawnable/mosh/` (its README has the table).

## Flow

In: a picture. Out: a field.

| Knob | What it does |
| --- | --- |
| Out | **motion**: a vector, how far each pixel's content moved in a frame, in frame heights (x with the aspect). **speed**: its length, a scalar. |
| Gain | Multiplies what it makes; below 0 the motion runs backwards. |
| Size | Pixels across the copy it estimates on (32 … 640, 192). Cost. |
| Levels | Halvings it starts from (1 … 6, 4). More catches faster motion. Cost. |
| Window | Matching radius per level, px (1 … 5, 2). Cost. |
| Steps | Refinements per level (1 … 8, 3). Cost. |
| Detail | The texture a pixel needs for its own estimate; below it, it keeps the coarser level's. |
| Spread | Smooths the motion over that many px, confident pixels weighted most, so flat areas move with their surroundings. Cost. |
| Hold | Keeps last frame's motion: 0 follows the picture, 1 freezes it (the bloom). |

It is pyramidal Lucas–Kanade on the GPU. A picture moved by a known number of
pixels comes back to within 3 %, and four levels catch 12 px a frame at
Size 192 (`tests/render/test_flow_and_mosh.py`). Its first frame, or its
first after a frame it did not run in, makes no motion.

## Mosh

In: the source (input), last frame's own output (stack, from a Delay), the
motion (field). Out: a picture.

| Knob | What it does |
| --- | --- |
| Refresh | How much of the source comes back each frame: 0 never, 1 always. Takes a field, so a mask or a brightness says where. |
| Heal | **cells**: that share of squares (Block across, at least 8 px) replaced outright at random each frame, as a codec's refresh blocks are. **fade**: every pixel blends that much in, which softens toward grey. |
| Motion | Multiplies the drag: 1 follows, more overshoots, below 0 runs against it. |
| Turn | Turns the drag (radians): a quarter turn shears across the motion. |
| Gate | Where it moshes: **everywhere**, only **moving** (over Threshold), or only **still**. |
| Threshold, Soft | The Gate's speed (frame heights a frame) and how gradually it opens. |
| Block | Moves the picture in squares by whole pixels and gates per square: the codec look. 1 is smooth (Catmull-Rom). |
| Split | Parts the colours along the drag. |

## What is built

- **The loop:** a canvas dragged by the motion and refreshed by a gate.
  Mosh reads its canvas through a delay's stack, so it always starts clean.
- **Motion that matches a codec's pull:** each pixel reads where its content
  came from, so no holes open.
- **Gates:** by motion (moving / still, threshold, softness), by any field
  on Refresh (a picture's brightness through To field; a Matte, a segment's
  mask, a hand or body mask through To field), and by time (a route onto
  Refresh: the sub band in `mosh-kick`, any LFO or envelope).
- **Key frames on demand:** Refresh routed from a kick, an envelope, a pad.
- **Bloom:** Flow Hold, up to a frozen motion that streams on.
- **Motion transfer:** one picture's Flow into another's Mosh (`mosh-transfer`).
- **Motion arithmetic:** Gain and Motion (scale or reverse it), Turn (rotate it).
- **The codec look:** Block (per-square motion, whole pixels, per-square gate)
  and Heal cells (intra-refresh squares), with Split for colour fringes.
- **Flow as a field anywhere:** into Displace (`flow-stretch`), or into any
  knob (every float knob takes a field).

## What is not built

- **Scene-cut detection.** A cut is a big jump in the picture; nothing
  measures one, so a mosh cannot drop to Refresh 0 on a cut by itself. It
  needs a frame-difference reduction read back to the host, and a way for
  an effect to drive a param, which the render stack never does (it reads
  params, never writes one). Today: route Refresh from a pad or a beat.
- **Flow confidence as its own output.** Flow knows how textured each pixel
  is (the eigenvalue) but has one output; a forward-backward check for
  occlusions is not made at all. Both would make a "mosh where the motion is
  unsure" gate.
- **Block matching.** The codec's own motion search (the best block within a
  range) is not built; Lucas–Kanade with Block's rounding stands in for it.
- **Residual corrections.** A codec adds a coarse correction to the moved
  picture; Mosh replaces or blends instead (Heal).
- **Curl or noise on the motion.** Only scale and turn; a field op on Flow's
  output before Mosh (Combine with Noise) is the way today.
- **Another flow estimator.** Apple Vision's optical flow, DIS, RAFT: none.
- **One estimate shared.** Two Flows on the same picture estimate twice.
- **Per-second units.** Motion, Threshold and Refresh are per frame, so the
  look changes with the frame rate (`DEBT.md`: `mosh-per-frame-units`).
