"""Helpers the routing-4 batch shares: two decks with two players' pads, as the
app builds them, and a pad that can hold a frame."""

import pytest
from support.meta_controller import _pointed
from support.totem import FakePad
from support.undo import boot

from hyperspace import devices, gamepad, undo

DT = 1 / 60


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


@pytest.fixture()
def players_rig(tmp_path):
    """Two decks, player 1's pad and player 2's pad, all on air: one registry over
    one set of sources."""
    p = _pointed(boot(tmp_path / "home"))
    one = p.one
    ctx = devices.Context(reg=one.reg, table=one.table)
    p.pad1, p.pad2 = Stick(), Stick()
    first = devices.PadDevice("pad", None, ctx, io=p.pad1)
    second = devices.PadDevice("p2", None, ctx, io=p.pad2)
    second.qualify("p2")
    p.devs = devices.DeviceRegistry(devices=[first, second], ctx=ctx)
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
