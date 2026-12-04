# Plan 99 — many analyzers over a multichannel interface

**A design, not a build** (2026-12-01, revised twice the same day; revised
twice more 2026-12-04). Asked for: work with a professional interface (the
Scarlett 18i20), have any number of analyzers each listening to an arbitrary
combination of individual line inputs, with basic mixer capabilities, and a
way to scale the analyzer count that stays cheap.

**Analyzers are the patch's, and a patch grows them as it wants** (the owner,
2026-12-04). A new patch starts with **one analyzer of eight bands**; the
performer adds analyzers as nodes, and bands up to **sixteen** an analyzer
(`N_MAX`, today's limit). This overturns the part of DECISIONS D1 that puts
"the analyzer" in the rig: an analyzer, its bands and its knobs become part of
the look, like a shape or an effect. Which socket an analyzer hears stays the
rig's, by name (§5).

**The ceiling is sixteen analyzers of sixteen bands a patch** — a peak the
performer chooses, not a default. Both decks run their patch every frame
(`app.frame`: the on-air pass, then `off_air_pass`), so the true peak is two
patches at 16 × 16: 512 bands, ≈ 9.4 ms a frame with the code as it stands
[Est from 4.69 ms per 16 × 16, M]. The everyday case — one analyzer of eight
on each deck — is ≈ 0.34 ms [M]. **WP F, pooling the band axis**, brings the
peak to ≈ 2 ms [Est] and is in the build, last, so the Mac measurement can
still move it (§6.1). The owner does **not** need bit-identical outputs
(2026-12-04), so the reference parity becomes a tolerance (§7). The GPU is
still the wrong tool (§6.3). The build is **24–35 days** (§9).

**The panel never shows every lane at once.** A picker lists only the
analyzers the patch has made, each with only the bands it has (§9, WP E).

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

- **The band count already grows and shrinks**: `control.add_band` /
  `remove_band` behind the `band.add` / `band.remove` triggers, up to
  `analyzer.N_MAX` (16). The default layout is `legacy_layout()`, **six**
  bands at the reference edges, which is also the parity anchor.
- **The analyzer is the rig's.** DECISIONS D1, the preset contract: the rig
  is "devices, tempo, the analyzer, the outputs …, and a preset never touches
  it". `band` is in `params.SHARED_META_GROUPS`, not `PATCH_GROUPS`, so its
  values are saved with the show and shared by both decks. A module preset of
  the `band` group (`patches/band/<slug>.json`, its `values` and its band
  `layout`) already exists, which is the nearest precedent for an analyzer
  travelling in a file.
- **Both decks modulate every frame.** `app.frame` runs
  `router.modulate(chain, …)` for the on-air deck and `off_air_pass` for the
  other, each with the one `chain`.

So the single analyzer is wired in at seven distinct seams: the engine, the
param namespace, the file tier, the lane scheme, the frame loop, the
`Device.send` protocol, and the panel.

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
                        the chain over ΣN bands (≤ 512: two decks at 16 × 16)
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
bus and the mix matrix, and **runs the analyzers both decks' patches declare**,
exposing `step(dt)` and `publish(sources)` the way `AudioEngine` does now.
One rack per rig; the analyzers in it are the patches'. A patch load adds and
drops analyzers in the rack the way it adds and drops effect nodes.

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
readable. With analyzers in the patch, the second one is made the way plan 92
makes `shape.2`: a second node of the kind, and a spawn into a host that has
one lands its own as the next free instance.

### Lanes [V]

`routing_sources.QUALIFIER` gives a scheme a second head of its own
(`axis@p2`: its own Sources key, feed, labels, rests and names), and
`Sources.resolve` strips a qualifier that names the primary.

- analyzer 1: `lane:3` — **unchanged**, so `bindings.json`, every patch and
  every show keep working with no migration of their route rows
- a second analyzer: `lane@<name>:3`, where `<name>` is decision 1

Lanes are per deck, as the deck's params are: each deck's `Router` resolves
`lane:` against its own patch's analyzers.

### Params: the collision, and the way round it

`params.instance_id` is the naming rule for a second node (`fx.acid.2.mix`,
`ghost.2.alpha`), and `instance_of` reads it back on the rule that **"a purely
decimal segment right after the prefix is the marker"**.

`band.*` breaks that rule: the segment right after `band.` is already the band
index. `band.2.atk` is band 2's attack today, so `band.2.3.atk` for
analyzer 2 band 3 is only distinguishable by segment count — and
`analyzer.scene_rows` parses on `len(parts) == 3`. That is the one real
naming hazard in this plan, and decision 1 (§10) settles it:

- **A name the patch gives the analyzer** (`band.kick.3.atk`, `lane@kick:3`),
  a non-decimal name refused if decimal, which keeps `instance_of`'s
  invariant. Analyzer 1 stays `band.{i}.{knob}`. The name is the patch's, set
  when the node is added and renamable in GRAPH; renaming renames its params
  and its rows, as renaming a device's role does.
- **A number, the patch-instance way** (`band.2.3.atk`, `lane@2:3`), matching
  `shape.2`, with one parser that reads three segments as analyzer 1 and four
  as analyzer *a*. No names to choose, but `instance_of` needs a special case
  for `band`.

[Rec] The name: it is what a performer will read on a route ("kick 3", not
"2 · 3"), and the invariant stays whole. One parser (`band_id` / `band_of`)
beside `instance_id`, used by `build_bands`, `scene_rows`, `scene_strip`,
`groupwords` and `part_of`.

`apc40.SHIFT_FADERS` hard-codes `band.{i}.post` for `i in range(6)`, and
`_note("band.select", …)` for six. Those stay analyzer 1's first six bands of
the on-air deck; nothing in the APC40 map changes.

## 5. Where the mix lives

**The owner has ruled that analyzers are the patch's** (2026-12-04). A look
that named the owner's sockets would not open on another rig, so the line is
drawn between *what an analyzer hears* by name and *which socket that name
is*:

- **The rig names its inputs.** An `[[inputs]]` table in `config.toml`
  (watched and re-read like `[[devices]]`) maps a name to a bus channel:
  `kick = "scarlett:1"`, `vox = "scarlett:5"`, `room = "mix"`. Which mic is
  plugged into which socket is the rig's, as D1 says.
- **The patch's analyzer taps names, with a gain each**: `kick × 1.0,
  room × 0.3`. Its taps, its band layout, its knobs, its trim / drive /
  dynamics are patch params and the patch's layout, so a preset carries them,
  each deck has its own, and undo covers them as it covers any patch param.
- **A tap whose name the rig does not have** is silent, and the analyzer's
  node and the SYSTEM line say which name is missing; a patch whose taps all
  miss hears the rig's default input (today's `mic` / `file` / `mix` choice),
  so an old look on a new rig still moves.
- **A new analyzer** taps the default input at gain 1.

## 6. Efficiency: pool the band axis (WP F) [M]

**The ceiling is sixteen analyzers of sixteen bands a patch** (the owner,
2026-12-04; the 8 × 8 of 2026-12-01 is replaced), and both decks run their
patch. One 16 × 16 patch costs **4.69 ms a frame with the code as it stands**
(§2), two ≈ 9.4 ms — so, unlike at 8 × 8, **WP F is in the build**, last. §6.1 is the budget, §6.2 the measurements behind
pooling, §6.3 why not the GPU.

### 6.1 The budget

On the 2.30 GHz container; the Mac column is the 2–3× hand check, not a
measurement. Both decks run their patch's analyzers every frame, so each row
is the frame's total:

| both decks' patches | today's code | + WP F | Mac, today's code |
|---|---|---|---|
| **1 × 8 each (the default)** | **0.34 ms** [M] | — | ≈ 0.1–0.2 ms |
| 16 × 16 on one deck, 1 × 8 on the other | 4.86 ms [M+Est] | ≈ 1.1 ms [Est] | 1.6–2.4 ms |
| **16 × 16 on both (the peak)** | **≈ 9.4 ms** [Est] | **≈ 2.0 ms** [Est] | 3.1–4.7 ms |

Where the F figures come from: the front end stays a loop, 0.036 ms an
analyzer [M] (batching the FFT is slower, §6.2). The pooled chain was
prototyped on the 2.10 GHz container at 0.20 ms for 64 bands and 0.42 ms for
192 [M]: ≈ 0.09 ms plus ≈ 1.7 µs a band, a little less on the faster container
and with the per-band transcendentals in numpy (§7). At the peak that is
1.15 ms of front end and ≈ 0.8 ms of chain [Est]. **WP F's first step
re-measures this on a real pooled chain**, and its target is **the peak under
2.5 ms a frame on the 2.30 GHz container**.

**One analyzer, one FFT per input mix.** The front end depends only on what
an analyzer hears, not on its bands. Two analyzers with the same taps and
gains — the same look on both decks, or two analyzers splitting one input into
different band sets — can share one `Analyser`. The rack keys front ends by
their tap set. [Rec] in WP F: at the peak with both decks on one look it halves
the front end, and it costs a dict.

**What F buys:** ≈ 7 ms a frame back at the peak on the container (≈ 2.5–4 ms
on a Mac [Est]) for 3–4 days, against heavy scenes the GPU-cost work measured
at ~32 ms a frame. Nothing at the default: 1 × 8 a deck costs 0.34 ms either
way.

**Its place in the order.** The default case does not need F, so it is the
build's **last** package. If WP B's hand check finds the peak under ~2 ms on
the owner's Mac as the code stands, F can wait without anything else
changing: the state is already per-band numpy arrays.

**The history ring only for the analyzer whose heat map is on screen** is
worth taking in WP E: a few lines, 0.004 ms an analyzer on this container.

**The one number to watch.** The chain is linear in total bands across both
decks and nothing else. 16 bands is `N_MAX`, so the band ceiling is also the
code's; after F each analyzer adds ≈ 0.04 ms (its front end, unless it shares
one) plus ≈ 1.7 µs a band [Est].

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
it is ≈ 1.0 ms against 4.69 for one patch on the faster container, and the
peak is two (§6.1), which is.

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

**The work is far too small for a GPU.** The peak is 512 band states of
scalar arithmetic — 512 lanes of occupancy on a device built for tens of thousands,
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
| `analyzer.Analyzer.step` | a Python band loop over its own arrays | **WP F**: the rack owns the per-band arrays, an `Analyzer` is a view on its slice, one pooled step for every band of both decks (§6) |
| `analyzer.scene_rows` / `scene_strip` | `band.{i}.{key}`, 3 segments | the name parser, §4 |
| `params.build_meta` / `build_bands` | one `chain()`, one `band.*` block | per analyzer, rebuilt per analyzer |
| `params.SHARED_META_GROUPS` / `PATCH_GROUPS` | `band` is shared meta, saved with the show | `band` moves to `PATCH_GROUPS`: each deck's, saved in the preset (WP H) |
| `analyzer.legacy_layout` as the default | a new analyzer is six bands | a new `default_layout()` of eight; `legacy_layout` stays the parity anchor (WP H) |
| `loadable` / the preset schema, DECISIONS D1 | a preset never holds the analyzer | a preset holds its analyzers; a schema step that writes the show's analyzer into every old preset (WP H) |
| `graph` / `patches` node kinds | one fixed `analyzer` node | a patch node kind with instances, added from GRAPH, spawned as the next free one (WP H) |
| `control.Control` | one `chain`, one `selb`, one `on_layout` | per deck and per analyzer; a selected *analyzer* beside `selb` |
| `app.frame` | `audio.step`, one `chain` into `modulate`/`send`/`bands` | rack step; a named analyzer for the shader |
| `routing.Router.modulate(analyzer, …)` | one analyzer's `lanes` | a rack, or a dict of lanes by scheme |
| `routing.sink_values`, `sink_spec` | `lane:<i>`, `lane:*` | `lane@<name>:<i>`, `lane@<name>:*` |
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

| WP | What | Size | Depends on |
|---|---|---|---|
| **I** | **Eight bands by default.** `default_layout()` of eight bands for a new analyzer and a new show; `legacy_layout()` stays the parity anchor and the `legacy6` loadable. A saved show keeps the bands it has (its layout lands first). Stands alone and can ship first. | **0.5–1 d** | — |
| **B** | **Multichannel capture.** `audio-in` device kind, `max_input_channels` read, the 2-D channel bus, the file player and media mix as bus channels, `[[inputs]]` naming them. One interface, no analyzer changes. **Starts with the hand checks** (§11): the 18i20 on the owner's Mac, and today's chain at 16 × 16 there, which decides F's place (§6.1). | **2–3 d** | — |
| **C** | **The mixer.** Taps as `(input name, gain)`, the `M[A, C]` matmul rebuilt when a tap or `[[inputs]]` changes, a missing name silent and said, the all-missing fallback to the default input (§5). | **3–4 d** | B |
| **D** | **The rack and the naming.** `AudioRack` replaces `Host.audio`; the `band.<name>.{i}.*` parser; `lane@<name>`; `Device.send(reg, rack)`; `Router.modulate` taking the deck's analyzers; `sink_values` qualified. | **5–7 d** | C |
| **H** | **Analyzers in the patch.** `band` from shared meta to `PATCH_GROUPS`; an analyzer node kind with instances, added from GRAPH and spawned as the next free one (plan 92's machinery); a patch load adding and dropping analyzers in the rack; a preset schema step that writes the show's current analyzer into every old preset, a backup before the first rewrite, the mapping and an end-to-end old-file test; module presets of the `band` group as patches of one analyzer; DECISIONS D1 amended. | **5–8 d** | D |
| **E** | **The panel.** The analyzer section shows the selected analyzer node (editor, meters, strip, history ring only for it); add and remove analyzer from GRAPH, add and remove band as today; one GRAPH node an analyzer, one port a band; **lane pickers that list only the patch's analyzers, each with only its bands**, folded by analyzer; which analyzer feeds `u_levels` and the bridge. | **4–6 d** | H |
| **F** | **Pool the band axis.** The rack owns one set of per-band arrays across both decks' analyzers; each `Analyzer` is a view on its slice (`_reshape` already re-lays the arrays by index list); one pooled `step` runs each of the chain's ~45 operations once for every band; shapers grouped by `fn`, only `sprg` scalar; front ends shared by tap set. First the drift measurement that sets the parity tolerance (§7); then the test, the DECISIONS rows and ARCHITECTURE's audio row. Target: the peak under 2.5 ms on the 2.30 GHz container. | **3–4 d** | D |
| **G** | **Docs, decisions, hand checks.** ARCHITECTURE §1 and §5, DECISIONS' Audio section and D1, DEBT for anything cut, the hand checks only the rig can answer (an 18i20 plugged in, a set played with several analyzers on each deck). | **1–2 d** | all |

**Total: 24–35 days.** Five to seven weeks of one person's full attention;
call it **nine to twelve weeks** at a realistic pace alongside everything else.
H is the least certain number: it moves a group across file tiers, and every
saved preset with it.

Order: I any time; B → C → D; then H → E and F side by side; G last. F is
last in priority, not in dependency: it can be cut without touching the rest.

Not in the build:

| WP | What | Size |
|---|---|---|
| ~~**A**~~ | Vectorise `Analyzer.step` inside one analyzer. Superseded by F: each analyzer would still pay the ~70 µs numpy floor (§6.2). | 2–3 d |

Cuts, if 24–35 days is too much:

- **I alone (0.5–1 d)** — eight bands for every new show, today.
- **I + B (3–4 d)** — eight bands, and an 18i20 the one analyzer can listen
  to on any one of its channels. Nothing in it is thrown away later.
- **I + B + C + D (11–15 d)** — several analyzers, still the rig's and shared
  by both decks as today, configured in `config.toml`, addressable from routes.
  H then moves them into the patch without redoing anything.
- **Without F (−3–4 d)** — everything else, at up to ≈ 9.4 ms a frame at the
  peak and 0.34 ms at the default.

## 10. Decisions wanted from the owner

Four open, four answered.

1. **How a second analyzer is named** (§4): a name the patch gives it
   (`band.kick.3.atk`, `lane@kick:3`, [Rec]), or a number like `shape.2`
   (`band.2.3.atk`, `lane@2:3`). Every route and saved preset carries it, so
   this is the decision with the longest tail.
2. **One `audio-in` device per interface** (§3, [Rec]) — or the rack opens
   PortAudio itself and stays off the device list.
3. **Which analyzer feeds `u_levels`** (the pattern shaders read 8 lanes) and
   **which goes out the bridge**. Simplest answer is the on-air deck's
   analyzer 1; the alternative is a per-patch picker.
4. **What an old preset gets when it is migrated** (WP H): the show's current
   analyzer written into every old preset ([Rec]: every old look moves as it
   did the day it was saved, or as near as the show allows), or the new
   default of one analyzer of eight bands.

**Answered.**

5. ~~How many is the real target?~~ **Up to sixteen analyzers × sixteen bands
   a patch** (the owner, 2026-12-04), a peak the performer chooses.
6. ~~Keep the reference parity bit-exact?~~ **No** (the owner, 2026-12-04).
   The parity becomes a measured tolerance (§7).
7. ~~Rig or patch?~~ **The patch** (the owner, 2026-12-04): analyzers, their
   bands and their knobs are the look's, each deck's, saved in the preset;
   DECISIONS D1 is amended for it. Which socket a name means stays the rig's
   (§5).
8. ~~What does a patch start with?~~ **One analyzer of eight bands**; more
   analyzers are added as nodes, more bands up to sixteen (the owner,
   2026-12-04).

## 11. Risks

- **Moving a group across file tiers.** `band` goes from the show to the
  preset, so every saved preset and show is touched. The schema step, the
  backup, the mapping and the end-to-end old-file test are not optional, and
  a look saved before must still move as it did (decision 4).
- **Two decks, two sets.** Both decks run their patch every frame, so the peak
  is two patches' worth of analyzers. F and the shared front ends are the
  answer; until F, a performer who builds 16 × 16 on both decks pays ≈ 9.4 ms
  on the container.
- **Parity drift.** The chain carries state from frame to frame, so a
  last-bit difference compounds over a trace. The tolerance has to be measured
  over every golden trace (§7) and stay tight enough to catch a real
  regression.
- **Hot reload.** The rack, the bus, the mix matrix and the pooled arrays are
  new fields on live objects, which hot reload does not backfill: these PRs
  say **restart**. New modules go into `hotreload.MODULES` beside `bands,
  analyzer, audio`.
- **Eight bands by default changes what a new show does.** `u_levels` reads
  the first eight lanes, so a new show's pattern shaders get two more live
  lanes than today's six; the APC40's shift faders stay on the first six.
  Saved shows keep their own band count.
- **The pooled numbers are extrapolated.** The 2026-12-01 prototype stopped at
  192 bands; 512 is a straight-line extension of two points [Est]. F's first
  step measures the real thing.
- **The device the owner actually has.** Everything above is measured on
  Linux containers with no interface attached. The 18i20's channel count,
  whether CoreAudio hands all 18 channels on one stream, the real block size
  and the real Mac cost are **hand checks**, and WP B starts with them.
- **PortAudio has no channel subset** in `sounddevice`'s plain API: the stream
  opens all 18 inputs and the selection happens in software. At 48 kHz that is
  6.9 MB/s, which is nothing, but an interface's full channel count is always
  being carried.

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
