# Plan 115: a render thread we own, in Rust

**An exploration, nothing in the app changed** (2026-12-23). The owner asked for
"a rendering thread that is completely owned by us", the network given priority "to
both tx/rx info to clients", and rendering "without fear of yielding to another
thread". This plan says how to get there, what it costs, what it does not fix, and
where a full rewrite is the wrong road. A spike (`tools/render_spike/`) tested the
riskiest claim.

It assumes the panel is a Python process of its own (the owner, 2026-12-23; plan
114). So "the engine" below has no imgui in it, and the wire between the two is part
of what must never stall.

Marks: **[M]** measured, here or on the show Mac as said; **[I]** inferred;
**[?]** unknown.

## 0. What the show Mac said (2026-12-23)

The owner chose to measure on the Mac before building (D1, option A). Tables:
[`assets/115-rust-render-core/mac.md`](assets/115-rust-render-core/mac.md).

**The render thread waits: on today's evidence the app does not need it.** One check that
could change this is left, a show with its devices attached.

- **The camera patch runs clean.** Plan 116 ran §12's step 4 with the camera connected and
  the panel in its own process: 6,194 frames in a minute, p99 13.0 ms, worst 22.9, none over
  25 [M, #901]. (The run made for this plan had no camera picture and proves little.)
- **So does nearly all of the library.** Of the 262 patches, 258 held 60 fps on air [M, #901].
- **Four did not**: 37, 49, 54 and 57 fps, the first with frames past 50 ms. Which part of the
  frame is late was not recorded. Profiled since in the cloud, **their cost is drawing, not
  Python**, so a Rust render thread would not speed them up (next section) [M on software
  GL, I for the Mac].
- **The open GIL work this plan leaned on has all landed**: #874, #880, #882, and #900, after
  which the panel no longer waits on a read while it draws. That takes away most of what
  Stage 1's net thread was for.
- **An ordinary worker hardly costs the real engine**: p99 from 14 to 18 ms at 120 Hz [M].
- **The danger is real on the Mac too.** Beside a thread that never rests, today's small
  loop showed a frame every 268 ms and the real engine one every 63 [M]. So the rule "no
  busy Python thread in the engine" is worth a check that enforces it.
- **The Rust thread never stalled**: 24 ms worst beside the same hog [M]. But paced by the
  display it dropped from 120 to 60 Hz whenever any core was busy, even with another
  process's work, where Python's main-thread loop kept 120 [M]. The cause is unknown [?].
  On its own 120 Hz timer it held (p99 10 ms, worst 17) [M], though that times the swaps,
  not what reached the glass. A real build would have to pace itself by a display link.
- **Real-time scheduling showed no gain** [M], but its display-paced runs asked macOS for a
  60 Hz period where 120 was meant (since fixed in the spike). The one run with the right
  period, on the thread's own timer, was no better either (p99 10.9 ms against 10.3). Leave
  it out.
- **The net thread's gain is smaller here.** A read of today's engine takes 3.4 ms at the
  median and 12.5 at p99, against 0.4 and 1.6 [M].

### The four slow patches, profiled in the cloud

Each patch was played by the real engine, with its panel, on 4 cores and software GL. With
every drawing call made to do nothing, what remains is the app's own Python. Three patches
of the same make that held 60 fps on the Mac are the control. Then one knob was turned at a time.

| patch | Mac fps | Python a frame, ms | vertices a frame | what its time goes to |
|---|---|---|---|---|
| `p025` | 37 | 12.2 | **19.6 M** | many small copies of one shape: 96 % of the main thread's samples are its drawing calls. A twentieth of the copies: 1.1 M |
| `p165` | 49 | 7.9 | under 0.01 M | iterations a pixel. At 400 for 2,545: p99 552 → 177 ms, the median hardly moves (143 → 134) |
| `p180` | 54 | 9.9 | 0.07 M | iterations a pixel, in two nodes. At 64 for 1,024: 19 frames drawn where there were 3, twice over |
| `p194` | 57 | 12.9 | 0.35 M | its shape's faces: without them, twice the frames |
| `p163`, `p179`, `p193` (control) | 60 | 7.0, 11.3, 9.0 | 0.2 M at most | |

- **Python does not tell the slow from the healthy** [M]. `p165` and `p163` differ by 1 ms of it.
  `p194` spends 4 ms more than its control, the only one where Python may add something.
- **`p165`'s shape matches the Mac's**: a normal median and a long tail, there 16.7 ms and
  p99 90 [M]. Its cost comes and goes as the picture moves.
- **The fixes are in the drawing** [I]: fewer triangles for a copy that is a few pixels
  across, and one pass for `p025` where its strokes are now drawn twice (colour, then depth);
  a cap on iterations, or fewer lines rendered, when a frame runs late for `p165` and `p180`.
- **What this cannot say**: how many ms each costs the Mac's GPU. Software GL ranks work; it
  does not time a real GPU.

**What is left, in order**

1. **The four slow patches' GPU times**, on the show Mac: each on air, then `hyperspace probe
   stages` and `hyperspace probe passes`. This confirms the table above. It should show the GPU
   times high; if it does not, the table is wrong for the Mac.
2. **Step 5 of §12, with the Kinect, cameras, hands and desk**: who holds the GIL in a show.
   It needs `sudo`, so it is the owner's. A thread other than the main one over about 5 % is
   a finding, and is moved to a process.
3. **A baseline from `tools/bench.py`** on the show Mac. Its *work per frame* shows a loss long
   before a frame is late, and `--ref main` is how any later stage of this plan would
   prove its worth.

**Reopen this plan if** 1 finds low GPU times on the Mac, a show with devices drops frames in Python
on the main thread, or the owner wants the guarantee for its own sake (D1, option B).

## 1. The recommendation

(Written before the Mac's runs, §0.)

**An owned render thread in Rust is the right destination. "Entirely" is not, and it
should not start yet.** Do three cheap things first; the numbers say they may give
most of what you asked for.

What the evidence says:

| | Frame interval beside one Python thread that never rests, p99 | Source |
|---|---|---|
| Today's loop | **665 ms** | spike [M] |
| A render thread owned by Rust | **21 ms** | spike [M] |
| Today's loop, the busy thread moved to another *process* | **22 ms** | spike [M] |
| Today's loop, unchanged, on free-threaded Python 3.14 | **21 ms** | spike [M] |

So the problem is as real as you think, and Rust cures it. Two cheaper changes
cure *that symptom* as well. What only Rust cures is the frame thread's **own** Python:
a rebuild, a save, garbage collection, and the 6–7 ms of Python in each frame of a
heavy patch [M, earlier session].

**The pick, in order**

1. **Now: leave no busy Python thread in the engine's process.** In the running engine
   here, the main thread held the GIL for 64 % of the samples, the shapes' warm-up for
   34 %, and every other thread together for 1 % [M]. #880 has removed the warm-up
   and #882 the frame's file checks and lock-dropping key reads; #874 (imports) is open. Then a check that keeps it so (§11, Stage 0).
2. **Now: one session on the show Mac** (§12), to learn who holds the GIL in a real
   show and what is still late once the above has landed.
3. **Soon: a trial of free-threaded Python** (§10). It is the cheapest road to "no
   thread waits for another", and three of the engine's libraries stand in its way.
4. **Then the Rust render thread, if the gate says so.** The gate: after 1, frames on the
   show Mac are still late, and the cause is Python on the frame thread, not the GPU.
   You may also choose it without the gate, for the guarantee: it is the only option
   where no future Python can make a frame late.

**If it is built, build it like this**

- **A Rust thread inside the engine's process owns the GL context, the output windows'
  swaps and the frame's clock.** Python stops drawing and starts *describing*: it
  compiles the render graph into a **plan** (passes, shaders, sizes, which value feeds
  which uniform) when the patch changes, and publishes **values** 60 times a second.
- **A second Rust thread owns the sockets.** It answers reads from a published snapshot
  and queues commands for Python, in order. The wire protocol does not change.
- **The moving parts of modulation follow the renderer.** Without that, frames stay
  smooth while the *picture* freezes whenever Python is late (§5).
- **Python keeps** the registry, patches, library, undo, devices, Learn, the control
  API's verbs and the building of plans.
- **OpenGL first, Metal later**, behind the same plan. The existing GLSL runs unchanged.

**Why not a full rewrite.** About 26,000 lines of Python make, place or draw the
picture, but only what runs *every frame* can make a frame late. A rewrite holds every
feature back until the end; a plan executor ships one kind of node at a time.

**What none of this fixes.** On the show Mac most hitches found so far are the frame
thread waiting for the *GPU* (plan 113) [M]. A Rust thread making the same GL calls
waits just as long. §6 says what does fix them.

## 2. The picture

```text
TODAY: one Python thread does all of it, in turn, and queues for the GIL
┌─ engine ─────────────────────────────────────────────────────────────────────────────┐
│ main thread: events → devices → clients' commands → modulation → draw (GL) → swap    │
│ other threads: Kinect, Vision, media, savers, watchers …  each takes the GIL         │
└──────────────────────────────────────────────────────────────────────────────────────┘

TARGET
┌─ panel (Python, its own process) ─┐   ┌─ Telephone, CLI, DAW, browser bridge ─┐
└───────────────▲───────────────────┘   └──────────────────▲────────────────────┘
                │        hyperspace.control/1, unchanged   │
┌─ engine ──────┼──────────────────────────────────────────┼───────────────────────────┐
│  RUST   ┌─────┴──────────────────────────────────────────┴─────┐                      │
│         │ net thread: reads answered from the snapshot;        │                      │
│         │ commands stamped, checked, queued in order           │                      │
│         └─────▲───────────────────────────────┬────────────────┘                      │
│               │ snapshot (newest wins)        │ commands (in order, none lost)        │
│  PYTHON ┌─────┴───────────────────────────────▼────────────────┐                      │
│         │ main thread: window events, devices, registry,       │  slow workers in     │
│         │ patches, undo, routing edits, the plan's compiler    │  processes of        │
│         └─────┬───────────────┬────────────────────────────────┘  their own           │
│               │ plan          │ values (newest wins)                                  │
│               │ (on an edit)  │                                                       │
│  RUST   ┌─────▼───────────────▼────────────────┐   ┌───────────────────────────────┐  │
│         │ render thread: clocks and modulation │◀──│ loader thread: shaders built, │  │
│         │ → geometry → passes → present        │   │ textures filled (shared GL)   │  │
│         └──────────────────────────────────────┘   └───────────────────────────────┘  │
└──────────────────────────────────────────────────────────────────────────────────────┘
```

The rule that makes it work: **the render thread takes no lock, calls no Python and
waits for no queue.** Everything reaches it through a "newest wins" mailbox, three
slots exchanged with one atomic swap (`tools/render_spike/native/src/triple.rs`). It
waits for exactly two things: the display, and (bounded, §6) the GPU.

## 3. What the spike measured

A 120-cell (600 points, 1,200 edges) drawn by the app's own shaders, the app's
Kaleidoscope file over it, 640 × 360, paced at 60 Hz by a timer. Four-core Linux cloud
machine, software GL, Xvfb: **trust the comparisons, not the milliseconds.**

- **loop** is the least today's path can be: the real `Renderer` and `Pacer` round one
  shape and one effect, on Python's main thread.
- **carry** is the Rust thread. Python publishes the state at 60 Hz, and the thread
  carries the spin and the effect's clock on from it.

| Load beside the frame | loop: interval ms, p50 / p99 / worst | carry: interval ms, p50 / p99 / worst |
|---|---|---|
| none | 16.6 / 20.8 / 26.0 | 16.7 / 18.7 / 20.8 |
| `worker` | 17.6 / 24.6 / 28.1 | 16.7 / 19.4 / 23.1 |
| `hog` | **553.5 / 664.6 / 664.6** | **16.7 / 21.4 / 29.4** |
| `hold` | 15.0 / **77.6** / 81.5 | 16.6 / 18.8 / 20.9 |
| `stall` | 16.3 / **30.4** / 36.2 | 16.7 / 18.7 / 19.4 |

(Three runs of 5 s each, about 900 frames a cell; `loop` beside `hog` showed only 25.)

How to read the loads: `worker` is a Python thread doing 8 ms of work 30 times a
second: a made-up middle case. `hog` is one that never rests: the worst case, not
something seen in a show. `hold` keeps the GIL for 60 ms twice a second, as a native
library's first import does. `stall` is 12 ms of Python on the frame's own thread twice a
second, as a GRAPH rebuild is.

What this says [M]:

- **The Rust thread did not notice any Python load.** One frame of 4,508 ran longer than
  one and a half periods, across all five loads.
- **A hog is ruinous to today's loop, not merely costly.** Each time the frame calls
  something that lets the GIL go, it waits up to 5 ms to get it back. 553 ms is about 110
  such waits in one frame [I].
- **A middling worker costs this small loop little** (1 ms at the median), **and the real
  engine more** (next table), because its frame has more places to wait.
- **The same frame costs less.** 2.2 ms of CPU against 5.4. Some of that is work the
  spike leaves out (the graph's walk, GPU timers).

**The real engine, the same way.** `app.main` with no panel, a library patch
(`distort-wave-ripple`), a 320 × 180 window, a client reading. It does not reach 60 fps on
this machine, so only the comparison counts [M]:

| | Frame interval ms, p50 / p99 / worst |
|---|---|
| the shapes' warm-up left out, as #880 does | 24.2 / 31.1 / 32.7 |
| with the warm-up thread, as `main` was before #880 | 31.5 / **187.2** / 609.7 |
| no warm-up, `worker` beside it | 31.8 / 43.0 / 50.1 |
| no warm-up, `hog` beside it | **1,509** / 1,691 / 1,691 |

The second line is the strongest argument for the cheap fixes. One thread, removed since,
was most of what this engine suffered from the GIL in its first half minute.

**The same picture [M].** Rust and today's `Renderer` were given the same state and
their windows read back: on five shapes, no pixel differed by more than 1/255, and at
most 0.023 % of pixels differed at all (`tools/render_spike/compare.py`). The GLSL was the app's, byte for byte. The two
are not *identical*, which matters for the goldens (D4).

**Two costs of splitting the frame from Python** [M]:

- **A knob reaches the screen about 9 ms later.** With no load, the params on screen were
  24 ms old when shown, against 14 in today's loop, because two 60 Hz clocks now run side
  by side. The fix is for the render thread to wake Python's tick at a set point in its
  own frame, so values land just before they are drawn.
- **A crowded machine still hurts.** With eight busy processes on four cores, the loop's
  p99 was 78 ms and the Rust thread's 49; on a real-time schedule, 37. Owning a thread
  frees it from the GIL, not from other programs.

**What the spike does not show.** (The Mac's numbers are §0's.) One shape and
one effect, no media, no hands, no second output. Its Rust is about 750 lines that
know one scene, not an executor of plans.

## 4. The boundary, and how a frame crosses it

| Moves to Rust | Stays in Python |
|---|---|
| GL contexts, framebuffers, textures, programs | which nodes exist, how they are wired, refusals in words |
| walking the compiled plan each frame | building the plan (`graph.py`'s build half, port rules, sizes) |
| effect passes and their uniforms | the effect files' `@param` parsing (`fx.parse`) |
| the per-frame half of geometry: turn, project, sort, vertices; fractal cells; copies | the shape catalog and its build (`geometry.geom`, #880's store) |
| presenting, pacing, surfaces' warp, fades, dim | window creation and OS events (main thread, §7) |
| readbacks and uploads (the GPU layer's rules, §6) | what to do with the bytes (Vision, segmentation, thumbnails' files) |
| spins, effect clocks, then the modulation pass (§5) | the registry's bases, ranges, tapers, undo, saving |
| the poses' integration (`world.World.step`), late, if at all | grips, puppets, the world's rules |

**Three crossings, three shapes:**

| What | How | If Python is late |
|---|---|---|
| **Values**: params after `apply`, poses, lanes. A few KB of plain numbers at fixed offsets | "newest wins" mailbox, once per Python tick | the last values stay; motion is carried on from its rate |
| **Plan**: passes, targets, programs by id, uniform → value offset | built on an edit; its shaders compiled and textures made by the loader thread first; swapped in whole between two frames | the old plan keeps drawing. A patch load no longer has to stop the picture |
| **One-shots**: a trigger, a "clear the delay", a screenshot | an in-order queue, drained at a frame's start, each with a time | they land a frame later, never lost |

A values block names the plan it was made for. If the two disagree, the render thread
stays on the pair it has until a matching one arrives, so no frame mixes them.

**When Python is late the frame is still drawn and presented on time.** What it shows
is the subject of §5.

**Hooks.** Four effects have a Python half today: `accumulate`, `flow`, `mandel`,
`dream`. The first three are extra GPU passes, textures kept between frames and a
clock, so a plan can express them once it has "keep this texture" and "repeat this
pass". Mandelbrot's search is already Rust. The dream stays a worker, reading
pictures late and handing results back.

## 5. Does the modulation pass have to move?

**Yes, in the end; not at first.** This is the part that is easy to miss: with only
the drawing in Rust, a late Python gives *perfectly smooth frames of a picture that
has stopped*.

If Python stops for a quarter of a second:

| | Renderer alone moved | + spins and clocks (`carry`, Stage 2) | + LFOs, envelopes, sequencer, routes (Stage 4) |
|---|---|---|---|
| Frame rate | steady | steady | steady |
| The shape's turn, effects' own motion | **freezes, then jumps** | keeps turning | keeps turning |
| LFO sweeps, tempo pulses, envelopes | freeze, then jump | freeze, then jump | keep going |
| Beat-reactive motion | freezes | freezes | keeps going only if audio analysis moves too |
| A performer's knob, pad or hand | felt late | felt late | felt late, unless that device's input is native |
| What the audience sees | a hitch, as today | turning goes on; pulses stick | nothing, unless someone was playing at that moment |

The spike shows both halves [M]. With the GIL held for 60 ms at a time (`hold`), the Rust
thread's frames kept their time and their motion was 9 ms old at the median and 11 at p99. The *params* on those same frames were
19 ms old at the median and 70 at p99: that is what an LFO's sweep would have done.

Why it is feasible: at Stage 4, Python keeps *editing* the routing table and compiles
it (`modgraph.order` already gives a dependency order) into a flat list of steps, and
Rust runs the list each frame. The pass is small when run (about 0.1 ms in a headless
rig, 2–2.6 ms live [M, earlier session]). The risk is not speed but the rules:
`params.py` and `routing.py` are 7,500 lines of exact behaviour. Python's version stays
as the oracle, as `mandel.py` does beside `hs_mandel`.

Python-side readers (sinks, undo, the panel's values) then read back what the render
thread landed, one tick later than now.

## 6. The GPU waits, which Rust alone does not fix

Plan 113 [M, show Mac]: an upload from memory waited 11 ms, a readback up to 130 ms,
because OpenGL over Metal finishes everything queued before answering. The fixes are
rules, and mostly exist (`hyperspace/gpu/`). What an owned thread adds:

| Wait | Today's rule | What the Rust core adds |
|---|---|---|
| Upload from memory | through a staging buffer | done by the loader thread, on its own context; the render thread takes the texture once its fence has passed [?: the price of a shared context on this Mac] |
| Readback | read when its fence says so | the same, and *no other form exists* in the core's interface |
| Queue too deep | nothing bounds it (DEBT `gpu-queue-unbounded`) | one fence a frame; the thread starts a frame only when fewer than N are unfinished, so the wait falls in one known place |
| Shader and pipeline first use | in the frame (DEBT `warm-up-hangs`) | the loader thread builds and draws once off screen before the plan is swapped in |
| Work nobody presents (thumbnails, previews) | in what is left of the frame | the same, dropped first when a frame is pressed |
| The GPU is simply too slow for the patch | — | nothing: the frame is late in any language. Lower the render cap |

Unexplained and important: on `flow/flow-obstacle` the passes total 4 ms, yet frames
take 22.7 ms at the median [M, plan 113]. Until that has a cause, no one should
promise that a new renderer runs that patch at 60.

**Which graphics API**

| | OpenGL kept | wgpu | Metal directly |
|---|---|---|---|
| The GLSL effects and patterns | run unchanged [M, spike] | its GLSL reader takes 440+ in Vulkan's dialect only; ours is 330, so every file is translated or rewritten | translated at load (GLSL → SPIR-V → Metal), or rewritten |
| Goldens | within 1/255, here and on the M3 Max [M] | all re-recorded | all re-recorded |
| Syphon | as now | through its Metal layer [I] | Syphon's Metal server |
| NDI, recording | as now | readbacks redone | readbacks redone; shared memory, no copy |
| Float textures | as now | optional features, to check on the M3 [?] | full control |
| Shader hot reload | as now | translation at each save | translation at each save |
| The GPU waits | rules and fences; the queue's behaviour stays Apple's secret | mostly explicit | fully explicit: command buffers, completion callbacks, drawables |
| Future | deprecated by Apple since 2018, still shipped | maintained by others, moves fast | Apple's own |

**Pick: OpenGL for the move, then Metal as a second backend of the same plan** if
Stage 0 or 2 shows waits our rules cannot remove. wgpu buys portability the show does
not need, and costs the shaders and control over the queue, which is what we want
most.

## 7. Thread, process, or Rust as the host

| | Rust thread in the engine's process (**pick**) | Rust process owns the windows, Python its client | Rust program embeds Python |
|---|---|---|---|
| Free of the GIL | yes [M] | yes | yes |
| Publishing values | a memory write, about a microsecond | shared memory, similar | a memory write |
| Pictures made in Python (video, Kinect, Vision, dream) | same process: pointers, shared textures | every one crosses by IOSurface or shared memory | same process |
| Python crashes, or is restarted | the picture dies with it | **the picture goes on** | dies with it |
| Rust or the GL driver crashes | takes Python with it (as moderngl does now) | Python survives and restarts it | takes Python with it |
| macOS: windows and events on the main thread | Python keeps the main thread and pumps events; GL and swaps on ours | Rust's main thread has both: the cleanest | Rust's main thread; Python on another, which some libraries dislike [?] |
| Moving one node at a time | yes: a patch not yet covered uses today's renderer | hard: two renderers in two processes | yes |
| Launch, tests, tools, `uv run` | unchanged | two programs to start and keep in step | all change |

**Pick the thread, and shape its interface so that it can become the process.** The
core takes only flat bytes (plan, values, queues) and picture handles, never a Python
object. Later the same bytes can sit in shared memory. The process's one real
advantage, a picture that outlives a Python crash, is worth having, but it cannot be
reached in small steps from today's code.

Two macOS cautions for the thread:

- **Resizing.** AppKit updates a GL context from the main thread when its window
  resizes or changes display, while our thread draws with it. The core must take
  Apple's context lock round a frame, or make the update itself. The spike's window
  cannot be resized; this needs its own check on the Mac.
- **A stalled main thread** still means a window that ignores clicks and drags, and
  macOS's spinning cursor after a few seconds. The picture goes on.

## 8. The network

**Today [M].** The engine's sockets are read once a frame by the frame thread, so an
answer waits for the frame: a batch's round trip was 21 ms on the show Mac, and the
slot cost it 4.7 ms at p99 with two clients. The panel process's failing check (#877)
is the same fact from the other side: each blocking read takes 16–19 ms, about one
engine frame, and five or six in one panel frame make its 100 ms stalls.

The spike measured both ends on one machine [M]: a client in its own process asking one
panel read 60 times a second.

| | today's engine: read ms, p50 / p99 | Rust net thread: read ms, p50 / p99 |
|---|---|---|
| no load | 24.2 / 30.0 | 0.5 / 3.2 |
| `worker` | 32.2 / 47.1 | 0.6 / 1.2 |
| `hog` | 1,645 / 1,894 | 0.5 / 4.9 |

The engine's read times are its frame times (24.2 and 31.8 ms a frame at the median):
a read waits for one frame. The spike answers one small read from a small snapshot,
with no sessions or tokens. The real one does more, though none of it waits for a
frame.

**Receiving and answering in Rust**

- One **net thread** owns the ROUTER, PUB, XPUB and PULL sockets (libzmq, as pyzmq
  bundles). It decodes, checks sessions and tokens, and answers `ping`, `hello`'s
  refusals and every read the snapshot holds.
- **The snapshot is made of what clients are asking for.** Python keeps the set of
  reads asked lately, refreshes them within a budget each tick, and publishes their
  encoded answers with the tick they belong to. A read not in it goes to Python as
  now, joins the set, and is answered from the next tick on. So the *first* ask still
  costs a frame; repeats and lapsed ones do not.
- **What this cannot do** is make a new answer without Python. GRAPH's view is still
  built in Python after an edit (5–10 ms). That is harmless once no frame waits for
  it.

**Commands against frames**

1. The net thread stamps each command as it arrives and queues it: in order for each
   client, clients taking turns, as `ClientsDevice` does now.
2. Python lands them in its scene-setter slot, whole or refused whole. One writer,
   one undo step, one order. Nothing in the control API's rules changes.
3. The values that result are published with a tick number, and the frame that first
   shows them is known. The reply may carry both, as added fields.
4. A command never writes to the renderer directly, or the screen and the registry
   could disagree.

So a *read* no longer waits for anything, and a *command* still waits for Python's
tick. If Python is hogged, commands land late. Only removing the hog fixes that.

**Backpressure.** Each peer's queue has a limit. Feeds keep the newest value only.
Events are never dropped silently: a gap in `seq` makes the client read a snapshot, as
now. A full or dead peer is dropped from, never waited on. A client that floods is
refused at the net thread and costs Python nothing.

**The browser bridge** stays a Python process: it is a client, and it is not in the
engine. If it proves slow, its WebSocket can move into the net thread, speaking the
same messages.

**Priorities on macOS**

| Thread | Schedule | Why |
|---|---|---|
| render | user-interactive QoS first; a time-constraint (real-time) policy only if Stage 0 shows it helps | real-time is a promise of a few ms of CPU a period; a thread that overruns it is demoted, and the GL driver's own threads do not get it [I] |
| audio callback | real-time, as CoreAudio makes it | stays above everything |
| net | user-initiated, below render | an answer 1 ms later harms nobody; a frame does |
| loader | utility | |
| Python | default | |

Measured on Linux only, on the crowded machine above: real-time took p99 from 49 to 37 ms.
macOS schedules differently, so §12 asks again there.

**Compatibility.** `hyperspace.control/1` stays: same sockets, JSON, tokens and
sequence numbers. There is no reason strong enough to break it.

## 9. What gets harder

- **Live-coding the renderer.** Today a saved `render.py` or `graph.py` lands in the
  running app. Moved code will not: it is a Rust build and an engine restart. **GLSL
  hot reload stays**, and improves, because the loader thread compiles and a bad
  shader never touches a frame. Python that builds plans still reloads live.
- **Two renderers for a while.** Every change to a covered node is made twice until
  Python's is retired. This is the main running cost, and the reason to cover whole
  node kinds quickly and never leave Stage 3 half done.
- **Goldens.** 64 frames compared byte for byte, on the M3 Max only. Rust's differ in
  a last bit here and there [M], so they need a tolerance or a new recording (D4).
- **Tests.** Tests reach into `Renderer`'s insides (73 files under `tests/render`).
  They have to test a plan ("this patch compiles to these passes") and pictures.
- **Building.** Today's Rust is optional: without it, Python answers. A render core
  cannot be optional for ever. CI should build it for the Mac and Linux and `uv sync`
  fetch it, so the show Mac never needs a compiler.
- **Contributors**, agents included, need Rust for the renderer and Python for the
  rest, and must know which side of the plan a change is on.
- **`moderngl`** goes from the engine at the end; tools that draw with it move to the
  core's Python interface or keep their own context.

## 10. The alternatives

| | Gets | Does not get | Cost |
|---|---|---|---|
| **A. Fix the known GIL offenders** (the open PRs) | today's in-process hog gone [M: the warm-up was the only one here] | a guarantee: the next library that keeps the GIL brings it back | S, under way |
| **B. Busy workers in processes** (the body fit already is one) | the same cure as Rust for a hog [M] | calls that hold the GIL inside the engine; the frame's own Python | S–M each, and few are left |
| **C. Free-threaded Python 3.14** | the same cure for hogs *and* held GILs, with today's code [M] | the frame's own Python; collections still stop every thread [I] | M to try, if three libraries can be replaced or built |
| **D. A native core for the hot path** (this plan) | frames no Python can make late | GPU waits, by itself | L–XL in stages |
| **E. The whole engine in Rust** | D, and one language | nothing further for the frame | XXL; no way back |

**C deserves a real look.** The app's own `Renderer`, unchanged, on Python 3.14's
free-threaded build with the GIL kept off (`PYTHON_GIL=0`) [M]:

| Load | ordinary Python: p50 / p99 / worst, ms | free-threaded |
|---|---|---|
| none | 16.6 / 20.8 / 26.0 | 16.7 / 19.9 / 20.4 |
| `worker` | 17.6 / 24.6 / 28.1 | 16.7 / 21.1 / 22.5 |
| `hog` | 553.5 / 664.6 / 664.6 | **16.7 / 20.8 / 22.6** |
| `hold` | 15.0 / 77.6 / 81.5 | **16.6 / 20.6 / 22.2** |
| `stall` | 16.3 / 30.4 / 36.2 | 16.4 / 28.9 / 32.6 |

`stall` is not cured, as expected: that Python is the frame's own. What stands in the
way:

- **Libraries**, read from PyPI on 2026-12-23 [M]. `moderngl`, `numpy`, `pyobjc`,
  `pyzmq`, `torch`, `mlx`, `av` and `pillow` publish free-threaded wheels; `glfw`,
  `syphon-python` and `sounddevice` do not depend on the build. **`orjson`,
  `python-rtmidi` and `cyndilib` publish none**, nor does `imgui-bundle`, which only the
  panel needs now that it is its own process and can stay on ordinary Python.
- **A wheel is not a promise.** `moderngl` 5.13's turns the GIL back on when imported,
  as it has not declared itself safe [M]; the run above overrides that, at our risk.
- **Our own code** has about thirty kinds of thread that lean on the GIL to make small
  things atomic. Each needs reading. Failures would be rare and strange.

**The choice: A now (B where something is left), C as a trial, D when the gate or you
say so.** C and D do not exclude each other, and D needs no C.

**What would change my mind**

- *Towards D at once:* the Mac shows late frames whose stacks are Python on the frame
  thread (rebuilds, the pass, `graph.py`), with no GL call and no wait for the GIL.
- *Away from D:* with A landed, the show Mac holds its frames on the set's patches with
  the Kinect and media running. Then D is insurance, to be priced against features.
- *Away from D:* the spike's Rust thread hitches on the Mac as often as Python's loop.
  Then the cause is the GPU or the window server, and Metal comes before Rust.
- *For C over D:* the libraries ship, `moderngl` declares itself safe, and the frame's
  own Python fits its budget.
- *For the separate process:* the Python side crashes in shows. The panel's own process
  has already removed one large cause.

## 11. The stages

Each ships alone, keeps the app performable, and has a switch back. Sizes are
rough: S one or two pull requests, M a handful, L about ten, XL some tens, each with its
checks on the show Mac.

| # | Ships | Size | Way back | Done when |
|---|---|---|---|---|
| **0** | The GIL PRs; a check that names any thread but the main one holding the GIL for more than a few per cent; §12 on the show Mac; the free-threaded trial | S–M | — | the gate in §1 has an answer |
| **1** | **The net thread.** Crate, build and CI wheel, the mailbox, sockets in Rust | M | `machine.json`: the control device's `server`: `python` | a warm panel read under 2 ms at p99 with a hog running; protocol tests pass on both servers |
| **2** | **The render thread, for the patches it covers**: shapes, scenes, composites, plain effects, outputs, dim, fades, spins and clocks carried. A patch with any other node uses today's renderer | L | `--renderer python` | covered patches match the goldens (D4); 30 min on the show Mac with a hog and no frame over 25 ms |
| **3** | **The rest of the nodes**, one PR a kind: media and Syphon in, faces and patterns, delays and stacks, masks, fractals, Mandelbrot, flow, accumulate, clouds, hands, publishing, recording | XL | per patch, as in 2 | every library patch runs native; then Python's renderer becomes the tests' oracle |
| **4** | **The modulation pass**: LFOs, envelopes, sequencer, tempo, routes from fed lanes | L | a switch; Python's pass as the oracle | the two agree over every library patch; a 250 ms Python stop moves no pulse |
| **5** | By need: Metal as a second backend; audio analysis; the core as a process | L each | OpenGL stays | the measurement that called for it |

Stages 1 and 2 can go in either order. Stage 1 is worth having even if 2 is never built.

**The trap in Stage 2** is a patch half native and half Python: two threads on one
frame, which is worse than either. So coverage is decided **for a whole patch, when it
loads**, never in the middle of a frame, and `hyperspace probe` says which renderer a
patch got and which node kept it from the native one.

### Stage 1 in detail

Why the network first: it is the smaller half of the ask, no pixel can go wrong, it
bears on the panel process's stalls, and it pays for everything Stage 2 needs (a
required crate, wheels from CI, the mailbox, thread priorities) while the risk is low.

1. **`native/hs_core/`**, a crate with a flat C interface loaded as `mandelnative` is,
   its publishing calls keeping the GIL (they last about a microsecond; giving it up
   would mean queueing for it again). CI builds it for macOS arm64 and Linux; `uv sync`
   installs it.
2. **`Mailbox`**, the spike's three slots, with a stress test and a model check of its
   ordering (`loom`).
3. **The server moved in two PRs.** First the transport only: the sockets, sessions,
   heartbeats and limits in Rust, every request still answered by Python at its slot.
   Then the snapshot: the set of reads asked lately, refreshed and published each tick,
   and answered at once.
4. **The same tests on both.** `tests/surface` and the wire suite run against either
   server; `HYPERSPACE_WIRE` already gives the seam.
5. **Measures**: `tools/control_cost.py` before and after; a client's read p99 with a
   hog; #846's M1a check run again.

One thing to settle first: #877 traces the panel's stalls to reads that *block* when
they lapse. Showing the old answer while a fresh one comes fixes that in
Python, a small change, and plan 114's session should do it whatever happens here. Stage 1 then makes a
first ask cheaper and takes the serving off the frame.

### Stage 2, the order inside it

Pacing by a display link, settled in the spike first (§0's drop to 60 Hz) → the plan format and its compiler (tested with no GL) → an executor that runs a plan
off screen against the goldens → the executor on its own thread with one output → more
outputs, surfaces and fades → the loader thread → default on.

## 12. For the show Mac (Stage 0)

From `hyperspace-python/`, on this branch, on power, the engine stopped. About ten
minutes. Needs `cargo` and `cmake` (`brew install rust cmake`).

```bash
uv sync && tools/render_spike/build.sh
# 1. does an owned thread hold the display's rate while Python is busy? (built-in screen, 120 Hz)
.venv/bin/python -m tools.render_spike.run --vsync --hz 120 --size 1280 720 --json /tmp/spike-vsync.json
# 2. does a real-time schedule help on a crowded machine?
.venv/bin/python -m tools.render_spike.run --vsync --hz 120 --cells loop:crowd carry:crowd rt:crowd --json /tmp/spike-crowd.json
# 3. what a client waits, today's engine against the net thread
.venv/bin/python -m tools.render_spike.run --client --cells engine:idle engine:worker carry:idle carry:worker --json /tmp/spike-net.json
# 4. the app itself, once the GIL PRs are in: what is still late, and why
#    (hitchtrace's own --load puts the patch on the deck off air, which draws nothing)
.venv/bin/python tools/hitchtrace.py --ms 25 --seconds 60 --warmup 35 -- --engine --panel process
#    and, in a second terminal within 30 s; the camera's pane must show a picture:
.venv/bin/hyperspace load flow/flow-obstacle --air
# 5. in a real show set-up (Kinect, media, desk), the engine running: who holds the GIL?
hyperspace engine status      # the engine's pid
sudo $(which uvx) py-spy record --gil --threads -d 60 -r 200 -f raw -o /tmp/gil.txt --pid PID
awk '{n=$NF; sub(/ [0-9]+$/,""); split($0,a,";"); t[a[1]]+=n; s+=n} END {for (k in t) printf "%5.1f%% %s\n", 100*t[k]/s, k}' /tmp/gil.txt | sort -rn
```

Keep the spike's window in front (a covered window may not be paced), and set `--hz`
to the screen's rate. By eye: does the Rust window turn smoothly while the first
window stutters?

| Answer | Then |
|---|---|
| 1: `carry` steady, `loop` not | the claim holds on the Mac; the gate decides when |
| 1: both hitch | the wait is the GPU's or the window server's: Metal before Rust |
| 1: both steady even under `hog` | the GIL costs less there than here; do A and B, and think again |
| 2: `rt` clearly better than `carry` | the real-time policy goes into Stage 2 |
| 4: dumps in GL calls | plan 113's fixes come first; Rust would not help |
| 4: dumps in Python on the main thread | the gate is met: Stage 2 |
| 5: a thread but `MainThread` over about 5 % | that thread goes to a process, or its hot part to native code |

Still unknown after that: a shared context's cost, resizing while the thread draws,
Syphon published from a thread that is not the main one, and several displays at
different rates.

## 13. Risks

| Risk | How likely | What limits it |
|---|---|---|
| The Mac's hitches are the GPU's and the owner sees little change | real: it is what plan 113 found | Stage 0 decides before anything large |
| Two renderers drift apart, and Stage 3 never ends | real | whole kinds at a time; the probe's list of what is left; stop after Stage 2 is a sound place to stop |
| A crash in Rust takes the show down | low; GL driver crashes do so today | no `unsafe` outside the GL and C edges; a panic keeps the last frame and restarts the thread |
| macOS dislikes GL on our thread (resize, display change, Syphon) | medium | checks in Stage 0 and at Stage 2's third step, before the default moves |
| OpenGL is removed from macOS | low soon, certain in time | the plan is API-neutral: Metal is a backend, not a rewrite |
| Features slow down meanwhile | certain | the stages stop and start cleanly |

## 14. The owner's decisions

**D1. How far to commit.** *Answered 2026-12-23: A. The result is §0's: it waits.*
- A. Stage 0, then decide at the gate.
- B. Stages 0–2 now, for the guarantee, whatever the gate says.
- C. The full road now.

Pick: **A**. If you want the guarantee for its own sake, B is sound: Stage 2 is a good
place to stop.

**D2. Where the renderer lives.** A thread in the engine (A), its own process (B), or
Rust hosting Python (C). Pick: **A**, with an interface that allows B.

**D3. OpenGL or Metal first.** Pick: **OpenGL**, unless Stage 0 says both threads
hitch.

**D4. What "the same picture" means.**
- A. Byte for byte: Rust must match every last bit. Costs time for bits nobody sees.
- B. Within 1/255 of the goldens on every pixel, checked against Python's renderer
  while both exist; goldens recorded again when Rust becomes the default.

Pick: **B**. DECISIONS says goldens are re-recorded on purpose when a subsystem is
rebuilt; this is that case.

**D5. Losing live-coding of render code in Python.** Accept it for moved nodes (A), or
keep a "draw this node in Python" escape for experiments, on today's renderer (B).
Pick: **B** until Stage 3 ends, then A. Shaders stay live either way.

**D6. Network first or renderer first after Stage 0.** Pick: **network**, for the build
and packaging it settles. If you would rather see the picture change first, Stage 2 can
lead and takes Stage 1's steps 1–2 with it.

## 15. Sources

- The spike: `tools/render_spike/` (`run.py` says how to run it); its tables in
  `assets/115-rust-render-core/`.
- Plans 104 (the engine boundary), 112 (its numbers on the Mac), 113 (GPU waits); #846
  and #877 (the panel process and its check).
- [GLFW, thread safety](https://www.glfw.org/docs/3.3/intro_guide.html): event
  processing belongs to the main thread; making a context current and swapping may be
  done from any.
- [Apple's GLEssentials sample](https://developer.apple.com/library/archive/samplecode/GLEssentials/Listings/GLEssentials_Source_Classes_OSX_GLEssentialsGLView_m.html):
  draws from another thread and takes `CGLLockContext`, because a resize draws from the
  main one.
- [naga](https://docs.rs/crate/naga/29.0.2/source/src/front/glsl/mod.rs), wgpu's shader
  translator: GLSL 440 (partly), 450 and 460.
- [syphon-core](https://docs.rs/crate/syphon-core/0.2.0/source/README.md): a Rust
  wrapper of Syphon's Metal server (seen, not tried).
- [Python 3.14, extensions and free threading](https://docs.python.org/3.14/howto/free-threading-extensions.html):
  a module that has not declared itself safe turns the GIL back on.
- [Apple, audio workgroups](https://developer.apple.com/documentation/audiotoolbox/understanding-audio-workgroups):
  how the system treats real-time threads.
