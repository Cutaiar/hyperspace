"""Plugged in is on: the units the buses report become the registry's entries,
by the catalog's roles and seats, with this Mac's device settings, and stay for
the run once seen."""

from __future__ import annotations

import pytest

from hyperspace import detected, devices, devicesettings, kinectspec
from hyperspace import devicecatalog as cat
from hyperspace.detected import Detector, DeviceSet


def _edge():
    return cat.Found(cat.PAD, "DualSense Edge", 0x054C, 0x0DF2)


KINECT = cat.Found(cat.USB, "", kinectspec.USB_VENDOR, kinectspec.USB_CAMERA)
ONE = cat.Found(cat.USB, "", kinectspec.USB_VENDOR, kinectspec.USB_ONE, serial="155853135147")
ADAPTOR = cat.Found(cat.USB, detected.ADAPTOR, kinectspec.USB_VENDOR, kinectspec.USB_ONE_ADAPTOR)


class Rest:
    """A list holding what is not hardware, as `devicelist.DeviceList` answers the registry."""

    def __init__(self, entries):
        self.entries, self.changed, self.closed = list(entries), False, False

    def look(self):
        changed, self.changed = self.changed, False
        return changed

    def checked(self):
        return [dict(e) for e in self.entries], [], []

    def take_renames(self):
        return []

    def close(self):
        self.closed = True


def _detector(home=None, **scans) -> Detector:
    return Detector(home, scans=scans, usb=None, clock=lambda: 0.0)


def _roles(entries) -> dict[str, dict]:
    return {e["role"]: e for e in entries}


def test_each_unit_is_its_catalog_role_and_two_of_a_model_take_seats():
    d = _detector()
    assert d.take([_edge(), _edge(), cat.Found(cat.MIDI, "Akai APC40"),
                   cat.Found(cat.MIDI, "APC40 mkII"), cat.Found(cat.MIDI, "Launch Control XL 2"),
                   cat.Found(cat.PAD, "", 0x2DC8, 0x6101), KINECT,
                   cat.Found(cat.USB, "hub", 0x1234, 0x5678)])
    got = _roles(d.entries)
    assert got["edge"] == {"role": "edge", "kind": "gamepad", "controller": "edge"}
    assert got["edge-2"]["controller"] == "edge", "pads are alike: either takes either"
    assert got["apc40"]["port"] == "Akai APC40" and got["apc40-2"]["port"] == "APC40 mkII"
    assert got["apc40"]["profile"] == "apc40"
    assert got["launch-control-xl-2"]["profile"] == "generic"
    assert got["pad-2dc8-6101"]["controller"] == "2dc8:6101"
    assert got["kinect-360"] == {"role": "kinect-360", "kind": "kinect", "index": 0}
    assert len(got) == 8 - 1, "a USB device no model knows is no device"


def test_a_unit_seen_stays_for_the_run_and_a_port_keeps_its_seat():
    d = _detector()
    d.take([cat.Found(cat.MIDI, "APC40 mkII"), cat.Found(cat.MIDI, "Akai APC40")])
    assert d.take([]) is False and set(_roles(d.entries)) == {"apc40", "apc40-2"}
    d.take([cat.Found(cat.MIDI, "Akai APC40")])          # back alone: the seat it had
    assert _roles(d.entries)["apc40-2"]["port"] == "Akai APC40"
    assert d.take([_edge()]) is True and d.take([_edge()]) is False


def test_a_units_entry_is_its_settings_on_this_mac(tmp_path):
    devicesettings.keep(tmp_path, "kinect-360", {"near": 0.8})
    d = _detector(tmp_path)
    d.take([KINECT, KINECT])
    got = _roles(d.entries)
    assert got["kinect-360"] == {"near": 0.8, "role": "kinect-360", "kind": "kinect", "index": 0}
    assert got["kinect-360-2"]["index"] == 1 and "near" not in got["kinect-360-2"]


def test_a_bus_that_cannot_be_looked_at_is_said_once_and_the_rest_are_listed():
    def broken():
        raise OSError("no MIDI here")
    d = _detector(midi=broken, pads=lambda: [_edge()])
    assert d.look() and set(_roles(d.entries)) == {"edge"}
    d._next = float("-inf")
    d.look()
    assert d.notes == ["devices: the midi bus could not be looked at (OSError: no MIDI here)"]


