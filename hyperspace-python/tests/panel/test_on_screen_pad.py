"""The gamepad drawn from the live table; its four views."""

from __future__ import annotations

import types
from types import SimpleNamespace as NS

import pytest
from imgui_bundle import imgui
from support.pad_learn import ScriptedPad as AxisPad
from support.paired_axes import ScriptedPad
from support.totem import DT
from support.totem import FakePad as MotionPad
from support.totem import rig as totem_rig
from support.ui_shell import NARROW_CONTROL, frame, rig  # noqa: F401 — the panel fixture

from hyperspace import gamepad, params, routing, ui_pad, ui_pad_lab, ui_pad_views
from hyperspace.app import CONTROL_SIZE
from hyperspace.devices import Context, PadDevice
from hyperspace.pads import models, nintendo
from hyperspace.params import Registry
from hyperspace.routing import Binding, Bindings, padmap

from ._5 import ROLE, LivePad, edge_pad, node_row, node_window, pad_frames

JOYCON, EDGE = models.MODELS["joycon-l"], models.MODELS["edge"]


def _layout_rig(model=JOYCON, table_rows=()):
    """A real router and table over a few pad rows, and a pad of `model`."""
    reg, state, _ = totem_rig()
    table = routing.Bindings([
        routing.Binding("pad:S", "shape.1.faces", "toggle"),
        routing.Binding("pad:LB", "shape.1.form", "step", -1.0),
        routing.Binding("pad:RB", "shape.1.form", "step", 1.0),
        routing.Binding("pad:VIEW", "tempo.tap", "fire"),
        routing.Binding("pad:LSTICK", "shape.1.points", "toggle"),
        routing.Binding("pad:LP", "shape.1.lines", "toggle"),
        routing.Binding("pad:MENU", "shape.1.lines", "toggle"),
        *table_rows,
    ])
    router = routing.Router(reg, table)
    pad = MotionPad()
    pad.model = model
    pad.buttons_named = {**gamepad.BUTTONS, "LP": models.LP, "RP": models.RP}
    return reg, state, router, pad


def _stick_rig(model=JOYCON):
    """A route on the stick, a stick pushed right, the real router and device."""
    reg, _, router, pad = _layout_rig(model, [routing.Binding("axis:0", "shape.1.position.x", "push")])
    pad.axis = lambda i: 1.0 if i == gamepad.AX_LX else 0.0
    pad.lanes = lambda: [1.0, 0.5, 0.5, 0.5, 0.0, 0.0]
    dev = PadDevice("joy", {}, Context(reg=reg), io=pad)
    dev._dt = DT
    return reg, router, pad, dev


def _panel_of(reg, pad, dev=None):
    return types.SimpleNamespace(reg=reg, pad=pad, pad_reads_here=lambda: True,
                                 devices=[dev] if dev is not None else None)


def test_the_pad_lights_each_rows_control_and_stops_at_once_when_disabled(rig):  # noqa: F811
    table = rig.router.table
    got = ui_pad.rows(table)
    assert set(got) == {b.source for b in padmap()}
    assert all(got[s].source == s for s in got)
    assert all(gamepad.control(s) is not None for s in got)
    # touch and motion rows light the touchpad and the tilt
    edge = gamepad.layout_for(models.MODELS["edge"])
    assert gamepad.control_in(edge, "touch:pinch").kind == "touchpad"
    assert gamepad.control_in(edge, "motion:shake").kind == "tilt"
    assert gamepad.control_in(edge, "pad:S").glyph == "✕"
    said = NS(of=lambda *s: [Binding("touch:x", "zoomblur.1.cx", "position"),
                             Binding("motion:roll", "shape.1.phase.XY", "push", 0.25)])
    assert set(ui_pad.rows(said)) == {"pad:TOUCH", "motion:roll"}
    # a disabled row stops lighting
    row = next(b for b in table.bindings if b.source == "pad:S")
    assert "pad:S" in ui_pad.rows(table)
    row.enabled = False
    assert "pad:S" not in ui_pad.rows(table)
    row.enabled = True
    # rows edited in place — disabled, re-pointed — show on the next read, from the serial
    assert not [r for r in table.of("pad") if r.source in ("pad:RFN", "pad:LFN")]
    b = table.add(Binding("pad:RFN", "shape.1.scale", "push", 0.5))
    assert ui_pad._says_of(rig.panel, table)("pad:RFN")[1] is b
    assert ui_pad.rows_cached(rig.panel, table)["pad:RFN"] is b
    table.enable(b, False)
    assert ui_pad._says_of(rig.panel, table)("pad:RFN")[1] is None
    assert "pad:RFN" not in ui_pad.rows_cached(rig.panel, table)
    table.enable(b, True)
    table.move_route(b, source="pad:LFN")
    assert ui_pad._says_of(rig.panel, table)("pad:LFN")[1] is b
    assert "pad:RFN" not in ui_pad.rows_cached(rig.panel, table)
    seen = []
    real_of = table.of
    table.of = lambda *s: (seen.append(s), real_of(*s))[1]
    ui_pad._says_of(rig.panel, table)
    ui_pad.rows_cached(rig.panel, table)
    del table.of
    assert not seen                                     # nothing changed: no scan of the rows


