# ruff: noqa: F811 — `build` and the rigs are taken from support as each test's fixture argument
"""The schemes, wants and rows the registry hands out, and which desk owns
the bare rows."""

from __future__ import annotations

import json
from types import SimpleNamespace
from types import SimpleNamespace as NS

import pytest
from support.device_inputs import APC, LAUNCH, build, entries, frame  # noqa: F401
from support.midi import note

from hyperspace import apc40, detected, devices, routing, ui
from hyperspace import devicecatalog as cat
from hyperspace.routing import SHIFT_PARAM, Binding
from hyperspace.surface.rows import source_schemes


def test_schemes_wants_and_row_schemes_follow_the_listed_devices_in_order(build):
    ents = entries() + [{"role": "pad", "kind": "gamepad", "enabled": True, "usb": False},
                        {"role": "leap", "kind": "hands", "enabled": False}]
    r = build(ents, plug=())
    assert r.router.schemes() == ("lfo", "env", "seq", "axis", "pair", "touch", "motion",
                                  "hand", "hands")
    assert source_schemes(r.router) == ["lfo", "env", "seq", "axis", "pair", "touch",
                                                   "motion", "hand", "hands"]
    assert r.learn.wants() == ("desk", "pad", "pair", "pair (spring)", "hand:left", "hand:right")
    r.learn.arm("shape.1.bright", "hand:left")             # off, but listed: armable
    with pytest.raises(ValueError, match="no such want"):
        r.learn.arm("shape.1.bright", "wand1")
    assert r.devices.row_schemes() == ("cc", "note", "pitch", "pad", "hat")
    assert set(r.table.row_schemes) >= {"key", "pad", "hat", "cc", "note", "pitch"}
    assert ui.learn_wants(r.learn.wants()) == []
    # a new device that feeds (here a stand-in) is armed by its role
    class Wand(devices.Base):
        kind, schemes, feeds = "wand", ("wand1",), ("wand1",)

    r.devices.devices.append(Wand("wand1"))
    assert r.learn.wants()[-1] == "wand1" and ui.learn_wants(r.learn.wants()) == ["wand1"]
    assert r.router.schemes()[-1] == "wand1"
    r.learn.arm("shape.1.bright", "wand1")
    assert r.learn.accepts("wand1:tilt") and not r.learn.accepts("hand:left.x")
    # a patch row on a scheme no open device publishes is a dormant
    # performer, not dropped, and the page still offers it
    r.table.add(Binding("osc:3", "instances.1.amplitude", "push", 0.5))
    assert r.table.owner("instances.1.amplitude").source == "osc:3"
    assert "osc" in source_schemes(r.router)

    # the built-ins, then each device's feeds in list order, off devices included
    io = SimpleNamespace(on=False, error="", last="", name="", profile=None, bindings=[])
    reg = devices.DeviceRegistry(devices=[
        devices.MidiDevice("apc40", io=io), devices.PadDevice("pad", io=io),
        devices.OffDevice("leap", "hands"), devices.BridgeDevice("bridge", io=io)])
    assert devices.BUILTIN_SCHEMES == ("lfo", "env", "seq")
    assert reg.continuous_schemes() == ("lfo", "env", "seq", "axis", "pair", "touch", "motion",
                                        "hand", "hands", "ext")
    assert reg.schemes() == ("cc", "note", "pitch", "axis", "pair", "pad", "hat", "touch", "motion",
                             "hand", "hands", "ext")
    assert devices.DeviceRegistry([]).continuous_schemes() == ("lfo", "env", "seq")

    # a bridge, on or off, arms no learn
    io = SimpleNamespace(on=False, error="", last="", name="", profile=None, bindings=[])
    reg = devices.DeviceRegistry(devices=[
        devices.BridgeDevice("bridge", io=io), devices.OffDevice("b2", "bridge")])
    assert reg.wants() == ()


def test_the_desk_whose_profile_wrote_the_table_owns_the_bare_rows_and_shift(build, tmp_path):
    r = build(list(reversed(entries())))              # the generic box listed first
    assert r.table.midi_roles == ("apc40", "launch")
    apc, launch = r.devices.get("apc40"), r.devices.get("launch")
    assert apc.io.qualifier == "" and launch.io.qualifier == "launch"
    assert len(launch.io.bindings) == 0 < len(apc.io.bindings)
    push_to(r, LAUNCH, note(apc40.N_SHIFT), note(apc40.N_SHIFT, 0))
    assert r.reg[SHIFT_PARAM].value is False          # the box's note 98 is not SHIFT
    push_to(r, APC, note(apc40.N_SHIFT), note(apc40.N_SHIFT, 0))
    assert r.reg[SHIFT_PARAM].value is True
    only = devices.DeviceRegistry(
        [entries(apc=False)[0]], devices.Context(table=NS(profile="apc40", midi_roles=())))
    assert only.midi_roles() == ("apc40", "launch")   # its only desk: still not the bare rows'

    # alone on the bus, another desk reads none of the APC40's rows and holds no SHIFT
    alone = build([entries(apc=False)[0]], plug=(LAUNCH,))
    assert alone.table.midi_roles == ("apc40", "launch")
    assert alone.devices.get("launch").io.qualifier == "launch"
    assert len(alone.devices.get("launch").io.bindings) == 0
    push_to(alone, LAUNCH, note(apc40.N_SHIFT), note(apc40.N_SHIFT, 0))
    assert alone.reg[SHIFT_PARAM].value is False

    # plugged in before the APC40, a generic box still leaves it the first midi role
    found = detected.Detector(tmp_path, scans={})
    found.take([cat.Found(cat.MIDI, "Launch Control XL"), cat.Found(cat.MIDI, "Akai APC40")])
    listed, _, _ = detected.DeviceSet(found).checked()
    reg = devices.DeviceRegistry(listed, devices.Context())
    assert reg.midi_roles()[0] == "apc40"


def push_to(r, port: str, *msgs) -> None:
    r.bus.ports[port].queue.extend(msgs)
    frame(r)


@pytest.mark.slow
def test_the_factory_bindings_and_every_library_patch_load_quietly_with_two_desks_and_a_pad(build):
    text = routing.FACTORY_FILE.read_text()
    r = build(entries() + [{"role": "pad", "kind": "gamepad", "enabled": True, "usb": False}],
              bindings=text)
    t = r.table
    assert t.notes == [] and t.said == "" and not t.refused and t.error == ""
    assert json.loads(r.path.read_text()) == json.loads(text)       # the rows as they were…
    assert r.path.stat().st_mtime_ns == r.written                   # …never rewritten
    assert all(not b.device for b in t.midi())
    assert len(r.devices.get("apc40").io.bindings) == len(t.midi())
    lib = r.lib
    for name in lib.list("loadable"):
        lib.loaded_patch.load(name)
        frame(r)
        assert lib.loaded_patch.desk_notes == [], name
        assert not lib.is_dirty("loadable"), name
    assert json.loads(r.path.read_text()) == json.loads(text)       # the rows as they were…
    assert r.path.stat().st_mtime_ns == r.written                   # …never rewritten
    assert not r.notes                               # the registry said nothing either
