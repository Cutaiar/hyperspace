# ruff: noqa: F811 — `fake_sd` is support.audio's fixture, taken as each test's argument
"""The engine's audio sources: an input device's every channel, the file's
channels, and any bus attached to the engine, drained once a frame."""

import numpy as np
import pytest
import soundfile as sf
from support.analyzer import engine
from support.audio import FakeStream, fake_sd  # noqa: F401

from hyperspace import audio as A
from hyperspace.analysis import Analyser
from hyperspace.audio import AudioEngine, Bus
from hyperspace.control import Control
from hyperspace.params import build_registry
from hyperspace.view import ViewState

SCARLETT = {"name": "Focusrite Scarlett 18i20", "max_input_channels": 18}


def test_the_device_list_says_how_many_channels_each_input_has(fake_sd):
    fake_sd.devices.append(dict(SCARLETT))
    got = {d["name"]: d["channels"] for d in A.input_devices()}
    assert got == {"MacBook Pro Microphone": 1, "BlackHole 2ch": 2, "Focusrite Scarlett 18i20": 18}
    assert A.find_input("scarlett")["index"] == 3 and A.find_input("nothing") is None
    assert A.channel_names("scar", 3) == ["scar:1", "scar:2", "scar:3"]


def test_a_bus_keeps_its_channels_apart_and_a_mono_push_fills_every_one():
    b = Bus(3, 10, 1.0)
    b.push(np.arange(12.0).reshape(4, 3))
    got = b.drain()
    assert got.shape == (4, 3) and got[1].tolist() == [3.0, 4.0, 5.0]
    b.push(np.array([1.0, 2.0]))
    assert b.drain().tolist() == [[1.0] * 3, [2.0] * 3]
    b.push(np.ones((25, 3)))                      # past the capacity: the newest ten
    assert b.drain().shape == (10, 3) and b.drain().shape == (0, 3)


def test_the_mic_opens_every_channel_and_the_analyzer_hears_the_chosen_one(fake_sd, monkeypatch):
    fake_sd.devices.append(dict(SCARLETT))
    a, _ = engine()
    assert a.start_mic(3)
    s = FakeStream.opened[-1]
    assert s.channels == 18 and a.buses["mic"].channels == 18
    block = np.zeros((480, 18))
    block[:, 4] = np.linspace(-1, 1, 480)         # input 5 alone carries a signal
    fed = []
    monkeypatch.setattr(Analyser, "feed", lambda self, x: fed.append(np.array(x)))
    s.callback(block, 480, None, None)
    a.step(1 / 60)
    assert not fed[-1].any(), "input 1 is silent"
    a.channel = 4                                 # immediate: no stream reopened
    s.callback(block, 480, None, None)
    a.step(1 / 60)
    assert np.array_equal(fed[-1], block[:, 4]) and len(FakeStream.opened) == 1
    a.channel = 40                                # past the device's count: its last
    s.callback(block, 480, None, None)
    a.step(1 / 60)
    assert np.array_equal(fed[-1], block[:, 17])


def test_a_stereo_file_is_a_two_channel_source_and_the_analyzer_hears_what_plays(
        fake_sd, tmp_path, monkeypatch):
    sr = 44_100
    t = np.arange(sr) / sr
    data = np.stack([np.sin(2 * np.pi * 220 * t), 0.25 * np.sin(2 * np.pi * 880 * t)], axis=1)
    path = tmp_path / "two.wav"
    sf.write(path, data, sr, subtype="FLOAT")
    a, _ = engine()
    assert a.start_file(path)
    assert a.buses["file"].channels == 2
    out = FakeStream.opened[-1].pull(1000)
    fed = []
    monkeypatch.setattr(Analyser, "feed", lambda self, x: fed.append(np.array(x)))
    a.step(1 / 60)
    assert a.blocks["file"].shape == (1000, 2)
    assert np.array_equal(fed[-1], out), "the analyzer hears the mono the speaker plays, bit for bit"
    a.stop()
    assert "file" not in a.buses


def test_every_bus_is_drained_once_a_frame_even_with_the_analyzer_off():
    a = AudioEngine()
    b = Bus(4, 48_000)
    a.attach_bus("scarlett", b)
    b.push(np.ones((64, 4)))
    a.step(1 / 60)
    assert not a.on and a.blocks["scarlett"].shape == (64, 4) and b.avail == 0
    a.detach_bus("scarlett", Bus(1))              # not the listed bus: kept
    assert "scarlett" in a.buses
    a.detach_bus("scarlett", b)
    assert "scarlett" not in a.buses and "scarlett" not in a.blocks
    with pytest.raises(ValueError):
        a.attach_bus("mix", b)


def test_the_input_channel_is_a_choice_over_the_selected_devices_channels(fake_sd):
    a, _ = engine()
    reg = build_registry(ViewState(), Control(a), a)
    a.device_sel = 1                              # BlackHole 2ch
    assert reg["audio.channel"].names == ["input 1", "input 2"]
    reg["audio.channel"].set(1)
    assert a.channel == 1 and not reg["audio.channel"].persist
