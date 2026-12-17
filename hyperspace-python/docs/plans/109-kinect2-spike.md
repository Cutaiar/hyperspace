# Plan 109 — Xbox One Kinect (Kinect v2): the proving spike

**Status:** run on the owner's Mac (M3 Max, macOS 26.6) on 2026-12-14 and
2026-12-17; the findings are below, under "What the sensor said". The
integration was built beside it on the assumption that the sensor works: a
device kind of its own, `kind = "kinect2"` (`hyperspace/kinect2.py`,
`kinect2spec.py`, `ui_kinect2.py`), over a C library of our own on libfreenect2
(`vendor/freenect2-shim/`, built by `tools/build_freenect2.sh`). The probe is
`tools/kinect2_probe.py`; its arithmetic is tested in
`tests/devices/test_kinect2_probe.py`, the device in
`tests/devices/test_kinect2.py` and `tests/panel/test_kinect2_pane.py`. The
session that ran it started from
[`109-kinect2-spike-session-prompt.md`](109-kinect2-spike-session-prompt.md).
The plan was numbered 108 while it was written; main's 108 is another plan.

## Why

The owner wants an Xbox One Kinect beside the 360 one, as a device of its own
kind: the two differ in almost every way the 360's code depends on. The 360
computes depth on board and libfreenect is C. The v2 sends raw time-of-flight
phase pictures that libfreenect2 (C++) decodes on the host, on the CPU, OpenGL
or OpenCL. It needs USB 3 and its own power adapter, has no motor or
accelerometer, sees a 512 × 424 picture with its own intrinsics, and its colour
camera is a 1920 × 1080 JPEG stream from another viewpoint. libfreenect2's last
commit is from 2020, and nobody has run it on these Macs.

## What the build assumed, and what checks each assumption

