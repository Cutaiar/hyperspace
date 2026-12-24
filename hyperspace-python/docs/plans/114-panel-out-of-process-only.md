# Plan 114 — the panel runs only in its own process

**A build plan** (2026-12-21). The owner has retired the in-process panel:
from now on the only supported panel is a process of its own
(`hyperspace.panelmain`), a client of the engine over the control API's
transport (`surface/wire/`). Plan 104's Phases 1–3 built that road; this
plan takes the other one away, in four PRs, without losing the rollback
before the Mac has shown the panel process holding a show.

Plans are history. Where this plan and the code disagree, the code wins.

## 1. What "only out-of-process panels" means

| Where | Now (`--panel here` the default) | After |
|---|---|---|
| `hyperspace` (no flags) | the app, panel drawn in its own control window; takes no engine lock | **this user's engine in the foreground plus its supervised panel process**: `--panel process` implies `--engine` (the lock in `daemon.folder()`, the control server on with an owner token, `hyperspace engine stop` stops it). A second `hyperspace` is refused in words ("an engine runs, pid N"), where today it replaces the first (plan 112 R0's first finding). |
| `hyperspace engine start` | engine in the background, its panel drawn in the engine's own control window | engine in the background with its panel process |
| `--no-window` | no window, no panel drawn here | no window, **no panel started** unless `--panel process` is given |
| `--panel here` | the default | PR 1–2: the rollback, named in DECISIONS. PR 3: gone (argparse refuses it) |
| `--panel none` / `--no-panel` | no panel | unchanged |
| `hyperspace panel` | a panel process here, or the engine's restarted | unchanged; it is the only panel |
| the daemon (`daemon.py`, `cli.py`) | runtime folder, lock, owner token | unchanged; the engine's own idle panel session goes (PR 3), so a panel process is `panel`, not `panel.2` |
| hot reload | `app.py`'s `HotReloader` re-classes the panel in the engine's process | the engine reloads only its own modules. **The panel process gets a reloader of its own** over the panel's modules (`ui*.py`, `dkit/`, `hands/panel.py`), polled in its loop, re-classing `ui.Panel` and its pages as the engine's does (PR 2b; owner decision D3). Until then a page edit is `hyperspace panel restart` (about 2 s; the page, view and history come back from `navigation.json` and the panel's own state is lost). |
| ⌘R (restart) | the engine re-execs, panel and all | unchanged: the engine stops its panel (pipe closed), re-execs, starts a new one |

A panel told to go before its loop runs (a signal, or the end of the stdin
its supervisor holds) exits at once: with the default switched, a Ctrl-C in
the panel's first second otherwise held the engine's quit past
`app.QUIT_HARD_S` (the pipe's 3 s, then SIGTERM's 2 s, against a 5 s
backstop) and the kernel's SIGALRM ended the engine mid-teardown. PR 1
fixes it, and `tests/contracts/test_kept_for_other_parts.py` holds the quit
for both launches.

## 2. The tests and the tools

About 125 test files and 25 tools build a `ui.Panel` in their own process
and call its client directly (`tests/support/ui_shell.py`'s `build_rig` and
`give_client`, `tests/ui_driver.py`, the shot and `drive_*` tools,
`tools/app_driver.py`). CI also runs the panel suite through the wire's JSON
(`HYPERSPACE_ENCODED`, `support.wire.Encoded`) beside a direct-call smoke
test (`tests/panel/test_direct_calls.py`).

**Option A — the panel in the test's process, over the real transport.**
The test holds both sides in one process and one thread: the engine (its
deck, `Surface`, `ClientsDevice`, the control device's real wire server on
an ipc socket in a temp folder) and the panel (`ui.Panel(None, None,
client=)` over `remote.RemoteSurface` and `remote.RemoteDevice` on a real
`remote.Connection`). The engine has no frame thread: whenever the client
waits for an answer, the wait serves the engine first (a `Connection` whose
`pump` runs the engine's serving step), and `landed()` is one engine slot
plus one panel tick. Real sockets, real encoding, the real server's refusals
and its read budget; no locks and no flake from a second thread. The cost:
every read is the mirror's (a frame behind once warm, `panel-first-reads-wait`
on a first ask), so tests that read straight after a write take one more
`landed()`; and the rig's engine-side objects (outputs, recorder, displays'
rows, media, preview) move off the panel object onto the deck holder the
surface reads. `Encoded`, `HYPERSPACE_ENCODED` and `test_direct_calls.py`
go: there is one way to reach the engine.

**Option B — every panel test two processes.** Each test starts
`panelmain` (as `tests/support/driven_panel.py` does) against an engine,
and asserts through the wire or `probe`. A GL window per test, 2–3 s of
startup each across about 1,500 panel tests, assertions only through what
crosses the wire, and a page's draw no longer steppable frame by frame from
the test.

