"""Players: who holds which controller, its address, and players.json."""

# ruff: noqa: F811

import json
from types import SimpleNamespace

import pytest

from hyperspace import devicelist, devices, graphview
from hyperspace.deck import MetaController
from hyperspace.players import FILE, SCHEMA, Duty, Players, qualifier_of

from ._5 import (
    PX,
    PY,
    TWO_STICK,
    Counted,
    Stick,
    cable,
    listed,
    pad_role,
    routes,
    swap_step,
    swapped,
    watched,
)
from ._5 import players_rig as rig  # noqa: F401


def _pans(deck):
    return deck.reg[PX].value, deck.reg[PY].value


def test_a_role_names_its_player_and_a_bare_role_is_player_1():
    assert [qualifier_of(n) for n in (1, 2, 3, 4)] == ["", "p2", "p3", "p4"]
    players = Players()
    assert [p.number for p in players] == [1, 2, 3, 4]
    assert all(p.duty == Duty.ON_AIR for p in players)
    for role in ("pad", "apc40", "hands", "edge", "p1", "p5", "bridge"):
        assert players.player_of(role).number == 1, role
    assert [players.player_of(f"p{n}").number for n in (2, 3, 4)] == [2, 3, 4]
    # the role rule to the letter with nobody registered: first pad bare, the rest by role
    pads = [pad_role(r) for r in ("pad", "p2", "edge")]
    want = {"pad": "", "p2": "p2", "edge": "edge"}
    assert devices.qualifiers_of(pads, None) == want
    assert devices.qualifiers_of(pads, Players()) == want
    # a first enabled pad called p2 keeps the bare rows, as it does today
    off = [{"role": "pad", "kind": "gamepad", "enabled": False},
           {"role": "p2", "kind": "gamepad", "enabled": True}]
    players = Players()
    assert devices.qualifiers_of(off, players) == devices.qualifiers_of(off, None)
    assert players.player_of("p2").number == 1
    # the role rule stands where it collides with nothing
    d = devices.PadDevice("p2", io=Stick())
    assert devices.DeviceRegistry(devices=[d]).primaries()["axis"] == "p2"


def test_no_two_controllers_share_an_address():
    players = Players()
    players.hold("edge", 2)
    pads = [pad_role("pad"), pad_role("edge"), pad_role("spare")]
    players.hold("spare", 2)
    made = {d.role: d for d in devices.make_all(pads, devices.Context(players=players))}
    assert made["edge"].qualifier == "p2" and "axis@p2" in made["edge"].feeds
    assert made["edge"].wants[-1] == "p2"           # "Learn p2" is what its rows say
    assert made["spare"].qualifier == "spare"       # a second of the kind: no two on one lane
    assert players.controllers_of(2) == ("edge", "spare")
    assert players.controllers_of(1) == ("pad",)
    assert [p.number for p in players.active()] == [1, 2]
    # swapping two pads: the first step does not refuse a working pad
    players, pads = Players(), [pad_role("pad"), pad_role("p2")]
    assert swap_step(players, pads) == {"pad": "", "p2": "p2"}
    players.hold("pad", 2)
    assert swap_step(players, pads) == {"pad": "pad", "p2": "p2"}   # p2 need not reopen
    players.hold("p2", 1)
    assert swap_step(players, pads) == {"pad": "p2", "p2": ""}
    # a role spelled as a player's name never answers for another player
    players = Players()
    players.hold("a", 2)
    players.hold("p3", 2)                        # player 2's second, spelled as player 3
    got = swap_step(players, [pad_role("pad"), pad_role("a"), pad_role("p3"), pad_role("p2")])
    assert got == {"pad": "", "a": "a", "p3": "p3-pad", "p2": "p2"}


