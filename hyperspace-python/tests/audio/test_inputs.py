# ruff: noqa: F811 — `fake_sd` is support.audio's fixture, taken as each test's argument
"""This Mac's audio inputs (`inputs.Inputs`): the file, seeded once and written off the
calling thread; each input a bus under its name, its gain applied before any analyzer;
lost and found again; the names it may not take; its gain a shared meta param."""

import json
import threading

import numpy as np
import pytest
from support.audio import FakeStream, fake_sd  # noqa: F401

from hyperspace import audio as A
from hyperspace import inputs as I
from hyperspace.audio import AudioEngine
from hyperspace.control import Control
from hyperspace.inputs import FILE, Inputs
from hyperspace.params import build_meta, is_shared_meta_id, part_of

SIXTEEN = {"name": "BlackHole 16ch", "max_input_channels": 16, "default_samplerate": 44_100.0}


@pytest.fixture
def default_mic(monkeypatch):
    monkeypatch.setattr(A, "default_input", lambda: "MacBook Pro Microphone")


def _write(home, inputs: dict) -> None:
    (home / FILE).write_text(json.dumps({"schema": I.SCHEMA, "inputs": inputs}))


def _load(home, **kw) -> tuple[AudioEngine, Inputs]:
    eng = AudioEngine()
    return eng, Inputs.load(eng, home, **kw)


def test_a_first_launch_seeds_one_input_on_the_default_device_and_writes_it_once(
        fake_sd, default_mic, tmp_path):
    _eng, ins = _load(tmp_path)
    assert list(ins.inputs) == ["in"] and ins.inputs["in"].device == "MacBook Pro Microphone"
    ins.sync()
    doc = json.loads((tmp_path / FILE).read_text())
    assert doc == {"schema": "inputs/1",
                   "inputs": {"in": {"device": "MacBook Pro Microphone", "gain": 1.0}}}
    _write(tmp_path, {"room": {"device": "BlackHole", "gain": 0.5}})
    _eng, again = _load(tmp_path)
    assert list(again.inputs) == ["room"] and again.inputs["room"].gain == 0.5
    again.sync()
    assert "room" in (tmp_path / FILE).read_text(), "a file that reads is never seeded over"


def test_writes_happen_on_a_worker_not_the_calling_thread(fake_sd, default_mic, tmp_path,
                                                           monkeypatch):
    seen = []
    real = I._put
    monkeypatch.setattr(I, "_put", lambda path, text: (seen.append(threading.current_thread()),
                                                       real(path, text)))
    _eng, ins = _load(tmp_path)
    ins.set_gain("in", 2.0)
    ins.rename("in", "room")
    ins.sync()
    assert seen and threading.main_thread() not in seen
    assert json.loads((tmp_path / FILE).read_text())["inputs"] == {
        "room": {"device": "MacBook Pro Microphone", "gain": 2.0}}


def test_a_file_that_wont_read_is_not_written_over_and_opens_nothing(fake_sd, tmp_path):
    (tmp_path / FILE).write_text("{ half a file")
    _eng, ins = _load(tmp_path)
    ins.add("BlackHole")
    ins.poll(0.0)
    ins.sync()
    assert (tmp_path / FILE).read_text() == "{ half a file"
    assert "could not" in ins.said or "not an inputs file" in ins.said
    assert not FakeStream.opened


def test_an_input_opens_every_channel_into_a_bus_under_its_name_at_the_devices_rate(
        fake_sd, tmp_path):
    fake_sd.devices.append(dict(SIXTEEN))
    _write(tmp_path, {"bh": {"device": "blackhole 16", "gain": 1.0}})
    eng, ins = _load(tmp_path)
    ins.poll(0.0)
    s = FakeStream.opened[-1]
    assert (s.channels, s.samplerate, s.device) == (16, 44_100.0, 3)
    assert eng.buses["bh"] is ins.inputs["bh"].bus and ins.inputs["bh"].status == "connected"
    assert ins.inputs["bh"].last.startswith("BlackHole 16ch  ·  16 ch")


def test_the_gain_is_on_the_samples_before_any_analyzer_hears_them(fake_sd, tmp_path):
    fake_sd.devices.append(dict(SIXTEEN))
    _write(tmp_path, {"bh": {"device": "BlackHole 16ch", "gain": 2.0}})
    eng, ins = _load(tmp_path)
    ins.poll(0.0)
    lst = eng.add_analyzer("kick", "bh", [[13, 1.0]])
    block = np.zeros((480, 16))
    block[:, 12] = 0.25
    FakeStream.opened[-1].callback(block, 480, None, None)
    eng.step(1 / 60)
    assert np.allclose(eng.blocks["bh"][:, 12], 0.5) and lst.live
    ins.set_gain("bh", 0.5)
    FakeStream.opened[-1].callback(block, 480, None, None)
    eng.step(1 / 60)
    assert np.allclose(eng.blocks["bh"][:, 12], 0.125)