| # | Assumed in the build | Where it lives | Checked by |
|---|---|---|---|
| 1 | The sensor enumerates on the Mac's USB 3 port through its adapter, at SuperSpeed | — | `usb` |
| 2 | libfreenect2 at the pinned commit and the shim build on macOS 26 / arm64 with Homebrew's libusb, jpeg-turbo and glfw (CMake 4 needs `CMAKE_POLICY_VERSION_MINIMUM`) | `tools/build_freenect2.sh` | running it; `info` |
| 3 | At least one pipeline holds 30 fps **opened and read on a thread that is not the main one** (the device's thread). OpenGL's makes a GLFW window, which macOS allows only on the main thread: it may crash there | `Options.pipeline` "auto" tries OpenCL, then OpenGL, then the CPU | `pipelines` |
| 4 | The CPU cost of the chosen pipeline, and of our resample (`kinect2.resample`), leaves the frame loop its time | — | `pipelines` (`cpu_cores`, `resample_ms`) |
| 5 | Closing and opening again in one process works (a change into or out of colour, and **restart**, do it) | `Sensor._reopen` | `reopen` |
| 6 | libfreenect2's pictures are mirror images | `kinect2spec.FLIPPED = True` | `snap --label mirror` |
| 7 | Its depth is z in millimetres, and the factory intrinsics put a measured wall where a tape measure does | `pinhole_map`, `deproject` | `snap --label wall` |
| 8 | A grey scale of √(IR / 4000) shows a lit room | `kinect2spec.IR_WHITE` | `snap` (`ir_p50`, `ir_p99`) |
| 9 | The colour stream runs (15 fps in a dim room) without slowing the depth, and a manual exposure is taken and read back | the shim's two listeners; `Sensor._exposure_now` | `colour` |
| 10 | libfreenect2's LED command drives the front light | `hs_f2_led`, `kinect2spec.LEDS` | `led` |
| 11 | An unplug is seen (an error, or timeouts that trip `STALL_S`) and closing afterwards returns | `KinectDevice._frames`, `Sensor.close` | `unplug` |
| 12 | The v2 and the 360 stream together | both kinds in one device list | `with360` |
| 13 | The app's own device class runs end to end: status, rate, points, the sensor's focal length | `Kinect2Device` | `device` |
| 14 | The body fit, tuned on the 360's noise, finds a person in the v2's depth | `skeleton.py` | `noise`; `record`, then `tools/body_replay.py` |
| 15 | The pane, the cloud node, the crop and the media pictures work in the running app | `ui_kinect2`, GRAPH, MEDIA | by hand, in the app |

## Running it

On the Mac, from `hyperspace-python/`, with Hyperspace closed and the sensor on
its adapter, the adapter's USB on a port straight on the Mac (not a hub):

```bash
tools/build_freenect2.sh                     # once; it installs what it needs with Homebrew
vendor/freenect2-shim/out/bin/Protonect      # libfreenect2's own viewer: four pictures, then close it
P="uv run python tools/kinect2_probe.py --out kinect2-spike"
$P all                                       # usb, info, pipelines, reopen, noise, colour, device, summary
$P snap --label mirror                       # the owner faces the sensor, right arm out to the side
$P snap --label wall                         # the sensor square to a flat wall, distance measured by tape
$P led
$P unplug                                    # then pull the cable when it says
$P with360                                   # with the 360 Kinect plugged in too
$P record --label take --seconds 30          # the owner walks, turns, raises both arms
$P summary
```

Then the app: a `kind = "kinect2"` entry in the device list (`config.toml`'s
comment has the form), GRAPH's device node and its pane, a cloud node naming the
role, a crop quad, *fit a body*, and MEDIA's `kinect2:<role>/depth`.

## What each answer decides

| Finding | Then |
|---|---|
| Not on the bus, or not at SuperSpeed | Another port, then a powered USB 3 hub, then another adapter. Nothing else matters until it streams |
| The build fails | Patch the build script (a flag, a path, a pin); if libfreenect2 itself needs a patch, keep it as a patch file under `vendor/freenect2-shim/` and apply it in the script |
| Protonect streams, our probe does not | The shim or how it is loaded: compare `info`'s `said` with Protonect's log |
| OpenGL crashes or hangs on the background thread | Never "auto" into OpenGL: drop it from `auto`'s order in `hs_freenect2.cpp`. If it is the only fast one, the device opens it on the main thread (a design change: a request the frame loop serves) |
| OpenCL holds 30 fps on the background thread | "auto" stands |
| Only the CPU opens | Its `cpu_cores` sets whether it can run beside the app; record the cost in DEBT |
| `resample_ms` above ~3 ms | Fold the resample into the shim (C++), or into the pipeline's own undistort |
| Reopen fails or leaks | A video change stops being an open; colour starts with the sensor and is only hidden |
| The `mirror` raw picture shows the raised arm on the person's own side (not mirrored) | `FLIPPED = False`. The app's picture must show the right arm on its left: the camera's view |
| The wall reads more than 2 % off the tape | Look at depth's units (z or the ray's length) before the intrinsics |
| `ir_p99` far from 4000 | Set `IR_WHITE` to about `ir_p99` |
| Colour slows the depth below 30 fps | Colour's registration moves off the depth thread, or colour stays off by default (it is) |
| Manual exposure not read back | Drop the exposure read-back; keep what was sent, as the 360 does |
| The LED does nothing | Drop the LED control |
| Unplug hangs a read or the close | The device's thread needs a watchdog: a close that does not return leaves the thread, as `JOIN_S` already allows |
| The 360 stops while the v2 runs | They need separate USB controllers; say so in SETUP |
| `noise` flying share high with filters on, or the body fit loses the person on the take | Tune the fit's jump and ramp thresholds for time-of-flight noise (DEBT `kinect2-body-fit-tuned-on-the-360`) |

## What the sensor said

Run on the owner's Mac (Apple M3 Max, macOS 26.6, arm64) with the sensor
(serial `155853135147`, firmware 4.0.3917.0) on its Kinect Adapter for
Windows, on a USB-C port on the Mac itself. The evidence is in
[`assets/109-kinect2/`](assets/109-kinect2/): the probe's JSON (`findings.json`
is all of it in one file), the mirror pictures, the body fit's sheets, the
hour's log (`longrun.csv`) and one Protonect log. The 30 s take (`take.npz`,
329 MB) and every other log are kept on that Mac in
`~/Hyperspace/kinect2-spike/`, with the Vision study below.

### Row by row

1. **Enumerates at SuperSpeed: yes.** `045e:02c4` ("Xbox NUI Sensor") at 5 Gb/s
   behind the adaptor's hub (`045e:02d9`, twice: its USB 3 and USB 2 halves).
   macOS 26 lists it under `SPUSBHostDataType` with `USBDeviceKey*` names, not
   `SPUSBDataType`; the probe's `usb` step reads both now.
2. **Builds: yes, first time,** with OpenCL and OpenGL, on CMake 4 with the
   policy flag. Two changes were needed for it to *run* (rows 3 and 5), not to
   build: `-DENABLE_CXX11=ON` and a patch file.
