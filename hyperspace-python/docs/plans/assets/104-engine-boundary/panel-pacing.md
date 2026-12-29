# How the panel process keeps pace with output 1

**Status: measured on Linux against a simulated display, Mac run pending.**
The app's default pacing is unchanged (`paced`). Every option below can be
selected on the Mac with `hyperspace panel --pace …` or with `panel.pace`
in `machine.json`. The spike measures each one with
`tools/picture_spike.pacing` and, against the running app,
`tools/picture_spike.watch --pace`.

Tags: [M, Linux] measured in the cloud container, against a simulated
display; [D] from Apple's or GLFW's documentation; [I] inferred.

## The question

The panel draws output 1's picture in its inset. The engine publishes that
picture at 60 Hz, and it reaches the panel over Syphon. The panel must read
at least 95 % of those frames. How should the panel's loop meet the engine's
frames and the display's refresh? We also want to know the inset's latency,
the panel's CPU, and its frame rate.

## The options

| | Swap interval | When the panel reads output 1 | `--pace` |
|---|---|---|---|
| **A, today** | 0 | at the frame's start, after sleeping `Pictures.wait()` (half a period behind the fitted signals), with a floor of 1/240 s a frame | `paced` |
| **B, vsync** | 1 | at the frame's start, just after the swap returns at the refresh | `vsync` |
| **B′, vsync, read late** | 1 | after the pages are drawn, just before rendering (`Pictures.read`); one draw list, so no second draw | `late` |
| **C, adaptive sync** | – | not reachable from a GLFW/NSOpenGL window (see below) | – |
| **D, hybrid** | 0 while the inset is shown, 1 while it is not | as A while shown | `shown` |
| *timer* | 0 | a fixed 60 Hz clock of the panel's own: the two loops meeting, the failure `Pace` answers | spike only |

The spike also models C as `--display vrr`, a display that refreshes when a
frame arrives, to show what adaptive sync would buy if it could be reached.

## What macOS and GLFW expose for adaptive sync [D]

