# Plan 103 — Rekordbox's tempo and beat off its screen: a measurement spike

**Spike, built; live runs pending** (2026-12-09). The tool is
[`tools/rekordbox_ax_spike.py`](../../tools/rekordbox_ax_spike.py); it is
standalone, imports nothing from the app (except `hyperspace.linkfollow` for
`phase --link`), and changes no app behaviour. The owner runs §4 at the decks;
§5 decides go / no-go. If 103 is taken when this is picked up, renumber it.

## 1. The question

Can Hyperspace follow Rekordbox's **tempo and beat phase** by reading the
text Rekordbox draws (each deck's BPM, tempo %, elapsed time) through the
macOS Accessibility API, plus the deck's own **beatgrid** from Rekordbox's
analysis (ANLZ) files?

Why this route: on Rekordbox Free (Free Plus, Performance mode, DDJ-FLX4)
nothing else says where the beat is.

- **Ableton Link** is receive-only for tempo: a deck with LINK on follows
  the session; Rekordbox does not publish the master deck's own tempo and
  phase. `linkfollow.Follower` works only when a deck is slaved to Link.
- **Pro DJ Link** is silent without CDJs on the network (and Rekordbox holds
  its ports).
- **SoundSwitch / the OSC lighting feed** sits behind a paid plan.
- No MIDI clock out.

What the screen gives: per deck, title, BPM to 0.01, tempo % to 0.1, elapsed
and remaining time to 0.1 s. Beat phase cannot come from 0.1 s text alone,
so the method is:

1. title (+ track length from elapsed + remaining) → the track in the
   library (a private copy of `master.db`, read with `pyrekordbox`) → its
   `ANLZ0000.DAT` → the **PQTZ beatgrid** (every beat's time in ms, beat in
   bar, tempo);
2. the **playhead** fitted from many elapsed-time changes, not one reading:
   every change of the 0.1 s text is an event stamped at the midpoint of the
   two polls around it; with the playback rate known from the BPM text
   (`bpm_text ÷ grid BPM`), the fit integrates that rate over time, so it
   holds through tempo moves;
3. **predicted beat time** = when the fitted playhead reaches the next grid
   beat, made up to 0.5 s ahead.

## 2. What the tool does

Run from `hyperspace-python/`; no dependency is added to the project:

```
uv run --with pyobjc-framework-ApplicationServices --with pyrekordbox \
    python tools/rekordbox_ax_spike.py <command> [--out DIR] ...
```

Results go to `--out` (default `~/Hyperspace/rekordbox-spike/<command>-<time>/`)
as JSON (and CSV for time series), with a short printed summary.

| command | measures |
| --- | --- |
| `discover [--print-tree]` | walks the window (native AXUIElement), writes every element (`tree.json`), locates each deck's fields and prints what it could not find; dumps every attribute of each deck's MASTER / BEAT SYNC / PLAY / MT button |
| `cost [--fields all\|phase\|minimal\|names] [--decks 1,2] [--rates 30,60,120]` | single read time per field, a full poll back to back, `AXUIElementCopyMultipleAttributeValues`, a re-walk; then polls at each rate measuring achieved rate, poll time, **Rekordbox CPU idle vs polling** (`proc_pid_rusage`), the spike's CPU; checks the cached element refs are still valid and the same as a fresh walk's |
| `watch [--rate 60] [--seconds 60] [--extras] [--deep] [--midi FLX4]` | polls, logs every change (`changes.csv`), and per field: changes/s, interval median/p95; a straight-line fit of elapsed changes per playing segment (rate, residual); BPM text vs library BPM × (1 + tempo%); AX notifications (`AXObserver`, `AXValueChanged` on every polled field, app-level created/destroyed/layout) beside polling; with `--midi`, the FLX4's own messages, giving **tempo-fader → text lag** and **PLAY → elapsed-moving lag**; `--extras` adds faders, crossfader, LINK, clock; `--deep` reads every attribute of the deck buttons 10×/s to find a master / playing signal; re-walks on a layout change |
| `phase --deck N [--input DEV] [--link] [--rate-from bpm\|tempo\|free]` | the method of §1 live on deck N: tiered polling (elapsed + tenths every poll; title, BPM, tempo, remaining every 6th), predicted beats (`predicted.csv`), fit log (`fit.csv`); scores them against **kick onsets** heard on an audio input and/or a **Link session's beat**: bias (median error), jitter (\|err − bias\| p50/p95), drift (ms/min), bias in each half |
| `grid [--title T]` | resolves one track offline and parses its grid; cross-checks against `pyrekordbox`'s own ANLZ reader |
| `simulate [--ride 4] [--rate 71] [--ui-hz 60]` | the phase pipeline against a modelled display (truncated 0.1 s text, UI redraw rate, poll rate, BPM text rounding and lag, tempo riding), scored against the true beats: the method's own error floor |
| `inputs` | listens 2 s to every audio input and prints its level: which one carries Rekordbox's sound |

Read only, always: no AX action, no AX value set, no keystroke or click, no
focus change; the library is copied to a temp folder and opened there, and
ANLZ files are only read.

### How decks are found

Positions are never used (deck 2's elements report deck 1's screen
positions). Rekordbox's JUCE tree is flat (about 500 siblings under one
group); what is stable is the tooltip text (`AXHelp`) of many controls and
the order of the rest:

- a deck's **header block** is anchored on its `Key:` text (AXHelp
  `Key:`); the title is the nearest wide (≥ 300 pt, 16–20 pt high)
  AXStaticText before it; the block runs to the deck's `Sync Master:` button.
  In it: remaining (`-MM:SS`), its tenths (`.N`), elapsed (`MM:SS`), its
  tenths, and the buttons BEAT SYNC (`Beat Sync:`), KEY SYNC, MASTER
  (`Sync Master:`).
- a deck's **BPM block** is anchored on each `%` text: the BPM is the
  nearest tall (≥ 18 pt) text before it, the tempo is the texts between
  (sign and number), the range (`± N`) the text after; then PLAY
  (`PLAY/PAUSE:`), MT (`Master Tempo:`), the tempo mode (INT), Q.
- k-th header block pairs with k-th BPM block in tree order.
- globals by tooltip: `CROSSFADER:`, `Channel Fader:` (one per channel),
  `CROSSFADER Assign button:`, `Trim knob:`, LINK (`Enable/disable Ableton
  Link.`), `Sampler BPM:` (the `AXTextArea` "120.00" is the sampler's BPM,
  not Link's), `Change layout:` (the 2-deck / 4-deck popup).

## 3. Self-check results (this Mac, no track loaded)

Rekordbox 7.2.19, 2-deck horizontal, nothing loaded; Apple Silicon, macOS 26.

**discover** — 510 elements (136 AXStaticText, 173 AXButton, 30 AXSlider);
a walk takes 28–30 ms (86 ms the first time). Every deck field and global
was located for both decks; nothing missing. Findings:

- `AXHelp` (Rekordbox's tooltip) is present on most controls and gives a
  stable locator; deck texts (title, BPM, times) have none and are found by
  order.
- **MASTER exposes no value** with nothing loaded (`AXValue` → no-value
  error; its attributes are focused, title, help, enabled, subrole, frame).
  PLAY, CUE, Q and MT have no value either. BEAT SYNC, KEY SYNC, INT, SLIP,
  the EQ kills and the crossfader assigns do (`On` / `Off`). Whether MASTER
  or PLAY gains a value once loaded is run 4.3's question.
- Channel faders (`100`), crossfader (`-1.33`), trims and EQs read as
  numbers; LINK has no value.
- AX actions are offered (AXPress, AXIncrement …); the tool never calls them.

**cost** — single targeted read (`AXUIElementCopyAttributeValue`, cached
ref): **18–20 µs** median back to back; `AXUIElementCopyMultipleAttributeValues`
for one attribute 32–36 µs (no gain: there is no cross-element batch).
Paced polling costs more per read than back to back (Rekordbox's main
thread answers each read between its own frames).

| poll set | fields / poll | rate | poll median / p95 / max (ms) | Rekordbox CPU Δ (idle ≈ 17.4–18.2 %) | spike CPU |
| --- | --- | --- | --- | --- | --- |
| all deck fields, 2 decks | 40 (+2) | 30 Hz | 3.41 / 4.66 / 10.5 | +7.2 % | 3.9 % |
| | | 60 Hz | 3.29 / 4.69 / 7.7 | +13.0 % | 7.3 % |
| | | 120 Hz | 2.30 / 3.81 / 4.9 | +20.5 % | 9.0 % |
| BPM + tempo parts + range + mode + elapsed + tenths, 2 decks | 16 (+2) | 30 Hz | 1.25 / 2.34 / 8.0 | +2.4 % | 1.3 % |
| | | 60 Hz | 1.22 / 1.75 / 4.8 | +5.7 % | 1.9 % |
| | | 120 Hz | 1.17 / 1.68 / 7.1 | +10.8 % | 3.3 % |
| elapsed + tenths, deck 1 | 2 (+1) | 30 Hz | 0.33 / 0.66 / 2.2 | +0.8 % | 0.5 % |
| | | 60 Hz | 0.32 / 0.67 / 9.0 | +1.7 % | 0.9 % |
| | | 120 Hz | 0.28 / 0.56 / 7.3 | +2.6 % | 1.4 % |

(+N: the re-read of elapsed MM:SS that guards against a tenths rollover
between two reads.) Every rate was achieved (≤ 4 late polls in 1200).
**Rekordbox pays roughly 50–100 µs of its own CPU per AX read**, so the cost
is reads per second, not rate: the production poll is tiered — elapsed +
tenths of the followed deck at 60 Hz, everything else at 5–10 Hz — which is
what `phase` does. Cached refs stayed valid through every run and equal to
a fresh walk's (stale refs after a track load are run 4.1's question). A
layout check (`AXChildren` count of the big group) costs ~450 µs: once a
second, not per poll. Occasional single polls take 9–43 ms (Rekordbox's
main thread busy); the fit tolerates a late sample, a production reader
must not block the frame on it.

**watch, idle** — 20 s at 60 Hz (all 40 fields): 1201 polls, median 2.4 ms;
no field changed (nothing loaded). 65 s with `--extras` and `--midi FLX4`:
the clock text's minute change was seen by polling; **no AX notification
arrived** — 62 registrations succeeded (`AXValueChanged` on every field,
created / destroyed / layout on the app), 0 events. A separate probe on the
clock text alone over a minute boundary: registered, 0 events. JUCE does not
post value-changed for these labels; polling is the only path (to be
confirmed with a track playing, run 4.2). The FLX4 MIDI input opened
read-only beside Rekordbox.

**grid** — offline, from the database copy (`pyrekordbox` 0.5.0 opened the
SQLCipher `master.db` copy with no key needed; 5503 tracks):

- *Wake Me Up When September Ends* (Green Day): library 104.44 BPM, 303 s;
  PQTZ 529 beats, first at 0.037 s, constant 104.44, intervals 574–575 ms
  (the grid is whole milliseconds); identical beat for beat to
  `pyrekordbox`'s ANLZ reader.
- *Caress Me Down* (Sublime): 79.58 BPM, 278 beats from 0.708 s, identical.
- Title lookup in the DB copy: ~90 ms (done once per title). Fallback
  without the DB: scan all 5532 `ANLZ0000.DAT` PPTH paths (2.4 s) and match
  the file name. Duplicate titles exist (two *Caress Me Down* files); the
  lookup ranks by track length (elapsed + remaining) and BPM.

**simulate** — the method's error floor on a modelled display (*Wake Me
Up*, +3.37 %, 120 s, 8 s fit window, BPM text 50 ms late on a change):

