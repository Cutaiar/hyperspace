"""Helpers of the room-lane tests: tape-driven hand poses played through
`HandsIO`."""

from __future__ import annotations

import math
from types import SimpleNamespace as NS

import numpy as np

from hyperspace.hands import HandSettings, HandsIO
from hyperspace.hands import core as hc
from hyperspace.hands import tape as T
from support.hands import Clock, FakeOut, hand

FPS = 90.0


def _ry(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]])


def _rx(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]])


def _rz(a):
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def pose(roll=0.0, pitch=0.0, yaw=0.0, sensor=None):
    """(normal, direction) of a palm at these room angles, degrees; `sensor`
    is Leap → room (a mode's basis, a tilted mount), default the identity."""
    r = _ry(math.radians(yaw)) @ _rx(math.radians(pitch)) @ _rz(math.radians(roll))
    if sensor is not None:
        r = np.asarray(sensor).T @ r
    return tuple(-r[:, 1]), tuple(-r[:, 2])


def write_tape(path, poses, side="right", mode="desktop", at=(40.0, 200.0, 0.0)):
    """Poses as a tape on disk, one a frame at FPS; None is a frame with no
    hand. Each frame holds the features and skeleton a live hand gives."""
    frames = []
    for k, p in enumerate(poses):
        hands = {}
        if p is not None:
            h = hand(side, pos=at, normal=p[0], direction=p[1])
            hands[side] = {"features": hc.features(h), "confidence": 1.0,
                           "skeleton": hc.skeleton(h)}
        frames.append({"t": k / FPS, "hands": hands})
    T.save({"schema": T.TAPE_SCHEMA, "mode": mode, "frames": frames}, path)
    return path


class Camera:
    """A tape standing in for the camera: what `HandsIO` sees of a live
    source, so what a tape may not do (level the room) can be tested."""

    def __init__(self, tape):
        self._tape, self.frames, self.on = tape, tape.frames, True

    def snapshot(self):
        return self._tape.snapshot()


def play(path, *, smooth=1e6, response=0.0, cal=None, router=None, each=None, live=False,
         dt=1.0 / FPS, **cfg):
    """A tape through `HandsIO`, a poll every `dt`, as long as the tape lasts;
    the list of `lanes()`. The default filter passes through: a test that
    wants it turns it on. `live` plays it as the camera, not as a tape."""
    clock = Clock()
    src = T.TapeSource(path, clock, loop=False)
    if live:
        src = Camera(src)
    settings = HandSettings.from_config(cfg)
    settings.smooth, settings.response = smooth, response
    io = HandsIO(settings, cfg, source=src, out=FakeOut(), clock=clock, cal_path=cal)
    clock.t = 0.5 / FPS
    out = []
    for k in range(round(len(src.frames) / FPS / dt)):
        io.poll(dt, None, router)
        out.append(list(io.lanes()))
        if each is not None:
            each(io, k)
        clock.t += dt
    return NS(io=io, lanes=out, clock=clock)


def lane(run, name):
    return [row[run.io.layout.index[name]] for row in run.lanes]
