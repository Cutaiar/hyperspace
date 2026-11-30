"""`<library>/devices.json`, the controllers both Macs share: a role once listed is
never renumbered or lost, a new controller gets a role from what it is, and two Macs
converge on the union. Two Macs are two `DeviceList`s with their own homes over one
library folder; Drive is a test writing into that folder."""

import importlib.util
import itertools
import json
import sys
from pathlib import Path

import pytest
from support.devicelist import XBOX, on_disk, roles

import hyperspace
from hyperspace import config, devicelist, devices
from hyperspace.devicelist import (
    COPY,
    FILE,
    HERE,
    HOLD_S,
    SCHEMA,
    DeviceList,
    midi_entry,
    pad_entry,
)
from hyperspace.library import Library
from hyperspace.pads import models
from hyperspace.players import Players

PKG = Path(hyperspace.__file__).parent
TOOLS = PKG.parent / "tools"
LIST = [{"role": "pad", "kind": "gamepad", "controller": "any"},
        {"role": "apc40", "kind": "midi", "port": "APC40"},
        {"role": "p2", "kind": "gamepad", "controller": "edge", "light": "#ff0000"}]
LAUNCH = midi_entry("Launch Control XL")
EDGE = pad_entry(models.MODELS["edge"])
ALL = {"APC40": midi_entry("Akai APC40"), "Launch": LAUNCH, "IAC 1": midi_entry("IAC Driver Bus 1"),
       "IAC 2": midi_entry("IAC Driver Bus 2"), "edge": EDGE, "xbox": XBOX,
       "joy": pad_entry(models.MODELS["joycon-l"]), "usb": pad_entry(models.MODELS["generic"], 0x1234, 0xabcd)}
BAD_BYTES = [b"", b"\xff\xfe\x00garbage", b'{"schema": "devices/1", "devi', b"[]", b"null", b"3", b"\x00" * 64,
             b'{"schema": "devices/1"}', b'{"schema": "devices/1", "devices": [1]}',
             b'{"schema": "devices/1", "devices": {"a": 1}}', b'{"schema": ["x"], "devices": []}',
             b"[" * 200_000, '{"schema": "devices/1", "devices": [{"role": "é'.encode("latin-1")]
UNREADABLE = [*BAD_BYTES, b'{"schema": "devices/2", "devices": []}', b'{"schema": "devices/1", "devices": 3}']
WAIT_S = devicelist.SYNC_S


class Clock:
    t = 100.0

    def __call__(self):
        return self.t


@pytest.fixture()
def macs(tmp_path):
    """The library, and two homes."""
    root, one, two = tmp_path / "Drive", tmp_path / "one", tmp_path / "two"
    for d in (root, one, two):
        d.mkdir()
    return root, one, two


def looked(store) -> bool:
    """A whole cycle of the worker, then what the registry's `watch` would ask."""
    store.sync()
    return store.look()


def lands(root, raw) -> None:
    """Drive puts a list in the folder, from the other Mac."""
    (root / FILE).write_text(json.dumps({"schema": SCHEMA, "devices": raw}))


def _mapping(store) -> dict[tuple, str]:
    return {tuple(sorted((k, str(v)) for k, v in e.items() if k != "role")): e["role"] for e in store.raw}


def _a_rename_waiting_from_last_run(tmp_path):
    """An adopt kept in the copy with no Drive, and the Drive back with its name taken."""
    root, home = tmp_path / "Drive", tmp_path / "home"
    home.mkdir()
    store = DeviceList(root, home, seed=[])
    store.adopt(midi_entry("Foo Bar"))
    store.sync()
    root.mkdir()
    lands(root, [midi_entry("foo-bar")])
    return root, home, DeviceList(root, home, seed=[])


PORT_ROLES = [
    ("Akai APC40", "apc40"), ("APC40 mkII", "apc40"), ("Launch Control XL", "launch-control-xl"),
    ("IAC Driver Bus 1", "iac-driver-bus-1"), ("IAC Driver Bus 2", "iac-driver-bus-2"),
    ("a:b@c", "a-b-c"), ("???", "controller")]


def _folder(tmp_path, name):
    root = tmp_path / name
    root.mkdir()
    return root


