# ruff: noqa: F811 — `desk_rig` is support.node_desk's fixture, taken as an argument
"""Node mode's saved form: read leniently, one entry for each player and controller kind in one
order whatever made it, and written only while something points."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from support.analyzer import feed
from support.meta_controller import DESK, _pointed
from support.midi import FakeIn, FakeOut
from support.node_desk import K1, pick_node
from support.node_desk import rig as desk_rig  # noqa: F401 — the desk rig, a fixture
from support.undo import boot

from hyperspace import devices, gamepad, node_desk, nodemode, padwire, undo
from hyperspace.bands import CEIL
from hyperspace.nodemode import NodeMode
from hyperspace.routing import Binding
from tools.local_desk import desk

ENTRY = {"player": 2, "controller": "gamepad", "node": "macro.1"}

DT = 1 / 60
AT_REST = (0.0, 0.0, 0.0, 0.0, -1.0, -1.0)
ROLE = "pad"


# ---------------------------------------------------------------- what is not an entry

@pytest.mark.parametrize("entries,notes,kept", [
    ("nope", [nodemode.BAD_ENTRY], {}),
    ([3], [nodemode.BAD_ENTRY], {}),
    ([{"player": 5, "controller": "midi", "node": "x"}], [nodemode.BAD_ENTRY], {}),
    ([{"player": True, "controller": "midi", "node": "x"}], [nodemode.BAD_ENTRY], {}),
    ([{"player": 1, "node": "x"}], [nodemode.BAD_ENTRY], {}),
    ([{"player": 1, "controller": "midi", "node": ""}], [nodemode.BAD_ENTRY], {}),
    ([ENTRY, {**ENTRY, "node": "macro.2"}, {"player": 1, "controller": "theremin", "node": "macro.1"}],
     [nodemode.TWICE.format(player=2, controller="gamepad", node="macro.1")],
     {(2, "gamepad"): "macro.1", (1, "theremin"): "macro.1"}),
], ids=["not-a-list", "not-a-dict", "player-out-of-range", "player-a-bool", "no-controller",
        "no-node", "a-second-entry-and-an-unknown-kind"])
def test_a_bad_or_second_entry_is_noted_and_left_out(entries, notes, kept):
    got, said = NodeMode.read(entries)
    assert said == notes
    assert not got if not kept else len(got.entries) == len(kept)
    for (player, controller), node in kept.items():
        assert got.of(player, controller) == node


# ---------------------------------------------------------------- one entry each, in one order

def _read_in_either_order(request):
    a, _ = NodeMode.read([ENTRY, {"player": 1, "controller": "midi", "node": "macro.2"}])
    b = NodeMode().pointing(2, "gamepad", "macro.1").pointing(1, "midi", "macro.2")
    assert a == b and a.to_json()[0]["player"] == 1
    moved = a.pointing(2, "gamepad", "macro.3")
    assert moved.of(2, "gamepad") == "macro.3" and len(moved.entries) == 2
    assert moved.leaving(2, "gamepad").of(2, "gamepad") is None


def _a_second_players_desk(request):
    rig = request.getfixturevalue("desk_rig")
    t = rig.one.table
    io2 = desk(rig.one.reg, t, inp=FakeIn(), out=FakeOut(), learner=rig.one.learn, role="launch")
    second = devices.MidiDevice("launch", {"profile": "apc40"},
                                devices.Context(reg=rig.one.reg, table=t), io=io2)
    rig.devs.devices.append(second)
    t.midi_roles = (DESK, "launch")
    rig.meta.players.hold("launch", 2)
    second.point(rig.meta.pointer("launch"), rig.meta.panel_pointer)
    node, params = pick_node(rig.one)
    assert rig.nd1.enter("launch", node) is None
    assert rig.one.loaded_patch.node_mode.of(2, "midi") == node
    assert rig.nd1.rows(DESK) == []
    rows = rig.nd1.rows("launch")
    assert rows[0].source == f"cc@launch:0:{K1}"
    assert [b.target for b in t.dispatch("cc", 0, K1, "launch")] == [params[0]]


class StandIn(gamepad.Pad):
    """A real `Pad` whose frames are scripted."""

    def __init__(self):
        super().__init__()
        self.source = "usb"
        self.model = None
        self.frame()

    def poll(self, dt=0.0):
        pass

    def frame(self, axes=AT_REST, held=(), hat=0):
        self.prev_buttons, self.prev_hat = self.buttons, self.hat
        self.buttons = [1 if i in held else 0 for i in range(padwire.N_BUTTONS)]
        self.hat = hat
        self.axes = list(axes)


def _pad_rig(tmp_path):
    """A desk and a stand-in pad on the real router, over two decks."""
    p = _pointed(boot(tmp_path / "home"))
    ctx = devices.Context(reg=p.one.reg, table=p.one.table)
    p.desk = devices.MidiDevice(DESK, {"profile": "apc40"}, ctx, io=p.r.midi)
    p.one.table.midi_roles = (DESK,)
    p.io = StandIn()
    p.pad = devices.PadDevice(ROLE, {}, ctx, io=p.io)
    p.pad._dt = DT
    p.devs = devices.DeviceRegistry(devices=[p.desk, p.pad], ctx=ctx)
    ctx.devices = p.devs
    p.devs.point(p.meta.pointer, p.meta.panel_pointer)
    node_desk.install(p.meta, p.devs)
    p.nd1, p.nd2 = p.one.table.node_desk, p.two.table.node_desk
    p.patch = p.one.loaded_patch
    return p


def _params_for(deck, n=30) -> list[str]:
    """Modulatable params no row of `deck` touches, on no steering job, for a node to hold."""
    used = {b.target for b in deck.table.bindings}
    jobs = ("camera.", "rot.", "ui.", "totem.", "poi.", "output.", "tempo.", "desk.", "edit.")
    out = [p.id for p in deck.reg if p.modulatable and not p.alias and p.id not in used
           and not p.id.startswith(jobs)]
    out = nodemode.fillable(deck.reg, out, routed=True)
    assert len(out) >= n
    return out[:n]


def _a_desk_and_a_pad_on_two_nodes(request):
    p = _pad_rig(request.getfixturevalue("tmp_path"))
    try:
        pids = _params_for(p.one, 30)
        a, b = sorted(p.patch._pointable())[:2]
        by_node = {a: pids[:10], b: pids[10:20]}
        p.patch.node_params = lambda n: by_node.get(n, [])
        assert p.patch.point_node_mode(1, "midi", a) is None
        assert p.patch.point_node_mode(1, "gamepad", b) is None
        assert {r.target for r in p.one.table.node_rows(DESK)} <= set(by_node[a])
        assert {r.target for r in p.one.table.node_rows(ROLE)} <= set(by_node[b])
        p.patch.leave_node_mode(1, "midi")
        assert not p.one.table.node_rows(DESK) and p.one.table.node_rows(ROLE)
    finally:
        undo.install(None)


@pytest.mark.parametrize("case", [_read_in_either_order, _a_second_players_desk,
                                  _a_desk_and_a_pad_on_two_nodes], ids=lambda f: f.__name__.strip("_"))
def test_entries_are_one_per_player_and_controller_in_one_order(request, tmp_path, case):
    case(request)


# ---------------------------------------------------------------- the file

def _modulated(rig, deck=None):
    """A node, the param its K1 fills, and an analyzer route on that param, on `deck`."""
    deck = deck or rig.one
    node, params = pick_node(deck)
    pid = next(p for p in params[:24] if deck.reg[p].modulatable)
    deck.loaded_patch.node_params = lambda _n: [pid, *[p for p in params if p != pid]]
    route = Binding("lane@analyzer:0", pid, "push", 0.5)
    deck.table.set_routes([*deck.table.routes(), route])
    deck.reg[pid].set_norm(0.25)
    return node, pid, route


def _pass(deck) -> float:
    """One pass with the analyzer's first lane full up: the param's value after it."""
    lanes = np.zeros(32)
    lanes[:] = CEIL
    feed(deck.router, lanes)
    deck.router.modulate(1 / 60, 100.0)
    deck.reg.apply()


def _rides(deck, pid) -> bool:
    """Does the route move the param, over a few frames (a follower may ease in)?"""
    for _ in range(6):
        _pass(deck)
    return deck.reg[pid].value != pytest.approx(deck.reg[pid].base)


def test_the_file_differs_only_by_the_node_mode_key_while_pointed(desk_rig):
    rig = desk_rig
    node, _pid, route = _modulated(rig)
    patch = rig.one.loaded_patch
    before = Path(patch.save_as("a")).read_bytes()
    want = route.to_json()
    patch.point_node_mode(1, "midi", node)
    _rides(rig.one, _pid)
    pointed = json.loads(Path(patch.save_as("b")).read_text())
    assert want in pointed["routes"]
    patch.leave_node_mode(1, "midi")
    _rides(rig.one, _pid)
    after = Path(patch.save_as("a")).read_bytes()
    assert after == before
    was = json.loads(before)
    del pointed[nodemode.KEY]
    pointed["name"] = was["name"]
    assert {k: v for k, v in pointed.items() if k != "values"} == {
        k: v for k, v in was.items() if k != "values"}
