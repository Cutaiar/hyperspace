"""The agreed look: a folder of base frames restyled by a folder of control frames, in two passes.

    python two_pass.py --base BASE --control CONTROL --out OUT --weights WEIGHTS

The medium pass draws the control's bold shapes into the base's medium features; the fine pass
draws its whole picture, read small, into the small ones, over the first pass's result. Nothing of
the control's layout shows, and the base's largest features never change. WEIGHTS holds
`ghiasi.npz` (`live_style.py` says how to make it). Frames pair by name order; the shorter folder repeats.

The knobs, each safe to move at any frame, are the fields of `Knobs`. `--bench N` times N repeats
of the first pair and writes no pictures.
"""

from __future__ import annotations

import argparse
import statistics
import time
from dataclasses import dataclass, fields
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from live_style import Live, Small, by_octave, fit, frames, soft, unsteady, wait
from PIL import Image

QUALITY = {"low": (216, 288), "normal": (288, 432), "high": (432, 720)}   # each pass's short side, px
READ = (256, 96)          # the size each pass reads the control at, px, at mark size 1
WIDE = 0.45               # of Medium, for the next features up
FINE_MID = 0.25           # of Fine, for medium features
KEEP, SHARP, BACK = 0.7, 0.5, 0.5    # the base's own detail, held or put back
LUMA = (0.2126, 0.7152, 0.0722)


@dataclass
class Knobs:
    mark_size: float = 1.0    # 0.75 thin dense lines, 2.2 bold shapes
    medium: float = 1.0       # 0 to 1.5: how much medium features change
    fine: float = 1.0         # 0 to 1.5: how much small features change
    colour: float = 1.0       # 0 the base's colour, 1 the control's
    light: float = 1.0        # 0 the base's light and shade, 1 the control's
    reach: float = 0.5        # 0 only where the base has strong detail, 1 everywhere
    steady: float = 0.5       # 0 to 0.9: how much of the last result is kept
    freeze: bool = False      # keeps the style last read