| poll / UI redraw | rate from | tempo ride | bias | \|err − bias\| p50 / p95 | drift |
| --- | --- | --- | --- | --- | --- |
| 60 / 60 Hz | BPM text | none | −15.3 ms | 0.12 / 0.60 ms | 0.24 ms/min |
| 71 / 60 Hz | BPM text | none | −8.9 ms | 0.26 / 0.71 ms | 0.03 ms/min |
| 30 / 60 Hz | BPM text | none | −15.3 ms | 0.15 / 0.87 ms | 0.31 ms/min |
| 71 / 30 Hz | BPM text | none | −17.5 ms | 0.20 / 0.60 ms | 0.25 ms/min |
| 71 / 60 Hz | BPM text | ±4 % sine, 30 s | −9.0 ms | 0.76 / 1.99 ms | −0.13 ms/min |
| 71 / 60 Hz | tempo % text | ±4 % sine, 30 s | −8.9 ms | 0.77 / 2.01 ms | −0.12 ms/min |
| 71 / 60 Hz | free line fit | ±4 % sine, 30 s | −8.5 ms | 26.2 / 42.2 ms | 0.96 ms/min |

So: the text-plus-grid method's own jitter is ~1–2 ms; its **bias is a
fraction of a UI frame and depends on how the poll and redraw clocks beat
against each other** (−9 to −17 ms here) — calibrate it once, and prefer a
poll rate that is not a multiple of the redraw rate (71 Hz) so the bias
does not wander with their phase. A free line fit fails when the tempo
moves; the rate must come from the BPM or tempo text.

