# ruff: noqa: F811 — `fake_sd` and `macs` are fixtures, taken as each test's argument
"""The registry follows an edit of the list: a removed device is closed and gone, a changed
analyzer is opened again with its new entry, and an analyzer outlives its interface."""

import numpy as np
from support.audio import FakeStream, fake_sd  # noqa: F401

from devices._13 import Clock, lands, macs  # noqa: F401
from hyperspace import devices
from hyperspace.audio import AudioEngine
from hyperspace.devicelist import DeviceList

SCARLETT = {"name": "Focusrite Scarlett 18i20", "max_input_channels": 18}
BOARD = {"role": "scarlett", "kind": "audio-in", "device": "Scarlett 18i20", "channels": 0}
KICK = {"role": "kick", "kind": "analyzer", "source": "scarlett", "taps": [[1, 1.0]], "name": ""}
X = {"role": "x", "kind": "analyzer", "source": "mic", "taps": [[1, 1.0]], "name": ""}


def rig(macs, raw):
    root, home, _ = macs
    lands(root, raw)
    eng = AudioEngine()
    store = DeviceList(root, home, seed=raw, clock=Clock())
    store.sync()
    reg = devices.DeviceRegistry(store.checked()[0], devices.Context(audio=eng), store=store)
    reg.open_all()
    return eng, store, reg


def by_role(reg):
    return {d.role: d for d in reg}


def test_a_removed_entry_closes_its_device_and_leaves_the_registry(macs):
    _, store, reg = rig(macs, [X])
    closed = []
    dev = by_role(reg)["x"]
    real = dev.close
    dev.close = lambda: (closed.append("x"), real())[1]
    assert store.remove("x")
    store.sync()
    assert reg.watch() is True
    assert "x" not in by_role(reg)
    assert closed == ["x"]


def test_an_updated_analyzer_is_opened_again_with_its_new_entry(macs):
    eng, store, reg = rig(macs, [X])
    before = by_role(reg)["x"]
    assert store.update("x", taps=[[2, 0.5]], name="vox")
    store.sync()
    assert reg.watch() is True
    after = by_role(reg)["x"]
    assert after is not before
    lst = eng.analyzer("x")
    assert lst.taps == [(2, 0.5)] and lst.name == "vox"


def test_removing_an_analyzer_drops_its_listener_from_the_engine(macs):
    eng, store, reg = rig(macs, [X])
    assert eng.analyzer("x") is not None
    store.remove("x")
    store.sync()
    assert reg.watch() is True
    assert eng.analyzer("x") is None


def test_removing_an_interface_keeps_the_engines_buses_and_its_analyzer_goes_lost(macs, fake_sd):
    fake_sd.devices.append(dict(SCARLETT))
    eng, store, reg = rig(macs, [BOARD, KICK])
    FakeStream.opened[-1].push(np.ones((32, 18)))
    eng.step(1 / 60)
    assert by_role(reg)["kick"].status == "connected"
    buses = dict(eng.buses)
    assert store.remove("scarlett")
    store.sync()
    assert reg.watch() is True
    assert "scarlett" not in by_role(reg) and "kick" in by_role(reg)
    assert "scarlett" not in eng.buses and set(eng.buses) == set(buses) - {"scarlett"}
    eng.step(1 / 60)
    assert by_role(reg)["kick"].status == "lost"
