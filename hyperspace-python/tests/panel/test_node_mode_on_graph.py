# ruff: noqa: F811 — `rig` is support.node_desk's fixture, taken as each test's argument
"""Node mode's rows drawn on GRAPH: each a cable of its own kind, dormant when its player is on
the other deck, holding the routes it rests, offering leave when selected."""

from __future__ import annotations

import numpy as np
import pytest
from imgui_bundle import imgui
from support.analyzer import feed
from support.meta_controller import _pointed
from support.midi import FakeIn, FakeOut
from support.node_desk import K1, K2, pick_node
from support.node_desk import rig as desk_rig  # noqa: F401 — the fixture, under its name
from support.ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture
from support.undo import boot

from hyperspace import (
    apc40spec,
    devices,
    gamepad,
    graphview,
    node_desk,
    nodemode,
    routing,
    ui,
    ui_desk,
    ui_graph,
    undo,
)
from hyperspace.midi import MidiIO
from hyperspace.routing import Binding
from hyperspace.surface import desks

from ._8 import run_scenario

NM = graphview.NODE_MODE
DT = 1 / 60
AT_REST = (0.0, 0.0, 0.0, 0.0, -1.0, -1.0)
ROLE = "pad"


@pytest.fixture()
def rig(desk_rig):
    return desk_rig


@pytest.fixture()
def panel_rig(shell_rig):
    return shell_rig


def view_of(deck, devs):
    return graphview.build(deck.table, deck.reg, deck.router, devs)


def cables(view):
    return [c for c in view.cables if c.kind == NM]


# ---------------------------------------------------------------- a pad's rig


class StandIn(gamepad.Pad):
    """A real `Pad` whose frames are scripted."""

    def __init__(self):
        super().__init__()
        self.source = "usb"
        self.model = None
        self.frame()

    def poll(self, dt=0.0):
        pass

    def frame(self, axes=AT_REST, held=(), hat=0):
        self.prev_buttons, self.prev_hat = self.buttons, self.hat
        self.buttons = [1 if i in held else 0 for i in range(gamepad.N_BUTTONS)]
        self.hat = hat
        self.axes = list(axes)

    def lose(self):
        self.source = None
        self.buttons, self.prev_buttons, self.hat, self.prev_hat = [], [], 0, 0


def stick(**axes):
    """A frame's raw axes: `lx=1.0` a stick all the way, `rt=1.0` a trigger right down."""
    out = list(AT_REST)
    for name, v in axes.items():
        i = gamepad.AXES.index(name.upper())
        out[i] = 2 * v - 1 if name in ("lt", "rt") else v
    return out


def pad_rig(tmp_path):
    p = _pointed(boot(tmp_path / "pad" / "home"))
    ctx = devices.Context(reg=p.one.reg, table=p.one.table)
    p.io = StandIn()
    p.pad = devices.PadDevice(ROLE, {}, ctx, io=p.io)
    p.pad._dt = DT
    p.devs = devices.DeviceRegistry(devices=[p.pad], ctx=ctx)
    ctx.devices = p.devs
    p.devs.point(p.meta.pointer, p.meta.panel_pointer)
    node_desk.install(p.meta, p.devs)
    p.nd1, p.nd2 = p.one.table.node_desk, p.two.table.node_desk
    return p


def pad_params(deck, n=30):
    """Modulatable params no row of `deck` touches, on no steering job, for a node to hold."""
    used = {b.target for b in deck.table.bindings}
    jobs = ("camera.", "rot.", "ui.", "totem.", "poi.", "output.", "tempo.", "desk.", "edit.")
    out = [p.id for p in deck.reg if p.modulatable and not p.alias and p.id not in used
           and not p.id.startswith(jobs)]
    out = nodemode.fillable(deck.reg, out, routed=True)
    assert len(out) >= n
    return out[:n]


def point_pad(p, n):
    """Player 1's pad on a node of deck 1 holding `n` params."""
    pids = pad_params(p.one, n)
    p.one.loaded_patch.node_params = lambda _n: pids
    assert p.one.loaded_patch.point_node_mode(1, "gamepad", min(p.one.loaded_patch._pointable())) is None
    return pids


def pad_step(p, axes=AT_REST):
    """One frame: the pad's rows, then the router's pass, then the land."""
    p.io.frame(axes)
    p.pad.act(p.one.router)
    feed(p.one.router, np.zeros(32))
    p.one.router.modulate(DT, 100.0)
    p.one.reg.apply()


