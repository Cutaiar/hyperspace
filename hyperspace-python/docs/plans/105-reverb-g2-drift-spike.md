# Plan 105 — Reverb G2 controllers: can the Kinect hold their drift?

**Status:** a procedure, not yet run. Nothing in the app. It follows plan
104 (the connect spike, `102-reverb-g2-spike.md` until it is renumbered),
whose findings it takes as given: the controllers connect through the
TP-Link UB500 and Bumble, send one IMU sample a report at ~200 Hz stamped
by a 100 ns sensor clock, arrive in ~25 ms batches with 1–5 % lost when
both are on, carry a factory calibration with 32 LEDs each, and show a
steady lit ring to the eye with no headset.

## Why

A motion sensor alone gives a turn that holds for a while and a position
that does not: the Joy-Con's double integral ran off the screen within
seconds, and `poi.py` lives with it only by zeroing the velocity whenever
the pad is still and holding the wrist inside the screen's box. To dance
with these controllers, something must say where they are, many times a
second. The candidates are the Kinect's pictures of the LED ring, and the
body fit's wrists (`skeleton.py`). This spike measures whether either one
keeps the drift bounded, and how, before any of it is built into the app.

## What the code gives the spike today

Checked against the code, not the earlier plans:

- **The Kinect is an Xbox 360 Kinect, through libfreenect** (`kinect.py`).
  The model 1414 is the measured one; another 360 model opens without its
  motor. There is no Kinect v2 or Azure path.
- **Streams.** Depth always runs, 640 × 480 at about 30 fps. One video
  stream runs beside it, chosen in the pane (`ui_kinect.py`, `Sensor.
  _do_video`): off, colour (640 × 480 RGB, and the depth then switches to
  the registered format, aligned to the colour pixels) or infrared
  (640 × 488, 8-bit grey, the depth camera's own view). **Colour and
  infrared exclude each other.** Both are published as pictures,
  `kinect:<role>/color` and `kinect:<role>/ir`. Only the medium resolution
  is ever asked for; libfreenect's 1280 × 1024 modes are not used.
- **Camera settings.** Exposure (100–33 333 µs), auto exposure, white
  balance and flicker work only with the colour stream (`Sensor.can`), so
  the infrared picture's exposure cannot be set. "Infrared brightness"
  (1–50, `freenect_set_ir_brightness`) is sent on request; the pane calls
  it the IR camera's brightness, and whether it dims the projector's dot
  pattern on a 1414 has never been measured.
- **Timing.** The device thread stamps frames with `time.monotonic()` on
  arrival. libfreenect hands every frame the camera's own timestamp;
  `Sensor._got_depth` and `_got_video` drop it. `tools/kinect_profile.py`
  keeps it for depth frames only (and stamps with `perf_counter`).
- **Recording.** `tools/kinect_record.py` keeps depth pictures, the cloud
  and the accelerometer, written with one overall rate, no per-frame time
  and no video. Nothing records the colour or infrared picture.
- **The controller tape.** `wmr_probe.py --record` writes one JSON line a
  report: `t` (seconds since the tape opened, `time.monotonic` on arrival),
  the side and the raw report; the sensor clock is inside the report (32
  bits of 100 ns: it wraps every 429.5 s). The tape does not write the
  absolute `time.monotonic()` it started at, so it cannot be lined up with
  another process's recording as it stands.
- **The body fit's wrists.** `skeleton.Skeleton` fits 15 joints a cloud
  frame in a worker (`bodytrack.py`); `Body.t` is the cloud's time. The
  settle takes about 20 ms a frame, 55 ms in hard poses (DEBT
  `skeleton-joint-confidence`, where the fit drops to about 18 a second and
  the rms is 4–5 cm). Its own docstring says crossed arms and fast swings
  lose the fit, and a turned back swaps left and right. The wrist is the
  forearm tube's end, not the controller: the ring sits a hand's length
  past it.
- **The LED model.** From the calibration (`*.right-config.json`): the 32
  LEDs lie on a ring 11.5 cm across (radius 4.5–5.9 cm about its centre,
  2 cm deep); the nearest two LEDs are 12 mm apart. Two accelerometers and
  two gyros are listed, each with a placement (`Rt`), a mixing matrix and
  bias as temperature polynomials, noise (gyro 6.8e-4, accel 7.6e-3) and
  bias uncertainty (gyro 1e-4 rad/s, accel 0.01 m/s²).

What that geometry means for a 640-wide Kinect colour camera (focal length
about 525 px): at 2.5 m the ring is about 24 px across and neighbouring
LEDs about 2.5 px apart; at 1.2 m, 50 px and 5 px. **At dancing distance
the ring is a blob or a broken ellipse, not 32 separate points.** A hand
moving at 3 m/s smears 10 cm (21 px at 2.5 m) in a 33 ms exposure and
6 mm (about 1 px) in 2 ms.

## What is publicly known about the LEDs

- With a headset, WMR controllers flash their LEDs in time with the
  headset's tracking-camera frames. Monado's WMR controller work tunes the
  flash's offset against the camera frame (Samsung Odyssey controllers
  "flash their LEDs too early", fixed by a 0.1–0.7 ms delay) and sweeps the
  LEDs' intensity while a controller is lost; the commands go through the
  headset. Its tracker sees controllers "at 30–60 Hz, tens of milliseconds
  late", applies each observation at its camera frame's time and replays
  the newer IMU samples.
