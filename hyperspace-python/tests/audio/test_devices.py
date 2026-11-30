# ruff: noqa: F811 — `fake_sd` is support.audio's fixture, taken as each test's argument
"""The input device list."""

from support.audio import fake_sd  # noqa: F401

from hyperspace import audio as A
from hyperspace.audio import AudioEngine, preselect


def test_the_default_pick_is_the_first_loopback_else_the_first_device():
    assert preselect([{"loopback": False}, {"loopback": True}, {"loopback": True}]) == 1
    assert preselect([{"loopback": False}, {"loopback": False}]) == 0
    assert preselect([]) == 0


def test_devices_are_scanned_once_on_first_use_not_when_the_engine_is_made(fake_sd, monkeypatch):
    a = AudioEngine()
    assert a._devices is None                 # nothing scanned at construction
    assert [d["name"] for d in a.devices] == ["MacBook Pro Microphone", "BlackHole 2ch"]
    assert a.devices[1]["loopback"] and a.devices[1]["index"] == 2
    assert a.device_sel == 1                  # the loopback, by position in `devices`
    fake_sd.devices.append({"name": "USB Interface", "max_input_channels": 2})
    assert len(a.devices) == 2, "the list is read once"

    scans = []
    monkeypatch.setattr(A, "input_devices", lambda: scans.append(1) or [])
    a = AudioEngine()
    a.rescan()                                # app.main's startup call
    assert scans == [1]


def test_a_rescan_keeps_the_selected_device_by_name(fake_sd):
    a = AudioEngine()
    assert a.devices
    a.device_sel = 0                          # the built-in mic
    fake_sd.devices.insert(0, {"name": "USB Interface", "max_input_channels": 2})
    new = a.rescan()
    assert [d["name"] for d in new] == ["USB Interface", "MacBook Pro Microphone", "BlackHole 2ch"]
    assert new[a.device_sel]["name"] == "MacBook Pro Microphone"
    fake_sd.devices[:] = [{"name": "Something else", "max_input_channels": 1}]
    a.rescan()
    assert a.device_sel == 0, "a vanished device falls back to the heuristic"


def test_a_failed_scan_is_an_error_and_a_good_rescan_clears_it(monkeypatch):
    def boom():
        raise OSError("PortAudio not initialised")

    monkeypatch.setattr(A, "input_devices", boom)
    a = AudioEngine()
    assert a.devices == [] and "PortAudio" in a.error and a.device_sel == 0
    monkeypatch.setattr(A, "input_devices", lambda: [{"index": 3, "name": "USB", "loopback": False}])
    assert [d["name"] for d in a.rescan()] == ["USB"] and a.error == ""
