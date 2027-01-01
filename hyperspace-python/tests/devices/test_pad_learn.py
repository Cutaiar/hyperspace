# ruff: noqa: F811 — `rig` and `pair_rig` are support fixtures taken as arguments
"""Learn pad: a button, a stick, a trigger, a dial sector, a touch, a tilt or a
pair completes it, a second pad's learns land under its role, and a learn leaves
alone what the pad's totem, poi or layout holds."""

import json
import math
import struct
from types import SimpleNamespace as NS

import pytest
from support.pad_learn import ScriptedPad, rig  # noqa: F401
from support.pads_sony import usb_report
from support.paired_axes import ScriptedPad as PairPad
from support.paired_axes import press
from support.paired_axes import rig as pair_rig  # noqa: F401
from support.poi import rig as poi_rig
from support.presses import learn_from
from support.totem import ShimRouter
from support.totem import rig as totem_rig

import hyperspace.gamepad as gp
from devices._7 import ArmedLearn, FakeReader, device, layout_rig, learn_rig, sony_pad
from hyperspace import devices, totem
from hyperspace.devices import Context, PadDevice
from hyperspace.learn import (
    BARE_WANTS,
    KEEP_BOTH,
    PAIR_SPRING_WANT,
    PAIR_WANT,
    PUSH_DEPTH,
    TAKE_OVER,
    settle_pair,
)
from hyperspace.motion import DEFAULT_ROUTE_FEEL
from hyperspace.pads import lanes


def on_file(path) -> list[dict]:
    return json.loads(path.read_text())["bindings"]


def at(deg: float, r: float = 1.0) -> tuple[float, float]:
    """(x, y), right and up, of a stick `deg` clockwise from straight up."""
    t = math.radians(deg)
    return r * math.sin(t), r * math.cos(t)


def _second(d):
    d.qualifier = d.role
    return d


def test_a_stick_learns_a_centred_push_route_past_learn_travel(rig):
    pad, lrn, t = ScriptedPad(), rig.learn, rig.table
    lrn.arm("shape.1.orientation.y", "pad")
    pad.frame(axes=[0.3, 0, 0, 0, -1, -1])          # inside LEARN_TRAVEL: nothing yet
    assert learn_from(pad, lrn) is False and lrn.learning == "shape.1.orientation.y"
    pad.frame(axes=[1.0, 0, 0, 0, -1, -1])
    learn_from(pad, lrn)
    b = t.owner("shape.1.orientation.y")
    assert (b.source, b.op, b.value) == ("axis:LX", "push", PUSH_DEPTH)
    assert not any(d.get("source") == "axis:LX" for d in on_file(rig.path)) \
        if rig.path.exists() else True             # a route is the loadable patch's, not the meta controller's

    # a trigger is a push about the base, as deep as the headroom above it
    t.set_routes([])
    amp = rig.reg["instances.1.amplitude"]
    lrn.arm("instances.1.amplitude", "pad")
    pad.frame(axes=[0, 0, 0, 0, -1, 1.0])
    learn_from(pad, lrn)
    b = t.owner("instances.1.amplitude")
    assert (b.source, b.op, b.rest) == ("axis:RT", "push", None)
    assert b.value == pytest.approx(max(1.0 - amp.norm, PUSH_DEPTH))

    # a stick that is no dial still learns its axis
    t.set_routes([])
    pad.frame()
    lrn.arm("instances.1.amplitude", "pad")
    pad.frame(axes=[1.0, 0.0, 0.0, 0.0, -1.0, -1.0])
    learn_from(pad, lrn)
    assert [b.source for b in t.routes()] == ["axis:LX"]

    # a dialed stick learns the sector it points into
    t.set_routes([])
    pad.frame()
    lrn.arm("instances.1.amplitude", "pad")
    x, y = at(135)
    pad.frame(axes=[x, -y, 0.0, 0.0, -1.0, -1.0])            # down-right
    learn_from(pad, lrn, dials=lambda: {"L"})
    assert [(b.source, b.target) for b in t.routes()] == [("axis:L.SE", "instances.1.amplitude")]


