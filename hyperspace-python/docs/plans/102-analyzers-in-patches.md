# Plan 102 — analyzers live in the patch; each Mac has its own audio inputs

**A build plan** (2026-12-08). Rows 1230–1249, hand checks 998–1019, group GP.
Replaces draft PR #663 (a per-Mac override of one interface's `device`), which
is not merged: this plan's **inputs** (§3.1) are that idea in its own terms.

## 1. Why

Two Macs, one shared device list (`<library>/devices.json`). On 2026-12-07 one
Mac pointed the interface `bh` at its Volt 276; the other Mac's `bh` (BlackHole
16ch) went *lost*, and with it every analyzer on it. The owner, the same night:

> we want to be able to support any generic audio interface with this software,
> and we cannot possibly enumerate them all … we need a way of making this work
> on both Dillon and my machines without us breaking each other's
> configuration … the analyzer should just live in the patch, and the
> groupings of analyzers that constitute a physical device should just be
> patches that you can spawn.

Plan 99 (decisions 6, 7) cast **an analyzer as a device of the environment**
and **an audio interface as a device** in the shared list. That entry holds
three things that belong to three owners:

| What | Example | Whose |
|---|---|---|
| hardware: which box opens | BlackHole 16ch, Volt 276 | **this Mac's** |
| what's on which channel | 5–6 is bass | the session's routing, in the analyzer's taps |
| the analysis: taps, bands, tuning | `bass`, 6 bands on 5–6 | **the patch's** |

A controller is the same object on both Macs (an APC40 is an APC40), so a
shared, never-renumbered role is a good address for its rows. Audio is not:
what is stable is "the audio coming into this Mac", never one box. And an
analyzer is not a controller: it is a signal processor, content, like an LFO.
Cast as a shared device it took the controller's rules — shared across Macs,
one permanent id every patch addresses, a delete that leaves dormant rows in
every patch ("this will break patches"), a band added in one look that moves
routes in every other (DEBT `analyzer-bands-by-position`).

## 2. What it becomes

1. **Inputs are this Mac's.** A Mac names its audio inputs (`in`, `room`, …),
   each opening any device PortAudio lists, picked from a list; its channels are
   numbers 1…N. Nothing is enumerated or shared; the other Mac's choice never
   reaches this one. The engine's own sources stay: `mic`, `file`, `mix`, and
   `audio` (AUDIO's pick of them).
2. **An analyzer is a node of the patch** — kind `analyzer`, id `analyzer`,
   `bass`, … — with its source (an input's name, or `audio` / `mic` / `file` /
   `mix`), its taps, its band layout and its tuning. Its params are patch params
   (`band.<id>.*`), saved in the loadable. Its lanes are this deck's
   (`lane@<id>`), read by this patch's rows only.
3. **A group of analyzers is a patch.** "Stems" is a patch of five analyzer
   nodes, spawned into any loadable like any other patch. Deleting one deletes
   a node of this patch; nothing outside it can read it.
4. **The analysis is cheap and doesn't reset on a crossfade.** The engine reads
   each input channel's FFT once a frame however many analyzers tap it (as
   today, `analyzer_pool`); a new analyzer node whose source and taps match one
   already running starts from that one's trackers (a warm start), so loading a
   patch on the other deck doesn't make its lanes jump.

The spellings stay: `lane@<id>:<i>`, `band.<id>.<i>.<key>`. Only what `<id>`
resolves to changes — a node of this deck's patch, not a device of the
environment. 1,753 of the ~1,790 lane references in the library (2026-12-08)
are `lane@analyzer`; the migration adds an `analyzer` node to each loadable and
rewrites no route.

## 3. Decisions

The owner said "let's get started" before ruling on these. Each is built as
recommended and marked **(rec) — pending the owner** in the register until he
does.