class TwoPass:
    def __init__(self, weights: Path, device: str, half: bool, quality: str, tall: bool):
        self.net: Small | None = None
        self.passes = []
        for short in QUALITY[quality]:
            size = (round(short * 16 / 9 / 8) * 8, short)
            self.passes.append(Live(weights, device, size[::-1] if tall else size, 1.0, 0.0, half))
        self.net = Small(weights / "ghiasi.npz").to(**self.passes[0].to)
        self.styles: list[torch.Tensor | None] = [None, None]
        self.gate: torch.Tensor | None = None

    def style(self, i: int, control: np.ndarray, k: Knobs) -> torch.Tensor:
        """The control's style, read from its middle square turned four ways, so its marks have no
        direction of their own."""
        was = self.styles[i]
        if k.freeze and was is not None:
            return was
        h, w = control.shape[:2]
        n = min(h, w)
        square = control[(h - n) // 2:(h + n) // 2, (w - n) // 2:(w + n) // 2]
        px = min(max(round(READ[i] * k.mark_size), 80), 384)
        x = self.passes[i].tensor(square, (px, px))
        new = sum(self.net.vector(torch.rot90(x, r, (2, 3))) for r in range(4)) / 4
        self.styles[i] = new if was is None else (was + new) / 2
        return self.styles[i]

    def detail(self, base: torch.Tensor, reach: float) -> torch.Tensor:
        """1 where the base has small or medium features, 0 where it is flat."""
        if reach >= 1:
            return torch.ones_like(base[:, :1])
        unit = min(base.shape[-2:]) / 720
        grey = self.luma(base)
        band = soft(grey, 1.5 * unit) - soft(grey, 14 * unit)
        at = 0.08 * (1 - reach) ** 2
        return ((soft(band**2, 8 * unit).sqrt() - 0.35 * at) / (0.65 * at)).clamp(0, 1)

    @staticmethod
    def luma(x: torch.Tensor) -> torch.Tensor:
        return (x * x.new_tensor(LUMA).view(1, 3, 1, 1)).sum(1, True)

    @torch.no_grad()
    def frame(self, base: np.ndarray, control: np.ndarray, k: Knobs) -> np.ndarray:
        """Base and control as (H, W, 3) uint8; the result at the base's size."""
        own = self.passes[0].tensor(base, (base.shape[1], base.shape[0]))
        gains = ((k.medium, k.medium, WIDE * k.medium, 0.0, 0.0), (k.fine, FINE_MID * k.fine, 0.0, 0.0, 0.0))
        out = own
        for i, p in enumerate(self.passes):
            style = self.style(i, control, k)
            if gains[i][0] <= 0:
                p.last = None
                continue
            p.settle = min(k.steady, 0.9)
            if p.settle <= 0:
                p.last = None
            seen = F.interpolate(out, p.size[::-1], mode="area")
            drawn = p.settled(self.net(seen, style), base)
            up = [F.interpolate(x, own.shape[-2:], mode="bilinear") for x in (drawn, seen)]
            out = by_octave(up[0] + SHARP * (out - up[1]), out, gains[i], KEEP)
        fine = 1.5 * min(own.shape[-2:]) / 720
        out = out + BACK * ((own - soft(own, fine)) - (out - soft(out, fine)))
        light, was = self.luma(out), self.luma(own)
        out = was + k.light * (light - was) + (own - was) + k.colour * ((out - light) - (own - was))
        gate = self.detail(own, k.reach)
        self.gate = gate if self.gate is None else 0.7 * self.gate + 0.3 * gate
        out = (own + (out - own) * self.gate).clamp(0, 1)
        return (out[0].permute(1, 2, 0) * 255).round().to(torch.uint8).cpu().numpy()


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("base", "control", "out", "weights"):
        p.add_argument(f"--{name}", required=True)
    for f in fields(Knobs):
        if f.name != "freeze":
            p.add_argument("--" + f.name.replace("_", "-"), type=float, default=f.default)
    p.add_argument("--freeze", type=int, default=0, help="the frame the style is frozen from; 0, never")
    p.add_argument("--quality", default="normal", choices=QUALITY)
    p.add_argument("--limit", type=int, default=0, help="most frames read; 0, all")
    p.add_argument("--device", default="cpu", choices=("cpu", "mps", "cuda"))
    p.add_argument("--half", action="store_true", help="16-bit floats")
    p.add_argument("--bench", type=int, default=0)
    a = p.parse_args()
    torch.set_flush_denormal(True)                     # tiny numbers slow a CPU many times over
    base, control = frames(a.base, a.limit), frames(a.control, a.limit)
    h, w = base[0].shape[:2]
    knobs = Knobs(**{f.name: getattr(a, f.name) for f in fields(Knobs) if f.name != "freeze"})
    look = TwoPass(Path(a.weights), a.device, a.half, a.quality, h > w)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    n = max(len(base), len(control))
    ms, outs = [], []
    for i in range(a.bench or n):
        at = 0 if a.bench else i
        knobs.freeze = 0 < a.freeze <= i
        b, c = base[at % len(base)], fit(control[at % len(control)], (w, h))
        wait(a.device)
        t = time.perf_counter()
        got = look.frame(b, c, knobs)
        wait(a.device)
        ms.append((time.perf_counter() - t) * 1000)
        if not a.bench:
            Image.fromarray(got).save(out / f"{i:05d}.png")
            outs.append(got)
    late = sorted(ms[min(5, len(ms) - 1):])            # the first runs compile
    print(f"median {statistics.median(late):.1f} ms, worst {late[-1]:.1f} ms")
    if len(outs) > 1:
        bases = [base[i % len(base)] for i in range(n)]
        print("shimmer", unsteady(outs, bases, bases, -1, 1)["on_shape"],
              "the base's own", unsteady(bases, bases, bases, -1, 1)["on_shape"])


if __name__ == "__main__":
    main()
