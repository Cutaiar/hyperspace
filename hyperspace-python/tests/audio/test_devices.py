# ruff: noqa: F811 — `fake_sd` is support.audio's fixture, taken as each test's argument
"""The input device list."""

import numpy as np
from support.audio import FakeStream, fake_sd  # noqa: F401

from hyperspace.audio import AudioEngine, preselect


def test_the_default_pick_is_the_first_loopback_else_the_first_device():
    assert preselect([{"loopback": False}, {"loopback": True}, {"loopback": True}]) == 1
    assert preselect([{"loopback": False}, {"loopback": False}]) == 0
    assert preselect([]) == 0


def test_the_list_is_the_inputs_there_now_and_the_choice_is_kept_by_name(fake_sd):
    a = AudioEngine()
    assert [d["name"] for d in a.devices] == ["MacBook Pro Microphone", "BlackHole 2ch"]
    assert a.devices[1]["loopback"] and a.device_sel == 1       # the loopback, by position in `devices`
    a.device_sel = 0                          # the built-in mic
    fake_sd.devices.insert(0, {"name": "USB Interface", "max_input_channels": 2})
    new = a.rescan()
    assert [d["name"] for d in new] == ["USB Interface", "MacBook Pro Microphone", "BlackHole 2ch"]
    assert new[a.device_sel]["name"] == "MacBook Pro Microphone"
    fake_sd.devices[:] = [{"name": "Something else", "max_input_channels": 1}]
    assert a.device_sel == 0, "a vanished device falls back to the heuristic"
    fake_sd.devices[:] = []
    assert a.devices == [] and a.device_sel == 0 and a.device_channels == 1


def test_an_input_that_stops_stops_the_mic_and_is_said(fake_sd):
    a = AudioEngine()
    assert a.start_mic(1)
    FakeStream.opened[-1].active = False
    a.step(1 / 60)
    a.step(1 / 60)
    assert not a.on and "BlackHole 2ch went away" in a.error and "mic" not in a.buses


def test_two_who_hear_one_input_each_have_a_stream_of_their_own(fake_sd):
    a = AudioEngine()
    assert a.start_mic(1)
    mine, other = FakeStream.opened[-1], a.inputs.open_named("blackhole", 1, 44_100, "record")
    theirs = FakeStream.opened[-1]
    assert theirs is not mine and (theirs.channels, theirs.samplerate) == (1, 44_100) and not other.begun
    mine.push(np.ones(10))
    theirs.push(np.full(7, 0.5))
    assert other.drain().tolist() == [[0.5]] * 7 and other.begun
    a.step(1 / 60)
    assert a.blocks["mic"].shape == (10, 2)
    other.close()
    assert theirs.closed and not mine.closed and a.inputs.open_named("nothing", 2, 48_000, "record") is None
