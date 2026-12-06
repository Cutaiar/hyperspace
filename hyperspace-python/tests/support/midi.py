"""MIDI test rig: fake ports, message builders and the rig the adapter tests
drive."""

from types import SimpleNamespace

import mido
import pytest

from hyperspace import apc40, hands, lfo, tempo
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.control import Control
from hyperspace.deck import Mix, register_xfade
from hyperspace.library import Library
from hyperspace.loadable import LoadedPatch
from hyperspace.midi import MidiIO
from hyperspace.overlay import Output
from hyperspace.params import build_registry, declare_nodes
from hyperspace.routing import TAB_KEYS, Router
from hyperspace.view import PATTERN, ViewState


class FakeIn:
    def __init__(self):
        self.queue = []

    def iter_pending(self):
        q, self.queue = self.queue, []
        return iter(q)


class FakeOut:
    def __init__(self):
        self.sent = []

    def send(self, msg):
        self.sent.append(msg)


def cc(control, value, channel=0):
    return mido.Message("control_change", channel=channel, control=control, value=value)


def note(n, vel=127, channel=0):
    t = "note_on" if vel else "note_off"
    return mido.Message(t, channel=channel, note=n, velocity=vel)


@pytest.fixture()
def rig(tmp_path):
    chain = Analyzer(Analyser())
    control = Control(chain)
    audio = SimpleNamespace(chain=chain)
    view = ViewState()
    lib = Library(tmp_path)
    project = lib.install
    reg = build_registry(view, control, audio, project)
    declare_nodes(reg, "pattern", [PATTERN])      # the faces pattern node: the map's rows reach it
    declare_nodes(reg, "instances", ["instances.1"])   # and the shape's copies'
    lib.on_layout("band", control.apply_layout, control.layout_values)
    lib.extra("band", lambda: {"layout": chain.layout()})
    control.library = lib
    lib.attach(reg)
    reg.toggle("ui.panel", "Panel", lambda: True, lambda v: None)
    reg.toggle("ui.cheatsheet", "Sheet", lambda: True, lambda v: None)
    for word in (*range(TAB_KEYS), "prev", "next"):
        reg.trigger(f"ui.tab.{word}", f"Tab {word}", lambda: None)
    reg.trigger("audio.restart", "Restart", lambda: None)
    reg.trigger("audio.stop", "Stop", lambda: None)
    reg.toggle("audio.play", "Play", lambda: False, lambda v: None)
    Output(None, None).register(reg)
    register_xfade(reg, Mix())
    clock = tempo.Clock(now=lambda: 0.0)       # the transport corner: tap, nudge, trigger
    tempo.register(reg, clock)
    lfo.register(reg, lfo.LFOs(), clock)
    hands.register(reg, hands.HandSettings.from_config({}))   # the global track knobs
    inp, out = FakeIn(), FakeOut()
    m = MidiIO(reg, path=tmp_path / "midi_map.json", inp=inp, out=out)
    LoadedPatch(lib, reg, Router(reg, m.table))     # the bank the clip row and QUANT load
    return SimpleNamespace(reg=reg, view=view, control=control, audio=audio, lib=lib,
                           home=tmp_path, loaded_patch=project, midi=m, inp=inp, out=out,
                           clock=clock)


def push(r, *msgs):
    r.inp.queue.extend(msgs)
    r.midi.poll()


def shift(r):
    """Latch SHIFT: the global layer comes up."""
    push(r, note(apc40.N_SHIFT), note(apc40.N_SHIFT, 0))


def leds(rig, n, channel=0, since=0):
    return [m.velocity for m in rig.out.sent[since:]
            if m.type == "note_on" and m.note == n and m.channel == channel]


TICK = 1 / 64               # a frame, exact in binary: so are the sums below


GLIDE = 0.125               # desk.slew for these tests: eight frames


K_MIX = 0x33                # track knob 4 on the patch layer: pattern.1.mix, 100 detents


def slew_rig(rig, seconds=GLIDE):
    """The rig with a clock the test moves and smoothing on: `at(t, …)`
    sets the clock and polls with the messages; one poll at t = 0 is made."""
    t = [0.0]
    rig.midi.clock = lambda: t[0]
    rig.reg["desk.slew"].set(seconds)

    def at(seconds, *msgs):
        t[0] = seconds
        push(rig, *msgs)
    at(0.0)
    return at
