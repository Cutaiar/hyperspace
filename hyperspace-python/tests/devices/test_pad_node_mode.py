
"""A pad's node-mode map from its model, and its rows as pushes: what fills which
control, which pad holds the mode, and the steering job standing down only on the
axes the mode holds. Over two `Deck`s and a stand-in pad on the real router."""

from __future__ import annotations

import numpy as np
import pytest
from support.analyzer import feed
from support.meta_controller import DESK, _pointed
from support.undo import boot

from hyperspace import devices, gamepad, node_desk, nodemode, padwire, undo
from hyperspace.pads import lanes
from hyperspace.pads.models import MODELS
from hyperspace.routing import Binding

DT = 1 / 60
AT_REST = (0.0, 0.0, 0.0, 0.0, -1.0, -1.0)
ROLE, SECOND = "pad", "pad2"


class StandIn(gamepad.Pad):
    """A real `Pad` whose frames are scripted, and whose model is the test's."""

    def __init__(self, model=None):
        super().__init__()
        self.source = "usb"
        self.model = model
        self.frame()

    def poll(self, dt=0.0):
        pass

    def frame(self, axes=AT_REST, held=(), hat=0):
        self.prev_buttons, self.prev_hat = self.buttons, self.hat
        self.buttons = [1 if i in held else 0 for i in range(padwire.N_BUTTONS)]
        self.hat = hat
        self.axes = list(axes)

    def lose(self):
        self.source = None
        self.buttons, self.prev_buttons, self.hat, self.prev_hat = [], [], 0, 0


def push(**axes):
    """A frame's raw axes: `lx=1.0` a stick all the way, `rt=1.0` a trigger right down."""
    out = list(AT_REST)
    for name, v in axes.items():
        i = gamepad.AXES.index(name.upper())
        out[i] = 2 * v - 1 if name in ("lt", "rt") else v
    return out


def _rig(tmp_path, model=None, *, second=None, desk=False):
    p = _pointed(boot(tmp_path / "home"))
    ctx = devices.Context(reg=p.one.reg, table=p.one.table)
    made = []
    if desk:
        p.desk = devices.MidiDevice(DESK, {"profile": "apc40"}, ctx, io=p.r.midi)
        p.one.table.midi_roles = (DESK,)
        made.append(p.desk)
    p.io = StandIn(model)
    p.pad = devices.PadDevice(ROLE, {}, ctx, io=p.io)
    p.pad._dt = DT
    made.append(p.pad)
    if second is not None:
        p.io2 = StandIn(second)
        p.pad2 = devices.PadDevice(SECOND, {}, ctx, io=p.io2)
        p.pad2.qualify("p2")
        p.pad2._dt = DT
        made.append(p.pad2)
    p.devs = devices.DeviceRegistry(devices=made, ctx=ctx)
    ctx.devices = p.devs
    p.devs.point(p.meta.pointer, p.meta.panel_pointer)
    node_desk.install(p.meta, p.devs)
    p.nd1, p.nd2 = p.one.table.node_desk, p.two.table.node_desk
    p.patch = p.one.loaded_patch
    return p


@pytest.fixture()
def rig(tmp_path):
    yield _rig(tmp_path)
    undo.install(None)


def params_for(deck, n=30, skip=()) -> list[str]:
    """Modulatable params no row of `deck` touches, on no steering job, for a node to hold."""
    used = {b.target for b in deck.table.bindings}
    jobs = ("camera.", "rot.", "ui.", "totem.", "poi.", "output.", "tempo.", "desk.", "edit.")
    out = [p.id for p in deck.reg if p.modulatable and not p.alias and p.id not in used
           and p.id not in skip and not p.id.startswith(jobs)]
    out = nodemode.fillable(deck.reg, out, routed=True)
    assert len(out) >= n
    return out[:n]


def a_node(deck) -> str:
    """A node `deck`'s patch can point at: `node_params` says what it holds, in these tests."""
    return min(deck.loaded_patch._pointable())


def point(p, *pids, deck=None, player=1, node=None):
    """Player `player`'s pad on a node holding `pids` (default: plenty) of `deck`."""
    deck = deck or p.one
    pids = list(pids) or params_for(deck)
    deck.loaded_patch.node_params = lambda _n: pids
    assert deck.loaded_patch.point_node_mode(player, "gamepad", node or a_node(deck)) is None
    return pids


