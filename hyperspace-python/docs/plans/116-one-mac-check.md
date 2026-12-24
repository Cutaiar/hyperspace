# Plan 116 — one Mac check: everything waiting on the show Mac, in one run

**A spike plan, not run** (2026-12-23). One session on the show Mac runs every
check that the cloud sessions have left for a Mac, in one order, with one set of
rules and one results branch. It replaces the separate prompts for #846's M1
rerun and #874's check, and the "still to do on your Mac" lists that merged PRs
left behind.

Start it only after the Rust render-thread run (plan 115 §12, on #883) has
finished on this Mac. That run is not repeated here; §2 says what is reused.

## 1. Rules for the whole run

- **The owner's home.** The show checks need the show's own set-up, so this
  run uses the real `~/Hyperspace` with the owner's consent, an exception to
  CHECKPOINT's standing rule for this run only. There, the agent reads only
  the engine's log and the stall log, writes no file itself, and does nothing
  in the app that saves: no patch or group saved, no library file, no setting
  or `machine.json` changed. Undo and redo are fine (they save nothing).
  **Every check that saves runs in a scratch home** with a disposable library
  holding a copy of one patch group (`HYPERSPACE_HOME` and `HYPERSPACE_ENGINE`
  set to fresh temp folders, the library pointed at a temp folder, as
  `tools/panel_suite/run.py` on #894's branch sets them up); such checks are
  marked **[scratch]**. B6's suite makes its own.
- **Measure, don't fix.** Change no code, no `machine.json`, no library, no
  patch and no setting in the real home; a cold start is timed in a scratch
  home.
- **Record a failure and keep going.** On a failure, spend at most 15 minutes
  diagnosing it, write down what you found, and go on to the next check. Stop
  the whole run only if the Mac is left in a state that spoils what follows,
  such as an engine that won't stop or a broken environment.
- **A clean start for every block.** Run `hyperspace engine stop`, check out the
  block's commit, run `uv sync`, then do a full restart, not a hot reload. At
  the top of each block's results, record:
  - `git rev-parse HEAD`;
  - the load average (`uptime`);
  - whether the Mac is on power;
  - the displays and their refresh rates.
- **Measure the panel and the engine side by side.** Wherever the engine is
  running, read `hyperspace probe panels` next to `hyperspace probe frames`.
  #875's `cpu_ms`, `preempted` and `load` say whether a hitch is real work or a
  busy Mac: quote them for every hitch reported.
- **Results.**
  - **Where:** everything goes on one new branch, `claude/mac-check-116`, under
    `hyperspace-python/docs/plans/assets/116-mac-check/`. Use one folder per
    block (`b1-846/` … `b6-894/`). Each folder holds its raw files and a
    `RESULTS.md`.
  - **When:** commit and push at the end of every block, so a stop midway
    loses nothing.
  - **The PR:** open a draft PR after the first block and add to it as you go.
    Don't commit to `main` or to any PR's branch.
- **Progress.** Keep `PROGRESS.md` in that folder with the block and step you
  are on. A session that resumes the run starts from it.
- **At the end:**
  - check out `main`;
  - run `uv sync`;
  - say how to launch the app the way the show does.

## 2. Before starting (the owner, about 10 minutes)

1. **The Rust run's results are on #883.** Plan 115 §12 steps 1–3 ran on this
   Mac, and their tables are in `docs/plans/assets/115-rust-render-core/mac.md`
   on #883's branch. Don't repeat them. Steps 4 and 5 did not run: step 4's
   camera was `lost`, so the patch drew without its picture. They are done
   here, step 4 in B2 and step 5 in B3, and they decide plan 115's gate.
2. **No other Claude session** is driving Hyperspace on this Mac. The session
   that ran the M1 rerun, `pr-846-plan-114-m1a`, has nothing left in flight and
   can be closed.
3. **This run's setup:**
   - the Mac is on power;
   - every GPU app is quit;
   - Rust and CMake are installed: `brew install rust cmake`.
4. **The terminal running the session has Camera, Accessibility and Screen
   Recording permission** (System Settings → Privacy & Security). The camera
   patch, #874's recording and plan 115's steps need Camera: without it, the
   camera's channel reads `lost` and the run is void. B6's real-input scripts
   and Instruments need the other two.
5. **The show's devices are plugged in where possible:**
   - the Kinect;
   - a camera;
   - an NDI source or receiver;
   - the desk.

   Note in `PROGRESS.md` which are missing; the checks that need them are
   marked **[device]**.

## 3. The blocks, in order of what they unblock

| Block | Commit | What it settles | About |
|---|---|---|---|
| B1 | #846, `claude/panel-process-default` at its latest commit (≥ 71659bbe) | does the panel process become the default (#846 merges) | 90 min |
| B2 | `main`, then #874's branch `imports-off-the-gil` (≥ 97cdee41) | does #874 merge | 30 min |
| B3 | `main` | plan 113 §5.4 and §8: why the show Mac still hitches | 60 min |
| B4 | `main` | merged changes that were never run on a Mac (#857, #864, #880, #881, #882, #891) | 45 min |
| B5 | #887's branch, then #896's | do #887 and #896 merge | 20 min |
| B6 | #894's branch `claude/panel-functional-suite` | does the panel suite work on a Mac, so it can replace the hand checks | 30 min |

The whole run takes about 4½ hours. It splits well into two sittings, B1–B2
and then B3–B6.

### B1 — #846: the panel in its own process by default

Run M1 as plan 114 §4 sets it out (on #846's branch:
`docs/plans/114-panel-out-of-process-only.md`), all of it, from M1a through
M1c. Its pass lines stand. Two things are new since the last run:
- #895's fix for the side-pane sections stalling on their first visit;
- every fix merged since c83524c6.

Also record:

1. **Side-pane first visits (#895).** Open each side-pane section once, from a
   clean start:
   - HANDS;
   - SEQ;
   - every other section.

   For each, record the panel's longest frame from `probe panels`. The last run
   had HANDS at about 900 ms and SEQ at about 750 ms; after #895, on a busy
   Mac, it had 66–166 ms. The pass line for a section's **first** open is
   200 ms (the owner's ruling: what is left is DEBT `panel-first-reads-wait`).
   Every later visit, and every other panel frame, keeps M1's 100 ms line.
2. **Start and restart stalls.** The panel's worst frame when it starts, and
   again after it is killed and restarts. These were about 1.05 s and 0.82 s
   before #878. Record `cpu_ms`, `preempted` and `load` for each.
3. **The duplicate client.** Record `hyperspace engine status`'s list of
   clients at three points:
   - after a clean start;
   - after a kill and restart;
   - when M1b's second panel joins.

   Say when `panel.2` appears, which pid and session it is, and whether it is
   ever freed. Diagnose only.
4. **Forms read fresh [scratch].** On the copied patch in the scratch home,
   with `--panel process`, save a new note. Reopen Update Patch within
   two seconds and save without changing anything. The new note must survive.
   Do the same for the save-as name.
5. **The engine's unexplained exit.** If the engine ever exits on its own, keep
   its log and the stall log. One run elsewhere reported "the engine wrote no
   log (exit 1)".
6. **Panels defer to the engine (plan 113 §5.4).** With M1c's heaviest patch
   loaded on air (#846's branch predates `hitchtrace --load` loading on air,
   so drop `--load` and run `hyperspace load <patch> --air` from a second
   terminal within the warm-up), run the two `hitchtrace` commands in §5.4: the panel idle, then a
   person dragging GRAPH's canvas and opening the media browser. Pass: the
   engine's p99 with the panel busy is within 0.5 ms of idle. Keep the output
   under `b1-846/`, not under plan 113's folder.

**Verdict:** does #846 merge? Give a table with one row per check: its id, pass
or fail, and the file holding its evidence. Then list everything that froze,
hitched or misbehaved, each with its probe evidence.

### B2 — #874: the first imports no longer stop the engine

Run the check written for #874, unchanged; it is attached in §5.
1. Do the baseline on `main` first.
2. Then do the same on `imports-off-the-gil`.

**[device]** The recording step needs a camera and an NDI output.

Then run plan 115 §12 step 4 on #874's branch. That plan asks for it once
"the GIL PRs are in", and #874 is the last one. #874's branch predates
`hitchtrace --load` loading on air, so load the patch by hand:

    .venv/bin/python tools/hitchtrace.py --ms 25 --seconds 60 --warmup 35 -- --engine --panel process
    # in a second terminal, within 30 s:
    .venv/bin/hyperspace load flow/flow-obstacle --air

Before the recording starts, the camera's pane must show a picture, and
`hyperspace engine status` must not say the channel is `lost`; otherwise the
run is void. Read the result against plan 115 §0's list: late frames in GL
calls, late frames in Python on the main thread, another thread holding the
GIL, or no late frames.

**Verdict:** does #874 merge? Give a table comparing `main` with #874:
- the time to the first `engine status` answer;
- the "first frame" line;
- whether stopping during startup is clean or killed.

### B3 — plan 113: why the show Mac still hitches

Run plan 113 §8 on `main`: §8.1 (H1–H4), §8.2 (H5–H8), §8.3 and §8.4, each as
the commands there give them. Write the output under
`b3-hitches/`, not under plan 113's folder, and add a table of the results to
`RESULTS.md`, one row per hypothesis.

Every run here that loads a patch must draw it: on `main`, `hitchtrace
--load` loads on air; check the camera's picture as in B2.

Then run plan 115 §12 step 5 **[device]**: the show's set-up (Kinect,
cameras, hands, desk), the engine running a show patch, and `py-spy` on it:

    hyperspace engine status      # the engine's pid
    sudo $(which uvx) py-spy record --gil --threads -d 60 -r 200 -f raw -o b3-hitches/gil.txt --pid PID
    awk '{n=$NF; sub(/ [0-9]+$/,""); split($0,a,";"); t[a[1]]+=n; s+=n} END {for (k in t) printf "%5.1f%% %s\n", 100*t[k]/s, k}' b3-hitches/gil.txt | sort -rn

Report each thread's share of the GIL. A thread other than `MainThread` over
about 5 % is a finding.

Instruments' Metal System Trace (H4) needs the Screen Recording permission from
§2.

### B4 — merged changes that were never run on a Mac

On `main`, after `uv sync`:

| Check | Change | How | Pass |
|---|---|---|---|
| Golden frames | #891 and everything since | `pytest --all` from `hyperspace-python/` | Passes, or each failure is listed with its test name |
| Mandelbrot compiled | #857 | `tools/build_mandel.sh`, then `pytest tests/render/test_mandel_native.py`; load a Mandelbrot patch and dive | It builds, the tests pass, and `mandelnative.built()` is true in the app |
| Body fit compiled **[device]** | #881 | `tools/build_body.sh`, then `pytest tests/devices/test_body_native.py`; stand in front of the Kinect for 60 s | It builds, the tests pass, and the fit keeps up with the sensor (the worker's CPU in Activity Monitor, before and after) |
| Shape store **[scratch]** | #880 | Launch in a fresh scratch home (no `shape-cache/` yet) and read `probe frames` for the first 7 s; stop, and launch again in the same home | The cold launch builds in the background at low priority without frames over 50 ms; the warm launch reads the store |
| Window handling | #882 | In the engine's and the panel's windows: typing in a field, hotkeys, dragging a window between displays, fullscreen in and out; the watcher process's CPU in Activity Monitor | All work as before; the watcher uses under 1 % of a core |
| Save panel **[scratch]** | #864 | Save to… on an output, in the scratch home, saving into a temp folder | The panel opens expanded, in list view, sized, with no name filled in, and the save works |

### B5 — open PRs that only need a look

1. **#887** (`claude/morph-switch-hitch`): shape morph with no hitch on a switch.
   - Load a patch with a vertices morph.
   - Switch 120-cell → 600-cell, and then Borromean rings → Septafoil knot,
     each for the first time since launch.
   - Read `probe frames` across each switch, on `main` and then on the branch.
   - Pass: the branch's switch frame is under 50 ms, against about 300 ms on
     `main`.
2. **#896** (`claude/determined-mendel-ykcfxy`): the channel node's side pane,
   redrawn.
   - Look at it in a real window at three widths: narrow, middle and wide.
   - Use the hold button, the position track (scrub it), the bin's thumbnails,
     the picker (open it, cancel, Esc) and the knobs.
   - Take a screenshot at each width.
   - Pass: nothing is cut off or overlaps, except the known clipping of the key
     controls under "black is clear".

**Verdict** for each: does it merge?

### B6 — the panel suite (#894)

#894 is a draft, so run it from its own checkout and keep it apart from what
you check:

    git worktree add ../hs-894 origin/claude/panel-functional-suite

From there, run `tools/panel_suite/run.py`:
- with windows shown, not `--hidden`;
- on a quiet Mac;
- every script, plus the kill scenario;
- with `--os` for the real-input scripts, which need §2's permissions.

It starts its own engine on a scratch home and does not touch the show's.

Report:
- each script's pass count;
- for each failure, whether it is a fault in the suite or a fault in the app.

Compare its timings with B1's hand checks.

**Verdict:** for which of plan 114 §4's hand checks can the suite stand in
from now on?

## 4. What comes back

`RESULTS.md` at the top of `116-mac-check/` holds:
- one line per block: pass, fail or not run, with a link to the block's folder;
- each PR's verdict:
  - #846;
  - #874;
  - #887;
  - #896;
  - #894's suite;
- the list of every new fault, each with its evidence. The cloud sessions fix
  from this list;
- plan 113's table of results for its §10.

## 5. #874's check, attached

From `hyperspace-python/`:

1. **Baseline on `main`**
   - Run `git checkout main && git pull`, then `hyperspace engine stop`.
   - Reproduce a first launch:
     `uv sync --reinstall-package av --reinstall-package pyobjc-framework-AVFoundation --reinstall-package cyndilib`.
   - Time it:
     `time (uv run hyperspace engine start --no-window && uv run hyperspace engine status)`.
   - While it starts, try `hyperspace engine status` every second and note
     when it first answers.
   - Run `hyperspace engine stop` once during the slow start, and note whether
     it stops cleanly or is killed after 10 s.
   - Then let a launch finish normally and stop it.
2. **#874**
   - Check out `imports-off-the-gil` at its latest commit, run `uv sync`, then
     `hyperspace engine stop`.
   - Repeat step 1 exactly: the reinstall, the timed start, polling
     `engine status` each second, and a stop during startup.
   - Read the "first frame N.N s after launch" line from `engine.log`, which
     sits in the engine's folder (`daemon.log_path(daemon.folder())`).
   - **[device]** With the engine up, start a camera and an NDI output, and
     record 10 s.
     - The recording must have 0 missing frames
       (`tools/record_frames.py <file>`).
     - Its sound must be in sync.

**Pass:**
- On #874, the engine answers `engine status` and draws within a few seconds
  of launch, even on a first launch.
- A stop during startup is clean.
- The recording is whole.
