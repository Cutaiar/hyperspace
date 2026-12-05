"""Helpers the routing-6 batch shares: two decks with two players' pads and a
hands device, the meta undo stack's driving helpers, and a registry whose
controllers report when they were reopened."""


import pytest
from support.meta_controller import _pointed
from support.totem import FakePad
from support.undo import boot

from hyperspace import app, devices, gamepad, poi, totem, undo
from hyperspace.players import THERE
from hyperspace.routing import Binding

DT = 1 / 60
PX, PY = "shape.1.position.x", "shape.1.position.y"
ONE_STICK, TWO_STICK = "axis:LX", "axis@p2:LX"
YAW, GRAB = "hand:right.room.yaw", "hand:right.grab"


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
def rig(tmp_path):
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
            for d in p.meta.decks:             # both decks, each on its own rows
                d.router.modulate(None, DT, p.now)
                d.reg.apply()
    p.frame = frame
    yield p
    undo.install(None)


@pytest.fixture()
def shared(rig):
    """The rig with the totem and the poi registered on deck 1 and shared with deck 2."""
    state, swing = totem.TotemState(), poi.PoiState()
    totem.register(rig.one.reg, state)
    poi.register(rig.one.reg, swing, {})
    app._share_experiments(rig.one.reg, rig.two.reg, poi_cfg={})
    rig.state, rig.swing = state, swing
    return rig


def routes(deck, *rows):
    deck.table.set_routes([*deck.table.routes(), *(Binding(s, t, "push", 1.0) for s, t in rows)])


def two_patches(rig):
    """Deck 1 and deck 2 differ: each names player 1 on one param, player 2 on the other."""
    routes(rig.one, (ONE_STICK, PX), (TWO_STICK, PY))
    routes(rig.two, (ONE_STICK, PY), (TWO_STICK, PX))
    rig.frame()


def pans(deck):
    return deck.reg[PX].value, deck.reg[PY].value


def pad_role(role):
    return {"role": role, "kind": "gamepad", "enabled": True, "usb": False}


# ---------------------------------------------------------------- the meta undo stack

def here_meta(rig):
    """Pressing over the player board, and the settle helper on the rig."""
    undo.where(lambda: undo.BOARD)
    rig.tick = lambda n=30: settle(rig, n)


def settle(rig, n):
    """Past the settle time: each stack ticked, and the meta controller's own tick."""
    for _ in range(n):
        rig.now += DT
        for stack in rig.meta.stacks:
            stack.tick(rig.now)
        rig.meta.tick(rig.now, DT)


def z(rig):
    rig.one.reg["edit.undo"].fire()


def shift_z(rig):
    rig.one.reg["edit.redo"].fire()


def by_hand(rig, move, *args):
    """The board's road: the person's own move, past the settle time."""
    undo.by_hand(True)
    move(*args)
    undo.by_hand(False)
    rig.tick()


def away(rig, **where):
    """`presence` by role: `away(rig, hands=UNPLUGGED)`; the dict stays to be changed."""
    rig.meta.presence = lambda role: where.get(role, THERE)
    return where


def tune(rig):
    """A change on the meta stack that is no move: a hands setting, past the settle time."""
    undo.by_hand(True)
    rig.one.reg["hands.smooth"].step(3)
    rig.tick(1)
    undo.by_hand(False)
    rig.tick()


class Reopening:
    """A pad's adapter: not `on` until a poll finds it, as `gamepad.Pad` is."""

    on = False

    def poll(self):
        self.on = True


def reopening_rig(rig, monkeypatch, clock):
    """Real entries through a real `apply`; `poll` a registry poll's worth of finding."""
    def opened(self):
        self.io = Reopening()
    monkeypatch.setattr(devices.PadDevice, "open", opened)
    meta, pads = rig.meta, [pad_role("pad"), pad_role("second")]
    ctx = devices.Context(reg=rig.one.reg, table=rig.one.table, players=meta.players)
    devs = devices.DeviceRegistry([], ctx, clock=lambda: clock[0])
    devs.apply(pads)
    for d in devs:
        d.io.on = True
    meta.players.tell(("pad", "second"), ("pad",))
    meta.on_players.append(lambda: devs.apply(devs.entries))
    meta.presence = devs.presence
    return devs
