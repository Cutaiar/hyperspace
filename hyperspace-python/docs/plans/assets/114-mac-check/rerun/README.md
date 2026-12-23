# M1 rerun, 2026-12-23: PR #846 at 220894a7 (holds #869)

**Verdict: #846 does not merge. M1a fails on the panel's own frames.** M1b and M1c were not run, nor M1a's hand checks and page-open timings.

| Check | Measured | Result | File |
|---|---|---|---|
| Engine start: panel in its own process | pid 70323 | pass | `m1a-status.txt` |
| Panel back after `kill -9` | new process 0.73 s, first report 1.8 s | pass | `m1a-run.txt` |
| Recording: missing frames | 0 of 3609 | pass | `m1a-record-frames.txt` |
| Recording: repeated frames | 1590 at the default threshold; 7 at `--still 0.05`, all in the first 0.1 s (the patch moves slowly) | pass, read at 0.05 | `m1a-record-frames-still005.txt` |
| Panel: no gap over 100 ms outside the kill | 100–123 ms about once a second; p99 95–114 ms; 10–20 frames over 33 ms per 10 s | **fail** | `m1a-probes.txt`, `m1a-panels-after.json` |
| Engine frames while recording | p50 16.7 ms, p99 19–22 ms, one 95 ms at record start | recorded | `m1a-probes.txt` |

## What stalls

Every stall is in the `wire` part. A read not asked for in `LAPSE_FRAMES` (30 panel frames, about 0.55 s) is read afresh by a blocking ask when it is asked again (`surface/wire/remote.py`, `_read`). Reads polled once a second therefore always lapse, and several block in one frame: `library['loadable']` (to 55 ms), `media_channels` (47), `library['env']` (33), `library['hands']` (20), `library['output']` (17), `dream_rate` (36), `library['seq']` (35). See `m1a-slow-asks-15ms.txt`, from `slowasks.py.txt` (a temporary second panel that times each blocking ask).

It happens with and without a recording running. The rollback (`--panel here`) makes no such asks.

## Also seen

- Panel start and restart stall up to 1052 ms and 818 ms, in `wire`, around the first reads.
- `engine status` lists two panel clients (`panel`, `panel.2`) with one panel process; the first run's status shows the same.
- `panel sample` shows the panel's main thread mostly waiting (67%).

## Conditions

AC power, High Power mode. Not restarted (34 days up): `fseventsd` at about 100% CPU and 34 GB, load average 16–25, VS Code open. Per-read times may be inflated by that; the blocking is in the code.

## Second run, VS Code closed (`vscode-closed/`): the same fail

| Check | Measured | Result |
|---|---|---|
| Panel back after `kill -9` | 0.61 s, first report 1.7 s | pass |
| Missing frames | 0 of 3608 | pass |
| Repeated frames at `--still 0.05` | 5, all in the first 0.2 s | pass |
| Panel gap over 100 ms outside the kill | to 128 ms, p99 95–116 ms, 16–22 frames over 33 ms per 10 s | **fail** |

Each blocking ask takes a median 16–19 ms, about one engine frame, so five or six of them in one panel frame make the 100 ms whatever else the Mac is doing. Load stayed 25–29 from `fseventsd` and Spotlight.
