"""Helpers the gamepad Learn tests share with other test files."""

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


class ScriptedPad(gp.Pad):
    """A real Pad whose frames are scripted: `frame` sets what is held now."""

    def __init__(self):
        super().__init__()
        self.source = "usb"

    def frame(self, held=(), hat=0, axes=None) -> None:
        self.prev_buttons, self.prev_hat = self.buttons, self.hat
        self.buttons = [1 if i in held else 0 for i in range(padwire.N_BUTTONS)]
        self.hat = hat
        self.axes = list(axes) if axes is not None else [0.0, 0.0, 0.0, 0.0, -1.0, -1.0]


@pytest.fixture()
def rig(tmp_path):
    audio, _ = engine()
    control = Control(audio)
    lib = Library(tmp_path)
    reg = build_registry(ViewState(), control, audio, lib.meta_state)
    declare_nodes(reg, "instances", ["instances.1"])   # the shape's copies' node
    table = Bindings.load(tmp_path / "desk.json")
    router = Router(reg, table)
    return NS(reg=reg, table=table, router=router, path=tmp_path / "desk.json",
              learn=Learn(reg, table, lane=router.lane))
