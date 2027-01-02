"""Helpers of the tracking-source tests: a fake ``leap`` module, a fake
clock and the source built over it."""

from __future__ import annotations

from types import SimpleNamespace as NS

from hyperspace.hands import leapwire


class FakeLeap:
    """What hands/core.py touches of the ``leap`` bindings."""

    def __init__(self):
        self.connections: list[FakeLeap.Connection] = []
        self.refuse: Exception | None = None
        leap = self

        class Listener:
            pass

        class Connection:
            def __init__(self):
                self.listeners = []
                self.mode = None
                self.connected = self.disconnected = False
                self.raise_on_disconnect = False
                leap.connections.append(self)

            def add_listener(self, listener):
                self.listeners.append(listener)

            def connect(self, auto_poll=True):
                if leap.refuse is not None:
                    raise leap.refuse
                self.connected = True
                self.fire("on_connection_event", NS())

            def set_tracking_mode(self, mode):
                self.mode = mode

            def disconnect(self):
                if self.raise_on_disconnect:
                    raise RuntimeError("already gone")
                self.disconnected = True

            def fire(self, event, *args):
                for listener in self.listeners:
                    getattr(listener, event)(*args)

        self.Listener, self.Connection = Listener, Connection
        self.TrackingMode = NS(Desktop="Desktop", ScreenTop="ScreenTop", HMD="HMD")


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def source(leap, mode="desktop", clock=None):
    src = leapwire.LeapSource(mode, clock or Clock())
    src.connecting.join(5.0)
    return src, leap.connections[-1]
