"""The panel shows the deck its own pointer is on, and wherever a deck's rows are shown it says which
deck, red off air."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest
from imgui_bundle import imgui
from support.meta_controller import _pointed
from support.node_desk import K1
from support.ui_shell import (  # noqa: F401 — the headless panel fixture
    deck_of,
    frame,
    panel_on,
    rig,
)
from support.undo import boot
from support.wire import inner, settled

from hyperspace import (
    devices,
    gamepad,
    node_desk,
    padwire,
    ui,
    ui_client,
    ui_desk,
    ui_graph,
    ui_pad,
    undo,
)
from hyperspace.media import shared as shared_pictures
from hyperspace.pads import layout
from hyperspace.pads.models import MODELS
from hyperspace.routing import Binding

ROLE = "pad"
PUBLISHED_FRAMES = 30   # at most this many panel frames for a picture asked to be drawn
AT_REST = (0.0, 0.0, 0.0, 0.0, -1.0, -1.0)


# ---- the on-air inset and the head's clause ----


def _header_words(panel, monkeypatch) -> tuple[list[str], list[str]]:
    """`ui_desk._header` drawn, wide, over the desk as the client reads it now: what it says,
    and what it says in the micro face."""
    client = ui_client.of(panel)
    said: list[str] = []
    micro: list[str] = []
    real, real_micro = imgui.text_colored, ui._micro
    monkeypatch.setattr(imgui, "text_colored", lambda c, s: (said.append(s), real(c, s))[1])
    monkeypatch.setattr(ui, "_micro", lambda s, *a: (micro.append(s), real_micro(s, *a))[1])

    def draw() -> None:                 # what the last frame drawn says, once its reads are in
        said.clear()
        micro.clear()
        client.frame()
        desk = client.desk()
        imgui.new_frame()
        imgui.set_next_window_size(imgui.ImVec2(1600, 80))
        imgui.begin("probe")
        try:
            ui_desk._header(panel, desk)
        finally:
            imgui.end()
            imgui.end_frame()
    settled(panel, draw)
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
        self.buttons = [1 if i in held else 0 for i in range(padwire.N_BUTTONS)]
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
        devices=[devices.PadDevice(ROLE, {}, devices.Context(reg=deck_of(panel).reg), io=io)],
        ctx=devices.Context(reg=deck_of(panel).reg))
    table = deck_of(panel).router.table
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
    client = ui_client.of(rig.panel)
    # a panel in a process of its own reads output 1's picture as the engine
    # publishes it (`media.shared`'s ``onair``), here by hand on the context the
    # engine publishes from; in the engine's process it is the monitor's texture
    pics = client.__dict__.get("pictures")
    shared = inner(client.api).shared if pics is not None else None
    tex = (pics.ctx.texture((160, 90), 4, bytes([230, 120, 0, 255]) * (160 * 90))
           if pics is not None else NS(glo=7, size=(160, 90)))
    mon = NS(tex=tex, want=lambda: asked.append(True))

    def published() -> None:
        pic = shared.onair(pics.ctx, lambda _ctx: None) if shared is not None else None
        if pic is not None:
            pic.publish(tex, 0.0)

    def on_air_asked() -> bool:
        return bool(asked) or (shared is not None and shared_pictures.ONAIR in shared.asked)
    one, two = NS(), NS()
    meta = NS(decks=(one, two), panel=one, on_air=one, timed=None, bars_copy=lambda: None,
              deck_name=lambda deck: "deck 1" if deck is one else "deck 2")
    with monkeypatch.context() as m:
        m.setattr(rig.panel, "meta", meta, raising=False)
        m.setattr(rig.panel, "monitor", mon, raising=False)
        imgui.new_frame()
        imgui.begin("probe")
        try:
            dl = imgui.get_window_draw_list()
            before = dl.vtx_buffer.size()
            ui_graph._monitor(rig.panel, (0.0, 0.0), (800.0, 600.0))
            assert not on_air_asked() and dl.vtx_buffer.size() == before
            meta.panel = two
            # the decks are read once a frame; a panel process reads them a frame
            # late, and the picture once the engine has published it
            for _ in range(PUBLISHED_FRAMES):
                client.frame()
                published()
                ui_graph._monitor(rig.panel, (0.0, 0.0), (800.0, 600.0))
                if client.picture("canvas", "on_air") is not None:
                    break
            assert on_air_asked()
            # once a frame it is drawn in the engine's process; a panel process
            # reads output 1's own publish and never has the monitor copy it
            assert asked == ([True] if pics is None else [])
            assert dl.vtx_buffer.size() > before
            assert client.picture("canvas", "on_air")["size"] == [160, 90]
        finally:
            imgui.end()
            imgui.end_frame()

    # the GRAPH head keeps the deck's clause with node rows up, whether the rows are away or not
    for node_away in (False, True):
        shown = rig.panel
        table = deck_of(shown).router.table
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
    assert gamepad.AX_LX in dev.quiet_stick(MODELS["joycon-l"], deck_of(panel).reg)      # on deck 2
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
    panel = panel_on(meta)                     # no imgui: its client on the pointer, as `main` makes it
    try:
        assert all(getattr(one, h) is not getattr(two, h) for h in ("reg", "view", "router",
                                                                    "learn", "undo"))
        for h in HANDLES:
            assert getattr(deck_of(panel), h) is getattr(one, h), h
        assert lib.loaded_patch is one.loaded_patch and lib.reg is one.reg
        meta.point_panel(two)
        for h in HANDLES:
            assert getattr(deck_of(panel), h) is getattr(two, h), h
        assert deck_of(panel) is two
        assert lib.loaded_patch is two.loaded_patch and lib.reg is two.reg
        assert undo.installed() is two.undo
        assert meta.on_air is one                                 # nothing else moved
        meta.point_panel(one)
        for h in HANDLES:
            assert getattr(deck_of(panel), h) is getattr(one, h), h
        assert lib.loaded_patch is one.loaded_patch and lib.reg is one.reg
    finally:
        undo.install(None)
