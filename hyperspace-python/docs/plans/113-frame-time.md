# Plan 113 — frame time: why the show Mac hitches, and the rules that stop it

**A design plan, with its first tools built** (2026-12-19). Draft PRs; nothing
here changes what the show runs unless a flag asks for it.

Plan 112's rehearsal and the Mac session after it (#838, #840) found that most
frame hitches on the show Mac are the frame thread **waiting for the GPU**,
inside a GL call that looks cheap. Each was found by hand after it reached the
Mac. This plan writes down the model that explains them (§1), places every
known hitch in it (§2), states the rules the frame thread follows (§3), builds
the tools that catch a broken rule on Linux before the Mac (§4), and leaves
the Mac commands that test what is still open (§5). The owner's decisions are
in §6.

The rules that hold today are in ARCHITECTURE §2 ("GL calls that wait"),
DECISIONS ("The frame thread") and DEBT (one entry per open site). This plan
says why.

## 1. The model

### 1.1 A frame, from the CPU to the glass

The show Mac is an M3 Max on macOS 26. Hyperspace draws with OpenGL through
moderngl. On Apple silicon, macOS's OpenGL is a layer over Metal: the driver
reports itself as `4.1 Metal - <version>` [S9], and the Asahi project's
reverse engineering describes "Apple's OpenGL-to-Metal translator" [S10].
Apple has never documented that layer. What follows uses Apple's documented
Metal behaviour plus the measurements on this Mac. A claim marked
**(inference)** is one no source states.

One frame of the engine:

1. **The frame thread** (the process's main thread, named `Hyperspace`) runs
   `app.main`'s loop: `glfw.poll_events`, the frame's steps (`app.frame`,
   ARCHITECTURE §2), the render graph, the panel, the swaps. It holds the
   GIL while it runs Python. Every other Python thread (the analyzer pool's
   callers, Vision and segmentation, the media decoders, the control
   server's readers, the savers) needs the GIL to run Python, and gets it
   when the frame thread releases it: in a blocking C call that drops it, or
   at the interpreter's switch interval (5 ms by default).
2. **The GL calls** the frame thread makes are recorded, not run. The driver
   turns them into Metal commands in a command buffer it keeps open
   **(inference: the standard design of a GL-over-Metal layer, and
   consistent with every measurement below)**.
3. **A flush** ends that buffer and commits it to the GPU's queue: a swap
   (`CGLFlushDrawable`, an implicit `glFlush`), an explicit `glFlush`, a
   context switch, or any call that needs the GPU's result [S1].
4. **The GPU** runs committed command buffers in order. Apple GPUs are
   tile-based deferred renderers: a render pass's geometry is binned first,
   then each tile is shaded in on-chip memory and stored to memory [S7]. A
   pass that loads a target it has drawn before pays to bring the target
   back into tile memory [S8].
5. **The display** takes a finished drawable at its refresh. A
   `CAMetalLayer` has 2 or 3 drawables, 3 by default [S5]. When every
   drawable is queued or on screen, asking for the next one **blocks until
   one is free** [S4, S6]. This is how a swap paces the loop at the display's
   rate, and it bounds how far the CPU can run ahead of the display: about 2
   frames.

So the CPU and the GPU form a pipeline. The CPU records frame *n* while the
GPU runs frame *n−1* or *n−2*. As long as nothing makes the CPU wait for the
GPU, a frame costs the larger of the two, not their sum.

### 1.2 Where the CPU waits for the GPU

The CPU waits for the GPU whenever a call needs a result the GPU has not yet
produced, or needs memory the GPU may still be reading. In GL-over-Metal,
each of these ends in a commit and a wait for that command buffer to complete
(Metal's `waitUntilCompleted`, which "blocks the current thread until the GPU
finishes executing the command buffer" [S6]) **(inference as to the
mechanism; the waits themselves are measured)**:

| Wait | GL / moderngl | Why it waits | Measured on this Mac |
|---|---|---|---|
| Readback into client memory | `glReadPixels`, `glGetTexImage`; `fbo.read()`, `read_into(array)`, `tex.read()` | the pixels exist only once every command that draws them has run; "glReadPixels normally blocks until previous commands have completed" [S2]; "copying data from the GPU to the CPU often requires that some or all previously submitted drawing commands have completed" [S1] | the field thumbnail's range: 54 of 64 hitch dumps (#840) |
| Upload from client memory | `glTexSubImage2D` from a pointer; `tex.write(bytes)` | the texture may be in use by queued commands, so the driver must wait or copy. Apple does not document a plain `glTexSubImage2D`'s cost **(inference)** | 11 ms for a 1280 × 720 frame, 39 % of the frame thread (#838) |
| Buffer read or map | `glGetBufferSubData`, `glMapBuffer`; `buf.read()`, `buf.read_into()` | "glMapBuffer blocks OpenGL until the previously queued glReadPixels command completes" [S2] | a Vision readback through a buffer read one call later: worse than the direct read (34 frames ≥ 100 ms against 0) |
| Finish | `glFinish`; `ctx.finish()` | "waits for all previously submitted commands to complete executing" [S1] | none in the engine |
| Query result | `glGetQueryObject(GL_QUERY_RESULT)`; moderngl's `q.elapsed`, `q.samples` | the count exists only once the queried commands have run. moderngl cannot ask whether a result is ready first, so a read always waits | the render graph's GPU timer reads every frame, 3 frames late (§2, H1) |
| Writing a resource in flight | `buf.write()` or `tex.write()` on an object a queued command still reads | "the application must wait until the GPU finishes processing commands before it modifies the data" [S1, S3] | the cause of #838's upload cost **(inference)**; a buffer orphaned before its write (#838) does not wait |
| A drawable | the swap | no drawable free; this is the pacing, and it is the one wait that is wanted [S4] | 16.7 ms frames at 60 Hz with nothing wrong |
| A context switch | `make_context_current` between the engine's shared contexts (output windows, the panel, Syphon, NDI) | switching contexts flushes the outgoing one; shared objects written in one context and read in another need a flush and may need a fence **(inference)** | not measured; Syphon raised `NSOpenGLContextNotFoundException` on every publish (plan 112 E3) |

A wait costs **the GPU work queued ahead of the call**, not the call's own
work: 0.13 ms for a buffer-fed upload against 11 ms for a direct one, for the
same bytes.

### 1.3 Why the wait depends on how deep the queue is

Write *Q* for how many frames of commands the GPU has queued but not finished
when the CPU makes a call, and *L* for how many frames ago the commands that
produce a result were submitted. A read of that result waits for about
max(0, *Q* − *L*) frames of GPU work, plus a flush if *L* = 0
**(inference: the model that fits all four measurements)**.

- **A direct read** (*L* = 0) waits for the whole queue.
- **Lag 3 still waited and lag 8 did not** (#840): on the frames that
  hitched, *Q* was more than 3 frames. A loop paced only by the swap keeps
  *Q* ≤ 3 (the drawables). *Q* > 3 means something lets the CPU run further
  ahead: render work that is never presented (offscreen outputs, the
  atlas, GRAPH's pictures, the field thumbnails), or a context that is
  never swapped, which no drawable throttles **(inference)**. Under that
  load the GPU is the bottleneck, so *Q* grows until another wait stops it.
- **The one-call-old buffer was worse than a direct read.** The Vision
  readback runs once per Vision request, not once per frame. Each call
  packed into the buffer and then read the pack from the call before. When
  calls come faster than the queue drains, the previous pack is still
  queued (*L* < *Q*), so the read waits anyway. It also adds a commit and a
  second wait per call, and reuses one buffer the GPU may still be writing
  **(inference)**. A buffer read helps only when *L* exceeds the deepest *Q*
  the frame reaches.
- **A ring of three textures did nothing** for the upload: the wait was the
  client-memory copy's, not a texture in flight, so more textures did not
  remove it.

What follows for the rules: **no fixed lag is safe while *Q* is unbounded.**
Either bound *Q* (pace offscreen work, or one fence a frame that the CPU
waits on only when it is several frames ahead), or read a result only once
a non-blocking check says it is ready (`glClientWaitSync` with a 0 timeout on
a fence placed after the pack: ARB_sync, GL 3.2 core, which macOS's 4.1
context has). moderngl 5.12 does not expose fences; a small ctypes binding
to `glFenceSync` / `glClientWaitSync` is the proper tool (DEBT
`pass-timer-reads-at-lag-3`, decision D1).

### 1.4 Unified memory: what it changes and what it doesn't

Apple GPUs share system memory with the CPU; `MTLStorageModeShared` is the
default for buffers and textures on Apple silicon [S11, S12].

- **It changes** the cost of a copy: a pack into a buffer and the CPU's read
  of it move no data over a bus. The 0.13 ms buffer-fed upload is mostly
  this.
- **It does not change** ordering. The CPU may read a shared resource only
  after the GPU's commands on it have completed, and Apple says so:
  ensure changes "complete before accessing that resource on the other
  processor" [S11]. So a readback still waits for the queue. Unified memory
  makes the copy free, not the wait.
- **It does not change** GL's semantics. A `glTexSubImage2D` from a pointer
  must still copy (the pointer is the app's and may change after the call
  returns), and the copy must still be ordered behind queued reads of the
  texture. `APPLE_client_storage` with `APPLE_texture_range` lets the driver
  read the app's memory directly (DMA) [S2], but it is not reachable through
  moderngl and is not needed once uploads go through a buffer.

### 1.5 Where the frame thread waits for something other than the GPU

| Wait | Where in Hyperspace | How it shows |
|---|---|---|
| **The GIL** | a worker running Python while the frame thread wants it: the frame thread waits up to the switch interval (5 ms) at each hand-over, and longer if the worker is in a C call that keeps the GIL | the frame thread blocked in `take_gil` in `sample`; hitchtrace dumps at a line of plain Python |
| **Locks** | the control server's queues, the analyzer pool, the media channels' latest-frame slots | a `psynch_cvwait` / `mutexwait` with no GL call above it (`probe sample`'s `cond_wait`) |
| **File I/O** | `os.stat` from the hot reloader's poll (`hotreload.HotReloader.poll`, seen in the Linux trace below), the display and surface lists' looks; a save | `stat64` in `probe sample` (2–5 % on the Mac) |
| **Allocation and GC** | a cyclic collection; a large `np.empty` or texture allocation in a frame | hitchtrace's GC log (about 0 ms on the Mac: ruled out) |
| **The window system** | `glfw.poll_events`, window and monitor attribute reads (`get_monitor_pos` from `hotplug`, `get_key`), `make_context_current` | dumps inside `glfw/__init__.py` |
| **Compilation** | a shader linked, a pipeline built, a texture or a font atlas built on first use | the warm-up (§2), each first use of an effect |

### 1.6 Sources

- [S1] Apple, *OpenGL Programming Guide for Mac*, "OpenGL Application Design Strategies": "Avoid Synchronizing and Flushing Operations", "Use Fences for Finer-Grained Synchronization", "Use Double Buffering to Avoid Resource Conflicts". developer.apple.com/library/archive/documentation/GraphicsImaging/Conceptual/OpenGL-MacProgGuide/opengl_designstrategies/opengl_designstrategies.html
- [S2] Same guide, "Best Practices for Working with Texture Data" (PBO readback and upload; `APPLE_client_storage`, `APPLE_texture_range`; double buffering texture data). …/opengl_texturedata/opengl_texturedata.html
- [S3] Same guide, "Best Practices for Working with Vertex Data": "When your application maps a buffer or attempts to modify it, OpenGL may block until previous drawing commands have completed." …/opengl_vertexdata/opengl_vertexdata.html
- [S4] Apple, *Metal Best Practices Guide*, "Drawables" (no drawable free blocks the caller until the next refresh; don't wait on a command buffer) and "Triple Buffering". developer.apple.com/library/archive/documentation/3DDrawing/Conceptual/MTLBestPracticesGuide/
- [S5] Apple, `CAMetalLayer.maximumDrawableCount`: 2 or 3, default 3. developer.apple.com/documentation/quartzcore/cametallayer/maximumdrawablecount
- [S6] Apple, `MTLCommandBuffer.waitUntilCompleted()`; `CAMetalLayer.nextDrawable()`.
- [S7] Apple, "Tailor your apps for Apple GPUs and tile-based deferred rendering". developer.apple.com/documentation/metal/tailor-your-apps-for-apple-gpus-and-tile-based-deferred-rendering
- [S8] Apple, *Metal Best Practices Guide*, "Load and Store Actions".
- [S9] A GL capability dump from an M1 Mac: "Version: 4.1 Metal - 71.0.7". gist.github.com/teki/f7930067af35d5890294a1663ba82dc8 (that the layer runs on Metal is an inference from the version string)
- [S10] A. Rosenzweig, "Clip control on the Apple GPU" (Asahi GPU part 6): "Apple's OpenGL-to-Metal translator". rosenzweig.io/blog/asahi-gpu-part-6.html (read as a search excerpt; the host was not reachable from here)
- [S11] Apple, `MTLStorageMode.shared`. developer.apple.com/documentation/metal/mtlstoragemode/shared
- [S12] Apple, "Choosing a resource storage mode for Apple GPUs": "a unified memory model in which the CPU and the GPU share system memory".
- [S13] Apple, "Sampling GPU data into counter sample buffers": Apple silicon samples counters only at stage boundaries, not between draws. developer.apple.com/documentation/metal/sampling-gpu-data-into-counter-sample-buffers
- [S14] Mozilla bug 1714480, "GPU timer queries on macOS causes large janks"; ANGLE skips its timer-query tests on Apple-silicon desktop GL (`TimerQueriesTest.cpp`). Read as search excerpts.
- [S15] Python, `faulthandler.dump_traceback_later` runs on a watchdog thread (docs.python.org/3/library/faulthandler.html); that thread dumps without the GIL (`Modules/faulthandler.c`, `faulthandler_thread`).

## 2. A taxonomy of hitches, with every known one placed

| Class | What it is | Known instances | State |
|---|---|---|---|
| **G1 readback** | a read of GPU pixels into client memory on the frame thread | the field thumbnail's range (`fx.FxChain.field_range`), fixed by reading 8 frames late (#840); `masks.MaskPasses.readback` (Vision's and segmentation's picture; the buffer route was tried and was worse); `dreamhook` (`gl.fbo.read_into(host array)`) | DEBT `mask-readback-on-the-frame`, `dream-picture-round-trip` |
| **G2 upload from memory** | a texture written from client memory | a camera or video frame, fixed through a buffer (#838); the dream's result (`dreamhook`, `gl.result.write`); the Mandelbrot reference orbit (`mandel.RefOrbit`); a channel's preview (`media_tex.MediaTextures.preview`); the segment mask (`graph`'s segment node, 0.03 ms measured: fine at its size) | DEBT `uploads-from-memory` |
| **G3 late read too early** | a pack into a buffer read before the queue has drained past it | NDI out (`media.publish`, one frame late), the recorder (`media.record`, one frame late), `outputs.Snapshot` (thumbnails and previews, one frame late), the render graph's GPU timer (3 frames), the Mandelbrot skip gate's samples query (`SKIP_LAG` 3 passes), the faces' id counts (`render`'s id ring, `FACE_ID_LAG` 2 fills) | DEBT `pass-timer-reads-at-lag-3`, `late-reads-at-a-fixed-lag` |
| **G4 queue depth** | the GPU's queue running further ahead than the drawables allow, which lengthens every G1 and G3 wait | `flow/flow-obstacle`: GPU passes about 4 ms by the timer, yet draw calls block in `graph._field_of` with the queue full | DEBT `gpu-queue-unbounded`; §5 H1–H4 |
| **G5 context switch / share** | a switch between shared contexts, or a publish across them | Syphon's publisher (raised on every publish in plan 112), NDI, the panel's context | not measured |
| **C1 frame-thread CPU over budget** | Python work in a slot past its budget | the control server's slot (E1: p99 4.73 ms against 2 ms); GRAPH's build after an edit (E7: route 5.60 ms against 3) | DEBT `control-slot-over-budget`, `graph-built-whole-on-a-shape-change` |
| **C2 periodic work** | a job every N frames that is cheap on average and long once | `FIELD_RANGE_EVERY` (30 frames) before #840; `DeviceRegistry.watch` (30 frames); the media resolver (1 s) | — |
| **W1 warm-up** | the first use of a shader, a pipeline, an atlas or a model | the first 20 s at 5–10 fps with half-second hangs; about one 250 ms hang per patch load | DEBT `warm-up-hangs` |
| **T1 GIL and locks** | a worker holding the GIL or a lock the frame needs | none proven: the segment worker is 87 % idle on flow-obstacle | — |
| **T2 file I/O** | a `stat`, open or write on the frame thread | `os.stat` 2–5 % on the Mac, caller unknown; the hot reloader's poll stats every watched module (seen on Linux) | DEBT `stat-on-the-frame-thread` |
| **O observability** | a hitch the tools cannot see | `kill -USR1` writes nothing in engine mode; the stall log keeps only stalls of 2 s or more; `probe sample --thread main` found no thread, because the main thread is named `Hyperspace` (fixed in the hitchtrace PR) | DEBT `stall-log-blind-below-two-seconds` |
| **L launch** | a plain `hyperspace` launch replaces the engine `hyperspace engine start` made | — | DEBT `plain-launch-replaces-the-engine` |

## 3. The frame thread's contract

ARCHITECTURE §2 holds the rules as they stand; this is their full form.

### 3.1 Calls never made on the frame thread in a running frame

| Never | Instead | Its cost on the frame thread |
|---|---|---|
| `fbo.read()`, `fbo.read_into(array)`, `tex.read()`, `tex.read_into(array)` | pack into a buffer (`fbo.read_into(buf)`, `tex.read_into(buf)`), and read the buffer once it is ready (a fence that tests ready; until fences exist, at least `READ_LAG` = 8 frames later, the lag that cleared the wait on the Mac) | the pack: about 0.1 ms; the late read: a memcpy |
| `tex.write(bytes or array)` | orphan a buffer, `buf.write(data)`, `tex.write(buf)` (#838's pattern, `media_tex`) | 0.13 ms for 1280 × 720 |
| `buf.read()` or `read_into` of a buffer packed fewer than `READ_LAG` frames ago | read later, or after a fence says it is ready | — |
| `ctx.finish()` | nothing waits for the whole queue in a frame | — |
| `q.elapsed`, `q.samples` fewer than `READ_LAG` frames after the query ended | read later, or skip the read while the result is not ready | — |
| writing a buffer or texture a queued command still reads | orphan first, or a ring of N whose slot is fenced | — |

A blocking call is allowed **outside a running frame**: during warm-up
(before the first presented frame, or while a load screen is up), in a tool
or test (`render_offscreen`, the golden rig), and in a worker's own context
on its own thread.

### 3.2 Budgets per stage

Proposed (decision D2). The show runs at 60 Hz (16.7 ms); the built-in
screen's 120 Hz is not the show's rate. Each budget is frame-thread CPU time,
p99 over a 60 s run, on the show Mac, with the patch in the show:

| Stage | `app.frame` step | Budget p99 | Measured |
|---|---|---|---|
| Keys, clock, reload poll | 0–1 | 0.3 ms | — |
| The scene-setter slot, devices alone | 2 | 1.0 ms | — |
| The clients' slot (the control server: serve and land) | 2 | 2.0 ms (E1's line); a hard stop at `surface.device.BUDGET_MS` (4 ms) | 4.73 ms with 2 clients: over |
| The pass: modulate, apply, sinks, the world | 3–13a | 1.5 ms | — |
| The render graph, recorded (CPU) | 14 | 5.0 ms, with **no waiting GL call** | — |
| The render graph, on the GPU | 14 | 10 ms at 60 Hz (the GPU's own lane, in parallel with the CPU) | 3–4 ms by `PassTimer` on flow-obstacle (see H1: the timer may be wrong) |
| The panel (imgui draw and render) | 15 | 4.0 ms; GRAPH's build after an edit ≤ 3 ms, its send ≤ 4 ms (E7, E8) | route edit 5.60 ms: over |
| The swap | — | whatever is left: the wait that is wanted | — |

CPU stages total 13.8 ms, which leaves about 3 ms for the swap's jitter at
60 Hz. A single frame over 25 ms counts as a hitch whatever its stage.

### 3.3 Where blocking work goes

- **A worker** for anything that decodes, scans, encodes, writes a file or
  runs a model (DECISIONS: nothing decodes, resizes, scans or blocks on the
  frame thread). It hands its result over in a slot the frame thread reads
  without a lock held for long.
- **A later frame** for anything that reads the GPU: the pack now, the read
  when ready (§3.1).
- **Warm-up** for anything that compiles or builds once: shaders and
  pipelines at patch load, behind the load, never at first draw (DEBT
  `warm-up-hangs`).
- **Amortised** for periodic work: spread a job that runs every N frames over
  the N frames, or give it its own budget and a stage in the telemetry.

### 3.4 How a feature declares its cost

A PR that adds a pass, a reader, an upload or a worker says in its
description:

1. **The stage** it runs in (§3.2) and its CPU cost there, measured on Linux
   with the timer it adds or a tool's.
2. **Its GL calls that wait: none**, shown by a test under `glguard`
   (`glguard.watching()` around the pass for N frames, asserting
   `of_package(g.sites()) == {}`), or the entry it adds to
   `tools/glguard_allow.json` with the DEBT entry it stands on.
3. **Its GPU cost**: its node's line in `hyperspace probe passes`.
4. **The Mac check** (§4.4) if it touches the GPU's queue: the command, and
   the before / after numbers, in the PR.

## 4. Tools that enforce it before the Mac

### 4.1 The frame-thread guard (built: `hyperspace/glguard.py`)

Platform-independent. `glguard.install(thread)` wraps moderngl's calls of the
five waiting kinds (`readback`, `upload`, `buffer_read`, `finish`, `query`)
on their classes and records each call made on one thread as (kind, site),
the site being ``module:qualname`` of the first caller outside moderngl. The
forms that do not wait (a pack into a buffer, an upload from one) are not
recorded. `timed=True` also keeps each call's duration: on the Mac, that is
the wait. Uninstalled, nothing is patched, so it costs nothing; installed,
a call on another thread pays one ident compare, and a recorded call pays a
walk of its stack (microseconds; the calls it records are a few a frame).

`tests/render/test_frame_thread_calls.py` draws every golden fixture through
the real renderer under the guard and holds the sites the package makes to
`tools/glguard_allow.json`. That list only shrinks. A new site fails the
test, and an entry needs a DEBT entry to stand on (a test checks the slug).
An entry whose site no fixture makes any more fails too, so a fix takes its
entry out. Mesa does not wait the way the Mac does, but the calls are the
same calls, so the test holds on Linux what matters on the Mac. Today the one
site is the render graph's GPU timer.

**Next**, not built here:

- **A scenario per open site.** The fixtures don't reach masks, the dream,
  NDI, the recorder or the Mandelbrot path. Add a fixture or a small rig for
  each as its DEBT entry is worked, so each fix is held by the test.
- **`buffer_write`**, a sixth kind for a buffer written while a queued
  command may read it (written in an earlier frame, not orphaned since).
  Its first count would be large (every per-frame vertex and uniform
  buffer), so it is decision D4.
- **A debug-run switch** (`HYPERSPACE_GLGUARD=1`) that installs the guard on
  the frame thread in a real run and adds its counts to `probe state`. Until
  then, hitchtrace's `--guard` does this for a traced run.

### 4.2 `tools/hitchtrace.py` (built)

The assets script, promoted. One command on the Mac:

    .venv/bin/python tools/hitchtrace.py --load flow/flow-obstacle --ms 25 --seconds 60 --guard

It runs the engine in its own process. It re-arms
`faulthandler.dump_traceback_later(ms)` at each `glfw.poll_events`, so a
frame that runs past `ms` dumps every thread's stack from faulthandler's C
thread, with no GIL needed [S15]. It records every frame's time and the GC
pauses, loads the patch through `hyperspace load` once the engine answers,
waits `--warmup` seconds (or records from the first frame with
`--from-start`), and quits as Ctrl-C does. It then writes `frames.json`,
`stacks.txt` and a summary under
`docs/plans/assets/113-frame-time/runs/<time>/` (`--out` names another
folder). The summary pairs the k-th dump with the k-th long frame, groups
stacks by their innermost frame and the innermost frames of the package,
and gives each group's count and the ms of the frames it held. With
`--guard`, it adds every waiting GL call's site with its measured wait, and
how many of each fell in long frames. `--set MOD.NAME=VALUE` changes a
constant before the app starts, and `--no-pass-timer` turns the GPU timer
off, so an A/B needs no edit and no branch. Run here under Xvfb, it found the
hot reloader's `stat` and `hotplug`'s monitor reads on the frame thread.

It is a tool, not an engine flag (decision D3).

### 4.3 Always-on frame telemetry (designed, not built)

Cheap enough for a show, off the GPU's critical path:

- **Stage times.** `app.frame` notes `perf_counter()` at each stage boundary
  of §3.2 into a preallocated array (about 10 float writes a frame, under
  2 µs). `frametimes.FrameTimes` grows a parallel ring of stage rows.
  `probe frames --stages` reads p50 / p99 per stage.
- **GPU time without a wait.** `PassTimer` reads a query only once it is
  ready. With a fence binding, a frame's queries are read when the fence
  placed after them tests signalled with a 0 timeout; until then, at
  `READ_LAG` = 8 frames, or with `GL_QUERY_RESULT_AVAILABLE` checked first
  through a ctypes call moderngl does not expose. A frame whose results are
  not ready is skipped, never waited on. If H1 shows that timer queries
  themselves cost GPU time on this Mac (encoder splits at each query: Apple
  GPUs sample only at stage boundaries [S13]), the timer runs one frame in
  N, or only while SYSTEM or GRAPH's **gpu cost** chip is open.
- **A rolling hitch log.** Any frame over its budget (25 ms by default)
  appends one line to a ring of the last 256 hitches: when, the frame's ms,
  each stage's ms, and the stage over budget. `probe hitches` reads it. No
  file is written on the frame thread; the stall log's writer takes the
  ring at its own pace.
- **The stall log.** It gets `kill -USR1` in engine mode (the handler is
  registered where `app.main` makes the `Watchdog`, which an engine launch
  may skip or a later handler may replace: to be checked on the Mac,
  §5.3), and a second threshold: a frame over 250 ms writes a `hitch` entry
  with every thread's stack, beside the 2 s `stall`.

Each piece is measured on the Mac before it is on by default: a 60 s
`probe frames` with it off and on, on the show's patch, its cost within
0.1 ms p50.

### 4.4 The per-feature perf gate

A PR that adds a pass, a reader or a worker proves its cost in three steps:

1. **Linux, in CI:** a test under `glguard` shows it makes no waiting call
   (or names its allowlist entry and DEBT), plus a budget test of its CPU
   time on llvmpipe with a wide margin.
2. **The guard's scenario** (`test_frame_thread_calls.py`) stays green.
3. **A named Mac check** that the PR's author runs, or leaves for the
   owner's Mac agent:

       .venv/bin/python tools/hitchtrace.py --load <a patch with the feature> --ms 25 --seconds 60 --guard

   and, on `main` without the feature, the same command. The PR gives both
   summaries' p50, p99, frames over 25 ms and the guard's sites. The pass
   line: p99 within 0.5 ms of `main`, and no new site.

## 5. Diagnosis for the open items, for the Mac

Each hypothesis has a command that tests it and what each outcome means. Run
them on the show Mac, on power, on `main` with the hitchtrace PR merged or
checked out, the engine stopped first (`hyperspace engine stop`). Each run
writes a folder under `docs/plans/assets/113-frame-time/runs/`. Commit the
folders and a table of the results in §7 here.

### 5.1 `flow/flow-obstacle`'s base cost (p50 22.7 ms, draw calls blocked in `_field_of`)

The baseline:

    .venv/bin/python tools/hitchtrace.py --load flow/flow-obstacle --ms 25 --seconds 60 --guard --out docs/plans/assets/113-frame-time/runs/flow-base

- **H1. The render graph's GPU timer fills or waits on the queue.**
  `PassTimer` begins and ends a time query around every node, and reads each
  frame's queries 3 frames later, which can block, the same lag that still
  waited for the field range. On Apple GPUs a time query may also split the
  render encoder at every node, adding stores and loads of tile memory
  [S13, S14] (inference).

      .venv/bin/python tools/hitchtrace.py --load flow/flow-obstacle --ms 25 --seconds 60 --guard --no-pass-timer --out docs/plans/assets/113-frame-time/runs/flow-no-timer
      .venv/bin/python tools/hitchtrace.py --load flow/flow-obstacle --ms 25 --seconds 60 --guard --set render.PassTimer.LAG=8 --out docs/plans/assets/113-frame-time/runs/flow-timer-lag8

  If the p50 falls toward 17 ms with the timer off, the timer is the cause
  (the queue fill if `LAG=8` does not help, the read if it does). The
  guard's `query hyperspace.render:PassTimer.end_frame` waits say how much
  of each frame the read takes.
- **H2. Something is drawn that nobody shows.** An output, GRAPH's
  pictures, the atlas or a thumbnail is drawn every frame and never
  presented, so no drawable paces it and the queue grows.

      .venv/bin/python tools/hitchtrace.py --load flow/flow-obstacle --ms 25 --seconds 60 --guard --out docs/plans/assets/113-frame-time/runs/flow-no-panel -- --engine --no-panel
      hyperspace probe passes --top 40 > docs/plans/assets/113-frame-time/runs/flow-passes.json    # during the baseline run, from another terminal

  If the p50 falls with no panel, the panel's pictures fill the queue. In
  `probe passes`, look for nodes whose ms sum to far more than the 4 ms
  first seen.
- **H3. Vision's readback (`masks.MaskPasses.readback`) is the wait.** Its
  `build_mipmaps` and direct `read_into(array)` wait for the whole queue
  each Vision request. The baseline run answers it: in its summary, the
  guard's `readback hyperspace.masks:MaskPasses.readback` line gives each
  wait's ms and how many fell in long frames. If they cover the long frames,
  the fix is a fenced readback (D1). To see the patch without the wait,
  turn Vision's input off on the patch's mask node in the panel during a
  second run, and compare the frame times.
- **H4. Flow's own passes are heavier than the timer says.** The timer's
  stage-boundary sampling may misattribute a tile-based GPU's time [S13].
  Xcode's Metal System Trace (Instruments, "Metal System Trace" template,
  attached to the engine's pid for 10 s) gives the GPU's true busy time per
  command buffer:

      xcrun xctrace record --template 'Metal System Trace' --attach $(pgrep -x Hyperspace) --time-limit 10s --output docs/plans/assets/113-frame-time/runs/flow.trace

  If the GPU is busy more than 14 ms of each 16.7 ms, the patch is GPU-bound
  and the fix is in its passes, not in waits.

### 5.2 Warm-up (the first 20 s at 5–10 fps; 250 ms per patch load)

    .venv/bin/python tools/hitchtrace.py --from-start --seconds 40 --ms 100 --guard --out docs/plans/assets/113-frame-time/runs/warmup
    .venv/bin/python tools/hitchtrace.py --load flow/flow-obstacle --seconds 30 --ms 100 --guard --out docs/plans/assets/113-frame-time/runs/load

(for the load, load another patch from the panel 10 s in, then the first
again).

- **H5. Shaders compile at first draw.** Dumps inside `ctx.program` or
  `vertex_array`, or a first `render` of a node, that last 50–500 ms: Apple's
  GL compiles a Metal pipeline at first use of a state combination. The fix
  is warming each patch's programs and a draw of each node to a 1 × 1
  target at load.
- **H6. Models and devices open on the frame thread.** Dumps in a device's
  `open`, a Vision or CoreML model's load, the dream's torch import: move
  them to the device's thread or a worker.
- **H7. Atlases and fonts are built lazily.** Dumps in `imgui_gl`, `fonts`,
  `ui_graph`'s first pictures: build at launch, before the first frame.
- **H8. GC of the start-up's garbage.** hitchtrace's GC log shows
  generation-2 collections over 50 ms in the first seconds: `gc.freeze()`
  after start-up.

### 5.3 The observability gaps

    hyperspace engine start; sleep 20; kill -USR1 $(pgrep -x Hyperspace); tail -40 ~/Hyperspace/stall.log

Nothing written means the handler is not registered in engine mode, or
another handler replaced it. Check with `python -c "import signal;
print(signal.getsignal(signal.SIGUSR1))"` added to the engine's start log;
the fix goes in DEBT `stall-log-blind-below-two-seconds`.

    hyperspace probe sample --seconds 5 > docs/plans/assets/113-frame-time/runs/sample-main.json

This should now find the main thread. Its `os.stat` row's callers name the
`stat` source: if it is `hotreload`, the poll's period is the fix.

### 5.4 The control slot and GRAPH's build

Placed in the model (C1); not worked here. A run with two clients under
hitchtrace with `--ms 8` shows the slot's stacks:

    .venv/bin/python tools/hitchtrace.py --ms 8 --seconds 60 --out docs/plans/assets/113-frame-time/runs/control-two-clients    # with tools/control_cost.py's two clients attached

## 6. Decisions for the owner

**D1. How a late GPU read knows it is ready.**
The problem: a fixed lag (3, 8) is safe only while the queue is shallower
than the lag, and the queue's depth is not bounded (§1.3). moderngl 5.12 has
no fences and no `QUERY_RESULT_AVAILABLE`.
- A. Keep fixed lags: `READ_LAG` = 8 everywhere, one constant.
- B. A small ctypes binding (`glFenceSync`, `glClientWaitSync` with 0
  timeout, `glGetQueryObjectiv(GL_QUERY_RESULT_AVAILABLE)`) in a leaf module,
  used by every late read: read when ready, never wait.
- C. B, plus one fence a frame that the frame thread waits on only when the
  GPU is more than 3 frames behind, which bounds the queue for everything.

Recommended: **B now, C after H1–H2 say whether the queue depth is the
cause.** A leaves the next deep-queue patch to find the next lag by hand.

**D2. The budgets in §3.2.**
The problem: no stage has a written budget but the control slot's, so a PR
cannot say it is within one.
- A. Adopt §3.2 as written, measured at 60 Hz.
- B. Measure the show's patches first with the telemetry (§4.3), then set
  each budget at its measured p99 plus 20 %.

Recommended: **A now as the target, B to correct it** once stage times
exist.

**D3. hitchtrace as a tool or an engine flag.**
The problem: the brief asked for one command on the Mac. A tool is one
command but runs its own engine; an engine flag (`hyperspace engine start
--trace-hitches 25`) would trace the engine the show runs.
- A. The tool only (built).
- B. Also an engine flag, off by default, sharing the tool's code.

Recommended: **A until the show is past**; B is a change to the engine's
start, which the show path should not take now.

**D4. Whether the guard records a buffer written while in flight.**
The problem: an in-flight write may wait (§1.2) but every per-frame vertex
and uniform buffer is one, so the first allowlist would be long.
- A. Leave it out; reads and uploads only.
- B. Record it as a sixth kind with its own allowlist, which only shrinks.

Recommended: **B after H1–H3**, if the Mac shows an in-flight write's wait.

**D5. The GPU timer by default.**
The problem: `PassTimer` runs every frame for SYSTEM and GRAPH's cost
lines, and may cost the frame on this Mac (H1).
- A. Keep it on.
- B. On only while SYSTEM or GRAPH's **gpu cost** chip is open.
- C. On always, one frame in N.

Recommended: **wait for H1.** If the timer costs more than 0.5 ms p50, B.

## 7. Results

None yet: §5's runs are for the owner's Mac agent.