- Whether the LEDs are visible or infrared is not documented by HP or
  Microsoft. Users report WMR controller tracking as visible light, unlike
  Oculus's infrared constellation, and the headset's tracking cameras as
  visible-light grey cameras that may see a little into the near infrared.
  None of this is a measurement.
- Over Bluetooth with no headset, plan 104 saw the ring lit and steady, by
  eye and through a phone's front camera. Nothing over Bluetooth commands
  it. Whether that steady glow is the tracking LEDs at full strength or a
  dimmer idle state is unknown.

So the spike settles it on this hardware: the Kinect's infrared camera
sits behind a narrow near-infrared filter (around the projector's
~830 nm). With the projector's pattern taken away and the room lit only by
LED lamps (which give almost no infrared), anything bright in the infrared
picture is a near-infrared source. A halogen or incandescent bulb, or a
lighter's flame, is the positive control: it must show. The controller
switched off is the negative control. The colour camera answers the
visible half the same way, at a fixed short exposure.

## The questions and what each answer decides

| # | Question | Finding | Then |
|---|---|---|---|
| Q1 | Does the ring show in the colour picture? | Ring at least 3× the brightest background at 2 ms exposure, 1–3 m | The colour route is open, with the exposure set by hand. |
| | | Shows only at long exposure (≥ 16 ms) | Colour works only for slow moves; blur rules it out for dancing unless Q2 says otherwise. |
| Q1 | Does it show in the infrared picture, projector on and off? | Bright with the projector's pattern gone, not with the controller off | The LEDs emit near infrared. Infrared becomes a candidate, but its exposure cannot be set (see above) and the projector's dots must be dimmed or covered, which costs the depth and the body fit while covered. |
| | | Dark, while the bulb shows | Infrared is out; colour only. |
| | | Visible only through the projector's dots | Infrared is out in practice. |
| Q2 | Can the ring be found and told apart while dancing? | Found in ≥ 85 % of frames where the hand is in view, ≤ 1 % false, left and right never swapped for longer than 0.5 s | Optical position correction is worth building. |
| | | 50–85 % | Workable only as a correction with the body fit filling the gaps. |
| | | < 50 % | Optical LED tracking is shelved; ground on the wrists. |
| Q2b | Can single LEDs be told apart (for a full pose by PnP)? | ≥ 6 LEDs matched to the model in ≥ 50 % of still frames at 2 m | A full pose (yaw too) from the LEDs is a later step. |
| | | Not at 640 wide, yes at 1280 × 1024 | Note the frame rate it costs (about 10–15 fps); PnP waits. |
| | | No | Position only from the ring; yaw from the gyro alone. |
| Q3 | How do the Kinect's frames line up with the controller's clock? | Offset known to ±2.5 ms (half a sample), frame latency jitter p95 ≤ 10 ms | Corrections are applied at their frame's time by replay. |
| | | Jitter > 15 ms or the offset wanders > 5 ms a minute | A clock model with drift (a line, refitted) is needed before fusion. |
| Q4 | How fast does each controller drift, uncorrected? | Orientation still: gyro bias after calibration; yaw °/min; position error at 0.5, 1, 2, 5 s while moving | Sets how often a correction must come and how long a gap the filter can coast through. |
| Q5 | Does a correction keep it bounded at the Kinect's rate? | Ring correction: rms ≤ 3 cm, p95 ≤ 6 cm over a 60 s dance; ≤ 5 cm after a 0.5 s gap | Build the ring route in the app. |
| | | Wrist correction: rms ≤ 8 cm, nothing over 20 cm | Build the wrist route as the fallback (or the whole route, if Q2 failed). |
| | | Neither | The controllers are orientation-only devices (as the totem uses a Joy-Con); position stays a stand-in. |

