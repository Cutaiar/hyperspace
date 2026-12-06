"""Arming: what can be armed, what completes an armed learn, and how arming
starts clean."""

# ruff: noqa: F811

from types import SimpleNamespace as NS

import pytest
from support.midi import rig  # noqa: F401 — the fixture
from support.paired_axes import rig as pair_rig  # noqa: F401 — the fixture

from hyperspace import learn
from hyperspace.learn import PAIR_WANT, Learn
from hyperspace.routing import Bindings


class Dev(NS):
    pass


class Regs:
    def __init__(self, *devs, wants=()):
        self.devs = list(devs)
        self._wants = tuple(wants)

    def get(self, role):
        return next((d for d in self.devs if d.role == role), None)

    def wants(self):
        return self._wants

    def __iter__(self):
        return iter(self.devs)


APC = Dev(role="apc40", kind="midi", entry={"profile": "apc40"}, status="connected",
          schemes=("cc", "note", "pitch"), feeds=())
FLX = Dev(role="ddj-flx4", kind="midi", entry={"profile": "generic", "port": "DDJ-FLX4"},
          status="connected", schemes=("cc@ddj-flx4", "note@ddj-flx4", "pitch@ddj-flx4"),
          feeds=())
PAD = Dev(role="xbox", kind="gamepad", entry={"controller": "xbox"}, status="lost",
          schemes=("pad", "hat", "axis"), feeds=("axis",), model=None)


def test_an_armed_learn_is_completed_only_by_the_source_kind_it_waits_for():
    lrn = Learn(NS(get=lambda pid: None), Bindings())
    desk = ("cc:0:48", "cc:*:16", "note:3:53", "pitch:0:0", "cc@ddj-flx4:0:19")
    left = ("hand:left.roll", "hand:left.pinch.index", "hand:left.present")
    other = ("hand:right.y", "hand:7", "lane@analyzer:0", "lfo:1", "ext:2", "key:B")
    # a Learn handed no device registry offers the bare wants
    assert lrn.wants() == learn.BARE_WANTS \
        == ("desk", "hand:left", "hand:right", "pad", "pair", "pair (spring)")
    assert not any(lrn.accepts(s) for s in (*desk, *left, *other))      # nothing armed
    lrn.arm("shape.1.bright")
    assert lrn.want is None and all(lrn.accepts(s) for s in (*desk, *left, *other))
    lrn.arm("shape.1.bright", "desk")
    assert all(lrn.accepts(s) for s in desk)
    assert not any(lrn.accepts(s) for s in (*left, *other))
    lrn.arm("shape.1.bright", "hand:left")
    assert all(lrn.accepts(s) for s in left)
    assert not any(lrn.accepts(s) for s in (*desk, *other, "hand:leftover.x"))
    lrn.arm("shape.1.bright", "hand:right")
    assert lrn.accepts("hand:right.y") and not lrn.accepts("hand:left.roll")
    lrn.arm("shape.1.bright", "pad")
    pad = ("pad:S", "hat:N", "axis:LX", "axis:RT")
    assert all(lrn.accepts(s) for s in pad)
    assert not any(lrn.accepts(s) for s in (*desk, *left, *other))
    lrn.arm("shape.1.bright", "desk")
    assert not any(lrn.accepts(s) for s in pad)
    lrn.arm("shape.1.bright", "hand:right")
    lrn.learn_source("hand:left.roll")                       # the wrong hand: not taken
    assert not lrn.learn_control("cc:0:48")                  # nor the desk
    assert lrn.learning == "shape.1.bright" and lrn.want == "hand:right"
    with pytest.raises(ValueError, match="no such want"):
        lrn.arm("shape.1.bright", "hand:both")
    n = lrn.armed_n
    lrn.arm("shape.1.bright", "hand:right")                     # a re-arm is a new learn
    assert lrn.armed_n == n + 1
    assert lrn.take() == "shape.1.bright" and lrn.want is None
    lrn.arm("shape.1.bright", "desk")
    lrn.arm(None)
    assert lrn.learning is None and lrn.want is None and not lrn.accepts("cc:0:48")
    # a held sheet completes nothing
    lrn.arm("shape.1.bright", "desk")
    lrn.hold(True)
    assert not lrn.accepts("cc:0:48")
    # with a device registry: desk, then each device's wants, without repeats
    devs = Regs(APC, PAD, wants=("hand:left", "desk", "xbox", "hand:left"))
    lrn = Learn(NS(get=lambda pid: None), Bindings(), devices=devs)
    assert lrn.wants() == ("desk", "hand:left", "xbox")
    lrn.arm("shape.1.bright", "xbox")                           # a role: its scheme or a qualified source
    assert lrn.accepts("xbox:1") and lrn.accepts("pad@xbox:S")
    assert not lrn.accepts("pad:S") and not lrn.accepts("cc:0:48")
    with pytest.raises(ValueError, match="no such want"):
        lrn.arm("shape.1.bright", "pad")
    lrn.arm("shape.1.bright", learn.only_want("apc40"))         # an @role of any listed device
    with pytest.raises(ValueError):
        lrn.arm("shape.1.bright", learn.only_want("nobody"))


def test_a_learn_armed_for_one_controller_takes_only_its_own_sources(rig):
    lrn = learn.Learn(rig.reg, rig.midi.table, devices=Regs(APC, FLX, PAD))
    lrn.arm("instances.1.amplitude", learn.only_want("ddj-flx4"))
    assert lrn.accepts("cc@ddj-flx4:0:19") and lrn.accepts("note@ddj-flx4:0:11")
    assert not lrn.accepts("cc:0:19")            # the APC40's
    assert not lrn.accepts("pad:A")
    assert lrn.is_desk_want()
    lrn.arm("instances.1.amplitude", learn.only_want("apc40"))
    assert lrn.accepts("cc:0:48") and not lrn.accepts("cc@ddj-flx4:0:19")
    lrn.arm("instances.1.amplitude", learn.only_want("xbox"))
    assert lrn.accepts("pad:A") and lrn.accepts("axis:LX") and not lrn.accepts("cc:0:1")
    assert not lrn.is_desk_want()
    with pytest.raises(ValueError):
        lrn.arm("instances.1.amplitude", learn.only_want("nobody"))
    assert learn.only_want("ddj-flx4") not in lrn.wants()    # offered by player, not listed


def test_a_pair_armed_learn_takes_pad_controls_and_never_a_stick_or_a_cc(pair_rig):
    rig = pair_rig
    p = rig.reg["shape.1.speed"]
    rig.learn.arm(p.id, PAIR_WANT)
    assert not rig.learn.accepts("axis:LX")
    assert rig.learn.accepts("hat:N") and rig.learn.accepts("pad@p2:S")
    assert not rig.learn.accepts("cc:0:7")


def test_arming_again_forgets_a_held_pair_question_and_the_first_pole(pair_rig):
    rig = pair_rig
    rig.learn.arm("shape.1.speed", PAIR_WANT)
    rig.learn.learn_pad_button("hat:N")
    rig.learn.learn_pad_button("hat:S")
    assert rig.learn.pair_ask is not None
    rig.learn.arm("shape.1.bright", PAIR_WANT)
    assert rig.learn.pair_ask is None
    rig.learn.arm("shape.1.speed", PAIR_WANT)
    rig.learn.learn_pad_button("hat:N")
    rig.learn.arm("shape.1.speed", PAIR_WANT)
    rig.learn.learn_pad_button("hat:W")
    rig.learn.learn_pad_button("hat:E")
    assert any(b.source == "pair:hat.W/hat.E" for b in rig.table.bindings)