def clear_buttons(deck) -> None:
    """A table with nothing on the pad's buttons, so its pairs are free."""
    deck.table.bindings[:] = [b for b in deck.table.bindings
                              if b.scheme not in ("pad", "hat", "pair")]


def rows(p, role=ROLE, deck=None):
    return (deck or p.one).table.node_rows(role)


def step(p, axes=AT_REST, deck=None, *, held=(), hat=0, pad=None):
    """One frame: the pad's rows and steering job, then the pass, then the land."""
    deck = deck or p.one
    pad = pad or p.pad
    pad.io.frame(axes, held, hat)
    pad.act(deck.router)
    feed(deck.router, np.zeros(32))
    deck.router.modulate(DT, 100.0)
    deck.reg.apply()


def dropdowns_for(deck, n=3) -> list[str]:
    """Dropdowns no row of `deck` touches, for a node to hold."""
    used = {b.target for b in deck.table.bindings}
    out = nodemode.dropdowns(deck.reg, [p.id for p in deck.reg if p.id not in used
                                        and not p.id.startswith(("view.", "ghost.", "pad."))])
    out = [pid for pid in out if len(deck.reg[pid].names) >= 3]
    assert len(out) >= n
    return out[:n]


def _home(tmp_path, name):
    """A scratch home of its own, for a test that boots more than one rig."""
    home = tmp_path / name
    home.mkdir()
    return home


def test_the_node_mode_map_fills_from_the_pads_model(tmp_path):
    # a Joy-Con's trigger fills, with no steering job to stand down, and pushes its param to full
    p = _rig(_home(tmp_path, "trigger"), MODELS["joycon-l"])
    pids = point(p, *params_for(p.one, 3))
    assert rows(p)[2].source == "axis:LT"
    q = p.one.reg[pids[2]]
    q.set_norm(0.0)
    for _ in range(3):
        step(p, push(lt=1.0))
    assert q.eff_norm == pytest.approx(1.0, abs=1e-6)
    undo.install(None)

    # a pad never seen fills as its entry says
    p = _rig(_home(tmp_path, "unseen"))
    p.io.lose()
    p.pad.entry["controller"] = "joycon-r"
    point(p, *params_for(p.one, 3))
    assert [b.source for b in rows(p)] == ["axis:LX", "axis:LY", "axis:RT"]
    undo.install(None)

    # a pair moves its param both ways and comes back
    p = _rig(_home(tmp_path, "pair"), MODELS["edge"])
    clear_buttons(p.one)
    pids = point(p)
    pid = rows(p)[6].target
    assert pid == pids[6]
    q = p.one.reg[pid]
    q.set_norm(0.5)
    for hat, want in ((lanes.HAT_UP, 1.0), (lanes.HAT_DOWN, 0.0), (0, 0.5)):
        for _ in range(3):
            step(p, hat=hat)
        assert q.eff_norm == pytest.approx(want, abs=1e-6)
    undo.install(None)

    # a press cycles the dropdown and the choice stays
    p = _rig(_home(tmp_path, "dropdown"), MODELS["xbox"])
    clear_buttons(p.one)
    drop = dropdowns_for(p.one, 1)[0]
    point(p, drop)
    assert [(b.source, b.target) for b in rows(p)] == [("pad:LB", drop)]
    q = p.one.reg[drop]
    q.set(0)
    n = len(q.names)
    for want in [*range(1, n), 0]:              # each press the next choice, wrapping
        step(p, held=(gamepad.LB,))
        assert q.value == want
        for _ in range(3):                      # held, then let go: it stays
            step(p, held=(gamepad.LB,))
        step(p)
        assert q.value == want
    undo.install(None)


