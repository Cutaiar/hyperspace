"""A synchronous dream worker for the dream-effect tests."""

from __future__ import annotations


class Fake:
    """A synchronous dream worker: its answer is `fn` of the submitted
    pixels, at once. `free` says whether it takes a job (`ready`)."""

    def __init__(self, fn=lambda px: 255 - px, free=True):
        self.fn = fn
        self.free = free
        self.jobs: list[tuple[tuple, int, dict]] = []
        self._latest = None

    def ready(self) -> bool:
        return self.free

    def submit(self, frame, frame_index, params=None):
        self.jobs.append((tuple(frame.shape), frame_index, dict(params or {})))
        out = frame.copy()
        out[..., :3] = self.fn(frame[..., :3])
        self._latest = (out, frame_index)

    def latest(self):
        return self._latest
