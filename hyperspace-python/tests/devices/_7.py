"""Helpers the pad tests of this part share: a router and layout rig over a fake
motion pad, the recorded Joy-Con driven through the pad device, a Sony reader the pad
reads, and an armed Learn that keeps what it lands."""

from __future__ import annotations

from types import SimpleNamespace as NS

from support.pads_joycon_real import calibration as joycon_calibration
from support.pads_joycon_real import windows as joycon_windows
from support.pads_nintendo import joycon_pad
from support.pads_sony import CALIBRATION, usb_report
from support.totem import DT, FakePad, ShimRouter
from support.totem import rig as totem_rig

import hyperspace.gamepad as gp
from hyperspace import gamepad, routing
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.control import Control
from hyperspace.devices import Context, PadDevice
from hyperspace.learn import Learn
from hyperspace.library import Library
from hyperspace.pads import models, sony
from hyperspace.params import build_registry
from hyperspace.render import ViewState

JOYCON, EDGE = models.MODELS["joycon-l"], models.MODELS["edge"]


def learn_rig(home):
    """A registry, the table at `home`/bindings.json, its router and a Learn, over a
    scratch library of their own at `home`: a fresh rig for a test that needs two."""
    home.mkdir()
    chain = Analyzer(Analyser())
    reg = build_registry(ViewState(), Control(chain), NS(chain=chain), Library(home).install)
    path = home / "bindings.json"
    table = routing.Bindings.load(path)
    router = routing.Router(reg, table)
    return NS(reg=reg, table=table, router=router, path=path,
              learn=Learn(reg, table, lane=router.lane))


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
        routing.Binding("pad:LP", "shape.1.lines", "toggle"),          # the ridiculous one
        routing.Binding("pad:MENU", "shape.1.lines", "toggle"),
        *table_rows,
    ])
    router = routing.Router(reg, table)
    pad = FakePad()
    pad.model = model
    pad.buttons_named = {**gamepad.BUTTONS, "LP": models.LP, "RP": models.RP}
    return reg, state, router, pad


def press(router, pad, name):
    pad.frame(hold=(name,))
    router.pad(pad, buttons=True)
    pad.frame()
    router.pad(pad, buttons=True)


def stick_rig(model=JOYCON):
    """A route on the stick, a stick pushed right, the real router and device."""
    reg, _, router, pad = layout_rig(model, [routing.Binding("axis:0", "shape.1.position.x", "push")])
    pad.axis = lambda i: 1.0 if i == gamepad.AX_LX else 0.0
    pad.lanes = lambda: [1.0, 0.5, 0.5, 0.5, 0.0, 0.0]
    dev = PadDevice("joy", {}, Context(reg=reg), io=pad)
    dev._dt = DT
    return reg, router, pad, dev


def lane(router):
    return float(router.sources.feeds["axis"][gamepad.AX_LX])


def driven(name, totem_on=False):
    """One of the owner's button and stick recordings through the real pad
    and the pad device, as a frame runs them: the registry, the buttons seen
    down, the rows' last keywords."""
    reg, _, _ = totem_rig()
    pad, reader = joycon_pad()
    reader.calibration = joycon_calibration()
    dev = PadDevice("joy", {}, Context(reg=reg), io=pad)
    dev._dt = DT
    router = ShimRouter(reg)
    reg["totem.on"].set(totem_on)
    down: set[str] = set()
    tape = {"S": "A", "N": "Y", "E": "B", "W": "X"}.get(name, name)   # (the tape's own words)
    for _t, r in joycon_windows()[tape]:
        reader._take(r)
        pad.poll(dt=DT)
        down |= {n for n, code in pad.buttons_named.items() if pad.down(code)}
        dev.act(router)
    return reg, down, router.calls[-1]


class ArmedLearn:
    """A Learn armed for a button, keeping what it lands."""

    learning = "shape.1.faces"

    def __init__(self):
        self.got = []

    def target_for(self, x):
        return None                         # buttons only

    def routable(self, target):
        return target is not None

    def accepts(self, s):
        return True

    def learn_pad_button(self, s):
        self.got.append(s)


def device(reg, role="pad"):
    dev = PadDevice(role, {}, Context(reg=reg), io=FakePad())
    dev._dt = DT
    return dev


class FakeReader:
    """What `Pad` reads from the hub: a model, a link, the latest frame."""

    road = "hid"

    def __init__(self, model="edge", transport="usb"):
        self.model = models.MODELS[model]
        self.transport = transport
        self.calibration = sony.calibration(CALIBRATION)
        self.report = bytes(usb_report())
        self.sent: list = []

    def latest(self):
        return sony.decode(self.report, bluetooth=self.transport == "bluetooth")

    def send(self, effects):
        self.sent.append(effects)


def sony_pad(monkeypatch, reader, controller="any"):
    """A Pad on the hid road: no GLFW joystick, `reader` lent."""
    monkeypatch.setattr(gp.glfw, "joystick_present", lambda j: False)
    pad = gp.Pad(hid=True, controller=controller)
    pad._hid_reader = lambda: reader
    return pad