def test_a_new_controller_gets_a_role_from_what_it_is(tmp_path):
    for port, role in PORT_ROLES:
        assert midi_entry(port)["role"] == role, port

    # a player's name or a taken name gets -2
    store = DeviceList(_folder(tmp_path, "taken"), seed=[{"role": "launch", "kind": "midi", "profile": "generic", "port": "x"}])
    assert store.adopt(midi_entry("P2")) == "p2-2", "@p2 always means player 2"
    assert store.adopt(midi_entry("Launch")) == "launch-2"
    assert store.adopt(midi_entry("Hands DAW")) == "hands-daw-2"

    # the same port twice is one controller, the same pad twice is two seats
    store = DeviceList(_folder(tmp_path, "twice"), seed=[])
    assert store.adopt(LAUNCH) == store.adopt(LAUNCH) == "launch-control-xl"
    assert roles(store.raw) == ["launch-control-xl"]
    assert [store.adopt(XBOX), store.adopt(XBOX)] == ["xbox", "xbox-2"]
    assert store.role_for(XBOX) == "xbox-3"
    assert all(e["controller"] == "xbox" for e in store.raw if e["kind"] == "gamepad")

    # an APC40 named or not is one controller
    for i, listed in enumerate(({"role": "apc40", "kind": "midi", "port": "APC40"},
                                {"role": "apc40", "kind": "midi"},
                                {"role": "desk", "kind": "midi", "profile": "apc40", "port": "apc40"})):
        store = DeviceList(_folder(tmp_path, f"apc{i}"), seed=[listed])
        assert store.adopt(midi_entry("Akai APC40")) == listed["role"]
        assert len(store.raw) == 1

    # a desk with its own name is its own controller
    store = DeviceList(_folder(tmp_path, "desk"), seed=[{"role": "apc40", "kind": "midi"}])
    assert store.adopt(midi_entry("APC40 mkII", another=True)) == "apc40-2"
    assert store.raw[-1]["port"] == "APC40 mkII"
    assert store.adopt(midi_entry("Launch Control XL")) == "launch-control-xl"
    assert store.adopt(midi_entry("Launch Control XL 2")) == "launch-control-xl-2"


def test_any_adopt_order_gives_every_controller_the_same_role_and_moves_no_row(macs, tmp_path):
    want = None
    for i, order in enumerate(itertools.permutations(ALL)):
        if i % 97:                      # (8! orders: a spread of them)
            continue
        root = tmp_path / str(i)
        root.mkdir()
        store = DeviceList(root, seed=LIST)
        for name in order:
            store.adopt(ALL[name])
        got = _mapping(store)
        want = want if want is not None else got
        assert got == want, order
        assert roles(store.raw)[:3] == roles(LIST), "what was there stays first, as it was"
        assert store.raw[:3] == LIST

    # adopting moves no saved row's address: a second pad on one player must not take the first's name
    seed = [{"role": "pad", "kind": "gamepad"}, {"role": "apc40", "kind": "midi"},
            {"role": "p2", "kind": "gamepad"}]

    def names(raw):
        players = Players()
        entries, _, _ = config.listed_devices(raw, tmp_path)
        return devices.qualifiers_of(entries, players)
    before = names(seed)
    assert before == {"pad": "", "p2": "p2"}
    for order in itertools.permutations([XBOX, EDGE, LAUNCH]):
        root = tmp_path / "-".join(e["role"] for e in order)
        root.mkdir()
        store = DeviceList(root, seed=seed)
        for e in order:
            store.adopt(e)
        got = names(store.raw)
        assert {k: got[k] for k in before} == before, order
        assert got["xbox"] == "xbox" and got["edge"] == "edge", "held by player 1 second: by role"

    # both Macs name one controller alike with nothing between them
    root, one, two = macs
    other = tmp_path / "other"
    other.mkdir()
    for entry in ALL.values():
        assert DeviceList(root, one, seed=LIST).role_for(entry) == DeviceList(other, two, seed=LIST).role_for(entry)


def _fresh(tmp_path, name):
    base = tmp_path / name
    root, home = base / "Drive", base / "one"
    for d in (base, root, home):
        d.mkdir()
    return root, home