def test_the_pad_in_hand_holds_node_mode(tmp_path):
    # two real pads of player 1, the x360 listed first and unplugged
    p = _rig(_home(tmp_path, "unplugged"), MODELS["x360"], second=MODELS["joycon-l"])
    assert p.meta.players.player_of(SECOND).number == 1
    p.io.lose()
    pid = point(p, *params_for(p.one, 1))[0]
    assert [h.role for h in p.nd1.held()] == [SECOND]
    assert rows(p, ROLE) == [] and [b.source for b in rows(p, SECOND)] == ["axis@p2:LX"]
    assert p.nd1.refusal(ROLE, a_node(p.one)) == node_desk.NOT_FIRST_PAD.format(role=ROLE, player=1)
    assert p.devs.live_adapter("gamepad") is p.io2          # what the window draws
    q = p.one.reg[pid]
    q.set_norm(0.5)
    for _ in range(3):
        step(p, push(lx=1.0), pad=p.pad2)
    assert q.eff_norm == pytest.approx(1.0, abs=1e-6)
    p.io.source = "usb"                                       # plugged back: first listed again
    assert [h.role for h in p.nd1.held()] == [ROLE] and rows(p, SECOND) == []
    undo.install(None)

    # with none in hand it is the first listed
    p = _rig(_home(tmp_path, "none"), second=MODELS["joycon-l"])
    p.io.lose()
    p.io2.lose()
    point(p, *params_for(p.one, 1))
    assert [h.role for h in p.nd1.held()] == [ROLE]
    undo.install(None)


def test_node_mode_stands_the_camera_down_only_on_the_axes_it_holds(rig, tmp_path):
    # the camera yaw stops on the held axis while pitch still orbits
    point(rig, *params_for(rig.one, 1))             # LX alone
    reg = rig.one.reg
    yaw, pitch = reg["shape.1.orientation.y"].base, reg["shape.1.orientation.x"].base
    for _ in range(5):
        step(rig, push(lx=1.0, ly=1.0))
    assert reg["shape.1.orientation.y"].base == pytest.approx(yaw, abs=1e-9)
    assert reg["shape.1.orientation.x"].base != pytest.approx(pitch, abs=1e-6)

    # leaving gives the stick back to the view
    rig.patch.leave_node_mode(1, "gamepad")
    yaw = reg["shape.1.orientation.y"].base
    for _ in range(5):
        step(rig, push(lx=1.0))
    assert reg["shape.1.orientation.y"].base != pytest.approx(yaw, abs=1e-6)
    undo.install(None)

    # a Joy-Con's stick reads NaN with the totem off, so a claim on it would be dead with the
    # view orbiting under it: it stands down where the mode holds it, and the pad window asks
    # the same
    for model in ("joycon-l", "joycon-r"):
        p = _rig(_home(tmp_path, model), MODELS[model])
        reg = p.one.reg
        pid = point(p, *params_for(p.one, 1))[0]
        q = reg[pid]
        q.set_norm(0.5)
        yaw, pitch = reg["shape.1.orientation.y"].base, reg["shape.1.orientation.x"].base
        for _ in range(4):
            step(p, push(lx=1.0, ly=1.0))
        assert q.eff_norm == pytest.approx(1.0, abs=1e-6)
        assert reg["shape.1.orientation.y"].base == pytest.approx(yaw, abs=1e-9)
        assert reg["shape.1.orientation.x"].base != pytest.approx(pitch, abs=1e-6)   # LY, unheld, orbits
        quiet = p.pad.quiet_stick(MODELS[model], reg, p.one.router)
        assert gamepad.AX_LX not in quiet and gamepad.AX_LY in quiet
        assert p.pad.quiet_stick(MODELS[model], reg) == quiet               # as the window asks
        p.patch.leave_node_mode(1, "gamepad")
        assert p.pad.quiet_stick(MODELS[model], reg, p.one.router) == gamepad.left_stick_lanes()
        undo.install(None)

    # only what the mode holds stands down: a learned route on the other axis is left alone
    p = _rig(_home(tmp_path, "route"), MODELS["joycon-l"])
    t, reg = p.one.table, p.one.reg
    aim = params_for(p.one, 1)[0]
    t.set_routes([*t.routes(), Binding("axis:LY", aim, "push", 1.0)])
    q = reg[aim]
    q.set_norm(0.5)
    pid = point(p, *params_for(p.one, 1, skip=(aim,)))[0]
    assert [b.source for b in rows(p)] == ["axis:LX"] and rows(p)[0].target == pid
    for _ in range(3):
        step(p, push(ly=1.0))
    assert q.eff_norm == pytest.approx(0.5, abs=1e-6)
    undo.install(None)
