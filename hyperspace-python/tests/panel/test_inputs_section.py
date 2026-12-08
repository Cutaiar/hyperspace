# ruff: noqa: F811 — `fake_sd` is support.audio's fixture, taken as each test's argument
"""The AUDIO page's Inputs section: a row per input of this Mac (name, device, gain,
remove), an add below; the device list is asked for when its combo opens, not each frame."""

from __future__ import annotations

import sys

import pytest
from support.audio import fake_sd  # noqa: F401
from support.ui_shell import build_rig, frame
from ui_driver import Driver

from hyperspace import audio as A
from hyperspace import ui_inputs
from hyperspace.audio import AudioEngine
from hyperspace.inputs import Inputs

SIXTEEN = {"name": "BlackHole 16ch", "max_input_channels": 16, "default_samplerate": 44_100.0}


@pytest.fixture
def rig(tmp_path, monkeypatch, fake_sd):
    fake_sd.devices.append(dict(SIXTEEN))
    monkeypatch.setattr(A, "default_input", lambda: "MacBook Pro Microphone")
    asked = []
    listed = A.input_devices

    def counted():                       # the section's asks, not a poll's `find_input`
        if sys._getframe(1).f_globals["__name__"] == ui_inputs.__name__:
            asked.append(1)
        return listed()

    monkeypatch.setattr(A, "input_devices", counted)
    eng = AudioEngine()
    ins = Inputs(eng)
    ins.add("BlackHole 16ch")
    ins.poll(0.0)
    with build_rig(tmp_path, audio=eng) as r:
        r.panel.desk = False
        d = Driver(step=lambda: frame(r.panel, "audio"))
        d.record(monkeypatch.setattr)
        d.run(d.wait(3))
        r.d, r.ins, r.asked = d, ins, asked
        yield r


def test_each_input_has_its_row_and_its_gain(rig):
    for pid in ("inputs.in.name", "inputs.in.device", "inputs.in.remove", "inputs.add",
                "input.in.gain"):
        rig.d.rect(pid)
    assert not rig.asked, "no device list is asked for until the combo opens"


def test_picking_a_device_asks_once_and_reopens_the_input(rig):
    d = rig.d
    d.run(d.pick("inputs.in.device", 0), d.wait(3))
    assert len(rig.asked) == 1
    assert rig.ins.inputs["in"].device == "MacBook Pro Microphone"
    d.run(d.wait(3))
    assert len(rig.asked) == 1


def test_add_rename_and_remove(rig):
    d = rig.d
    d.run(d.click("inputs.add"), d.park(), d.wait(2))
    assert list(rig.ins.inputs) == ["in", "in-2"]
    d.run(d.click("inputs.in-2.name"), d.wait(1), d.key(ui_inputs.imgui.Key.a, d.ctrl),
          d.type("room"), d.key(ui_inputs.imgui.Key.enter), d.wait(2))
    assert list(rig.ins.inputs) == ["in", "room"]
    assert "input.room.gain" in rig.panel.reg and "input.in-2.gain" not in rig.panel.reg
    d.run(d.click("inputs.room.remove"), d.park(), d.wait(2))
    assert list(rig.ins.inputs) == ["in"]


def test_a_refused_name_is_said(rig):
    d = rig.d
    d.run(d.click("inputs.in.name"), d.wait(1), d.key(ui_inputs.imgui.Key.a, d.ctrl),
          d.type("mic"), d.key(ui_inputs.imgui.Key.enter), d.wait(2))
    assert list(rig.ins.inputs) == ["in"]
    assert "engine's own sources" in ui_inputs.state(rig.panel)["said"]
