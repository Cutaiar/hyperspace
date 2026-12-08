"""The desk's analyzer controls on an analyzer node: with the on-air deck's
node the one the desk controls, a band reset, a band patch, a band added or
removed land on the node's params in that deck's registry and one step on
that deck's stack, never on an environment device of the same id. Which band
patch a node is on is its patch's, so it comes back with the loadable. A sink
or the bridge sending ``lane@<id>`` reads the on-air deck's analyzer of that
id when that deck holds one, else the environment's."""

from __future__ import annotations

import json

import numpy as np
import pytest
from built import patch
from support import band_presets
from support.meta_controller import _pointed
from support.undo import boot

from hyperspace import undo
from hyperspace.audio import ENV, Bus
from hyperspace.bridge import Bridge
from hyperspace.routing import SINK_OP, Binding, sink_values

RATE = 48_000.0
BLOCK = 800
DT = 1 / 60
ENGINE = "Bass Engine"          # band.0.pre 1.4, a value off the stock strip
PRE = "band.analyzer.0.pre"


def node(ident="analyzer", source="desk", taps=((1, 1.0),)):
    return {"kind": "analyzer", "id": ident, "source": source,
            "taps": [list(t) for t in taps]}


def loadable(name="A", *nodes, values=None):
    return patch(name, graph={"frame": "wired", "nodes": list(nodes)}, values=values or {})


def _rig(home):
    band_presets.seed(home)
    x = _pointed(boot(home))
    x.audio = x.r.audio
    x.control = x.r.control
    x.meta_reg = x.one.reg.meta_reg
    x.bus = Bus(4, RATE)
    x.audio.attach_bus("desk", x.bus)
    return x


@pytest.fixture()
def x(tmp_path):
    """Deck 2 on air holding node ``analyzer``, the environment's device
    ``analyzer`` beside it: one id, two analyzers."""
    x = _rig(tmp_path / "home")
    x.two.loaded_patch.load_doc(loadable("A", node()))
    x.meta._go_on_air(x.two)
    (x.node,) = x.two.analyzers()
    x.dev = x.audio.analyzer("analyzer")
    assert x.control.lst is x.node and x.dev is not None and x.dev is not x.node
    x.two.undo.clear()
    return x


def _device_pre(x) -> float:
    return float(x.meta_reg[PRE].base)


def test_the_desks_band_reset_resets_the_nodes_band_and_not_the_devices(x):
    x.two.reg[PRE].set(2.5)
    x.meta_reg[PRE].set(2.25)
    x.control.selb = 0
    x.meta_reg["band.reset"].fire()
    stock = x.node.chain.params[0].pre
    assert x.two.reg[PRE].base == pytest.approx(stock) != pytest.approx(2.5)
    assert _device_pre(x) == pytest.approx(2.25), "the device of its id is not touched"


def test_a_band_patch_from_the_desk_lands_on_the_node_one_step_on_its_decks_stack(x):
    names = x.control.preset_names()
    dev_before = _device_pre(x)
    device_stack = undo.device_stack("analyzer")
    dev_steps = len(device_stack.stack) if device_stack is not None else 0
    x.meta_reg["band.preset"].set(names.index(ENGINE))
    assert x.two.reg[PRE].base == pytest.approx(1.4)
    assert x.two.reg["band.analyzer.patch"].base == ENGINE
    assert x.control.preset == names.index(ENGINE) and x.control.on_preset() == ENGINE
    assert "analyzer" not in x.control.current, "a device's preset is not the node's"
    assert _device_pre(x) == pytest.approx(dev_before)
    assert (len(device_stack.stack) if device_stack is not None else 0) == dev_steps
    assert [s.label for s in x.two.undo.stack] == [f"load {ENGINE}"]
    assert x.two.undo.undo()
    assert x.two.reg[PRE].base != pytest.approx(1.4)
    assert x.two.reg["band.analyzer.patch"].base == "" and x.control.on_preset() is None


def test_a_reset_goes_back_to_the_nodes_patch_and_moved_says_when_it_left_it(x):
    x.control.load_preset(ENGINE)
    assert not x.control.moved("analyzer", x.node.owner)
    x.two.reg[PRE].set(3.0)
    assert x.control.moved("analyzer", x.node.owner)
    x.control.reset_band(0)
    assert x.two.reg[PRE].base == pytest.approx(1.4)
    assert not x.control.moved("analyzer", x.node.owner)


def test_band_add_and_remove_from_the_desk_are_steps_on_the_nodes_deck(x):
    n = x.node.chain.n
    assert x.control.add_band() is not None
    assert x.node.chain.n == n + 1 and f"band.analyzer.{n}.atk" in x.two.reg
    assert x.dev.chain.n == n, "the device of its id keeps its bands"
    assert [s.label for s in x.two.undo.stack] == ["add a band"]
    assert x.two.undo.undo()
    assert x.node.chain.n == n and f"band.analyzer.{n}.atk" not in x.two.reg
    x.control.remove_band(0)
    assert x.node.chain.n == n - 1 and x.dev.chain.n == n
    assert x.two.undo.stack[-1].label.startswith("remove ")
    assert x.two.undo.undo()
    assert x.node.chain.n == n


