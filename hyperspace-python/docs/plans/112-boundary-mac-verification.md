# Plan 112 — the engine boundary, verified on the Mac

**A spike plan, not a build** (2026-12-19). Plan 104 split the panel from the
engine in four phases. Every number behind its budgets and defaults was
measured on Linux in CI's container, against Mesa's software renderer and
stand-ins for Syphon and the display. This plan runs those numbers once on
the owner's Mac (M3 Max, macOS 26) and turns each into a pass, a fail or a
decision.

Check each command against the tool's own `--help` before the run. Where a
tool and this plan disagree, the tool is right.

## 0. Why

Three of the boundary's decisions wait on this run, and so does "done" for
Phases 2 and 3:

- whether the panel's default can move from `--panel here` to
  `--panel process` (DECISIONS: pacing `shown` and the panel process as
  default, both conditional on the Mac);
- which pacing is the default (`paced` now, `shown` recommended);
- whether GRAPH's frame-thread costs are within budget after the per-node
  rebuild, or need the shape delta (DEBT `graph-json-whole-on-the-frame`).

## 0a. Tonight: the show comes first

The show runs on one Mac with the panel in the engine's own process
(`--panel here`, the default). Nothing on the network and no panel process
is in the show. So tonight's order is:

1. **R0, the show rehearsal**, on the show's own setup. If it fails, stop:
   the failure is what gets fixed before the show, and the rest waits.
2. **The measurement runs R1–R4**, which only read and never change the
   setup.
3. **The panel-process runs R5–R7**, only if there is time. Their results
   are for after the show; `--panel process` stays off for the show.

Leave the Mac as the show needs it: quit everything the runs started
(`hyperspace engine stop`), and relaunch Hyperspace the way the show does.

## 1. The estimates under test

| # | Estimate (Linux) | Where it came from | Pass on the Mac |
|---|---|---|---|
| E1 | The control server costs the frame little with 0–2 clients; a batch lands in about 1.3 ms, mostly the undo snapshot | `tools/control_cost.py`; Phase 2 | serve + land p99 ≤ 2 ms with 2 clients |
| E2 | A flooding client is held to the 4 ms landing budget, about 12 ms of a frame at worst on Linux | #788 | no frame over 16.7 ms while a client floods |
| E3 | Sharing output 1 and a 40-cell atlas costs the render frame about +0.25 ms; each extra picture kind < 0.1 ms | picture spike; #829 | output 1 + atlas ≤ 0.5 ms; each kind ≤ 0.1 ms p50 |
| E4 | Holding ON AIR when nothing else reads output 1 costs about 10 ms (llvmpipe) | #819 | measured; ≤ 1 ms or a DEBT entry |
| E5 | The ON AIR inset sees ≥ 95 % of output 1's frames in a panel process | #826, #830 (simulated 99.6 % paced) | ≥ 95 % seen with `paced` and `shown`, every display |
| E6 | `vsync` and `shown` cut the hidden-inset CPU to about 390 ms/s | #830 | `shown` holds ≥ 95 % with the inset on and doesn't hitch at the switch |
| E7 | GRAPH's build after a shape change: 5–10 ms now, about 2–3 ms for a route edit after the per-node rewrite | #832, #834, rewrite PRs | route ≤ 3 ms, any edit ≤ 6 ms on kinect-mirror |
| E8 | GRAPH's JSON send to a panel process: about 3.6 ms, encode 0.31 ms (orjson) | #828, #833 | whole send ≤ 4 ms |
| E9 | A panel killed mid-show leaves output 1 whole: worst frame gap 3.6–5.7 ms (Linux) | #822, #826 | 0 frames missing, 0 repeats in a 60 s recording |
| E10 | Two panel processes on one engine, one killed: worst gap 10.7–15.4 ms (Linux) | #826 | no gap ≥ 16.7 ms on output 1 |
| E11 | The fast feed costs about 3 µs per watched id per frame | Phase 1 | ≤ 10 µs per id |
| E12 | A page's first reads in a panel process wait up to about 1.3 s (SEQ) | #826 | measured; ≤ 300 ms or a DEBT entry stands |
| E13 | Phase 2's whole: Telephone and a plugin stand-in attached, no frame over budget | Phase 2 "Done when" | 0 frames over 16.7 ms in 5 min on `field-wave-slow` |

