"""Helpers of the turn tests: tape-driven fist scripts through the real
route path and the table with its turn rows."""

from __future__ import annotations

import math

import pytest
from fake_hands import hand as fake_hand

from hyperspace.hands import core as hc
from hyperspace.hands import leapwire
from hyperspace.hands import tape as T
from hyperspace.routing import TURN_OP, Binding
from support.hands import make_app, v3
from support.hands_room import FPS, play, pose

YAW, PITCH = "hand:right.room.yaw", "hand:right.room.pitch"
GRAB = "hand:right.grab"
SETTLE_FRAMES = round(hc.GRAB_HOLD_S * FPS) + 2      # a fist held long enough to close


def fist(**kw):
    return (pose(**kw), True)


def closing(**kw):
    """A fist held until the debounce has closed the clutch, the palm still."""
    return [fist(**kw)] * SETTLE_FRAMES


def write(path, script, at=(40.0, 200.0, 0.0)):
    """(palm pose, fist?) a frame at FPS, as a tape on disk; None: no hand."""
    frames = []
    for k, step in enumerate(script):
        hands = {}
        if step is not None:
            (normal, direction), closed = step
            h = fake_hand("right", "fist" if closed else "open", at)
            h.palm.normal, h.palm.direction = v3(*normal), v3(*direction)
            hands["right"] = {"features": leapwire.features(h), "confidence": 1.0,
                              "skeleton": leapwire.skeleton(h)}
        frames.append({"t": k / FPS, "hands": hands})
    T.save({"schema": T.TAPE_SCHEMA, "mode": "desktop", "frames": frames}, path)
    return path


def turn_rows(table, *rows):
    for b in list(table.bindings):
        if b.target in ("shape.1.orientation.y", "shape.1.orientation.x"):
            table.remove(b)
    for b in rows or (Binding(YAW, "shape.1.orientation.y", TURN_OP, when=GRAB),):
        table.add(b)


class Run:
    """A script through the real path; `yaw[k]` the camera's base after frame
    k, in degrees, and `value[k]` what it shows."""

    def __init__(self, app, tmp_path, script, *, target="shape.1.orientation.y", steps=None, each=None,
                 **kw):
        p = app.reg[target]
        self.yaw, self.value = [], []

        def frame(io, k):
            if steps is not None:
                steps.tick(k / FPS)
            app.router.modulate(dt=1 / FPS)
            app.reg.apply()
            self.yaw.append(math.degrees(p.base))
            self.value.append(math.degrees(p.value))
            if each is not None:
                each(io, k)

        self.run = play(write(tmp_path / "t.json", script), router=app.router, each=frame, **kw)


@pytest.fixture()
def app(tmp_path):
    a = make_app(tmp_path)
    turn_rows(a.table)
    a.reg["shape.1.orientation.y"].set(0.0)
    a.reg["shape.1.orientation.x"].set(0.0)
    return a
