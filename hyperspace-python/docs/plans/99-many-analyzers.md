# Plan 99 — many analyzers over a multichannel interface

**A design, not a build** (2026-12-01, revised twice the same day; revised
again 2026-12-04 for a 16 × 16 ceiling). Asked for:
work with a professional interface (the Scarlett 18i20), have any number of
analyzers each listening to an arbitrary combination of individual line inputs,
with basic mixer capabilities, and a way to scale the analyzer count that stays
cheap.

**The ceiling is sixteen analyzers of sixteen bands** (the owner,
2026-12-04; it replaces the 8 × 8 of 2026-12-01), and that answer sizes the
whole plan: 256 bands across the rack, which the code as it stands runs in
**4.69 ms a frame** [M] — too much to leave — so **WP F, pooling the band axis
across analyzers, is in the build**, and the build is **19–28 days** (§6.1,
§9). The owner does **not** need bit-identical outputs (2026-12-04), so the
reference parity becomes a tolerance and F is plain numpy throughout (§7).
The GPU is still the wrong tool, and §6.3 says why.

Tags: **[V]** read in the code, **[M]** measured (Linux containers, numpy
2.5.3 — a Mac will differ, so the Mac numbers are a hand check, not an
assumption), **[Est]** extrapolated from measurements, not itself measured,
**[Rec]** a recommendation the owner has not ruled on.

Two containers measured this plan. The 2026-12-01 tables (§2, §6.2) are an
Intel Xeon at 2.10 GHz; the 2026-12-04 ones are a Xeon at 2.30 GHz, about 25 %
faster on this workload (8 × 8: 1.90 ms there, 1.42 ms here). Compare numbers
within one table, not across them.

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

Per-frame cost of `Analyser.feed` + `Analyzer.step`, on the 2.10 GHz container
(2026-12-01):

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

Re-measured at the 16 × 16 ceiling on the 2.30 GHz container, the real
`Analyser.feed` + `Analyzer.step`, eight-band and sixteen-band layouts built
with `add_band` [M]:

| analyzers × bands | ms/frame |
|---|---|
| 1 × 8 | 0.17 |
| 8 × 8 | 1.42 |
| 8 × 16 | 2.41 |
| **16 × 16** | **4.69** |

Per analyzer at 16 bands: front end 0.036 ms, history 0.004 ms, band loop
0.232 ms (≈ 14.5 µs a band). Still linear in `analyzers × bands`; 16 × 16 is
3.3× 8 × 8 on the same machine.

**At 16 × 16 — the ceiling — that is 4.7 ms a frame on this container**,
on the main thread before the frame renders. An M-series Mac should run this
scalar Python 2–3× faster (≈ 1.6–2.3 ms [Est]), which is a hand check, not an
assumption. Either way it is the one efficiency package worth building (§6.1).

It is not a numpy problem; it is a Python-loop problem.

## 3. The shape: channels → mixer → rack