# ---------------------------------------------------------------- a cable per row


def _a_cable_for_every_row_that_acts(rig):
    assert not cables(view_of(rig.one, rig.devs))
    node, _ = pick_node(rig.one)
    rig.one.loaded_patch.point_node_mode(1, "midi", node)
    view = view_of(rig.one, rig.devs)
    got = cables(view)
    rows = rig.nd1.rows()
    assert len(got) == len(rows) > 0
    assert {c.dst_port for c in got} == {f"{graphview.BASE}:{b.target}" for b in rows}
    assert all(c.src_port in view.pins and c.dst_port in view.pins for c in got)
    first = next(c for c in got if c.ref[1] is rows[0])
    assert "node mode: player 1, K1 →" in first.label
    assert view.owner(first.src_port)[0].id == f"device:{rig.desk.role}"
    assert not first.dormant


def _a_pad_cable_for_every_row_lands_as_a_route_does(tmp_path):
    p = pad_rig(tmp_path)
    try:
        point_pad(p, 3)
        view = view_of(p.one, p.devs)
        got = cables(view)
        rows = p.one.table.node_rows(ROLE)
        assert len(got) == 3
        # (the node's own pin when the param's port is another node's, as on a desk)
        assert all(c.dst_port.startswith((f"{graphview.MOD}:", f"{graphview.NODE_PIN}:"))
                   for c in got)
        assert all(c.ref[0] == ROLE and c.label.startswith("node mode: player 1, ") for c in got)
        assert not any(c.kind == "route" and c.ref in rows for c in view.cables)
    finally:
        undo.install(None)


def _a_node_whose_params_sit_elsewhere_gets_its_cables_on_itself(rig):
    node, params = pick_node(rig.one)
    view0 = view_of(rig.one, rig.devs)
    other = next(n.id for n in view0.nodes if n.id.startswith("render:") and n.id != node
                 and view0.pins.get(f"{graphview.BASE}:{params[0]}", ("",))[0] != n.id)
    rig.one.loaded_patch.pointable = lambda _n: True
    rig.one.loaded_patch._pointable = lambda *_a: {other, node}
    rig.one.loaded_patch.node_params = lambda n: params[:2] if n == other else params
    assert rig.one.loaded_patch.point_node_mode(1, "midi", other) is None
    view = view_of(rig.one, rig.devs)
    got = cables(view)
    assert got and all(view.owner(c.dst_port)[0].id == other for c in got)
    assert got[0].dst_port == f"{graphview.NODE_PIN}:{other}|{params[0]}"
    port = view.owner(got[0].dst_port)[1]
    assert port.param == params[0] and port.patched
    graphview.refresh(view, rig.one.reg, rig.one.router, None)
    # …which takes no drag: nothing can wire a row onto a pin only node mode lands on
    before = list(rig.one.table.bindings)
    edit = graphview.Edit(rig.one.table, rig.one.reg, rig.one.router, view)
    got_said = edit.connect(got[0].src_port, got[0].dst_port)
    assert isinstance(got_said, graphview.Refusal)
    assert list(rig.one.table.bindings) == before


def _a_param_with_no_port_of_its_own_gets_one(rig):
    """A continuous param no route can move has no port until something reaches it."""
    node, _ = pick_node(rig.one)
    free = next(p.id for p in rig.one.reg if not p.modulatable and not p.alias
                and p.kind.name == "CONTINUOUS" and routing.meta_refusal(p.id) is None)
    assert f"{graphview.BASE}:{free}" not in view_of(rig.one, rig.devs).pins
    rig.one.loaded_patch.node_params = lambda _n: [free]
    rig.one.loaded_patch.point_node_mode(1, "midi", node)
    view = view_of(rig.one, rig.devs)
    assert f"{graphview.BASE}:{free}" in view.pins
    assert [view.owner(c.dst_port)[0].id for c in cables(view)] == [node]


@pytest.mark.parametrize("scenario", [
    _a_cable_for_every_row_that_acts,
    _a_pad_cable_for_every_row_lands_as_a_route_does,
    _a_node_whose_params_sit_elsewhere_gets_its_cables_on_itself,
    _a_param_with_no_port_of_its_own_gets_one,
], ids=lambda f: f.__name__.lstrip("_"))
def test_one_node_mode_cable_per_row_on_the_pointed_nodes_ports(request, scenario):
    run_scenario(request, scenario)


