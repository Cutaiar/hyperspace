"""Fakes for the media mixer: a soundtrack that records its reads, a video
source carrying it, and an output stream factory whose streams keep their
callback for the test to pull blocks through."""

import threading
import time

import numpy as np

from hyperspace.media import mixer as M
from hyperspace.media.channels import MediaState
from support.media_channels import FakeOpener, FakeSource, Here

DT = 1 / 60


class FakeTrack:
    """A soundtrack: every sample `value` on both sides; records reads."""

    def __init__(self, value=0.25, *, raises=False):
        self.value, self.raises = value, raises
        self.enabled = False
        self.enables = self.disables = 0
        self.reads: list[tuple[int, int]] = []
        self.outs: list = []

    def enable(self):
        self.enabled = True
        self.enables += 1

    def disable(self):
        self.enabled = False
        self.disables += 1

    ends_at = 10 ** 12

    def holds(self, at, n):
        return True

    def read(self, at, n, out=None):
        self.reads.append((at, n))
        self.outs.append(out)
        if self.raises:
            raise RuntimeError("bad read")
        if out is None:
            return np.full((n, 2), self.value, np.float32)
        out = out[:n]
        out.fill(self.value)
        return out


class Video(FakeSource):
    def __init__(self, sid, opener, **kw):
        super().__init__(sid, opener, timed=True, duration=10.0, kind="video")
        self.audio = FakeTrack(**kw)


class VideoOpener(FakeOpener):
    """Opens `Video`s; `values[sid]` sets that video's sample value."""

    def __init__(self, values=None, raises=()):
        super().__init__()
        self.values, self.raises = values or {}, set(raises)

    def __call__(self, sid, resolver):
        if sid.endswith(".png"):
            return super().__call__(sid, resolver)      # a still: no `audio`
        if sid.startswith("ndi:"):                      # a live feed: no `audio`
            return FakeSource(sid, self, kind="ndi")
        s = Video(sid, self, value=self.values.get(sid, 0.25), raises=sid in self.raises)
        self.made.append(s)
        return s


class FakeStream:
    def __init__(self, **kw):
        self.kw = kw
        self.callback = kw["callback"]
        self.started = self.aborted = self.closed = False
        self.active = True
        self.abort_s = 0.0          # how long abort takes (a device that will not stop)

    def start(self):
        self.started = True

    def abort(self):
        if self.abort_s:
            time.sleep(self.abort_s)
        self.aborted = True

    def close(self):
        self.closed = True

    def pull(self, frames=M.BLOCK, status=None):
        out = np.ones((frames, 2), np.float32) * 9     # garbage the callback must overwrite
        self.callback(out, frames, None, status)
        return out


class Factory:
    def __init__(self, gate: threading.Event | None = None, fail=False):
        self.made: list[FakeStream] = []
        self.gate, self.fail = gate, fail
        self.calls = 0

    def __call__(self, **kw):
        self.calls += 1
        if self.gate is not None:
            self.gate.wait()
        if self.fail:
            raise OSError("no output device")
        s = FakeStream(**kw)
        self.made.append(s)
        return s


def rig(*sids, values=None, raises=(), gate=None, fail=False):
    op = VideoOpener(values, raises)
    m = MediaState(Here(*sids), opener=op)
    f = Factory(gate, fail)
    m.mixer = M.Mixer(make=f)
    for k, sid in enumerate(sids):
        m.assign("abcdefgh"[k], 0, sid)
    return m, op, f


def settle(m, timeout=2.0) -> None:
    """Wait for an open under way (the opener clears itself when done)."""
    t = m.mixer._opener
    if t is not None:
        t.join(timeout)


def opened(m, f, timeout=2.0) -> FakeStream:
    settle(m, timeout)
    assert len(f.made) == 1 and m.mixer.state == "open"
    return f.made[0]


def track(m, c):
    return m.channels[c].source.audio


def warm(s: FakeStream) -> FakeStream:
    """One block pulled: a new voice's fade-in, so the next is at its level."""
    s.pull()
    return s
