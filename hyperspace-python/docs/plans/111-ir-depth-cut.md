# Plan 111 — The infrared cut by the depth before Vision sees it

**Status:** proposed 2026-12-17, the owner's idea (plan 110 §9). Not built.
The session prompt is `111-ir-depth-cut-session-prompt.md`.

## 1. Why

Plan 110 finds people on the Kinect v2 with Apple Vision's 2D body pose on
the sensor's infrared picture. Vision on one monocular picture finds people
in a busy background: on the owner's Mac it found the office chair as a
person, at 0.2–0.6 confidence, about 3.4 m out, again and again, in two
minute-long captures of an empty room (plan 110, "What the first run of
check 10 found"). Plan 110 made the chair unable to hold a body mask (the
first person is now the one found in the most frames), but it is still
found, still kept, still costs a track, and a future people node (plan 110
§8: a mask per subject 1–6) would hand it a subject number.

The owner, 2026-12-17: "We could do something with a fusion between the
depth map and the infrared … set a depth clip … everything has to be closer
than the far plane, which might be 3 m … Then you just clip the infrared
image input by the masked region that is from the depth map. It's just a
bitwise AND for any depth pixel that is basically surrounded by a kernel
where all pixels are within the clipping boundaries … a procedural way to do
foreground-background segmentation on the infrared before feeding into the
vision pipeline … low latency, low overhead."

## 2. The idea

Before Vision runs, keep an infrared pixel only where the depth under it,
and every depth pixel in a small square round it, reads within the clip
(`near` ≤ z ≤ the cut's far, and not 0, no reading); set every other pixel
to a fill. That is: an in-range mask of the depth, eroded by a k × k
kernel, ANDed with the infrared. No model, no state, one picture.

It needs no registration: on the v2 the infrared and the depth are one
camera's, undistorted by the same call and resampled by the same
`resample`, pixel for pixel (plan 110 §4). The depth handed to the tracker
is already cropped by the patch's crop quads (`crops.cut`), so a crop quad
cuts the infrared too, for free.

## 3. Where it goes (as the code stands on main, a407ae4df)

- `PeopleTracker.step_once` (`hyperspace/peopletrack.py`) holds each job's
  `picture` (the v2's 8-bit infrared, `kinect2.ir_grey`), its `depth` (H×W
  uint16 mm, aligned, cropped), `near` and `far`, and calls
  `model.run(picture)` then `people.lift(...)`. The cut belongs between
  them, on the tracker's own thread: not the device's (which must keep its
  30 fps) and not the frame thread.
- The cut itself is pure and belongs in `hyperspace/people.py` beside
  `lift` and `window_depths` (numpy only; the package has neither scipy nor
  OpenCV, and must not gain them for this): `cut_picture(picture, depth,
  near, far, kernel, fill) -> np.ndarray`. The erosion is a min-filter of a
  boolean mask: separable, two passes of k shifted ANDs (or
  `np.lib.stride_tricks.sliding_window_view(...).all(...)`), on 512 × 424.
- Its knobs are `people.Settings` fields beside `depth_gate` and `window`
  (the owner tunes thresholds by hand: plan 110 D7): on/off, the far, the
  kernel, the fill.
- `lift` keeps reading the uncut depth: the cut only changes what Vision
  sees.

## 4. Decisions for the owner (ask before building)

- **E1. The cut's far: where it lives.** (a) the Kinect entry's own `far`
  (one number already there, the cloud's own: what the cloud drops, Vision
  never sees); (b) a value of its own on the tracker's `Settings`, this
  run's, set on the pane (like *most kept*); (c) an entry key of its own
  (`people_far`), saved with the sensor's place. Recommended: **(a) with a
  pane override for this run**, since "a person is where the cloud is" is
  the simplest rule and the cloud's `far` is already tuned per room.
- **E2. On by default?** Recommended: **on**, once the hand checks pass.
- **E3. The fill.** Black (0) or the picture's mean grey. Vision may find
  edges at a hard black boundary. Recommended: **measure both** on recorded
  takes (§5) and keep the one with fewer false people and no lost joints.
- **E4. The kernel.** 3, 5 or 7 px. Bigger erodes the background's stray
  in-range pixels away but eats a hand's edge (a wrist is already the joint
  most often lost: plan 110). Recommended: **5, measured** (§5).
- **E5. Holes in a person.** Hair, dark or shiny cloth and the edge of a
  limb read no depth (0). With "no reading = outside", the cut punches
  holes in the person. Options: treat 0 as outside (strict), or fill small
  holes first (a closing: dilate then erode) so a person stays whole.
  Recommended: **measure strict first**; add the closing only if joints are
  lost.
- **E6. Seeing it.** A way to see what Vision is given: (a) a picture on
  MEDIA, `kinect2:<role>/people` (the cut infrared; costs a copy only while
  held, as `/ir` does); (b) a thumbnail in the people fold. Recommended:
  **(a)**: it is how the other pictures are seen, and a patch can wire it.

## 5. How it is measured

No tuning tooling (plan 110 D7), but a fair before/after needs takes:

1. A recorder, `tools/kinect2_people_take.py record --seconds 60 OUT.npz`:
   opens the v2 (Hyperspace closed), asks the people, and keeps each offered
   (infrared, depth, view, near, far) a few times a second (plan 110's
   probe did this; the recorder is that, kept). Plus `replay OUT.npz
   [--cut far,kernel,fill]`: runs the real `VisionPose` and `lift` /
   `Tracks` over the take with and without the cut and prints, per take:
   people found per frame, the false people (tracks whose pelvis never
   moves more than 5 cm and that are never `seen` past N frames), joints
   kept per real person, and the cut's cost per picture.
2. Takes, with the owner: the empty room (the chair: expect 0 people with
   the cut); one person at 2, 3 and 4 m, arms out and in; one person
   walking out past the cut's far.
3. The pass line (the hand check): with the cut on, the empty room keeps
   no one over a minute; one person at 2–3 m keeps ≥ 14 joints as without
   the cut (wrists included at least as often); the cut costs < 1 ms a
   picture on the tracker's thread; a person past the cut's far is gone.

## 6. Out of scope

The people node (plan 110 §8, D4), identity across crossings (DEBT
`people-identity-by-nearest-centroid`), the 360 (finds no people), and any
learned segmentation (the segment node exists for that).
