"""An environment device's settings are on an undo stack of its own: an analyzer
device's knobs and its band layout, never the meta controller's stack, with ⌘Z
over its controls reaching it."""

from __future__ import annotations

import numpy as np
import pytest

from hyperspace import hands, undo
from hyperspace.audio import AudioEngine, Bus
from hyperspace.control import Control
from hyperspace.deck import DEVICE_GROUPS, DeviceStacks, NoRows
from hyperspace.params import build_meta


class Clock:
    def __init__(self):
        self.t = 100.0

    def settle(self, *stacks) -> None:
        """Ticks past the settle time: what was changed is a closed step."""
        for _ in range(3):
            self.t += undo.SETTLE_S
            for s in stacks:
                s.tick(self.t)


@pytest.fixture()
def rig():
    eng = AudioEngine()
    bus = Bus(2, 48_000.0)
    eng.attach_bus("scarlett", bus)
    kick = eng.add_analyzer("kick", "scarlett", [1])
    reg = build_meta(Control(eng), eng)
    hands.register(reg, hands.HandSettings.from_config({}))   # a meta controller knob
    meta = undo.Undo(reg, NoRows(), called="on the meta controller",
                     only=lambda p: p.group not in DEVICE_GROUPS)
    devs = DeviceStacks(reg, eng)
    clock = Clock()
    clock.settle(meta, devs)
    yield eng, reg, meta, devs, kick, clock
    for role in list(devs.stacks):
        undo.install_device(role, None)


def test_an_analyzer_devices_knob_is_a_step_on_its_own_stack_not_the_meta_one(rig):
    _eng, reg, meta, devs, kick, clock = rig
    mine = undo.device_stack("kick")
    assert mine is devs.stacks["kick"]
    reg["band.kick.2.atk"].set(0.37)
    reg["hands.smooth"].set(0.5)
    clock.settle(meta, devs)
    assert len(mine.stack) == 1 and len(meta.stack) == 1
    assert mine.undo() and kick.chain.params[2].atk != pytest.approx(0.37)
    assert reg["hands.smooth"].base == pytest.approx(0.5), "the meta stack's edit is its own"
    assert mine.redo() and kick.chain.params[2].atk == pytest.approx(0.37)


def test_a_band_added_or_removed_is_a_step_that_puts_the_layout_back(rig):
    from types import SimpleNamespace

    from hyperspace import surface
    from hyperspace.surface import Batch, Command
    eng, reg, meta, devs, kick, clock = rig
    control = Control(eng)
    control.reg = reg
    api = surface.Surface(deck=SimpleNamespace(reg=reg, control=control, audio=eng))
    panel = api.hello("panel", role=surface.PANEL)

    def land(cmd):
        return api.land(Batch(panel.id, (cmd,), cmd.verb), panel)
    reg["band.kick.4.atk"].set(0.41)
    clock.settle(meta, devs)
    assert land(Command("add_band", "kick")).ok
    clock.settle(meta, devs)
    assert kick.chain.n == 7
    mine = devs.stacks["kick"]
    assert mine.undo() and kick.chain.n == 6 and "band.kick.6.atk" not in reg
    assert mine.redo() and kick.chain.n == 7
    assert land(Command("remove_band", "kick", {"band": 4})).ok     # a middle band, tuned
    clock.settle(meta, devs)
    assert kick.chain.n == 6 and kick.chain.params[4].atk != pytest.approx(0.41)
    assert mine.undo() and kick.chain.n == 7
    assert kick.chain.params[4].atk == pytest.approx(0.41), "the removed band comes back tuned"
    assert len(meta.stack) == 0, "nothing of it on the meta stack"


def test_cmd_z_over_a_devices_controls_reaches_its_stack(rig):
    _eng, _reg, meta, devs, _kick, _clock = rig
    undo.install_meta(meta)
    try:
        undo.where(lambda: undo.DEVICE + "kick")
        assert undo.here() is devs.stacks["kick"]
        undo.where(lambda: True)
        assert undo.here() is meta
        undo.where(lambda: undo.DEVICE + "gone")
        assert undo.here() is None, "a device with no stack takes nothing back"
    finally:
        undo.install_meta(None)


def test_a_device_stack_comes_and_goes_with_its_analyzer(rig):
    eng, _reg, meta, devs, _kick, clock = rig
    eng.add_analyzer("vox", "scarlett", [2])
    clock.settle(meta, devs)
    assert set(devs.stacks) == {"kick", "vox"} and undo.device_stack("vox") is not None
    eng.drop_analyzer("vox")
    clock.settle(meta, devs)
    assert set(devs.stacks) == {"kick"} and undo.device_stack("vox") is None
    eng.buses["scarlett"].push(np.zeros((8, 2)))
    eng.step(1 / 60)                              # running analysis moves no knob: no step
    clock.settle(meta, devs)
    assert devs.stacks["kick"].stack == []


def test_a_panel_edit_on_a_device_opens_its_stack_for_the_first_cmd_z(rig):
    _eng, reg, meta, devs, kick, clock = rig
    undo.install_meta(meta)
    try:
        undo._focus(meta)                          # focus elsewhere when the edit begins
        undo.where(lambda: undo.DEVICE + "kick")
        undo.by_hand(True)
        reg["band.kick.gain"].set(1.8)
        clock.settle(meta, devs)
        undo.by_hand(False)
        undo.undo()                                # the shortcut's own path
        assert kick.chain.gain != pytest.approx(1.8), "taken back on the first press"
    finally:
        undo.where(None)
        undo.install_meta(None)
