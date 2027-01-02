"""Helpers the routing-3 batch shares: the key and pad stand-ins the Router is
driven with, a two-deck rig with pads and a hands device, a node-mode pad rig,
and the factory-table helpers."""

from __future__ import annotations

import dataclasses

import mido
import numpy as np
import pytest
from support.analyzer import feed
from support.meta_controller import _pointed
from support.presses import deliver
from support.routing import legacy6_routes
from support.totem import FakePad as TotemPad
from support.totem import rig as totem_rig
from support.undo import boot

from hyperspace import devices, gamepad, node_desk, nodemode, padwire, routing, undo
from hyperspace.pads import models
from hyperspace.params import CHASE_PARAM
from hyperspace.routing import Binding, Bindings

DT = 1 / 60
JOYCON, EDGE = models.MODELS["joycon-l"], models.MODELS["edge"]


# ---------------------------------------------------------------- the factory table

def meta_rows() -> list[Binding]:
    """The factory table's rows the meta controller keeps (`meta.desk`)."""
    return [b for b in Bindings.factory().bindings if routing.is_meta_row(b)]


def house(**kw) -> Bindings:
    """The factory table with the house presets' performer rows."""
    t = Bindings.factory(**kw)
    t.set_routes(legacy6_routes())
    return t


# ---------------------------------------------------------------- keys and pads

class Keys:
    """app.Keys as Router.keys sees it: `pressed` is an edge asked per key, and
    `shift()` / `super()` / `control()` the modifier state."""

    def __init__(self, hits=(), mods=()):
        self.hits, self.mods = set(hits), set(mods)
        self.asked: list[int] = []

    def pressed(self, key: int) -> bool:
        self.asked.append(key)
        return key in self.hits

    def shift(self) -> bool:
        return "SHIFT" in self.mods

    def super(self) -> bool:
        return "SUPER" in self.mods

    def control(self) -> bool:
        return "CONTROL" in self.mods


class KeysWithoutControl:
    """A keys object that has no `control()`: that modifier reads as not held."""

    def __init__(self, hits=(), mods=()):
        self.hits, self.mods = set(hits), set(mods)
        self.asked: list[int] = []

    def pressed(self, key: int) -> bool:
        self.asked.append(key)
        return key in self.hits

    def shift(self) -> bool:
        return "SHIFT" in self.mods

    def super(self) -> bool:
        return "SUPER" in self.mods


class FakePad:
    """Every hit is a fresh press this frame; nothing is ever let go."""

    on = True

    def __init__(self):
        self.hits: set[int] = set()
        self.hat = 0

    def pressed(self, b: int) -> bool:
        return b in self.hits

    down = pressed

    def released(self, b: int) -> bool:
        return False

    def hat_pressed(self, bit: int) -> bool:
        return bool(self.hat & bit)

    def hat_released(self, bit: int) -> bool:
        return False

    def lanes(self) -> list[float]:
        return [0.5, 0.5, 0.5, 0.5, 0.0, 0.0]


class TwoPadsPad(FakePad):
    """FakePad with edges and a publish, so a frame can be held."""

    def __init__(self):
        super().__init__()
        self.prev: set[int] = set()

    def publish(self, router, scheme="axis"):
        gamepad.publish(router, scheme)

    def pressed(self, b: int) -> bool:
        return b in self.hits and b not in self.prev

    def down(self, b: int) -> bool:
        return b in self.hits

    def lanes(self) -> list[float]:
        return [0.5, 0.5, 0.5, 0.5, 0.0, 1.0]


# ---------------------------------------------------------------- the Joy-Con layout rig

def layout_rig(model=JOYCON, table_rows=()):
    """A real router and table over the factory's pad rows, and a pad of
    `model` that holds what `press` says."""
    reg, state, _ = totem_rig()
    table = routing.Bindings([
        routing.Binding("pad:S", "shape.1.faces", "toggle"),
        routing.Binding("pad:LB", "shape.1.form", "step", -1.0),
        routing.Binding("pad:RB", "shape.1.form", "step", 1.0),
        routing.Binding("pad:VIEW", "tempo.tap", "fire"),
        routing.Binding("pad:LSTICK", "shape.1.points", "toggle"),     # an old row: not heard
        routing.Binding("pad:LP", "shape.1.lines", "toggle"),
        routing.Binding("pad:MENU", "shape.1.lines", "toggle"),
        *table_rows,
    ])
    router = routing.Router(reg, table)
    pad = TotemPad()
    pad.model = model
    pad.buttons_named = {**gamepad.BUTTONS, **models.EXTRAS}
    return reg, state, router, pad


def press(router, pad, name):
    pad.frame(hold=(name,))
    deliver(router, pad, buttons=True)
    pad.frame()
    deliver(router, pad, buttons=True)


def saved(reg):
    """Counts `preset.save_new` firing, in place of the real save."""
    fired = []
    p = reg.get("preset.save_new")
    if p is None:
        reg.trigger("preset.save_new", "Save new", lambda: fired.append(1), group="preset")
    else:
        p.fire = lambda: fired.append(1)
    return fired


def hold_menu(router, pad, seconds):
    pad.frame(hold=("MENU",))
    deliver(router, pad, now=100.0, buttons=True)
    pad.frame(hold=("MENU",))
    deliver(router, pad, now=100.0 + seconds, buttons=True)
    pad.frame()
    deliver(router, pad, now=100.0 + seconds + 0.01, buttons=True)


