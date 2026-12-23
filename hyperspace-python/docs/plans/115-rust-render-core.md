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

## 1. The recommendation

**Build the render thread in Rust. Do not rewrite the engine in Rust.**

1. **A Rust thread inside the engine's process owns the GL context, the output
   windows' swaps and the frame's clock.** Python stops drawing and starts
   *describing*: it compiles the render graph into a **plan** (passes, shaders,
   sizes, which value feeds which uniform) when the patch changes, and publishes
   **values** 60 times a second. The Rust thread draws the newest plan with the
   newest values and waits for neither.
2. **A second Rust thread owns the sockets.** It answers what it can from a published
   snapshot and queues what changes state for Python, in order. The wire protocol
   does not change.
3. **The moving parts of modulation follow the renderer**: first the spins and the
   effects' clocks, then LFOs, envelopes, the sequencer and the routing pass. Without
   this, frames stay smooth while the *picture* freezes whenever Python is late (§5).
4. **Python keeps** the registry, patches, library, undo, devices, Learn, the
   control API's verbs and the building of plans. None of that needs to meet a
   16.7 ms deadline once the frame no longer waits for it.
5. **OpenGL first, Metal later, behind the same plan.** The existing GLSL runs
   unchanged (§3). Changing language and graphics API in one step would leave no way
   to tell which one broke a picture.

**Is a full rewrite the best route to the goal? No.** About 26,000 lines of Python
make, place or draw the picture, and only what runs *every frame* can make a frame
late. A rewrite would also hold back every feature until the end, where a plan
executor can ship one kind of node at a time.

