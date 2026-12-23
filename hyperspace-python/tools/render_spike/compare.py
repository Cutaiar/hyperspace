"""The Rust frame against the app's own `Renderer`, the same state in the same window:

    .venv/bin/python -m tools.render_spike.compare --form 15

Prints the largest difference of any channel and the share of pixels that differ."""

from __future__ import annotations

import argparse

import numpy as np

from .native import Native, State, state
from .scene import Scene, window

STEPS = 5          # frames stepped first, so the spin and the effect's clock have moved


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    p.add_argument("--form", type=int, default=15)
    p.add_argument("--size", type=int, nargs=2, default=(960, 540))
    a = p.parse_args()
    size = tuple(a.size)
    win, sc = window(size, "compare"), Scene(a.form)
    r = sc.renderer()
    for k in range(STEPS):
        sc.step(1 / 60)
        r.draw(sc.view, *size, t_now=k / 60)
    ours = np.frombuffer(r.ctx.screen.read(components=3, alignment=1), "u1").reshape(size[1], size[0], 3)
    rust = Native(sc, win, size).picture(state(sc, size, (STEPS - 1) / 60, State(), 0.0))
    d = np.abs(ours.astype(int) - rust.astype(int)).max(axis=2)
    print(f"shape {a.form}: lit {100 * (ours.max(axis=2) > 0).mean():.1f} %, largest difference "
          f"{d.max()}/255, {100 * (d > 0).mean():.3f} % of pixels differ")


if __name__ == "__main__":
    main()