## New tools the spike needs (named, not written here)

1. **`tools/kinect_video_record.py`.** Opens one Kinect directly, as
   `kinect_record.py` does, and keeps every video frame and every depth
   frame for `--seconds`: `--video color|ir`, `--res medium|high` (high is
   1280 × 1024 video), `--exposure US` (colour, auto off), `--ir LEVEL`
   (the infrared brightness 1–50), `--depth-off` (infrared alone, if
   libfreenect will run it). Each frame's line in an index: the stream,
   its arrival `time.monotonic()`, libfreenect's camera timestamp and the
   settings in force. Frames go to a folder in compressed chunks, not into
   the repo. Its first line holds the absolute `time.monotonic()` it
   started at. A `--stills` mode takes a 10 s clip per prompt, as
   `wmr_probe.py --check` walks its steps.
2. **A tape header in `wmr_probe.py`.** The tape's first line writes the
   absolute `time.monotonic()` it opened at (and the host), so the two
   recorders, running as two processes on the same Mac, share one clock.
   One line; it changes nothing else.
3. **`tools/wmr_imu.py`.** Reads a tape and the calibration: unwraps the
   32-bit sensor clock; applies the calibration's mixing matrix, bias and
   temperature models; fits sensor clock to Mac time (the lower edge of
   arrival minus sensor time, since a batch only ever arrives late);
   integrates orientation (gyro, with and without gravity correction) and
   position (double integration, with and without a velocity reset when
   still); reports the Q4 numbers.
4. **`tools/ring_find.py`.** Reads a video recording and finds each ring:
   threshold and connected blobs, the blob's centroid and an ellipse fit
   (its centre, size and tilt), its depth from the registered depth
   picture (colour) or the depth picture itself (infrared), and the 3D
   point the cloud's own frame (`kinect.deproject`) puts it at. With
   `--leds`, matches single bright spots to the 32-LED model by PnP and
   says how many matched. Writes one line a frame a ring, and a contact
   sheet of every n-th frame with what it found drawn on it, as
   `body_replay.py --sheet` does.
5. **`tools/wmr_fuse.py`.** Replays a tape against `ring_find.py`'s output
   and, from the depth chunks, `body_replay.py`'s wrists: runs the filter
   below offline, with corrections from the ring, the wrists, both, or
   none, and an `--every N` to keep only every N-th correction (to test
   slower or held-out corrections). Reports the Q5 numbers and plots
   error over time.