**phase, dry** — 6 s with nothing loaded, references BlackHole 16ch and
Link: pipeline ran end to end (tiered poll median 0.50 ms, p95 1.47 ms;
Rekordbox 21 % total), no predictions (no track), no onsets in silence,
no Link peers (LINK off). The onset detector against synthetic kicks at
123 BPM with off-beat hats and noise: 60/60 found, error p95 0.45 ms about a
0.18 ms bias.

**Audio inputs** (`inputs`, nothing playing): DDJ-FLX4 (2 in), BlackHole
16ch, BlackHole 2ch, "rekordbox Aggregate Device" (2 in), "AORUS + FLX4",
an aggregate of 16, the MacBook microphone (−63 dBFS room). Which carries
Rekordbox's master is run 4.0's question.

**Something that broke during the self-check.** After about 45 minutes of
runs, Rekordbox's accessibility tree **lost its main window**: `AXWindows`
lists one element whose role is `AXApplication`, whose children are itself
and the menu bar, while the window stays on screen (Quartz). Every walk from
it recursed forever. The cause is not known: Rekordbox was not touched by
the tool, and a 602×320 floating window (layer 3) was present, perhaps a
dialog or menu. The tool now detects this (`WindowGone`), stops `discover` /
`cost` with a clear message, and lets `watch` / `phase` carry on logging
`None` and failed re-walks. **This is the biggest risk found so far** (§6):
the owner must see whether it recovers by itself, after closing a dialog,
or only after a restart of Rekordbox, and how often it happens in a set.

## 4. The live runs (owner, at the decks)

Before: close any Rekordbox dialog; the terminal that runs the tool must
have Accessibility permission. Use a four-on-the-floor track with a clear
kick for A (house / techno), something analysed for B. Each run writes a
folder; keep them all. In a terminal at `hyperspace-python/`, define the
shorthand `rbs` once (zsh does not split a command held in a variable, so a
function):

```
rbs() { uv run --with pyobjc-framework-ApplicationServices --with pyrekordbox python tools/rekordbox_ax_spike.py "$@"; }
```

**4.0 Which input hears Rekordbox.** Play anything on deck 1, master up.

```
rbs inputs
```

Records each input's level. The loudest that is not the microphone is the
reference for 4.5; if none (Rekordbox plays only to the FLX4), use the
MacBook microphone near the speakers (its acoustic delay is a constant bias)
or run 4.5 with `--link` only.