| Row | Question | Recommendation |
|---|---|---|
| 1230 | One input per Mac, or several named? | **Named, one to start** (`in`, the system's default input). A patch names an input; a Mac without one of that name says so on the node and the analyzer rests. No fallback to another input (no hidden behaviour: the graph is what runs). |
| 1231 | What does `audio` (AUDIO's pick: mic, file, mix) become? | **It stays an engine source.** The migrated `analyzer` node listens to `audio`, so every loadable behaves as today. |
| 1232 | Are an analyzer's settings route targets once they are patch params? | **Yes, by the one rule**: every patch param is a target. |
| 1233 | What do the desk's analyzer controls (`band.ctl.*`, `band.sel.*`) and the renderer's levels (`u_levels`) reach? | **The on-air deck's analyzer node with the lowest id**, as today's `controls()` picks the lowest listed id. |
| 1234 | Where does a venue's tuning go (an install's drive / trim for the analyzer)? | **A gain on the input, this Mac's** (`input.<name>.gain`, kept in this Mac's `inputs.json` only, never in an install: installs are shared, hardware is not). The analyzer's own drive, dyn, trim and bands are the patch's. The migration folds an install's analyzer tuning into each loadable's `analyzer` node. |
| 1235 | Warm start: does a new analyzer node inherit a running one's trackers? | **Yes, when source and taps match**; its settings are its own. |

## 4. The pull requests

Seven. 0 is the orchestrator's; 1–6 each one builder, one PR to `main`, each
keeping `main` whole: the old casting stands until 6 removes it.

### 4.0 Decisions and docs (orchestrator)
DECISIONS rows 208, 209, 212–214 marked as being replaced by this plan;
register rows 1230–1235; this plan in `plans/README.md`.