def test_read_merge_write_converges_both_macs_on_the_union(tmp_path):
    # a file landing without our adopt gets it back and no one fights
    root, one = _fresh(tmp_path, "overwrite")
    two = tmp_path / "overwrite" / "two"
    two.mkdir()
    clock = Clock()
    a = DeviceList(root, one, seed=LIST, clock=clock)
    b = DeviceList(root, two, seed=LIST, clock=clock)
    a.sync()
    b.sync()
    before = (root / FILE).read_text()
    assert a.adopt(XBOX) == "xbox"
    a.sync()
    # Mac B's adopt, from a file before A's: Drive's last writer drops A's
    (root / FILE).write_text(before)
    assert b.adopt(EDGE) == "edge"
    b.sync()
    assert roles(on_disk(root)) == [*roles(LIST), "edge"]
    assert looked(a), "A's is put back"
    assert set(roles(on_disk(root))) == {*roles(LIST), "xbox", "edge"}
    assert looked(b)
    settled = (root / FILE).read_text()
    for _ in range(4):
        assert not looked(a) and not looked(b)
    assert (root / FILE).read_text() == settled
    assert set(roles(a.raw)) == set(roles(b.raw)) == {*roles(LIST), "xbox", "edge"}

    # a removal by hand stands once the hold is over
    root, home = _fresh(tmp_path, "removal")
    clock = Clock()
    store = DeviceList(root, home, seed=LIST, clock=clock)
    store.adopt(XBOX)
    store.sync()
    clock.t += HOLD_S + 1
    store.look()
    store.sync()
    lands(root, LIST)
    assert looked(store)
    assert roles(store.raw) == roles(LIST) and roles(on_disk(root)) == roles(LIST)

    # Drive touching the file is no change
    root, home = _fresh(tmp_path, "touch")
    store = DeviceList(root, home, seed=LIST)
    lands(root, LIST)
    assert not looked(store)

    # a change from the other Mac lands and our own write does not read as one
    root, home = _fresh(tmp_path, "other")
    store = DeviceList(root, home, seed=LIST)
    assert not looked(store)
    store.adopt(XBOX)
    store.sync()
    assert not store.look(), "adopting isn't news, and nor is our own write"
    assert not looked(store)
    lands(root, [*store.raw, EDGE])
    assert looked(store)
    assert roles(store.raw)[-1] == "edge"
    assert not looked(store)


def test_one_name_for_two_controllers_keeps_the_files_and_ours_moves_with_its_holders(macs, tmp_path):
    root, one, two = macs
    a = DeviceList(root, one, seed=[])
    b = DeviceList(root, two, seed=[])
    before = (root / FILE).read_text()
    a.adopt(midi_entry("Foo Bar"))
    a.sync()
    (root / FILE).write_text(before)
    b.adopt(midi_entry("foo-bar"))
    b.sync()
    assert looked(a)
    got = {e["role"]: e["port"] for e in on_disk(root)}
    assert got == {"foo-bar": "foo-bar", "foo-bar-2": "Foo Bar"}
    assert any("the other Mac named" in n for n in a.notes)

    # a rename takes who holds it with it
    root, one = _fresh(tmp_path, "holds")
    two = tmp_path / "holds" / "two"
    two.mkdir()
    a = DeviceList(root, one, seed=[])
    b = DeviceList(root, two, seed=[])
    before = (root / FILE).read_text()
    players = Players(one / "players.json")
    ctx = devices.Context(players=players)
    reg = devices.DeviceRegistry([], ctx, store=a)
    a.adopt(midi_entry("Foo Bar"))
    players.hold("foo-bar", 2)
    a.sync()
    (root / FILE).write_text(before)
    b.adopt(midi_entry("foo-bar"))
    b.sync()
    a.sync()
    assert reg.watch()
    assert players.held == {"foo-bar-2": 2}, "foo-bar is now the other Mac's controller"
    assert players.player_of("foo-bar").number == 1

    # a rename takes this Mac's on or off with it
    root, one = _fresh(tmp_path, "onoff")
    two = tmp_path / "onoff" / "two"
    two.mkdir()
    a = DeviceList(root, one, seed=[])
    b = DeviceList(root, two, seed=[])
    before = (root / FILE).read_text()
    a.adopt(midi_entry("Foo Bar"))
    a.set_here("foo-bar", False)
    a.sync()
    (root / FILE).write_text(before)
    b.adopt(midi_entry("foo-bar"))
    b.sync()
    a.sync()
    assert a.here == {"foo-bar-2": False}
    assert json.loads((one / HERE).read_text())["on"] == {"foo-bar-2": False}
    entries = {e["role"]: e["enabled"] for e in a.checked()[0]}
    assert entries == {"foo-bar": True, "foo-bar-2": False}

    # a rename at launch waits for a taker though the list says no change
    (tmp_path / "launch").mkdir()
    _, home, store = _a_rename_waiting_from_last_run(tmp_path / "launch")
    assert store.renames == [("foo-bar", "foo-bar-2")]
    assert not store._dirty
    players = Players(home / "players.json")
    players.hold("foo-bar", 2)
    reg = devices.DeviceRegistry(store.checked()[0], devices.Context(players=players), store=store)
    reg.watch()
    assert players.held == {"foo-bar-2": 2}
    assert not store.renames


