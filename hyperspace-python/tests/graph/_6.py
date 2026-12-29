"""Helpers the GRAPH page's editor tests of this part share: the routing rig
(a hands device, an Edit over the shell's table, a free param), the Route
from submenu, the modulator banks over a bare panel, and the mouse gestures
that select, click and close menus on the canvas."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from imgui_bundle import imgui
from support.graphview import FakeDevice
from support.local_client import with_client
from support.modulator_wiring import rig as wiring_rig
from support.ui_shell import frame, landed

from hyperspace import devices, graphview, learn, ui_client, ui_graph, ui_menu, ui_routing, undo
from hyperspace.devices import Port

from ._5 import node_box, to_screen

VOICES = ["LFO 1", "LFO 2", "LFO 3", "LFO 4", "env 1", "env 2", "env 3", "env 4", "env 5"]
MACROS = [f"macro {k}" for k in range(1, 9)]


def leap():
    """A hands device: one one-sided axis, one centred, one dance lane."""
    return devices.DeviceRegistry(devices=[FakeDevice("leap", "hands", ("hand", "hands"), (
        Port("right.y", "right y", group="axes", scheme="hand"),
        Port("right.roll", "right roll", group="axes", bipolar=True, rest=0.5, scheme="hand"),
        Port("right.energy", "right energy", group="dance", scheme="hand"),
    ))])


def edit(rig, devs=None):
    table = rig.router.table
    view = graphview.build(table, rig.reg, rig.router, devs, None, None)
    return graphview.Edit(table, rig.reg, rig.router, view), view


def free_param(rig, *, centred=None):
    """A modulatable continuous param nothing performs (centred on zero
    or not, as `learn.centred_target` says)."""
    from hyperspace.params import Kind
    table = rig.router.table
    for p in rig.reg:
        if (ui_routing.route_target(p) and not p.alias and p.kind is Kind.CONTINUOUS
                and not p.integer
                and table.owner(p.id) is None and not table.routes_to(p.id)
                and (centred is None or learn.centred_target(p) == centred)):
            return p
    raise AssertionError("no free param")


def cables(view, kind="route"):
    return [c for c in view.cables if c.kind == kind]


def drawn_route_from(panel, p, pick=None):
    """The Route from submenu of `p` as it is described (`ui_menu`): (the
    submenus, the items as (label, checked, enabled)); `pick` is the label
    of the item that is clicked, and what it asked lands."""
    m = ui_menu.Menu("test.route_from")
    ui_graph.route_from_menu(panel, p, m)
    opened = [r.label for r in m.walk() if r.kind == ui_menu.SUB]
    items = [(r.label, bool(r.checked), r.enabled)
             for r in m.walk() if r.kind == ui_menu.ITEM]
    if pick is not None:
        m.pick(next((r.id for r in m.walk()
                     if r.kind == ui_menu.ITEM and r.label == pick), None))
        landed(panel)
    return opened, items


def glimmer_mix(r, base: float = 0.4):
    box = SimpleNamespace(v=0.0)
    p = r.reg.continuous("glimmer.1.mix", "mix", lambda: box.v,
                         lambda v: setattr(box, "v", float(v)), group="fx")
    p.set(base)
    return p, box


@pytest.fixture()
def banks():
    """The wiring rig (four LFOs, five envelopes, the router stepping them)
    with a real undo carrying the banks' membership, and a bare panel over
    it."""
    r = wiring_rig()
    u = undo.Undo(r.reg, r.router.table, banks=lambda: r.router._banks())
    undo.install(u)
    t = [0.0]

    def settle():
        for _ in range(3):
            t[0] += 1.0
            u.tick(t[0])
            ui_client.frame(panel)

    panel = with_client(SimpleNamespace(router=r.router, reg=r.reg, library=None, midi=None,
                                        learn=None))
    settle()
    yield SimpleNamespace(r=r, u=u, settle=settle, panel=panel)
    undo.install(None)


@pytest.fixture()
def page():
    """The wiring rig with one LFO route, a real undo carrying the banks'
    membership, and a bare panel over it."""
    from hyperspace.routing import Binding
    r = wiring_rig([Binding("lfo:1", "t.x", "position", 1.0)])
    u = undo.Undo(r.reg, r.router.table, banks=lambda: r.router._banks())
    undo.install(u)
    t = [0.0]

    def settle():
        for _ in range(3):
            t[0] += 1.0
            u.tick(t[0])
            ui_client.frame(panel)

    panel = with_client(SimpleNamespace(router=r.router, reg=r.reg, library=None, midi=None))
    settle()
    yield SimpleNamespace(r=r, u=u, settle=settle, panel=panel)
    undo.install(None)


def box_select(rig, probe, a, b, steps=10):
    """A real box-select: press on empty canvas at `a`, drag to `b`, let go
    (canvas units)."""
    io = imgui.get_io()
    s0, s1 = to_screen(probe, a), to_screen(probe, b)
    io.add_mouse_pos_event(*s0)
    frame(rig.panel)
    frame(rig.panel)
    io.add_mouse_button_event(0, True)
    frame(rig.panel)
    for i in range(1, steps + 1):
        u = i / steps
        io.add_mouse_pos_event(s0[0] + (s1[0] - s0[0]) * u, s0[1] + (s1[1] - s0[1]) * u)
        frame(rig.panel)
    frame(rig.panel)
    io.add_mouse_button_event(0, False)
    frame(rig.panel)
    frame(rig.panel)
    io.add_mouse_pos_event(-1.0, -1.0)
    frame(rig.panel)


def right_click(rig, probe, nid):
    """A real right-click on node `nid`'s title: the node's menu opens and
    is drawn on the frames that follow."""
    io = imgui.get_io()
    (px, py), (sx, _sy) = node_box(rig, nid)
    io.add_mouse_pos_event(*to_screen(probe, (px + sx * 0.35, py + 6.0)))
    frame(rig.panel)
    frame(rig.panel)
    io.add_mouse_button_event(1, True)
    frame(rig.panel)
    io.add_mouse_button_event(1, False)
    frame(rig.panel)
    frame(rig.panel)
    frame(rig.panel)


def left_click(rig, probe, nid):
    """A real click on node `nid`'s title: selected, alone."""
    io = imgui.get_io()
    (px, py), (sx, _sy) = node_box(rig, nid)
    io.add_mouse_pos_event(*to_screen(probe, (px + sx * 0.35, py + 6.0)))
    frame(rig.panel)
    frame(rig.panel)
    io.add_mouse_button_event(0, True)
    frame(rig.panel)
    io.add_mouse_button_event(0, False)
    frame(rig.panel)
    frame(rig.panel)


def centre_node(rig, probe, nid):
    """Pan so node `nid` sits in the middle of the canvas; its box after."""
    from ._5 import centre_on
    (px, py), (sx, sy) = node_box(rig, nid)
    centre_on(rig, probe, (px + sx / 2, py + sy / 2))
    return node_box(rig, nid)


def escape(rig):
    """Escape closes the open menu (keyboard nav on for the press; the
    shared io's flags put back after)."""
    io = imgui.get_io()
    flags = io.config_flags
    io.config_flags |= imgui.ConfigFlags_.nav_enable_keyboard
    try:
        io.add_mouse_pos_event(-1.0, -1.0)
        frame(rig.panel)
        io.add_key_event(imgui.Key.escape, True)
        frame(rig.panel)
        io.add_key_event(imgui.Key.escape, False)
        frame(rig.panel)
        frame(rig.panel)
    finally:
        io.config_flags = flags
    assert not imgui.is_popup_open("", imgui.PopupFlags_.any_popup_id)