def test_a_second_pads_learns_land_its_qualified_rows_only_from_it(rig, tmp_path):
    # a second pad's rows carry its role (``pad@p2:S``, ``axis@p2:LX``), the primary's stay
    # unqualified
    two, lrn, t = ScriptedPad(), rig.learn, rig.table
    lrn.arm("shape.1.points", "pad")
    two.frame()
    two.frame(held={gp.A})
    assert learn_from(two, lrn, role="p2") is True
    assert [(b.source, b.op) for b in t.bindings if b.target == "shape.1.points"
            and b.source.startswith("pad@")] == [("pad@p2:S", "toggle")]
    assert any(d.get("source") == "pad@p2:S" for d in on_file(rig.path))   # the meta controller's
    assert any(b.source == "pad:S" for b in t.bindings)                   # the primary's stays
    lrn.arm("shape.1.orientation.y", "pad")
    two.frame(axes=[1.0, 0, 0, 0, -1, -1])
    learn_from(two, lrn, role="p2")
    b = t.owner("shape.1.orientation.y")
    assert (b.source, b.op, b.value) == ("axis@p2:LX", "push", PUSH_DEPTH)
    lrn.arm("instances.1.amplitude", "pad")
    two.frame(hat=lanes.HAT_DOWN)
    assert learn_from(two, lrn, role="p2") is True
    b = next(b for b in t.bindings if b.target == "instances.1.amplitude" and b.source.startswith("hat"))
    assert (b.source, b.op, b.value) == ("hat@p2:S", "step", -1.0)    # DOWN steps down

    # "Learn p2", the second pad's own want: a press on the primary does not complete it; a
    # press on p2 writes `pad@p2:S`
    rig = learn_rig(tmp_path / "p2")
    lrn, t = rig.learn, rig.table
    one, two = ScriptedPad(), ScriptedPad()
    lrn.devices = devices.DeviceRegistry(devices=[
        devices.PadDevice("pad", io=one), _second(devices.PadDevice("p2", io=two))])
    assert lrn.wants() == ("desk", "pad", "pair", "pair (spring)", "p2")
    lrn.arm("shape.1.points", "p2")
    one.frame()
    one.frame(held={gp.A})
    assert learn_from(one, lrn) is False and lrn.learning == "shape.1.points"
    two.frame()
    two.frame(held={gp.A})
    assert learn_from(two, lrn, role="p2") is True
    assert [b.source for b in t.bindings if b.target == "shape.1.points"
            and b.source.startswith("pad@")] == ["pad@p2:S"]
    assert lrn.accepts("pad@p2:S") is False                 # (it landed: nothing armed)
    lrn.arm("shape.1.points", "p2")
    assert lrn.accepts("pad@p2:E") and lrn.accepts("axis@p2:LX")
    assert not lrn.accepts("pad:E") and not lrn.accepts("axis:LX")


class Armed:
    """The door of a Learn armed for "pad", keeping what it lands."""

    learning = "shape.1.bright"

    def __init__(self):
        self.got: list = []

    def target_for(self, pid):
        return NS(modulatable=True)

    def routable(self, target):
        return target is not None and target.modulatable

    def accepts(self, source):
        return source.partition(":")[0].partition("@")[0] in ("pad", "hat", "axis", "touch",
                                                              "motion")

    def land_button(self, source):
        self.got.append(("button", source))

    def land_lane(self, source, centred=False):
        self.got.append((source, centred))