def test_a_free_control_shows_the_apps_built_in_job_in_grey(rig):  # noqa: F811
    # no route on an axis: lit with the app's own words and no row; a route takes the words over
    panel, table = rig.panel, rig.router.table
    lx = next(c for c in gamepad.LAYOUT if c.source == "axis:LX")
    assert ui_pad.rows(table).get("axis:LX") is None
    assert ui_pad.says(panel, lx, None) == ui_pad.built_in(panel, "axis:LX") == "Turn yaw"
    table.add(Binding("axis:LX", "shape.1.bright", "push", 0.5))
    b = ui_pad.rows(table)["axis:LX"]
    assert ui_pad.says(panel, lx, b) == panel.reg["shape.1.bright"].label
    table.remove(b)

    # a Joy-Con's stick with the totem off says what it does, and shows no dial
    reg, router, pad, dev = _stick_rig()
    jc = _panel_of(reg, pad, dev)
    pad.frame()
    dev.act(router)
    assert ui_pad._stick_quiet(jc, "axis:LX") and ui_pad._stick_quiet(jc, "axis:L.NE")
    assert not ui_pad._stick_quiet(jc, "axis:RX") and not ui_pad._stick_quiet(jc, "pad:LSTICK")
    assert ui_pad.built_in(jc, "axis:LX") and not ui_pad.built_in(jc, "axis:LT")
    ui_pad._state(jc)["dialed"] = {"L"}
    assert ui_pad._free_words(jc, "axis:LX") == ui_pad.built_in(jc, "axis:LX")
    c = gamepad.Control("axis:LX", "stick", "LX", 0, 0, 1, 1)
    assert ui_pad._sectors(jc, pad, c) is None
    route = routing.Binding("axis:LX", "shape.1.position.x", "push")
    words = ui_pad.label(jc, c, route)                        # names no route as acting
    assert "heard only while the totem" in words and "· push" not in words
    assert ui_pad.built_in(jc, "axis:LX") in words

    # a sleeping pad still shows its model's rows
    for spec, source, target in (("joycon-l", "pad:LB", params.CHASE_PARAM),
                                 ("edge", "pad:MENU", "preset.save_new")):
        reg2, _, router2, _ = _layout_rig()
        asleep = types.SimpleNamespace(on=False, controller=spec)
        sleeping = _panel_of(reg2, asleep)
        assert ui_pad._model(sleeping) is models.MODELS[spec]
        assert ui_pad.rows_cached(sleeping, router2.table)[source].target == target

    # the window's rows are what the router would do per control
    _, _, router3, _ = _layout_rig()
    said = ui_pad.source_rows(router3.table, JOYCON)
    assert said["pad:RP"].target == "shape.1.form" and said["pad:SHARE"].target == "totem.on"
    assert said["pad:VIEW"].target == "totem.reset"
    assert said["pad:LB"].target == params.CHASE_PARAM
    edge = ui_pad.source_rows(router3.table, EDGE)
    assert edge["pad:MENU"].target == "preset.save_new"
    assert edge["pad:VIEW"].target == "tempo.tap" and edge["pad:LB"].target == "shape.1.form"
    assert ui_pad.rows(router3.table, JOYCON)["pad:LSTICK"].target == "shape.1.reset"
    # in node mode the window and the device agree
    from hyperspace import ui_routing

    row = node_row("axis:LX", "view.alpha", "Filled here")
    panel, table = node_window(rig, [row], model=models.MODELS["joycon-l"])
    dev = panel.devices.get(ROLE)
    dev._acted_on = ui_routing.router_of(panel)
    dev.steers = lambda _r: True
    assert not ui_pad._stick_quiet(panel, "axis:LX")     # the mode holds it
    assert ui_pad._stick_quiet(panel, "axis:LY")         # the other axis orbits
    table.node_desk = None


