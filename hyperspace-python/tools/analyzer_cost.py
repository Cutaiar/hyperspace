#!/usr/bin/env python3
"""What the analyzers cost on this machine: milliseconds a frame for A
analyzers of N bands each, every one fed its own channel of noise and
stepped as the frame loop steps it (`Analyser.feed`, `Analyzer.step`).

  uv run python tools/analyzer_cost.py                 # 1×6, 18×6, 16×16, 32×8
  uv run python tools/analyzer_cost.py 18x6 18x8       # chosen splits
  uv run python tools/analyzer_cost.py --frames 600

Each line: the split, the band total, the median ms a frame over the
frames (after a second's warm-up) and the front end's share (the FFT,
magnitude, smoothing and dB). Run it on the show Mac, on power, with the
app closed: a laptop on battery or a busy machine reads high.
"""

from __future__ import annotations

import argparse
import statistics
import time

import numpy as np

from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer

DEFAULT = ("1x6", "18x6", "16x16", "32x8")
RATE = 48_000.0
DT = 1 / 60


def _analyzer(bands: int) -> Analyzer:
    a = Analyzer(Analyser(RATE))
    while a.n < bands:
        a.add_band()
    while a.n > bands:
        a.remove_band(a.n - 1)
    return a


def measure(count: int, bands: int, frames: int) -> tuple[float, float]:
    """(median ms a frame, median ms of it in the front end)."""
    rng = np.random.default_rng(0)
    chains = [_analyzer(bands) for _ in range(count)]
    block = int(RATE * DT)
    total, front = [], []
    for k in range(frames + 60):
        t0 = time.perf_counter()
        f = 0.0
        for c in chains:
            c.an.feed(rng.standard_normal(block) * 0.1)
            s = time.perf_counter()
            c.an.float_frequency_data()
            f += time.perf_counter() - s
            c.step(DT)
        if k >= 60:
            total.append(time.perf_counter() - t0)
            front.append(f)
    return statistics.median(total) * 1e3, statistics.median(front) * 1e3


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("splits", nargs="*", default=list(DEFAULT), help="AxN: analyzers × bands")
    ap.add_argument("--frames", type=int, default=300)
    args = ap.parse_args()
    print(f"{'split':>8} {'bands':>6} {'ms/frame':>9} {'front end':>10}")
    for split in args.splits:
        a, n = (int(x) for x in split.lower().split("x"))
        ms, fe = measure(a, n, args.frames)
        # the front end is timed a second time for its share: subtract one copy
        print(f"{split:>8} {a * n:>6} {ms - fe:>9.2f} {fe:>10.2f}")


if __name__ == "__main__":
    main()
