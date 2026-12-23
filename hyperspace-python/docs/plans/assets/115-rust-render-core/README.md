# The spike's tables

`tools/render_spike/run.py` on a 4-core Linux cloud machine (software GL, Xvfb, `LP_NUM_THREADS=2`), 2026-12-23. What each arm and load is: `arms.py`, `load.py`. The `.json` beside this holds the same rows.

## The loop and the Rust thread (3 runs)

| cell | frames | interval ms p50 / p99 / worst | late | motion age | params age | CPU p50 | read ms p50 / p99 / worst |
|---|---|---|---|---|---|---|---|
| loop:idle | 897 | 16.6 / 20.8 / 26.0 | 0.1 % | 14.3 / 19.0 / 23.3 | 14.3 / 19.0 / 23.3 | 5.4 | – |
| carry:idle | 900 | 16.7 / 18.7 / 20.8 | 0.0 % | 9.1 / 11.0 / 12.5 | 23.6 / 25.8 / 26.9 | 2.2 | – |
| loop:worker | 837 | 17.6 / 24.6 / 28.1 | 0.5 % | 17.7 / 24.6 / 28.1 | 17.7 / 24.6 / 28.1 | 5.7 | – |
| carry:worker | 900 | 16.7 / 19.4 / 23.1 | 0.0 % | 8.9 / 11.3 / 14.5 | 21.4 / 24.1 / 27.8 | 2.1 | – |
| loop:hog | 25 | 553.5 / 664.6 / 664.6 | 100.0 % | 553.5 / 659.4 / 659.4 | 553.5 / 659.4 / 659.4 | 16.4 | – |
| carry:hog | 901 | 16.7 / 21.4 / 29.4 | 0.1 % | 9.0 / 13.5 / 21.1 | 29.5 / 35.9 / 49.5 | 2.2 | – |
| loop:hold | 893 | 15.0 / 77.6 / 81.5 | 2.7 % | 14.5 / 76.1 / 79.3 | 14.5 / 76.1 / 79.3 | 5.4 | – |
| carry:hold | 907 | 16.6 / 18.8 / 20.9 | 0.0 % | 9.0 / 11.2 / 12.6 | 19.4 / 69.8 / 83.5 | 2.2 | – |
| loop:stall | 897 | 16.3 / 30.4 / 36.2 | 3.0 % | 14.7 / 28.7 / 35.0 | 14.7 / 28.7 / 35.0 | 5.6 | – |
| carry:stall | 900 | 16.7 / 18.7 / 19.4 | 0.0 % | 9.0 / 10.9 / 12.5 | 23.9 / 26.0 / 27.9 | 2.2 | – |

## The hog as a process, state drawn as published, a crowded machine (2 runs)

| cell | frames | interval ms p50 / p99 / worst | late | motion age | params age | CPU p50 | read ms p50 / p99 / worst |
|---|---|---|---|---|---|---|---|
| loop:hogprocs | 598 | 16.5 / 21.9 / 23.3 | 0.0 % | 15.3 / 20.8 / 23.2 | 15.3 / 20.8 / 23.2 | 5.8 | – |
| carry:hogprocs | 599 | 16.7 / 20.9 / 24.2 | 0.0 % | 9.3 / 13.5 / 17.8 | 23.1 / 28.7 / 34.7 | 2.3 | – |
| hold:worker | 599 | 16.7 / 19.0 / 21.2 | 0.0 % | 25.3 / 28.7 / 30.3 | 25.3 / 28.7 / 30.3 | 2.3 | – |
| hold:hog | 600 | 16.6 / 20.7 / 22.9 | 0.0 % | 31.1 / 37.6 / 52.3 | 31.1 / 37.6 / 52.3 | 2.2 | – |
| loop:crowd | 281 | 32.8 / 78.1 / 83.9 | 80.8 % | 33.0 / 79.7 / 106.8 | 33.0 / 79.7 / 106.8 | 6.2 | – |
| carry:crowd | 409 | 23.8 / 48.8 / 53.7 | 36.4 % | 22.9 / 48.8 / 53.7 | 32.0 / 58.4 / 72.4 | 2.0 | – |
| rt:crowd | 447 | 20.9 / 36.8 / 41.3 | 24.6 % | 20.3 / 36.7 / 41.3 | 30.4 / 53.2 / 77.3 | 2.0 | – |