@pytest.mark.parametrize("data", UNREADABLE)
def test_a_list_that_cannot_be_read_is_never_written_over(macs, tmp_path, data):
    root, home, _ = macs
    store = DeviceList(root, home, seed=LIST)
    (root / FILE).write_bytes(data)
    assert not looked(store)
    assert store.raw == LIST and "could not be read" in store.said
    assert store.adopt(XBOX) == "xbox", "an adopt still stands for this run"
    assert (root / FILE).read_bytes() == data
    lands(root, LIST)
    assert not looked(store), "the sync finished, and the list this Mac has is what it says"
    assert store.said == ""
    assert roles(on_disk(root)) == [*roles(LIST), "xbox"], "and the adopt reached it"

    # no bytes in the file reach a launch or a look
    root, home = _fresh(tmp_path, "launch")
    (root / FILE).write_bytes(data)
    store = DeviceList(root, home, seed=LIST)
    assert store.raw == LIST and "could not be read" in store.said
    assert not looked(store)
    assert (root / FILE).read_bytes() == data, "never written over"
    (root / FILE).write_bytes(json.dumps({"schema": SCHEMA, "devices": LIST}).encode())
    assert not looked(store) and store.said == ""


@pytest.mark.parametrize("data", BAD_BYTES)
def test_garbage_in_this_macs_own_files_still_launches(macs, data):
    root, home, _ = macs
    lands(root, LIST)
    (home / COPY).write_bytes(data)
    (home / HERE).write_bytes(data)
    assert DeviceList(root, home, seed=[]).raw == LIST


def test_a_folder_with_no_file_gets_the_list_back(macs):
    root, home, _ = macs
    store = DeviceList(root, home, seed=LIST)
    (root / FILE).unlink()
    assert not looked(store)
    store.sync()
    assert on_disk(root) == LIST


def test_a_failed_write_is_said_kept_and_tried_again(macs, monkeypatch):
    root, home, _ = macs
    store = DeviceList(root, home, seed=LIST)
    real = devicelist._put

    def refused(path, text, tmp=None, **more):
        if path.name == FILE:
            raise OSError("read-only")
        real(path, text, tmp, **more)
    monkeypatch.setattr(devicelist, "_put", refused)
    assert store.adopt(XBOX) == "xbox"
    store.sync()
    assert roles(on_disk(root)) == roles(LIST) and "not written (read-only)" in store.said
    monkeypatch.setattr(devicelist, "_put", real)
    store.sync()
    assert roles(on_disk(root))[-1] == "xbox" and store.said == ""


def test_a_relative_path_is_each_macs_home_and_stays_relative_in_the_file(macs):
    root, one, two = macs
    raw = [{"role": "pad", "kind": "gamepad", "tape": "tapes/a.jsonl"}]
    lands(root, raw)
    assert on_disk(root) == raw
    for home in (one, two):
        entries, _, _ = DeviceList(root, home).checked()
        assert entries[0]["tape"] == str(home / "tapes/a.jsonl")
    assert on_disk(root) == raw


def test_devices_json_in_the_library_root_is_no_patch(tmp_path):
    root, home = tmp_path / "Drive", tmp_path / "home"
    root.mkdir()
    home.mkdir()
    lib = Library(root, machine=home)
    groups = lib.groups()
    DeviceList(root, home, seed=LIST).sync()
    (root / f"{FILE}.123.tmp").write_text("half")
    assert lib.groups() == groups
    spec = importlib.util.spec_from_file_location("migrate_library_ct1", TOOLS / "migrate_library.py")
    tool = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = tool
    try:
        spec.loader.exec_module(tool)
        todo, said = tool.group_plan(root)
        assert not todo and not any(FILE in s for s in said)
        assert not tool.loadable_files(root) and not tool.show_files(root)
    finally:
        del sys.modules[spec.name]
