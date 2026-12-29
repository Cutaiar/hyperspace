# Plan 116 on the show Mac, 2026-12-23

No Kinect, external camera, desk or hands. Built-in camera and software NDI.

| block | result |
|---|---|
| B1, #846 | panel usable, engine not held up |
| B2, #874 | faster to answer and to stop; recording whole |
| B3, plan 113 | not run (owner's trim), so there is no plan 113 table |
| B4, `main` tests | 9759 passed, 15 failed; 5 pass alone, 10 are listed below. Window check not run |
| B5, #887 and #896 | both pass |
| B6, #894's suite | not run (owner's trim) |
| B7, #900 | both checks pass |

## PR verdicts
- **#846: merge**, with #900 in it.
- **#900: merge into #846's branch.**
- **#874: merge.**
- **#887: merge.**
- **#896: merge.** Minor: at side width 380 the picker's empty-folder line is cut mid-sentence.
- **#894: no verdict** (not run).

## Plan 115's gate
Step 4: **no late frames**, so on this evidence the render thread waits. Step 5 was **not run**
(py-spy needs `sudo`; no show set-up either), so the reading is partial.

## New faults
1. The shape node's pane costs one 250 ms panel frame on first open (CPU in `draw`), with or without #900.
2. `hyperspace/overlay.py:143` calls `glfwGetCocoaWindow` without the GLFW lock (a test fails on it).
3. `test_type_ratchet` reports one more complaint in `pinch.py:74` on this Mac (likely the Mac's stubs).
4. At panel width 380, #896's picker line is clipped.

The other 8 test failures are the golden jobs already in DEBT (`golden-manifest-old-states`).

## Skipped: no device
Kinect, external camera, desk, hands (Ultraleap). Sound sync in recordings: no source fed it.