**Recommendation: A**, with B kept for what only two processes can show:
`tests/host/test_two_panels.py`, `test_panel_killed.py`, the engine's slow
tests, and one new slow test that opens every page once in a real panel
process (`hyperspace panel --frames`), replacing plan 112 R8's "every page
opened once with `--panel here`".

**The tools.** The shot tools (`*_shot*.py`, `layout_shots.py`,
`learn_demo.py`, `sheet_shots.py`, `ghost_row_shots.py`) use A's harness.
`app_driver.py`, `control_shots.py` and `backfill_thumbnails.py` patch
`ui.Panel.draw` inside `app.main`; they move to a panel process driven from
its frame (`panelmain.PanelHost(keys=…)`, as `driven_panel.py` does) against
an engine they start with `--no-panel`, and capture output 1 from the
engine's own process (a `HYPERSPACE_CAPTURE` folder the engine writes
frames to) or from the panel's on-air inset. The `drive-the-app` skill is
updated with them. Until PR 2 lands they pass `--panel here`.

## 3. The PRs, in order

1. **`process` the default** (this plan with it). `panelwatch.DEFAULT_MODE`
   is `process`; `--panel process` implies `--engine`; `--no-window` with no
   `--panel` is `none`; the panel exits at once when told to go before its
   loop; the tools and the quit test that patch the in-process panel say
   `--panel here`. DECISIONS' "where the panel is drawn" row, ARCHITECTURE's
   Host and Engine rows and DEBT `two-panel-hosts` updated. **Merge waits on
   M1** (owner decision D1).
2. **The tests and the tools move** (A above), in slices that each stay
   green: (a) the harness (`support.wire.Inline`) and the rig on it behind a
   switch, CI running the panel suite on it in place of `HYPERSPACE_ENCODED`;
   (b) the panel suite's failures fixed slice by slice, then the switch made
   the only way and `Encoded` deleted; (c) the tests outside `tests/panel/`
   (graph 20, support 13, library 6, host 4, undo 4, audio 3, the rest one
   or two); (d) the tools and the skill; (e) the panel process's own hot
   reloader (D3). None waits on the Mac.
3. **The in-process host deleted.** `app.main` draws no panel and builds no
   `ui.Panel`, imgui context or control window; the engine's objects the
   panel object carried (displays' rows, outputs, recorder, GRAPH's preview
   and monitor, the canvas tap, the playlist) move to an engine-side holder
   the surface reads; `frame` reads nothing of a panel object (its key rows,
   ⌘[ / ⌘], paste and `restart_requested` are the panel process's, through
   the wire); `--panel here` is refused; `ui_client._local`, `_PanelDeck`
   and `HeldDevices` go (to `tests/support` if still needed) and leave
   `tools/panel_reach.py`'s `EXCEPTIONS`; the import wall's test then says
   the engine imports no panel module (`app` no longer imports `ui`).
   DECISIONS gets the row "panels run only in their own process; the
   in-process panel is retired". **Ready as a draft, merged only after M1.**
