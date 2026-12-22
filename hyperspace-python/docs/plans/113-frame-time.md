# Plan 113 — frame time: why the show Mac hitches, and the GPU layer that stops it

**A design plan, its first pieces built as draft PRs** (2026-12-19; revised
2026-12-21 on the owner's direction). Nothing merges before the show.

Plan 112's rehearsal and the Mac session after it (#838, #840) found that most
frame hitches on the show Mac are the frame thread **waiting for the GPU**,
inside a GL call that looks cheap. Each was found by hand after it reached the
Mac. This plan writes down the model that explains them (§1) and places every
known hitch in it (§2).

The owner's direction (2026-12-21): "we need a layer between the engine and
the critical calls that have proven to be sharp/unpredictable. If you wish to
say things like 'never call function xyz under conditions abc', we should
codify that somewhere besides the agent instructions. The engine itself should
abstract over the idiosyncrasies of Metal and OpenGL and have a single location
that handles budgeting and dangerous/blocking operations. Additionally, the
in-process panel is going away: the only panels supported from here on are
panels that run in a separate process. If we have a way to force those panels
to defer their GPU calls so as not to block the engine, that would be good
too."

So the rules are code, not prose:

- **§3, the GPU layer** (`hyperspace/gpu/`): the only code that makes a call
  that can wait for the GPU. It offers only the forms that never wait, and it
  owns the frame's budget, the deferred work and the hitch log. Its wall
  (§3.4), a static check and a run-time guard each with an allowlist that
  only shrinks, keeps every such call inside it. §4 says where each rule
  now lives.
- **§5, panels defer**: a panel runs in its own process and slows itself while
  the engine's frame is pressed.

§6 gives the order the remaining call sites move onto the layer, §7 the tools,
§8 the Mac commands for what is open, and §9 the owner's decisions.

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
| **G4 queue depth** | the GPU's queue running further ahead than the drawables allow, which lengthens every G1 and G3 wait | `flow/flow-obstacle`: GPU passes about 4 ms by the timer, yet draw calls block in `graph._field_of` with the queue full | DEBT `gpu-queue-unbounded`; §8.1 H1–H4 |
| **G5 context switch / share** | a switch between shared contexts, or a publish across them | Syphon's publisher (raised on every publish in plan 112), NDI, the panel's context | not measured |
| **C1 frame-thread CPU over budget** | Python work in a slot past its budget | the control server's slot (E1: p99 4.73 ms against 2 ms); GRAPH's build after an edit (E7: route 5.60 ms against 3) | DEBT `control-slot-over-budget`, `graph-built-whole-on-a-shape-change` |
| **C2 periodic work** | a job every N frames that is cheap on average and long once | `FIELD_RANGE_EVERY` (30 frames) before #840; `DeviceRegistry.watch` (30 frames); the media resolver (1 s) | — |
| **W1 warm-up** | the first use of a shader, a pipeline, an atlas or a model | the first 20 s at 5–10 fps with half-second hangs; about one 250 ms hang per patch load | DEBT `warm-up-hangs` |
| **T1 GIL and locks** | a worker holding the GIL or a lock the frame needs | none proven: the segment worker is 87 % idle on flow-obstacle | — |
| **T2 file I/O** | a `stat`, open or write on the frame thread | `os.stat` 2–5 % on the Mac, caller unknown; the hot reloader's poll stats every watched module (seen on Linux) | DEBT `stat-on-the-frame-thread` |
| **O observability** | a hitch the tools cannot see | `kill -USR1` writes nothing in engine mode; the stall log keeps only stalls of 2 s or more; `probe sample --thread main` found no thread, because the main thread is named `Hyperspace` (fixed in the hitchtrace PR) | DEBT `stall-log-blind-below-two-seconds` |
| **L launch** | a plain `hyperspace` launch replaces the engine `hyperspace engine start` made | — | DEBT `plain-launch-replaces-the-engine` |

## 3. The GPU layer

### 3.1 The door

`hyperspace/gpu/` is the one place a GL call that can wait for the GPU is made
(§1.2's table). Everything platform-specific lives there too: which library
holds the fences, what happens where there are none. A Metal backend would
replace the inside of the package, not its callers.

| The engine wants to | It calls | What the layer does | Never |
|---|---|---|---|
| fill a texture from memory | `gpu.upload(ctx, tex, data, buf)` | orphans the staging buffer, writes it, `tex.write(buf)` (0.13 ms against 11 for 1280 × 720) | `tex.write(bytes)` |
| read pixels or a reduction back | `gpu.LateRead(ctx, nbytes, at_least=)`: `pack_framebuffer(fbo, …)` or `pack_texture(tex, …)`, then `take()` on this frame or a later one | packs into its buffer (no wait), places a `Fence`; `take()` returns the bytes once the fence says the GPU has passed it, else None | `fbo.read()`, `read_into(array)`, `buf.read()` of a fresh pack |
| know the GPU has passed a point | `gpu.Fence()`, `done()` | ctypes `glFenceSync` / `glClientWaitSync` with a 0 timeout (the first test flushes); with no binding, done `FALLBACK_FRAMES` (8) frames later | `ctx.finish()` |
| run GPU work that can wait | `Gpu.defer(fn, priority, key)` | runs it in what is left of the frame, highest priority first, the newest of a key only; starved work runs after `STARVE` frames | doing it now |
| read a result at once, in a tool or a test | `gpu.read_waiting(obj)`, `LateRead.read_waiting()` | waits, by name; the guard records it at the caller | — in a running frame |
| account a frame | `Gpu.begin_frame()`, `mark(stage)`, `run_deferred()`, `end_frame()` | each stage's ms, the hitch log, the pressure (§3.2) | — |

A query result (the GPU timer's, the Mandelbrot skip's) is read through a
fence too: a fence placed after a frame's queries is done only once all of
them are, so `q.elapsed` after it does not wait. That is all D1's option B
needed. `GL_QUERY_RESULT_AVAILABLE` would need the query's GL name, which
moderngl 5.12 does not expose.

### 3.2 The frame's budget

`gpu.Stages` keeps each frame's row: the ms of each stage `app.frame` marks,
and the whole frame. The budgets are code constants (`gpu.budget.BUDGETS`),
the starting values D2 proposed, in ms of frame-thread time at 60 Hz:

| Stage | `app.frame` steps | Budget |
|---|---|---|
| `input` | the crossfader, keys, the clock, the reload poll (0–1) | 0.3 |
| `setters` | the devices and the control server's clients (2) | 3.0 (1.0 + 2.0) |
| `pass` | media, macros, undo, modulate, apply, sinks, the world (2–13a) | 1.5 |
| `render` | the render graph, recorded (14) | 5.0 |
| `panel` | a panel drawn in the engine's process (15, and its draw lists) | 4.0 |
| `deferred` | the deferred GPU work, before the swap | 2.0 |
| `swap` | the swaps and the pacer's floor: the wait for the display | none (`IDLE`) |

A frame over `HITCH_MS` (25 ms), or with any stage over its budget, goes into
the hitch log (the last 256 rows: when, the frame's ms, each stage's ms, the
stages over). `hyperspace probe stages` reads the stages' p50, p99 and worst
against their budgets, the newest hitches, the pressure and the deferred
work's counts. **Pressure** is the frame's work (every stage but `swap`)
over the frame's budget, smoothed: 0 idle, 1 a full frame of work.

The budgets are not yet a `machine.json` key. They are the engine's, not one
Mac's, until a Mac measures differently (D2).

A budget is enforced where the layer controls the work: deferred work runs
only in what is left (§3.3). The show path's own stages are measured and
logged, never cut. A stage over budget is a hitch row and a `probe stages`
line, which the perf gate (§7.3) reads.

### 3.3 Deferred GPU work

`gpu.Deferred` holds work nobody misses for a frame or two, with a priority
each: `READBACK` (40), `PREVIEW` (30), `THUMBNAIL` (20), `ATLAS` (10),
`TIMER` (0). Once a frame, before the swap, `Gpu.run_deferred()` runs what
fits in `Stages.left_ms()`, highest priority first and oldest first within
one. Each job's cost is its key's measured ms, smoothed, so a job that does
not fit waits. A job of the same key replaces the one waiting, since only
the newest matters. A job left `STARVE` (120) frames runs whatever the
budget, one a frame, so nothing waits for ever. A job that raises is
counted and dropped. The show's passes and outputs are never deferred work.

No site uses it yet. The first to move (§6) are the GPU timer's reads, the
previews' hue and the patch thumbnails.

### 3.4 The wall

Two checks, each with an allowlist that only shrinks, each entry naming a
DEBT entry:

- **Static, in CI** (`tools/gpu_wall.py check`, held by
  `tests/contracts/test_gpu_wall.py`): every module outside
  `hyperspace/gpu/` and `glguard` is read, in the manner of
  `tools/panel_reach.py`.
  - A site is a call of `read_into`, `read_chunks`, `read_chunks_into` or a
    bare `finish()` anywhere. In a module that names `moderngl`, it is also a
    `read` or `write` call, or a read of `.elapsed` or `.primitives`, unless
    the receiver is a uniform or an imported module.
  - Each site is `module:function:call`.
  - A site that is no GL call is in the tool's `NOT_GL`, with what it is.
  - Every other site must be in `tools/gpu_wall.json` with its DEBT slug.
  - A new site fails, and so does an allowed site no longer found.
- **At run time, in tests** (`glguard`): every golden fixture drawn under the
  guard (`tests/render/test_frame_thread_calls.py`). A waiting call that
  doesn't come through the layer, from a site not in
  `tools/glguard_allow.json`, fails. The layer's own fenced read happens
  inside `glguard.layer()` and isn't recorded. A waiting form the layer
  offers (`read_waiting`) is recorded at its caller. The guard also catches
  what the static reading can't see: a query's `samples`, and a receiver the
  static check missed.

### 3.5 How a feature declares its cost

A PR that adds a pass, a reader, an upload or a worker:

1. makes its GPU calls through the layer: the wall fails otherwise. A site
   that can't yet comes with a DEBT entry and an allowlist line;
2. puts work that can wait into `Gpu.defer` with a priority;
3. says its stage and its CPU ms there, and shows the guard's scenario green;
4. gives the Mac check (§7.3): `probe stages` and hitchtrace before and after.

## 4. Where the rules live now

| Rule | Held by |
|---|---|
| No call that can wait for the GPU outside the layer | `tools/gpu_wall.py` (static), `glguard` (run time), each allowlist only shrinking |
| An upload goes through a buffer | `gpu.upload`, the only upload form the layer offers |
| A readback is read only once the GPU has passed it | `gpu.LateRead.take` (fence, or 8 frames with no binding) |
| Nothing waits for the whole queue | the wall counts `finish()`; the layer offers no finish |
| Deferrable work runs only in what is left of the frame | `gpu.Deferred.run(left_ms)` |
| Each stage has a budget and an over-budget frame is logged | `gpu.budget.BUDGETS`, `Stages.end`, `probe stages` |
| A panel slows while the engine is pressed | `gpu.slowdown`, `media.remote.Pacing` (§5) |
| Platform quirks live in one place | `gpu.fence.LIBS`, `FALLBACK_FRAMES` |

## 5. Panels defer to the engine

From now on a panel runs in a process of its own (another session is
retiring the in-process panel). A panel is a GL client of its own on the
same GPU. Its draws, its picture reads (Syphon, the shared atlas) and its
uploads share the GPU with the engine's.

### 5.1 What macOS offers

| Lever | What it does | Source |
|---|---|---|
| Thread QoS, `setpriority(PRIO_DARWIN_BG)`, `taskpolicy -b` / `-c` | CPU scheduling, disk and network I/O, timers. Nothing public says it touches the GPU | xnu `getpriority.2` ("disk IO is throttled … network IO is throttled"); `taskpolicy.8`; Apple's *Energy Efficiency Guide for Mac Apps*, "Prioritize Work at the Task Level" |
| A process's GPU role | the kernel does hold one (`PRIO_DARWIN_GPU`: deny, background, utility, UI non-focal, UI, UI focal) | xnu `resource_private.h`; setting it needs Apple's private entitlement `com.apple.private.set-gpu-role` (`kern_resource.c:proc_set_gpurole`): not ours to use. Inference: the window server or RunningBoard sets it from focus |
| Metal queue priority | none: `MTLCommandQueueDescriptor` and `MTL4CommandQueueDescriptor` have no priority; `MTLIOPriority` is for asset loading only | Apple's Metal reference |
| CGL / NSOpenGL context priority | none among the context parameters | `NSOpenGLContext.Parameter` |
| App Nap, occlusion | an app using OpenGL never naps, and its windows are not counted for occlusion: the system will not throttle a GL panel for us | *Energy Efficiency Guide*, "App Nap", "Work When Visible" |

So **no public API lowers one process's GPU priority below another's**. The
lever an app has is to do less GPU work itself (inference, from all of the
above).

### 5.2 How a panel defers (built)

- **The engine says how pressed it is.** `engine@pressure` is a fast-feed id
  (`surface.streams.PRESSURE`) whose value is `{"pressure", "hitches"}`,
  rounded to two places, so it is sent only when it moves.
- **The panel reads it each frame.** `ui_client.PanelClient.pressure()`, and
  `panelmain`'s loop sets `Pacing.pressure`.
- **The panel slows.** `Pacing.after()` stretches the panel's frame by
  `gpu.slowdown(pressure)`: 1 below 0.75, rising straight to 4 at 1.1 and
  above, so a pressed engine gets a panel at a quarter of its rate. Every
  GPU call the panel makes per frame (its draws, its picture reads) thins out
  with it.
- **The panel's picture reads already never wait.** They go through
  `media.remote`'s shared-picture path, whose GL calls the wall reads like
  any other.

### 5.3 Next (not built)

- **Shed before slowing.** Under pressure, the panel stops thumbnails,
  atlas reads and preview draws first, then slows.
- **The panel's own GPU layer.** The panel process makes its own `gpu.Gpu`,
  and its deferrable work (thumbnails, atlas reads) runs through its own
  `Deferred` with the engine's pressure as a cap on its budget.
- **Stop drawing when hidden.** Watch the panel window's occlusion
  (`NSWindow.occlusionState`) and draw nothing while it is fully occluded.
  macOS will not do it for a GL window.

### 5.4 Proving it on the Mac

With the show's patch loaded:

    hyperspace engine start --panel process
    .venv/bin/python tools/hitchtrace.py --load flow/flow-obstacle --ms 25 --seconds 60 --out docs/plans/assets/113-frame-time/runs/panel-idle -- --engine --panel process
    # then the same while a person drags GRAPH's canvas and opens the media browser in the panel:
    .venv/bin/python tools/hitchtrace.py --load flow/flow-obstacle --ms 25 --seconds 60 --out docs/plans/assets/113-frame-time/runs/panel-busy -- --engine --panel process
    hyperspace probe stages > docs/plans/assets/113-frame-time/runs/panel-busy-stages.json

The pass line: the engine's frame p99 with the panel busy is within 0.5 ms
of idle, and `probe stages` shows the pressure staying under 0.75. Instruments'
Metal System Trace (`xcrun xctrace record --template 'Metal System Trace' --all-processes --time-limit 10s`)
shows both processes' GPU work on one timeline.

## 6. The call sites, in the order they move

Moved in the first PRs:

1. The field thumbnail's range (`fx.field_range_*`, `render._thumb_gain`):
   `gpu.LateRead`, still asked `FIELD_RANGE_LAG` frames on, but taken only
   once its fence is done.
2. The channels' upload (`media_tex.MediaTextures._upload`): `gpu.upload`.
3. The waiting reads of tools and tests (`render.render_offscreen`,
   `Renderer.pattern_tile`, `fractal_gl.probe`): `gpu.read_waiting`.

Next, each taking its allowlist entries out as it lands:

4. **The GPU timer** (`render.PassTimer`, DEBT `pass-timer-reads-at-lag-3`).
   A `Fence` after each frame's queries, the reads as `Deferred` work at
   `TIMER`. First in line, because H1 may make it the flow patch's cause.
5. **The masks' readback** (`masks.MaskPasses.readback`). A ring of
   `LateRead`s, the worker handed bytes once taken.
6. **NDI out and the recorder** (`media.publish`, `media.record`).
   `LateRead`s in place of their two-buffer rings.
7. **Snapshots and the previews' hue** (`outputs.Snapshot`,
   `PreviewTextures._hue_*`). `LateRead` plus `Deferred` at `THUMBNAIL` and
   `PREVIEW`.
8. **The dream** (`dreamhook`). `LateRead` and `gpu.upload`.
9. **Uploads from memory** (`mandel.Reference`, `media_tex.preview`,
   `graph`'s segment mask). `gpu.upload`.
10. **The face ids and the skip gate** (`render.FaceIds`, `mandel.SkipGate`).
    `LateRead` and a fence.
11. **Buffers written in flight** (`render._upload_posed`, `_rows_into_ibuf`,
    `ghost`, `graph._CloudGL`, `fractal_gl.CellDraw`). A layer form for a
    per-frame vertex buffer (orphan, write), once D4 says it matters.
12. **The queue bound.** One `Fence` a frame in `Gpu.end_frame`, the next
    frame held back only while the GPU is more than N frames behind. Built
    after H1–H2 say what fills the queue (DEBT `gpu-queue-unbounded`).

## 7. Tools

### 7.1 `glguard` (built)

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

**Next**:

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

### 7.2 `tools/hitchtrace.py` (built)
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

### 7.3 The per-feature perf gate

1. **Linux, in CI:** the wall (§3.4) holds, the guard's scenario is green,
   and a test under `glguard.watching()` shows the feature's pass makes no
   waiting call outside the layer.
2. **Linux, its cost:** its stage's ms, from a `gpu.Stages` over a test rig's
   frames, with a wide margin on llvmpipe.
3. **The Mac, named:** the PR's author runs, or leaves for the owner's Mac
   agent,

       .venv/bin/python tools/hitchtrace.py --load <a patch with the feature> --ms 25 --seconds 60 --guard
       hyperspace probe stages

   on the branch and on `main`. The PR gives both: p50, p99, frames over 25 ms,
   the stages over budget, the guard's sites. The pass line: p99 within 0.5 ms
   of `main`, no stage newly over budget, no new site.

## 8. Diagnosis for the open items, for the Mac

Each hypothesis has a command that tests it and what each outcome means. Run
them on the show Mac, on power, on `main` with the hitchtrace PR merged or
checked out, the engine stopped first (`hyperspace engine stop`). Each run
writes a folder under `docs/plans/assets/113-frame-time/runs/`. Commit the
folders and a table of the results in §10 here.

### 8.1 `flow/flow-obstacle`'s base cost (p50 22.7 ms, draw calls blocked in `_field_of`)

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
  the fix is a fenced readback (§6). To see the patch without the wait,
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

### 8.2 Warm-up (the first 20 s at 5–10 fps; 250 ms per patch load)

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

### 8.3 The observability gaps

    hyperspace engine start; sleep 20; kill -USR1 $(pgrep -x Hyperspace); tail -40 ~/Hyperspace/stall.log

Nothing written means the handler is not registered in engine mode, or
another handler replaced it. Check with `python -c "import signal;
print(signal.getsignal(signal.SIGUSR1))"` added to the engine's start log;
the fix goes in DEBT `stall-log-blind-below-two-seconds`.

    hyperspace probe sample --seconds 5 > docs/plans/assets/113-frame-time/runs/sample-main.json

This should now find the main thread. Its `os.stat` row's callers name the
`stat` source: if it is `hotreload`, the poll's period is the fix.

### 8.4 The control slot and GRAPH's build

Placed in the model (C1); not worked here. A run with two clients under
hitchtrace with `--ms 8` shows the slot's stacks:

    .venv/bin/python tools/hitchtrace.py --ms 8 --seconds 60 --out docs/plans/assets/113-frame-time/runs/control-two-clients    # with tools/control_cost.py's two clients attached

## 9. Decisions for the owner

Resolved inside the layer (each recorded in DECISIONS; the owner may overturn):

- **D1, how a late read knows it is ready: B, built.** A ctypes fence in
  `gpu.fence`, `LateRead.take` returning None until it is done; 8 frames
  counted where there is no binding. A query read waits for a fence placed
  after it. C, the queue bound, is §6 step 12, after H1–H2.
- **D3, hitchtrace: a tool.** The engine's own telemetry (`probe stages`)
  answers the always-on part; hitchtrace stays the deep look, run by name.
- **D4, writes in flight: on the wall, as DEBT.** The static wall lists each
  per-frame buffer write outside the layer (DEBT `buffer-writes-in-flight`);
  they move onto a layer form when H1–H3 show such a write waits (§6
  step 11).
- **D5, the GPU timer by default: becomes deferred work.** Its reads move to
  `Deferred` at `TIMER` priority, behind a fence (§6 step 4), so it never
  waits and runs only in what is left of the frame. Whether its queries
  themselves cost the GPU is H1's; if they do, it times one frame in N.

Still the owner's:

**D2. The budgets' values.**
The problem: `gpu.budget.BUDGETS` holds §3.2's starting values, set from the
Linux numbers and plan 112's lines, not from the show Mac.
- A. Keep them as code constants; change them by PR after `probe stages` on
  the Mac.
- B. Make them a `machine.json` key (the Mac's own), the constants the
  default.

Recommended: **A** until two Macs measure differently; a key is a format to
keep (REVIEW: "A saved id or key is part of a file format").

**D6. What a panel sheds first, and how far.**
The problem: a pressed engine now slows a panel process up to four times (§5.2),
which makes the panel feel sluggish exactly when the show is busiest.
- A. Slow only (built): every panel GPU call thins out evenly.
- B. Shed first: stop thumbnails, atlas reads and preview draws above 0.75,
  slow only above 1.0.
- C. B, and the panel's own deferred work under the engine's pressure (§5.3).

Recommended: **B next, C when the panel's pages are on its own layer.**

**D7. Whether the queue bound may hold back a frame.**
The problem: §6 step 12 bounds the GPU's queue by having the frame thread
wait when the GPU is more than N frames behind: a deliberate wait, of at
most one frame, in place of the unbounded ones.
- A. Bound it (N = 3, the drawables).
- B. Don't; let deferred work and late reads absorb a deep queue.

Recommended: **decide after H1–H2.** If the queue is filled by the timer or
by unpresented work, removing that may be enough (B); if not, A.

## 10. Results

None yet: §8's runs are for the owner's Mac agent.
