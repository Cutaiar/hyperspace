#!/usr/bin/env python3
"""How long the Style effect's network takes on this machine, at each Quality.

Its worker as the app runs it (a process, shared memory both ways), handed one
moving picture after another, each as soon as the last is done. Downloads the
network (600 MB) when the weights folder has none.

  uv run python tools/style_bench.py                     # the machine's own GPU
  uv run python tools/style_bench.py --precision fp16
  uv run python tools/style_bench.py --seconds 20        # beside a running show patch
"""

from __future__ import annotations

import argparse
import statistics
import sys
import time

import numpy as np

from hyperspace.stylehook import PATCH_SIDE, QUALITY, params_of
from hyperspace.stylework import StyleWorker

W, H = 1280, 720


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--device", default="auto", choices=("auto", "cuda", "mps", "cpu"))
    p.add_argument("--precision", default="fp32", choices=("fp32", "fp16"))
    p.add_argument("--seconds", type=float, default=8.0, help="of pictures at each Quality")
    a = p.parse_args()
    noise = np.random.default_rng(0).integers(0, 255, ((H + PATCH_SIDE) // 8 + 1, W // 8 + 40, 4), np.uint8)
    big = noise.repeat(8, 0).repeat(8, 1)[:H + PATCH_SIDE]
    worker, index = StyleWorker({"device": a.device, "precision": a.precision}), 0

    def draw(quality: int) -> float:
        nonlocal index
        index += 1
        pixels = big[:, index * 3 % 300:][:, :W].tobytes()
        t = time.perf_counter()
        worker.submit(pixels, index, {"size": (W, H), "side": PATCH_SIDE, **params_of({"quality": quality})})
        said = ""
        while (got := worker.latest()) is None or got[1] != index:
            if worker.error:
                raise SystemExit(worker.error)
            if worker.said != said:
                said = worker.said
                print(f"  {said}", file=sys.stderr)
            time.sleep(0.0005)
        return (time.perf_counter() - t) * 1e3

    try:
        for i, name in enumerate(QUALITY):
            for _ in range(5):                      # the first pictures of a size compile
                draw(i)
            end, ms = time.perf_counter() + a.seconds, []
            while time.perf_counter() < end or len(ms) < 3:
                ms.append(draw(i))
            ms.sort()
            print(f"{name:7} median {statistics.median(ms):6.1f} ms  p95 {ms[int(len(ms) * 0.95)]:6.1f} ms  "
                  f"{1000 / statistics.median(ms):5.1f} a second  ({worker.device}, {a.precision})", flush=True)
    finally:
        worker.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