### 4.1 This Mac's inputs (builder A) — rows 1236–1237, checks 998–1001
- `<home>/inputs.json` (`inputs/1`): `{name: {"device": <name or part>, "gain": 1.0}}`, this Mac's only, never in the library. Seeded once with `in` → the system's default input.
- The engine opens each input as a bus under its name (today's `AudioInDevice` → `Bus` path, minus the device list). An input whose device isn't there is *lost*, retries itself, and says why.
- AUDIO page: an **Inputs** section — each input, its device picked from `audio.input_devices()` (listed on a click, never per frame), its channel count, its gain, add / rename / remove.
- `input.<name>.gain`, this Mac's only: kept in `inputs.json`, never saved with an install (row 1234).
- An analyzer device's `source` may name an input as well as an `audio-in` role (coexistence until 4.6).
- **`tools/tone.py`**: plays sine tones into chosen channels of a device (`--device "BlackHole 16ch" --ch 13=220 --ch 15=3000 --secs 2`); and a live-audio test marker (`@pytest.mark.live_audio`, skipped unless `HYPERSPACE_LIVE_AUDIO=1` and BlackHole 16ch is there) — see §5.
- Owns: `audio.py` (inputs/buses), a new `inputs.py`, the AUDIO page's new section, `tools/tone.py`, `tests/audio/`.

### 4.2 The engine: analyzers owned per deck, lanes per deck (builder B) — rows 1238–1240, checks 1002–1005
- `AudioEngine` holds analyzers by owner: `add_analyzer(ident, source, taps, name, owner=ENV)`; an owner is the environment (today's devices) or a deck. Two owners may each hold `bass`.
- `lane@` becomes a deck scheme for deck-owned analyzers: published into that deck's `LaneLayer`, never the shared sources (the pattern `DECK_SCHEMES` already follows for LFOs, envelopes, the sequencer, modifiers). Environment-owned analyzers publish to the shared sources as today; a deck's own `lane@<id>` shadows a shared one of the same id.
- Warm start (row 1235). The FFT per input channel stays read once a frame across all owners.
- `controls()` → the on-air deck's lowest id, else the environment's (row 1233).
- Owns: `audio.py` (Listener / engine analyzer API), `analyzer_pool.py`, `routing_sources.py`, the lane path in `routing.py`, `deck.py`'s wiring. Not the graph, not params.
- Runs alongside 4.1.

### 4.3 The analyzer node and its params (builder C, after 4.2) — rows 1241–1243, checks 1006–1010
- Node kind `analyzer` in the patch graph (`graph.py`): id by the id rule as any node; state `source`, `taps`, `name`; no picture pins; lane outlets as today's device node has.
- Its params `band.<id>.*` (layout, drive, dyn, trim, each band's strip) built into **the deck's registry** as patch params when the node lands, dropped when it goes, saved in the loadable (`values`), landed layout-first as today.
- A loaded patch's analyzer nodes are its deck's analyzers (4.2's owner API).
- A loadable with no `analyzer` node still reads the environment's `lane@analyzer` (coexistence until 4.6).
- Owns: `graph.py`, `params.py` (the band params), `deck.py` load/unload, `patches.py` lift/spawn of the node.

### 4.4 Desk controls, band presets and spawn (builder D, after 4.3) — rows 1244–1245, checks 1011–1013
- `band.ctl.*` / `band.sel.*`, `u_levels` → 4.2's `controls()`.
- A band patch (analyzer preset) lands on an analyzer node; which one it is on is saved in the patch (closes DEBT `analyzer-current-patch-lasts-the-run`).
- A patch of analyzer nodes spawns as ordinary members: no device landing for them (`patches.device_plan` keeps controllers only).
- Owns: `control.py`, `ui_analyzers.py` presets, `patches.py` / `ui_graph.spawn` device landing.

### 4.5 GRAPH and the panes (builder E, after 4.3; alongside 4.4 if files allow) — rows 1246–1247, checks 1014–1016
- An analyzer node draws as an ordinary node; its pane: source (this Mac's inputs + the engine's), channel chips (today's `interface_map` rules), band preset, name.
- Delete is a node delete: no cross-patch question.
- The interface cluster, the interface pane and the interface delete question go with the environment's analyzers in 4.6; here they stop being offered for new work.
- Owns: `ui_graph.py`, `graphview.py`, `ui_interface.py`, `interface_map.py`.

### 4.6 Migration, and the old casting removed (builder F, last) — rows 1248–1249, checks 1017–1019
- `tools/migration/analyzernodes.py` in `migrate_library`: each loadable whose rows read `lane@<id>` or hold `band.<id>.*` gets an `analyzer` node per id it reads (source and taps from the device list; tuning from the install, row 1234); device patches (`devices` members that are analyzers / interfaces) become patches of analyzer nodes; `devices.json` loses its `analyzer` and `audio-in` entries; each Mac's `inputs.json` seeded from the interfaces it had (an `audio-in`'s `device` becomes an input of its role's name).
- The loadable schema steps once. No old-schema support: both Macs update together; the owner runs `--apply` after a dry run on a copy.
- Removed: `AnalyzerDevice`, `AudioInDevice`, environment-owned analyzers, the interface cluster / pane / delete question, `analyzer` and `audio-in` in the device kinds.
- Owns: `tools/migration/`, the removals.

## 5. Testing with real audio

BlackHole 16ch is a loopback: what plays into its output channel *k* comes back
on input channel *k* only (checked 2026-12-08: a tone on 5 and one on 9 came
back on 5 and 9, every other channel silent). So the build is tested with real
audio on this Mac, no FL Studio: `tools/tone.py` plays tones into chosen
channels; a `live_audio` test opens Hyperspace's input on BlackHole 16ch and
checks which analyzers' lanes rise — the right ones, and only those.

**Live tests use channels 13–16 only.** BlackHole sums every client, and the
owner's rig listens on 1–12: a tone there would move a live show. Builders run
live tests with `HYPERSPACE_LIVE_AUDIO=1`; with it unset they skip.

What stays a hand check: two real Macs through a real Drive, Dylan's Volt, a
crossfade by eye, FL's routing.

## 6. Order

0 → (1 ‖ 2) → 3 → (4 ‖ 5) → 6. Every PR keeps `main` working and the library
readable; only 6 changes a saved format.