@pytest.mark.parametrize("node", [False, True])
def test_a_pair_lights_both_its_poles(rig, node):  # noqa: F811
    if node:
        row = node_row("pair:hat.N/hat.S", "view.alpha", "Filled pair")
        panel, table = node_window(rig, [row])
        frame(panel)
        got = ui_pad.rows(table, None, ROLE)
    else:
        table = rig.router.table
        for b in table.of("pad", "hat"):
            table.remove(b)
        row = Binding("pair:hat.N/hat.S", "shape.1.bright", "step", 1.0)
        table.add(row)
        got = ui_pad.rows(table)
    assert got["hat:N"] is row and got["hat:S"] is row
    table.node_desk = None


def test_the_lanes_view_shows_routed_lanes_and_pairs(rig, monkeypatch):  # noqa: F811
    imgui.get_io().display_size = imgui.ImVec2(*CONTROL_SIZE)
    reg = rig.reg
    reg["ui.pad_diagram"].set(True)
    reg["ui.panel"].set(False)
    rig.router.table.add(Binding("axis:L.N", "shape.1.scale", "position"))
    lanes = list(gamepad.LANE_RESTS)
    lanes[gamepad.LANES.index("L.N")] = 0.8
    rig.panel.pad = LivePad(lanes=lanes)
    reg["ui.pad_view"].set(ui_pad_views.VIEWS.index("lanes"))
    texts = pad_frames(rig, monkeypatch)["texts"]
    assert "axis:L.N" in texts and "0.80" in texts
    assert "axis:R.S" not in texts
    pad = ScriptedPad()
    pad.frame(hat=gamepad.HAT_UP)
    groups = dict(ui_pad_views._lane_rows(ui_pad_views.read(pad)))
    row = {s: (v, rest, bip) for s, _, v, rest, bip in groups["pairs"]}
    assert row["pair:hat.N/hat.S"] == (1.0, 0.5, True) and row["pair:RB/LB"] == (0.5, 0.5, True)


