# Plan 99 — analyzers as devices, any number, from any audio source

**A design, not a build** (2026-12-01; rewritten 2026-12-04 from the owner's
answers that day). Asked for: work with a professional interface (the
Scarlett 18i20), have many analyzers each listening to individual line inputs
or internal sources, with basic mixer capabilities, at a cost that stays
cheap — and **spawn a whole interface's worth of analysis at once**: one group
that brings the Scarlett and its 18 channels' analyzers, set up for their use.

The shape, in the owner's words and decisions (§10 has each):

- **An analyzer is a device.** It is pointed at any audio interface or
  internal source, and named and configured for what it is used for: `kick`,
  `vox`, `room`. It belongs to the **environment** (what is plugged in;
  DECISIONS D1), not to a look, so **switching patches never touches the
  audio analysis**.
- **Devices can be members of node groups**, and a group can be spawned. A
  "Scarlett 18i20" group brings the interface and its 18 analyzers; device
  members land in the environment, the rest of the group in the deck's patch.
- **A new analyzer has six bands** (today's layout), **up to sixteen**
  (`N_MAX`, today's limit).
- **The budget is 256 bands across the environment** — 16 × 16, 32 × 8, or
  18 × 6 plus room — at **about 1 ms a frame** on the test container once the
  band processing is pooled and the FFT runs once per input channel (WP F,
  §6). Today's code would take 4.3–5.6 ms for 256 bands.
- **Byte-identical outputs are not needed**, so the reference parity becomes a
  measured tolerance (§7).

The build is **22–33 days** (§9). Five decisions are open (§10).

Tags: **[V]** read in the code, **[M]** measured (Linux containers, numpy
2.5.3 — a Mac will differ, so the Mac numbers are a hand check, not an
assumption), **[Est]** extrapolated from measurements, not itself measured,
**[Rec]** a recommendation the owner has not ruled on.

Two containers measured this plan: an Intel Xeon at 2.10 GHz (2026-12-01,
§2's first table and §6.2) and one at 2.30 GHz (2026-12-04, everything else),
about 25 % faster on this workload. Compare numbers within one table.

---

## 1. What exists today [V]

One source, one spectrum, one chain, one set of lanes.

- `audio.AudioEngine` holds **one live source at a time** — `mic`, `file` or
  `mix` (`self.mode`) — one mono `_Ring`, one `Analyser`, one `Analyzer`
  (`self.chain`). `start_mic` / `start_file` / `start_mix` each call `stop()`
  first. `sd.InputStream(device=…, channels=1, …)` opens exactly one channel.
- `input_devices()` lists input-capable devices as `{index, name, loopback}`.
  It does not read `max_input_channels`; nothing downstream knows a device has
  more than one channel.
- `Analyser` keeps the last `FFT_SIZE` (4096) mono samples and returns one
  smoothed dB spectrum a frame (`float_frequency_data`: window, `rfft`,
  magnitude, smoothing, `20·log10`).
- `Analyzer` is N-band (1–16, `N_MAX`) and keeps **per-band state in numpy
  arrays** (`_SEEDS`: `env`, `fast`, `slow`, `fpk`, `peak`, `val`, `avg`,
  `dvr`, `norm`, `inp`, `out`). `step()` nonetheless walks the bands in a
  Python `for` loop with scalar `math` calls. `_reshape` re-lays every
  per-band array along an index list.
- **The band count already grows and shrinks**: `control.add_band` /
  `remove_band` behind the `band.add` / `band.remove` triggers. The default
  layout is `legacy_layout()`: **six** bands at the reference edges, also the
  parity anchor.
- The lanes are the `lane:` scheme. `AudioEngine.publish` writes
  `sources.labels["lane"]`; `Router.modulate(chain, …)` takes **one** analyzer
  and reads `analyzer.lanes / CEIL`. `lane` is in
  `routing_sources.MODULATOR_SCHEMES`, "the schemes no controller feeds".
- `Host.audio` is built once in `app.main`. `frame()` calls `audio.step(dt)`,
  `audio.publish(sources)`, then passes the one `chain` to `router.modulate`
  (the on-air deck), `off_air_pass` (the other deck), `devs.send` and, through
  `app._bands`, `renderer.bands`.
- `band.*` is a **shared meta group** (`params.SHARED_META_GROUPS`): saved
  with the show, shared by both decks, rebuilt by `build_bands()` whenever the
  layout changes. Ids are `band.{i}.{knob}` plus the `band.sel.*` views. A
  module preset of the `band` group (`patches/band/<slug>.json`: its values
  and its band `layout`) already exists.
- **The analyzer is the environment's** (DECISIONS D1: the session makes the
  environment ready — "devices, tempo, the analyzer, the outputs …" — and a
  preset never touches it).
- **Devices** are `[[devices]]` entries in `config.toml`, each with a `role`
  ("Roles, not serials"); `devices.kinds()` lists the kinds, and adding one is
  never an edit to `app.py`. The registry gives hot-plug, per-entry retry, a
  SYSTEM line and `config.toml`'s watch. A role the environment lacks leaves
  its rows dormant, with a grey placeholder on GRAPH. **Nothing in the app
  writes `config.toml`**: the list is read and watched only.
- **Groups and spawns** (plans 50, 92): a group is a patch of its members; a
  spawn lands them in the host, taking the next free instance names. Groups
  hold the kinds in `patches.MAY_HOLD` and refuse `FIXTURE_KINDS` (an
  output, a media channel). Devices are no patch node at all: GRAPH draws
  device nodes from the environment.

So the single analyzer is wired in at seven seams: the engine, the param
namespace, the lane scheme, the frame loop, the `Device.send` protocol, the
device registry (it is not in it) and the panel.

## 2. What it costs today [M]

On the 2.10 GHz container (2026-12-01):

| analyzers × bands | ms/frame | front end | history | band loop |
|---|---|---|---|---|
| 1 × 8 | 0.26 | 0.05 | 0.02 | 0.19 |
| **8 × 8** | **1.90** | 0.38 | 0.20 | 1.34 |
| 8 × 16 | 3.86 | 0.38 | 0.20 | 3.28 |
| 12 × 16 | 5.31 | 0.57 | 0.30 | 4.44 |

On the 2.30 GHz container (2026-12-04), the real `Analyser.feed` +
`Analyzer.step`, layouts built with `add_band` / `remove_band`:

| analyzers × bands | total bands | ms/frame | front end |
|---|---|---|---|
| 1 × 6 (today's default) | 6 | 0.15 | 0.04 |
| 8 × 5 | 40 | 0.98 | 0.30 |
| 8 × 8 | 64 | 1.38–1.42 | 0.29 |
| 18 × 6 (a Scarlett, defaults) | 108 | 2.64 | 0.66 |
| 18 × 8 | 144 | 3.20 | 0.63 |
| 16 × 16 | 256 | 4.33–4.69 | 0.56 |
| 32 × 8 | 256 | 5.56 | 1.12 |

Two costs, both linear:

- **The band loop, ≈ 15 µs a band** on this container — the total band count,
  however it is split.
- **The front end, ≈ 0.036 ms an analyzer** — its FFT, magnitude, smoothing and
  dB. This is why 32 × 8 costs more than 16 × 16 at the same 256 bands.

An M-series Mac should run this 2–3× faster; that is a hand check. It is not a
numpy problem; it is a Python-loop problem and a one-FFT-per-analyzer problem.

## 3. The shape: sources → engine → analyzer devices

```text
 audio-in device "scarlett" (18 ch)    internal: file player (L, R), media mix
          │ its own bus                           │ their own bus
          ▼                                       ▼
   one FFT per channel some analyzer hears  (FFT is linear: a mix's spectrum
          │                                  is the same mix of its channels')
          ▼
   per analyzer: its taps' gains → its magnitude, smoothed
          │  band weights W[ΣN, bins], linear power, no dB round trip
          ▼
   the pooled chain over every band in the environment (≤ 256)
          │
          ▼
   lanes, published per analyzer device: lane:3 (the primary), lane@<id>:3
```

**Source devices.** An `audio-in` device kind, one per interface (`role =
"scarlett"`, `device = "Scarlett 18i20"`), opening all its channels on one
stream (PortAudio has no channel subset) into **its own** 2-D ring (`frames ×
C`). The file player and the media mix become internal source devices the same
way (`file:L`, `file:R`, `mix`). Channels are named `<source>:<n>`.

**Analyzer devices.** An `analyzer` device kind: a role (its name), a list of
taps `(channel, gain)` — **all from one source device**, because two
interfaces run on two clocks and would drift (§11) — and its band layout and
knobs. Gain 0 is mute; the analyzer's trim already exists (`Analyzer.trim`).
No pan, no per-tap EQ, no sends.

**The engine.** The thing that replaces `Host.audio`. It owns the source
buses, the FFTs, the per-analyzer front ends and the pooled band arrays, and
steps once a frame. **An analyzer device is a view onto its slice of the
engine**, not a processor of its own: 32 devices each running their own FFT
and band loop would cost what today's code costs (§2). Both decks read the one
engine; nothing is per deck.

**The primary analyzer** is today's: lanes `lane:3`, params `band.3.atk`,
unprefixed. Every saved show, patch, `bindings.json` row and APC40 mapping
keeps meaning what it means now. Which device is primary is decision 3.

## 4. Addressing [V]

### Ids and names

Each analyzer device has **an id, fixed when it is made, and a role, its name,
which can change**. The id is a slug of the role it was made with (`scar-1`);
renaming `scar-1` to `kick` changes what every panel, picker and GRAPH node
says and nothing that is stored. Routes, params and saved files carry the id.

- lanes: `lane@scar-1:3`, through the existing `routing_sources.QUALIFIER`;
  `Sources.resolve` already strips a qualifier naming the primary
- params: `band.scar-1.3.atk`; the primary keeps `band.3.atk`

The id may not be purely decimal, so `instance_of`'s rule ("a purely decimal
segment right after the prefix is the marker") holds, and `band.2.atk` stays
the primary's band 2. Ids and roles may not contain `.`, `@` or `:`, which the
grammar uses; `-` is the separator (the existing `hands-daw` role). One parser
(`band_id` / `band_of`) beside `instance_id`, used by `build_bands`,
`scene_rows`, `scene_strip`, `groupwords` and `part_of`.

### Bands keep their number

A route says `lane@scar-1:3`. If band 3 were an index, inserting a band below
it in `scar-1` would silently move every route on it, in every patch — and
with analyzers shared across patches, an edit made for one look would break
another. [Rec] **A band's number is its identity for life**: a new band takes
the next free number, a removed one leaves a gap, and the editor's order is
separate from the numbers. `_reshape` already re-lays arrays by an index list,
so the engine keeps the order and the ids apart. An old show's bands are
numbered as they are listed, so nothing migrates. Removing a band that routes
use says which patches use it (decision 5 is the alternative: routes name the
band).

`apc40.SHIFT_FADERS` hard-codes `band.{i}.post` for `i in range(6)` and
`band.select` for six. Those stay the primary's first six bands.

## 5. Where things are saved

- **Identity and source** — id, role, kind, taps: the device entry. Hand-made
  ones in `config.toml`'s `[[devices]]`, as today. Ones a spawn or the panel
  makes need a place the app may write, which is new (decision 1).
- **Analysis settings** — layout, band knobs, trim, drive, dynamics: shared
  meta params keyed by id, saved with the show, as `band.*` is today; one undo
  stack, the meta controller's. Analyzer presets (`patches/band/<slug>.json`)
  load onto any analyzer device. (Decision 2 is the alternative: settings in
  the device's entry.)
- **Nothing analyzer-shaped is in a patch**, except routes from its lanes and
  the group members that spawn devices (§8). A patch on an environment without
  `kick` leaves the routes from `kick` dormant, with a grey placeholder, as for
  any missing device.
- [Rec] **An analyzer's settings are not route targets.** They are shared by
  both decks, so a route in the on-air patch moving `kick`'s attack would
  change the off-air look's analysis. They move from the panel, the APC40 and
  analyzer presets.

## 6. Efficiency: pool the bands, one FFT per channel (WP F)

### 6.1 The budget at 256 bands

On the 2.30 GHz container; the Mac column is the 2–3× hand check.

| | today's code [M] | + WP F [Est] | Mac, + WP F [Est] |
|---|---|---|---|
| 1 × 6 (default) | 0.15 ms | — | — |
| 18 × 6 (a Scarlett) | 2.64 ms | ≈ 0.85 ms | ≈ 0.3–0.4 ms |
| 16 × 16 | 4.33–4.69 ms | ≈ 1.0 ms | ≈ 0.35–0.5 ms |
| 32 × 8 | 5.56 ms | ≈ 1.15–1.35 ms | ≈ 0.4–0.65 ms |

What WP F is, in three parts:

1. **Pool the band axis.** The engine owns one set of per-band arrays for every
   analyzer device; one pooled `step` runs each of the chain's ~45 operations
   once over all bands, instead of a Python loop per band. Prototyped at 0.20
   ms for 64 bands and 0.42 ms for 192 on the 2.10 GHz container [M] (§6.2):
   about 0.4 ms for 256 here [Est].
2. **One FFT per input channel, not per analyzer.** The FFT is linear, so a
   mix's spectrum is the same mix of its channels' spectra. Prototyped with 32
   analyzers over 21 channels [M]:

   | step | cost |
   |---|---|
   | 21 channel FFTs (window + `rfft`) | 0.43 ms |
   | analyzers on one channel each: magnitude and smoothing once per channel, scaled by gain; band power as one weighted sum | 0.33 ms |
   | every analyzer a different mix (complex mix, magnitude, smoothing per analyzer) | 0.51 ms |
   | the same, but each analyzer's whole spectrum to dB as today | 0.64 ms |

   Analyzers on the same channel — `kick-sub` and `kick-click` both on input 1
   — share its FFT and smoothing completely.
3. **No dB round trip.** Band power is `W @ power` over the linear smoothed
   magnitude, with `W` rebuilt on a layout change; the dB spectrum is computed
   only for the analyzer whose heat map is on screen, and the history ring
   only for it.

And one free saving: **a silent channel is skipped.** A channel under a noise
floor for a second skips its FFT and its analyzers' lanes rest. Spawning all
18 analyzers with six mics plugged in then costs about six analyzers.

**WP F's first step measures the real thing**, and its target is **256 bands
under 1.5 ms a frame on the 2.30 GHz container**, 32 × 8 included.

**What it buys:** about 3.5–4.5 ms a frame back at 256 bands on the container
(≈ 1.2–2 ms on a Mac [Est]), against heavy scenes the GPU-cost work measured at
~32 ms a frame. Nothing at the default (one analyzer, 0.15 ms). If WP B's hand
check finds 18 × 6 under ~1 ms on the owner's Mac with today's code, F can be
the last package or wait; the state is already per-band numpy arrays, so
waiting costs nothing.

### 6.2 Pooling: the measurements [M]

On the 2.10 GHz container. A prototype of the real op sequence over a flat
band axis, with every transcendental of a per-band value left scalar (which §7
no longer requires), chain only:

| chain cost | 1 × 8 | 8 × 8 | 1 × 16 | 12 × 16 |
|---|---|---|---|---|
| today, per-analyzer Python loop | 0.19 ms | 1.34 ms | 0.39 ms | 4.44 ms |
| vectorised **inside** each analyzer | 0.14 ms | ≈ 1.1 ms | 0.18 ms | ≈ 2.1 ms |
| **pooled** across all analyzers | — | **0.20 ms** | — | **0.42 ms** |

Vectorising inside one analyzer barely pays: roughly 45 numpy calls at
~1.5 µs of fixed overhead each is a ~70 µs floor per analyzer whatever its band
count. Pooling pays that floor once for the environment. That is why
vectorising inside one analyzer (the old WP A) is not in the build.

**Batching the FFT is not a saving.** `np.fft.rfft` over an `(A, 4096)` array
is *slower* than A separate 1-D transforms — 0.385 ms against 0.304 ms at
A = 12 — on either axis order. Fewer FFTs (one per channel) is the saving, not
batched ones.

### 6.3 The GPU [V]

**No.** Three independent reasons, each sufficient:

- **No compute shader on this renderer.** `app.py` asks GLFW for OpenGL 3.3
  core and every shader is `#version 330`; macOS caps OpenGL at 4.1 and
  compute arrived in 4.3. The only GPU compute in the project is `dream.py`,
  through torch MPS, in a worker, allowed to be a frame or two late.
- **The lanes must be back on the CPU in the same frame.** `Router.modulate`
  reads them between the sources' feed and `reg.apply()`. The project's best
  measured round trip is `dream.py`'s zero-copy MPS path, 0.9 ms; a
  `torch.mps.synchronize()` alone is hundreds of microseconds. The sync costs
  more than all the work (≈ 0.4 ms pooled at 256 bands).
- **The work is far too small.** 256 band states and at most ~21 4096-point
  FFTs is launch-bound on a GPU, and the samples would have to go up and the
  bins come down every frame.

It would also compete with the renderer, which is the frame's real
bottleneck. A GPU would be right for thousands of bands, or for lanes that
only ever fed `u_levels` and never a param. Neither is this.

Better levers than a GPU if numpy ever stops being enough: a scalar JIT on
the band loop (numba or Cython — a build dependency, a compile at first import,
and no hot reload), then a worker thread (least attractive: the arrays are too
small for numpy to release the GIL usefully, and the lanes would be a frame
late).

## 7. Parity: a tolerance, not bit-exact [M]

**The owner does not need bit-identical outputs** (2026-12-04). WP F rewrites
`Analyzer.step` and the front end, so the reference parity becomes a
tolerance.

What stands today:
`tests/audio/test_reference_parity.py::test_the_legacy_layout_moves_bit_for_bit_like_the_reference_chain`
asserts `np.array_equal` against the frozen `LegacyChain`, and DECISIONS
carries "A `legacy6` loadable patch reproduces the reference chain on the
golden traces" and "AUTO is the reference chain, bit for bit".

Why a vectorised chain cannot meet that, over 200 000 samples across the
chain's own ranges: numpy's `exp` differs from `math.exp` in the last bit on
5.3 % of inputs, `expm1` on 4.9 %, `log10` on 2.2 %; `sqrt`, `*`, `+`, `/` are
identical. The per-channel FFT and the linear band power change rounding too.

What WP F does:

- **Everything goes to numpy**, the per-band transcendentals included. The
  shapers vectorise by grouping bands by `fn` — `lin`, `sqrt`, `sq`, `cube`,
  `curv`, `gate`, `inv`, `hold`, `chop`, `s&h`, `slew`, `trem` (`np.sin`).
  Only `sprg` (`motion.spring`) stays a scalar loop over the bands that use it.
- **The tolerance is measured, not picked.** The chain has memory (envelopes,
  running peaks, averages), so a last-bit difference is carried frame to
  frame. F first runs the new engine against `LegacyChain` over every golden
  trace and records the worst drift; the bound is set just above it, and it
  must still fail a real regression (a wrong coefficient, a band off by one).
- **In the same PR**: the test becomes `allclose` at that bound and is renamed
  for what it checks; the two DECISIONS rows say "within the stated
  tolerance"; ARCHITECTURE's audio row follows.

## 8. Devices in node groups

A group may hold device members: an interface, analyzers, any device kind.
**A member lands in the tier its kind belongs to.**

- **Spawning a group**: its patch members (effects, routes, macros) land in
  the deck's patch, as today; its device members land in the environment.
- **A device member is landed once.** If the environment already has a device
  with that id, the spawn uses it and makes no copy — so spawning the same
  group on both decks, or again tomorrow, is safe and the running analyzers
  are never reset. If the existing device is set up differently, the spawn
  says so and keeps the environment's, unless the performer chooses the
  group's.
- **A second physical interface** of the same kind is an explicit choice
  ("add another Scarlett"), which prefixes the new members' ids (`scar-b-1`).
- **Removing a group from a patch leaves its devices.** Something else may use
  them. Removing devices is an environment action, and the routes on them go
  dormant, never deleted: spawn the group again, or plug the interface back
  in, and they come back.
- **GRAPH draws device members inside the group's frame**, folded by default
  ("Scarlett 18i20", one node); unfolded, one analyzer node per device, one
  port per band.
- **Unplugging** the Scarlett makes its analyzers "waiting for scarlett", their
  lanes resting, the group node grey — the registry's lost-device behaviour,
  with one new thing: a device that depends on another device.

Two layers of group fall out of this without a new concept:

- **An interface group** says what the hardware is: the Scarlett's 18
  channels, which are mic, line, S/PDIF or ADAT, and one analyzer per channel
  with generic names (`scar-1` … `scar-18`), six bands, full range. It is
  right at every gig.
- **A use group** says what is plugged in tonight: `kick` on input 1 with a
  kick analyzer preset, `vox` on input 5. It refers to the interface group's
  devices, renames them and loads presets onto them.

Shipped with the build: **Scarlett 18i20**, and **FL Studio via BlackHole 16**
(FL's mixer outputs routed to a virtual 16-channel device, which is just
another interface; the DAW plugin of plan 95 carries controls, not audio).

## 9. Work packages and magnitude

Sizes are **engineering days of focused work including tests**, with the house
rules honoured (a DECISIONS row per decision, ARCHITECTURE's tables updated, a
hand check where only a person at the environment can judge).

| WP | What | Size | Depends on |
|---|---|---|---|
| **B** | **Source devices.** The `audio-in` kind, `max_input_channels` read, one bus per source device, the file player and media mix as internal sources. **Starts with the hand checks** (§11): the 18i20 and BlackHole 16 on the owner's Mac, and today's chain at 18 × 6 there, which decides F's place. | **2–3 d** | — |
| **C** | **Analyzer devices and the engine.** The `analyzer` kind (taps from one source device, gain per tap); the engine replacing `Host.audio`; analyzer devices as views on it; the primary unprefixed; ids and roles (§4); `lane@<id>`; `band.<id>.*` and its parser; stable band numbers; `lane` out of `MODULATOR_SCHEMES`; `Router.modulate`, `sink_values`, `Device.send(reg, engine)` (7 implementations); settings as shared meta keyed by id. | **6–9 d** | B |
| **F** | **Pool, one FFT per channel, no dB round trip, silent channels skipped.** First the drift measurement that sets the tolerance (§7); then the test, the DECISIONS rows and ARCHITECTURE's audio row. Target: 256 bands under 1.5 ms on the 2.30 GHz container. | **5–7 d** | C |
| **K** | **Devices in node groups.** The group format's device members; a spawn landing them in the environment, once, by id; the "set up differently" wording; removal leaving devices; the place the app writes devices (decision 1); the Scarlett 18i20 and BlackHole 16 groups. | **4–6 d** | C |
| **E** | **The panel.** An analyzer device's pane (its source and taps, the band editor bound to it, meters, rename); SYSTEM listing analyzers under their source device; GRAPH group frames folded and unfolded; lane pickers grouped by device; which analyzer feeds `u_levels` and the bridge; the history ring only for the shown analyzer. | **4–6 d** | C, K |
| **G** | **Docs, decisions, hand checks.** ARCHITECTURE's audio and device rows, DECISIONS (D1's analyzer, devices in groups, the audio section), DEBT for anything cut, the hand checks only the environment can answer. | **1–2 d** | all |

**Total: 22–33 days.** Four and a half to seven weeks of one person's full
attention; call it **eight to eleven weeks** alongside everything else. C is
the least certain number: it moves a protocol seven devices implement and a
param group every show stores.

Order: B → C, then F and K side by side, then E, then G. F is last in
priority, not in dependency: it can be cut without touching the rest.

Cuts, if 22–33 days is too much:

- **B alone (2–3 d)** — the one analyzer can listen to any one channel of the
  18i20 or BlackHole.
- **B + C (8–12 d)** — any number of analyzer devices, made by hand in
  `config.toml`, routable, at today's cost (≈ 2.6 ms for 18 × 6 on the
  container).
- **B + C + K (12–18 d)** — and the Scarlett group spawns them, with the panel
  only able to edit the primary.
- **Without F (−5–7 d)** — everything else, at up to 5.6 ms a frame at 256
  bands on the container.

## 10. Decisions

**Open.**

1. **Where the app writes the devices a spawn or the panel makes.** [Rec] An
   app-owned file beside the library (one entry per device, the same fields as
   `[[devices]]`), read with `config.toml` and merged; a role in both is
   `config.toml`'s, and the spawn says so. `config.toml` stays hand-written,
   comments and all. The alternative is the app editing `config.toml` itself.
2. **Where an analyzer's settings are saved.** [Rec] With the show, as shared
   meta keyed by id, as `band.*` is today. The alternative is in the device's
   entry, which makes them the same in every show on this environment.
3. **Which analyzer is the primary** (unprefixed `lane:3`, `band.3.atk`, the
   APC40's shift faders), and **which feeds `u_levels` and the bridge**. [Rec]
   The primary is today's analyzer, kept as a device of its own on whatever
   source it has now, and feeds both; a picker later if wanted.
4. **One `audio-in` device per interface** (§3, [Rec]) — or the engine opens
   PortAudio itself and stays off the device list.
5. **A route names its band by number or by name.** [Rec] by number, with
   numbers that are kept for life (§4) — no route rewrite, no name to keep
   unique. The alternative, `lane@kick:snap`, reads better and costs a name per
   band and a rename path.

**Answered** (the owner, 2026-12-04).

6. **An analyzer is an environment device**, pointed at any interface or
   internal source and named for its use. Not in the patch: switching patches
   must never break the audio analysis. (This replaces a revision the same day
   that put analyzers in the patch.)
7. **Devices can be members of spawnable node groups**, landing in the
   environment (§8).
8. **Routes and params carry a fixed id; the role is the name and can
   change** (§4).
9. **A new analyzer has six bands, up to sixteen.** The budget is 256 bands
   across the environment, any split (§6).
10. **Bit-identical outputs are not needed**; the parity becomes a measured
    tolerance (§7).
11. **What is plugged in is called the environment** (DECISIONS, the word
    rows); *rig* is left for rigging.

## 11. Risks

- **`Device.send(reg, analyzer)` is a published protocol** named in
  ARCHITECTURE and implemented seven times. Changing it is mechanical but
  touches every device.
- **Shows are a file format.** `band.*` is shared meta, so `band.<id>.*` and
  stable band numbers reach saved shows. Old shows need no rewrite (the
  primary is unprefixed, their bands are numbered in order), but the
  end-to-end old-file test is not optional.
- **The app writing devices** is new; a spawn half-landed (devices written,
  patch members not) must not leave the environment in a state the next
  launch cannot read. Write the device file whole, then land the patch.
- **Two clocks.** The Scarlett and BlackHole are two clock domains. An
  analyzer taps one source device only; one that wants both is refused in
  words. A macOS aggregate device is the way to combine them.
- **Parity drift.** The tolerance must be measured over every golden trace
  (§7) and stay tight enough to catch a real regression.
- **The pooled and per-channel numbers are prototypes**, the 256-band chain an
  extension of two measured points [Est]. F's first step measures the real
  thing against its 1.5 ms target.
- **Hot reload.** The engine, the buses and the pooled arrays are new fields on
  live objects, which hot reload does not backfill: these PRs say **restart**.
  New modules go into `hotreload.MODULES` beside `bands, analyzer, audio`.
- **The hardware the owner has.** Everything here is measured on Linux
  containers with no interface attached. Whether CoreAudio hands all 18
  channels on one stream, the real block size, BlackHole's behaviour and the
  real Mac cost are **hand checks**, and WP B starts with them.
- **A long device list.** 18 analyzers per interface, 34 with FL, is many
  nodes. GRAPH's group frames fold them, and SYSTEM lists them under their
  source; E has to keep both readable.

## 12. Not in this plan

- Per-tap EQ, pan, sends, or anything that would make this a real mixer. Gain
  per tap and the analyzer's trim are "basic mixer capabilities".
- Output routing. The 18i20's outputs are not touched; file playback keeps its
  one output stream.
- Mixing across interfaces in one analyzer (two clocks need a resampler).
- Audio from the DAW plugin (plan 95 carries controls). FL's audio comes in
  through a virtual multichannel device.
- Audio delay compensation, which CHECKPOINT lists as an idea for later.
- Per-channel level lanes (a channel meter as a modulation source). Cheap on
  top of the buses later.