# ---------------------------------------------------------------- its own kind, dormant away


def _a_cable_is_its_own_kind():
    c = graphview.node_mode_cable(2, "src", "dst", "LX", "Mix")
    assert c.kind == NM and not c.dormant and not c.off
    asleep = graphview.node_mode_cable(2, "src", "dst", "LX", "Mix", dormant=True)
    assert asleep.dormant and asleep.off


def _a_desk_cable_on_the_other_deck_is_dormant_until_entered(rig):
    node, _ = pick_node(rig.two)
    rig.two.loaded_patch.point_node_mode(1, "midi", node)
    view = view_of(rig.two, rig.devs)
    got = cables(view)
    assert got and all(c.kind == NM and c.dormant and c.off for c in got)
    graphview.refresh(view, rig.two.reg, rig.two.router, None)
    assert all(c.dormant for c in cables(view))
    rig.nd2.enter(rig.desk.role, node)
    awake = view_of(rig.two, rig.devs)
    graphview.refresh(awake, rig.two.reg, rig.two.router, None)
    assert cables(awake) and not any(c.off or c.dormant for c in cables(awake))


def _a_pad_cable_is_dormant_with_the_pad_on_the_other_deck(tmp_path):
    p = pad_rig(tmp_path)
    try:
        point_pad(p, 2)
        p.meta.point(ROLE, p.two)
        away = cables(view_of(p.one, p.devs))
        assert away and all(c.dormant and c.off for c in away)
    finally:
        undo.install(None)


def _a_row_is_away_as_its_desk_is_pointed(rig):
    node, _ = pick_node(rig.one)
    rig.nd1.enter(rig.desk.role, node)
    row = rig.nd1.rows()[0]
    assert rig.one.table.node_row_away(row) is False
    rig.meta.point(rig.desk.role, rig.two)
    assert rig.one.table.node_row_away(row) is True
    saved = next(b for b in rig.one.table.desk())
    assert rig.one.table.node_row_away(saved) is None


@pytest.mark.parametrize("scenario", [
    _a_cable_is_its_own_kind,
    _a_desk_cable_on_the_other_deck_is_dormant_until_entered,
    _a_pad_cable_is_dormant_with_the_pad_on_the_other_deck,
    _a_row_is_away_as_its_desk_is_pointed,
], ids=lambda f: f.__name__.lstrip("_"))
def test_a_node_mode_cable_is_its_own_kind_and_dormant_away(request, scenario):
    run_scenario(request, scenario)


# ---------------------------------------------------------------- reading its param


def _a_desk_cable_reads_its_param_and_stays_lit_with_no_lane(rig):
    node, _ = pick_node(rig.one)
    rig.nd1.enter(rig.desk.role, node)
    view = view_of(rig.one, rig.devs)
    c = cables(view)[0]
    p = rig.one.reg[c.ref[1].target]
    p.set_norm(0.5)
    graphview.refresh(view, rig.one.reg, rig.one.router, None)
    assert c.live == pytest.approx(p.eff_norm)
    assert not c.dormant


def _a_pads_wire_follows_its_stick_and_sleeps_with_it(tmp_path):
    p = pad_rig(tmp_path)
    try:
        point_pad(p, 2)
        pad_step(p, stick(lx=1.0))
        view = view_of(p.one, p.devs)
        graphview.refresh(view, p.one.reg, p.one.router)
        lx = next(c for c in view.cables if c.kind == NM and c.addr == "axis:LX")
        assert lx.live == pytest.approx(1.0) and not lx.dormant
        p.io.lose()
        p.pad.act(p.one.router)
        graphview.refresh(view, p.one.reg, p.one.router)
        assert lx.live is None and lx.dormant
    finally:
        undo.install(None)


@pytest.mark.parametrize("scenario", [
    _a_desk_cable_reads_its_param_and_stays_lit_with_no_lane,
    _a_pads_wire_follows_its_stick_and_sleeps_with_it,
], ids=lambda f: f.__name__.lstrip("_"))
def test_a_node_mode_cable_reads_its_params_value(request, scenario):
    run_scenario(request, scenario)


# ---------------------------------------------------------------- the routes it holds


def _route_cable(rig, route):
    view = view_of(rig.one, rig.devs)
    return next(c for c in view.cables if c.kind == "route" and c.ref is route)


