# ruff: noqa: F811 — `build` and the rigs are taken from support as each test's fixture argument
"""Each `[[devices]]` entry is one device, and the list changing while the
app runs adds, removes and reopens only what changed."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
from types import SimpleNamespace as NS

import pytest
from support.analyzer import engine
from support.device_inputs import LAUNCH, ScriptedPad, build, entries, frame  # noqa: F401
from support.devicelist import toml
from support.midi import cc

import hyperspace.gamepad as gp
from hyperspace import apc40, config, devices, osc, routing
from hyperspace.devicelist import FILE, SCHEMA, DeviceList
from hyperspace.routing import Binding
from hyperspace.surface import status
from hyperspace.surface.rows import offered_sources, source_schemes

APC = "Akai APC40"
REAL_PAD = gp.Pad
LIST = [{"role": "pad", "kind": "gamepad", "controller": "any"},
        {"role": "apc40", "kind": "midi", "port": "APC40"},
        {"role": "p2", "kind": "gamepad", "controller": "edge", "light": "#ff0000"}]
FUZZ = [{"role": 3, "kind": "gamepad"}, {"role": ["x"], "kind": []}, {"kind": "midi"}, {},
        {"role": "a", "kind": "gamepad", "controller": 5, "light": [], "player": "x", "joystick": {}, "tape": 1},
        {"role": "b", "kind": "midi", "port": 5, "profile": {}}, {"role": "c", "kind": "hands", "map": 3, "out": 9},
        {"role": "d", "kind": "bridge", "send": 7}, {"role": "e", "kind": "nonesuch", "enabled": "yes"},
        {"role": "f", "kind": "midi-out", "port": [], "carries": 1}, {"role": "x" * 5000, "kind": "osc"}]


@pytest.fixture()
def macs(tmp_path):
    """The library, and two homes."""
    root, one, two = tmp_path / "Drive", tmp_path / "one", tmp_path / "two"
    for d in (root, one, two):
        d.mkdir()
    return root, one, two


def lands(root, raw) -> None:
    """Drive puts a list in the folder, from the other Mac."""
    (root / FILE).write_text(json.dumps({"schema": SCHEMA, "devices": raw}))


def _write(path: Path, text: str, bump: float) -> None:
    path.write_text(text)
    os.utime(path, (bump, bump))


def push(r, port: str, *msgs) -> None:
    r.bus.ports[port].queue.extend(msgs)
    frame(r)


def test_each_entry_becomes_exactly_one_device_by_its_kind():
    for kind, cls in devices.KINDS.items():
        d = devices.make({"role": "r", "kind": kind, "enabled": True})
        assert isinstance(d, cls) and d.role == "r" and d.kind == kind
        assert isinstance(d, devices.Device)                 # the protocol, structurally
        assert d.status == "lost" and d.last == ""
    assert devices.make({"role": "r", "kind": "midi"}).sources == ()      # (no adapter yet)
    off = devices.make({"role": "r", "kind": "midi", "enabled": False})
    assert isinstance(off, devices.OffDevice) and off.status == "off" and off.kind == "midi"
    assert off.schemes == devices.MidiDevice.schemes and off.feeds == ()   # off, still its kind's
    odd = devices.make({"role": "r", "kind": "wand", "enabled": True})
    assert isinstance(odd, devices.UnknownDevice) and odd.status == "error: unknown kind 'wand'"
    # an unknown kind on the registry: said once, never opened
    notes: list[str] = []
    reg = devices.DeviceRegistry([{"role": "w", "kind": "wand", "enabled": True}], notes=notes)
    reg.open_all()
    for _ in range(3):
        reg.poll(1 / 60, 0.0, router=object())
    assert notes == ["config: [[devices]] w: unknown kind 'wand' — not opened"]
    assert reg.get("w").status == "error: unknown kind 'wand'"


def test_a_role_listed_twice_or_a_second_feeder_of_a_scheme_is_refused_naming_both(monkeypatch):
    made = devices.make_all([
        {"role": "pad", "kind": "gamepad", "enabled": True},
        {"role": "pad", "kind": "gamepad", "enabled": True},
        {"role": "p2", "kind": "gamepad", "enabled": True, "joystick": 1, "usb": False}])
    assert isinstance(made[0], devices.PadDevice)
    assert isinstance(made[1], devices.RefusedDevice)
    assert made[1].status == "error: role 'pad' is listed twice — not opened"
    p2 = made[2]
    assert p2.joystick == 1 and p2.qualifier == "p2"
    p2.open()
    try:
        assert p2.io.joystick == 1 and p2.io.claims.pinned == {1: p2.io}
        assert p2.last == "waiting for joystick 1"
    finally:
        p2.close()

    entries_ = [
        {"role": "pad", "kind": "gamepad", "enabled": True},
        {"role": "pad2", "kind": "gamepad", "enabled": True},
        {"role": "leap", "kind": "hands", "enabled": True},
        {"role": "leap2", "kind": "hands", "enabled": True},
        {"role": "leap3", "kind": "hands", "enabled": False},
        {"role": "apc40", "kind": "midi", "enabled": True},
        {"role": "launchpad", "kind": "midi", "enabled": True},
    ]
    notes: list[str] = []
    reg = devices.DeviceRegistry(entries_, devices.Context(hand_settings=None), notes=notes)
    pad2, leap2, leap3, lp = (reg.get(r) for r in ("pad2", "leap2", "leap3", "launchpad"))
    assert isinstance(pad2, devices.PadDevice) and pad2.qualifier == "pad2"
    assert isinstance(leap2, devices.RefusedDevice)
    assert leap2.status == "error: feeds 'hand', which leap already feeds — not opened"
    assert isinstance(lp, devices.MidiDevice) and lp.status == "lost"    # a second desk: fine
    assert isinstance(leap3, devices.OffDevice) and leap3.status == "off"   # off claims nothing
    for cls in (devices.PadDevice, devices.MidiDevice):
        monkeypatch.setattr(cls, "open", lambda self: None)      # no port, no pad asked for
    monkeypatch.setattr(devices.HandsDevice, "open", lambda self: None)
    reg.open_all()
    for _ in range(3):
        reg.poll(1 / 60, 0.0, router=object())
    assert leap2.io is None
    assert [n for n in notes if "leap2" in n] == [
        "config: [[devices]] leap2: feeds 'hand', which leap already feeds — not opened"]
    assert not any("launchpad" in n or "pad2" in n for n in notes)
    assert [r for r, _, st, _, _ in reg.lines() if r in ("apc40", "launchpad")] == [
        "apc40", "launchpad"]                               # both desks on the SYSTEM page
    assert reg.schemes() == ("axis", "pair", "pad", "hat", "touch", "motion",
                             "axis@pad2", "pair@pad2", "pad@pad2", "hat@pad2", "touch@pad2",
                             "motion@pad2",
                             "hand", "hands", "cc", "note", "pitch")
    # the first hands device leaves the list: leap2 is no longer refused and opens
    monkeypatch.undo()
    monkeypatch.setattr(devices.PadDevice, "open", lambda self: None)
    monkeypatch.setattr(devices.HandsDevice, "open", lambda self: None)
    reg.apply([e for e in entries_ if e["role"] != "leap"])
    leap2 = reg.get("leap2")
    assert isinstance(leap2, devices.HandsDevice)
    assert "devices: leap removed" in notes and "devices: leap2 changed — reopened" in notes
    reg.close()

    # an OSC role is its scheme: one on a fed scheme is refused, an off one still lists it
    osc_entries = [{"role": "axis", "kind": "gamepad", "enabled": True},
                   {"role": "axis2", "kind": "osc", "enabled": True}]
    assert isinstance(devices.make_all(osc_entries)[1], osc.OscDevice)
    osc_entries = [{"role": "pad", "kind": "gamepad", "enabled": True},
                   {"role": "axis", "kind": "osc", "enabled": True}]
    refused = devices.make_all(osc_entries)[1]
    assert isinstance(refused, devices.RefusedDevice)
    assert refused.status == "error: feeds 'axis', which pad already feeds — not opened"
    off = devices.DeviceRegistry([{"role": "phone", "kind": "osc", "enabled": False,
                                   "hits": ["/hit"]}])
    assert off.continuous_schemes() == ("lfo", "env", "seq", "phone")
    assert off.row_schemes() == ("phone",) and off.wants() == ("phone",)
    no_hits = devices.DeviceRegistry([{"role": "phone", "kind": "osc", "enabled": True}])
    assert no_hits.row_schemes() == ()               # no hits: a button row on it is refused


def test_two_desks_open_each_with_its_profile_and_its_own_rows(build):
    r = build(entries())
    apc, launch = r.devices.get("apc40"), r.devices.get("launch")
    assert r.table.midi_roles == ("apc40", "launch")
    assert apc.status == "connected" and launch.status == "connected"
    assert apc.io.profile is apc40 and launch.io.profile.__name__ == "hyperspace.generic"
    assert apc.io.qualifier == "" and launch.io.qualifier == "launch"
    assert apc.layers == ("preset", "global") and launch.layers == ("preset",)
    out_apc, out_launch = r.bus.ports[APC].sent, r.bus.ports[LAUNCH].sent
    assert out_apc[0].type == "sysex" and len(out_apc) > 50       # mode, then the whole desk
    assert out_launch == []                                        # a generic desk: nothing
    assert len(launch.io.bindings) == 0 < len(apc.io.bindings)     # no factory rows of its own
    assert len(apc.sources) == len(apc40.LAYOUT) and launch.sources == ()
    lines = status.device_lines(r.devices)
    assert lines[0].startswith("apc40  ·  midi  ·  connected  ·  ")
    assert lines[1].startswith("launch  ·  midi  ·  connected  ·  0 sources  ·  Launch Control XL")
    # the APC40's MASTER still dims through its invariant row, the
    # generic desk's CC 14 does nothing (no row of its own)
    dim = r.reg["output.dim"]
    push(r, LAUNCH, cc(apc40.CC_MASTER, 0))
    assert dim.value == pytest.approx(1.0)
    r.devices.close()
    assert r.bus.ports[LAUNCH].sent == []                          # not even a leave
    assert r.bus.ports[APC].sent[-1].type == "sysex"               # the APC40's leave


@pytest.mark.slow
def test_a_second_pad_publishes_under_its_qualifier_instead_of_colliding(monkeypatch, build):
    monkeypatch.setattr(gp, "Pad", REAL_PAD)         # `build` scripts the pad; the first half reads real ones
    pad_entries = [{"role": "pad", "kind": "gamepad", "enabled": True, "usb": False},
                   {"role": "p2", "kind": "gamepad", "enabled": True, "usb": False}]
    notes: list[str] = []
    table = SimpleNamespace(midi_roles=(), primaries={})
    reg = devices.DeviceRegistry(pad_entries, devices.Context(table=table), notes=notes)
    one, two = reg.get("pad"), reg.get("p2")
    assert isinstance(one, devices.PadDevice) and isinstance(two, devices.PadDevice)
    assert (one.qualifier, two.qualifier) == ("", "p2")
    assert one.schemes == ("axis", "pair", "pad", "hat", "touch", "motion")
    assert two.schemes == ("axis@p2", "pair@p2", "pad@p2", "hat@p2", "touch@p2", "motion@p2")
    assert two.feeds == ("axis@p2", "pair@p2", "touch@p2", "motion@p2")
    assert two.rows == ("pad@p2", "hat@p2")
    assert [p.address for p in one.sources][:2] == ["axis:LX", "axis:LY"]
    assert [p.address for p in two.sources][:2] == ["axis@p2:LX", "axis@p2:LY"]
    assert "pad@p2:S" in [p.address for p in two.sources]
    assert "hat@p2:N" in [p.address for p in two.sources]
    assert reg.schemes() == ("axis", "pair", "pad", "hat", "touch", "motion",
                             "axis@p2", "pair@p2", "pad@p2", "hat@p2", "touch@p2", "motion@p2")
    assert reg.continuous_schemes() == ("lfo", "env", "seq", "axis", "pair", "touch", "motion",
                                        "axis@p2", "pair@p2", "touch@p2", "motion@p2")
    assert reg.row_schemes() == ("pad", "hat", "pad@p2", "hat@p2")
    # Learn pad (whichever pad moves) and "Learn p2" (that pad only)
    assert reg.wants() == ("pad", "pair", "pair (spring)", "p2")
    assert one.wants == ("pad", "pair", "pair (spring)")
    assert two.wants == ("pad", "pair", "pair (spring)", "p2")
    assert reg.primaries() == {"axis": "pad", "pair": "pad", "pad": "pad", "hat": "pad",
                               "touch": "pad", "motion": "pad"}
    assert table.primaries == reg.primaries()               # the table is told
    # two joysticks: each pad reads its own, and its line says which
    present = {0, 1}
    monkeypatch.setattr(gp.glfw, "joystick_present", lambda j: j in present)
    monkeypatch.setattr(gp.glfw, "get_joystick_buttons", lambda j: ([0] * 16, 16))
    monkeypatch.setattr(gp.glfw, "get_joystick_hats", lambda j: ([0], 1))
    monkeypatch.setattr(gp.glfw, "get_joystick_axes",
                        lambda j: ([0.0, 0.0, 0.0, 0.0, -1.0, -1.0], 6))
    reg.open_all()
    reg.poll(1 / 60, 0.0)
    assert status.device_lines(reg) == [
        "pad  ·  gamepad  ·  connected  ·  27 sources  ·  glfw 0",
        "p2  ·  gamepad  ·  connected  ·  27 sources  ·  glfw 1"]
    assert one.io.claims is two.io.claims                   # one shared set of taken joysticks
    present.discard(0)
    reg.poll(1 / 60, 0.0)
    assert [st for _, _, st, _, _ in reg.lines()] == ["lost", "connected"]
    # the first pad leaves: p2 is the primary now, its rows bare
    reg.apply(pad_entries[1:])
    two = reg.get("p2")
    assert two.qualifier == "" and two.schemes == ("axis", "pair", "pad", "hat", "touch", "motion")
    assert "devices: p2 changed — reopened" in notes
    assert two.wants == ("pad", "pair", "pair (spring)") and reg.wants() == two.wants
    reg.close()

    d = devices.PadDevice("p2")
    d.qualify("p2")
    assert "pair@p2" in d.schemes and "pair@p2" in d.feeds
    assert any(p.address == "pair@p2:hat.N/hat.S" for p in d.sources)

    # a pre-run bindings.json means the first pad with two pads listed
    monkeypatch.setattr(gp, "Pad", ScriptedPad)
    text = routing.FACTORY_FILE.read_text()
    pads = [{"role": "pad", "kind": "gamepad", "enabled": True, "usb": False},
            {"role": "p2", "kind": "gamepad", "enabled": True, "usb": False}]
    r = build(entries() + pads, bindings=text)
    t = r.table
    assert t.notes == [] and t.said == "" and not t.refused and t.error == ""
    rows = t.of("pad", "hat")
    assert rows and all(not b.device and t.role_of(b) == "pad" for b in rows)
    lib = r.lib
    for name in lib.list("loadable"):
        lib.loaded_patch.load(name)
        frame(r)
        assert not lib.is_dirty("loadable"), name
    one, two = r.devices.get("pad").io, r.devices.get("p2").io
    faces = r.reg["shape.1.faces"].value                    # pad:S's
    one.frame()
    two.frame()
    frame(r)
    two.frame(held={gp.A})
    frame(r)
    assert r.reg["shape.1.faces"].value == faces            # the second pad's A: none of the file's
    one.frame(held={gp.A})
    frame(r)
    assert r.reg["shape.1.faces"].value != faces            # the primary's A: the file's row
    # ROUTING's combo offers the second pad's axes under its role, after
    # the primary's (no page change: the registry's feeds, the pad's labels)
    assert source_schemes(r.router) == ["lfo", "env", "seq", "axis", "pair", "touch",
                                                   "motion", "axis@p2", "pair@p2", "touch@p2",
                                                   "motion@p2"]
    audio, _ = engine()
    offered = dict(offered_sources(NS(_audio=lambda deck: audio), None, r.router, r.table))
    assert offered["axis@p2:LX"] == "axis@p2 left stick X"
    assert offered["axis:LX"] == "axis left stick X"
    # a route on a pad this environment does not list still shows its source
    r.table.add(Binding("axis@p3:RT", "instances.1.amplitude", "position", 1.0))
    assert "axis@p3" in source_schemes(r.router)
    assert r.path.read_text() == text                    # never rewritten
    assert not r.notes


def test_a_meta_hit_row_waits_dormant_while_its_device_is_not_listed(tmp_path):
    path = tmp_path / "bindings.json"
    table = routing.Bindings.load(path)
    on = Binding("phone:hit", "shape.1.points", "toggle")
    off = Binding("phone:pad", "shape.1.lines", "fire", enabled=False)
    table.bindings += [on, off]
    table.write()
    again = routing.Bindings.load(path)
    rows = {(b.source, b.target, b.op, b.enabled) for b in again.bindings
            if b.source.startswith("phone:")}
    assert rows == {("phone:hit", "shape.1.points", "toggle", True),
                    ("phone:pad", "shape.1.lines", "fire", False)}
    again.write()
    assert "phone:hit" in path.read_text() and "phone:pad" in path.read_text()
    (row,) = [b for b in again.bindings if b.source == "phone:pad"]
    with pytest.raises(ValueError, match="'fire' is not an op for a phone source"):
        again.enable(row)
    rig = devices.DeviceRegistry([{"role": "phone", "kind": "osc", "enabled": False,
                                   "hits": ["/hit", "/pad"]}])
    again.row_schemes = (*routing.ROW_SCHEMES, *rig.row_schemes())    # Router.use does this
    again.enable(row)
    assert row.enabled


def test_the_list_is_watched_and_a_moved_list_closes_opens_and_reopens_only_what_changed(tmp_path):
    p = tmp_path / "config.toml"
    _write(p, '[[devices]]\nrole = "a"\nkind = "gamepad"\nenabled = false\n'
              '[[devices]]\nrole = "b"\nkind = "bridge"\nenabled = false\n', 1000.0)
    cfg = config.load(p)
    notes: list[str] = []
    reg = devices.DeviceRegistry(config.devices(cfg), path=p, notes=notes)
    reg.open_all()
    assert [(d.role, d.status) for d in reg] == [("a", "off"), ("b", "off")]
    a = reg.get("a")
    _write(p, '[[devices]]\nrole = "a"\nkind = "gamepad"\nenabled = false\nusb = false\n'
              '[[devices]]\nrole = "c"\nkind = "midi"\nenabled = false\n', 1001.0)
    for _ in range(devices.WATCH_FRAMES - 1):
        reg.poll(1 / 60, 0.0)
    assert [d.role for d in reg] == ["a", "b"]              # not looked at yet
    reg.poll(1 / 60, 0.0)                                   # the 30th frame
    assert [(d.role, d.status) for d in reg] == [("a", "off"), ("c", "off")]
    assert reg.get("a") is not a                            # changed: reopened
    assert notes == ["devices: a changed — reopened", "devices: c added", "devices: b removed"]
    # the same content, a newer mtime: nothing changes, nothing is said
    _write(p, p.read_text(), 1002.0)
    assert reg.watch() is False and len(notes) == 3
    # a bad entry: the old list stands, with a note naming it
    kept = list(reg)
    _write(p, '[[devices]]\nrole = "x:y"\nkind = "midi"\n', 1003.0)
    assert reg.watch() is False
    assert list(reg) == kept and notes[-1].startswith("config: [[devices]] not applied — ")
    assert "role = 'x:y'" in notes[-1] and notes[-1].endswith("— the old list stands")
    # a file that will not parse: the same
    _write(p, "[[devices\n", 1004.0)
    assert reg.watch() is False and list(reg) == kept
    assert notes[-1].startswith("config: [[devices]] not applied — config: ")
    # an older form: refused as one that will not parse, the file left as it is
    _write(p, "[midi]\nenabled = false\n", 1005.0)
    assert reg.watch() is False and list(reg) == kept
    assert "is an older form ([midi])" in notes[-1]
    assert p.read_text() == "[midi]\nenabled = false\n"
    # no `[[devices]]` at all: the default list, as at launch
    _write(p, "", 1006.0)
    assert reg.watch() is True
    assert [d.role for d in reg] == ["pad", "apc40", "leap", "bridge", "analyzer"]
    # no path: nothing is watched
    assert devices.DeviceRegistry([]).watch() is False


@pytest.mark.parametrize("entry", FUZZ)
def test_no_malformed_entry_stops_a_launch_or_raises_out_of_a_watch(macs, entry):
    root, home, _ = macs
    lands(root, [*LIST, entry])
    cfg = toml(home, f'[library]\npath = "{root}"\n')
    store = DeviceList.open(cfg, home)
    devices.DeviceRegistry(config.devices(cfg), devices.Context(), store=store)

    watch_root, watch_home = root.parent / "watch_drive", root.parent / "watch_home"
    watch_root.mkdir()
    watch_home.mkdir()
    store = DeviceList(watch_root, watch_home, seed=LIST)
    reg = devices.DeviceRegistry([], devices.Context(), store=store)
    lands(watch_root, [*LIST, entry])
    store.sync()
    reg.watch()         # (the old list, or a new one with a device in error: neither raises)
    assert store.look() is False
