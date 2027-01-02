"""Stand-ins for the network the Transfer effect's process runs."""

from __future__ import annotations

import pickle
import time
from types import SimpleNamespace

import numpy as np


class Net:
    """Prepares a frame by keeping it, `each` bytes of it, and draws it as its first pixel's red,
    the control's mean, the push and how many frames it has prepared."""

    def __init__(self, each=1000):
        self.each, self.prepared = each, 0

    @staticmethod
    def recipe(job):
        return f"{job['freedom']} {job['quality']} {job['prompt']}"

    def prepare(self, full, job):
        self.prepared += 1
        if job["prompt"] == "slow":
            time.sleep(0.02)
        return Kept(full, self.each)

    def push(self, control, got, job):
        return np.full((1,), float(control[..., :3].mean()))

    def draw(self, got, push, job):
        out = np.zeros_like(got.full)
        out[...] = (got.full[0, 0, 0], min(int(push[0]), 255), min(self.prepared, 255))
        return out

    @staticmethod
    def save(got, path):
        path.write_bytes(pickle.dumps((got.full, got.each)))

    @staticmethod
    def load(path):
        return Kept(*pickle.loads(path.read_bytes()))


class Kept(SimpleNamespace):
    def __init__(self, full, each):
        super().__init__(full=full, each=each)

    def nbytes(self):
        return self.each


def net(cfg, say):
    say("loading")
    return Net(), "CPU"


def job(**over):
    return {"size": (8, 6), "aux": (4, 4), "side": 4, "since": 0, "run": 0, "clip": None, "prepare": False,
            "prompt": "", "freedom": 0.5, "quality": "normal", "amount": 0.5, "smoothing": 0.0, "scale": 1.0,
            "detail": 0.5, "material": 0.5, "follow": 0.0, **over}


def clip(path, seconds=2, rate=8, size=(32, 24)):
    """A clip whose picture at each frame is a grey of ten times its number."""
    import av

    with av.open(str(path), "w") as out:
        stream = out.add_stream("mpeg4", rate=rate)
        stream.width, stream.height, stream.pix_fmt = *size, "yuv420p"
        stream.bit_rate = 2_000_000
        for k in range(int(seconds * rate)):
            a = np.full((size[1], size[0], 3), 10 * k, np.uint8)
            for p in stream.encode(av.VideoFrame.from_ndarray(a, format="rgb24")):
                out.mux(p)
        for p in stream.encode(None):
            out.mux(p)
    return path