3. **30 fps off the main thread: OpenCL yes; OpenGL never; the CPU at 15.**
   On the unpatched build every pipeline crashed on the background thread
   (SIGTRAP, "NSUpdateCycleInitialize() is called off the main thread"):
   libfreenect2's perf timer (`WithPerfLogging`, in every packet processor,
   the colour one included) calls `glfwInit` when the library is built with
   OpenGL, and GLFW's Cocoa init is AppKit's, main thread only. The fix is
   `vendor/freenect2-shim/timer-without-glfw.patch` (the timer uses
   `std::chrono` when built with C++11, which the build script now turns on).
   After it, OpenCL and OpenCL-KDE hold 30 fps on the background thread, the
   CPU 15. OpenGL still crashes there, in its own depth processor's
   `glfwInit`: it makes a hidden GLFW window for its context. "auto" now tries
   OpenCL, then the CPU (`hs_freenect2.cpp`).
4. **CPU cost: small.** OpenCL 0.13 cores (0.26 with colour); the resample
   1.0–1.7 ms, under the 3 ms line. In the app over an hour, the whole process
   used 1.12–1.19 cores and the device's thread was busy 28–43 % of its time
   with colour on (table below).
5. **Reopen: works, slowly.** Three rounds, 30 of 30 frames each; open
   0.7–2.3 s. Every close takes **4.1–4.3 s**: on macOS libfreenect2's
   `Freenect2DeviceImpl::close` sends the sensor a shutdown command (it
   reboots) and sleeps 4 s, because the sensor drops off the bus on close
   regardless (libfreenect2 issue #539). That is also the
   `LIBUSB_ERROR_NO_DEVICE` line on every close. On OpenCL with colour the
   close crashed (SIGSEGV in `~OpenCLFrame`, a frame still in a listener freed
   after the device had deleted its pipeline); the shim now detaches and frees
   its listeners before deleting the device.
6. **Mirror: libfreenect2's pictures are mirror images; `FLIPPED = True`
   stands.** The owner's raised right arm is on the raw picture's right and
   the app's picture's left (`mirror-*.png`).
7. **Wall: not run** (no tape measure). The factory intrinsics read
   fx = fy = 366.81, cx 258.37, cy 201.64; `FOCAL` is now 366.8.
8. **IR white: `ir_p99` 8577 in a lit room,** `ir_p50` 1072. `IR_WHITE` is now
   8600; at 4000 the IR picture was blown out.
9. **Colour: runs without slowing the depth** (depth 30 fps, colour 15 in the
   room's light, on every pipeline). **The exposure read-back is wrong:** sent
   10 ms at gain 2, read back 23.2 ms at gain 2.0; sent 40 ms at gain 1, read
   back 47.1 ms at 1.0; automatic read back 226 ms, which no frame at 15 fps
   can integrate. The gain reads back true, the time does not.
10. **LED: works.** The owner saw off, on, blink, on, in order.
11. **Unplug: seen as timeouts, never as an error;** the close after it
    returned in 4.1 s. In the app the stall timer (`STALL_S`, 5 s) reopened it
    after a replug with no hand on it.
12. **With the 360: not run** (the 360 was not there).
13. **The device class end to end: yes.** Connected, 29.9 fps, about 39,900
    points at `step` 2, focal 366.81 once the sensor said. It reads "lost" for
    the first ~2 s while it opens.
14. **The body fit: no.** On a 30 s take of the owner walking in, turning,
    raising both arms and crouching (`take-sheet.png`), the fit locked onto a
    door jamb at the picture's edge and reported tracking 1.00 and confidence
    0.97 throughout, touching the person in one frame of 20. With that strip
    cropped (`take-sheet-cropped.png`) it found nobody (confidence 0.33),
    though the person was in plain view at 2–3 m. Noise with filters on is
    small (`noise.json`: std 2.6 mm median, 9.5 mm p95, flying 0.03 %; off:
    7.2, 22.7, 2.0 %), so it is not the flying pixels. The v2 has no
    accelerometer, so `skeleton.up_from_accel` gives the fit no up; that is
    the likeliest first cause.
15. **In the app: yes but the body fit.** SYSTEM shows `room2` connected and
    "Kinect v2"; GRAPH's node and its pane; a cloud node on `room2` draws the
    person; a crop quad hides what is behind it; MEDIA lists
    `kinect2:room2/depth`, `/color` and `/ir` as chosen; a video switch,
    restart, reconnect and an unplug and replug each come back. Each switch
    into or out of colour, restart and reconnect holds the Kinect's cloud and
    pictures for 5–6 s (row 5's close and an open); the rest of the app keeps
    drawing (a 30 s profile across a switch). *Fit a body* finds the door edge,
    as on the take. An entry under `[[devices]]` in config.toml did nothing:
    the device list is the library's `devices.json`, seeded from config.toml
    once per Mac, so the entry was adopted into it (`DeviceList.adopt`).
    Running the app with `room2` streaming for an hour (`longrun.csv`): no
    stall, the device's thread alive every minute, the SYSTEM page still at
    30 fps at the end, memory 340–473 MB rising and falling, never climbing.

### Where each finding lands

| Finding | The row of "What each answer decides" | Done |
|---|---|---|
| On the bus at SuperSpeed | (none: it streams) | — |
| The build needed C++11 and a patch | "The build fails": a patch file under `vendor/freenect2-shim/`, applied by the script | `timer-without-glfw.patch`, `-DENABLE_CXX11=ON` |
| Protonect streamed, the probe crashed | "Protonect streams, our probe does not" | the timer patch; the shim's close order |
| OpenGL crashes on the background thread | "Never auto into OpenGL" | `auto` is OpenCL then the CPU; the device still opens on its own thread |
| OpenCL holds 30 fps off the main thread | "auto stands" (without OpenGL) | — |
| The CPU at 15 fps, 0.55 cores | "Only the CPU opens" does not apply; DEBT `kinect2-opencl-deprecated` says what is left if OpenCL goes | DEBT |
| `resample_ms` 1.0–1.7 | under ~3 ms: stays in numpy | — |
| Reopen works, each close 4 s | "Reopen fails or leaks" half: it works, it is slow | DEBT `kinect2-colour-opens-the-sensor-again` measured; a recommendation below |
| Raw picture mirrored | `FLIPPED = True` stands | — |
| `ir_p99` 8577 | "Set `IR_WHITE` to about `ir_p99`" | `IR_WHITE = 8600` |
| Exposure time not read back | "Drop the exposure read-back" | DEBT `kinect2-exposure-read-back`; the pane change is the owner's |
| The LED works | (keep it) | — |
| Unplug as timeouts, close returns | "Unplug hangs" does not apply; the close outlasts `JOIN_S` | DEBT `kinect2-close-outlasts-join` |
| The body fit loses the person | "Tune the fit's thresholds" | DEBT `kinect2-body-fit-tuned-on-the-360` measured |
| The wall, the 360 | not run | — |

### The numbers

Pipelines, 10 s each, colour off / on, on the patched build
(`pipelines.json`; the unpatched run is `pipelines-unpatched.json`):

| pipeline | thread | depth fps | gap p50 / p95 / max (ms) | cores | resample (ms) | colour fps |
|---|---|---|---|---|---|---|
| OpenCL | main | 30.0 / 30.0 | 32 / 48 / 49–50 | 0.13 / 0.26 | 1.6 / 1.2 | — / 15.0 |
| OpenCL | background | 30.0 / 30.0 | 32 / 48 / 50 | 0.13 / 0.26 | 1.7 / 1.3 | — / 15.1 |
| OpenCL-KDE | main | 30.0 / 30.0 | 32 / 48 / 51 | 0.13 / 0.27 | 1.7 / 1.3 | — / 15.0 |
| OpenCL-KDE | background | 30.1 / 30.0 | 32 / 48 / 78 | 0.13 / 0.24 | 1.7 / 1.2 | — / 15.1 |
| OpenGL | main | 30.0 / 30.0 | 32 / 47 / 50 | 0.16 / 0.30 | 1.4 / 1.2 | — / 15.1 |
| OpenGL | background | crashed (SIGTRAP) | | | | |
| CPU | main | 15.0 / 15.0 | 64 / 81 / 82–85 | 0.55 / 0.62 | 1.0 | — / 15.0 |
| CPU | background | 15.0 / 15.0 | 64 / 81 / 82–85 | 0.55 / 0.63 | 1.0 | — / 15.0 |

Every case opened in 0.73–0.90 s and closed in 4.14–4.27 s. Protonect's own
per-frame decode: OpenCL 1.6–1.8 ms, OpenGL 3.0–3.7 ms, the CPU 34 ms (so
about 29 Hz at best), colour (VideoToolbox) about 4 ms.

The hour in the app (`longrun.csv`, one row a minute; the whole process, every
device and the renderer included):

| | min | median | max |
|---|---|---|---|
| process CPU (%) | 112.1 | 116.1 | 118.9 |
| resident memory (MB) | 340 | 366 | 473 |
| the v2 thread busy (%) | 27.9 | 36.2 | 42.8 |
| stalls | 0 | | |

### Fixed in this session

- `tools/build_freenect2.sh`: applies `vendor/freenect2-shim/*.patch` to the
  pinned commit once, and builds with `-DENABLE_CXX11=ON`.
- `vendor/freenect2-shim/timer-without-glfw.patch`: libfreenect2's perf timer
  never starts GLFW when it has `std::chrono`.
- `vendor/freenect2-shim/hs_freenect2.cpp`: "auto" is OpenCL then the CPU; the
  close detaches and frees the frame listeners before deleting the device;
  GLFW's init is told not to change the working directory (with the OpenGL
  pipeline it still inits GLFW, and on macOS that moved the process into the
  app bundle's Resources). The header says auto's order.
- `hyperspace/kinect2spec.py`: `FOCAL` 366.8, `IR_WHITE` 8600.
- `tools/kinect2_probe.py`: macOS 26's `SPUSBHostDataType`.

### For the owner to rule on

1. **Build without OpenGL.** With OpenGL in the build, libfreenect2 links
   Homebrew's GLFW beside the app's own (imgui_bundle's), and the Objective-C
   runtime warns at launch that GLFW's classes are implemented in both ("may
   cause spurious casting failures and mysterious crashes"). Nothing broke in
   the hour, but nothing can use the OpenGL pipeline off the main thread
   either. `tools/build_freenect2.sh --no-opengl` for the app, with OpenGL a
   flag for Protonect's viewer, removes the second GLFW, the timer patch's
   reason and the working-directory hint (DEBT `kinect2-opengl-in-the-build`).
2. **Colour always started, only shown or hidden.** Today a switch into or
   out of colour is a close and an open: 5–6 s of a held Kinect. Starting the
   colour stream with the sensor makes the switch instant; it costs about
   0.13 cores of decode while hidden (the measured difference with colour on)
   and its USB bandwidth. Restart and reconnect stay 5–6 s.
3. **A longer join for this kind.** `JOIN_S` (2 s) is shorter than every close
   (4.1–4.3 s), so a quit or a reconnect leaves the thread finishing the
   close; a reconnect's open waited behind the sensor's reboot this time.
4. **The exposure read-back.** Show the time sent, not the time read back.
5. **The body fit.** Give the fit an up for a sensor with no accelerometer
   (the floor's normal found once and held, or a placement), then retune its
   thresholds on `take.npz` with `tools/body_replay.py`.
6. **Several people: Apple Vision on the IR picture** (a study, not built;
   its scripts and results are in `~/Hyperspace/kinect2-spike/vision-study/`).
   The Kinect v2 itself tracks nobody: the six skeletons were the Windows
   SDK's, and libfreenect2 has none. `VNDetectHumanBodyPoseRequest` on the
   512 × 424 IR picture (pixel-aligned with the depth) found 18 of 19 joints
   on the owner (mean confidence 0.64; 0.72 on registered colour) and 2, 3, 4
   and 6 people in side-by-side composites of the owner. Measured with the app
   running: 6.4 ms a frame for one person, 7.6 for six, about the same at
   1920 × 1080; 5–8 % of a core at 30 Hz; the Neural Engine and the GPU alike,
   the CPU 48 ms. `VNDetectHumanBodyPose3DRequest` is one person at about
   135 ms; person instance masks stop at four. Each joint's depth (a median of
   a 7 × 7 window, zeros skipped) through `kinect.deproject`'s model makes it
   3D (0.1–0.2 ms); identity across frames by nearest centroid (0.01 ms).
   Traps measured: forcing a request kind onto the CPU keeps that kind there
   for the process's life; a Vision thread with no autorelease pool grew
   8 KB a job. Untested: people overlapping, at the edge, far away. A plan of
   its own, and it would serve the 360 too.
7. **The probe's `# noqa: BLE001` line** (`tools/kinect2_probe.py`, in `main`)
   trips the prose audit's narration pattern on "the next runs" (meaning "the
   next step runs"). It is not history; the owner decides how it reads.