def _a_route_at_rest_says_so_and_comes_back(rig):
    node, params = pick_node(rig.one)
    route = Binding("lane@analyzer:0", params[0], "push", 0.5)
    rig.one.table.set_routes([*rig.one.table.routes(), route])
    assert graphview.NODE_MODE_HOLDS not in _route_cable(rig, route).label
    was = graphview.key(rig.one.table, rig.one.reg, rig.one.router, rig.devs, None, None)
    rig.nd1.enter(rig.desk.role, node)
    assert graphview.key(rig.one.table, rig.one.reg, rig.one.router, rig.devs, None, None) != was
    c = _route_cable(rig, route)
    assert c.off and graphview.NODE_MODE_HOLDS in c.label
    h = next(x for x in rig.nd1.held() if x.role == rig.desk.role)
    assert ui_graph.RESTING.format(n=1, s="") in ui_graph.node_mode_words(
        rig.nd1, h, node, view_of(rig.one, rig.devs))
    rig.nd1.leave(rig.desk.role)
    c = _route_cable(rig, route)
    assert not c.off and graphview.NODE_MODE_HOLDS not in c.label


def _a_route_a_loop_will_cut_is_promised_nothing(rig):
    rig.one.lfos.add(1)
    route = Binding("lfo:0", "lfo.1.rate", "push", 0.5)     # the voice's output onto its own knob
    router, t = rig.one.router, rig.one.table
    t.set_routes([*t.routes(), route])
    key = (route.source, route.target)
    assert key in router.modgraph_cut and key in router.modgraph_stays_cut
    assert rig.nd1.enter(rig.desk.role, "lfo.1") is None
    assert t.node_holds(route)
    assert key not in router.modgraph_cut and key in router.modgraph_stays_cut
    view = view_of(rig.one, rig.devs)
    c = next(x for x in view.cables if x.kind == "route" and x.ref is route)
    for _ in range(2):
        assert c.off and graphview.NODE_MODE_HOLDS not in c.label
        assert "a loop needs a delay" in c.label
        graphview.refresh(view, rig.one.reg, router, None)
    h = next(x for x in rig.nd1.held() if x.role == rig.desk.role)
    assert not any("at rest" in w for w in ui_graph.node_mode_words(rig.nd1, h, "lfo.1", view))
    rig.nd1.leave(rig.desk.role)
    assert key in router.modgraph_cut                       # …as it said
    assert key in router.modgraph_stays_cut


def _a_switched_off_route_is_promised_nothing(rig):
    node, params = pick_node(rig.one)
    route = Binding("lane@analyzer:0", params[0], "push", 0.5)
    route.enabled = False
    rig.one.table.set_routes([*rig.one.table.routes(), route])
    rig.nd1.enter(rig.desk.role, node)
    assert rig.one.table.node_holds(route)
    c = _route_cable(rig, route)
    assert c.off and graphview.NODE_MODE_HOLDS not in c.label


def _a_saved_row_under_a_filled_control_is_drawn_faint(rig):
    node, params = pick_node(rig.one)
    rig.one.loaded_patch.node_params = lambda _n: params[:1]
    t = rig.one.table
    k1 = next(b for b in t.desk() if b.source == f"cc:0:{K1}")
    k2 = next(b for b in t.desk() if b.source == f"cc:0:{K2}")
    rig.one.loaded_patch.point_node_mode(1, "midi", node)
    view = view_of(rig.one, rig.devs)
    under = next(c for c in view.cables if c.kind == "setter" and c.ref is k1)
    free = next(c for c in view.cables if c.kind == "setter" and c.ref is k2)
    assert under.off and graphview.UNDER_NODE_MODE.strip() in under.label
    assert not free.off and graphview.UNDER_NODE_MODE.strip() not in free.label


@pytest.mark.parametrize("scenario", [
    _a_route_at_rest_says_so_and_comes_back,
    _a_route_a_loop_will_cut_is_promised_nothing,
    _a_switched_off_route_is_promised_nothing,
    _a_saved_row_under_a_filled_control_is_drawn_faint,
], ids=lambda f: f.__name__.lstrip("_"))
def test_a_held_or_shadowed_route_is_drawn_off_and_comes_back(request, scenario):
    run_scenario(request, scenario)


# ---------------------------------------------------------------- a folded group


