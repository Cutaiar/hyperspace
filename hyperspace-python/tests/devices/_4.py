"""Helpers the desk pickup, glide, feedback and hold tests share: the FINE
encoder, the bar rig, the second boot of the app over fake ports."""

from __future__ import annotations

import mido
import pytest
from support.meta_controller import DESK, _pointed
from support.midi import K_MIX, cc, push
from support.undo import boot

from hyperspace import apc40, undo
from hyperspace.routing import Binding

FINE = apc40.FINE[0]        # SEND B
STOP = apc40.N_CLIPSTOP
# the bar's buttons: clip stops 1-7; track 8's is the desk's SAVE, invariant
BAR = range(7)


def sent_notes(r, n, channel=0):
    return [m.velocity for m in r.out.sent
            if m.type == "note_on" and m.note == n and m.channel == channel]


def sent_cc(r, n, channel=0):
    return [m.value for m in r.out.sent
            if m.type == "control_change" and m.control == n and m.channel == channel]


def row(r, target, layer="any"):
    return next(b for b in r.midi.bindings
                if b.target == target and (layer == "any" or b.layer == layer))


def rings(rig, ccn=K_MIX, channel=0):
    return [m.value for m in rig.out.sent
            if m.type == "control_change" and m.control == ccn and m.channel == channel]


def fine_leds(rig, since=0):
    return [m.velocity for m in rig.out.sent[since:]
            if m.type == "note_on" and m.note == FINE and m.channel == 0]


class Encoder:
    """The device's side of an endless knob (apc40.RING_REBASES_KNOB): it
    sits wherever the host's last ring CC put it, and each detent turned
    sends its position one step on."""

    def __init__(self, rig, ccn=K_MIX):
        self.rig, self.cc, self.seen, self.pos = rig, ccn, 0, None

    def _follow(self):
        for m in self.rig.out.sent[self.seen:]:
            if m.type == "control_change" and m.control == self.cc and m.channel == 0:
                self.pos = m.value
        self.seen = len(self.rig.out.sent)

    def turn(self, detents):
        for _ in range(abs(detents)):
            self._follow()
            self.pos = min(max(self.pos + (1 if detents > 0 else -1), 0), 127)
            push(self.rig, cc(self.cc, self.pos))
        self._follow()


def bar_rig(rig):
    """The rig with a clock the test moves, the clip-stop row (less SAVE's
    button) as a SAVE AS bar of `hold` rows, and a counter on the bar's
    target: `fires` grows by one each time `preset.save_new` fires (the
    save itself still runs). `at(seconds, *msgs)` sets the clock and polls."""
    assert not [b for b in rig.midi.bindings if b.op == "hold"]   # none in the factory map
    for k in BAR:
        rig.midi.table.bindings.append(
            Binding(f"note:{k}:{STOP}", "preset.save_new", "hold", feedback="led"))
    t = [0.0]
    rig.midi.clock = lambda: t[0]
    p = rig.reg["preset.save_new"]
    fires: list[float] = []
    real = p.fire

    def fire():
        fires.append(t[0])
        return real()
    p.fire = fire

    def at(seconds, *msgs):
        t[0] = seconds
        push(rig, *msgs)
    return at, fires


@pytest.fixture()
def pointed(tmp_path):
    """The app booted over fake ports with a second deck, every holder
    pointed at the first."""
    yield _pointed(boot(tmp_path / "home"))
    undo.install(None)


def send(pointed, *msgs) -> None:
    pointed.r.inp.queue.extend(msgs)
    pointed.r.midi.poll()


@pytest.fixture()
def chase(tmp_path):
    """The app booted over fake ports: the real router, table and desk."""
    return boot(tmp_path / "home")


def note_msg(on: bool, number: int = 94, channel: int = 0):
    kind = "note_on" if on else "note_off"
    return mido.Message(kind, channel=channel, note=number, velocity=127 if on else 0)


__all__ = ["BAR", "DESK", "FINE", "STOP", "Encoder", "bar_rig", "chase", "fine_leds",
           "note_msg", "pointed", "rings", "row", "send", "sent_cc", "sent_notes"]
