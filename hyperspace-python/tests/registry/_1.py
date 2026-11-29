"""Helpers the registry batch-1 test files share: a registry over the real controls with one
TEXT param added, and one modulation frame."""

from types import SimpleNamespace

import pytest
from support.params import make
from support.totem import FakePad
from support.totem import rig as totem_rig
from support.ui_shell import build_rig

from hyperspace import gamepad, routing
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.control import Control
from hyperspace.pads import models
from hyperspace.params import build_meta, build_patch
from hyperspace.view import ViewState

JOYCON = models.MODELS["joycon-l"]


@pytest.fixture(name="rig")
def modulation_rig(tmp_path):
    reg, view, *rest = make(tmp_path)
    # a file-path param: the registry declares no TEXT param of its own,
    # so the kind is held to its contract on one declared here
    view.test_file = ""
    reg.text("view.test_file", "Test file", lambda: view.test_file,
             lambda v: setattr(view, "test_file", v), group="view")
    return (reg, view, *rest)


def frame(reg, *mods):
    """One frame: every source calls modulate, then the registry applies."""
    for p, u in mods:
        p.modulate(u)
    reg.apply()


@pytest.fixture(name="shell_rig")
def panel_rig(tmp_path):
    """The panel's own registry (headless imgui)."""
    with build_rig(tmp_path) as r:
        yield r


def full_registry(tmp_path):
    """Every param the app registers: build_registry, the hands setup, the
    clock, the LFOs, the render window's output and the desk's own pair
    over a table (headless)."""
    from hyperspace import hands, lfo, routing, tempo
    from hyperspace.overlay import Output

    reg = make(tmp_path)[0]
    routing.register_desk(reg, routing.Bindings())
    hands.register(reg, hands.HandSettings())
    clock = tempo.Clock()
    tempo.register(reg, clock)
    lfo.register(reg, lfo.LFOs(), clock)
    Output(None, None).register(reg)
    return reg


def two_decks():
    """A meta registry and two deck registries over it."""
    chain = Analyzer(Analyser())
    meta_reg = build_meta(Control(chain), SimpleNamespace(chain=chain))
    return meta_reg, build_patch(ViewState(), meta_reg=meta_reg), \
        build_patch(ViewState(), meta_reg=meta_reg)


def layout_rig(model=JOYCON):
    """A real router and table over the factory's pad rows, and a pad of `model`."""
    reg, state, _ = totem_rig()
    table = routing.Bindings([
        routing.Binding("pad:S", "view.faces", "toggle"),
        routing.Binding("pad:LB", "view.shape", "step", -1.0),
        routing.Binding("pad:RB", "view.shape", "step", 1.0),
        routing.Binding("pad:VIEW", "tempo.tap", "fire"),
        routing.Binding("pad:LSTICK", "view.points", "toggle"),     # an old row: not heard
        routing.Binding("pad:LP", "view.lines", "toggle"),
        routing.Binding("pad:MENU", "view.lines", "toggle"),
    ])
    router = routing.Router(reg, table)
    pad = FakePad()
    pad.model = model
    pad.buttons_named = {**gamepad.BUTTONS, "LP": models.LP, "RP": models.RP}
    return reg, state, router, pad
