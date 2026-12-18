# ruff: noqa: F811 — `rig` is taken from support.midi as each test's fixture argument
"""Holds and the two-handed save never lose a patch: a hold row fires once its
button has been down HOLD_S, a bank pad held on an empty slot saves into it, and
a reconnect, the cable going or close lets go of SAVE and every press."""

from __future__ import annotations

import pytest
from support.midi import note, push, rig, shift  # noqa: F401

from devices._4 import STOP, bar_rig, chase, note_msg  # noqa: F401
from hyperspace import apc40, midi
from hyperspace.library import LOADABLE
from hyperspace.params import CHASE_PARAM
from hyperspace.routing import SAVE_PARAM, Binding, press_momentary

H = midi.HOLD_S


def test_a_hold_fires_after_hold_s_and_a_tap_fires_nothing(rig):
    at, fires = bar_rig(rig)
    lib = rig.loaded_patch.lib
    was, bank = lib.current("loadable"), list(rig.loaded_patch.bank)
    at(0.0, note(STOP, channel=3))
    at(0.5 * H, note(STOP, 0, channel=3))                    # released before HOLD_S
    at(H)
    at(4 * H)
    assert fires == [] and lib.current("loadable") == was and rig.loaded_patch.bank == bank
    # a tap in one poll, and taps one after the other, likewise
    t0 = 6 * H
    at(t0, note(STOP, channel=3), note(STOP, 0, channel=3))
    at(t0 + 0.8 * H, note(STOP, channel=3))
    at(t0 + 1.6 * H, note(STOP, 0, channel=3), note(STOP, channel=4))  # each down under HOLD_S
    at(t0 + 2.4 * H, note(STOP, 0, channel=4))
    at(t0 + 10 * H)
    assert fires == []
    # a release while a Learn is armed still ends the press
    t1 = t0 + 20 * H
    at(t1, note(STOP, channel=1))
    rig.midi.learner.arm("shape.1.bright")
    at(t1 + 0.3 * H, note(STOP, 0, channel=1))
    rig.midi.learner.arm(None)
    at(t1 + 3 * H)
    assert fires == []

    # the eight buttons are one bar: a hand across several fires once; a
    # button still down afterwards fires nothing more; only a new press
    # starts a new hold
    t2 = t1 + 30 * H
    at(t2, note(STOP, channel=1))
    at(t2 + 0.3 * H, note(STOP, channel=2), note(STOP, channel=6))    # a hand lying across the row
    at(t2 + H)
    assert fires == [t2 + H]                                 # the first press's time; one fire
    at(t2 + 1.3 * H)                                         # the others pass HOLD_S: nothing
    at(t2 + 2.5 * H)
    assert fires == [t2 + H]
    at(t2 + 2.6 * H, note(STOP, 0, channel=1))               # one lifted, two still down
    at(t2 + 5 * H)
    assert fires == [t2 + H]
    t3 = t2 + 5.2 * H
    at(t3, note(STOP, channel=1))                            # a new press: a new hold
    at(t3 + 0.9 * H)
    assert fires == [t2 + H]
    at(t3 + 1.1 * H)
    assert fires == [t2 + H, t3 + 1.1 * H]
    at(t3 + 1.2 * H, note(STOP, 0, channel=1), note(STOP, 0, channel=2),
       note(STOP, 0, channel=6))
    at(t3 + 10 * H)
    assert len(fires) == 2
    # the same press on either layer (invariant), and SHIFT's state at the
    # press is what counts
    shift(rig)
    t4 = t3 + 20 * H
    at(t4, note(STOP, channel=5))
    at(t4 + 1.2 * H)
    assert len(fires) == 3


def test_a_bank_pad_held_on_an_empty_slot_saves_and_a_filled_one_only_loads(rig):
    t = [0.0]
    rig.midi.clock = lambda: t[0]
    pr, pad = rig.loaded_patch, apc40.N_CLIP[0]
    lib = pr.lib

    def hold(*slots, at):
        t[0] = at
        push(rig, *(note(pad, channel=k) for k in slots))
        t[0] = at + H
        push(rig)
        t[0] = at + 1.5 * H
        push(rig, *(note(pad, 0, channel=k) for k in slots))

    # an empty pad held past HOLD_S saves into its own slot
    pr.clear_slot(4)
    hold(4, at=0.0)
    assert pr.bank[4] is not None
    # a filled pad held only loads: nothing is written
    bank, listed = list(pr.bank), lib.list(LOADABLE)
    hold(4, at=10.0)
    assert pr.bank == bank and lib.list(LOADABLE) == listed
    assert lib.current(LOADABLE) == pr.bank[4]
    # two empty pads held together each save into their own slot
    pr.clear_slot(6)
    pr.clear_slot(7)
    hold(6, 7, at=20.0)
    assert pr.bank[6] is not None and pr.bank[7] is not None and pr.bank[6] != pr.bank[7]


@pytest.mark.parametrize("letting_go", ["reconnect", "cable", "close", "_let_go_held"])
def test_a_reconnect_or_the_cable_going_lets_go_of_save_and_every_press(chase, letting_go):
    reg, m = chase.reg, chase.midi
    pr = chase.lib.meta_state
    slot, (pad, channel) = 3, apc40.BANK_PADS[3]
    save = (apc40.N_CLIPSTOP, 7)                  # track 8's clip stop: SAVE
    if letting_go in ("close", "_let_go_held"):
        # a press recorded by one desk is that desk's: losing the other leaves
        # it, qualified or not, and its own release still ends the chase
        p = reg[CHASE_PARAM]
        press_momentary(p, "note@launch:0:94", True)     # the second desk's button
        chase.table.add(Binding("note:0:94", CHASE_PARAM, "momentary"))
        chase.inp.queue.append(note_msg(True))
        m.poll()
        getattr(m, letting_go)()
        assert reg.chasing, "the second desk's button still holds it"
        assert p.__dict__["_pressed_by"] == {"note@launch:0:94"}
        press_momentary(p, "note@launch:0:94", False)
        assert not reg.chasing
        return
    assert pr.save_into(slot)                     # a filled slot to tap ...
    assert pr.save_into(slot + 1)                 # ... and another one loaded
    assert pr.lib.current(LOADABLE) != pr.bank[slot]
    bank, listed = list(pr.bank), pr.lib.list(LOADABLE)
    reg[CHASE_PARAM].set(True)
    chase.inp.queue.append(note(save[0], channel=save[1]))      # SAVE down, its release lost
    m.poll()
    assert reg.chasing and reg[SAVE_PARAM].value
    if letting_go == "reconnect":
        m._enter()
        assert not reg.chasing and not reg[SAVE_PARAM].value
        chase.inp.queue += [note(pad, channel=channel), note(pad, 0, channel=channel)]
        m.poll()                                  # the tap loads, it saves nothing
        assert pr.bank == bank and pr.lib.list(LOADABLE) == listed
        assert pr.lib.current(LOADABLE) == pr.bank[slot]
    else:
        # a note-off that is never coming: let go at once, not at the reconnect,
        # and once: a desk that stays away does not hold the verb off for others
        m.ports.inp = m.ports.out = None
        m.ports.retry = lambda: False             # (no looking for a real desk)
        assert not m.on
        m.poll()
        assert not reg.chasing and not reg[SAVE_PARAM].value
        reg[CHASE_PARAM].set(True)
        m.poll()
        assert reg.chasing