def test_an_input_whose_device_is_missing_is_lost_says_why_and_opens_when_it_comes(
        fake_sd, tmp_path):
    _write(tmp_path, {"bh": {"device": "BlackHole 16ch", "gain": 1.0}})
    eng, ins = _load(tmp_path)
    ins.poll(0.0)
    inp = ins.inputs["bh"]
    assert inp.status == "lost" and inp.last == "waiting for BlackHole 16ch" and "bh" not in eng.buses
    fake_sd.devices.append(dict(SIXTEEN))
    ins.poll(0.5)
    assert inp.status == "lost", "not before its retry is due"
    ins.poll(0.5 + I.RETRY_S)
    assert inp.status == "connected" and "bh" in eng.buses
    FakeStream.opened[-1].active = False          # unplugged under it
    ins.poll(10.0)
    assert inp.status == "lost" and inp.last == "BlackHole 16ch went away"
    assert "bh" not in eng.buses


@pytest.mark.parametrize("name", ["mic", "file", "mix", "audio"])
def test_an_engine_sources_name_is_never_an_inputs(fake_sd, tmp_path, name):
    fake_sd.devices.append(dict(SIXTEEN))
    _write(tmp_path, {name: {"device": "BlackHole 16ch", "gain": 1.0}})
    eng, ins = _load(tmp_path)
    ins.poll(0.0)
    assert not FakeStream.opened and "engine's own sources" in ins.inputs[name].last
    ins2 = Inputs(eng)
    ins2.add("BlackHole 16ch")
    assert "engine's own sources" in ins2.rename("in", name)


def test_names_refused_by_shape_and_by_another_input(fake_sd):
    ins = Inputs(AudioEngine())
    ins.add("a")
    ins.add("b")
    assert ins.rename("in", "in-2") == "there is already an input called 'in-2'"
    for bad in ("", "a.b", "a@b", "a:b", "a b"):
        assert ins.rename("in", bad) is not None
    assert ins.rename("in", "room") is None and list(ins.inputs) == ["room", "in-2"]


def test_an_input_named_as_an_audio_in_role_in_the_device_list_is_not_opened(fake_sd, tmp_path):
    fake_sd.devices.append(dict(SIXTEEN))
    roles = {"scarlett"}
    _write(tmp_path, {"scarlett": {"device": "BlackHole 16ch", "gain": 1.0}})
    eng, ins = _load(tmp_path, taken=lambda: roles)
    ins.poll(0.0)
    assert not FakeStream.opened and "audio-in device's role" in ins.inputs["scarlett"].last
    roles.add("in")
    other = ins.add("BlackHole 16ch")
    assert other == "in-2", "a new input takes no role's name"
    assert "audio-in device's role" in ins.rename(other, "in")
    ins.remove(other)
    roles.discard("in")
    roles.clear()                                 # the role left the list
    ins.poll(1.0)
    assert ins.inputs["scarlett"].status == "connected" and "scarlett" in eng.buses
    roles.add("scarlett")                         # …and came back: the role wins
    ins.poll(2.0)
    assert ins.inputs["scarlett"].status == "lost" and "scarlett" not in eng.buses


def test_rename_moves_the_open_bus_and_remove_closes_it(fake_sd, tmp_path):
    fake_sd.devices.append(dict(SIXTEEN))
    _write(tmp_path, {"bh": {"device": "BlackHole 16ch", "gain": 1.0}})
    eng, ins = _load(tmp_path)
    ins.poll(0.0)
    first = FakeStream.opened[-1]
    assert ins.rename("bh", "room") is None
    assert first.closed and "bh" not in eng.buses
    ins.poll(0.0)
    assert "room" in eng.buses
    assert ins.remove("room") and FakeStream.opened[-1].closed and "room" not in eng.buses


def test_a_new_device_picked_reopens_on_the_next_poll(fake_sd, tmp_path):
    fake_sd.devices.append(dict(SIXTEEN))
    _write(tmp_path, {"in": {"device": "MacBook Pro Microphone", "gain": 1.0}})
    eng, ins = _load(tmp_path)
    ins.poll(0.0)
    assert eng.buses["in"].channels == 1
    ins.set_device("in", "BlackHole 16ch")
    assert "in" not in eng.buses
    ins.poll(0.0)
    assert eng.buses["in"].channels == 16