def test_a_sony_pad_learns_its_back_buttons_touch_pinch_and_tilt(monkeypatch):
    r = FakeReader()
    pad = sony_pad(monkeypatch, r)
    pad.poll(1 / 60)
    r.report = bytes(usb_report(p9=0x80))                   # the right back button
    pad.poll(1 / 60)
    learn = Armed()
    assert gp.learn_from(pad, learn, role="edge")
    assert learn.got == [("button", "pad@edge:RP")]
    # a finger dragged across lands touch:x
    learn = Armed()
    for k in range(12):
        rep = usb_report()
        x = 400 + 100 * k
        memoryview(rep)[33:37] = bytes([4, x & 0xFF, (x >> 8) | (0 << 4), 540 >> 4])
        r.report = bytes(rep)
        pad.poll(1 / 60)
        gp.learn_from(pad, learn)
        if learn.got:
            break
    assert learn.got == [("touch:x", False)]
    # tipped right lands motion:roll, centred
    learn = Armed()
    rep = usb_report()
    struct.pack_into("<3h", rep, 22, -6000, 5000, 0)
    r.report = bytes(rep)
    for _ in range(90):
        pad.poll(1 / 60)
    gp.learn_from(pad, learn)
    assert learn.got == [("motion:roll", True)]

    # a tilt is counted from where the pad was held
    r = FakeReader()
    rep = usb_report()
    t = math.radians(25)
    struct.pack_into("<3h", rep, 22, 0, int(8192 * math.cos(t)), -int(8192 * math.sin(t)))
    r.report = bytes(rep)
    pad = sony_pad(monkeypatch, r)
    for _ in range(90):
        pad.poll(1 / 60)                                  # held at 25 degrees, far edge up
    learn = Armed()
    learn.armed_n = 1
    for _ in range(5):
        gp.learn_from(pad, learn)
    assert learn.got == []                                # a held pad lands nothing
    t = math.radians(55)
    struct.pack_into("<3h", rep, 22, 0, int(8192 * math.cos(t)), -int(8192 * math.sin(t)))
    r.report = bytes(rep)
    for _ in range(90):
        pad.poll(1 / 60)
    gp.learn_from(pad, learn)
    assert learn.got == [("motion:pitch", True)]          # 30 degrees further does


UP, DOWN = lanes.HAT_UP, lanes.HAT_DOWN


def test_a_pair_learn_lands_a_step_row_or_a_spring_route(pair_rig, tmp_path):
    rig = pair_rig
    assert PAIR_WANT in BARE_WANTS and PAIR_SPRING_WANT in BARE_WANTS
    p = rig.reg["shape.1.speed"]
    was = p.position()
    rig.learn.arm(p.id, PAIR_WANT)
    pad = PairPad()
    pad.frame()
    press(rig, pad, 0.0, hat=UP)
    assert rig.learn.learning == p.id          # the + pole: it waits
    assert "+ pole" in rig.learn.last
    press(rig, pad, 0.1, hat=UP)               # the same again is nothing
    assert rig.learn.learning == p.id
    press(rig, pad, 0.2, hat=DOWN)
    assert rig.learn.learning is None
    assert p.position() == was                 # neither learn press stepped it
    # the factory's rows are on those poles: it asks first
    assert not rig.table.of("pair")
    settle_pair(rig.learn.pair_ask, TAKE_OVER, rig.reg)
    row = rig.table.of("pair")
    assert [(b.source, b.target, b.op, b.value) for b in row] == [
        ("pair:hat.N/hat.S", p.id, "step", 1.0)]
    # into the file, as a pad row is
    assert any(r["source"] == "pair:hat.N/hat.S"
               for r in json.loads(rig.path.read_text())["bindings"])
    assert not rig.table.of("hat")             # the factory's two rows on those poles went
    press(rig, pad, 0.3, hat=UP)
    assert p.position() == was + 1
    press(rig, pad, 0.4, hat=DOWN)
    assert p.position() == was

    # a spring pair learn lands a route like a stick
    rig = learn_rig(tmp_path / "spring")
    p = rig.reg["shape.1.speed"]
    rig.learn.arm(p.id, PAIR_SPRING_WANT)
    pad = PairPad()
    pad.frame()
    press(rig, pad, 0.0, held={gp.RB})
    press(rig, pad, 0.1, held={gp.A})
    settle_pair(rig.learn.pair_ask, KEEP_BOTH, rig.reg)    # the factory's RB row
    b = rig.table.owner(p.id)
    assert b is not None and b.source == "pair:RB/S" and b.op == "push"
    assert b.motion == DEFAULT_ROUTE_FEEL
    assert not any(x.source == "pad:RB" and x.target == p.id for x in rig.table.bindings)
    assert any(x.source == "pad:RB" for x in rig.table.bindings)   # a route leaves a button's row


