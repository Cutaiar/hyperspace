#!/usr/bin/env python3
"""What the analyzers cost on this machine: milliseconds a frame for A
analyzers of N bands each, every one on its own channel of noise.

  uv run python tools/analyzer_cost.py                 # 1×6, 18×6, 16×16, 32×8
  uv run python tools/analyzer_cost.py 18x6 18x8       # chosen splits
  uv run python tools/analyzer_cost.py --frames 600

Two ways of running them, each line timing both:

  engine  the frame loop's way: A analyzer nodes on one source of A
          channels, `AudioEngine.step` — one FFT per channel, every band
          of every analyzer in one pooled step
  alone   each analyzer fed and stepped by itself (`Analyser.feed`,
          `Analyzer.step`) — its own FFT, its bands a pool of their own

The median ms a frame over the frames, after a second's warm-up. Run it on
the show Mac, on power, with the app closed: a laptop on battery or a busy
machine reads high.
"""

from __future__ import annotations

import argparse
import statistics
import time

import numpy as np

from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.audio import AudioEngine, Bus

DEFAULT = ("1x6", "18x6", "16x16", "32x8")
RATE = 48_000.0
DT = 1 / 60
WARM = 60
OWNER = "cost"           # the one owner every analyzer here is held by (a deck's lane layer in the app)


def _shape(a: Analyzer, bands: int) -> Analyzer:
    while a.n < bands:
        a.add_band()
    while a.n > bands:
        a.remove_band(a.n - 1)
    return a


def alone(count: int, bands: int, frames: int) -> float:
    """Median ms a frame, each analyzer fed and stepped by itself."""
    rng = np.random.default_rng(0)
    chains = [_shape(Analyzer(Analyser(RATE)), bands) for _ in range(count)]
    block = int(RATE * DT)
    total = []
    for k in range(frames + WARM):
        noise = rng.standard_normal((count, block)) * 0.1
        t0 = time.perf_counter()
        for c, x in zip(chains, noise, strict=True):
            c.an.feed(x)
            c.step(DT)
        if k >= WARM:
            total.append(time.perf_counter() - t0)
    return statistics.median(total) * 1e3


def engine(count: int, bands: int, frames: int) -> float:
    """Median ms a frame of `AudioEngine.step`, A analyzers on one bus."""
    rng = np.random.default_rng(0)
    eng = AudioEngine(RATE)
    bus = Bus(count, RATE)
    eng.attach_bus("src", bus)
    for k in range(count):
        _shape(eng.add_analyzer(f"a{k}", "src", [k + 1], owner=OWNER).chain, bands)
    block = int(RATE * DT)
    total = []
    for k in range(frames + WARM):
        bus.push(rng.standard_normal((block, count)) * 0.1)
        t0 = time.perf_counter()
        eng.step(DT)
        if k >= WARM:
            total.append(time.perf_counter() - t0)
    return statistics.median(total) * 1e3


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("splits", nargs="*", default=list(DEFAULT), help="AxN: analyzers × bands")
    ap.add_argument("--frames", type=int, default=300)
    args = ap.parse_args()
    print(f"{'split':>8} {'bands':>6} {'engine ms':>10} {'alone ms':>9}")
    for split in args.splits:
        a, n = (int(x) for x in split.lower().split("x"))
        print(f"{split:>8} {a * n:>6} {engine(a, n, args.frames):>10.2f} "
              f"{alone(a, n, args.frames):>9.2f}")


if __name__ == "__main__":
    main()
