"""Fake ports and rigs for the sink and bridge tests."""

from __future__ import annotations

from types import SimpleNamespace as NS

import mido
from support.analyzer import engine

from hyperspace import devices
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer, legacy_layout
from hyperspace.bands import default_params
from hyperspace.bridge import Bridge
from hyperspace.control import Control
from hyperspace.params import build_registry
from hyperspace.routing import Bindings, Router
from hyperspace.view import ViewState
from tools.local_desk import LocalHub, LocalLink


class FakeIn:
    def __init__(self):
        self.queue = []

    def iter_pending(self):
        q, self.queue = self.queue, []
        return iter(q)


class FakeOut:
    name = "fake out"

    def __init__(self):
        self.sent = []

    def send(self, msg):
        self.sent.append(msg)


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def rig():
    """A param registry over the legacy analyzer layout, no table."""
    chain = Analyzer(Analyser(48_000.0), default_params(), layout=legacy_layout())
    audio, lst = engine(chain=chain, live=True)
    control = Control(audio)
    view = ViewState()
    reg = build_registry(view, control, audio, None)
    return NS(reg=reg, view=view, control=control, chain=chain, audio=audio, lst=lst)


def bridge(reg, clock=None, **cfg):
    """A bridge on fake ports; `cfg` overrides the [bridge] defaults."""
    inp, out = FakeIn(), FakeOut()
    b = Bridge(reg, {"in": "bus", **cfg}, hub=bus(inp), out=out, clock=clock or Clock())
    return b, inp, out


def bus(inp):
    """A hub with one MIDI input, "a bus", read from `inp`."""
    hub = LocalHub()
    hub.links["midi:a bus"] = LocalLink("midi:a bus", "a bus", inp=inp)
    return hub


def pw(channel, v):
    return mido.Message("pitchwheel", channel=channel, pitch=v - 8192)


def cc(control, value, channel=0):
    return mido.Message("control_change", channel=channel, control=control, value=value)


def table_rig(tmp_path):
    """The registry over a bindings table and its router."""
    chain = Analyzer(Analyser(48_000.0), default_params(), layout=legacy_layout())
    audio, lst = engine(chain=chain, live=True)
    control = Control(audio)
    reg = build_registry(ViewState(), control, audio, None)
    table = Bindings.load(tmp_path / "desk.json")
    router = Router(reg, table)
    return NS(reg=reg, chain=chain, table=table, router=router, audio=audio, lst=lst)


def bridge_device(r, clock=None, **cfg):
    """A bridge device on fake ports over the meta controller's table, opened."""
    out = FakeOut()
    io = Bridge(r.reg, cfg, hub=bus(FakeIn()), out=out, clock=clock or Clock())
    d = devices.BridgeDevice("bridge", {"role": "bridge", "kind": "bridge", **cfg},
                             devices.Context(reg=r.reg, table=r.table), io=io)
    return d, out


def pitches(out):
    return {m.channel: m.pitch + 8192 for m in out.sent}