## 2. Before the run

- `main` with the per-node rebuild merged. Run `uv sync`, then
  `tools/migrate_library.py --apply` once if it hasn't been run since plan 108.
- Quit Hyperspace and every other GPU app. Plug in power, turn Low Power Mode
  off, and close every external app that draws.
- Say which displays are attached: the built-in screen (ProMotion, 120 Hz) and
  the external one with its top rate, and whether it offers variable refresh.
- Make a results folder: `docs/plans/assets/112-boundary-mac/`. Every run
  below writes its JSON there, named as the run's row.

## 2a. Gaps in the tools

- **No flooding client:** `control_cost.py` has none, so E2 is held only by
  the Linux test tonight. A single-machine show has no outside clients, so it
  doesn't matter for the show.
- **No `--json`:** `graph_build_cost.py` and `graph_json_cost.py` print a
  table; R4 keeps the table as text.

## 3. The runs, in order

Run from `hyperspace-python/`. Each block is about 5–15 minutes.

**R0 — the show rehearsal (before anything else)**

On the show's setup, with the show's displays, desk, pads and Kinect attached:

- Pull `main`. Run `uv sync`, `tools/migrate_library.py --apply` (once since
  plan 108), and a full restart (not a hot reload).
- Launch Hyperspace the way the show does (`--panel here`, the default).
- Load each patch of the show's set in order. Check its devices come up on
  GRAPH, its routes answer the desk and pads, and the Kinect sees people
  (with #813's depth cut, if it has merged).
- Undo and redo a few edits. The footer should say "undid: …".
- Record 60 s of a moving patch, then run
  `.venv/bin/python tools/record_frames.py <file>`. The pass line is 0 frames
  missing.
- Watch SYSTEM's frame-time card for 5 minutes on the heaviest patch of the
  set. The pass line is no frame over 16.7 ms that you can see.
- Quit and relaunch: the meta controller (analyzers, desk rows, tempo) comes
  back as it was.

**R1 — the control server's cost (E1, E2, E11)**

    .venv/bin/python tools/control_cost.py --seconds 30 --clients 0 1 2 --out docs/plans/assets/112-boundary-mac/control-cost.json

E2, the flood, has no Mac tool yet: `control_cost.py` takes only
`--seconds`, `--clients` and `--out`. See §2a.

**R2 — pictures' cost (E3, E4)**

    uv run python -m tools.picture_spike.share_cost --publisher syphon --json docs/plans/assets/112-boundary-mac/share-cost.json
    uv run python -m tools.picture_spike.share_cost --kinds --publisher syphon --json docs/plans/assets/112-boundary-mac/share-kinds.json

**R3 — pacing, one row per display (E5, E6)**

    uv run python -m tools.picture_spike.pacing --display window --screen 0 --hz 120 --insets on,off --repeat 2 --seconds 20 --json docs/plans/assets/112-boundary-mac/pacing-builtin-120.json

Then again for:
- the built-in screen at 60 Hz;
- the external screen at 60 Hz and at its top rate, and in variable refresh if
  it has one (`--screen 1 --hz <rate>`);
- each again with `--work 18`, and with `--spike 30 --spike-ms 25`.

The table to fill is in `docs/plans/assets/104-engine-boundary/panel-pacing.md`.

**R4 — GRAPH (E7, E8)**

    .venv/bin/python tools/graph_build_cost.py --edits 20 | tee docs/plans/assets/112-boundary-mac/graph-build.txt
    .venv/bin/python tools/graph_json_cost.py --changes 20 | tee docs/plans/assets/112-boundary-mac/graph-json.txt
    .venv/bin/python -m pytest -n0 tests/surface/test_graph_json.py -k budget

**R5 — the show: the panel in its own process, killed while recording (E9, E12)**

    hyperspace engine stop
    hyperspace engine start --panel process
    hyperspace engine status                                # panel: its own process, pid N
    hyperspace load kinetic/kinetic-tunnel --air
    hyperspace record --format hd --for 60s &
    sleep 20; kill -9 <panel pid>                           # the panel is back within about 1 s
    sleep 45
    .venv/bin/python tools/record_frames.py <file>          # missing 0 frames in 0 gaps, repeated 0 in 0 runs

Then by hand, in the panel process, with a stopwatch for each page's first
open (E12):
- GRAPH with the inset, thumbnails, the effect picker and a media bin;
- a channel on `panel:graph`;
- a file dropped on output 1;
- ⌘Z, ⌘[ / ⌘] and the keys;
- a native Load track, Add file… and Save to;
- `kill -URG <panel pid>` brings it forward, and ⌘-Tab shows two Python icons;
- SEQ's first open.

**R6 — two panels (E10)**

    hyperspace panel --frames 0 &                           # a second panel process

Edit from both, kill one, and check the other and output 1 carry on. Record
60 s across the kill and run `record_frames.py` on it.

**R7 — Phase 2's whole (E13)**

On `field-wave-slow`, with the engine started headless
(`hyperspace engine start --no-window`), attach at once:
- the Telephone client (or `tools/control_cost.py`'s client as its stand-in);
- a plugin stand-in feeding 4 lanes at 120 Hz;
- the panel process.

Run for 5 minutes. Then compare SYSTEM's frame-time card between
`--panel here` and `--panel process`, and check `publish syphon` and a 60 fps
recording while it runs.

**R8 — what's left from #819**

Each of these is a pass or a fail, by hand:
- the plugin's clock agrees with Python's after the Mac sleeps;
- spot checks of the encoded panel: every page opened once, with `--panel here`.

## 4. What each result decides

| If | Then |
|---|---|
| R3: `shown` ≥ 95 % on every display, no hitch | `shown` becomes the default pacing (DECISIONS) |
| R5 and R6 pass, and R7 has no frame over budget | `--panel process` becomes the default; DEBT `two-panel-hosts` starts (the in-process host retired on the owner's word) |
| R4: route > 3 ms or any edit > 6 ms | the shape delta (DEBT `graph-json-whole-on-the-frame`'s fix) is planned |
| R2: E4 > 1 ms | holding ON AIR gets its own fix |
| R5: SEQ's first open > 300 ms | DEBT `panel-first-reads-wait` is fixed before the default moves |
| any run fails its line | a finding in §5 and a PR, not a changed line |

## 5. Findings

Run on the owner's M3 Max, macOS 26, on power, the night before a show
(2026-12-19), on `main` at 398ffaf0. Only the built-in screen (ProMotion,
120 Hz) was attached. Files are in `docs/plans/assets/112-boundary-mac/`.

**R0, the show rehearsal, did not pass.** It stopped on the first fail, as
the plan asks. What it found:

- A plain `hyperspace` launch is a whole engine of its own and replaces
  `hyperspace engine start`'s, so a second launch closed the first.
- The first 20 s after an engine starts run at 5–10 fps while things warm up,
  with a few half-second hangs; after a patch load, one 250 ms hang.
- The Hypercube patch settles at 17 ms. The patches with a camera, a mask or
  Vision do not: `datamosh-playground-base-mask` 38 ms, `flow/flow-obstacle`
  27 ms mean with spikes of 65–165 ms (`camera-stall/`).
- On the mask patch the frame thread spent 39 % of its time in
  `glTexSubImage2D`: a decoded frame written from memory into a texture is
  synchronous in Apple's GL, 11 ms for 1280 × 720 (`writes-0.json`). Filling
  the texture from a buffer costs 0.13 ms and takes the patch to 22 ms
  (`writes-1.json`, `W1-frames.json`). A ring of three textures did nothing.
  The fix is PR #838.
- On `flow/flow-obstacle` the GPU passes total 3–4 ms; the frame thread
  waits in `glReadPixels` (14 %, the readback that feeds Vision) and spends
  about 40 % in Python. Reading back into a buffer took the wait to 7 % and
  changed no frame time. The 130–165 ms spikes are unexplained: the owner
  suspects other programs on the machine, which was not checked.
- `kill -USR1` writes nothing to the stall log in engine mode, and the log
  records only stalls of 2 s or more.
- `os.stat` takes 2–5 % of the frame thread's time; the caller is unknown.

**R1–R4**

| # | Measured | Pass line | Result | File |
|---|---|---|---|---|
| E1 | slot p99 4.73 ms with 2 clients (serve alone 0.65; 5.89 with 1; 0.92 with none); round trip 21 ms | ≤ 2 ms | **fail** | `control-cost.json` |
| E2 | not measured: `control_cost.py` has no flooding client | no frame over 16.7 ms | – | – |
| E3 | frame p50 +0.02 ms (1 client), +0.39 ms (2 idle); each kind CPU p50 ≤ 0.073 ms, GPU p50 ≤ 0.078 ms. The Syphon publisher raised `NSOpenGLContextNotFoundException` on every publish, so the copy may not have run | ≤ 0.5 ms; kinds ≤ 0.1 ms | numbers pass, **inconclusive** | `share-cost.json`, `share-kinds.json` |
| E4 | no case of its own; holding output 1 costs ≤ 0.4 ms (same publisher error) | ≤ 1 ms | **inconclusive** | `share-cost.json` |
| E5 | 24.9 % seen in every cell, every pace, at 60 and 118 Hz alike; Linux read 99.6 % | ≥ 95 % | **fail** as measured; the constant figure points at how the harness counts | `pacing-builtin-120*.json` |
| E6 | `shown` 24.8 % seen; hidden-inset CPU 750–765 ms/s at 120 Hz against 400 ms/s at 60 Hz; `vsync`, `late` and `shown` fell to 62 Hz with 1200+ missed frames in the second repeat and in the spike run | `shown` ≥ 95 %, no hitch | **fail** | `pacing-builtin-120*.json` |
| E7 | on kinect-mirror: route 5.60, cable 6.04, node 5.89, param 5.71 ms | route ≤ 3, any edit ≤ 6 | **fail** (route; cable by 0.04) | `graph-build.txt` |
| E8 | whole send 2.53 ms (tables 0.22, json 1.92, encode 0.20, send 0.15); budget test passes | ≤ 4 ms | **pass** | `graph-json.txt`, `graph-json-budget.txt` |
| E9 | not run (panel in its own process) | 0 missing, 0 repeated | – | – |
| E10 | not run | no gap ≥ 16.7 ms | – | – |
| E11 | the tool prints no per-id figure | ≤ 10 µs per id | – | – |
| E12 | not run | ≤ 300 ms | – | – |
| E13 | not run | 0 frames over 16.7 ms in 5 min | – | – |

Not run: the built-in screen at 60 Hz (a display-mode change), the external
screen (not attached), R5–R7 and R8. The pacing runs with `--work 18` and
`--spike 30 --spike-ms 25` are in `pacing-builtin-120-work18.json` and
`pacing-builtin-120-spike.json`.

**What the results decide (§4)**

- R3 did not reach 95 %: `shown` does not become the default; `paced` stays.
  The 24.9 % needs one look at how `seen` is counted before it is believed.
- R5–R7 did not run: `--panel process` stays off the default.
- R4: the route edit is over 3 ms: the shape delta is planned.
- R2: E4 has no figure of its own, and the Syphon publisher did not run: the
  decision waits for a run where it does.