**4.1 Discover with tracks loaded.** Load track A on deck 1 only; run
`rbs discover --print-tree --out ~/Hyperspace/rekordbox-spike/d1`. Then load
B on deck 2, press MASTER on deck 2: `... --out .../d2`. Then switch the
layout to 4 decks: `... --out .../d4`, and back to 2.
Records: that deck 1's fields really are deck 1's (title A on deck 1, not 2);
every field found with tracks loaded; MASTER's / PLAY's attributes with and
without master (diff `all_attributes` between d1 and d2); whether a 4-deck
layout is found.

**4.2 Watch the text move.** Deck 1 playing A.

```
rbs watch --seconds 120 --extras --deep --midi FLX4 --out ~/Hyperspace/rekordbox-spike/w1
```

During it: 0–20 s leave it; 20–50 s ride deck 1's tempo fader slowly ±4 %
and back; 50–60 s touch the jog (nudge) twice; 60–70 s pause and play
again; 70–80 s load B on deck 2 (deck 1 still playing), play B; 80–100 s
press MASTER on deck 2, then BEAT SYNC on deck 1; 100–120 s crossfade from
deck 1 to deck 2 and pull deck 1's channel fader down.
Records: the elapsed tenths' change rate and interval jitter (should be
10/s × rate); the elapsed fit's residual (how irregular the text's timing
is); BPM text vs library BPM × (1 + tempo %); tempo-fader MIDI → tempo /
BPM text lag; PLAY → elapsed moving lag; whether any notification fires
now; which attribute changes when MASTER moves (`deck*.master.*`), when
BEAT SYNC moves, and the faders / crossfader values; re-walks on the load.

**4.3 Cost while playing.** Both decks playing.

```
rbs cost --fields phase --out ~/Hyperspace/rekordbox-spike/c-phase
rbs cost --fields elapsed,elapsed_tenths --decks 1 --out ~/Hyperspace/rekordbox-spike/c-fast
```

Records: the same table as §3, with Rekordbox busy (audio, waveforms).
Repeat once if Rekordbox's idle CPU moved more than 3 points between runs.

**4.4 Keylock.** Deck 1 playing A at +6 %, MT (Master Tempo) **off**, then
**on**, 60 s each:

```
rbs phase --deck 1 --seconds 60 --out ~/Hyperspace/rekordbox-spike/p-mt-off
rbs phase --deck 1 --seconds 60 --out ~/Hyperspace/rekordbox-spike/p-mt-on
```

Records: `rate_free_vs_used` — whether elapsed time advances at
1 + tempo % with keylock on as with it off (it should: elapsed is track
time).

**4.5 Beat phase against the kick.** Deck 1 playing A, master; the input
from 4.0 (e.g. `"BlackHole 16ch"`):

```
rbs phase --deck 1 --seconds 300 --rate 71 --input "BlackHole 16ch" --out ~/Hyperspace/rekordbox-spike/p-a1
```

0–120 s leave it; 120–200 s ride tempo ±4 %; 200–240 s two jog nudges;
240–300 s leave it. Then again with B (another track), to compare bias:
`--out .../p-b1`. Then once at the default `--rate 60` for the poll/redraw
beat.
Records: matched beats, **bias**, **jitter p50/p95**, drift, bias in each
half, fit resets, lead time.

**4.6 Against Link (optional).** LINK on in Rekordbox, deck 1's LINK / sync
to Link on, playing A:

```
rbs phase --deck 1 --seconds 120 --link --input "BlackHole 16ch" --out ~/Hyperspace/rekordbox-spike/p-link
```

Records: the same scores against the Link session's beat, which needs no
audio path and has no acoustic or output latency.

**4.7 The lost window.** If `discover` ever stops with "lists no
AXWindow": note what was on screen, wait a minute and run `discover`
again; then close any dialog / menu and run again; only then restart
Rekordbox. Note which step brought it back.

## 5. Go / no-go

Go when every line holds; any **fail** is no-go for this route.