def momentary_layout(button="LB", target="shape.1.points", table_rows=()):
    """A Joy-Con whose layout holds one momentary row."""
    model = dataclasses.replace(JOYCON, id="test-momentary",
                                layout=((button, target, "momentary", 1.0),))
    return layout_rig(model, table_rows)


# ---------------------------------------------------------------- the base chase on a table

class ChasePad:
    """One button on a pad, read as `Router.pad` reads it."""

    def __init__(self):
        self.on, self.is_down, self.was_down, self.hat = True, False, False, 0

    def lanes(self):
        return None

    def down(self, _code):
        return self.is_down

    def pressed(self, _code):
        return self.is_down and not self.was_down

    def released(self, _code):
        return self.was_down and not self.is_down

    def hat_pressed(self, _code):
        return False

    def hat_released(self, _code):
        return False


def note(on: bool, number: int = 94, channel: int = 0):
    kind = "note_on" if on else "note_off"
    return mido.Message(kind, channel=channel, note=number, velocity=127 if on else 0)


def row_on_desk(rig, src: str = "note:0:94") -> Binding:
    """A person's row on a desk button, as `meta.desk` may hold one."""
    return rig.table.add(Binding(src, CHASE_PARAM, "momentary"))


@pytest.fixture()
def chase_rig(tmp_path):
    return boot(tmp_path / "home")


# ---------------------------------------------------------------- two decks, a meta controller

@pytest.fixture()
def pointed_rig(tmp_path):
    yield _pointed(boot(tmp_path / "home"))
    undo.install(None)


class HeldPad:
    """Every button held, pressed or let go together, as the test says; sticks at rest."""

    on, hat = True, 0
    dt_hint = 0.0
    is_down, was_down = True, False

    def poll(self):
        pass

    def lanes(self):
        return None

    def down(self, _b):
        return self.is_down

    def pressed(self, _b):
        return self.is_down and not self.was_down

    def released(self, _b):
        return self.was_down and not self.is_down

    def hat_pressed(self, _bit):
        return False

    hat_released = hat_pressed

    def axis(self, _i):
        return 0.0

    def trigger(self, _i):
        return 0.0


PX, PY = "shape.1.position.x", "shape.1.position.y"
ONE_STICK, TWO_STICK = "axis:LX", "axis@p2:LX"
YAW, GRAB = "hand:right.room.yaw", "hand:right.grab"


class Stick(TotemPad):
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
        super().__init__(role, {}, devices.Context())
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
            for d in p.meta.decks:             # app.frame's pass: both, each on its own rows
                d.router.modulate(DT, p.now)
                d.reg.apply()
    p.frame = frame
    yield p
    undo.install(None)


def two_patches(rig):
    """Deck 1 and deck 2 differ: each names player 1 on one param, player 2 on the other."""
    one, two = rig.one, rig.two
    for deck, rows in ((one, ((ONE_STICK, PX), (TWO_STICK, PY))),
                       (two, ((ONE_STICK, PY), (TWO_STICK, PX)))):
        deck.table.set_routes([*deck.table.routes(),
                               *(Binding(s, t, "push", 1.0) for s, t in rows)])
    rig.frame()


def pan_bases(deck):
    return deck.reg[PX].base, deck.reg[PY].base


def here_meta(rig):
    undo.where(lambda: undo.BOARD)
    rig.tick = lambda n=30: settle(rig, n)


def settle(rig, n):
    """Past the settle time: each stack ticked, and the meta controller's own tick."""
    for _ in range(n):
        rig.now += DT
        for stack in rig.meta.stacks:
            stack.tick(rig.now)
        rig.meta.tick(rig.now, DT)


def undo_once(rig):
    rig.one.reg["edit.undo"].fire()


def by_hand(rig, move, *args):
    """The board's road: the person's own move, past the settle time."""
    undo.by_hand(True)
    move(*args)
    undo.by_hand(False)
    rig.tick()


# ---------------------------------------------------------------- node mode on a pad

AT_REST = (0.0, 0.0, 0.0, 0.0, -1.0, -1.0)
ROLE = "pad"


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


@pytest.fixture()
def node_rig(tmp_path):
    p = _pointed(boot(tmp_path / "home"))
    ctx = devices.Context(reg=p.one.reg, table=p.one.table)
    p.io = StandIn()
    p.pad = devices.PadDevice(ROLE, {}, ctx, io=p.io)
    p.pad._dt = DT
    p.devs = devices.DeviceRegistry(devices=[p.pad], ctx=ctx)
    ctx.devices = p.devs
    p.devs.point(p.meta.pointer, p.meta.panel_pointer)
    node_desk.install(p.meta, p.devs)
    p.nd1, p.nd2 = p.one.table.node_desk, p.two.table.node_desk
    p.patch = p.one.loaded_patch
    yield p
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
    """A node `deck`'s patch can point at."""
    return min(deck.loaded_patch._pointable())


def point(p, *pids, deck=None, player=1, node=None):
    """Player `player`'s pad on a node holding `pids` (default: plenty) of `deck`."""
    deck = deck or p.one
    pids = list(pids) or params_for(deck)
    deck.loaded_patch.node_params = lambda _n: pids
    assert deck.loaded_patch.point_node_mode(player, "gamepad", node or a_node(deck)) is None
    return pids


def step(p, axes=AT_REST, deck=None, *, held=(), hat=0, pad=None):
    """One frame: the pad's rows and steering job, then the pass, then the land."""
    deck = deck or p.one
    pad = pad or p.pad
    pad.io.frame(axes, held, hat)
    pad.act(deck.router)
    feed(deck.router, np.zeros(32))
    deck.router.modulate(DT, 100.0)
    deck.reg.apply()
