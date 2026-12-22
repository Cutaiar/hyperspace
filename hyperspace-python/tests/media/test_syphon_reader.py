"""A Syphon reader (`media.syphon.SyphonSource`) with a stand-in for
syphon-python: read on the server's new-frame signal, or at every poll, and
the signals counted."""

from __future__ import annotations

import sys
from types import SimpleNamespace
from typing import ClassVar

import pytest

from hyperspace.media.syphon import SyphonSource


class _Image:
    def __init__(self, name):
        self.name = name

    def textureName(self):
        return self.name

    def textureSize(self):
        return SimpleNamespace(width=1920, height=1080)


class _Client:
    """A Syphon client: its server's surface holds `held`; `frame` publishes
    one more, signalled at once or later (`signal`)."""

    made: ClassVar[list[_Client]] = []

    def __init__(self, desc, new_frame_handler):
        self.handler, self.held, self.reads = new_frame_handler, 0, 0
        _Client.made.append(self)

    @property
    def new_frame_image(self):
        self.reads += 1
        return _Image(100 + self.held)

    def frame(self, signal=True):
        self.held += 1
        if signal:
            self.handler(self)

    def stop(self):
        pass


@pytest.fixture
def syphon(monkeypatch):
    _Client.made = []
    monkeypatch.setitem(sys.modules, "syphon", SimpleNamespace(SyphonOpenGLClient=_Client))
    return _Client


class _Clock:
    def __init__(self):
        self.t = 1.0

    def __call__(self):
        return self.t


def _source(every: bool, clock=None) -> SyphonSource:
    src = SyphonSource("syphon:app/onair", lambda: SimpleNamespace(uuid="u1"),
                       clock=clock or (lambda: 1.0), every_frame=every)
    src._opened()
    return src


def test_read_on_the_signal_a_frame_whose_signal_comes_late_is_missed(syphon):
    src = _source(every=False)
    assert src.gl_poll().texture == 100          # what the server held as the client was made
    cl = syphon.made[0]
    cl.frame(signal=False)                       # frame 1 in the surface, its signal on its way
    assert src.gl_poll().texture == 100          # nothing read: frame 1 is not seen
    cl.handler(cl)                               # frame 1's signal arrives…
    cl.frame()                                   # …and frame 2 replaces it before the next poll
    assert src.gl_poll().texture == 102
    assert src.signalled == 2 and cl.reads == 2


def test_read_at_every_poll_takes_what_the_surface_holds_then(syphon):
    src = _source(every=True)
    assert src.gl_poll().texture == 100
    cl = syphon.made[0]
    cl.frame(signal=False)
    f = src.gl_poll()
    assert f.texture == 101 and f.tex_size == (1920, 1080)
    n = f.frame
    assert src.gl_poll().frame == n + 1          # a new frame every poll: copied again
    assert src.signalled == 0 and cl.reads == 3


def test_read_at_every_poll_a_server_that_stopped_sending_is_held_only_hold_s(syphon):
    from hyperspace.media.live import HOLD_S

    clock = _Clock()
    src = _source(every=True, clock=clock)
    assert src.gl_poll() is not None
    cl = syphon.made[0]
    clock.t += HOLD_S / 2
    cl.frame()
    assert src.gl_poll().t == clock.t            # as old as the last signal
    clock.t += HOLD_S * 0.9
    assert src.gl_poll() is not None
    clock.t += HOLD_S * 0.2                      # no signal for longer than the hold: lost
    assert src.gl_poll() is None
