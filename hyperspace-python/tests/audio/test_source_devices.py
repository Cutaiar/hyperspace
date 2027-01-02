# ruff: noqa: F811 — `fake_sd` is support.audio's fixture, taken as each test's argument
"""The environment's audio sources: an input device's every channel, the file's
channels, and an interface as an `audio-in` device whose bus the engine lists."""

import numpy as np
import pytest
import soundfile as sf
from support.analyzer import engine
from support.audio import FakeStream, fake_sd  # noqa: F401

from hyperspace import audio as A
from hyperspace import deviceentry
from hyperspace.analysis import Analyser
from hyperspace.audio import AudioEngine, Bus
from hyperspace.control import Control
from hyperspace.devices import AudioInDevice, Context, make
from hyperspace.params import build_registry
from hyperspace.view import ViewState

SCARLETT = {"name": "Focusrite Scarlett 18i20", "max_input_channels": 18}


def test_the_device_list_says_how_many_channels_each_input_has(fake_sd):
    fake_sd.devices.append(dict(SCARLETT))
    got = {d["name"]: d["channels"] for d in AudioEngine().devices}
    assert got == {"MacBook Pro Microphone": 1, "BlackHole 2ch": 2, "Focusrite Scarlett 18i20": 18}
    inputs = AudioEngine().inputs
    assert inputs.find("scarlett")["index"] == 2 and inputs.find("nothing") is None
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
    assert a.start_mic(2)
    s = FakeStream.opened[-1]
    assert s.channels == 18 and a.buses["mic"].channels == 18
    block = np.zeros((480, 18), np.float32)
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


def _scarlett(fake_sd, **more):
    eng = AudioEngine()
    entry = {"role": "scarlett", "kind": "audio-in", "device": "Scarlett 18i20", **more}
    return eng, make(entry, Context(audio=eng))


def test_an_interface_opens_every_channel_into_a_bus_the_engine_lists(fake_sd):
    fake_sd.devices.append(dict(SCARLETT))
    eng, d = _scarlett(fake_sd)
    assert isinstance(d, AudioInDevice) and d.feeds == () and d.sources == ()
    d.open()
    s = FakeStream.opened[-1]
    assert d.status == "connected" and s.channels == 18 and s.device == 3 and s.samplerate == 48_000
    assert eng.buses["scarlett"] is d.bus and d.channel_names()[0] == "scarlett:1"
    assert d.last == "Focusrite Scarlett 18i20  ·  18 ch  ·  48.0 kHz"
    s.push(np.ones((32, 18)))
    eng.step(1 / 60)
    assert eng.blocks["scarlett"].shape == (32, 18)
    d.close()
    assert "scarlett" not in eng.buses and s.closed

    eng, d = _scarlett(fake_sd, channels=8, rate=44_100)
    d.open()
    assert FakeStream.opened[-1].channels == 8 and d.bus.rate == 44_100


def test_an_interface_not_plugged_in_waits_and_opens_when_it_arrives(fake_sd):
    eng, d = _scarlett(fake_sd)
    d.open()
    assert d.status == "lost" and d.last == "waiting for Scarlett 18i20" and "scarlett" not in eng.buses
    fake_sd.devices.append(dict(SCARLETT))
    d.poll(1 / 60, 0.0)
    assert d.status == "connected" and "scarlett" in eng.buses


def test_an_interface_unplugged_drops_its_bus_and_is_looked_for_again(fake_sd):
    fake_sd.devices.append(dict(SCARLETT))
    eng, d = _scarlett(fake_sd)
    d.open()
    first = FakeStream.opened[-1]
    first.active = False                          # the stream stopped under us
    fake_sd.devices.pop()
    d.poll(1 / 60, 10.0)
    assert d.status == "lost" and "scarlett" not in eng.buses and "went away" in d.last
    fake_sd.devices.append(dict(SCARLETT))
    d.poll(1 / 60, 10.5)
    assert d.status == "lost", "not before the retry schedule says"
    d.poll(1 / 60, 12.5)
    assert d.status == "connected" and FakeStream.opened[-1] is not first


@pytest.mark.parametrize("entry, words", [
    ({}, "needs a device"),
    ({"device": "Scarlett", "role": "mix"}, "internal source"),
])
def test_an_entry_that_cannot_name_a_source_is_an_error(fake_sd, entry, words):
    d = make({"role": "scarlett", "kind": "audio-in", **entry}, Context(audio=AudioEngine()))
    with pytest.raises(ValueError, match=words):
        d.open()


def test_an_audio_in_entry_carries_its_own_keys_with_defaults():
    got = deviceentry.kind_defaults("audio-in")
    assert got == {"device": "", "channels": 0, "rate": 0}
