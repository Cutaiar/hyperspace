# Plan 99 — many analyzers over a multichannel interface

**A design, not a build** (2026-12-01; revised the same day — §6.1 for the owner's 8 × 8 ceiling, §6.2 for the GPU question, and §2 and §6 corrected where a measurement was wrong). Asked for: work with a professional
interface (the Scarlett 18i20), have any number of analyzers — 10 or 12 — each
listening to an arbitrary combination of individual line inputs, with basic
mixer capabilities, and a way to scale the analyzer count that stays cheap.

Tags: **[V]** read in the code, **[M]** measured in this session (Linux
container, numpy 2.5.3 — a Mac will differ, so the Mac numbers are a hand
check, not an assumption), **[Rec]** a recommendation the owner has not ruled on.

---

## 1. What exists today [V]

One source, one spectrum, one chain, one set of lanes.

- `audio.AudioEngine` holds **one live source at a time** — `mic`, `file` or
  `mix` (`self.mode`) — one mono `_Ring`, one `Analyser`, one `Analyzer`
  (`self.chain`). `start_mic` / `start_file` / `start_mix` each call `stop()`
  first. `sd.InputStream(device=…, channels=1, …)` opens exactly one channel.
- `input_devices()` lists input-capable devices as `{index, name, loopback}`.
  It does not read `max_input_channels`, and nothing downstream knows a device
  has more than one channel.
- `Analyser` keeps the last `FFT_SIZE` (4096) mono samples and returns one
  smoothed dB spectrum a frame.
- `Analyzer` is already N-band (1–16, `N_MAX`) and already keeps **per-band
  state in numpy arrays** (`_SEEDS`: `env`, `fast`, `slow`, `fpk`, `peak`,
  `val`, `avg`, `dvr`, `norm`, `inp`, `out`). `step()` nonetheless walks the
  bands in a Python `for` loop with scalar `math` calls.
- The lanes are the `lane:` scheme. `AudioEngine.publish` writes
  `sources.labels["lane"]`; `Router.modulate(chain, …)` takes **one**
  analyzer and reads `analyzer.lanes / CEIL`.
- `Host.audio` is a single attribute built once in `app.main`; `frame()` calls
  `audio.step(dt)`, `audio.publish(sources)`, then passes
  `chain = audio.chain if audio.on else None` to `router.modulate`,
  `devs.send` and (through `app._bands`) `renderer.bands`.
- `band.*` is a **shared meta group** (`params.SHARED_META_GROUPS`), rebuilt
  wholesale by `build_meta`'s `build_bands()` whenever the layout changes
  (`control.on_layout`). Ids are `band.{i}.{knob}` plus the `band.sel.*`
  alias views.

So the single analyzer is wired in at six distinct seams: the engine, the
param namespace, the lane scheme, the frame loop, the `Device.send` protocol,
and the panel.

## 2. What a second analyzer costs today [M]

Nothing structural — the chain is already N-band and its state is already
arrays. The cost is **CPU** and **naming**.

Per-frame cost of `Analyser.feed` + `Analyzer.step`, this container:

| analyzers × bands | ms/frame | front end | history | band loop |
|---|---|---|---|---|
| 1 × 8 | 0.26 | 0.05 | 0.02 | 0.19 |
| 1 × 16 | 0.47 | 0.05 | 0.03 | 0.39 |
| **8 × 8** | **1.90** | 0.38 | 0.20 | 1.34 |
| 8 × 16 | 3.86 | 0.38 | 0.20 | 3.28 |
| 12 × 6 | 2.45 | 0.57 | 0.30 | 1.58 |
| 12 × 16 | 5.31 | 0.57 | 0.30 | 4.44 |

The band loop dominates everywhere — **≈ 21 µs a band, flat** — so the cost is
essentially `analyzers × bands`. The front end (`Analyser.feed` +
`float_frequency_data`) is 0.048 ms an analyzer, of which the `rfft` itself is
0.033 ms; the history ring is 0.025 ms an analyzer.

**At 12 × 16 that is 5.3 ms a frame, and the efficiency work in §6 is
required. At 8 × 8 it is 1.9 ms, and the efficiency work is optional** — see
§6.1. This container is an Intel Xeon at 2.10 GHz; an M-series Mac should run
this scalar Python 2–3× faster, which is a hand check, not an assumption.

It is not a numpy problem; it is a Python-loop problem.

## 3. The shape: channels → mixer → rack

```text
 audio-in device (Scarlett, 18 ch) ─┐
 file player (L, R) ───────────────┼─▶ channel bus  C named mono channels, one 2-D ring
 media mix (1 ch) ─────────────────┘        │
                                            │  mix matrix  M[A, C]  (gain per tap)
                                            ▼
                                    A analyzer feeds (mono)
                                            │  one batched rfft over (A, FFT_SIZE)
                                            ▼
                                       A spectra
                                            │  band weights W[ΣN, bins]
                                            ▼
                             one pooled chain over ΣN bands (≤ 192)
                                            │
                                            ▼
                               lanes, published per analyzer
```

Three new pieces, each with one job:

**The channel bus.** One 2-D ring (`frames × C`) instead of one mono ring per
engine. A capture callback copies its whole block in under one lock; a drain
returns `(n, C)`. Channels are named by their source — `scarlett:1`‥`18`,
`file:L`, `file:R`, `mix` — so a tap names a channel, not a device index.

**The mixer.** Per analyzer, a list of taps `(channel, gain)`, kept as a dense
gain matrix `M[A, C]` rebuilt only when a tap changes. The frame's mix is one
matmul, `(n, C) @ M.T → (n, A)`: for n = 800, C = 18, A = 12 that is 173 k
multiply-adds, under 10 µs [M]. "Basic mixer" is read as **gain per tap**;
gain 0 is mute, and the per-analyzer output trim already exists
(`Analyzer.trim`). No pan (the chain is mono), no per-tap EQ, no sends.

**The rack.** The thing that replaces `Host.audio`: it owns the inputs, the
bus, the mix matrix and the analyzers, and exposes `step(dt)` and
`publish(sources)` the way `AudioEngine` does now. One rack per rig, the meta
controller's (as `band`, `master`, `scene` and `audio` already are), shared by
both decks.

### Who opens the stream

The capture interface is hardware that comes and goes, has a status, and is
listed per rig. That is exactly what the device registry is for, and the
registry already gives, for free: a `[[devices]]` entry, a role, hot-plug
without a relaunch, per-entry retry, a SYSTEM line, and `config.toml`'s watch.

**[Rec] One `audio-in` device per interface** — `kind = "audio-in"`, e.g.
`role = "scarlett"`, `device = "Scarlett 18i20"`, `channels = 18` — pushing
into the rack's bus. One class plus one line in `devices.kinds()`, per the
standing decision that adding a device is never an edit to `app.py`.

**[Rec] Analyzers are *not* devices.** They are a modulator source, and the
grammar already says so: `routing_sources.MODULATOR_SCHEMES` is "the schemes
no controller feeds: an analyzer's lanes and a deck's own". They belong beside
the LFO banks and the sequencer, not on the device list.

## 4. Addressing

Both halves already have a convention for "a second one of these", and in
both the first one stays unprefixed — which is what keeps every saved file
readable.

### Lanes: the `@role` qualifier [V]

`routing_sources.QUALIFIER` exists for precisely this: "two enabled devices
never feed one Router key … for a continuous scheme the qualified head
(`axis@p2`) is its own Sources key — its own feed, labels, rests and names".

- analyzer 1: `lane:3` — **unchanged**
- analyzer *kick*: `lane@kick:3`

`Sources.resolve` already strips a qualifier that names the primary, so a row
written `lane@<primary>:3` means `lane:3`. `bindings.json`, every patch and
every show keep working with **no migration and no schema bump**.

### Params: the collision, and the way round it

`params.instance_id` is the naming rule for a second node (`fx.acid.2.mix`,
`ghost.2.alpha`), and `instance_of` reads it back on the rule that **"a purely
decimal segment right after the prefix is the marker"**.

`band.*` breaks that rule: the segment right after `band.` is already the band
index. `band.2.atk` is band 2's attack today, so `band.2.3.atk` for
analyzer 2 band 3 is only distinguishable by segment count — and
`analyzer.scene_rows` parses on `len(parts) == 3`. That is the one real
naming hazard in this plan.

**[Rec] Spell the analyzer with its role, not a number**, matching the
standing "roles, not serials" decision and the lane spelling above:

- analyzer 1: `band.{i}.{knob}` — **unchanged**
- analyzer *kick*: `band.kick.{i}.{knob}`

and refuse a purely decimal role, which restores `instance_of`'s invariant
instead of breaking it. One parser (`band_id` / `band_of`) beside
`instance_id`, used by `build_bands`, `scene_rows`, `scene_strip`,
`groupwords` and `part_of`.

Consequences to accept:
- Renaming an analyzer renames its params. Precedented — renaming a device's
  role renames its rows — but it is a **file format change** the moment a show
  stores them, so it needs the three things REVIEW asks for: a mapping, a
  backup before the first rewrite, and an end-to-end old-file test.
- `apc40.SHIFT_FADERS` hard-codes `band.{i}.post` for `i in range(6)`, and
  `_note("band.select", …)` for six. Those stay analyzer 1's; nothing in the
  APC40 map changes.

## 5. Where the mix lives

Three candidates, and the project has already ruled on the analogous case: "A
Kinect's placement is its device entry's, never a param or a patch's: it is
where the sensor stands."

**[Rec] Split it the same way:**

- **Which channels an analyzer taps, and the analyzer's role** — rig. It is
  which mic is plugged into which socket. Lives beside the device list, in a
  `[[analyzers]]` table in `config.toml` (watched and re-read like
  `[[devices]]`), not in a look.
- **Tap gain, and the per-analyzer trim / drive / dynamics** — shared meta
  params (group `band` or `master`), so a show stores them, undo covers them,
  and the APC40 or a macro can ride them. Same tier as `master.trim` today.
- **Nothing analyzer-shaped goes in a patch.** A look that named the owner's
  input wiring would not open on another rig.

## 6. The efficiency work [M]

Measured, and it stages. A prototype of the real op sequence — the chain
rewritten over a flat band axis, with every transcendental **of a per-band
value** left scalar (see §7) — gives:

Chain only, excluding the front end and the history:

| chain cost | 1 × 8 | 8 × 8 | 1 × 16 | 12 × 16 |
|---|---|---|---|---|
| today, per-analyzer Python loop | 0.19 ms | 1.34 ms | 0.39 ms | 4.44 ms |
| vectorised **inside** each analyzer | 0.14 ms | ≈ 1.1 ms | 0.18 ms | ≈ 2.1 ms |
| **pooled** across all analyzers | — | **0.20 ms** | — | **0.42 ms** |

Note what the middle row says: **vectorising inside one analyzer barely pays
at 8 bands** (0.19 → 0.14 ms). Roughly 45 numpy calls at ~1.5 µs of fixed
overhead each is a ~70 µs floor whatever the band count, so eight scalar
iterations are not worth replacing. Pooling is the only vectorisation that
pays below about 16 bands.

So:

**Step 1 — vectorise `Analyzer.step` over its band axis.** The state is
*already* numpy arrays indexed by band, so this is a rewrite of `step()` and
nothing else: no change to `_reshape`, `apply_layout`, `add_band`, the layout
schema or any caller. It alone takes one analyzer from 0.47 to 0.18 ms and
makes 12 analyzers ≈ 2.1 ms. **Contained, and worth doing even with one
analyzer.**

**Step 2 — pool the band axis across analyzers.** The rack owns the arrays;
an `Analyzer` becomes a view over a slice of them. `_reshape` already re-lays
every per-band array along an index list, so the machinery is there. Takes 12
analyzers to 0.42 ms. Bigger change, and only needed if the Mac measurement
after step 1 says 2 ms is too much.

**Step 3 — the cheap extras.** Compute the band RMS as one matmul `W @ power` against
a dense weight matrix rebuilt on layout change (4 µs at 16 bands, 0.15 ms at
192 [M]) instead of a per-band slice. Keep a **linear** smoothed magnitude
beside the dB spectrum, so the band RMS stops round-tripping through
`20·log10` and `10**(x/20)` — 22 µs an analyzer a frame [M] of pure waste —
and compute dB only for the analyzer whose heat map is on screen. Run
`_hist_push` only for that analyzer too (0.025 ms each, and nothing reads the
others').

**Batching the FFT is not one of them.** Measured, `np.fft.rfft` over an
`(A, 4096)` array is *slower* than A separate 1-D transforms — 0.385 ms against
0.304 ms at A = 12, 0.255 against 0.196 at A = 8 — on either axis order.
pocketfft is already near-optimal per contiguous 1-D transform at this size and
batching only adds a temporary. The FFT stays a loop.

Target: **12 analyzers × 16 bands under 1.1 ms a frame**, against 5.9 ms today.

### 6.1 If the ceiling is 8 × 8 [M]

Eight analyzers of eight bands is **1.90 ms a frame as the code stands**, with
nothing in this plan's §6 done — and that is the *peak*, with all eight
running. It is likely 0.6–0.8 ms on the Mac. Against a renderer whose heavy
scenes are already measured in tens of milliseconds, that is noise.

So at an 8 × 8 ceiling the efficiency work is **not on the critical path**:

| | 8 × 8, this container | 8 × 8, Mac estimate |
|---|---|---|
| today's code, untouched | 1.90 ms | 0.6–0.8 ms |
| + history only for the shown analyzer | ≈ 1.72 ms | — |
| + pooled chain (WP F) | ≈ 0.60 ms | 0.2–0.3 ms |

The one piece worth taking anyway is **history only for the analyzer whose
heat map is on screen** — 0.025 ms × 7 for rings nothing reads. That is a
few lines, no parity risk, and it belongs in WP B or E rather than in a
vectorisation package.

**This drops WP A and WP F from the build**, which is 5–7 days: see the
revised sizing in §9. Two things to hold on to even so:

- The ceiling is a ceiling. 8 × 8 is flat at ≈ 21 µs a band, so if it ever
  becomes 8 × 16 it is 3.9 ms and §6 comes back. The cost is linear in
  `analyzers × bands` and nothing else — that is the number to watch.
- Pooling is cheap to add later. The state is already per-band numpy arrays
  and `_reshape` already re-lays them along an index list, so WP F does not
  get harder by being deferred.

### 6.2 The GPU [V]

**No, and not because of the hardware.** Three independent reasons, each
sufficient on its own.

**There is no compute shader on this rig.** `app.py` asks GLFW for OpenGL
**3.3 core** and every shader is `#version 330`; there is no `compute_shader`
anywhere in the package. macOS caps OpenGL at 4.1, and compute shaders arrived
in 4.3 — so the path simply does not exist through the renderer's context, on
this build or any build of it. The only GPU compute in the project is
`dream.py`, which goes through **torch MPS**, behind `[dream] enabled`, in a
worker process.

**The lanes have to be back on the CPU in the same frame.** This is the
decisive one. `Router.modulate` reads `analyzer.lanes / CEIL` and writes param
offsets *inside* the frame, between the sources' feed and `reg.apply()`. So any
GPU chain needs a synchronising readback every frame. The project's own
measurement of the best case for that is in `dream.py`'s copy path: a
host-aliased MPS buffer, zero-copy on unified memory, **0.9 ms round trip** —
and `dream.py` is explicitly allowed to be late ("a result lands a frame or two
after its submit by design"). The analyzer is not. A `torch.mps.synchronize()`
alone is in the hundreds of microseconds. **The sync costs more than the
work**: the pooled numpy chain is 0.20 ms at 8 × 8 and 0.42 ms at 12 × 16.

**The work is far too small for a GPU.** 8 × 8 is 64 band states of scalar
arithmetic — 64 lanes of occupancy on a device built for tens of thousands,
and a ~45-step dependent chain that would have to be one fused kernel to
avoid 45 launches. The FFT is no better: eight 4096-point real transforms are
0.26 ms on the CPU, which is launch-bound territory, and the front end would
then have to upload 8 × 4096 samples and download 8 × 2048 bins each frame.

Two more things it would cost even if the above were free:

- **Bit-exact parity dies.** §7's whole argument is that the chain can stay
  `np.array_equal` with the frozen `LegacyChain`. fp32, vendor transcendentals
  and fast-math make that impossible, so the `legacy6` decision would have to
  be retired.
- **It competes for the thing that is actually scarce.** The GPU-cost work
  measured scenes at ~32 ms a frame. Audio would be taking time from the
  bottleneck to give it back to a resource that is not one.

**Where a GPU would be the right answer**, for the record, so the line is
clear: if the band count went to thousands (a per-pixel spectrogram feeding a
shader), or if the lanes only ever fed `u_levels` and never a param, so there
were no readback. Neither is this.

**Better levers than a GPU, in order**, if numpy ever stops being enough:

1. **Pool the band axis** (WP F) — measured, 6.7× at 8 × 8, pure numpy, no new
   dependency, bit-exact.
2. **A scalar JIT** on the band loop — numba or Cython. This workload is
   exactly what they are good at (dependent scalar math over a short loop) and
   would likely beat the pooled numpy, since it has no per-op overhead at all.
   The costs are a build dependency, a compile at first import, and that a
   JIT-compiled function does not hot-reload — which is why it is second and
   not first.
3. **A worker thread** for the rack. Least attractive: the arrays are far too
   small for numpy to release the GIL usefully, and it would put the lanes a
   frame behind, which is the one thing §6.2 says they cannot be.

## 7. The parity constraint [M]

`tests/audio/test_reference_parity.py::test_the_legacy_layout_moves_bit_for_bit_like_the_reference_chain`
asserts `np.array_equal(old.inp, new.inp)` and `np.array_equal(old.out, new.out)`
against the frozen `LegacyChain` — **no tolerance** — and DECISIONS carries
"A `legacy6` loadable patch reproduces the reference chain on the golden traces."

A naive vectorisation breaks it. Measured over 200 000 samples across the
chain's own ranges:

| | `math` vs `np` |
|---|---|
| `exp` | differs in the last bit on **5.3 %** of inputs (worst rel. 2.2e-16) |
| `expm1` | differs on 4.9 % |
| `log10` | differs on 2.2 % |
| `sqrt` | **bit-identical** |
| `*`, `+`, `/` | bit-identical (IEEE) |

**[Rec] Keep the parity bit-exact.** It is affordable: the only
transcendentals taken of a *per-band* value are the envelope follower's
`exp(-dt/tau)` (attack and decay) and the band's `20·log10(rms)`. Computing
those three in a tight scalar loop and vectorising everything else costs
**0.13 ms for 192 bands** [M] — already included in the 0.42 ms above. Every
other coefficient (`FAST_A`, `FAST_R`, `SLOW_T`, `PK_TAU`, `VAL_TAU`,
`MEAN_TAU`, the `fpk` decay) is a constant, so its `exp` is one scalar call a
frame, as it already is.

The shapers divide the same way: the seven pure ones (`lin`, `sqrt`, `sq`,
`cube`, `curv`, `gate`, `inv`) and `hold`, `chop`, `s&h`, `slew` vectorise by
grouping bands by `fn`; `trem` (`math.sin` of a per-band phase) and `sprg`
(`motion.spring`) stay a scalar loop over just the bands that use them.

The alternative — relax the test to a tolerance — is the owner's call, not
this plan's, and it should not be needed.

## 8. Everything that assumes one analyzer [V]

The inventory, since this is what the sizing is made of. 13 modules under
`hyperspace/` and 68 test files touch the engine or the chain.

| Site | Assumes | What it needs |
|---|---|---|
| `audio.AudioEngine` | one source, one mono ring, one chain | becomes the rack; mode/transport move per-input |
| `audio.input_devices` | 1 channel a device | read `max_input_channels` |
| `analyzer.Analyzer.step` | a Python band loop | §6 step 1 |
| `analyzer.scene_rows` / `scene_strip` | `band.{i}.{key}`, 3 segments | the role parser, §4 |
| `params.build_meta` / `build_bands` | one `chain()`, one `band.*` block | per analyzer, rebuilt per analyzer |
| `params.SHARED_META_GROUPS` | `band` is one group | stays one group, wider ids |
| `control.Control` | one `chain`, one `selb`, one `on_layout` | per analyzer; a selected *analyzer* beside `selb` |
| `app.frame` | `audio.step`, one `chain` into `modulate`/`send`/`bands` | rack step; a named analyzer for the shader |
| `routing.Router.modulate(analyzer, …)` | one analyzer's `lanes` | a rack, or a dict of lanes by scheme |
| `routing.sink_values`, `sink_spec` | `lane:<i>`, `lane:*` | `lane@role:<i>`, `lane@role:*` |
| `devices.Device.send(reg, analyzer)` | **protocol signature** | `send(reg, rack)`; 7 implementations |
| `bridge.BridgeIO.lanes(analyzer)` | one analyzer | which analyzer(s) go out the bridge |
| `render` `u_levels[8]` / `app._bands` | the analyzer's first 8 lanes | which analyzer feeds the patterns |
| `ui.Panel._meters` | `self.audio.chain` | per analyzer |
| `ui_bands` (editor, handles, box) | one chain, one history | per analyzer |
| `ui_routing`, `ui_patterns` | `panel.audio.chain.band_names` | per analyzer |
| `graphview` `ANALYZER` node | one node, one port a band | one node an analyzer |
| `library` `band` group + `extra("band", …)` | one layout hook | a layout per analyzer |
| `apc40.SHIFT_FADERS`, `band.select` rows | six bands of analyzer 1 | unchanged (analyzer 1) |

Two of these are the ones that bite:

- **`Device.send(reg, analyzer)` is a published protocol** named in
  ARCHITECTURE §1 and implemented seven times. Changing it is mechanical but
  it touches every device.
- **`band.*` is in `SHARED_META_GROUPS`, so shows store it.** Any id change
  reaches every saved show. REVIEW's file-format rule applies in full.

## 9. Work packages and magnitude

Sizes are **engineering days of focused work including tests**, assuming the
house rules are honoured (a DECISIONS row per decision, ARCHITECTURE's tables
updated, a hand check where only a person at the rig can judge).

| WP | What | Size | Depends on |
|---|---|---|---|
| **A** | **Vectorise `Analyzer.step`** over the band axis, bit-exact (§6 step 1, §7). RMS as a matmul, linear magnitude kept beside dB. No API change, no file change. *Not needed at an 8 × 8 ceiling (§6.1); barely pays below 16 bands.* | **2–3 d** | — |
| **B** | **Multichannel capture.** `audio-in` device kind, `max_input_channels` read, the 2-D channel bus, the file player and media mix as bus channels. One interface, no analyzer changes: analyzer 1 taps channel 1. | **2–3 d** | — |
| **C** | **The mixer.** Taps as `(channel, gain)`, the `M[A, C]` matmul, `[[analyzers]]` in `config.toml` with its watch, gains as shared meta params, the panel's tap strip. | **3–4 d** | B |
| **D** | **The rack and the naming.** `AudioRack` replaces `Host.audio`; the `band.<role>.{i}.*` parser; `lane@<role>`; `Device.send(reg, rack)`; `Router.modulate` taking the rack; `sink_values` qualified; the lane pickers grouped by analyzer; the file-format mapping, backup and old-show test. | **5–7 d** | A, C |
| **E** | **The panel.** An analyzer picker; the band editor, meters, strip and GRAPH node per analyzer; `graphview` one node an analyzer; which analyzer feeds `u_levels` and the bridge. | **4–5 d** | D |
| **F** | **Pool the band axis** across analyzers (§6 step 2). Only if the Mac measurement after D says it is needed — at 8 × 8 it is not (§6.1). Deferring costs nothing. | **3–4 d** | D |
| **G** | **Docs, decisions, hand checks.** ARCHITECTURE §1 and §5, DECISIONS' Audio section, DEBT for anything cut, the hand checks only the rig can answer (an 18i20 plugged in, 12 analyzers running a set). | **1–2 d** | all |

**Total: 17–24 days without the pool, 20–28 with it.** Three to five weeks of
one person's full attention; call it **six to eight weeks** at a realistic
pace alongside everything else.

**At an 8 × 8 ceiling (§6.1), WP A and WP F both drop out: 12–17 days.** The
history-for-the-shown-analyzer line goes into WP E. That is the sizing to use
unless the band count per analyzer is going above about twelve.

Two cuts are available if that is too much:

- **A + B alone (4–6 d)** gives a *faster* single analyzer and an 18i20 whose
  channel 1 it can listen to. No second analyzer. This is the cheapest thing
  that is genuinely useful, and nothing in it is thrown away later.
- **A + B + C + D, no E (12–17 d)** gives 12 working analyzers addressable
  from routes, the APC40 and a show, with the panel only able to edit
  analyzer 1. Usable at a rig that is driven from the desk.

## 10. Decisions wanted from the owner

1. **The param spelling.** `band.<role>.{i}.{knob}` with a non-decimal role
   (§4, [Rec]), against `band.{a}.{i}.{knob}` with a numeric analyzer index
   and a segment-count parse. The first keeps `instance_of`'s invariant; the
   second keeps analyzer names out of the file format.
2. **One `audio-in` device per interface** (§3, [Rec]) — or the rack opens
   PortAudio itself and stays off the device list.
3. **Keep the reference parity bit-exact** (§7, [Rec]) at ≈ 0.13 ms for 192
   bands, against relaxing the test to a tolerance.
4. **Where the mix lives** (§5, [Rec]): channels and roles rig, gains shared
   meta, nothing in a patch.
5. **Which analyzer feeds `u_levels`** (the pattern shaders read 8 lanes) and
   **which goes out the bridge**. Simplest answer is analyzer 1; the
   alternative is a `band.shader` / `band.bridge` picker.
6. **The ceiling is 8 analyzers × 8 bands** (the owner, 2026-12-01: a peak,
   not a steady state). Taken, and §6.1 is the consequence: 1.90 ms a frame as
   the code stands, so WP A and WP F drop and the build is 12–17 days. The
   open part is only **whether 8 bands is really the per-analyzer ceiling** —
   at 16 it is 3.9 ms and §6 comes back.

## 11. Risks

- **Bit-exactness** (§7). Mitigated and measured, but it is the thing most
  likely to turn a one-day WP A into three.
- **Shows are a file format.** `band.*` is shared meta, so every id decision
  reaches saved shows. The mapping, the backup and the end-to-end old-file
  test are not optional.
- **Hot reload.** The rack, the bus and the mix matrix are new fields on live
  objects, which hot reload does not backfill: these PRs say **restart**.
  New modules go into `hotreload.MODULES` beside `bands, analyzer, audio`.
- **The device the owner actually has.** Everything above is measured on a
  Linux container with no interface attached. The 18i20's channel count,
  whether CoreAudio hands all 18 channels on one stream, the real block size
  and the real Mac cost of WP A are **hand checks**, and WP B should start
  with them.
- **PortAudio has no channel subset** in `sounddevice`'s plain API: the stream
  opens all 18 inputs and the selection happens in software. At 48 kHz that is
  6.9 MB/s, which is nothing, but it means an interface's full channel count
  is always being carried.
- **Lane sprawl in the UI.** 192 entries in a flat picker is unusable. WP E
  has to group by analyzer, and that is a design question, not a mechanical one.

## 12. Not in this plan

- Per-tap EQ, pan, sends, or anything that would make this a real mixer. Gain
  per tap and the analyzer's existing trim are "basic mixer capabilities".
- Output routing. The 18i20's 20 outputs are not touched; file playback keeps
  its one mono output stream.
- Several interfaces aggregated into one clock domain. Two `audio-in` devices
  on two clocks would drift; the bus would need a resampler. One interface, or
  a macOS aggregate device the OS has already clock-matched.
- Audio delay compensation, which CHECKPOINT already lists as an idea for later.
- Per-channel level lanes (an 18-channel meter as a modulation source). Cheap
  to add on top of the bus later; not needed for the ask.