def test_a_dialed_stick_is_labelled_and_an_absent_pad_rests(rig, monkeypatch):  # noqa: F811
    panel, table = rig.panel, rig.router.table
    pad = AxisPad()
    panel.pad = pad
    table.add(Binding("axis:L.E", "instances.1.amplitude", "push", 1.0))
    ui_pad._state(panel)["dialed"] = ui_pad.dialed(table)
    lx, rx = gamepad.control("axis:LX"), gamepad.control("axis:RX")
    left = ui_pad.says(panel, lx, None)
    assert left != ui_pad.built_in(panel, "axis:LX")
    assert ui_pad.says(panel, rx, None) == ui_pad.BUILT_IN["axis:RX"]
    assert ui_pad.label(panel, lx, None) != ui_pad.label(panel, rx, None)
    rig.reg["pad.dial.left"].set(1)
    assert ui_pad.says(panel, lx, None) != left
    # every view says the same: the lanes and the cockpit read through `_says_of`
    assert ui_pad._says_of(panel, table)("axis:LX") == (ui_pad.says(panel, lx, None), None)
    assert ui_pad._says_of(panel, table)("axis:RX") == (ui_pad.BUILT_IN["axis:RX"], None)
    # a live pad reads its sectors; the other stick is no dial
    pad.frame(axes=[1.0, 0.0, 0.0, 0.0, -1.0, -1.0])
    stick = gamepad.control("pad:LSTICK")
    assert ui_pad._sectors(panel, ui_pad._pad(panel), stick)[2] > 0
    assert ui_pad._sectors(panel, pad, gamepad.control("pad:RSTICK")) is None
    # unplugged, its axes left as they were: no sectors, and the pad is never asked
    pad.source = None
    assert not pad.on and pad.axes[0] == 1.0

    def asked():
        raise AssertionError("an unplugged pad's dials were read")
    monkeypatch.setattr(pad, "dials", asked)
    assert ui_pad._sectors(panel, ui_pad._pad(panel), stick) == [0.0] * gamepad.DIAL
    monkeypatch.undo()
    # a pad on the other deck rests the same way, though it is on
    from hyperspace import devices
    pad.source = "usb"
    ctx = devices.Context(reg=rig.reg, table=table)
    dev = devices.PadDevice("pad", None, ctx, io=pad)
    dev.point(NS(deck=NS(reg=Registry(), router=None)))
    panel.devices = devices.DeviceRegistry(devices=[dev], ctx=ctx)
    assert pad.on and not panel.pad_reads_here()
    assert ui_pad._sectors(panel, pad, stick) == [0.0] * gamepad.DIAL
    # a second pad's dial route leaves the primary's stick alone
    other = Bindings([Binding("axis@p2:L.N", "instances.1.amplitude", "push", 1.0)])
    assert ui_pad.dialed(other) == set()
    other.add(Binding("axis:R.N", "shape.1.bright", "push", 1.0))
    assert ui_pad.dialed(other) == {"R"}


def _no_overlap(layout):
    for i, a in enumerate(layout):
        assert a.x + a.w <= gamepad.LAYOUT_W + 1e-9 and a.y + a.h <= gamepad.LAYOUT_H + 1e-9
        for b in layout[i + 1:]:
            apart = (a.x + a.w <= b.x or b.x + b.w <= a.x or a.y + a.h <= b.y or b.y + b.h <= a.y)
            assert apart, (a.source, b.source)


def test_each_pad_model_has_its_own_layout_one_entry_per_control():
    srcs = [c.source for c in gamepad.LAYOUT]
    want = ({f"pad:{n}" for n in gamepad.BUTTONS} | {f"hat:{n}" for n in gamepad.HATS}
            | {f"axis:{n}" for n in gamepad.AXES})
    assert len(srcs) == len(set(srcs)) and set(srcs) == want
    for c in gamepad.LAYOUT:
        assert c.kind in ("button", "stick", "axis"), c
        assert gamepad.control_name(c.source) == c.name and c.name != c.source, c
    edge = gamepad.layout_for(models.MODELS["edge"])
    assert gamepad.layout_for(None) is gamepad.LAYOUT
    assert gamepad.layout_for(models.MODELS["xbox"]) == gamepad.LAYOUT
    by_source = {c.source: c.glyph for c in edge}
    assert {"pad:TOUCH", "motion:roll", "pad:LP", "pad:RP", "pad:LFN", "pad:RFN"} <= set(by_source)
    assert len(set(by_source.values())) == len(by_source)
    _no_overlap(edge)
    ds = {c.source for c in gamepad.layout_for(models.MODELS["dualsense"])}
    assert "pad:TOUCH" in ds and "pad:LP" not in ds          # no back buttons on a DualSense


def test_the_lab_lights_a_joycon_as_its_driver_does_for_every_mask():
    assert all(ui_pad_lab.joycon_lights(m) == nintendo.player_leds(m) for m in range(64))