Every recording stays off the repo (Drive or the Mac's disk): fixtures
are capped at 256 KB. Hand back the numbers each tool prints and a few
contact sheets.

## The procedure at the rig

Quit Hyperspace: the recorders open the Kinect and the dongle directly.
One Kinect is enough; a second one only for step 7. From
`hyperspace-python/`:

```bash
W="uv run --with bumble==0.0.236 python tools/wmr_probe.py --dongle usb:2357:0604"
K="uv run python tools/kinect_video_record.py"
```

### 0. Setup (15 min)

- **Kinect:** on a stand at chest height (1.2–1.4 m), level (the pane's
  tilt reads 0), facing a clear patch of floor 2–3 m deep. Mark a spot on
  the floor at 2.5 m with tape: the dancer's home.
- **Dongle:** on a USB 2 extension, a metre away from the Mac and from the
  Kinect's cable, in sight of the dancing spot, away from USB 3 ports.
- **Light:** LED room lights only, dim, every halogen and incandescent bulb
  off; no window in the Kinect's view. Note what is on. A halogen or
  incandescent lamp or a lighter kept at hand for the positive control.
- **Marks:** a table at hand height 2 m from the Kinect with four tape marks
  a 50 cm square apart, and one mark on its edge for taps. A hook or a
  broomstick across two chairs, 2 m from the Kinect, to hang a controller
  by its wrist strap.
- **USB check (5 min):** with both controllers streaming (`$W --want 2`),
  run `uv run python tools/kinect_profile.py --seconds 30 --video color`,
  then `--video ir`. Any "Lost packets" or a gap on the camera's own clock
  while the dongle streams is the first thing to fix (move the dongle to
  another USB controller or the Kinect to a powered hub).

### 1. Does the ring shine? (Q1, 25 min, still)

The right controller on a box at 1.0, 2.0 and 3.0 m from the Kinect, the
ring facing it; then at 2.0 m turned 45° and 90°. For each placement a
10 s clip (`$K --stills`) in each setting:

- colour, auto exposure; then exposure 33 000, 8 000, 2 000, 500 µs;
- infrared, brightness 50; brightness 1;
- infrared with the projector window covered (black electrical tape over
  the left-hand window on the Kinect's front, as seen facing it);
- with the projector covered: the controller switched off (negative), then
  the lamp or a lighter in view (positive).

At 2.0 m add one `--res high` clip in colour and one in infrared, for
Q2b. Note whether the projector's dot pattern is still visible at
brightness 1: that settles what the "infrared brightness" setting does.

### 2. The IMUs at rest (Q4, 15 min)

Both controllers on the table, still, after 5 minutes switched on (to
warm up): `$W --want 2 --record rest.jsonl` for 3 minutes. A controller
sleeps after lying still for a while: if one does, write down when, wake
it, and keep the windows before. Then the right controller laid on each
of its six faces for 10 s (a "six-face" check of the accelerometers'
scale and bias against the calibration), the same tape.

### 3. Time alignment (Q3, 15 min, colour and both recorders running)

Start `$W --want 1 --record sync.jsonl`, then `$K --video color
--exposure 2000 --seconds 120 --out sync`.

- Hang the right controller by its strap from the hook, ring towards the
  Kinect, and let it swing as a pendulum for 60 s. The swing's turn rate
  (gyro) and the ring's sideways position in the picture are the same
  motion; their cross-correlation gives the offset to well under a frame.
- Then ten sharp taps of the controller on the table's tap mark, a second
  apart: each is a spike in the accelerometer and the frame where the ring
  stops dead. These check the pendulum's answer, coarsely.

If step 1 put infrared in play, repeat with `--video ir`.

### 4. Return to the mark (Q4, Q5, 10 min)

Both recorders running, colour at 2 000 µs (`--seconds 300`). The right
controller held on mark A for 3 s, carried round the table in a loop for
10 s, back on A for 3 s; six times, each loop faster and wilder, the last
two a full-arm swing. Then the same once with a 5 s and once with a 20 s
loop. The mark is ground truth the Kinect does not provide: the error at
each return is the drift, without and with correction.

### 5. Dancing (Q2, Q4, Q5, 15 min)

The dancer on the home mark, both recorders running, colour at 2 000 µs
(and depth, for the wrists):

- (a) 60 s, one controller, slow moves, facing the Kinect;
- (b) 60 s, both, a real dance;
- (c) 60 s, both, with full turns, back to the camera, arms crossed and a
  hand behind the back: the gaps;
- (d) 30 s, both, stepping to 1.5 m and back out to 3.5 m.

End each take on the home mark, controllers held at the hips, still for
3 s. If step 1 put infrared in play, repeat (b) and (c) with the projector
covered (no wrists then).

### 6. Exposure for dancing (Q1, Q2, 5 min)

Take (b) twice more at 8 000 and 500 µs: the trade between blur and a
ring too dim to find.

### 7. Optional, with a second Kinect

The second Kinect at 90° to the first, colour only (two projectors' dots
cross each other in infrared). Its ring position is independent truth for
step 5's fused path.

## Measurements and pass marks

| Measure | From | Pass |
|---|---|---|
| Ring contrast (ring's mean over the brightest background p99.9), per stream, distance, exposure | step 1, `ring_find.py` | ≥ 3 at 2 ms and 3 m |
| Ring found, share of frames with the hand in view (the wrist inside the picture, or counted by eye on the contact sheet) | steps 5, 6 | ≥ 85 % (b), ≥ 60 % (c) |
| False rings (> 15 cm from the fused or the wrist's position) | step 5 | ≤ 1 % |
| Left/right swaps | step 5 | none longer than 0.5 s |
| LEDs matched by PnP | step 1 at 2 m, medium and high | ≥ 6 in ≥ 50 % of frames |
| Sensor clock to Mac time: residual of the fit, and its drift | steps 2–5, `wmr_imu.py` | ≤ 2 ms rms; slope stable to 50 ppm |
| Kinect frame latency (capture to arrival) and jitter | step 3 | jitter p95 ≤ 10 ms; latency below 100 ms |
| Offset, pendulum vs taps | step 3 | agree within 5 ms |
| Gyro bias after calibration; yaw drift still | step 2 | ≤ 0.5 °/min yaw |
| Six-face accelerometer error after calibration | step 2 | ≤ 0.02 g on each face |
| Uncorrected position error at 0.5 / 1 / 2 / 5 s of moving | step 4 | (measured: no pass mark; expect > 10 cm by 2 s) |
| Corrected error at each return to the mark | step 4 | ≤ 3 cm (ring), ≤ 8 cm (wrist) |
| Corrected path vs held-out ring fixes (`--every 2`, predicting the dropped frames) | step 5 | rms ≤ 3 cm, p95 ≤ 6 cm |
| Error 0.5 s into a gap, and time to settle after the ring comes back | step 5c | ≤ 5 cm; ≤ 0.3 s |
| Drift between corrections at 30 fps vs 15 fps (`--every 2` vs `--every 4`) | step 5 | 15 fps still passes: margin for dropped frames |

The latency budget: the IMU gives a sample every 5 ms but, with two
controllers, arrives up to 25 ms late in a batch; the Kinect gives a fix
every 33 ms, arriving some tens of ms late. The filter shows the IMU's
newest state at once and folds each fix in at its own capture time by
replay, so what is drawn is only as late as the IMU's batch (~25 ms), and
the Kinect's latency costs accuracy only over the replayed stretch.

## The filter to try first

**Orientation from the IMU alone; position from the IMU, corrected by the
ring's 3D position.** That is:

- **Orientation:** a complementary filter (Mahony's form) on the
  calibrated gyro at 200 Hz, its tilt pulled towards gravity only while
  |accel| is near 1 g (not while flung), as `poi.py` already does for the
  Joy-Con. Yaw is left to the gyro: with a calibrated bias near the
  calibration's 1e-4 rad/s it drifts a fraction of a degree a minute, which
  step 2 confirms or not.
- **Position:** a small linear Kalman filter per world axis (position,
  velocity, accelerometer bias), driven by the accelerometer turned into
  the world with gravity taken out, corrected by the ring's 3D point (or
  the wrist, with a larger noise). The fix is applied at its frame's
  capture time and the IMU samples since are replayed from a short
  history. The ring is not where the IMU is: the calibration's placements
  give the lever arm, turned by the orientation.

Why this first: the ring is a blob at dancing distance (2.5 px between
LEDs at 2.5 m), so a centroid with registered depth is the measurement
the Kinect can surely give, and position is what drifts. A full-pose
filter (an error-state EKF with the LEDs' PnP correcting yaw too) is the
next step only if Q2b says single LEDs can be matched; it adds the hard
part (matching 32 LEDs that look alike) for a yaw the gyro already holds
for minutes. Everything runs offline on the recordings in `wmr_fuse.py`;
nothing goes in the app until Q5 passes.

## Risks, cheapest retired first

| Risk | Cheapest check | When |
|---|---|---|
| The dongle and the Kinect fight on USB (lost Kinect frames or lost samples) | `kinect_profile.py` with both controllers streaming (setup) | first, 5 min |
| The ring is too dim in colour at a short exposure (no command over Bluetooth turns it up) | step 1 at 3 m, 2 ms | 10 min |
| The LEDs are not infrared, or infrared exposure blurs | step 1 projector covered; positive and negative controls | 10 min |
| "Infrared brightness" does not dim the projector, so infrared costs the depth | step 1, brightness 1 vs 50 | 2 min |
| Blur at dancing speed | step 6, three exposures | 5 min |
| The two rings look alike: left and right swap | step 5b, prediction from each controller's own path, the body fit's sides as a tie-break | offline |
| The body hides the ring (turns, crossed arms) and the wrists are lost at the same moment (fast swings lose the fit) | step 5c: count frames where both are gone | offline |
| Clock mapping: batching skews arrival, the 32-bit clock wraps at 429.5 s | `wmr_imu.py` lower-edge fit and unwrap on step 2's 3-minute tape | offline |
| The calibration is applied wrongly (which of the two listed accelerometers and gyros the report carries; the temperature models) | step 2's six faces against both | offline |
| A controller sleeps when held still too long | step 2, write down when | at the rig |
| The registered depth reads the hand or the room behind, not the controller | step 4: depth at each mark vs the tape measure | offline |
| Two Kinects' projectors blind each other in infrared | colour only on the second Kinect | at the rig |