def test_midi_lists_no_port_of_our_own_nor_a_sinks(monkeypatch):
    from hyperspace import midiports
    names = midiports.PortNames(["Akai APC40", "Hyperspace Hands", "IAC Bridge Out"], [])
    monkeypatch.setattr(midiports, "port_names", lambda *a, **k: names)
    scan = detected.midi_scan(lambda: ["iac bridge"])
    assert [f.name for f in scan()] == ["Akai APC40"]
    assert detected.sink_ports([{"kind": "bridge", "out": "IAC Bridge"}, {"kind": "midi", "port": "x"}]) \
        == ["IAC Bridge"]


def test_the_set_is_the_lists_entries_of_kinds_not_detected_then_the_detected():
    rest = Rest([{"role": "pad", "kind": "gamepad"}, {"role": "apc40", "kind": "midi"},
                 {"role": "bridge", "kind": "bridge", "enabled": False},
                 {"role": "edge", "kind": "analyzer", "source": "audio"}])
    d = _detector()
    d.take([_edge(), cat.Found(cat.MIDI, "Akai APC40")])
    entries, problems, _notes = DeviceSet(rest, d).checked()
    got = _roles(entries)
    assert problems == [] and set(got) == {"bridge", "edge", "apc40"}
    assert got["edge"]["kind"] == "analyzer", "a role the list holds is the list's"
    assert got["apc40"]["kind"] == "midi" and got["apc40"]["enabled"] is True
    s = DeviceSet(rest, d)
    s.close()
    assert rest.closed


def test_a_unit_plugged_in_is_listed_by_the_registry_with_no_adopt():
    plugged: list = []
    d = _detector(pads=lambda: list(plugged))
    store = DeviceSet(Rest([{"role": "bridge", "kind": "bridge", "enabled": False}]), d)
    reg = devices.DeviceRegistry(store.checked()[0], devices.Context(), store=store)
    assert [x.role for x in reg] == ["bridge"]
    plugged.append(_edge())
    d._next = float("-inf")
    assert reg.watch() is True
    assert [x.role for x in reg] == ["bridge", "edge"]
    plugged.clear()                     # unplugged: still listed, its rows resting
    d._next = float("-inf")
    assert reg.watch() is False and reg.get("edge") is not None
    reg.close()


@pytest.mark.parametrize("found, kind", [(_edge(), "gamepad"), (KINECT, "kinect"), (ONE, "kinect2"),
                                         (cat.Found(cat.MIDI, "Akai APC40"), "midi")])
def test_every_detected_kind_is_one_the_set_takes_from_detection(found, kind):
    assert kind in detected.DETECTED
    d = _detector()
    d.take([found])
    assert d.entries[0]["kind"] == kind


def test_the_apps_own_are_always_listed_and_this_macs_settings_turn_one_off(tmp_path):
    rest = Rest([{"role": "cam", "kind": "camera", "enabled": False},
                 {"role": "bridge", "kind": "bridge", "enabled": False}])
    entries, problems, _notes = DeviceSet(rest, _detector(tmp_path), own=detected.OWN).checked()
    got = _roles(entries)
    assert problems == [] and "cam" not in got, "a list's entry of an own kind is not read"
    assert {role: (got[role]["kind"], got[role]["enabled"]) for role, _ in detected.OWN} == {
        "ndi": ("ndi", True), "syphon": ("syphon", True), "camera": ("camera", True),
        "control": ("control", True)}
    devicesettings.keep(tmp_path, "control", {"enabled": False})
    entries, _p, _n = DeviceSet(rest, _detector(tmp_path), own=detected.OWN).checked()
    assert _roles(entries)["control"]["enabled"] is False


def test_a_listed_device_takes_this_macs_options_for_its_role_but_never_a_document(tmp_path):
    devicesettings.keep(tmp_path, devicesettings.LEAP,
                        {"mode": "screentop", "calibration": {"schema": "x"}})
    rest = Rest([{"role": "leap", "kind": "hands", "enabled": False, "mode": "desktop"}])
    entries, problems, _notes = DeviceSet(rest, _detector(tmp_path)).checked()
    (leap,) = entries
    assert problems == [] and leap["mode"] == "screentop" and leap["kind"] == "hands"
    assert "calibration" not in leap or leap["calibration"] != {"schema": "x"}
    assert devicesettings.over(None, {"role": "leap", "mode": "desktop"})["mode"] == "desktop"


