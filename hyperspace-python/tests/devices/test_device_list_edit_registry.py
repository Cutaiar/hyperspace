# ruff: noqa: F811 — `macs` is a fixture, taken as each test's argument
"""The registry follows an edit of the list: a removed device is closed and gone."""

from devices._13 import Clock, lands, macs  # noqa: F401
from hyperspace import devices
from hyperspace.audio import AudioEngine
from hyperspace.devicelist import DeviceList

X = {"role": "x", "kind": "gamepad", "controller": "any"}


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
