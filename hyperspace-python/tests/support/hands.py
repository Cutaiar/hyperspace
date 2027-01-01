"""Helpers of the hands tests: fake hands, a fake clock and source, the
`HandsIO` rig and the host's half the hands meet (`make_app`)."""

from __future__ import annotations

import math
from types import SimpleNamespace as NS

from hyperspace import hands
from hyperspace.control import Control
from hyperspace.hands import HandSettings, HandsIO
from hyperspace.hands.leapwire import features
from hyperspace.learn import Learn
from hyperspace.library import Library
from hyperspace.params import build_registry, declare_nodes
from hyperspace.routing import Bindings, Router
from hyperspace.surface.controller import Bare, Door, Hand
from hyperspace.view import ViewState
from support.analyzer import engine
from tools.local_desk import desk

DT = 1 / 60


def v3(x, y, z):
    return NS(x=x, y=y, z=z)


def hand(side="right", pos=(0.0, 200.0, 0.0), normal=(0.0, -1.0, 0.0),
         direction=(0.0, 0.0, -1.0), grab=0.0, pinch=0.0, conf=1.0,
         tips=None, palm_w=0.0):
    """A palm-only hand unless `tips` gives the four thumb-to-finger gaps
    in mm (index, middle, ring, pinky), which builds the digits too."""
    h = NS(type=NS(name=side.capitalize()), confidence=conf,
           grab_strength=grab, pinch_strength=pinch, grab_angle=grab * math.pi,
           pinch_distance=80.0,
           palm=NS(position=v3(*pos), normal=v3(*normal), direction=v3(*direction),
                   width=palm_w))
    if tips is not None:
        digit = lambda x: NS(distal=NS(next_joint=v3(x, 0.0, 0.0)))
        h.thumb = digit(0.0)
        for f, mm in zip(hands.PINCHES, tips):
            setattr(h, f, digit(mm))
    return h


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


class FakeSource:
    """latest() like LeapSource; `put` is one tracking frame."""

    def __init__(self, clock):
        self.clock = clock
        self.seq, self.hands = 0, {}
        self.status, self.on = "tracking", True

    def put(self, *hs_):
        self.seq += 1
        self.hands = {h.type.name.lower(): (features(h), h.confidence) for h in hs_}

    def latest(self):
        return self.seq, self.clock(), self.hands


class FakeOut:
    name = "fake"

    def __init__(self):
        self.sent = []

    def send(self, m):
        self.sent.append(m)


def rig(tmp_path=None, **cfg):
    """A HandsIO over fake hands, a fake clock and pass-through smoothing:
    no filter, no catch, instant dynamics — each test turns on what it checks."""
    settings = HandSettings.from_config(cfg)
    settings.smooth, settings.response, settings.catch_s, settings.rate = 1e6, 0.0, 0.0, 0
    settings.pinch_hold = 0.0          # debounce has its own tests
    for a in settings.axes:
        a.deadzone, a.rest = 0.0, "hold"
    clock = Clock()
    src = FakeSource(clock)
    io = HandsIO(settings, cfg, source=src, out=FakeOut(), clock=clock,
                 cal_path=None if tmp_path is None else tmp_path / "calibration.json")
    return NS(io=io, src=src, clock=clock, s=settings)


def door(learn):
    """The Learn as a device on no meta controller is handed it (`devices.Base.door`)."""
    return Door(Hand("leap", None, Bare(learn.reg, learn.table, learn)), learn)


def run(r, frames=1, *hs_, learn=None, router=None, fresh=True):
    """`frames` render frames; a new tracking frame on each when `fresh`."""
    out = []
    for _ in range(frames):
        r.clock.t += DT
        if fresh:
            r.src.put(*hs_)
        out += r.io.poll(DT, door(learn) if isinstance(learn, Learn) else learn, router)
    return out


def make_app(tmp_path):
    """The host's half the hands meet: registry, table, Learn, MIDI, router."""
    audio, _ = engine()
    control = Control(audio)
    view = ViewState()
    lib = Library(tmp_path)
    reg = build_registry(view, control, audio, lib.meta_state)
    declare_nodes(reg, "instances", ["instances.1"])   # the shape's copies' node
    table = Bindings.load(tmp_path / "desk.json")

    class Quiet:
        def iter_pending(self):
            return iter(())

    router = Router(reg, table)
    learn = Learn(reg, table, lane=router.lane)          # as app.main builds it
    midi = desk(reg, table, inp=Quiet(), out=FakeOut(), learner=learn)
    return NS(reg=reg, view=view, learn=learn, midi=midi, router=router, table=table)


def _frame(app):
    """The rest of app.py's frame after hands.poll fed the lanes."""
    app.router.modulate()
    app.reg.apply()
