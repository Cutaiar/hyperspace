"""Helpers the routing-5 batch shares: a router over a registry and table, two
decks with two players' pads and a hands device, a registry over a shared
controller list, and a pair of decks behind a meta controller."""

from types import SimpleNamespace as NS
from typing import ClassVar

import pytest
from support.meta_controller import _pointed
from support.totem import FakePad
from support.undo import boot

import hyperspace.gamepad as gp
from hyperspace import devicelist, devices, gamepad, lfo, undo
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.control import Control
from hyperspace.deck import Deck, MetaController
from hyperspace.library import Library
from hyperspace.params import build_registry, declare_nodes
from hyperspace.players import FILE, Players
from hyperspace.render import ViewState
from hyperspace.routing import Binding, Bindings, Router

DT = 1 / 60
PX, PY = "shape.1.position.x", "shape.1.position.y"
ONE_STICK, TWO_STICK = "axis:LX", "axis@p2:LX"
YAW, GRAB = "hand:right.room.yaw", "hand:right.grab"


class ScriptedPad(gp.Pad):
    def __init__(self):
        super().__init__()
        self.source = "usb"

    def frame(self, axes=None) -> None:
        self.prev_buttons, self.prev_hat = self.buttons, self.hat
        self.buttons, self.hat = [0] * gp.N_BUTTONS, 0
        self.axes = list(axes) if axes is not None else [0.0, 0.0, 0.0, 0.0, -1.0, -1.0]


@pytest.fixture()
def motion_rig(tmp_path):
    chain = Analyzer(Analyser())
    lib = Library(tmp_path)
    reg = build_registry(ViewState(), Control(chain), NS(chain=chain), lib.install)
    declare_nodes(reg, "instances", ["instances.1"])   # the shape's copies' node
    table = Bindings.load(tmp_path / "bindings.json")
    return NS(reg=reg, table=table, router=Router(reg, table))


@pytest.fixture()
def copy_rig(tmp_path):
    """Two decks behind a meta controller, both stepping every frame."""
    r = boot(tmp_path / "home")
    two = Deck.beside(r.deck, lfos=lfo.LFOs(seed=1))
    meta = MetaController(r.deck, two, mix=r.mix)
    yield NS(r=r, meta=meta, one=r.deck, two=two, chain=r.chain)
    undo.install(None)


class Stick(FakePad):
    """A pad with motion sensors, a left stick to push, and its axes' names."""

    def __init__(self):
        super().__init__()
        self.x = 0.5

    def lanes(self):
        return [self.x, 0.5, 0.5, 0.5, 0.0, 0.0]

    def poll(self):
        pass

    def publish(self, router, scheme="axis"):
        gamepad.publish(router, scheme)

    def press(self, *buttons):
        self.was, self.held = self.held, {gamepad.ALL_BUTTONS.get(b, getattr(gamepad, b, None)) for b in buttons}


class Hands(devices.Base):
    """A hand's lanes, as the hands device feeds them: no presses, one scheme."""

    kind = "hands"
    schemes = feeds = ("hand",)

    def __init__(self, role="hands"):
        super().__init__(role)
        self.io = object()
        self.yaw, self.grab = 0.0, 0.0

    def feed(self, sources):
        sources.names.setdefault("hand", {YAW.partition(":")[2]: 0, GRAB.partition(":")[2]: 1})
        sources.feed("hand", [self.yaw, self.grab])


@pytest.fixture()
def players_rig(tmp_path):
    """Two decks, player 1's pad, player 2's pad and the hands (player 1's), all on
    air, as the app builds them: one registry over one set of sources."""
    p = _pointed(boot(tmp_path / "home"))
    one = p.one
    ctx = devices.Context(reg=one.reg, table=one.table)
    p.pad1, p.pad2 = Stick(), Stick()
    first = devices.PadDevice("pad", None, ctx, io=p.pad1)
    second = devices.PadDevice("p2", None, ctx, io=p.pad2)
    second.qualify("p2")
    p.hands = Hands()
    p.devs = devices.DeviceRegistry(devices=[first, second, p.hands], ctx=ctx)
    p.devs.point(p.meta.pointer, p.meta.panel_pointer)
    one.router.use(p.devs)
    p.now = 0.0

    def frame(n=1):
        for _ in range(n):
            p.pad1.motion.step((0.0, 0.0, 0.0), (0.0, 1.0, 0.0), DT)
            p.pad2.motion.step((0.0, 0.0, 0.0), (0.0, 1.0, 0.0), DT)
            p.now += DT
            p.devs.poll(DT, p.now, router=one.router)
            p.devs.feed(one.sources)
            for d in p.meta.decks:
                d.router.modulate(None, DT, p.now)
                d.reg.apply()
    p.frame = frame
    yield p
    undo.install(None)


def routes(deck, *rows):
    deck.table.set_routes([*deck.table.routes(), *(Binding(s, t, "push", 1.0) for s, t in rows)])


def pad_role(role):
    return {"role": role, "kind": "gamepad", "enabled": True, "usb": False}


def swapped(rig):
    """Roles `pad` and `p2`, each held by the other's player."""
    players = rig.meta.players
    players.hold("pad", 2)
    players.hold("p2", 1)
    ctx = devices.Context(reg=rig.one.reg, table=rig.one.table, players=players)
    pads = [pad_role("pad"), pad_role("p2")]
    made = {d.role: d for d in devices.make_all(pads, ctx)}
    made["pad"].io, made["p2"].io = rig.pad1, rig.pad2
    made["pad"].open = made["p2"].open = lambda: None
    devs = devices.DeviceRegistry(devices=list(made.values()), ctx=ctx)
    devs.point(rig.meta.pointer, rig.meta.panel_pointer)
    rig.one.router.use(devs)
    rig.devs = devs
    return devs


def cable(view, target):
    return next(c for c in view.cables
                if isinstance(c.ref, Binding) and c.ref.target == target)


def swap_step(players, pads):
    made = devices.make_all(pads, devices.Context(players=players))
    assert not [d for d in made if isinstance(d, devices.RefusedDevice)]
    names = [d.qualifier for d in made]
    assert len(names) == len(set(names))        # no two on one lane
    return {d.role: d.qualifier for d in made}


class Counted(devices.Base):
    """A controller that says when it is opened and closed."""

    kind = "counted"
    feeds = ()
    log: ClassVar[list[str]] = []

    def open(self):
        self.io = object()
        Counted.log.append(f"open {self.role}")

    def close(self):
        self.io = None
        Counted.log.append(f"close {self.role}")

    @property
    def status(self):
        return "connected" if self.io is not None else "lost"


def listed(tmp_path, monkeypatch):
    """A real registry over a real list, in a scratch library, on stand-in controllers."""
    Counted.log = []
    real = devices.kinds
    monkeypatch.setattr(devices, "kinds", lambda: {**real(), "gamepad": Counted, "midi": Counted})
    root, home = tmp_path / "Drive", tmp_path / "home"
    root.mkdir()
    home.mkdir()
    seed = [{"role": "pad", "kind": "gamepad"}, {"role": "apc40", "kind": "midi"}]
    store = devicelist.DeviceList(root, home, seed=seed)
    ctx = devices.Context(players=Players(home / FILE))
    reg = devices.DeviceRegistry(store.checked()[0], ctx, store=store)
    reg.open_all()
    Counted.log.clear()
    return NS(root=root, store=store, reg=reg, players=ctx.players)


def watched(r):
    """A whole cycle of the list's worker, then the registry's look."""
    r.store.sync()
    return r.reg.watch()