def test_a_desk_learn_ignores_the_pad(rig):
    pad, lrn = ScriptedPad(), rig.learn
    lrn.arm("shape.1.faces", "desk")
    pad.frame()
    pad.frame(held={gp.A}, axes=[1.0, 0, 0, 0, -1, -1])
    assert learn_from(pad, lrn) is False
    assert lrn.learning == "shape.1.faces"


def test_buttons_the_totem_poi_or_layout_hold_learn_nothing():
    # while the totem reads the pad, its buttons and D-pad down learn nothing
    reg, _, _ = totem_rig()
    dev = device(reg)
    router = ShimRouter(reg)
    dev.io.buttons_named["LB"] = gp.LB
    reg["totem.on"].set(True)
    dev.io.frame()
    dev.act(router)                                     # the totem takes this pad
    for b in ("S", "W", "N", "E"):
        dev.io.frame()
        dev.io.frame(hold=(b,))
        learn = ArmedLearn()
        assert dev.learn(learn) is False and learn.got == [], b
    dev.io.frame()
    dev.io.frame(hat=totem.HAT_DOWN)
    learn = ArmedLearn()
    assert dev.learn(learn) is False and learn.got == []
    dev.io.frame()
    dev.io.frame(hold=("LB",))
    learn = ArmedLearn()
    assert dev.learn(learn) is True and learn.got == ["pad:LB"]   # not the totem's: learns
    reg["totem.on"].set(False)
    dev.io.frame()
    dev.io.frame(hold=("S",))
    learn = ArmedLearn()
    assert dev.learn(learn) is True and learn.got == ["pad:S"]    # off: A learns again

    # the poi's reset is held off Learn only when it will drive that pad
    reg, state, _ = poi_rig()
    dev = device(reg)
    dev.io.frame()
    dev.io.frame(hold=("S",))
    learn = ArmedLearn()
    assert dev.learn(learn) is True and learn.got == ["pad:S"]     # poi off: it learns
    reg["poi.on"].set(True)
    dev.io.frame()
    dev.io.frame(hold=("S",))
    learn = ArmedLearn()
    assert dev.learn(learn) is False and learn.got == []   # before act takes it over
    dev.io.frame()
    dev.io.frame(hat=totem.HAT_DOWN)
    learn = ArmedLearn()
    assert dev.learn(learn) is False and learn.got == []
    dev.io.frame()
    dev.io.frame(hold=("W",))
    learn = ArmedLearn()
    assert dev.learn(learn) is True and learn.got == ["pad:W"]     # not the poi's: learns
    state.driving = "other"
    dev.io.frame()
    dev.io.frame(hold=("S",))
    learn = ArmedLearn()
    assert dev.learn(learn) is True and learn.got == ["pad:S"]    # another pad holds it

    # a layout button learns nothing and a free one lands
    reg, _, _, pad = layout_rig()
    dev = PadDevice("joy", {}, Context(reg=reg), io=pad)
    for button in ("LP", "RP", "LSTICK", "VIEW", "SHARE", "LB"):
        pad.frame()
        pad.frame(hold=(button,))
        learn = ArmedLearn()
        assert dev.learn(learn) is False and learn.got == [], button
    pad.frame()
    pad.frame(hold=("S",))
    learn = ArmedLearn()
    assert dev.learn(learn) is True and learn.got == ["pad:S"]

    # on the frame the totem takes the pad none of its buttons learn, while a dead pad still
    # learns pad:S
    reg, state, _ = totem_rig()
    reg["totem.on"].set(True)
    dev = device(reg)
    assert state.driving is None                            # no `act` yet: not taken
    dev.io.frame()
    dev.io.frame(hold=("S",))
    learn = ArmedLearn()
    assert dev.learn(learn) is False and learn.got == []    # it will be, this frame
    dead = device(reg, "p2")
    dead.io.has = lambda cap: False                         # a pad with no sensors live
    dead.io.frame()
    dead.io.frame(hold=("S",))
    learn = ArmedLearn()
    assert totem.will_drive(state, dead.io, "p2") is False
    assert dead.learn(learn) is True and learn.got == ["pad:S"]
    gone = device(reg, "p3")
    gone.io.on = False                                      # a pad gone: no sensors live either
    assert totem.will_drive(state, gone.io, "p3") is False
