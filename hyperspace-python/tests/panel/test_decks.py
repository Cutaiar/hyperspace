"""The panel shows the deck its own pointer is on, and wherever a deck's rows are shown it says which
deck, red off air."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest
from imgui_bundle import imgui
from support.meta_controller import _pointed
from support.node_desk import K1
from support.ui_shell import frame, rig  # noqa: F401 — the headless panel fixture
from support.undo import boot

from hyperspace import (
    devices,
    gamepad,
    node_desk,
    ui,
    ui_client,
    ui_desk,
    ui_graph,
    ui_pad,
    ui_routing,
    undo,
)
from hyperspace.pads import layout
from hyperspace.pads.models import MODELS
from hyperspace.routing import Binding
from hyperspace.ui import Panel

ROLE = "pad"
AT_REST = (0.0, 0.0, 0.0, 0.0, -1.0, -1.0)


# ---- the on-air inset and the head's clause ----


def _header_words(panel, monkeypatch) -> tuple[list[str], list[str]]:
    """`ui_desk._header` drawn, wide, over the desk as the client reads it now: what it says,
    and what it says in the micro face."""
    client = ui_client.of(panel)
    client.frame()
    desk = client.desk()
    said, micro = [], []
    real, real_micro = imgui.text_colored, ui._micro
    monkeypatch.setattr(imgui, "text_colored", lambda c, s: (said.append(s), real(c, s))[1])
    monkeypatch.setattr(ui, "_micro", lambda s, *a: (micro.append(s), real_micro(s, *a))[1])
    imgui.new_frame()
    imgui.set_next_window_size(imgui.ImVec2(1600, 80))
    imgui.begin("probe")
    try:
        ui_desk._header(panel, desk)
    finally:
        imgui.end()
        imgui.end_frame()
    return said, micro


class StandIn(gamepad.Pad):
    """A real `Pad` whose frames are scripted, and whose model is the test's."""

    def __init__(self, model=None):
        super().__init__()
        self.source = "usb"
        self.model = model
        self.frame()

    def poll(self, dt=0.0):
        pass

    def frame(self, axes=AT_REST, held=(), hat=0):
        self.prev_buttons, self.prev_hat = self.buttons, self.hat
        self.buttons = [1 if i in held else 0 for i in range(gamepad.N_BUTTONS)]
        self.hat = hat
        self.axes = list(axes)


def _window(shell, deck_rows, *, away=False, model=None):
    """The real window on a stand-in `NodeDesk` for the panel's table."""
    panel = shell.panel
    panel.desk = False
    panel.pad_diagram = True
    imgui.get_io().display_size = imgui.ImVec2(1400, 900)
    io = StandIn(model)
    panel.pad = io
    panel.devices = devices.DeviceRegistry(
        devices=[devices.PadDevice(ROLE, {}, devices.Context(reg=panel.reg), io=io)],
        ctx=devices.Context(reg=panel.reg))
    table = ui_routing.router_of(panel).table
    table.node_desk = NS(
        rows=lambda role=None: deck_rows if role == ROLE else [],
        serial=lambda role=None: len(deck_rows), under=lambda _b: False,
        holding=frozenset, away=lambda _b, _role=None: away, routed=list,
        held=list, key=tuple, pointable=lambda _n: False)
    return panel, table


