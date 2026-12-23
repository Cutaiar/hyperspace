# M1 from M1a, 2026-12-23: PR #846 at 86aeedde (main merged in: #871, #872, #873, #875, #878)

**Verdict: #846 does not merge.** `sweeps` fails on this head, and the panel had stalls up to 358 ms
in the hand-check window. M1b, M1c and the E12 page timings were not run.

| Check | Measured | Result | File |
|---|---|---|---|
| Panel in its own process | pid 23481 | pass | `clients.txt` |
| Back after `kill -9` | new process 0.75 s, first report 1.8 s | pass | `run.txt` |
| Missing frames | 0 of 3613 | pass | `record-frames.txt` |
| Repeated frames at `--still 0.05` | 6, all in the first 0.2 s | pass | `record-frames-still005.txt` |
| Panel gap while recording, outside start and restart | 40 ms at most | pass | `m1a-probes.txt` |
| Panel after the recording | p99 23 ms, none over 33 ms | pass | `panels-after.json` |
| Panel gaps 02:59:42–03:00:33 | 20 over 50 ms, to 358 ms | **fail**, see below | `hand-hitches.jsonl` |
| Hand checks | not reported | open | |
| E12 first opens | not timed | not run | |
| `test_ctrl_c_quits_the_real_app_without_a_traceback[process]` | fails in CI and on the Mac | **fail** | below |
| M1b, M1c | | not run | |

## Everything that hitched or misbehaved

| What | Evidence |
|---|---|
| Panel start stall | 1088 ms, `wire`, `cpu_ms` 5.6, `preempted` 0, load 18.8; then 272, 110, 109 ms in `wire` within 3 s (`start-probes.txt`) |
| Restart stall | 825 ms, `wire`, `cpu_ms` 6.1, `preempted` 0, load 11.9 (`m1a-probes.txt`) |
| Stalls while the panel was in use (assumed to be page opens; no one has said what was on screen) | 56–358 ms, all `wire`, `cpu_ms` 0.7–5.8, `preempted` 0, load 16–23 (`hand-hitches.jsonl`) |
| Stall at patch load | 88 ms, `pace`, `preempted` 63: the busy Mac |
| Stalls of 26–35 ms | `swap`, `pace` or `events`, `preempted` 16–44: the busy Mac |
| `sweeps` | see below |
| Patch load warnings | `kinetic-tunnel`: 7 unknown ids (`*.speed`); one GL "unit 3 texture unloadable" line (`engine.log`) |

`wire` with little CPU and no preemption is the panel waiting for the engine's answer. DEBT
`panel-first-reads-wait` describes a page's first reads waiting up to an engine frame each.

## `sweeps`

The test waits for `<home>/stall.log` as its sign the app is in its loop. #872 (`app.py`, the watchdog's
`listen()`) opens that file early in startup, so Ctrl-C arrives before the panel process is started and the
`panel: started` line it asserts is absent. Passes at a559093a, fails at 86aeedde. The test's readiness
signal is what is stale.

## The two panel clients

`panel` is the engine's own session (`app.py`, `panel.client = ui_client.PanelClient(...)`), made whether
or not a panel is drawn there, and kept for the engine's life. `panel.2` is the panel process's session: it
appears within 2 s of start, is freed when the process is killed, and the restart is `panel.3`. Not a leak.
M1b's second panel was not reached.

## Conditions

AC power, High Power mode, load 18–27, `fseventsd` at 100% CPU and 34 GB, not restarted. `machine.json`
after the run equals its state before (`record.preset` put back to `reel`).

## Since this run

#846 moved to 94521842, which was not measured. c1eb60ad and 4fb1229d change the quit test to wait for the
engine's panel process, and CI is green on every check there, so the `sweeps` line above is closed. 941dec92
(a form's fields read at once when it opens) also changes what the panel reads.

## By hand (the owner, around 03:00)

| What | Result |
|---|---|
| A media channel on the graph view (`panel:graph`) | shows; not wired to anything further |
| Media previews in the channel picker | **flicker hard**, with a word flashing over them (read as "cut"; the code draws "clip" on a video with no thumbnail); less on This Mac |
| Paste media (⌘V) | not tried |
| Pages | cycled many times, both first opens and pages already open |
| The other hand checks | not reported |

### The flicker

`ui_media._thumb` asks for a thumbnail only while it has none. `media.remote.Pictures` asks the engine
for the names asked in the last frame, so each answer drops the rows that already had a picture, which
are then missing and asked again. `flicker.py.txt` runs that loop on the real `Pictures` against a stand-in
engine: four rows change state 36 times in 9 s, and not at all when every shown row is asked for.
`ui_patch_browser` asks for every shown name; `ui_command` (its `wants.append` under `tex is None`) has the
same shape as `_thumb` and was not tried. In process the engine's atlas is asked directly. Not run in the
app after diagnosis; unchanged at 94521842.