def test_a_folded_group_gives_node_mode_cables_boundary_pins(rig):
    node, _ = pick_node(rig.one)
    rig.one.loaded_patch.point_node_mode(1, "midi", node)
    view = view_of(rig.one, rig.devs)
    entries = [{"id": "g1", "name": "g", "nodes": [node], "open": False}]
    graphview.attach_groups(view, entries, rig.one.table)
    g = view.groups[0]
    mine = [c for c in cables(view) if c.id in g.ends]
    assert mine and all(g.ends[c.id][1] for c in mine)
    _, bundles = graphview.wiring(view, lambda _nid: True, folded=graphview.folded(view))
    assert any(b.dst == g.id and b.id.endswith("|node") and b.in_pin for b in bundles)


# ---------------------------------------------------------------- the side pane


def _pane(panel, view, sel, monkeypatch, nd, press=None) -> list[str]:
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


@pytest.mark.parametrize("what", ["bundle", "cable"])
def test_a_selected_node_mode_cable_or_bundle_offers_leave(rig, panel_rig, monkeypatch, what):
    node, _ = pick_node(rig.one)
    rig.nd1.enter(rig.desk.role, node)
    view = view_of(rig.one, rig.devs)
    if what == "bundle":
        _, bundles = graphview.wiring(view, lambda _nid: True)
        sel = ("bundle", next(b for b in bundles if b.id.endswith("|node")))
    else:
        sel = ("cable", cables(view)[0])
    said = _pane(panel_rig.panel, view, sel, monkeypatch, rig.nd1)
    assert graphview.LEAVE_WORDS in said
    if what == "bundle":
        assert not any(graphview.EXPAND_TO_EDIT in s for s in said)
    else:
        assert "NODE MODE" in said and "NODE_MODE" not in said
    assert f"{rig.desk.role}: leave node mode" in said
    if what == "bundle":
        assert rig.nd1.rows()
    _pane(panel_rig.panel, view, sel, monkeypatch, rig.nd1, press=f"{rig.desk.role}: leave")
    assert not rig.nd1.rows()


def _second_desk(rig, node) -> None:
    """A second desk, player 2's, pointed at `node` of deck 1."""
    t = rig.one.table
    io2 = MidiIO(rig.one.reg, t, inp=FakeIn(), out=FakeOut(), learner=rig.one.learn, role="launch")
    second = devices.MidiDevice("launch", {"profile": "apc40"},
                                devices.Context(reg=rig.one.reg, table=t), io=io2)
    rig.devs.devices.append(second)
    t.midi_roles = (rig.desk.role, "launch")
    rig.meta.players.hold("launch", 2)
    second.point(rig.meta.pointer("launch"), rig.meta.panel_pointer)
    assert rig.nd1.enter("launch", node) is None


def test_the_pane_counts_this_desks_resting_routes(rig):
    node, params = pick_node(rig.one)
    patch = rig.one.loaded_patch
    other = next(n for n in sorted(patch._pointable())
                 if n != node and rig.nd1.refusal(rig.desk.role, n) is None
                 and not set(patch.node_params(n)) & set(params)
                 and not any(b.target in patch.node_params(n) for b in rig.one.table.bindings))
    theirs = nodemode.fillable(rig.one.reg, patch.node_params(other))[0]
    off = Binding("lane@analyzer:1", params[1], "push", 0.5)
    off.enabled = False
    rig.one.table.set_routes([*rig.one.table.routes(), Binding("lane@analyzer:0", params[0], "push", 0.5),
                              off, Binding("lane@analyzer:0", theirs, "push", 0.5)])
    _second_desk(rig, other)
    rig.nd1.enter(rig.desk.role, node)
    assert theirs in rig.one.table.node_held()      # held, by the other desk, on the other node
    h = next(x for x in rig.nd1.held() if x.role == rig.desk.role)
    assert ui_graph.RESTING.format(n=1, s="") in ui_graph.node_mode_words(
        rig.nd1, h, node, view_of(rig.one, rig.devs))


def test_the_on_screen_desk_shows_the_node_row(rig):
    node, params = pick_node(rig.one)
    t = rig.one.table
    before = desks.key(t)
    rig.one.loaded_patch.point_node_mode(1, "midi", node)
    assert desks.key(t) != before
    b = desks.lit(t)["K1"]
    assert b is rig.nd1.rows()[0] and b.target == params[0]
    assert ui_desk.text(rig.one.reg, b) == b.words == rig.one.reg[params[0]].label
    assert desks.mappable(t, next(c for c in apc40spec.LAYOUT if c.glyph == "K1").source) is None