@pytest.mark.empty_frame
def test_wherever_a_decks_rows_show_the_deck_is_said_and_red_off_air(rig, monkeypatch):  # noqa: F811
    # the on-air inset and red frame draw only off air, the inset the client's picture
    asked = []
    mon = NS(tex=NS(glo=7, size=(160, 90)), want=lambda: asked.append(True))
    one, two = NS(), NS()
    meta = NS(decks=(one, two), panel=one, on_air=one, timed=None, bars_copy=lambda: None,
              deck_name=lambda deck: "deck 1" if deck is one else "deck 2")
    client = ui_client.of(rig.panel)
    with monkeypatch.context() as m:
        m.setattr(rig.panel, "meta", meta, raising=False)
        m.setattr(rig.panel, "monitor", mon, raising=False)
        imgui.new_frame()
        imgui.begin("probe")
        try:
            dl = imgui.get_window_draw_list()
            before = dl.vtx_buffer.size()
            ui_graph._monitor(rig.panel, (0.0, 0.0), (800.0, 600.0))
            assert not asked and dl.vtx_buffer.size() == before
            meta.panel = two
            client.frame()                  # (the decks are read once a frame)
            ui_graph._monitor(rig.panel, (0.0, 0.0), (800.0, 600.0))
            assert asked == [True] and dl.vtx_buffer.size() > before
            assert client.picture("canvas", "on_air")["size"] == (160, 90)
        finally:
            imgui.end()
            imgui.end_frame()

    # the GRAPH head keeps the deck's clause with node rows up, whether the rows are away or not
    for node_away in (False, True):
        shown = rig.panel
        table = ui_routing.router_of(shown).table
        row = Binding(f"cc:0:{K1}", "shape.1.bright", "abs", layer="preset")
        with monkeypatch.context() as m:
            m.setattr(table, "node_rows", lambda role=None, row=row: [row])
            m.setattr(table, "node_row_away", lambda b, _role=None, away=node_away: away)
            m.setattr(ui_desk, "_deck_words",
                      lambda d: ("deck 1 · on air", "the desk plays deck 2", True))
            said, micro = _header_words(shown, m)
        assert "deck 1 · on air · the desk plays deck 2" in said
        assert not any("True" in s or "False" in s for s in said)
        assert ("node · 1 · other deck" if node_away else "node · 1") in micro

    # the pad window asks about the deck it draws
    row = node_desk.Row("axis:LX", "view.alpha", "push", 1.0, words="Filled here")
    panel, table = _window(rig, [row], away=True, model=MODELS["joycon-l"])
    dev = panel.devices.get(ROLE)
    elsewhere = NS(table=NS(node_rows=lambda _r: []))
    dev._acted_on = elsewhere
    dev.steers = lambda _r: True
    assert gamepad.AX_LX in dev.quiet_stick(MODELS["joycon-l"], panel.reg)      # on deck 2
    frame(panel)
    assert not ui_pad._stick_quiet(panel, "axis:LX")                          # as drawn here
    c = layout.control_in(layout.layout_for(MODELS["joycon-l"]), "axis:LX")
    assert ui_pad.says(panel, c, row) == "Filled here"
    table.node_desk = None


# ---- the panel's pointer ----

HANDLES = ("reg", "view", "renderer", "router", "learn", "undo", "lfos", "envs", "seq")


def test_moving_the_panels_deck_pointer_moves_everything_it_reads(tmp_path):
    p = _pointed(boot(tmp_path / "home"))
    meta, one, two, lib = p.meta, p.one, p.two, p.r.lib
    panel = Panel.__new__(Panel)               # no imgui: the handles a frame reads, as `main` gives them
    panel.reg, panel.view, panel.renderer = one.reg, one.view, one.renderer
    panel.router, panel.learn, panel.undo = one.router, one.learn, one.undo
    panel.lfos, panel.envs, panel.seq = one.lfos, one.envs, one.seq
    panel.deck, panel.library = one, lib
    panel.pointer = meta.panel_pointer
    try:
        assert all(getattr(one, h) is not getattr(two, h) for h in ("reg", "view", "router",
                                                                    "learn", "undo"))
        for h in HANDLES:
            assert getattr(panel, h) is getattr(one, h), h
        assert lib.loaded_patch is one.loaded_patch and lib.reg is one.reg
        meta.point_panel(two)
        for h in HANDLES:
            assert getattr(panel, h) is getattr(two, h), h
        assert panel.deck is two
        assert lib.loaded_patch is two.loaded_patch and lib.reg is two.reg
        assert undo.installed() is two.undo
        assert meta.on_air is one                                 # nothing else moved
        meta.point_panel(one)
        for h in HANDLES:
            assert getattr(panel, h) is getattr(one, h), h
        assert lib.loaded_patch is one.loaded_patch and lib.reg is one.reg
    finally:
        undo.install(None)