| # | measure (run) | pass |
| --- | --- | --- |
| 1 | decks identified by tree order with tracks loaded, 2-deck layout (4.1) | every field of both decks found, deck 1's title on deck 1 |
| 2 | master deck identifiable (4.1, 4.2) | some attribute changes with MASTER, or a rule from BEAT SYNC + faders + crossfader picks the audible deck in every phase of 4.2 |
| 3 | read cost of the production poll (4.3 `c-fast` + slow set at 10 Hz) | poll < 1 ms median, < 2 ms p95 at 60 Hz |
| 4 | Rekordbox CPU added by the production poll (4.3) | < 3 percentage points |
| 5 | tempo text latency: FLX4 fader MIDI → BPM text (4.2) | < 100 ms median, < 150 ms p95 |
| 6 | elapsed text regularity (4.2) | tenths change at 10 × rate per second ± 5 %; fit residual p95 < 25 ms |
| 7 | beat phase vs the kick (4.5) | \|err − bias\| p95 < 15 ms; drift < 2 ms/min; bias of A and B within 10 ms of each other |
| 8 | through tempo rides and nudges (4.5, 120–240 s) | jitter p95 < 20 ms while riding; back under 15 ms within 2 s of a nudge |
| 9 | keylock (4.4) | free-fit rate within 0.1 % of the BPM-text rate with MT on and off |
| 10 | the lost window (3, 4.7) | it does not happen in 4.1–4.6, or it recovers without a Rekordbox restart |
| 11 | notifications | informational: polling is the plan either way |

The bias itself is not a pass/fail line: it is a calibration (Rekordbox's
output latency + the text redraw + the poll stamp), as long as line 7's
A-vs-B agreement holds.

## 6. Risks

- **The tree can lose the window** (§3): the single biggest unknown.
- **Layout changes across Rekordbox versions.** Locators lean on tooltip
  text (English) and order; an update, another UI language or a skin can
  move them. `discover`'s missing list is the canary.
- **4-deck layout** and other layouts (vertical, browse, the big waveform):
  the anchors are generic (k-th `Key:` / k-th `%`), untested beyond 2-deck.
- **Deck position quirk**: deck 2 reports deck 1's positions; anything
  positional is wrong, only order works. If Rekordbox ever orders deck 2
  first in the tree, the pairing is swapped (4.1 checks).
- **Keylock / master tempo** should not change elapsed time (4.4 checks).
- **Unanalysed, streaming or unmatched tracks**: no ANLZ → tempo only, no
  phase. Duplicate titles: ranked by length and BPM, may still pick wrong.
  A track imported after the run started is found only on a new DB copy.
- **Variable-tempo grids**: the parser keeps each beat's tempo and the rate
  uses the local grid tempo; untested on a real variable grid (every grid
  sampled was constant).
- **Jog nudges and pitch bend** move the audio without moving the BPM text;
  the fit sees them only as elapsed changes and recovers over its window.
- **Loops, hot cues, slip**: a jump resets the fit; it needs ~1 s of new
  events before predicting again.
- **Accessibility permission is per host app**: granted to the terminal
  today; the app (or its Python) needs its own grant.
- **Rekordbox's main thread** answers every read; a busy UI delays reads
  (single polls of 9–43 ms seen idle). Reads must stay off Hyperspace's
  frame thread.
- **CPU**: ~50–100 µs of Rekordbox CPU per read; only a small tiered poll
  is affordable.

## 7. If it passes: the production shape

A `rekordboxfollow.Follower` beside `linkfollow.Follower`, with the same
face: `poll(t) → (bpm, beat) | None`, `words()`, `close()`
(ARCHITECTURE §3.9 "Linked to Rekordbox"). A thread of its own does the AX
reads (tiered: the followed deck's elapsed + tenths at ~70 Hz, the rest at
~10 Hz, a layout check once a second), resolves the title through a DB copy
refreshed on a miss, parses the grid, keeps the playhead fit, and picks the
deck from the master signal found in 4.1/4.2. `Clock.follow` takes it
exactly as it takes Link's today (BPM by `set_bpm`, phase under half a
beat); silence (window gone, nothing playing, track unmatched) leaves the
clock free-running. A calibrated bias offset in config. pyobjc
ApplicationServices and pyrekordbox would become optional dependencies.
