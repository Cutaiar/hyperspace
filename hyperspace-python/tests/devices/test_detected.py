"""Plugged in is on: the units the buses report become the registry's entries,
by the catalog's roles and seats, with this Mac's device settings, and stay for
the run once seen."""

from __future__ import annotations

import pytest

from hyperspace import detected, devices, devicesettings, kinectspec, sources
from hyperspace import devicecatalog as cat
from hyperspace.channelnative import Standing
from hyperspace.detected import Detector, DeviceSet


def _edge():
    return cat.Found(cat.PAD, "DualSense Edge", 0x054C, 0x0DF2)


KINECT = cat.Found(cat.USB, "", kinectspec.USB_VENDOR, kinectspec.USB_CAMERA)
ONE = cat.Found(cat.USB, "", kinectspec.USB_VENDOR, kinectspec.USB_ONE, serial="155853135147")
ADAPTOR = cat.Found(cat.USB, detected.ADAPTOR, kinectspec.USB_VENDOR, kinectspec.USB_ONE_ADAPTOR)


def _detector(home=None, **scans) -> Detector:
    return Detector(home, scans=scans, clock=lambda: 0.0)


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


def test_midi_lists_the_sources_that_are_there_and_no_port_of_our_own_nor_a_sinks():
    hub = sources.Hub()
    names = ["Akai APC40", "Hyperspace Hands", "IAC Bridge Out", "Gone"]
    said = [(n.encode(), Standing(f"midi:{n}", n != "Gone", ())) for n in names]
    hub.take([*said, (b"p", Standing("pads:Edge", True, ()))], [], None)
    scan = detected.midi_scan(hub, lambda: ["iac bridge"])
    assert [f.name for f in scan()] == ["Akai APC40"]
    hub.shut()
    assert scan() == []
    assert detected.sink_ports([{"kind": "bridge", "out": "IAC Bridge"}, {"kind": "midi", "port": "x"}]) \
        == ["IAC Bridge"]


def test_the_set_is_the_meta_controllers_devices_then_the_detected_then_its_analyzers():
    mine = [{"role": "bridge", "kind": "bridge", "enabled": False}]
    held = {"kick": {"source": "blackhole-16ch", "taps": [[1, 1.0]]}}
    d = _detector()
    d.take([_edge(), cat.Found(cat.MIDI, "Akai APC40")])
    entries, problems, _notes = DeviceSet(d, analyzers=lambda: held, outputs=lambda: mine).checked()
    got = _roles(entries)
    assert problems == [] and [e["role"] for e in entries] == [
        "bridge", "edge", "apc40", "blackhole-16ch", "kick"]
    assert got["kick"]["kind"] == "analyzer" and got["edge"]["kind"] == "gamepad"
    assert got["apc40"]["kind"] == "midi" and got["apc40"]["enabled"] is True
    assert got["blackhole-16ch"]["kind"] == "audio-in", "the interface an analyzer taps is listed"


def test_an_analyzer_on_an_engine_source_lists_no_interface():
    held = {"room": {"source": "mic", "taps": [[1, 1.0]]}, "mix": {"source": "audio"}}
    entries = DeviceSet(_detector(), analyzers=lambda: held).checked()[0]
    assert [(e["role"], e["kind"]) for e in entries] == [("room", "analyzer"), ("mix", "analyzer")]


def test_an_analyzer_edit_is_the_meta_controllers_and_the_next_look_relists():
    held = {"kick": {"source": "blackhole-16ch", "taps": [[1, 1.0]]}}
    s = DeviceSet(_detector(), analyzers=lambda: held)
    s.checked()
    assert s.look() is False
    assert s.update("kick", taps=[[2, 1.0]], name="Kick") is True
    assert held["kick"] == {"source": "blackhole-16ch", "taps": [[2, 1.0]], "name": "Kick"}
    assert s.update("blackhole-16ch", taps=[[1, 1.0]]) is False, "an interface is no analyzer"
    assert s.hold({"role": "snare", "kind": "analyzer", "source": "blackhole-16ch",
                    "taps": [[3, 1.0]]}) == "snare" and "snare" in held
    assert s.look() is True
    assert s.remove_many(["kick", "nobody", "kick"]) == ["kick"] and set(held) == {"snare"}
    s.checked()
    assert [e["role"] for e in s.raw] == ["blackhole-16ch", "snare"] and s.is_on("snare")
    assert not s.is_on("kick")


