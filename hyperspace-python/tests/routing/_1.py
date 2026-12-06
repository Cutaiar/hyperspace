"""Helpers the routing-1 batch shares: two decks with two players' pads and a
hands device, as the app builds them."""

import pytest
from support.meta_controller import _pointed
from support.totem import FakePad
from support.undo import boot

from hyperspace import devices, gamepad, undo
from hyperspace.routing import TURN_OP, Binding

DT = 1 / 60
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
    air: one registry over one set of sources."""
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


def turning(rig):
    """Both decks carry a turn of the hand's room yaw onto shape.1.orientation.y, clutched by the
    grab; the hands are player 1's, the grab closed."""
    meta, one, two = rig.meta, rig.one, rig.two
    for d in (one, two):
        d.table.set_routes([*d.table.routes(), Binding(YAW, "shape.1.orientation.y", TURN_OP, 1.0, when=GRAB)])
    rig.hands.grab = 1.0
    meta.register("hands", 2)
    return meta, one, two
