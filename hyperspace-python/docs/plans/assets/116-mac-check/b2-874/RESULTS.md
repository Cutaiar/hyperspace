# B2 — #874 (`97cdee41`) against `main` (94402908) — **merge**

Scratch home, engine with no window, packages reinstalled before each timed launch
(`run.txt`). Screen locked.

| | `main` | #874 |
|---|---|---|
| first `engine status` answer | 1.7 s, 4.6 s | 1.4 s, 1.4 s |
| "first frame" line | none in the log | 1.1 s after launch |
| stop during startup | 7.6 s | 0.6 s |

Recording on #874, camera `connected` and NDI out, 10 s: 0 frames missing, 0 exact copies
(`pr874/record_frames.txt`). Not checked: sound sync (no source fed it).

An earlier take read the camera `lost` 6 s after launch and was discarded.

Plan 115 §12 step 4 on this branch (`step4/`): camera connected, 60 s, **no late frames** (6194 frames,
p99 13.0 ms, worst 22.9, none over 25).