def test_with_no_meta_controller_yet_there_is_nothing_to_edit():
    def none():
        raise AttributeError("meta_state")
    s = DeviceSet(_detector(), analyzers=none)
    assert s.checked()[0] == [] and s.update("kick", name="x") is False
    assert s.remove_many(["kick"]) == []


def test_a_unit_plugged_in_is_listed_by_the_registry_with_no_adopt():
    plugged: list = []
    d = _detector(pads=lambda: list(plugged))
    mine = [{"role": "bridge", "kind": "bridge", "enabled": False}]
    store = DeviceSet(d, outputs=lambda: mine)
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


def test_the_apps_own_are_always_listed_and_settings_turn_any_off_but_what_every_source_comes_by(tmp_path):
    entries, problems, _notes = DeviceSet(_detector(tmp_path), own=detected.OWN).checked()
    got = _roles(entries)
    assert problems == []
    assert {role: (got[role]["kind"], got[role]["enabled"]) for role, *_ in detected.OWN} == {
        "ndi": ("ndi", True), "syphon": ("syphon", True), "camera": ("camera", True),
        "control": ("control", True)}
    for role in ("ndi", "control"):
        devicesettings.keep(tmp_path, role, {"enabled": False, "extra": 1})
    entries, _p, _n = DeviceSet(_detector(tmp_path), own=detected.OWN).checked()
    got = _roles(entries)
    assert got["ndi"]["enabled"] is False and got["control"]["enabled"] is True


def test_the_meta_controllers_own_devices_are_listed_from_it():
    mine = [{"role": "bridge", "kind": "bridge", "enabled": True, "out": "IAC Bridge"},
            {"role": "daw", "kind": "midi-out", "port": "IAC Out"},
            {"role": "room", "kind": "cloud", "file": "clouds/room.npz"}]
    entries, problems, _notes = DeviceSet(_detector(), outputs=lambda: mine).checked()
    got = _roles(entries)
    assert problems == [] and set(got) == {"bridge", "daw", "room"}
    assert got["bridge"]["out"] == "IAC Bridge" and got["bridge"]["enabled"] is True
    assert got["daw"]["kind"] == "midi-out"
    s = DeviceSet(_detector(), outputs=lambda: mine)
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


def test_an_adaptor_with_no_sensor_behind_it_is_said_once_each_time(tmp_path):
    hub = sources.Hub()

    def there(name, is_there=True):
        hub.take([(name.encode(), Standing(name, is_there, ()))], [], None)
    t = [0.0]
    d = Detector(tmp_path, scans={"kinects": detected.kinect_scan(hub)}, clock=lambda: t[0])
    store = DeviceSet(d)
    reg = devices.DeviceRegistry(store.checked()[0], devices.Context(), store=store)

    def look():
        t[0] += detected.LOOK_S
        reg.watch()
    there("kinect2:adaptor")
    look()
    look()
    assert reg.notes.count(detected.ADAPTOR_ALONE) == 1, "said once, not every look"
    there("kinect2:adaptor", False)      # a sensor behind it, or unplugged: nothing to say
    look()
    there("kinect2:adaptor")             # and alone again: said again (the SYSTEM list holds a line once)
    look()
    assert d.notes.count(detected.ADAPTOR_ALONE) == 2
    assert d.take(d.found()) is False, "the adaptor is no unit"
    reg.close()


def test_the_kinects_that_are_listed_are_their_programs_and_which_is_which(tmp_path):
    hub = sources.Hub()
    hub.take([(n.encode(), Standing(n, True, ())) for n in ("kinect:0", "kinect:1", "kinect2:0123", "midi:x")], [], None)
    d = Detector(tmp_path, scans={"kinects": detected.kinect_scan(hub)}, clock=lambda: 0.0)
    assert d.look()
    assert [(e["kind"], e.get("index"), e.get("serial")) for e in d.entries] == [
        ("kinect", 0, None), ("kinect", 1, None), ("kinect2", None, "0123")]


def test_a_kinect_one_plugged_back_with_no_serial_yet_waits_for_its_seat(tmp_path):
    """Right after a replug its serial does not read: it takes no new seat, and
    the next look, with the serial, finds it in its own."""
    d = _detector(tmp_path)
    d.take([ONE])
    unread = cat.Found(cat.USB, "", kinectspec.USB_VENDOR, kinectspec.USB_ONE)
    assert d.take([unread]) is False
    assert [e["role"] for e in d.entries] == ["kinect-one"]
    assert d.take([ONE]) is False and [e["role"] for e in d.entries] == ["kinect-one"]
