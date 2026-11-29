"""A synthetic soundtrack for the mix tests: a sine read at the sample the
transport says."""

import numpy as np

from hyperspace.media.video import AUDIO_RATE

HZ = 1500.0


class Sine:
    """A soundtrack: `amp`·sin(2π·HZ·t) on the left, `amp_r`· the same on
    the right, t counted from the sample asked for (the transport's)."""

    def __init__(self, amp=0.5, amp_r=None):
        self.amp, self.amp_r = amp, amp if amp_r is None else amp_r
        self.reads: list[tuple[int, int]] = []

    def enable(self):
        pass

    def disable(self):
        pass

    ends_at = 10 ** 12

    def holds(self, at, n):
        return True

    def read(self, at, n, out=None):
        self.reads.append((at, n))
        s = np.sin(2 * np.pi * HZ * (at + np.arange(n)) / AUDIO_RATE)
        block = np.stack([s * self.amp, s * self.amp_r], axis=1).astype(np.float32)
        if out is None:
            return block
        out = out[:n]
        out[:] = block
        return out
