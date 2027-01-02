"""A scripted pad and a router rig for the paired-axes tests."""

from types import SimpleNamespace as NS

import pytest

import hyperspace.gamepad as gp
from hyperspace import padwire
from hyperspace.control import Control
from hyperspace.learn import Learn
from hyperspace.library import Library
from hyperspace.params import build_registry, declare_nodes
from hyperspace.render import ViewState
from hyperspace.routing import Bindings, Router
from support.analyzer import engine
from support.presses import deliver, learn_from

AT_REST = [0.0, 0.0, 0.0, 0.0, -1.0, -1.0]


class ScriptedPad(gp.Pad):
    """A real Pad whose frames are scripted."""

    def __init__(self):
        super().__init__()
        self.source = "usb"

    def frame(self, held=(), hat=0) -> None:
        self.prev_buttons, self.prev_hat = self.buttons, self.hat
        self.buttons = [1 if i in held else 0 for i in range(padwire.N_BUTTONS)]
        self.hat = hat
        self.axes = list(AT_REST)

    def lose(self) -> None:
        self.source = None
        self.buttons, self.prev_buttons, self.hat, self.prev_hat = [], [], 0, 0


@pytest.fixture()
def rig(tmp_path):
    audio, _ = engine()
    control = Control(audio)
    lib = Library(tmp_path)
    reg = build_registry(ViewState(), control, audio, lib.meta_state)
    declare_nodes(reg, "instances", ["instances.1"])   # the shape's copies' node
    path = tmp_path / "desk.json"
    table = Bindings.load(path)
    router = Router(reg, table)
    return NS(reg=reg, table=table, router=router, path=path,
              learn=Learn(reg, table, lane=router.lane))


def clear_pad_rows(table) -> None:
    for b in table.of("pad", "hat"):
        table.remove(b)


def press(rig, pad, t, **frame) -> None:
    pad.frame(**frame)
    taken = learn_from(pad, rig.learn)
    deliver(rig.router, pad, t, buttons=not taken)
    pad.frame()
    learn_from(pad, rig.learn)
    deliver(rig.router, pad, t + 0.01)
