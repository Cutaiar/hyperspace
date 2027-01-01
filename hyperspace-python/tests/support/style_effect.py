"""Stand-ins for the style worker and for the network its process runs."""

from __future__ import annotations

import os

import numpy as np


class Fake:
    """A synchronous style worker: its answer is one flat colour, `rgba`, at once.
    `free` says whether it takes a picture (`ready`)."""

    def __init__(self, rgba=(0, 255, 0, 255), free=True):
        self.rgba, self.free = rgba, free
        self.jobs: list[tuple[np.ndarray, np.ndarray, dict]] = []
        self._latest = None

    def ready(self):
        return self.free

    def submit(self, pixels, index, job):
        (w, h), s = job["size"], job["side"]
        a = np.frombuffer(pixels, np.uint8).reshape(h + s, w, 4)
        self.jobs.append((a[:h], a[h:, :s], job))
        self._latest = (np.full((h, w, 4), self.rgba, np.uint8), index)

    def latest(self):
        return self._latest

    def words(self):
        return "fake"


class Swap:
    """A network that answers with the picture's top half painted in the patch's
    mean colour; Mark size 2 is an error and Fine 0 ends its process."""

    def __init__(self):
        self.runs = 0

    def forget(self):
        self.runs += 1

    def frame(self, base, patch, p):
        if p["marks"] == 2:
            raise ValueError("no such marks")
        if p["fine"] == 0:
            os._exit(3)
        out = base.copy()
        out[:len(out) // 2] = patch.reshape(-1, 4).mean(0)
        out[0, 0] = self.runs
        return out


def swap(cfg, say):
    say("loading")
    return Swap(), "CPU"


def missing(cfg, say):
    raise ModuleNotFoundError("No module named 'torch'", name="torch")