**What to do before any of it.** The cheap fixes come first, and they are not wasted
work: land the open GIL work (shapes built off the engine #880, imports off the GIL
#874, file watching off the frame thread, the native body fit). The spike says why:
a worker's ordinary bursts cost today's loop little; what hurts is a thread that
never rests or a call that keeps the GIL (§3). Those are few and can be named. If they
are all removed and the show Mac's frames are then smooth, Stage 2 onward can wait.

**What none of this fixes.** On the show Mac most hitches found so far are the frame
thread waiting for the *GPU* (plan 113) [M]. A Rust thread making the same GL calls
waits just as long. §6 says what does fix them, and Stage 0 measures whether they
are gone before anything large is built.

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

@@MAIN@@

How to read the loads: `worker` is a Python thread doing 8 ms of work 30 times a
second, as a camera's worker does. `hog` is one that never rests. `hold` keeps the GIL
for 60 ms twice a second, as a native library's first import does. `stall` is 12 ms of
Python on the frame's own thread twice a second, as a GRAPH rebuild is.

@@FINDINGS@@

**The same picture [M].** Rust and today's `Renderer` were given the same state and
their windows read back: on five shapes, no pixel differed by more than 1/255, and at
most 0.023 % of pixels differed at all. The GLSL was the app's, byte for byte. The two
are not *identical*, which matters for the goldens (D4).

@@OTHER@@

**What the spike does not show.** No Mac, no real GPU, no display's vsync, one shape and
one effect, no media, no hands, no second output. Its Rust is about 700 lines that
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

| | Renderer alone moved ("hold") | + spins and clocks ("carry", Stage 2) | + LFOs, envelopes, sequencer, routes (Stage 4) |
|---|---|---|---|
| Frame rate | steady | steady | steady |
| The shape's turn, effects' own motion | **freezes, then jumps** | keeps turning | keeps turning |
| LFO sweeps, tempo pulses, envelopes | freeze, then jump | freeze, then jump | keep going |
| Beat-reactive motion | freezes | freezes | keeps going only if audio analysis moves too |
| A performer's knob, pad or hand | felt late | felt late | felt late, unless that device's input is native |
| What the audience sees | a hitch, as today | slow motion holds; pulses stick | nothing, unless someone was playing at that moment |

@@MODULATION@@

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
| Goldens | within 1/255 here [M] | all re-recorded | all re-recorded |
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

@@NET@@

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

@@PRIORITY@@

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
| **A. Fix the known GIL offenders** (the open PRs) | most of today's pain, soon | any guarantee: the next library that keeps the GIL brings it back | S, under way |
| **B. Workers into processes** (body fit, Vision's Python half, people) | the hogs gone from the engine; crash isolation for them | the frame's own Python: rebuilds, saves, GC, 6–7 ms a frame | S–M each |
| **C. Free-threaded Python 3.14** | no GIL to wait for | the frame thread still does its own Python, a little slower | blocked on four libraries; see below |
| **D. A native core for the hot path** (this plan) | frames that cannot be made late by Python | GPU waits, by itself | L–XL in stages |
| **E. The whole engine in Rust** | D, and one language | nothing further for the frame | XXL; no way back |

@@FT@@

Libraries, read from PyPI on 2026-12-23 [M]: `moderngl`, `numpy`, `pyobjc`, `pyzmq`,
`torch`, `mlx`, `av` and `pillow` publish free-threaded 3.14 wheels; `glfw`,
`syphon-python` and `sounddevice` do not depend on the build. **`orjson`, `python-rtmidi`,
`cyndilib` and `imgui-bundle` publish none** (the last matters only to the panel). And a
wheel is not a promise: `moderngl` 5.13's turns the GIL back on when imported, having
not declared itself safe [M].

**The choice: A now, B for whatever A leaves, D as the destination, C watched.** C is
the only one that could make D unnecessary, and one trial a quarter is cheap.

**What would change my mind**

- *Against D:* after A lands, the show Mac holds its frames on the set's patches with
  the Kinect and media running. Then D is insurance, and its price should be compared
  with features.
- *Against D:* Stage 0 shows the Rust thread hitching on the Mac as often as Python's
  loop. Then the cause is the GPU or the window server, and Metal comes before Rust.
- *For C:* the four libraries ship and `moderngl` declares itself safe.
- *For the separate process:* the Python side crashes in shows. The panel's own
  process has already removed one large cause.

## 11. The stages

Each ships alone, keeps the app performable, and has a switch back. Sizes: S up to a
few days of review and checking, M one to two weeks, L a month or so, XL more.

| # | Ships | Size | Way back | Done when |
|---|---|---|---|---|
| **0** | Nothing in the app: the spike on the show Mac, and the GIL PRs landed | S | — | §12's table is filled in |
| **1** | **The net thread.** Crate, build and CI wheel, the mailbox, sockets in Rust | M | `machine.json`: the control device's `server`: `python` | a warm panel read under 2 ms at p99 with a hog running; protocol tests pass on both servers |
| **2** | **The render thread, for the patches it covers**: shapes, scenes, composites, plain effects, outputs, dim, fades, spins and clocks carried. A patch with any other node uses today's renderer | L | `--renderer python` | covered patches match the goldens (D4); 30 min on the show Mac with a hog and no frame over 25 ms |
| **3** | **The rest of the nodes**, one PR a kind: media and Syphon in, faces and patterns, delays and stacks, masks, fractals, Mandelbrot, flow, accumulate, clouds, hands, publishing, recording | XL | per patch, as in 2 | every library patch runs native; then Python's renderer becomes the tests' oracle |
| **4** | **The modulation pass**: LFOs, envelopes, sequencer, tempo, routes from fed lanes | L | a switch; Python's pass as the oracle | the two agree over every library patch; a 250 ms Python stop moves no pulse |
| **5** | By need: Metal as a second backend; audio analysis; the core as a process | L each | OpenGL stays | the measurement that called for it |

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
they lapse. Showing the old answer while a fresh one comes fixes that in Python in a
day, and plan 114's session should do it whatever happens here. Stage 1 then makes a
first ask cheaper and takes the serving off the frame.

### Stage 2, the order inside it

The plan format and its compiler (tested with no GL) → an executor that runs a plan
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
hyperspace engine stop; .venv/bin/python tools/hitchtrace.py --load flow/flow-obstacle --ms 25 --seconds 60
```

Keep the spike's window in front (a covered window may not be paced), and set `--hz`
to the screen's rate. By eye: does the Rust window turn smoothly while the first
window stutters?

| Answer | Then |
|---|---|
| 1: `carry` steady, `loop` not | the claim holds on the Mac; Stage 1, then 2 |
| 1: both hitch | the wait is the GPU's or the window server's: Metal before Rust |
| 1: both steady even under `hog` | the GIL costs less there than here; do A and B, and think again |
| 2: `rt` clearly better than `carry` | the real-time policy goes into Stage 2 |
| 4: dumps in GL calls, not in `take_gil` | plan 113's fixes come first |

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

**D1. How far to commit.**
- A. Stage 0 only, then decide.
- B. Stages 0–2, then decide.
- C. The full road now.

Pick: **A**, with Stage 1 starting in parallel if clients matter to you as much as
frames.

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
