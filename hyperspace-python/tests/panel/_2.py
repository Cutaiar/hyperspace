"""Helpers the GRAPH and ROUTING page tests of this part share: the headless
panel's route rows, a pad's cable onto a table, and the side pane's words."""

from __future__ import annotations

import copy
from types import SimpleNamespace as NS

import pytest
from imgui_bundle import imgui, implot
from support.graphview import views
from support.routing import legacy6_routes
from wiredframe import wiring as wired_for

from hyperspace import (
    devices,
    envelope,
    graphview,
    lfo,
    routing,
    sequencer,
    tempo,
    ui,
    ui_graph,
    ui_routing,
    undo,
)
from hyperspace import graph as G
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.app import CONTROL_SIZE
from hyperspace.control import Control
from hyperspace.library import Library
from hyperspace.outputs import Switches
from hyperspace.params import build_registry
from hyperspace.routing import Bindings, Router
from hyperspace.ui import Panel, apply_style, load_fonts
from hyperspace.view import ViewState
from tools.migration import graphmigrate as M
from tools.migration.graphmigrate import wired_wiring

UP_DOWN = "pair:hat.N/hat.S"
TARGET = "shape.1.speed"


def rows(panel) -> None:
    """One frame of the route rows as GRAPH's side pane draws them
    (`ui_graph.route_rows`: ROUTING's `_row` per route, the one table),
    the panel's ghost count started afresh as `Panel.draw` does."""
    panel.ghosts = 0
    imgui.new_frame()
    imgui.begin("rows")
    ui_graph.route_rows(panel, ui_routing.router_of(panel).table.routes())
    imgui.end()
    imgui.end_frame()


def with_router(rig, tmp_path):
    table = Bindings.factory(path=routing.bindings_path(tmp_path))
    table.set_routes(legacy6_routes())     # a house preset's performer rows
    rig.panel.router = Router(rig.reg, table)
    return rig.panel.router


def pad_edit(rig) -> graphview.Edit:
    """A graph Edit over a pad device's node."""
    from support.paired_axes import ScriptedPad
    devs = devices.DeviceRegistry(devices=[devices.PadDevice("pad", io=ScriptedPad())])
    view = graphview.build(rig.table, rig.reg, rig.router, devs, None, None)
    return graphview.Edit(rig.table, rig.reg, rig.router, view)


def by_cable(rig):
    """A cable from the hat's N/S pair onto `TARGET`."""
    return pad_edit(rig).connect(f"out:{UP_DOWN}", f"mod:{TARGET}")


def pane_words(panel, view, sel, monkeypatch, nd, press=None) -> list[str]:
    """`ui_graph._side` drawn in a real frame: everything it says, as it is shown."""
    said = []
    with monkeypatch.context() as m:
        m.setattr(ui_graph, "_node_desk", lambda _p: nd)
        real_micro, real_wrapped, real_dis = ui._micro, imgui.text_wrapped, imgui.text_disabled
        m.setattr(ui, "_micro", lambda s, *a: (said.append(s.upper()), real_micro(s, *a))[1])
        m.setattr(imgui, "text_wrapped", lambda s: (said.append(s), real_wrapped(s))[1])
        m.setattr(imgui, "text_disabled", lambda s: (said.append(s), real_dis(s))[1])

        def chip(label, lit, color=None, size=None):
            said.append(label.split("##")[0])
            return press is not None and label.startswith(press)
        m.setattr(ui, "lit_chip", chip)
        ui_graph._state(panel)["view"] = view
        imgui.new_frame()
        imgui.begin("t")
        try:
            ui_graph._side(panel, {}, view, sel)
        finally:
            imgui.end()
            imgui.end_frame()
    return said


# the factory frame, as a load wires it: the look-back its public parts
# (a delay, a trail, cuts), the trail added onto the scene by a composite
DEFAULT = M.wired_of(G.Wiring(), look="trail")
ACID = M.wired_of(G.Wiring(run=("acid.1",)), look="trail")


def section_with(section: dict, *pairs) -> dict:
    """`section` with `pairs` wired — each in place of the wire into its
    port (the faces' pattern wire too: one wire into a port)."""
    out = copy.deepcopy(section)
    into = {b for _, b in pairs if b not in G.MANY_PORTS}
    out["wires"] = [*(w for w in out.get("wires", []) if w["to"] not in into),
                    *({"from": a, "to": b} for a, b in pairs)]
    return out


def pairs_of(section: dict) -> list[tuple[str, str]]:
    return [(w["from"], w["to"]) for w in section.get("wires", [])]


def build(rig, render_graph=None, devs=None):
    return graphview.build(rig.router.table, rig.reg, rig.router, devs, render_graph, None)


def owner_of(view, pid):
    hit = view.owner(f"mod:{pid}")
    return None if hit is None else hit[0].id


def every_file(rig) -> None:
    """Every effect file's params (`FxState.hold(None)`) — a canvas these
    tests build from a render graph no loadable patch's section says."""
    from hyperspace.fx import declare

    st = rig.reg.fx_state
    declare(rig.reg, st, st.hold(None))


def node_mode_view(deck, devs):
    return graphview.build(deck.table, deck.reg, deck.router, devs)


def thru(w, effects, *shows, look: str = "off") -> G.Graph:
    """The frame `w` draws on one window per state of `shows` (each
    output's wiring, `tests/wiredframe.py`), its look-back as `look` says."""
    return G.build_graph(views(*(Switches() for _ in shows)),
                         wired_wiring(wired_for(w, *shows, look=look)), effects=effects)


@pytest.fixture()
def bank_rig(tmp_path):
    """The headless panel with the clock, the LFOs, the envelopes and the sequencer."""
    ictx = imgui.create_context()
    pctx = implot.create_context()
    io = imgui.get_io()
    io.display_size = imgui.ImVec2(*CONTROL_SIZE)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
    apply_style()
    load_fonts()
    chain = Analyzer(Analyser())
    control = Control(chain)
    audio = NS(chain=chain, on=False, mode="", error="", label="", sr=48000.0)
    view = ViewState()
    lib = Library(tmp_path, period=0.0)
    reg = build_registry(view, control, audio, lib.install)
    clock = tempo.Clock(now=lambda: 0.0)
    lfos = lfo.LFOs(seed=2)
    envs = envelope.Envelopes()
    seq = sequencer.Sequencer()
    tempo.register(reg, clock)
    lfo.register(reg, lfos, clock)
    envelope.register(reg, envs, clock)
    sequencer.register(reg, seq, clock)
    lib.attach(reg)
    panel = Panel(control, audio, view, bank=lib.install, registry=reg, library=lib)
    panel.clock, panel.lfos, panel.envs, panel.seq = clock, lfos, envs, seq
    try:
        yield NS(panel=panel, reg=reg, clock=clock, lfos=lfos, envs=envs, seq=seq)
    finally:
        implot.destroy_context(pctx)
        imgui.destroy_context(ictx)


def bank_undo(rig, **banks):
    """A real Undo carrying `banks` (name: bank), installed, and the function
    that lets its steps settle."""
    u = undo.Undo(rig.reg, Bindings([]), banks=lambda: banks)
    undo.install(u)
    t = [0.0]

    def settle():
        for _ in range(3):
            t[0] += 1.0
            u.tick(t[0])
    settle()
    return u, settle