def test_every_view_draws_every_pad_in_the_same_room_and_never_scrolls(rig, monkeypatch):  # noqa: F811
    reg, panel = rig.reg, rig.panel
    imgui.get_io().display_size = imgui.ImVec2(*CONTROL_SIZE)
    reg["ui.pad_diagram"].set(True)
    pads = {"none": None, "xbox": LivePad(down=("S",), lanes=[0.9, 0.1, 0.5, 0.5, 1.0, 0.0]),
            "edge": edge_pad()}
    for panel_on in (False, True):
        reg["ui.panel"].set(panel_on)
        panel.pad = None
        reg["ui.pad_view"].set(0)
        room = pad_frames(rig, monkeypatch)["rect"]
        for k, view in enumerate(ui_pad_views.VIEWS):
            reg["ui.pad_view"].set(k)
            for name, pad in pads.items():
                panel.pad = pad
                got = pad_frames(rig, monkeypatch)
                assert got["rect"] == room, (view, name)
                assert got["scroll"] == (0.0, 0.0), (view, name)
                assert ui_pad.view_of(panel) == view
    # the big pad names every lit control; the small one draws glyphs only
    panel.pad = None
    reg["ui.pad_view"].set(0)
    reg["ui.panel"].set(False)
    got = pad_frames(rig, monkeypatch)
    mapped = ui_pad.rows(rig.router.table)
    lit = set(mapped) | set(ui_pad.BUILT_IN)
    labels = ui_pad._state(panel)["labels"]
    assert len(labels) == len(lit)
    assert set(ui_pad.BUILT_IN.values()) <= set(labels)
    assert {c.glyph for c in gamepad.LAYOUT} <= set(got["texts"])
    assert panel.reg["shape.1.form"].label in " ".join(labels)
    imgui.get_io().display_size = imgui.ImVec2(*NARROW_CONTROL)
    reg["ui.panel"].set(True)
    got = pad_frames(rig, monkeypatch)
    assert ui_pad._state(panel)["unit"][0] < ui_pad.LABEL_UNIT
    assert ui_pad._state(panel)["labels"] == []
    assert set(got["texts"]) == {c.glyph for c in gamepad.LAYOUT}
    # the header steps round the views
    stepping = NS(pad_view=0)
    seen = []
    for _ in range(len(ui_pad_views.VIEWS) + 1):
        seen.append(ui_pad.view_of(stepping))
        ui_pad.step_view(stepping)
    assert seen == ["map", "faithful", "lanes", "cockpit", "map"]
    stepping.pad_view = 99                                 # out of range: the map
    assert ui_pad.view_of(stepping) == "map"


def test_the_switch_draws_or_hides_the_pad(rig, monkeypatch):  # noqa: F811
    panel, reg = rig.panel, rig.reg
    imgui.get_io().display_size = imgui.ImVec2(*CONTROL_SIZE)
    assert reg["ui.pad_diagram"].value is False
    assert pad_frames(rig, monkeypatch)["rect"] is None
    assert panel._pad_h == 0.0
    reg["ui.pad_diagram"].set(True)
    got = pad_frames(rig, monkeypatch)
    assert got["rect"] is not None and got["rect"][:2] == (ui_pad.EDGE, ui_pad.EDGE)
    assert panel._pad_h == got["rect"][3]


def test_where_nanovg_cannot_draw_the_room_says_why(rig, monkeypatch):  # noqa: F811
    from hyperspace import ui_pad_nvg
    reg = rig.reg
    imgui.get_io().display_size = imgui.ImVec2(*CONTROL_SIZE)
    reg["ui.pad_diagram"].set(True)
    reg["ui.panel"].set(False)
    rig.panel.pad = edge_pad()
    for view in ("faithful", "cockpit"):
        reg["ui.pad_view"].set(ui_pad_views.VIEWS.index(view))
        got = pad_frames(rig, monkeypatch)
        texts = got["texts"]
        name = ui_pad_views.VIEW_LABELS[ui_pad_views.VIEWS.index(view)]
        assert f"{name} is drawn with NanoVG." in texts, texts
        assert "no OpenGL here for NanoVG" in texts and "Map and Lanes still work." in texts
        assert not got["ctx"].hits                               # nothing to hover
    surf = ui_pad_nvg.surface_of(rig.panel)
    assert surf.vg is None and not surf.failed
    monkeypatch.setenv("HYPERSPACE_NANOVG", "0")
    assert "NanoVG is off (HYPERSPACE_NANOVG=0)" in pad_frames(rig, monkeypatch)["texts"]