def test_at_p2_follows_player_2_whatever_its_role(rig):
    devs = swapped(rig)
    prim = devs.primaries()
    assert "axis" not in prim
    assert rig.one.sources.resolve("axis@p2:LX", prim)[0] == "axis@p2"
    routes(rig.one, (TWO_STICK, PX), ("axis:LX", PY))
    rig.frame()
    rest = _pans(rig.one)
    rig.pad1.x = 1.0                             # role `pad`: player 2's
    rig.frame()
    assert rig.one.reg[PX].value != rest[0] and rig.one.reg[PY].value == rest[1]
    rig.pad1.x, rig.pad2.x = 0.5, 1.0            # role `p2`: player 1's
    rig.frame()
    assert rig.one.reg[PX].value == rest[0] and rig.one.reg[PY].value != rest[1]
    # drawn on player 2's pad, and that pad's state said, whatever its role
    one = rig.one
    one.table.set_routes([])
    routes(one, (TWO_STICK, PX))
    view = graphview.build(one.table, one.reg, one.router, devs, None, None)
    pin = cable(view, PX).src_port
    assert [n.id for n in view.nodes if any(q.id == pin for q in n.ports)] == ["device:pad"]
    wanted = {w.role: w.state for w in devices.wants(one.table, devs)}
    assert wanted["pad"] == devices.CONNECTED and "p2" not in wanted
    devs.get("pad").io = None                    # player 2's pad lost, player 1's still there
    wanted = {w.role: w.state for w in devices.wants(one.table, devs)}
    assert wanted["pad"] == devices.LOST and "p2" not in wanted


def test_only_a_controller_is_held(tmp_path):
    players = Players()
    devices.make_all([pad_role("pad"),
                      {"role": "pic", "kind": "cloud", "enabled": True, "path": "x"}],
                     devices.Context(players=players))
    assert players.known == ("pad",)


def test_players_json_holds_only_what_differs(tmp_path):
    players = Players.load(tmp_path)
    assert not (tmp_path / FILE).exists()
    players.move(1, Duty.ON_AIR)                     # no change
    assert not (tmp_path / FILE).exists()
    players.move(2, Duty.OFF_AIR)
    players.hold("edge", 3)
    doc = json.loads((tmp_path / FILE).read_text())
    assert doc == {"schema": SCHEMA, "duties": {"2": "off_air"}, "controllers": {"edge": 3}}
    notes = []
    again = Players.load(tmp_path, notes)
    assert again.get(2).duty == Duty.OFF_AIR and again.player_of("edge").number == 3
    assert notes == [f"players: player 2 off air, as left ({FILE})"]


@pytest.mark.parametrize("text", [
    "not json", "[]", '{"schema": "players/9"}',
    json.dumps({"schema": SCHEMA, "duties": {"7": "on_air"}}),
    json.dumps({"schema": SCHEMA, "duties": {"2": "backstage"}}),
    json.dumps({"schema": SCHEMA, "controllers": {"pad": 9}})])
def test_an_unreadable_players_json_is_set_aside_and_everyone_is_on_air(tmp_path, text):
    (tmp_path / FILE).write_text(text)
    notes = []
    players = Players.load(tmp_path, notes)
    assert all(p.duty == Duty.ON_AIR for p in players) and not players.held
    assert not (tmp_path / FILE).exists()
    assert (tmp_path / f"{FILE}.bad").read_text() == text
    assert "could not be read" in notes[0]


def test_a_failed_players_json_write_is_said_and_the_move_stands(tmp_path):
    players = Players(tmp_path / "no such folder" / FILE)
    players.move(2, Duty.OFF_AIR)
    assert players.get(2).duty == Duty.OFF_AIR
    assert "not remembered" in players.error and players.notes


def test_a_patch_carries_no_player(rig):
    rig.meta.move_player(2, Duty.OFF_AIR)
    for deck in rig.meta.decks:
        text = deck.loaded_patch.save_as("saved with a player off air").read_text()
        assert "off_air" not in text and '"players"' not in text


def _meta(home, monkeypatch):
    monkeypatch.setattr("hyperspace.deck.meta_stack", lambda *a, **k: SimpleNamespace())
    monkeypatch.setattr("hyperspace.deck.undos.install_meta", lambda u: None)
    home.mkdir()
    return MetaController(SimpleNamespace(name="one", undo=SimpleNamespace()),
                          SimpleNamespace(name="two", undo=SimpleNamespace()),
                          Players(home / FILE))


