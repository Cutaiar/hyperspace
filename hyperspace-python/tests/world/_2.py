"""Helpers for the grip tests: a world with the grip on, driven frame by frame."""

from __future__ import annotations

import numpy as np

from hyperspace import grip as R
from hyperspace import world as W

RNG = np.random.default_rng(60)


def quat() -> np.ndarray:
    return W.qnorm(RNG.normal(size=4))


def palm(q, at) -> tuple:
    return np.asarray(at, dtype=float), W.rot3(q)


def rigged(coupling: float = 1.0, *, zoom: float = 0.7, pan=(0.2, 0.1), drag: float = 0.0,
           **state) -> tuple[W.World, R.GripState, dict]:
    """A world with the grip on, the holding clutch a dict entry the test flips."""
    w = W.World.default()
    w.home("shape", W.shape_home(zoom, pan))
    st = R.GripState(on=True, coupling=coupling, drag=drag, **state)
    gates: dict[str, bool] = {}
    R.apply(w, st, lambda a: gates.get(a, False))
    return w, st, gates


def frame(w, st, gates, dt, palms):
    R.apply(w, st, lambda a: gates.get(a, False))
    w.frame(dt, palms)


def same_pose(a: W.Pose, b: W.Pose, tol=1e-9) -> bool:
    return (np.abs(a.position - b.position).max() <= tol
            and np.abs(W.short(a.ql, b.ql) - b.ql).max() <= tol)


def shaping(w, st, gates, spread: float, frames: int = 90):
    for _ in range(frames):
        frame(w, st, gates, 1 / 60, {"right": palm([0, 0, 0, 1], (0, 0, 0)),
                                     "left": palm([0, 0, 0, 1], (spread, 0, 0))})


class Router:
    """A router stub: one `hand` feed, the two grab lanes at 0 and 1."""

    def __init__(self, vec):
        self.feeds = {"hand": vec}

    def feed(self, scheme, values):
        self.feeds[scheme] = values

    def lane(self, address):
        return ("hand", {"hand:right.grab": 0, "hand:left.grab": 1}.get(address, -1))
