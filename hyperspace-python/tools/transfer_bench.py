#!/usr/bin/env python3
"""How long the Transfer effect's network takes on this machine, at each Quality: a frame
of footage prepared, and a picture drawn from one that is.

Its worker as the app runs it (a process, shared memory both ways), on pictures made
here. Downloads the network (3.7 GB) when the weights folder has none.

  uv run python tools/transfer_bench.py                     # the machine's own GPU
  uv run python tools/transfer_bench.py --precision fp32
  uv run python tools/transfer_bench.py --seconds 20        # beside a running show patch
"""

from __future__ import annotations

import argparse
import statistics
import sys
import time

import numpy as np

from hyperspace.pairhook import work_size
from hyperspace.transferhook import QUALITY, params_of
from hyperspace.transferwork import TransferWorker

FOOTAGE, CONTROL = work_size((1280, 720)), (854, 480)
KNOBS = {"amount": 0.5, "scale": 1.0, "detail": 0.5, "follow": 0.25, "material": 0.6, "smoothing": 0.5,
         "freedom": 0.45, "prompt": "green ferns on a hillside"}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--device", default="auto", choices=("auto", "cuda", "mps", "cpu"))
    p.add_argument("--precision", default="fp16", choices=("fp32", "fp16"))
    p.add_argument("--seconds", type=float, default=10.0, help="of each kind of picture")
    p.add_argument("--weights", default="", help="the weights folder, if not the app's")
    a = p.parse_args()
    (w, h), (cw, ch) = FOOTAGE, CONTROL
    noise = np.random.default_rng(0).integers(0, 255, ((h + ch) // 8 + 2, w // 8 + 42, 4), np.uint8)
    big = noise.repeat(8, 0).repeat(8, 1)[:h + ch]
    worker = TransferWorker({"device": a.device, "precision": a.precision, "weights_dir": a.weights})
    index = 0

    def draw(quality: int, footage: int) -> float:
        """One picture's milliseconds; another `footage` is a frame that is not prepared."""
        nonlocal index
        index += 1
        pixels = big[:, index * 3 % 300:][:, :w].copy()
        pixels[:h] = big[:h, footage % 300:][:, :w]         # the footage's rows, then the control's
        t = time.perf_counter()
        worker.submit(pixels.tobytes(), index, {"size": (w, h), "aux": (cw, ch), "side": ch, "since": 0,
                                                "clip": None, **params_of({**KNOBS, "quality": quality})})
        said = ""
        while (got := worker.latest()) is None or got[1] != index:
            if worker.error:
                raise SystemExit(worker.error)
            if worker.said != said:
                said = worker.said
                print(f"  {said}", file=sys.stderr)
            time.sleep(0.0005)
        return (time.perf_counter() - t) * 1e3

    frame = 0
    try:
        for i, name in enumerate(QUALITY):
            for what in ("drawn", "prepared and drawn"):
                ms: list[float] = []
                for _ in range(2):                  # the first pictures of a size compile
                    draw(i, frame)
                end = time.perf_counter() + a.seconds
                while time.perf_counter() < end or len(ms) < 2:
                    frame += what != "drawn"
                    ms.append(draw(i, frame))
                mid = statistics.median(ms)
                print(f"{name:7} {what:19} median {mid:7.1f} ms  worst {max(ms):7.1f} ms  "
                      f"{1000 / mid:5.2f} a second  ({worker.device}, {a.precision})", flush=True)
    finally:
        worker.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