- **GLFW has no VRR or refresh-range API.** `glfwSwapInterval` sets "the
  number of screen updates to wait from the time glfwSwapBuffers was called
  before swapping the buffers". Negative (adaptive) intervals need
  `WGL/GLX_EXT_swap_control_tear`, which macOS lacks. GLFW also warns that
  "some GPU drivers do not honor the requested swap interval".
  `GLFW_REFRESH_RATE` is "ignored for windowed mode windows".
  ([glfw3.h, `glfwSwapInterval`](https://www.glfw.org/docs/latest/group__context.html#ga6d4e0cdf151b5e579bd67f13202994ed);
  [window guide, buffer swapping](https://www.glfw.org/docs/latest/window_guide.html#buffer_swap))
- **GLFW's Cocoa backend sets only
  `NSOpenGLContextParameterSwapInterval`.** Since 3.3.1 it fakes vsync with
  `usleep` at a hard-coded 60 Hz for a window that is not visible ("NSGL
  swap interval does not apply to windows with a non-visible occlusion
  state"). An occluded panel under `vsync` therefore runs at 60 Hz even on
  a 120 Hz screen. ([src/nsgl_context.m](https://github.com/glfw/glfw/blob/master/src/nsgl_context.m))
- **NSOpenGL's swap interval is the only knob.** "If the swap interval is set
  to 0 … flushBuffer() executes as soon as possible … If … 1, the buffers are
  swapped only during the vertical retrace." `NSOpenGLContext` has been
  deprecated since macOS 10.14 ("Please use Metal or MetalKit"). No NSOpenGL
  parameter for a frame-rate range turned up.
  ([NSOpenGLCPSwapInterval](https://developer.apple.com/documentation/appkit/nsopenglcpswapinterval);
  [NSOpenGLContext](https://developer.apple.com/documentation/appkit/nsopenglcontext))
- **Every frame-rate-range API belongs to Core Animation or Metal:**
  - `CADisplayLink.preferredFrameRateRange` (macOS 14), reached through
    `NSView`/`NSWindow`/`NSScreen.displayLink(target:selector:)` (macOS 14);
  - `CAMetalDisplayLink` (macOS 14), "a specialized way to interact with
    variable-rate displays";
  - `CAMetalLayer.displaySyncEnabled` (10.13);
  - `MTLDrawable.present(afterMinimumDuration:)` (10.15.4).

  `CVDisplayLink` is deprecated in macOS 15 in favour of the `displayLink`
  methods. A display link only times a callback; it does not change when
  `flushBuffer` presents.
  ([CADisplayLink.preferredFrameRateRange](https://developer.apple.com/documentation/quartzcore/cadisplaylink/preferredframeraterange),
  [NSView.displayLink](https://developer.apple.com/documentation/appkit/nsview/displaylink(target:selector:)),
  [CAMetalDisplayLink](https://developer.apple.com/documentation/quartzcore/cametaldisplaylink),
  [displaySyncEnabled](https://developer.apple.com/documentation/quartzcore/cametallayer/displaysyncenabled),
  [present(afterMinimumDuration:)](https://developer.apple.com/documentation/metal/mtldrawable/present(afterminimumduration:)),
  [CVDisplayLinkCreateWithActiveCGDisplays](https://developer.apple.com/documentation/corevideo/cvdisplaylinkcreatewithactivecgdisplays(_:)))
- **`NSScreen` only reports, from macOS 12:** `minimumRefreshInterval` (the
  fastest refresh), `maximumRefreshInterval` (the slowest),
  `displayUpdateGranularity` (0: any rate between), and
  `maximumFramesPerSecond`. The spike prints these on the Mac
  (`pacing.screens`).
  ([minimumRefreshInterval](https://developer.apple.com/documentation/appkit/nsscreen/minimumrefreshinterval),
  [displayUpdateGranularity](https://developer.apple.com/documentation/appkit/nsscreen/displayupdategranularity))
- **Adaptive-Sync on the Mac** came in macOS 12, on Apple-silicon Macs and
  some recent Intel ones. WWDC21 session 10147 lists its conditions: the
  display's variable refresh rate is turned on in Displays, and "your app
  needs to be running in full-screen mode". It detects the feature with
  `minimumRefreshInterval != maximumRefreshInterval` and paces frames with
  Metal's `presentDrawable:afterMinimumDuration:`. It says nothing about
  OpenGL. ([WWDC21 10147](https://developer.apple.com/videos/play/wwdc2021/10147/);
  [Use an Adaptive Sync display with your Mac](https://support.apple.com/102144),
  not fetched: the host was unreachable from the container.)
- **ProMotion:** Apple's ProMotion guidance says Core Animation
  "determines the refresh rate" and that you "can't force a ProMotion display
  to show your content at any specific rate". It is written for iOS. Nothing
  fetched says what the window server does for a windowed OpenGL app on a
  ProMotion MacBook Pro.
  ([Optimizing … ProMotion displays](https://developer.apple.com/documentation/quartzcore/optimizing-iphone-and-ipad-apps-to-support-promotion-displays))

**So C does not reach the panel.** A windowed GLFW/NSOpenGL panel cannot ask
for a refresh range. Adaptive-Sync proper needs a full-screen window and a
Metal present. The control window is neither. On a ProMotion screen the
window server picks the rate; the Mac run measures what it picks for a GL
window under each pacing. [D, I]

## What the Linux numbers can and cannot say

Under xvfb and Mesa's llvmpipe a GLFW swap never waits. Measured over 120
frames of an 800×600 window, the loop ran at 1371 fps at swap interval 0,
1401 fps at 1 and 1456 fps at 2. GLFW reports the screen's refresh as
0 Hz. Nothing about vsync can be measured there.

The spike therefore hands each swap to a **simulated display**
(`pacing.SimDisplay`). It refreshes every 1/60 s on a clock of its own,
1700 ppm off the engine's, so over 12 s the refresh passes through every
phase of the engine's frames. With interval 1 a swap waits for the next
refresh, and a frame that misses one waits a whole period more. With
interval 0 the swap returns at once, and at each refresh the display shows
the newest frame swapped before it.

What this model leaves out:

- the window server's own frame of composition;
- buffer queues deeper than one;
- the way macOS's GL swap actually blocks;
- ProMotion changing rate;
- a real GPU.

What it measures is the timing logic: where each pacing reads, and which
frames reach the screen. The engine and the panel run as real processes over
shared memory (`s3`), and shared memory says when each frame landed, as
Syphon does. Latencies are counted from that landing, so the readback's own
lag is left out. Output 1 is 320×180 with the scene off, so the engine keeps
time on llvmpipe. `--work` ms of busy CPU stands in for the panel's pages.

## Results [M, Linux]

Columns:

- **seen**: the share of the engine's frames the panel read, and the worst
  one-second window of the run;
- **on screen**: the share the simulated display showed;
- **read / screen**: ms from a frame's landing to the panel's read, and to
  the refresh that showed it, p50 / p99;
- **Hz**: the panel's frames a second;
- **CPU**: the panel's frame-thread CPU, ms a frame and ms a second.

### The panel at 6 ms a frame, the display at 60 Hz, two runs (`panel-pacing-linux.json`)

| pace | inset | seen | worst 1 s | on screen | read ms | screen ms | Hz | CPU ms/frame | CPU ms/s |
|---|---|---|---|---|---|---|---|---|---|
| timer | on | 99.6 / 99.6 % | 98.3 / 100 % | 93.2 / 96.0 % | 11.5 / 12.2 | 24.1 / 34.2 | 59.9 | 6.7 | 420 |
| **A paced** | on | **99.6 / 99.6 %** | **100 / 100 %** | 96.7 / 96.7 % | 11.2 / 12.6 | 23.1 / 33.6 | 60.0 | 6.8 | 429 |
| B vsync | on | 90.9 / 93.1 % | 73.3 / 73.3 % | 90.9 / 93.1 % | 9.2 / 21.6 | 23.7 / 32.9 | 60.0 | 6.7 | 419 |
| B′ late | on | 93.6 / 91.3 % | 72.9 / 74.6 % | 93.6 / 91.3 % | 8.4 / 19.9 | **17.0 / 26.6** | 60.0 | 6.7 | 420 |
| **D shown** | on | 99.0 / 99.6 % | 93.3 / 100 % | 94.9 / 94.2 % | 11.0 / 14.1 | 24.3 / 33.6 | 60.1 | 6.7 | 423 |
| timer | off | – | – | – | – | – | 59.9 | 6.2 | 391 |
| **A paced** | off | – | – | – | – | – | **148.0** | 6.1 | **929** |
| B vsync | off | – | – | – | – | – | 59.6 | 6.2 | 390 |
| B′ late | off | – | – | – | – | – | 59.8 | 6.2 | 398 |
| **D shown** | off | – | – | – | – | – | 60.0 | 6.2 | **393** |

Two figures are two runs, "run 1 / run 2". Latencies and the rest are from
run 1. Run 2's are in the JSON and within 1.5 ms of these.

### The display's phase held fixed: four runs, 0 ppm (`panel-pacing-linux-fixed.json`)

Each run's phase between the engine and the display is random and stays put
for the run.

| pace | seen (runs 1–4) | on screen | screen ms p50 |
|---|---|---|---|
| A paced | 99.4, 99.4, 99.4, 99.4 % | 99.4, 93.2, 99.4, 99.4 % | 21.1, 18.5, 27.3, 22.4 |
| B vsync | 99.4, 99.4, 99.4, 99.4 % | the same | 31.5, 32.2, 24.6, 23.7 |
| B′ late | **74.5, 74.7**, 99.4, 99.4 % | the same | 10.7, 12.2, 17.0, 23.9 |

### Heavy frames (`-heavy`, `-spike`)

The panel at 18 ms a frame, which is over a 60 Hz period:

| pace | seen | Hz | screen ms p50 / p99 |
|---|---|---|---|
| A paced | 49.6 % | 30.1 | 37.9 / 47.7 |
| B vsync | 49.6 % | 30.0 | 40.4 / 49.4 |
| B′ late | 49.8 % | 30.0 | 23.8 / 35.8 |

At 6 ms a frame with a 25 ms frame every 30th, `paced` sees 96.3 %
(worst second 96.6 %, 58 Hz). `vsync` sees 92.1 % and `late` 90.9 %
(worst second 71.7 %), each with 28 missed refreshes.

### A display that follows its content: C as a model, 120 Hz at most (`-vrr`)

| pace | seen | on screen | screen ms p50 / p99 | Hz | CPU ms/s |
|---|---|---|---|---|---|
| timer | 99.6 % | 99.6 % | 15.3 / 17.4 | 59.9 | 420 |
| A paced | 99.6 % | **99.6 %** | 16.9 / 19.0 | 60.0 | 420 |
| B vsync | 99.9 % | 99.9 % | 12.9 / 17.7 | 117.4 | 770 |
| B′ late | 99.9 % | 99.9 % | **6.5 / 11.5** | 117.4 | 769 |

## What the numbers say

1. **A sees what it reads, at any phase:** 99.4–99.6 % seen, worst second
   ≥ 98 %. Nothing else holds that across phases. [M, Linux]
2. **B and B′ depend on the phase between the display and the engine.**
   - When the read falls near the publish, a fixed phase loses a quarter
     of the frames for as long as it lasts: B′ at 74.5 % on two runs out of
     four.
   - A drifting phase gives a bad patch each time the clocks pass each
     other: the worst second is 71–75 %.
   - The 95 % floor fails on average and in the worst second.
   - B′ moves the bad phase but does not remove it.

   [M, Linux]
3. **Two unlocked clocks also lose frames at the display, A included.** A
   reads 99.6 %, but a display refreshing on its own clock shows 93–97 % of
   them. Under vsync what is read is what is shown, so B's misses are the
   screen's. No pacing that only *reads* better gets past this. Only a
   display that refreshes when the frame arrives does: the `vrr` model shows
   99.6 % with A. That is C, which the panel cannot ask for (above). [M, Linux; I]
4. **When the panel is too slow for a period, A drops to 30 Hz as vsync
   does.** `Pictures.wait()` sleeps to the next good phase. At 18 ms a
   frame, A, B and B′ all run at 30 Hz and see 50 %. A spike costs A one
   frame and B two refreshes. [M, Linux]
5. **B′ has the lowest latency to the screen:** 17 ms p50 against A's 23
   and B's 24, about one composition frame less. [M, Linux]
6. **A costs 2.4× the CPU while the inset is hidden.** With nothing to pace
   by, A runs at its 1/240 s floor: 148 Hz at 6 ms a frame, 929 against
   390 CPU ms a second. D (`shown`) keeps A's numbers while the inset is
   shown and vsync's CPU while it is not. [M, Linux, against the simulated
   display's blocking swap; on the Mac this depends on the real swap
   blocking, which the Mac run checks.]
7. The frame-thread cost of the pacing itself is under what the spike can
   see: CPU a frame is within 0.1 ms across the pacings at the same work.
   `Pacing.before`/`after` are a comparison, a sleep and, on a change, one
   swap-interval call.

## The Mac test plan

Run from `hyperspace-python/` with the app's environment. Each command
writes its JSON beside this file. Commit the JSON files and paste the tables
printed at the end here.

**Displays to try, each one alone as the panel window's screen (`--screen`
is GLFW's monitor index; 0 is the main screen):**

| # | Screen | Settings › Displays › Refresh Rate | `--screen` | `--hz` | JSON suffix |
|---|---|---|---|---|---|
| 1 | built-in (ProMotion) | ProMotion | 0 | 120 | `mac-builtin-promotion` |
| 2 | built-in | 60 Hertz | 0 | 60 | `mac-builtin-60` |
| 3 | external | 60 Hertz | 1 | 60 | `mac-external-60` |
| 4 | external | its highest fixed rate (e.g. 120 or 144) | 1 | that rate | `mac-external-<rate>` |
| 5 | external | Variable (…), if offered | 1 | its top | `mac-external-variable` |

**1. The spike's own engine and panel over Syphon, for each row above:**

```sh
uv run python -m tools.picture_spike.pacing --display window --screen 0 --hz 120 \
    --insets on,off --repeat 2 --seconds 20 \
    --json docs/plans/assets/104-engine-boundary/panel-pacing-mac-builtin-promotion.json
```

Change `--screen`, `--hz` and the JSON suffix for rows 2–5. Keep the window
in front and uncovered: GLFW fakes 60 Hz with `usleep` for a covered window.
The table's last line gives each screen's refresh range as `NSScreen`
reports it.

**2. Heavy frames, on row 2's and row 1's settings:**

```sh
uv run python -m tools.picture_spike.pacing --display window --screen 0 --hz 60 --work 18 \
    --paces paced,vsync,late --json docs/plans/assets/104-engine-boundary/panel-pacing-mac-heavy.json
uv run python -m tools.picture_spike.pacing --display window --screen 0 --hz 60 --spike 30 --spike-ms 25 \
    --paces paced,vsync,late --json docs/plans/assets/104-engine-boundary/panel-pacing-mac-spike.json
```

**3. Against the running app.** This is the real engine, the real Syphon
servers and a real window:

```sh
hyperspace engine start --panel process
for p in paced vsync late shown; do
  uv run python -m tools.picture_spike.watch --pace $p --screen 0 --hz 120 --seconds 30
  uv run python -m tools.picture_spike.watch --pace $p --inset off --screen 0 --hz 120 --seconds 15
done
```

Each prints seen %, Hz, missed refreshes, CPU ms a second, signal → read and
signal → swap ms, and the screens' refresh ranges. Repeat with `--screen 1`
and the external display's `--hz`.

**4. The real panel under each pacing.** This starts a second panel beside
the supervised one, says its numbers and exits:

```sh
for p in paced vsync late shown; do
  uv run python -m hyperspace.panelmain --pace $p --frames 1800
done
```

Each prints `panel: 1800 frames, … pace <p>: <Hz> Hz, CPU <ms> ms a frame;
seen: <server> <share> %`. Keep a page with the inset on (GRAPH or ON AIR)
for the whole run. Repeat with a page without the inset for the CPU.

**5. A pacing as this Mac's default, to perform with**, on the supervised
panel:

```sh
.venv/bin/python -c "from hyperspace import machinestore, library; machinestore.write(library.home(), 'panel', {'pace': 'shown'})"
hyperspace panel restart
```

Put it back with `{'pace': 'paced'}`. An unknown word reads as `paced`.

**What to look for:**

- Under `vsync`, does the swap block on the Mac (Hz at the screen's refresh,
  CPU a second falling with the inset hidden)? If it does not, D buys
  nothing and the floor keeps it at 240 Hz.
- On ProMotion, at what rate does the window server refresh a GL window
  under `paced` and under `vsync` (Hz, and `screen` refresh range)?
- B's worst second against 95 % when the panel and output 1 are on different
  displays, whose clocks drift.
- Does a swap-interval change in D (inset shown ↔ hidden) hitch? Look at the
  gap p99 of `shown`, and watch for a stutter when switching to and from a
  page with the inset.

## Decision for the owner

**Problem.** Today's pacing (A) reads ≥ 99 % of output 1's frames at every
phase. But it never locks to the display, so 3–7 % of those frames never
reach the screen. With the inset hidden it spins at up to 240 Hz, about
2.4× the CPU of a display-paced loop. Vsync fixes the CPU. But it reads at
a fixed phase to the engine, so its share seen falls to about 75 % whenever
the two clocks line up badly. Adaptive sync, the one thing that would show
every frame, cannot be asked for from a GLFW/NSOpenGL window.

**Options.**

- **A. Keep `paced`** as it is. It meets ≥ 95 % seen. It costs about 2.4×
  CPU with the inset hidden and loses 3–7 % at the display.
- **B. `vsync`** (or **B′ `late`**, about 7 ms less latency to the screen).
  It has the lowest CPU, but it fails the 95 % floor at a bad phase (worst
  second 71–75 %) for as long as the phase lasts.
- **C. Adaptive sync.** Not reachable without moving the panel's drawing to
  a Metal layer in a full-screen window. This item does not recommend it.
- **D. `shown`**: A while the inset is shown, vsync while it is not. It sees
  what A sees, and has vsync's CPU when the inset is hidden.

**Recommendation: D, made the default once the Mac run (plan steps 1, 3
and 4) shows two things:** that `vsync` blocks on both displays, and that
the change of interval does not hitch. Until then the default stays A. C is
not pursued. Revisit it only if the panel ever draws through Metal.