def test_the_gain_is_a_shared_meta_param_rebuilt_with_the_inputs(fake_sd, tmp_path):
    fake_sd.devices.append(dict(SIXTEEN))
    _write(tmp_path, {"bh": {"device": "BlackHole 16ch", "gain": 1.0}})
    eng, ins = _load(tmp_path)
    ins.poll(0.0)
    r = build_meta(Control(eng), eng)
    p = r["input.bh.gain"]
    assert part_of(p) == "shared_meta" and is_shared_meta_id("input.bh.gain") and p.persist
    p.set(2.0)
    assert ins.inputs["bh"].gain == 2.0 and eng.buses["bh"].gain == 2.0
    assert r.snapshot(part="shared_meta")["input.bh.gain"] == 2.0
    ins.rename("bh", "room")
    assert "input.bh.gain" not in r and r["input.room.gain"].get() == 2.0
    ins.add("BlackHole 16ch")
    assert "input.in.gain" in r
    ins.remove("in")
    assert "input.in.gain" not in r


def test_an_analyzer_device_may_name_an_input_as_its_source(fake_sd, tmp_path):
    from hyperspace.devices import AnalyzerDevice, Context, make

    fake_sd.devices.append(dict(SIXTEEN))
    _write(tmp_path, {"in": {"device": "BlackHole 16ch", "gain": 1.0}})
    eng, ins = _load(tmp_path)
    ins.poll(0.0)
    d = make({"role": "hats", "kind": "analyzer", "source": "in", "taps": [15, 16]},
             Context(audio=eng))
    assert isinstance(d, AnalyzerDevice)
    d.open()
    FakeStream.opened[-1].callback(np.zeros((480, 16)), 480, None, None)
    eng.step(1 / 60)
    assert d.status == "connected" and "in:15" in d.last


def test_close_closes_every_stream(fake_sd, tmp_path):
    fake_sd.devices.append(dict(SIXTEEN))
    _write(tmp_path, {"a": {"device": "BlackHole 16ch", "gain": 1.0},
                      "b": {"device": "Microphone", "gain": 1.0}})
    eng, ins = _load(tmp_path)
    ins.poll(0.0)
    ins.close()
    assert len(FakeStream.opened) == 2 and all(s.closed for s in FakeStream.opened)
    assert not eng.buses


def test_tone_refuses_the_live_rigs_channels_unless_asked():
    from tools import tone

    assert tone.parse_ch("13=220") == (13, 220.0)
    assert tone.refusal([(13, 220.0), (15, 3000.0)], False) is None
    assert "below 13" in tone.refusal([(12, 220.0)], False)
    assert tone.refusal([(1, 220.0)], True) is None
    sig = tone.signal([(13, 220.0), (15, 3000.0)], 0.1, 48_000.0, 16)
    assert sig.shape == (4800, 16) and not sig[:, [c for c in range(16) if c not in (12, 14)]].any()
    assert np.abs(sig[:, 12]).max() == pytest.approx(tone.LEVEL, rel=0.01)


def test_the_gain_is_this_macs_and_no_install_saves_or_lands_it(fake_sd, tmp_path):
    from hyperspace.library import Library
    from hyperspace.params import build_registry
    from hyperspace.view import ViewState

    fake_sd.devices.append(dict(SIXTEEN))
    home = tmp_path / "home"
    home.mkdir()
    _write(home, {"in": {"device": "BlackHole 16ch", "gain": 1.0}})
    eng, ins = _load(home)
    lib = Library(tmp_path / "lib", period=0.0)
    reg = build_registry(ViewState(), Control(eng), eng, lib.install)
    lib.attach(reg)
    reg["input.in.gain"].set(2.0)
    lib.install.save("rig")
    path = tmp_path / "lib" / "installs" / "rig.json"
    doc = json.loads(path.read_text())
    assert not [pid for pid in doc["tuning"] if pid.startswith("input.")]
    reg["input.in.gain"].set(0.5)
    assert not lib.install.is_dirty(), "this Mac's gain is no change to the install"
    doc["tuning"]["input.in.gain"] = 4.0           # another Mac's, or an older build's
    path.write_text(json.dumps(doc))
    lib.install.load("rig")
    assert ins.inputs["in"].gain == 0.5 and reg["input.in.gain"].value == 0.5
    assert "input.in.gain" not in lib.install.session
    ins.sync()
    assert json.loads((home / FILE).read_text())["inputs"]["in"]["gain"] == 0.5
