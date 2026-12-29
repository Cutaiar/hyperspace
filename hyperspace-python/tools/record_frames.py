"""Whether a recording kept every frame: ``python tools/record_frames.py FILE.mp4``.

The recorder writes a constant frame rate (`media.record`): a frame the engine
was late for is filled with a copy of the frame before, and a gap longer than
`media.record.MAX_FILL_S` is left a gap. So a frame the engine missed appears in
the file as either

- a **gap**: a step between two frames' timestamps of more than one frame; or
- a **repeat**: a frame whose picture is the frame before's (its luma differs
  from it by less than ``--still`` on 0–255, on average).

A look that stands still repeats every frame, so record one that moves (the
kinetic tunnel does) to read repeats as missed frames. It prints the frame
count, the rate and the length, then each gap and each run of repeats with
where it starts, and exits 0 when there is none, 1 when there is any."""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

import numpy as np

STILL = 0.5        # mean luma difference (0–255) under which a frame repeats the one before
SHOWN = 20         # gaps and runs listed at most; the rest counted


@dataclass
class Report:
    frames: int = 0
    fps: float = 0.0
    seconds: float = 0.0
    gaps: list[tuple[float, int]] = field(default_factory=list)     # (at s, frames missing)
    repeats: list[tuple[float, int]] = field(default_factory=list)  # (at s, frames repeated)

    @property
    def missed(self) -> int:
        return sum(n for _, n in self.gaps) + sum(n for _, n in self.repeats)

    def lines(self) -> list[str]:
        out = [f"{self.frames} frames at {self.fps:g} fps, {self.seconds:.2f} s"]
        for what, runs in (("gap", self.gaps), ("repeat", self.repeats)):
            for at, n in runs[:SHOWN]:
                out.append(f"  {what} at {at:8.3f} s: {n} frame{'s' if n != 1 else ''}")
            if len(runs) > SHOWN:
                out.append(f"  … and {len(runs) - SHOWN} more {what}s")
        total = sum(n for _, n in self.gaps), sum(n for _, n in self.repeats)
        out.append(f"missing {total[0]} frame{'s' if total[0] != 1 else ''} in "
                   f"{len(self.gaps)} gap{'s' if len(self.gaps) != 1 else ''}, repeated "
                   f"{total[1]} in {len(self.repeats)} run{'s' if len(self.repeats) != 1 else ''}")
        return out


def read(path: Path, still: float = STILL) -> Report:
    """`path`'s video stream, frame by frame (see the module)."""
    import av

    rep = Report()
    with av.open(str(path)) as f:
        vs = f.streams.video[0]
        # the nominal rate: a gap lowers the average
        rate = vs.base_rate or vs.guessed_rate or vs.average_rate or Fraction(60)
        rep.fps = float(rate)
        tb = vs.time_base or Fraction(1, round(rep.fps))
        step = 1.0 / rep.fps
        last_t: float | None = None
        last_y: np.ndarray | None = None
        run_at, run = 0.0, 0
        for frame in f.decode(vs):
            t = float(frame.pts * tb) if frame.pts is not None else rep.frames * step
            y = frame.to_ndarray(format="gray").astype(np.int16)
            if last_t is not None:
                missing = round((t - last_t) / step) - 1
                if missing > 0:
                    rep.gaps.append((last_t + step, missing))
            if last_y is not None and y.shape == last_y.shape and \
                    float(np.abs(y - last_y).mean()) < still:
                if run == 0:
                    run_at = t
                run += 1
            elif run:
                rep.repeats.append((run_at, run))
                run = 0
            last_t, last_y = t, y
            rep.frames += 1
        if run:
            rep.repeats.append((run_at, run))
        rep.seconds = 0.0 if last_t is None else last_t + step
    return rep


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Whether a recording kept every frame.")
    p.add_argument("file", type=Path)
    p.add_argument("--still", type=float, default=STILL,
                   help=f"mean luma difference (0-255) under which a frame repeats the one before "
                        f"(default {STILL})")
    args = p.parse_args(argv)
    rep = read(args.file, args.still)
    print("\n".join(rep.lines()))
    return 1 if rep.missed else 0


if __name__ == "__main__":
    sys.exit(main())
