# Plan 110 — Several people from Apple Vision on a Kinect's picture

**Status:** built behind tests on `claude/vision-people` (draft PR #809 into
`main`); the owner's rulings of 2026-12-17 applied the same day (§5, "How
the rulings were applied"). D3 and D4 are answered (§5) and lead to a design
step of their own (§8), not built here. Hand checks: §6.

Out of scope: tuning the single-person body fit (`skeleton.py`,
`bodytrack.py`) for the Kinect v2. The owner takes that on later (DEBT
`kinect2-body-fit-tuned-on-the-360`).

## 1. Why

The Kinect v2 tracks nobody by itself (the six skeletons were the Windows
SDK's; libfreenect2 has none), and the app's body fit tracks one person and,
on the v2, finds the door jamb instead (plan 109, row 14). Plan 109's
ruling 6 sent a study of Apple Vision's 2D body pose on the v2's infrared
picture; its numbers were good enough to build on:

| | measured on the owner's Mac (M3 Max, macOS 26.6, pyobjc 12.2.2) |
|---|---|
| joints on one person, IR 512 × 424 | 18 of 19, mean confidence 0.64 (0.72 on registered colour) |
| people in side-by-side composites | 2, 3, 4, 6 found; two of six on IR weaker (12 and 9 joints, 0.43 and 0.33) |
| latency, with the app running | 6.4 ms median (6.7 p95) for one, 7.6 ms (≤ 8) for six; the same at 1920 × 1080 |
| CPU at 30 Hz | 5–8 % of one core; Neural Engine and GPU alike, the CPU alone 48 ms |
| `VNSequenceRequestHandler` reused | 6.2 ms against 7.2 for a new `VNImageRequestHandler` a frame |
| IR into a pooled one-byte `CVPixelBuffer` | 0.02 ms (the `NSData` → `CGImage` route 1.0 ms) |
| lift (window median + pinhole), numpy | 0.12 ms for one, 0.21 for six |
| identity (greedy nearest centroid) | 0.009 ms for six |
| not useful | the 3D request (one person, ~135 ms); person instance masks (≤ 4, 9 ms) |

Two traps were measured and the build avoids both: a request kind once put
on the CPU stays there for the process's life (so the Neural Engine is
chosen by name), and a Vision thread with no autorelease pool kept 8 KB a
job (so each run has its own pool).

## 2. What is built

| Part | Where | Tested by |
|---|---|---|
| The pure part: the lift, the joint filter, identity, the published `Person` | `hyperspace/people.py` | `tests/devices/test_people.py` |
| The tracker (thread, latest wins, asked-for only) and the Vision backend behind a seam | `hyperspace/peopletrack.py` | `tests/devices/test_people_tracker.py` (a fake model; two live tests run Vision itself on a Mac) |
| The Kinects offer their picture and depth; the v2 reads its IR while asked | `hyperspace/kinect.py`, `hyperspace/kinect2.py` | `test_people_tracker.py`, `tests/devices/test_kinect2.py` |
| The registry's `people(role)`, and `body(role)` answering with the first person when a device's `body_from` is "people" | `hyperspace/devices.py` | `tests/devices/test_kinect2.py` |
| The pane's *people* section, both Kinects | `hyperspace/ui_kinect.py`, `ui_kinect2.py` | `tests/panel/test_kinect_pane.py` |

**The lift** (`people.lift`). Vision's points are normalised, x right, y up
from the bottom; a joint's pixel is (x·W − ½, (1 − y)·H − ½). Its depth is
the median of the readings in a 7 × 7 square round it, zeros (no reading)
skipped. A joint is dropped when its confidence is under 0.3, its square
has no reading, its depth is outside the entry's `near`…`far`, or it is more
than 1 m off the median depth of the torso's joints (a square that caught
the wall behind a wrist). A person with fewer than 6 joints left is not a
person (in the study that removed the one false hit). The joint is placed
by `kinect.deproject`'s own model, so a person and the cloud agree point for
point: x = (u − W/2)·z/f, negated when mirrored, y = (H/2 − v)·z/f, the
cloud's z = `centre` − z. The depth handed over is the cropped one, so a
crop quad hides people as it hides points.

