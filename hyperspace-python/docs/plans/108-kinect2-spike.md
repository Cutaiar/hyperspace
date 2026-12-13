# Plan 108 — Xbox One Kinect (Kinect v2): the proving spike

**Status:** spike written, not yet run on hardware. The integration was built
beside it on the assumption that the sensor works: a device kind of its own,
`kind = "kinect2"` (`hyperspace/kinect2.py`, `kinect2spec.py`, `ui_kinect2.py`),
over a C library of our own on libfreenect2 (`vendor/freenect2-shim/`, built by
`tools/build_freenect2.sh`). The probe is `tools/kinect2_probe.py`; its arithmetic
is tested in `tests/devices/test_kinect2_probe.py`, the device in
`tests/devices/test_kinect2.py` and `tests/panel/test_kinect2_pane.py`. The
session that runs it starts from [`108-kinect2-spike-session-prompt.md`](108-kinect2-spike-session-prompt.md).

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

Not run yet.
