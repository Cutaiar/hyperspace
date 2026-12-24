# The show Mac's tables

M3 Max, macOS 26.6, OpenGL 4.1 Metal - 90.5, built-in ProMotion screen, on power, 2026-12-23.
Up 34 days; `fseventsd` held about a core throughout, load average 4 to 10. Commit 727ab28f with
the two spike edits this commit holds (the sample count said to the renderer; `--hz` as the Rust
thread's timer). `late` counts frames over 1.5 periods of the rate judged against.

## 1. Paced by the display, judged at 120 Hz, 1280 x 720 (1 run)

| cell | frames | interval ms p50 / p99 / worst | late | motion age | params age | CPU p50 | read ms p50 / p99 / worst |
|---|---|---|---|---|---|---|---|
| loop:idle | 597 | 8.3 / 14.6 / 21.9 | 15.6 % | 8.3 / 14.6 / 21.9 | 8.3 / 14.6 / 21.9 | 1.8 | – |
| carry:idle | 578 | 8.3 / 17.4 / 31.6 | 13.5 % | 8.3 / 17.4 / 31.6 | 17.5 / 28.2 / 43.2 | 1.2 | – |
| loop:worker | 594 | 8.3 / 16.2 / 18.3 | 18.9 % | 8.3 / 16.2 / 18.3 | 8.3 / 16.2 / 18.3 | 1.4 | – |
| carry:worker | 437 | 10.2 / 17.7 / 30.1 | 39.8 % | 10.4 / 17.7 / 30.1 | 21.7 / 38.4 / 43.5 | 0.4 | – |
| loop:hog | 20 | 256.2 / 366.3 / 366.3 | 100.0 % | 256.0 / 366.3 / 366.3 | 256.0 / 366.3 / 366.3 | 2.6 | – |
| carry:hog | 405 | 8.4 / 16.7 / 16.8 | 48.1 % | 8.4 / 16.7 / 16.8 | 28.5 / 42.1 / 42.4 | 0.2 | – |
| loop:hold | 543 | 8.3 / 66.7 / 74.8 | 19.3 % | 8.3 / 66.7 / 74.8 | 8.3 / 66.7 / 74.8 | 2.0 | – |
| carry:hold | 557 | 8.3 / 17.6 / 21.5 | 21.2 % | 8.3 / 17.6 / 21.5 | 18.0 / 72.6 / 92.7 | 1.2 | – |
| loop:stall | 595 | 8.3 / 14.7 / 22.6 | 13.6 % | 8.3 / 14.7 / 22.6 | 8.3 / 14.7 / 22.6 | 1.7 | – |
| carry:stall | 578 | 8.3 / 17.3 / 21.2 | 15.9 % | 8.3 / 17.4 / 21.4 | 19.7 / 37.4 / 38.7 | 1.2 | – |

The same, 3 runs, with a real-time thread (its schedule asked for a 60 Hz period, not 120: a
fault of the spike, since fixed; so too in part 2):

| cell | frames | interval ms p50 / p99 / worst | late | motion age | params age | CPU p50 | read ms p50 / p99 / worst |
|---|---|---|---|---|---|---|---|
| loop:idle | 1778 | 8.3 / 14.7 / 19.7 | 10.6 % | 8.3 / 14.7 / 19.7 | 8.3 / 14.7 / 19.7 | 1.7 | – |
| carry:idle | 1726 | 8.3 / 16.7 / 33.3 | 12.1 % | 8.3 / 16.6 / 33.3 | 17.4 / 29.2 / 35.1 | 1.3 | – |
| rt:idle | 1777 | 8.2 / 16.5 / 22.9 | 10.7 % | 8.2 / 16.5 / 22.9 | 17.5 / 31.1 / 35.6 | 1.2 | – |
| loop:hog | 53 | 267.5 / 409.4 / 409.4 | 100.0 % | 267.5 / 409.4 / 409.4 | 267.5 / 409.4 / 409.4 | 2.7 | – |
| carry:hog | 1164 | 16.6 / 16.7 / 23.9 | 54.8 % | 16.6 / 16.7 / 23.9 | 25.2 / 37.8 / 44.1 | 0.2 | – |
| rt:hog | 1122 | 16.7 / 16.7 / 23.2 | 60.6 % | 16.7 / 16.7 / 23.2 | 29.5 / 37.9 / 43.1 | 0.2 | – |

## Why the Rust thread falls to 60: the hog in another process (2 runs)

| cell | frames | interval ms p50 / p99 / worst | late | motion age | params age | CPU p50 | read ms p50 / p99 / worst |
|---|---|---|---|---|---|---|---|
| loop:hogprocs | 949 | 8.3 / 13.7 / 17.7 | 34.6 % | 8.3 / 14.1 / 28.3 | 8.3 / 14.1 / 28.3 | 1.2 | – |
| carry:hogprocs | 595 | 16.7 / 16.7 / 20.7 | 62.0 % | 16.7 / 16.7 / 20.7 | 20.4 / 32.7 / 64.9 | 0.2 | – |
| hold:idle | 916 | 8.3 / 16.9 / 22.6 | 10.7 % | 17.9 / 29.5 / 34.0 | 17.9 / 29.5 / 34.0 | 1.3 | – |
| hold:hog | 592 | 16.7 / 16.8 / 22.7 | 62.0 % | 25.5 / 39.1 / 43.2 | 25.5 / 39.1 / 43.2 | 0.2 | – |
| carry:idle | 935 | 8.3 / 16.5 / 17.6 | 11.6 % | 8.3 / 16.5 / 17.6 | 17.7 / 30.0 / 32.0 | 1.3 | – |

The Rust thread on its own 120 Hz timer, its swaps not waiting for the display (2 runs):

| cell | frames | interval ms p50 / p99 / worst | late | motion age | params age | CPU p50 | read ms p50 / p99 / worst |
|---|---|---|---|---|---|---|---|
| carry:idle | 953 | 8.4 / 14.6 / 28.7 | 8.0 % | 1.5 / 7.7 / 22.1 | 11.6 / 22.0 / 38.5 | 1.2 | – |
| carry:hog | 960 | 8.3 / 10.3 / 16.8 | 0.3 % | 0.3 / 0.7 / 8.7 | 15.4 / 26.4 / 32.6 | 0.2 | – |
| rt:hog | 955 | 8.3 / 10.9 / 21.1 | 0.3 % | 0.3 / 3.6 / 13.3 | 16.7 / 26.0 / 34.4 | 0.2 | – |
| carry:hogprocs | 958 | 8.3 / 11.4 / 17.9 | 0.5 % | 0.3 / 4.3 / 8.8 | 10.0 / 22.4 / 43.1 | 0.2 | – |

## 2. Eight busy processes on 16 cores, paced by the display (2 runs)

| cell | frames | interval ms p50 / p99 / worst | late | motion age | params age | CPU p50 | read ms p50 / p99 / worst |
|---|---|---|---|---|---|---|---|
| loop:crowd | 1184 | 8.3 / 14.1 / 18.8 | 31.6 % | 8.3 / 14.1 / 67.9 | 8.3 / 14.1 / 67.9 | 1.2 | – |
| carry:crowd | 758 | 16.6 / 16.8 / 24.4 | 58.3 % | 16.6 / 16.8 / 34.3 | 20.1 / 43.7 / 84.4 | 0.3 | – |
| rt:crowd | 740 | 16.6 / 16.8 / 23.7 | 63.0 % | 16.6 / 16.8 / 23.7 | 20.2 / 44.4 / 79.2 | 0.3 | – |

## 3. A client's read: the real engine (`kinetic-tunnel`, 640 x 360), then the Rust net thread, judged at 60 Hz

| cell | frames | interval ms p50 / p99 / worst | late | motion age | params age | CPU p50 | read ms p50 / p99 / worst |
|---|---|---|---|---|---|---|---|
| engine:idle (2 runs) | 1199 | 8.3 / 14.1 / 15.8 | 0.0 % | – | – | 3.6 | 3.4 / 12.5 / 12.7 |
| engine:worker (2 runs) | 1120 | 8.3 / 18.3 / 22.2 | 0.0 % | – | – | 3.3 | 4.9 / 15.0 / 20.5 |
| engine:hog | 77 | 62.6 / 90.6 / 90.6 | 100.0 % | – | – | 4.1 | 62.2 / 105.9 / 105.9 |
| carry:idle | 299 | 16.6 / 21.1 / 22.7 | 0.0 % | 1.3 / 4.9 / 7.7 | 14.1 / 20.3 / 29.4 | 1.2 | 0.4 / 1.6 / 9.6 |
| carry:worker | 299 | 16.7 / 20.7 / 32.2 | 0.7 % | 0.5 / 6.7 / 16.1 | 11.5 / 22.2 / 41.4 | 0.4 | 0.2 / 1.1 / 2.1 |
| carry:hog | 300 | 16.7 / 19.8 / 20.3 | 0.0 % | 0.3 / 0.8 / 3.3 | 11.5 / 28.2 / 35.0 | 0.2 | 0.1 / 0.2 / 0.5 |

One earlier `engine:idle` run gave no frames: the engine did not answer the load of its patch in
time, on its first launch from a new checkout.

## 4. The app, `flow/flow-obstacle` on air, the panel in its own process

`tools/hitchtrace.py --ms 25 --seconds 60 --warmup 35 -- --engine --panel process`, the patch
loaded with `hyperspace load flow/flow-obstacle --air`.

3,599 frames: mean 16.667, p50 16.666, p99 17.639, worst 19.643 ms; none over 25 ms. Stages, p50 /
p99: render 4.3 / 6.0, pass 1.1 / 1.3, setters 2.0 / 10.1, swap 9.0 / 11.9. GPU passes 0.68 ms.
**Channel `a`, the camera, had status `lost`**, and `channel.a`, `segment.1` and `flow.1` took 0.0 ms:
this is the patch without its picture.

Two runs before it are void: `--load` had put the patch on the deck off air, so they timed the
default scene (p99 18.6 and 19.1 ms).

## The picture

`compare.py`, Rust against `Renderer`: at most 1/255 on any pixel; 0.811 %, 0.754 % and 0.175 % of
pixels differ (shapes 15, 16, 10).