def test_a_rename_moves_the_holder_the_seat_the_pointer_and_the_file(tmp_path, monkeypatch):
    meta = _meta(tmp_path / "a", monkeypatch)
    meta.move_player(2, Duty.OFF_AIR)
    meta.register("foo", 2)
    pointer = meta.pointer("foo")
    meta.rename_controller("foo", "foo-2")
    assert meta.players.player_of("foo-2").number == 2
    assert meta.players.player_of("foo").number == 1 and "foo" not in meta.seats
    assert meta.seats["foo-2"] == 2 and meta.pointer("foo-2") is pointer
    assert meta.pointer("foo") is not pointer, "the name's the other Mac's controller now"
    assert json.loads((tmp_path / "a" / FILE).read_text())["controllers"] == {"foo-2": 2}
    # a rename after its new name opened leaves that device its pointer
    meta = _meta(tmp_path / "b", monkeypatch)
    meta.move_player(2, Duty.OFF_AIR)
    meta.register("foo", 2)
    held_by_the_device = meta.pointer("foo-2")
    meta.rename_controller("foo", "foo-2")
    assert meta.pointer("foo-2") is held_by_the_device
    assert held_by_the_device.deck is meta.off_air, "and it goes where its player is"


def test_registering_goes_to_that_players_deck_and_tells_the_list(rig):
    told = []
    rig.meta.on_players.append(lambda: told.append(1))
    rig.meta.move_player(3, Duty.OFF_AIR)
    rig.meta.register("hands", 3)
    assert rig.meta.pointer("hands").deck is rig.two and told == [1]


def _lands(root, raw):
    (root / devicelist.FILE).write_text(json.dumps({"schema": devicelist.SCHEMA, "devices": raw}))


def test_the_registry_follows_the_shared_controller_list(tmp_path, monkeypatch):
    (tmp_path / "landing").mkdir()
    r = listed(tmp_path / "landing", monkeypatch)
    _lands(r.root, [*r.store.raw, {"role": "xbox", "kind": "gamepad", "controller": "xbox"}])
    assert watched(r)
    assert [d.role for d in r.reg] == ["pad", "apc40", "xbox"]
    assert Counted.log == ["open xbox"], "what was there is not touched"
    assert not watched(r)

    (tmp_path / "unread").mkdir()
    r = listed(tmp_path / "unread", monkeypatch)
    (r.root / devicelist.FILE).write_text('{"schema": "devices/1", "dev')
    assert not watched(r)
    assert [d.role for d in r.reg] == ["pad", "apc40"] and not Counted.log
    assert r.reg.get("pad").io is not None

    (tmp_path / "drive").mkdir()
    r = listed(tmp_path / "drive", monkeypatch)
    (r.root / devicelist.FILE).unlink()
    r.root.rmdir()
    for _ in range(3):
        assert not watched(r)
    assert [d.role for d in r.reg] == ["pad", "apc40"] and not Counted.log
    assert "isn't there" in r.store.said

    (tmp_path / "bad").mkdir()
    r = listed(tmp_path / "bad", monkeypatch)
    _lands(r.root, [*r.store.raw, {"role": "no:colon", "kind": "gamepad"}])
    assert not watched(r)
    assert [d.role for d in r.reg] == ["pad", "apc40"] and not Counted.log
    assert any("the old list stands" in n for n in r.reg.notes)

    (tmp_path / "adopt").mkdir()
    r = listed(tmp_path / "adopt", monkeypatch)
    role = r.store.adopt({"role": "xbox", "kind": "gamepad", "controller": "xbox"})
    r.players.hold(role, 2)
    assert r.reg.relist()
    r.store.sync()
    assert Counted.log == ["open xbox"]
    assert [d.role for d in r.reg] == ["pad", "apc40", "xbox"]
    # the other Mac's copy, from before the adopt, lands with its own new one
    _lands(r.root, [{"role": "pad", "kind": "gamepad"}, {"role": "apc40", "kind": "midi"},
                    {"role": "edge", "kind": "gamepad", "controller": "edge"}])
    assert watched(r)
    assert {d.role for d in r.reg} == {"pad", "apc40", "xbox", "edge"}, "the adopt stands"
    assert "close xbox" not in Counted.log
    assert not watched(r), "and nobody takes turns"