rt:crowd: schedule SCHED_FIFO 20

## The loop on free-threaded Python 3.14.6, `PYTHON_GIL=0` (1 run)

| cell | frames | interval ms p50 / p99 / worst | late | motion age | params age | CPU p50 | read ms p50 / p99 / worst |
|---|---|---|---|---|---|---|---|
| loop:idle | 299 | 16.7 / 19.9 / 20.4 | 0.0 % | 13.3 / 16.7 / 17.4 | 13.3 / 16.7 / 17.4 | 5.3 | – |
| loop:worker | 299 | 16.7 / 21.1 / 22.5 | 0.0 % | 13.8 / 18.8 / 19.3 | 13.8 / 18.8 / 19.3 | 5.4 | – |
| loop:hog | 299 | 16.7 / 20.8 / 22.6 | 0.0 % | 13.6 / 18.4 / 19.2 | 13.6 / 18.4 / 19.2 | 5.3 | – |
| loop:hold | 299 | 16.6 / 20.6 / 22.2 | 0.0 % | 14.9 / 19.5 / 19.9 | 14.9 / 19.5 / 19.9 | 5.8 | – |
| loop:stall | 299 | 16.4 / 28.9 / 32.6 | 3.0 % | 14.7 / 27.5 / 29.4 | 14.7 / 27.5 / 29.4 | 5.8 | – |

## A client's read, against the Rust net thread (2 runs)

| cell | frames | interval ms p50 / p99 / worst | late | motion age | params age | CPU p50 | read ms p50 / p99 / worst |
|---|---|---|---|---|---|---|---|
| carry:idle | 599 | 16.7 / 19.2 / 21.1 | 0.0 % | 8.0 / 10.5 / 12.4 | 19.6 / 22.6 / 25.6 | 1.9 | 0.5 / 3.2 / 4.0 |
| carry:worker | 599 | 16.7 / 20.2 / 21.9 | 0.0 % | 8.3 / 11.3 / 13.1 | 22.2 / 29.5 / 31.8 | 1.9 | 0.6 / 1.2 / 3.9 |
| carry:hog | 599 | 16.6 / 20.9 / 37.0 | 0.3 % | 8.4 / 14.4 / 28.1 | 20.1 / 43.7 / 52.8 | 1.9 | 0.5 / 4.9 / 11.7 |

## The real engine, a client reading beside it (2 runs, a 320 × 180 window, `distort/distort-wave-ripple`; before #880: `engine` left the shapes' warm-up thread out, `engine-warm` kept it)

| cell | frames | interval ms p50 / p99 / worst | late | motion age | params age | CPU p50 | read ms p50 / p99 / worst |
|---|---|---|---|---|---|---|---|
| engine:idle | 491 | 24.2 / 31.1 / 32.7 | 38.9 % | – | – | 12.6 | 24.2 / 30.0 / 33.2 |
| engine:worker | 382 | 31.8 / 43.0 / 50.1 | 88.7 % | – | – | 12.9 | 32.2 / 47.1 / 49.0 |
| engine-warm:idle | 306 | 31.5 / 187.2 / 609.7 | 100.0 % | – | – | 15.1 | 31.5 / 320.0 / 616.5 |
| engine:hog | 9 | 1508.5 / 1691.4 / 1691.4 | 100.0 % | – | – | 47.9 | 1644.7 / 1894.3 / 1894.3 |

## Who held the GIL in the engine

`py-spy record --gil --threads`, 8 s at 200 Hz, 14 s after launch, the same patch, no camera, media, hands or desk; 1,091 samples.

- 64.4 %: main thread
- 34.5 %: `geometry-warm`
- 1.1 %: every other thread