def test_the_meta_controllers_own_outputs_are_listed_from_it_and_the_lists_are_not_read():
    rest = Rest([{"role": "bridge", "kind": "bridge", "enabled": False, "out": "Old"},
                 {"role": "phone", "kind": "osc", "port": 9000},
                 {"role": "leap", "kind": "hands", "enabled": False}])
    mine = [{"role": "bridge", "kind": "bridge", "enabled": True, "out": "IAC Bridge"},
            {"role": "daw", "kind": "midi-out", "port": "IAC Out"}]
    entries, problems, _notes = DeviceSet(rest, _detector(), outputs=lambda: mine).checked()
    got = _roles(entries)
    assert problems == [] and set(got) == {"bridge", "daw", "leap"}
    assert got["bridge"]["out"] == "IAC Bridge" and got["bridge"]["enabled"] is True
    assert got["daw"]["kind"] == "midi-out"
    s = DeviceSet(rest, _detector(), outputs=lambda: mine)
    s.checked()
    mine.append({"role": "phone2", "kind": "osc", "port": 9001})
    assert s.look() is True, "a change to them is a change to the list"


def test_an_xbox_one_kinect_is_opened_by_its_serial_and_keeps_its_seat_by_it(tmp_path):
    devicesettings.keep(tmp_path, "kinect-one", {"near": 0.8})
    other = cat.Found(cat.USB, "", kinectspec.USB_VENDOR, kinectspec.USB_ONE_WINDOWS,
                      serial="000222333444")
    d = _detector(tmp_path)
    d.take([ONE])
    assert _roles(d.entries)["kinect-one"] == {"near": 0.8, "role": "kinect-one",
                                               "kind": "kinect2", "serial": "155853135147"}
    d.take([other, ONE])                 # libusb's order moved: the seats did not
    got = _roles(d.entries)
    assert got["kinect-one"]["serial"] == "155853135147"
    assert got["kinect-one-2"]["serial"] == "000222333444"
    # with no serial read, it is told by its place, as libfreenect2's index
    bare = _detector()
    bare.take([cat.Found(cat.USB, "", kinectspec.USB_VENDOR, kinectspec.USB_ONE)])
    assert bare.entries[0]["index"] == 0 and "serial" not in bare.entries[0]


def test_a_kinect2_entry_in_the_list_is_not_read(tmp_path):
    rest = Rest([{"role": "room2", "kind": "kinect2", "near": 1.0}])
    d = _detector(tmp_path)
    d.take([ONE])
    entries, _problems, _notes = DeviceSet(rest, d).checked()
    assert [e["role"] for e in entries] == ["kinect-one"]


def test_an_adaptor_with_no_sensor_behind_it_is_said_once_each_time(tmp_path):
    seen = [ADAPTOR]
    d = Detector(tmp_path, usb=lambda: list(seen), start=False)
    store = DeviceSet(Rest([]), d)
    reg = devices.DeviceRegistry(store.checked()[0], devices.Context(), store=store)
    d.scan_usb()
    reg.watch()
    assert reg.notes.count(detected.ADAPTOR_ALONE) == 1
    d.scan_usb()
    reg.watch()
    assert reg.notes.count(detected.ADAPTOR_ALONE) == 1, "said once, not every look"
    seen.append(ONE)                     # the sensor's power back: nothing to say
    d.scan_usb()
    reg.watch()
    seen.remove(ONE)                     # and gone again: said again (the SYSTEM list holds a line once)
    d.scan_usb()
    reg.watch()
    assert d.notes.count(detected.ADAPTOR_ALONE) == 2
    assert d.take(d.found()) is False, "the adaptor is no unit"
    reg.close()


def test_a_kinect_one_plugged_back_with_no_serial_yet_waits_for_its_seat(tmp_path):
    """Right after a replug its serial does not read: it takes no new seat, and
    the next look, with the serial, finds it in its own."""
    d = _detector(tmp_path)
    d.take([ONE])
    unread = cat.Found(cat.USB, "", kinectspec.USB_VENDOR, kinectspec.USB_ONE)
    assert d.take([unread]) is False
    assert [e["role"] for e in d.entries] == ["kinect-one"]
    assert d.take([ONE]) is False and [e["role"] for e in d.entries] == ["kinect-one"]