```text
 audio-in device (Scarlett, 18 ch) ─┐
 file player (L, R) ───────────────┼─▶ channel bus  C named mono channels, one 2-D ring
 media mix (1 ch) ─────────────────┘        │
                                            │  mix matrix  M[A, C]  (gain per tap)
                                            ▼
                                    A analyzer feeds (mono)
                                            │  one rfft an analyzer (batching is slower)
                                            ▼
                                       A spectra
                                            │  band weights W[ΣN, bins]
                                            ▼
                        the chain over ΣN bands (≤ 256 at the ceiling)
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
multiply-adds, under 10 µs [M]; at A = 16 and C = 21 (18 inputs, the file's
two, the media mix) it is 269 k, still well under any budget [Est]. "Basic mixer" is read as **gain per tap**;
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

## 6. Efficiency: pool the band axis (WP F) [M]

**The ceiling is sixteen analyzers of sixteen bands** (the owner, 2026-12-04;
the 8 × 8 of 2026-12-01 is replaced). At that ceiling the rack's 256 bands cost
**4.69 ms a frame with the code as it stands** (§2) — so, unlike at 8 × 8,
**WP F is in the build.** §6.1 is the budget, §6.2 the measurements behind
pooling, §6.3 why not the GPU.

### 6.1 The budget at 16 × 16

On the 2.30 GHz container; the Mac column is the 2–3× hand check, not a
measurement:

| | this container | Mac estimate |
|---|---|---|
| **today's code, untouched** [M] | **4.69 ms** | 1.6–2.3 ms |
| + history only for the shown analyzer [M] | ≈ 4.63 ms | — |
| **+ pooled chain, WP F** [Est] | **≈ 1.0 ms** | 0.3–0.5 ms |
| + the cheap extras in §6.2 [Est] | ≈ 0.7 ms | 0.25–0.35 ms |

Where the pooled figure comes from: the front end stays a loop, 16 × 0.036 =
0.58 ms [M] (batching the FFT is slower, §6.2). The pooled chain was
prototyped on the 2.10 GHz container at 0.20 ms for 64 bands and 0.42 ms for
192 [M]; that is ≈ 0.09 ms plus ≈ 1.7 µs a band, so ≈ 0.53 ms for 256 there and
≈ 0.4 ms on the faster container [Est]. Without the bit-exact constraint the
three per-band transcendentals the prototype kept scalar (§7) go to numpy too,
which takes a little more off. **WP F's first step re-measures this on a real
pooled chain**, and its target is **16 × 16 under 1.2 ms a frame on the
2.30 GHz container**.

**What this buys:** about 3.7 ms a frame back on the container (≈ 1.3–2 ms on
a Mac [Est]) for 3–4 days, against heavy scenes the GPU-cost work measured at
~32 ms a frame. It is worth it at 16 × 16 and was not at 8 × 8 (1.9 → 0.6 ms).

**One thing the Mac measurement could change.** If WP B's hand check finds
16 × 16 under ~1.5 ms on the owner's Mac as the code stands, F can be
sequenced last, or deferred: the state is already per-band numpy arrays, so
deferring costs nothing. [Rec] Build it unless that number says otherwise.

**The history ring only for the analyzer whose heat map is on screen** is
still worth taking, in WP E: a few lines, 0.004 ms an analyzer on this
container.

**The one number to watch.** The chain is linear in `analyzers × bands` and
nothing else. 16 bands is `N_MAX`, so the band ceiling is also the code's; the
analyzer count is the only thing left to move, and after F each analyzer adds
about 0.04 ms (its front end) plus ≈ 1.7 µs a band [Est].

### 6.2 Pooling: the measurements behind WP F [M]

On the 2.10 GHz container (2026-12-01). A prototype of the real op sequence —
the chain rewritten over a flat band axis, with every transcendental **of a
per-band value** left scalar, which §7 no longer requires — gives, chain only,
excluding the front end and the history:

| chain cost | 1 × 8 | 8 × 8 | 1 × 16 | 12 × 16 |
|---|---|---|---|---|
| today, per-analyzer Python loop | 0.19 ms | 1.34 ms | 0.39 ms | 4.44 ms |
| vectorised **inside** each analyzer | 0.14 ms | ≈ 1.1 ms | 0.18 ms | ≈ 2.1 ms |
| **pooled** across all analyzers | — | **0.20 ms** | — | **0.42 ms** |

Note what the middle row says: **vectorising inside one analyzer barely pays
at 8 bands** (0.19 → 0.14 ms), and even at 16 (0.39 → 0.18 ms) it leaves
sixteen analyzers each paying the floor. Roughly 45 numpy calls at ~1.5 µs of
fixed overhead each is a ~70 µs floor per analyzer whatever its band count.
That is why WP A stays out even at 16 × 16: pooling pays the floor once for
the whole rack.

**Pooling is the only vectorisation that pays at this band count.** The rack
owns the arrays and an `Analyzer` becomes a view over a slice of them;
`_reshape` already re-lays every per-band array along an index list, so the
machinery is there. It takes 8 × 8 to 0.20 ms and 12 × 16 to 0.42 ms, and
16 × 16 to ≈ 0.53 ms on this container [Est]. That is WP F, now in the build.

**The cheap extras**, in WP F if its budget wants them. Compute the band RMS as one matmul `W @ power` against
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

At 8 × 8 pooling was 0.60 ms against 1.90 — not worth 3–4 days. At 16 × 16
it is ≈ 1.0 ms against 4.69 on the faster container (§6.1), which is.

### 6.3 The GPU [V]

**No, and not because of the hardware.** Three independent reasons, each
sufficient on its own. This is recorded for the line it draws: WP F, not a
GPU, is how the build meets 16 × 16.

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
work**: the pooled numpy chain is 0.20 ms at 8 × 8 and 0.42 ms at 12 × 16
[M], ≈ 0.4–0.5 ms at 16 × 16 [Est].

**The work is far too small for a GPU.** 16 × 16 is 256 band states of
scalar arithmetic — 256 lanes of occupancy on a device built for tens of thousands,
and a ~45-step dependent chain that would have to be one fused kernel to
avoid 45 launches. The FFT is no better: sixteen 4096-point real transforms
are about 0.5 ms on the CPU [Est from 0.033 ms each], which is launch-bound
territory, and the front end would then have to upload 16 × 4096 samples and
download 16 × 2048 bins each frame.

One more thing it would cost even if the above were free (bit-exact parity
used to be a second; the owner has dropped it, §7):

- **It competes for the thing that is actually scarce.** The GPU-cost work
  measured scenes at ~32 ms a frame. Audio would be taking time from the
  bottleneck to give it back to a resource that is not one.

**Where a GPU would be the right answer**, for the record, so the line is
clear: if the band count went to thousands (a per-pixel spectrogram feeding a
shader), or if the lanes only ever fed `u_levels` and never a param, so there
were no readback. Neither is this.

**Better levers than a GPU, in order**, if numpy ever stops being enough:

1. **Pool the band axis** (WP F, §6.2) — measured, 6.7× at 8 × 8, pure numpy,
   no new dependency. In the build.
2. **A scalar JIT** on the band loop — numba or Cython. This workload is
   exactly what they are good at (dependent scalar math over a short loop) and
   would likely beat the pooled numpy, since it has no per-op overhead at all.
   The costs are a build dependency, a compile at first import, and that a
   JIT-compiled function does not hot-reload — which is why it is second and
   not first. Its fast-math no longer collides with parity (§7).
3. **A worker thread** for the rack. Least attractive: the arrays are far too
   small for numpy to release the GIL usefully, and it would put the lanes a
   frame behind, which is the one thing this section says they cannot be.

## 7. The parity constraint — a tolerance, not bit-exact [M]

**The owner does not need bit-identical outputs** (2026-12-04). WP F rewrites
`Analyzer.step`, so the reference parity is live in this build, and it becomes
a tolerance.

What stands today: `tests/audio/test_reference_parity.py::test_the_legacy_layout_moves_bit_for_bit_like_the_reference_chain`
asserts `np.array_equal(old.inp, new.inp)` and `np.array_equal(old.out, new.out)`
against the frozen `LegacyChain`, **no tolerance**, and DECISIONS carries "A
`legacy6` loadable patch reproduces the reference chain on the golden traces"
and "AUTO is the reference chain, bit for bit, known trim quirk included".

Why a vectorised chain cannot meet that. Measured over 200 000 samples across
the chain's own ranges:

| | `math` vs `np` |
|---|---|
| `exp` | differs in the last bit on **5.3 %** of inputs (worst rel. 2.2e-16) |
| `expm1` | differs on 4.9 % |
| `log10` | differs on 2.2 % |
| `sqrt` | **bit-identical** |
| `*`, `+`, `/` | bit-identical (IEEE) |

**What WP F does instead:**

- **Everything goes to numpy**, the per-band transcendentals included: the
  envelope follower's `exp(-dt/tau)` (attack and decay) and the band's
  `20·log10(rms)` no longer need the scalar loop the 2026-12-01 prototype kept
  for them. The constant coefficients (`FAST_A`, `FAST_R`, `SLOW_T`, `PK_TAU`,
  `VAL_TAU`, `MEAN_TAU`, the `fpk` decay) stay one scalar `exp` a frame each.
- **The shapers vectorise by grouping bands by `fn`**: the seven pure ones
  (`lin`, `sqrt`, `sq`, `cube`, `curv`, `gate`, `inv`), `hold`, `chop`,
  `s&h`, `slew`, and now `trem` (`np.sin` of the phases). Only `sprg`
  (`motion.spring`) stays a scalar loop over just the bands that use it.
- **The tolerance is measured, not picked.** The chain has memory (the
  envelope, the running peaks, the averages), so a last-bit difference does
  not stay one bit: it is carried frame to frame. F's first step runs the
  pooled chain against `LegacyChain` over every golden trace and records the
  worst `inp` and `out` drift; the test's `allclose` bound is set just above
  it. It must stay tight enough that a real regression (a wrong coefficient, a
  band off by one) still fails it.
- **In the same PR**: the parity test becomes `allclose` with that bound and
  is renamed for what it then checks; DECISIONS' two rows above are reworded to
  "within the stated tolerance"; ARCHITECTURE's audio row (which quotes "to the
  bit") follows.

## 8. Everything that assumes one analyzer [V]

The inventory, since this is what the sizing is made of. 13 modules under
`hyperspace/` and 68 test files touch the engine or the chain.

| Site | Assumes | What it needs |
|---|---|---|
| `audio.AudioEngine` | one source, one mono ring, one chain | becomes the rack; mode/transport move per-input |
| `audio.input_devices` | 1 channel a device | read `max_input_channels` |
| `analyzer.Analyzer.step` | a Python band loop over its own arrays | **WP F**: the rack owns the per-band arrays, an `Analyzer` is a view on its slice, one pooled step for all 256 bands (§6) |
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
| `tests/audio/test_reference_parity.py` | `np.array_equal` with `LegacyChain` | `allclose` at the measured bound (§7) |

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

Sized for the **16 analyzers × 16 bands** ceiling, so pooling (WP F) is in the
build and vectorising inside one analyzer (WP A) stays out (§6.2).

| WP | What | Size | Depends on |
|---|---|---|---|
| **B** | **Multichannel capture.** `audio-in` device kind, `max_input_channels` read, the 2-D channel bus, the file player and media mix as bus channels. One interface, no analyzer changes: analyzer 1 taps channel 1. **Starts with the hand checks** (§11): the 18i20 on the owner's Mac, and today's chain at 16 × 16 there, which decides F's place in the order (§6.1). | **2–3 d** | — |
| **C** | **The mixer.** Taps as `(channel, gain)`, the `M[A, C]` matmul, `[[analyzers]]` in `config.toml` with its watch, gains as shared meta params, the panel's tap strip. | **3–4 d** | B |
| **D** | **The rack and the naming.** `AudioRack` replaces `Host.audio`; the `band.<role>.{i}.*` parser; `lane@<role>`; `Device.send(reg, rack)`; `Router.modulate` taking the rack; `sink_values` qualified; the file-format mapping, backup and old-show test. | **5–7 d** | C |
| **F** | **Pool the band axis.** The rack owns one set of per-band arrays (256 long at the ceiling); each `Analyzer` is a view on its slice (`_reshape` already re-lays the arrays by index list); one pooled `step` runs each of the chain's ~45 operations once for every band; shapers grouped by `fn`, only `sprg` scalar. First the drift measurement that sets the parity tolerance (§7); then the test, the DECISIONS rows and ARCHITECTURE's audio row. Target: 16 × 16 under 1.2 ms a frame on the 2.30 GHz container. | **3–4 d** | D |
| **E** | **The panel.** An analyzer picker; the band editor, meters, strip and GRAPH node per analyzer; **the lane pickers for 256 lanes**, grouped by analyzer, which needs a design pass and a hand check before it is built; `graphview` one node an analyzer; which analyzer feeds `u_levels` and the bridge; the history ring only for the shown analyzer. | **5–8 d** | D |
| **G** | **Docs, decisions, hand checks.** ARCHITECTURE §1 and §5, DECISIONS' Audio section, DEBT for anything cut, the hand checks only the rig can answer (an 18i20 plugged in, sixteen analyzers running a set). | **1–2 d** | all |

**Total: 19–28 days.** Four to six weeks of one person's full attention;
call it **seven to ten weeks** at a realistic pace alongside everything else.
E is the least certain number: 3–4 days was the panel at 64 lanes, and four
times the lanes is a design problem, not a quantity (§11).

F and E both depend only on D, so they can run side by side.

Not in the build:

| WP | What | Size |
|---|---|---|
| ~~**A**~~ | Vectorise `Analyzer.step` inside one analyzer. Superseded by F: each analyzer would still pay the ~70 µs numpy floor, sixteen times (§6.2). | 2–3 d |

Cuts, if 19–28 days is too much:

- **B alone (2–3 d)** — an 18i20 the one analyzer can listen to on any one of
  its channels. No second analyzer, no mixer. The cheapest genuinely useful
  thing, and nothing in it is thrown away later.
- **B + C + D + F, no panel (13–18 d)** — sixteen working analyzers
  addressable from routes, the APC40 and a show, at ≈ 1 ms a frame, with the
  panel only able to edit analyzer 1. Usable at a rig driven from the desk.
- **F last or not at all** — if the Mac runs today's chain at 16 × 16 under
  ~1.5 ms (§6.1), F can wait without anything else changing.

## 10. Decisions wanted from the owner

Four open, two answered.

1. **The param spelling.** `band.<role>.{i}.{knob}` with a non-decimal role
   (§4, [Rec]), against `band.{a}.{i}.{knob}` with a numeric analyzer index
   and a segment-count parse. The first keeps `instance_of`'s invariant; the
   second keeps analyzer names out of the file format. With up to 16 × 16 × the
   band knobs in every saved show, this is the decision with the longest tail.
2. **One `audio-in` device per interface** (§3, [Rec]) — or the rack opens
   PortAudio itself and stays off the device list.
3. **Where the mix lives** (§5, [Rec]): channels and roles rig, gains shared
   meta, nothing in a patch.
4. **Which analyzer feeds `u_levels`** (the pattern shaders read 8 lanes) and
   **which goes out the bridge**. Simplest answer is analyzer 1; the
   alternative is a `band.shader` / `band.bridge` picker.

**Answered.**

5. ~~How many is the real target?~~ **Sixteen analyzers × sixteen bands**
   (the owner, 2026-12-04; it replaces eight × eight of 2026-12-01). §6 is the
   consequence: 4.69 ms a frame as the code stands, WP F in the build, 256
   lanes across the rack, and the sizing in §9.
6. ~~Keep the reference parity bit-exact?~~ **No** (the owner, 2026-12-04: no
   need for byte-identical outputs). The parity becomes a measured tolerance
   (§7), and F is plain numpy throughout.

## 11. Risks

- **Parity drift.** The chain carries state from frame to frame, so a
  last-bit difference compounds over a trace. The tolerance has to be measured
  over every golden trace (§7) and stay tight enough to catch a real
  regression; a bound picked by hand would either flake or hide bugs.
- **Shows are a file format.** `band.*` is shared meta, so every id decision
  reaches saved shows, and at 16 × 16 there are up to sixteen times as many
  band rows. The mapping, the backup and the end-to-end old-file test are not
  optional.
- **Hot reload.** The rack, the bus, the mix matrix and the pooled arrays are
  new fields on live objects, which hot reload does not backfill: these PRs
  say **restart**. New modules go into `hotreload.MODULES` beside `bands,
  analyzer, audio`.
- **The ceiling is load-bearing, and now it is the code's.** 16 bands is
  `N_MAX`, so the band count cannot grow without a code change. Cost is linear
  in `analyzers × bands`; after F an analyzer costs ≈ 0.04 ms plus ≈ 1.7 µs a
  band [Est], so raising the analyzer count is cheap in CPU and expensive in
  the panel.
- **The pooled numbers are extrapolated.** The 2026-12-01 prototype stopped at
  192 bands; 256 is a straight-line extension of two points [Est]. F's first
  step measures the real thing, and its 1.2 ms target is the check.
- **The device the owner actually has.** Everything above is measured on
  Linux containers with no interface attached. The 18i20's channel count,
  whether CoreAudio hands all 18 channels on one stream, the real block size
  and the real Mac cost of the rack at 16 × 16 are **hand checks**, and WP B
  starts with them.
- **PortAudio has no channel subset** in `sounddevice`'s plain API: the stream
  opens all 18 inputs and the selection happens in software. At 48 kHz that is
  6.9 MB/s, which is nothing, but it means an interface's full channel count
  is always being carried.
- **Lane sprawl in the UI — now the largest risk.** 256 lanes across the
  rack, sixteen analyzers of sixteen. A flat picker is unusable; even grouped
  by analyzer it is sixteen groups of sixteen. WP E needs a design and a hand
  check before it is built, and it is the most likely package to overrun.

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
