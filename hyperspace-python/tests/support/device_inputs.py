"""The device registry's fake MIDI bus, scripted pad and hand source, and the
`build` fixture that opens a registry over them."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest

import hyperspace.gamepad as gp
from hyperspace import devices, hands, lfo, midi, tempo
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.control import Control
from hyperspace.learn import Learn
from hyperspace.library import Library
from hyperspace.loadable import LoadedPatch
from hyperspace.overlay import Output
from hyperspace.params import build_registry, declare_nodes
from hyperspace.routing import TAB_KEYS, Bindings, Router, bindings_path
from hyperspace.view import ViewState

APC, LAUNCH = "Akai APC40", "Launch Control XL"


class Port:
    """One fake MIDI port, both directions: what a test pushes, what the
    app sent."""

    def __init__(self):
        self.queue: list = []
        self.sent: list = []
        self.closed = False

    def iter_pending(self):
        q, self.queue = self.queue, []
        return iter(q)

    def send(self, msg):
        self.sent.append(msg)

    def close(self):
        self.closed = True


class Bus:
    """The system's MIDI ports, by name: `plug` one and mido finds it."""

    def __init__(self, monkeypatch):
        self.ports: dict[str, Port] = {}
        m = midi.mido
        monkeypatch.setattr(m, "get_input_names", lambda: list(self.ports))
        monkeypatch.setattr(m, "get_output_names", lambda: list(self.ports))
        monkeypatch.setattr(m, "open_input", lambda name: self.ports[name])
        monkeypatch.setattr(m, "open_output", lambda name: self.ports[name])

    def plug(self, name: str) -> Port:
        self.ports[name] = Port()
        return self.ports[name]


class ScriptedPad(gp.Pad):
    """A real Pad whose frames are scripted; `poll` reads nothing (no GLFW)."""

    def __init__(self, usb: bool = False):
        super().__init__(usb=False)
        self.source = "usb"

    def poll(self) -> None:
        pass

    def frame(self, held=(), hat=0, axes=None) -> None:
        self.prev_buttons, self.prev_hat = self.buttons, self.hat
        self.buttons = [1 if i in held else 0 for i in range(gp.N_BUTTONS)]
        self.hat = hat
        self.axes = list(axes) if axes is not None else [0.0, 0.0, 0.0, 0.0, -1.0, -1.0]


class HandSource:
    """A tracker giving one right hand, palm at `y` mm."""

    status, on = "fake", True

    def __init__(self):
        self.y = 200.0
        self.n = 0

    def latest(self):
        palm = NS(x=0.0, y=self.y, z=0.0)
        h = NS(type=NS(name="Right"), confidence=1.0, grab_strength=0.0, pinch_strength=0.0,
               grab_angle=0.0, pinch_distance=80.0,
               palm=NS(position=palm, normal=NS(x=0.0, y=-1.0, z=0.0),
                       direction=NS(x=0.0, y=0.0, z=-1.0), width=90.0))
        self.n += 1
        return self.n, 0.0, {"right": (hands.features(h), 1.0)}


def entries(*extra: dict, apc: bool = True, launch: bool = True) -> list[dict]:
    """The environment as checked `[[devices]]` entries: the APC40 first, a generic
    second desk, the pad and the hands off unless `extra` says."""
    out = []
    if apc:
        out.append({"role": "apc40", "kind": "midi", "enabled": True, "port": "APC40",
                    "profile": "apc40"})
    if launch:
        out.append({"role": "launch", "kind": "midi", "enabled": True, "port": "Launch",
                    "profile": "generic"})
    return out + list(extra)


@pytest.fixture()
def build(tmp_path, monkeypatch):
    """`build(entries, plug=(…))`: the host's pieces over a scratch
    library, the registry opened behind the entries, ports plugged first."""
    bus = Bus(monkeypatch)
    monkeypatch.setattr(gp, "Pad", ScriptedPad)
    real_io = hands.HandsIO
    tracker = HandSource()
    monkeypatch.setattr(hands, "HandsIO", lambda settings, cfg, cal_path=None: real_io(
        settings, {**cfg, "out": ""}, source=tracker, out=None))

    def make(ents, plug=(APC, LAUNCH), bindings: str | None = None):
        for name in plug:
            bus.plug(name)
        chain = Analyzer(Analyser())
        control = Control(chain)
        audio = NS(chain=chain, on=False)
        lib = Library(tmp_path)
        reg = build_registry(ViewState(), control, audio, lib.install)
        declare_nodes(reg, "instances", ["instances.1"])   # the shape's copies' node
        lib.attach(reg)
        reg.toggle("ui.panel", "Panel", lambda: True, lambda v: None)
        reg.toggle("ui.cheatsheet", "Sheet", lambda: True, lambda v: None)
        for word in (*range(TAB_KEYS), "prev", "next"):
            reg.trigger(f"ui.tab.{word}", f"Tab {word}", lambda: None)
        reg.trigger("audio.restart", "Restart", lambda: None)
        reg.trigger("audio.stop", "Stop", lambda: None)
        reg.toggle("audio.play", "Play", lambda: False, lambda v: None)
        Output(None, None).register(reg)
        clock = tempo.Clock(now=lambda: 0.0)
        tempo.register(reg, clock)
        lfo.register(reg, lfo.LFOs(), clock)
        settings = hands.HandSettings.from_config({})
        hands.register(reg, settings)
        path = bindings_path(tmp_path)
        if bindings is not None:
            path.write_text(bindings)
        table = Bindings.load(path)
        router = Router(reg, table)
        learn = Learn(reg, table, lane=router.lane)
        notes: list[str] = []
        rig = devices.DeviceRegistry(ents, devices.Context(
            reg=reg, table=table, learn=learn, audio=audio, hand_settings=settings, notes=notes))
        router.use(rig)
        learn.devices = rig
        rig.open_all()
        loaded_patch = LoadedPatch(lib, reg, router)
        return NS(reg=reg, table=table, router=router, learn=learn, devices=rig, lib=lib,
                  loaded_patch=loaded_patch, bus=bus, notes=notes, path=path, tracker=tracker)
    return make


def frame(r, dt: float = 1 / 60, now: float = 1.0) -> None:
    """One frame's device slots: the scene-setters, then the feeds."""
    r.devices.poll(dt, now, router=r.router, learn=r.learn)
    r.devices.feed(r.router)