4. **The DEBT that falls out.** Resolved by PR 3: `two-panel-hosts`,
   `engine-builds-panel-object`, `panel-local-client`. Reshaped:
   `layout-saver-by-host` (no host panel to read a layout from: every save
   verb carries the saving client's layout, or the meta controller keeps
   GRAPH's positions it already has; the fix becomes required, not
   optional), `output-window-keys-miss-panel-rows` and
   `panel-keys-read-in-step-2` (their "cost against the in-process panel"
   goes; the cost against a person stays, and their fixes become the panel's
   only road), `panel-first-reads-wait` (every first visit pays it; fix
   before or with PR 3 if M1's E12 is over 300 ms),
   `panel-paste-writes-the-media-folder` (unchanged in cost on one Mac; the
   "in-process" comparison goes), `kinect-pane-device-object` (the Kinect
   panes say `KINECT_ELSEWHERE` in every panel once PR 3 lands: it **must**
   be fixed before PR 3 merges, or the owner accepts no Kinect pane for a
   while, D4).

## 4. The Mac check (M1): plan 112's R5–R7, updated

Run from `hyperspace-python/` with PR 1 checked out on a `main` that holds
#869 (the panel process's freeze and read-starvation fixes, and `probe
panels`, `probe sample --panel` and SYSTEM's Panel card), every GPU app quit,
on power. **Measure the panel, not only the engine**: the first run (on
2026-12-22) froze the panel process for about 2 s at a time while `probe
frames`, the engine's, passed. Every block below reads `hyperspace probe
panels` beside `probe frames`.

**M1a — the panel killed while recording (E9, E12)**

    hyperspace engine stop
    hyperspace engine start                                  # PR 1: a panel process by default
    hyperspace engine status                                 # panel: its own process, pid N
    hyperspace load kinetic/kinetic-tunnel --air
    hyperspace record --format hd --for 60s &
    sleep 20; kill -9 <panel pid>                            # back within about 1 s
    hyperspace probe panels                                  # the panel's frame times: no gap over 100 ms
    sleep 45
    .venv/bin/python tools/record_frames.py <file>           # 0 missing, 0 repeated
    hyperspace probe panels                                  # the restarted panel's, likewise

Then by hand in the panel, with a stopwatch on each page's first open (E12):
GRAPH with the inset, thumbnails, the effect picker and a media bin; a
channel on `panel:graph`; a file dropped on output 1; ⌘Z, ⌘[ / ⌘] and the
keys; a native Load track, Add file… and Save to; `kill -URG <panel pid>`
brings it forward; SEQ's first open; the Kinect panes (they say
`KINECT_ELSEWHERE` today).

**M1b — two panels (E10)**

    hyperspace panel --frames 0 &                            # a second panel process

Edit from both, kill one, check the other and output 1 carry on; record
60 s across the kill and run `record_frames.py` on it.

**M1c — the show, the way the show runs it (E13, and R0 again)**

    hyperspace engine stop
    hyperspace                                               # the default launch: engine + panel process

On the show's setup and set: load each patch in order, undo and redo,
record 60 s (`record_frames.py`: 0 missing), watch SYSTEM's frame-time
card for 5 minutes on the heaviest patch, quit (closing the panel's window closes
the panel only; quit the engine with Ctrl-C in its terminal or
`hyperspace engine stop`) and relaunch: the meta controller comes back.
Read `hyperspace probe frames` and `hyperspace probe panels` every 30 s
through the 5 minutes, and keep SYSTEM's Panel card in view. Then the same 5
minutes with the rollback, launched as `hyperspace --engine --panel here`
(plain `--panel here` serves no control socket, so neither probe answers):
its panel's time is the `panel` stage of `hyperspace probe stages`. Compare
the two runs' cards and probes.

**Pass:** M1a and M1b's lines as plan 112's E9 and E10, and the panel's own
frames (`probe panels`) with no gap over 100 ms outside the kill; M1c no
frame over 16.7 ms with the panel process that the rollback run does not
also show, and the panel process's frame times within the rollback's
`panel` stage plus a frame. On a pass, PR 1 and PR 3 merge. On a fail, a finding in plan 112 §5
and a PR; `--panel here` stays.

## 5. Owner decisions

**D1 — when PR 1 (the default) merges.**
The default moves what a plain `hyperspace` does on the show Mac.
A: merge PR 1 now; `--panel here` is the rollback if the show needs it.
B: merge PR 1 after M1, with PR 3.
**Recommendation: B.** Plan 112 §4 tied the default to R5–R7, which did not
run, and a show launched the old way would meet a new default. PR 2 does
not depend on PR 1, so nothing waits on it but the default itself.

**D2 — how panel tests drive the panel** (§2).
A: in the test's process over the real transport. B: two processes each.
**Recommendation: A**, B kept for kill, two-panel and every-page-once checks.

**D3 — hot reload of panel code.**
The panel's pages are no longer in the process the engine reloads.
A: the panel process runs its own `HotReloader` over the panel's modules,
re-classing `ui.Panel` in place (its state kept). B: a save of a panel
module restarts the panel process (the engine's reloader sees the file and
asks `panel restart`; about 2 s, the panel's own state lost). C: neither;
`hyperspace panel restart` by hand.
**Recommendation: A** (the reloader already takes a module list and its
targets; the panel's loop polls it as `app`'s does), B as the stopgap
until it lands.

**D4 — the Kinect panes when the in-process panel goes.**
They read the device object in place and say "elsewhere" in a panel process
(DEBT `kinect-pane-device-object`).
A: fix the DEBT (a Kinect read and verbs in `surface`) before PR 3 merges.
B: merge PR 3 and accept no Kinect pane until the fix.
**Recommendation: A** if a show uses a Kinect before the fix would land; B
otherwise.

**D5 — what a second plain `hyperspace` does.**
With the default, a second launch is refused because an engine runs.
A: refuse in words, naming `hyperspace panel` (built in PR 1).
B: the second launch brings the running engine's panel to the front (or
starts it, `panel restart`), as a second app launch does on a Mac.
**Recommendation: B** in a follow-up: it is what a person double-clicking
expects; A is what PR 1 does.

**D6 — closing the panel's window.**
With the panel its own process, closing its window (⌘Q included) quits the
panel (exit 0: not started again) and leaves the engine running.
A: keep it (the panel is a client; the engine is quit from its terminal,
`engine stop`, or SYSTEM). B: closing the panel the engine supervises asks the
engine to quit (the owner's token admits `quit`).
**Recommendation: B** for the supervised panel only: one window to quit is
what the show expects; a second `hyperspace panel` keeps A.
