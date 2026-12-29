# B1 — #846: the panel in its own process by default

Commit `71659bbe`, M3 Max, macOS 26.6, the built-in screen (3456 × 2234, ProMotion), on power.
Load average at the start: 6.4–7 (scratch runs), 21–26 (real-home section timings: Spotlight was
indexing). Patch names from the owner's library are written as `p001`…; the key is on the show Mac,
outside git.

## Table

| id | check | result | evidence |
|---|---|---|---|
| M1a | panel killed while recording: it comes back | pass (about 0.5 s plus the status call) | `m1a/run.txt` |
| M1a | recording: 0 missing | pass | `m1a/record_frames.txt` |
| M1a | recording: 0 repeated | **fail**: 96 exact copies in 60 s (see below) | `m1a/record_frames_strict.txt`, `m1a-control/` |
| M1a | panel gaps over 100 ms outside the kill | pass while running (max 23 ms); startup and restart stalls below | `m1a/panels-*.json` |
| M1b | two panels; edit; kill one; the other and output 1 carry on | pass | `m1b/run.txt`, `m1b/edit-from-second-panel.png` |
| M1b | recording across the kill: 0 missing / 0 repeated | 0 missing; **218 exact copies** with two to three panels | `m1b/record_frames.txt` |
| 1 | side-pane first visits ≤ 200 ms (#895) | pass: worst 117 ms (PRESETS), HANDS 84, SEQ 79 | `pages/sections.txt` |
| 1 | later visits ≤ 100 ms | marginal: PRESETS 79–106 ms, every other section under 101 | `pages-again/` |
| 2 | start and restart stalls | recorded: see below | `m1a/panels-*.json`, `pages/panels-start.json` |
| 3 | duplicate client | explained: see below | `m1a/run.txt`, `m1b/run.txt` |
| 4 | forms read fresh [scratch] | pass: the note is read back 0.06 s after the save and survives; save-as offers `alpha 2` and it lands | this file |
| 5 | unexplained engine exit | none seen | — |

The M1a edit and E12's hand checks that need a person or macOS input (a file dropped on output 1,
native Load / Add file / Save to dialogs, `kill -URG`, the Kinect panes) were not done here; B6's
real-input scripts cover part of them.

## The repeated frames

The recorder keeps every second frame of a 120 Hz engine and fills a slot with a copy once it falls
behind (`media/record.py`, `Pace`). The default `record_frames.py` threshold (0.5 mean luma) is
useless on this dark look (about 900 false repeats in every configuration), so these are counted
with `--still 0.02`, which catches copies only.

| run | engine loop | exact copies in 60 s |
|---|---|---|
| no panel | 119.7 Hz | 5 |
| panel process | 114.9 Hz | 95 (M1a, with the kill: 96) |
| `--panel here` (rollback) | **73.4 Hz** | 1 |
| panel process plus one or two more panels (M1b) | 118.5 Hz at the end | 218 |

So the panel process costs about 5 engine refreshes a second, none of them over 16.7 ms. The
rollback records cleanly only because its engine draws at 73 Hz, where the file needs every frame.
The measured rate of the panel-process run is what predicts the copies; where those refreshes go
was not traced.

## Start and restart stalls

| when | frame | its own CPU | forced switches | load | part |
|---|---|---|---|---|---|
| start, scratch home | 375 ms | 4.6 ms | 0 | 6.5 | wire 317 ms |
| restart after kill -9, scratch | 384 ms | 5.2 ms | 0 | 6.5 | wire 317 ms |
| start, real home | 686 ms | 6.4 ms | 0 | 23.7 | wire |

All three are the panel waiting on the engine's first answers (DEBT `panel-first-reads-wait`), not
work or preemption. They were about 1.05 s and 0.82 s before #878.

## The duplicate client

`hyperspace engine status` lists `panel` and `panel.2` from a clean start with one panel process:
`panel` is the engine's own idle session (plan 114 §1: PR 3 removes it) and `panel.2` is the
process. After kill and restart the process is `panel.3` and `panel.2` is gone. A second panel
joins as the next number and is freed when killed. A `cli.N` entry is a `hyperspace record` or
`status` call still connected.

## M1c

The owner's ruling during the run: judge the panel on whether it is usable and leaves the engine's
rendering unblocked; millisecond lines are data.

| check | result |
|---|---|
| every patch loads on air (all 262, a superset of any set: no playlist is saved) | all loaded, no error in the engine log. This is not a benchmark set |
| engine under 58 Hz | 4 patches: their own cost (`m1c/sweep.jsonl`) |
| panel froze | once, 0.6 s on one load, the engine drawing normally (max 20 ms) |
| heaviest patch in the bank, panel process, 5 min | engine 34–38 Hz, p50 23–25 ms |
| the same, `--panel here` (today's default), 1 min | engine 30–32 Hz, p50 30–31 ms |
| undo and redo | work (`m1c/heavy/undo.txt`) |
| quit and relaunch | the same devices come back |
| record 60 s | see M1a and M1b (scratch home) |

The panel process slows the engine less than the panel in the engine does.

## Check 6, adapted: does using the panel stall the engine? **No**

Screen locked, so the panel was driven from inside its own process (`tools/panel_harness.py`), not
with macOS input, and `hitchtrace` was not used. Engine with no window, one panel,
`p206` on air, camera connected; 20 s phases (`panel-load/`).

| phase | engine Hz | engine p99 / worst ms | panel worst ms |
|---|---|---|---|
| idle | 60 | 18.6 / 19.8, 18.5 / 20.0 | 24, 21 |
| constant use: sections, nodes, canvas pans | 60 | 19.0 / 21.1, 19.0 / 27.2 | 114, 92 |

Not covered: an output window paced by the 120 Hz screen.

## Verdict: **merge #846**

The panel is usable and leaves the engine's rendering unblocked. Known and not blocking: recording
copies about 95 frames a minute (engine 115 Hz for 120), a sub-second freeze at panel start, and
PRESETS' later visits at about 100 ms.

Correction to check 6: the script's node selections mostly missed (a doubled `render:` prefix), so
"constant use" was section switching and canvas drags, with few node panes.