def test_a_node_and_a_device_of_one_id_keep_their_own_open_band(x):
    x.control.selb = 3
    assert x.control.selected(x.dev, x.dev.chain.n) == 0
    x.meta._go_on_air(x.one)
    assert x.control.lst is x.dev and x.control.selb == 0
    x.meta._go_on_air(x.two)
    assert x.control.selb == 3


def test_with_no_node_on_air_the_desk_reaches_the_device_as_before(x):
    x.meta._go_on_air(x.one)
    assert x.control.lst is x.dev
    x.control.load_preset(ENGINE)
    assert _device_pre(x) == pytest.approx(1.4) and x.control.current["analyzer"] == ENGINE
    assert x.two.reg[PRE].base != pytest.approx(1.4)
    assert x.two.reg["band.analyzer.patch"].base == ""
    assert x.two.undo.stack == []


def test_a_patch_given_by_owner_lands_on_that_node_off_air(x):
    """What an analyzer node's pane hands `Control`: its id and its deck's owner."""
    x.meta._go_on_air(x.one)
    assert x.control.load_preset(ENGINE, "analyzer", x.two.analyzer_owner)
    assert x.two.reg[PRE].base == pytest.approx(1.4)
    assert _device_pre(x) != pytest.approx(1.4)
    assert x.control.on_preset("analyzer", x.two.analyzer_owner) == ENGINE
    assert x.control.on_preset("analyzer") is None


def test_the_nodes_patch_is_saved_with_the_loadable_and_back_after_a_relaunch(tmp_path):
    home = tmp_path / "home"
    x = _rig(home)
    lp = x.one.loaded_patch
    lp.load_doc(loadable("bassy", node()))
    assert x.control.load_preset(ENGINE)
    x.one.reg[PRE].set(3.0)
    lp.save_as("bassy")
    saved = json.loads(next(home.rglob("bassy.json")).read_text())
    assert saved["values"]["band.analyzer.patch"] == ENGINE
    y = _rig(home)                     # a relaunch: a fresh rig over the same library
    assert y.one.loaded_patch.load("bassy") == []
    (lst,) = y.one.analyzers()
    assert y.control.lst is lst and y.control.on_preset() == ENGINE
    assert y.control.moved("analyzer", lst.owner)
    y.control.reset_band(0)
    assert y.one.reg[PRE].base == pytest.approx(1.4), "the reset reads the patch again"


def _frames(x, n: int, **tones) -> None:
    for k in range(n):
        block = np.zeros((BLOCK, x.bus.channels))
        t = (np.arange(BLOCK) + k * BLOCK) / RATE
        for name, hz in tones.items():
            block[:, int(name[1:]) - 1] = 0.4 * np.sin(2 * np.pi * hz * t)
        x.bus.push(block)
        x.audio.step(DT)
        x.audio.publish(x.one.sources)


def test_a_sink_and_the_bridge_send_the_on_air_decks_analyzer_of_that_id(x):
    """Deck 2's ``analyzer`` hears channel 1, the device of that id channel 2."""
    x.dev.source, x.dev.taps = "desk", [(2, 1.0)]
    hz = float(x.node.chain.spec[0].f)
    _frames(x, 40, c1=hz)
    row = Binding("lane@analyzer:0", "bridge:0", SINK_OP)
    bridge = Bridge.__new__(Bridge)
    bridge.send_spec, bridge.reg = ["lane@analyzer:0"], x.meta_reg
    on_air = sink_values([row], x.meta_reg, x.audio)[0], bridge.lanes(x.audio)[0]
    assert x.audio.sent("analyzer") is x.node
    assert on_air[0] > 0.2 and on_air[1] == pytest.approx(on_air[0])
    x.meta._go_on_air(x.one)               # no node there: the environment's
    assert x.audio.sent("analyzer") is x.dev
    off = sink_values([row], x.meta_reg, x.audio)[0], bridge.lanes(x.audio)[0]
    assert off == (pytest.approx(0.0, abs=1e-3), pytest.approx(0.0, abs=1e-3))


def test_a_resting_node_is_sent_resting_never_the_device_behind_it(x):
    x.node.source = "nowhere"
    x.dev.source, x.dev.taps = "desk", [(1, 1.0)]
    _frames(x, 40, c1=float(x.dev.chain.spec[0].f))
    assert x.audio.sent("analyzer") is x.node and not x.node.live
    assert x.audio.sent_lanes("lane@analyzer") is None
    assert x.audio.lanes_of("lane@analyzer", ENV) is not None
