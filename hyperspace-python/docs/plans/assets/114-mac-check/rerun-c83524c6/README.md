# M1 at c83524c6

Show Mac, on power, one output. Load 8 to 32 through the run. **The Mac was not
quiet:** a coding agent was running test engines and panels on it at the same
time, beside macOS daemons (fseventsd held a core) and the management and
security agents. The passing numbers were met under that load. The failing
section times may be somewhat inflated by it; the blocking reads behind them are
in the code.

**Verdict: M1a fails. M1b and M1c were not run.**

## M1a

| Check | Result |
|---|---|
| Panel back after `kill -9` | 0.74 s (first report 1.8 s) |
| Missing frames in the 60 s recording | 0 |
| Repeated frames (`--still 0.05`) | 18 in 5 runs: 17 in the first 0.4 s, 1 at 24 s |
| Panel while recording, outside start and restart | no frame over 36 ms |
| Engine while recording, after the patch load | no frame over 26 ms |
| Two quiet minutes afterwards | panel max 26 ms, engine max 22 ms |
| Stall when a panel process starts / restarts | 1081 ms / 821 ms |
| **Opening side-pane sections** | **fails** |

A few 85 to 137 ms panel stalls in `panels-after.json` fall while
`record_frames.py` was loading the Mac, and did not recur in the quiet minutes.

## Sections

A second panel process (`tools/panel_harness.py` with `cycle.py`) opened every
section four times. Longest frame of each visit, ms:

| Section | Reads that blocked | Four visits |
|---|---|---|
| hands | 78 to 82 | 934, 861, 817, 944 |
| seq | 71 to 72 | 744, 764, 711, 795 |
| routing | 11 | 158, 195, 119, 155 |
| system | 8 | 133, 129, 161, 120 |
| output | 8 | 111, 146, 145, 130 |
| loadable | 4 to 5 | 86, 130, 97, 114 |
| audio | 6 to 7 | 81, 81, 113, 114 |
| players | 1 | 67, 113, 82, 62 |
| selection | 0 | 17 |

The stalls are all in `wire`, with 8 to 12 ms of CPU and no preemption. The
engine and the supervised panel were not disturbed (engine max 25 ms).

## Cause

`RemoteSurface._read` drops an answer the panel has not asked for in
`LAPSE_FRAMES` frames and `LAPSE_S` seconds and asks it afresh, waiting, one
read at a time. Each wait lasts until the engine's frame thread reads the
request, about 10 ms. So every return to a section costs what its first open
does.
