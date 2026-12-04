"""Media-channel test doubles: a fake source, the opener that makes them, and
a resolver of the ids "on this Mac"."""

import threading
import time
from pathlib import Path

import numpy as np

from hyperspace.media.frame import MediaFrame
from hyperspace.media.source import READY

# the channels a unit test of the channel machinery holds
EIGHT = "abcdefgh"


def _frame(n: int = 0) -> MediaFrame:
    return MediaFrame(np.zeros((2, 2, 4), np.uint8), float(n), n)


class FakeSource:
    def __init__(self, sid, opener, *, timed=False, duration=0.0, kind="still",
                 thread=False, close_s=0.0):
        self.sid, self.opener = sid, opener
        self.close_s = close_s            # how long close() takes (a stuck read); inf: hangs
        self.kind, self.timed, self.duration = kind, timed, duration
        self.status = READY
        self.frame = _frame()
        self.wants: list[float] = []
        self.thread = thread
        self._t = None
        self._stop = threading.Event()

    def open(self):
        self.opener.opens += 1
        if self.thread:
            self._t = threading.Thread(target=self._stop.wait, name=f"media-fake-{self.sid}",
                                       daemon=True)
            self._t.start()

    def close(self):
        if self.close_s == float("inf"):
            threading.Event().wait()
        elif self.close_s:
            time.sleep(self.close_s)
        self.opener.closes += 1
        self._stop.set()
        if self._t is not None:
            self._t.join()
            self._t = None

    def latest(self):
        return self.frame

    def want(self, t):
        self.wants.append(t)


class FakeOpener:
    """`adapters.open_source` over a resolver: an id the resolver lacks is a
    `MissingSource`, as the real one does."""

    def __init__(self, **kw):
        self.kw = kw
        self.opens = self.closes = 0
        self.made: list[FakeSource] = []

    def __call__(self, sid, resolver):
        from hyperspace.media.adapters import MissingSource
        if resolver.path(sid) is None and resolver.live(sid) is None:
            return MissingSource(sid)
        s = FakeSource(sid, self, **self.kw)
        self.made.append(s)
        return s


class Here:
    """A resolver: `files` are the ids on this Mac."""

    def __init__(self, *files, live=None):
        self.files = set(files)
        self.feeds = live or {}

    def path(self, sid):
        return Path("/x") / sid if sid in self.files else None

    def live(self, sid):
        return self.feeds.get(sid)