**Identity** (`people.Tracks`). Vision gives no ids and changes its order.
Each person is matched to the nearest track by the 3D centroid of the
torso's joints, nearest pair first, never across 0.6 m; one left over is a
new track (numbers count up from 1); a track not seen coasts 0.5 s, its
confidence fading, then goes. At most `max_people` (6) are kept, the surest
first.

**The joint filter.** Besides the drops above, each track's joints go
through a one-euro filter (1.5 Hz at rest, opening by 0.6 Hz per m/s): a
still person is steady, a moving one is not late. A joint Vision missed
this frame holds where it was, its confidence 0.

**What is published** is a `people.Person` per track in the body fit's
fifteen joints (`bodyspec.JOINTS`: pelvis from Vision's root, neck from its
neck, head from its nose or else an ear or an eye), the person's own left
and right, in the cloud's frame; with `id`, `state` ("tracking" or
"coasting"), `confidence`, `joint_confidence`, `seen`, and the picture's
pixels of Vision's nineteen. It is read as a fitted `skeleton.Body` is
(`joint(name)`, `confidence`, `joints`, `joint_confidence`, `state`), so a
body mask's polygon is made from a person unchanged (tested).

**Left and right.** Vision names joints by the person's own side, on a
camera's view. The picture handed to it is the camera's view (the v2's
resample turns libfreenect2's mirror image round; the 360's pictures are
the camera's own). Checked once on the spike's IR picture: the owner's
raised right arm came back as `r_wrist`. Hand check 2 checks it live.

## 3. How people reach the rest of the app

Today the single body reaches the app in one way: `DeviceRegistry.body(role)`,
read through the renderer's `cloud_source`, by the body mask node
(`graph.BodyMaskNode`) and by the Kinect pane. It is not a route source and
nothing draws it in the scene.

Built now, the smallest step that keeps the walls and changes nothing by
default:

- **Beside the fit.** Each Kinect has a `people_tracker` beside its
  `tracker`; `KinectDevice.people` and `DeviceRegistry.people(role)` (which
  asks, as `body` does) give everyone kept, by id.
- **The body may be the first person.** `KinectDevice.body_from` ("fit",
  the default, or "people"), this run's, chosen on the pane. With
  "people", `DeviceRegistry.body(role)` answers with `people.first` (the
  lowest number in view) and never asks the fit; the body mask works
  unchanged. With "fit" nothing differs from before, and the people tracker
  is never asked by a body mask (tested).
- **The pane** shows the people: on/off, the body's choice, how many seen
  and kept, what Vision runs on and costs, each person, everyone from the
  front (the left hand ringed), the most kept, forget.

Not built, and proposed in order (§5, D4):

1. **A body mask names a person**: `bodymask.<n>.person` (the fit, first,
   second …, by number order). A param on an existing node: a schema bump
   and a migration that writes "the device's body" for every saved mask.
2. **A people mask**: one mask of everyone's polygons, for cutting a crowd
   out of a picture.
3. **Route sources**: lanes like `people:<role>/count`, `/nearest.x`,
   `/1/l_wrist.y`. Lanes are the Router's and need numbers a person keeps;
   a number that swaps when two people cross (DEBT
   `people-identity-by-nearest-centroid`) is a lane that jumps. Better
   built from what the owner wants to drive than from every joint.
4. **Skeletons drawn in the scene**: a geometry node of everyone's tubes,
   one copy per person, as the hands are drawn.

The cloud node needs nothing: the people are the cloud device's, and the
graph reaches them as it reaches the body, through `cloud_source` and the
node's `role`. The panel stays inside its walls: the pane reads the device
object it is handed (DEBT `kinect-pane-device-object`, widened to the people
tracker's `want`, `reset`, `settings.max_people` and the device's
`body_from`) and imports nothing new of the engine (`tests/panel/test_import_walls.py`,
`tools/panel_reach.py check`).

## 4. Which picture, and the thread

| Sensor | Picture Vision is given | Why it is aligned with the depth |
|---|---|---|
| Kinect v2 | its infrared, read with every depth picture while the people are asked for (`Sensor.ir_wanted`), whatever video is shown | libfreenect2's IR and depth are one camera's, undistorted by the same call (`hs_f2_wait`), resampled by the same `resample` |
| Xbox 360 Kinect | the video shown: colour, or infrared (the first 480 of its 488 rows); none with video off, and the pane says why | with colour on the depth is registered to the colour camera; with IR the depth is the IR camera's own (a few pixels off, unmeasured: DEBT `people-360-infrared-rows`) |

Reading the v2's IR when it is not shown costs a resample and a grey
conversion, about 1 ms on the device's thread, only while asked.

**The thread.** Vision runs on the people tracker's own thread
(`people-<kind>-<role>`), never on the frame thread or the device's. Not in
a process, as the body fit is: Vision's call is native and pyobjc lets go
of the interpreter lock while it runs, and the rest is about 0.2 ms of
numpy, so the frame thread is not held. Offers are latest-wins (a replaced
one counted), nothing runs unasked, everything is forgotten after 5 s
unasked. The backend is opened on that thread on the first picture
(`VisionPose.open` imports pyobjc there; nothing imports it at load) and
closed on it.

## 5. Decisions for the owner

The owner's answers of 2026-12-17 are in "The owner's rulings" below; D3 and
D4 wait for answers. The options as first put:

- **D1. Do Vision's people replace the body fit, or sit beside it?**
  Recommended: **beside**, with the fit the default body (built). Once
  checks 1–6 pass on the v2, make "people" the v2's default body, and
  decide then whether the fit stays for the 360 (which has an accelerometer
  and worked) or goes everywhere.
- **D2. How many people?** Recommended: **up to six kept**, the surest
  first (built: `Settings.max_people`, 1–12 on the pane, this run's).
  Vision has no documented limit; six was measured at 7.6 ms.
- **D3. Where does "the body is the first person" live?** Built as this
  run's choice on the pane, not saved. Recommended next: an entry key on
  the Kinect (`body = "people"`), since it is where and how the sensor
  stands, as `near` and `mirror` are; no schema bump. Alternative: per body
  mask (D4.1).
- **D4. How do people reach GRAPH and routing?** Recommended order: (1) a
  body mask that names a person, (2) a mask of everyone, (3) route sources
  for what the owner names (count, nearest person's hands, …), (4)
  skeletons drawn in the scene. Which, and in what order, is the owner's.
- **D5. Should asking for people turn on the 360's video?** Recommended:
  **no** (built): nothing on a Kinect moves by itself; the pane says to
  show colour or infrared.
- **D6. The 360's picture: colour or infrared?** Built: whichever is shown.
  Recommended: check both (hand check 11) and say which the pane suggests.
- **D7. Thresholds** (confidence 0.3, six joints, 7 × 7 window, 1 m depth
  gate, 0.6 m identity gate, 0.5 s coast, the filter's 1.5 Hz and 0.6):
  from the study and synthetic tests. Recommended: keep them until a
  recorder of IR + depth takes exists to tune them on (a follow-up: the
  cloud recorder already keeps depth; it would keep the IR too).
- **D8. Other platforms.** Recommended: **Vision only**; the app runs on
  Macs. The seam takes another model (`open`, `run`, `close`) if one is
  ever wanted; off a Mac the pane says Vision is needed.

### The owner's rulings (2026-12-17)

- **D1: beside the body fit.** The fit stays the default body.
- **The panes:** the body fit's section and the people's section each fold
  into a collapsible section, closed by default (they are seldom used), and
  both sit at the very end of the pane's scroll, so opening or resizing them
  moves nothing above.
- **D2: up to six people.**
- **D3: per body mask, the first person by default, saved** (the owner,
  2026-12-17, answered later the same day; after seeing the mask follow them: "make that the default and then have that save"). Built:
  `bodymask.<n>.body` (the first person found, or the fitted skeleton), a
  value saved with the patch; the Kinect's `body_from` and the pane's
  choice are gone. A device that finds no people (the 360) answers either
  with its fit, so saved 360 patches are unchanged; a patch with no value
  for it reads as the default, so no migration.
- **D4: a people node, designed first.** The owner, 2026-12-17: "We need to
  be able to pull out the crowd mask as a whole … the individual masks for
  each subject, and … the individual skeletons to be able to control stuff
  with them." Leaning to an Apple Vision node that consumes the Kinect's
  infrared, as the segment node does a picture, with outputs for subjects
  1–6, for all of them together, and for each skeleton; skeletons routed
  onto parameters and used as rigging for geometry; and not all piled onto
  one node that becomes impossible to work with. To be thought through
  before building: §8.
- **D5, D6: the Kinects are standalone devices.** The 360 and the v2 will not
  run together for now. Behaviour truly common to both may be shared; where
  a sensor is better served by integration code of its own, it gets its own.
  People on the 360 are not a goal of this plan.
- **D7: thresholds are tuned by hand,** for now.
- **D8: Vision only.** SYSTEM gets a card for Apple Vision's hardware: what
  it runs on (the Neural Engine, the GPU or the CPU), its cost, and, where
  the Mac can tell without root, how busy that hardware is, so hardware
  other than the GPU can be watched from SYSTEM. Not urgent.

### How the rulings were applied (2026-12-17)

- **The panes.** `ui_kinect._fold` draws a section as an imgui collapsing
  header, closed until opened, known by `kinect.<key>.fold` while its title
  changes (it says "· fitting" or "· 2 kept" while on). The body fit's fold
  is the last thing on the 360's pane, after the telemetry; on the v2's, the
  body fit's fold and then the people's. *Fit a body* and *find people*
  keep asking while their fold is closed. Tests: the folds below every
  other control, closed, and opening one moves no control above it
  (`test_kinect_pane.py`, `test_kinect2_pane.py`; the test driver now
  records collapsing headers and `###` ids).
- **Six people:** `Settings.max_people` stays 6; nothing changed.
- **Standalone sensors.** People are the v2's alone. The 360's people path
  is taken out: it was not free to keep (its own picture rule, the "show
  video" message, an unmeasured infrared offset in DEBT, hand check 11). The
  frame loop and the trackers' making and closing stay shared, through
  three hooks on `KinectDevice` (`_new_trackers`, `_close_trackers`,
  `_find_people`, the last doing nothing on the 360); `Kinect2Device`
  owns `people_tracker`, `people`, `people_picture`, `body_from` and
  `BODY_FROM`, and the pane's people section moved to `ui_kinect2`. DEBT
  `people-360-infrared-rows` is gone with it; check 11 is retired.
- **Thresholds:** by hand; no tooling added.
- **Vision only, and SYSTEM's card.** The tracker puts Vision on the Neural
  Engine, else the GPU, else the CPU, by name, and says which. SYSTEM shows
  three cards while a Kinect v2 is listed (`ui_system.vision_card`): Vision's
  cost per picture, what it runs on and its rate; the Neural Engine's
  power; the GPU's busy share and power. These come from IOReport, which
  an unprivileged process can read (`hwload`, as macmon does); measured on
  the owner's M3 Max: the GPU 8–10 % busy at 0.2 W idle, the Neural Engine
  0 W idle and 3.0–3.2 W with Vision running flat out (617 runs in 4 s).
  **Why the Neural Engine shows power, not a busy share:** IOReport has a
  performance-state (residency) channel for the GPU (`GPUPH`) but only an
  energy channel for the Neural Engine (`ANE0`), so no busy share exists to
  read without root; `powermetrics` would need sudo and is not used. A
  sample costs about 3 ms, so it runs on its own thread once a second while
  SYSTEM is drawn (DEBT `hwload-private-ioreport`: the library is private).

## 6. Hand checks (at the Mac, with a sensor)

Run the app with the sensor streaming, select its device node on GRAPH,
open its pane, tick *find people*. "The front view" is the people section's
drawing. Each passes or fails as written.

| # | Check | Pass | Fail |
|---|---|---|---|
| 1 | v2, one person standing 2–3 m away, facing the sensor | "1 kept", the person tracking with ≥ 14 joints and their place within 0.2 m of a tape measure across and away | none kept, or the place off by more than 0.2 m |
| 2 | Left and right: the person raises their **left** hand | the ringed hand in the front view is the raised one, and on the side the cloud draws their left | the other hand is ringed, or it is on the wrong side |
| 3 | Two people side by side 1 m apart, then walking past each other | "2 kept" while both are in view; each keeps their number while they are more than 0.6 m apart; note whether the numbers swap as they pass | fewer than 2 kept while both are wholly in view, or numbers change while apart |
| 4 | Overlap: one person stands half behind another | both kept while at least half of the one behind shows; note what happens below half | the one in front is lost, or a third person appears |
| 5 | The edge: one person walks out of the picture sideways | kept while ≥ 6 joints are in view; gone within 1 s of leaving; no number left behind | a ghost stays, or the person is lost while most of them is in view |
| 6 | Far: one person walks straight back from 1.5 m to 4.5 m | kept to at least 4 m; note the farthest | lost before 4 m |
| 7 | The Neural Engine | the pane's found line says "Neural Engine"; the cost line ≤ 10 ms with 1–6 people. Then put a **segment** node on air too and check again | "default" or a cost over 15 ms |
| 8 | Memory | `uv run pytest --all -m live tests/devices/test_people_tracker.py` passes; and an hour with *find people* on and one person in view: the process's memory at the end within 50 MB of what it was after the first five minutes | the test fails, or memory climbs through the hour |
| 9 | Frame cost in the app | with *find people* on against off, a 30 s profile each: the frame time's median moves by less than 1 ms; the Kinect stays at 30 fps; the v2's thread busy rises by at most 5 points | any of these exceeded |
| 10 | The body mask on a person | choose "body: the first person found"; a body mask on the Kinect's cloud follows the person; with two in view it follows the lower number; choose the fitted skeleton again and the mask is the fit's as before | the mask does not follow, or the fit's behaviour changed |
| 11 | ~~The 360~~ | retired: the 360 finds no people (ruling D5/D6) | — |
| 12 | The crop | a crop quad placed over one person: that person drops out (or keeps fewer joints), the other stays | the hidden person is still kept whole |
| 13 | SYSTEM's Apple Vision cards | with a Kinect v2 listed, SYSTEM shows the three cards; with *find people* on and one person in view, Vision says "Neural Engine", a cost ≤ 10 ms and about 30 /s, and the Neural Engine's power is above 0 W; with it off, Vision says "not asked" and the power falls to about 0 W | no cards with a v2 listed, or the Neural Engine's power does not move |

### Results (2026-12-17, the owner alone at the Mac with the v2)

| # | Result |
|---|---|
| 1 | one person at 2–3 m: kept, tracking, 15 joints, a place shown; not yet held against a tape measure |
| 7 | the pane says "Neural Engine"; the segment-node part not yet run |
| 8 | the live tests pass (Vision on the Neural Engine; 1,000 runs grow the process < 3 MB); the hour in the app not yet run |
| 9 | frame cost "looks fine" to the owner; not measured against the pass line |
| 10 | the body mask follows the owner once the body is the first person found (after two fixes, below) |
| 2, 12, 13 | not run |

**What the first run of check 10 found.** The mask did not follow the
owner. Two captures of the v2's infrared and the people the tracker kept
(a probe outside the repository) showed: the person's joints sit 1–8 cm
from the cloud's points (no frame mismatch); the polygon needed all four
of its joints and the wrists were missing in every frame, so it passed
nothing; and Vision finds the office chair as a person at low confidence
now and then, which, as the lowest number in view, could hold the body.
Fixed: the polygon is made of the joints found, at least three; the first
person is the one in view found in the most frames. The owner then saw the mask follow them.

**Test patches** (in the library's `loadable/kinect/`, not in the repository):
`kinect2-people-test` and `kinect2-people-test-crop`: a cloud on `room2`,
its body mask (hands and shoulders) cutting the scene, added back over the
dimmed scene so the person inside the mask is bright from across the room;
looks 2 and 3 the whole cloud and the raw depth. The crop one adds a 2 × 3 m
quad 1.5 m out on the sensor's right. Each says what to do in its note; the
mask's body is the first person found (D3).

## 7. Left as debt

`people-depth-from-a-window`, `people-identity-by-nearest-centroid`,
`people-360-infrared-rows` (all in `docs/DEBT.md`), and the pane's reach into
the device object (`kinect-pane-device-object`, widened).

## 8. Next: a people node (D3, D4)

Not built. The owner's answers point at a design step of its own before
anything is built, so this section is a brief for it, not a plan.

**What it must give** (the owner): the crowd as one mask; each subject's
own mask, 1 to 6; each subject's skeleton, to route onto parameters and to
rig geometry with; and which person a body mask follows chosen per mask
(D3). **The lean:** an Apple Vision people node on GRAPH that takes the
Kinect's infrared as the segment node takes a picture, with an output per
subject, one for everyone, and the skeletons; without one node so loaded
with pins that it cannot be worked with.

**Questions the design must answer:**

1. One node with many pins, or a source node (the people) and small nodes
   that pick from it (a mask of person *n* or everyone, a skeleton of
   person *n*)? The second keeps each node small and lets a patch take
   only what it uses; it needs a wire kind for "people".
2. How a person keeps their number across frames, which every per-subject
   output depends on (DEBT `people-identity-by-nearest-centroid`): a
   number that swaps when two people cross swaps their masks and lanes.
3. A subject's mask from what: the polygon of their joints (as the body
   mask is now), Vision's person instance masks (at most four), or depth
   segmentation around their joints (DEBT `people-depth-from-a-window`)?
4. Skeletons as route sources: which numbers (a joint's position, a hand's
   height, the distance between two hands, the nearest person's), and what a
   lane reads while its person is gone.
5. Skeletons as rigging: a geometry node of tubes per person (as the hands
   are drawn), or a skeleton wire other geometry nodes deform by.
6. Where the people tracker lives once a node asks for it: still the
   device's (the node a view of it), or the node's own worker on the
   infrared picture (as the segment worker is).
7. A body mask naming a person by number (second, third …) beyond D3's
   first person or fit: a further choice on `bodymask.<n>.body`, or the
   body mask becomes one of the pick nodes of question 1.

## 9. Next: the infrared cut by the depth before Vision (the owner's)

Not built: a follow-on plan. Vision on a monocular infrared picture finds
people in a busy background (the office chair, above). The owner's idea:
cut the infrared to what the depth says is in front before Vision sees it.

- A pixel of the infrared is kept only where the depth under it, and every
  depth pixel in a small kernel round it, reads within the clip (nearer
  than a far plane, say 3 m, and past `near`); the rest is set to black. A
  bitwise AND of the infrared with an eroded in-range mask of the depth:
  a procedural foreground cut, no model, on the device's thread.
- The infrared and the depth are one camera's on the v2, pixel for pixel
  (§4), so the mask needs no registration.
- Questions: the kernel's size (a hand's edge must survive); whether black
  outside or the mean grey reads better to Vision; whether a person's own
  missing-depth pixels (hair, dark cloth) punch holes that cost joints; the
  clip as the entry's `far` or a value of its own; the cost (one numpy
  comparison and an erosion on 512 × 424, under 1 ms expected, to measure);
  and a hand check that the chair is gone while a person at 3 m is kept.
