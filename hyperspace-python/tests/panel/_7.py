"""Rigs and helpers the node-mode map and rows tests share: a desk's rig and helpers over two
`Deck`s, a pad's rig over a stand-in pad on the real router, and the graph pane's chip block."""

from __future__ import annotations

import inspect
from types import SimpleNamespace
from typing import Any

import mido
import numpy as np
import pytest
from imgui_bundle import imgui
from support.analyzer import feed
from support.graph_json import Stub
from support.loadable import have_channels
from support.meta_controller import DESK, _pointed
from support.midi import FakeIn, FakeOut
from support.node_desk import K1, K2, K3, pick_node
from support.undo import boot

from hyperspace import (
    apc40,
    devices,
    gamepad,
    graphview,
    node_desk,
    nodemode,
    ui_client,
    ui_graph,
    ui_menu,
    undo,
)
from hyperspace.bands import CEIL
from hyperspace.midi import MidiIO
from hyperspace.routing import Binding
from hyperspace.surface import Reply
from hyperspace.surface.refusal import REFUSED, Refusal

DT = 1 / 60
AT_REST = (0.0, 0.0, 0.0, 0.0, -1.0, -1.0)
LX, LY, RX, RY, LT, RT = range(6)
ROLE, SECOND = "pad", "pad2"
NM = graphview.NODE_MODE
D1, D5 = 0x10, 0x14
FADER = apc40.CC_FADER


# ---------------------------------------------------------------- a desk's


def cc(control, value, channel=0):
    return mido.Message("control_change", channel=channel, control=control, value=value)


def note(n, vel=127, channel=0):
    return mido.Message("note_on" if vel else "note_off", channel=channel, note=n, velocity=vel)


def run_case(request, case) -> None:
    """Call `case` with the fixtures its parameters name."""
    names = [n for n, p in inspect.signature(case).parameters.items()
             if p.default is inspect.Parameter.empty]
    case(**{n: request.getfixturevalue(n) for n in names})


def cases(*fns):
    """The parameters of a test run over scenario functions, each by its own name."""
    return [pytest.param(fn, id=fn.__name__) for fn in fns]


def generic_above(rig):
    t = rig.one.table
    io = MidiIO(rig.one.reg, t, inp=FakeIn(), out=FakeOut(), learner=rig.one.learn,
                role="box", profile="generic")
    box = devices.MidiDevice("box", {"profile": "generic"},
                             devices.Context(reg=rig.one.reg, table=t), io=io)
    rig.devs.devices.insert(0, box)
    t.midi_roles = rig.devs.midi_roles()
    return box


def make_small(deck, *pids) -> None:
    """Every node of `deck`'s patch holds only `pids`, for a test of a small node."""
    deck.loaded_patch.node_params = lambda _node: list(pids)


def dropdown(deck) -> str:
    """A dropdown of `deck`'s patch a knob can hold, on no row of the table's."""
    rows = {b.target for b in deck.table.bindings}
    return next(p.id for p in deck.reg if p.kind is nodemode.Kind.ENUM and p.id not in rows
                and nodemode.fillable(deck.reg, [p.id]) == [p.id] and len(p.names) >= 4)


def on_first_param(rig, source, op):
    """A row on the first param of a node, the desk pointed there: the row, and the param."""
    node, params = pick_node(rig.one)
    b = Binding(source, params[0], op, 0.5)
    rig.one.table.bindings.append(b)        # (past the referee: a file's, or another build's)
    rig.one.table.rows_serial += 1
    rig.one.loaded_patch.point_node_mode(1, "midi", node)
    return b, params[0]


def dispatch_agrees(rig, b, faders=range(8)) -> bool:
    """Does `dispatch` send every channel of fader row `b` to something other than `b`?"""
    t = rig.one.table
    return all(not any(x is b for x in t.dispatch("cc", ch, FADER, DESK)) for ch in faders)


def _fader_row(params, invariant=False):
    return Binding(f"cc:*:{FADER}", params[0], "abs", ring=0,
                   layer=None if invariant else "preset")


AWKWARD = {
    "disabled invariant": lambda ps: [Binding(f"cc:0:{K1}", "shape.1.speed", "abs", enabled=False)],
    "invariant": lambda ps: [Binding(f"cc:0:{K2}", "shape.1.speed", "abs")],
    "any-channel invariant": lambda ps: [Binding(f"cc:*:{FADER}", "shape.1.speed", "abs", ring=0)],
    "any-channel mapping": lambda ps: [_fader_row(ps)],
    "qualified mapping": lambda ps: [Binding(f"cc@{DESK}:0:{K1}", ps[0], "abs", layer="preset")],
    "qualified invariant": lambda ps: [Binding(f"cc@{DESK}:0:{K3}", "shape.1.speed", "abs")],
    "qualified any-channel": lambda ps: [Binding(f"cc@{DESK}:*:{FADER}", "shape.1.speed", "abs")],
    "one channel of a device knob": lambda ps: [Binding(f"cc:3:{D1}", "shape.1.speed", "abs")],
    "disabled mapping": lambda ps: [Binding(f"cc:0:{K1}", ps[0], "abs", layer="preset",
                                            enabled=False)],
    "global row on the node": lambda ps: [Binding(f"cc:0:{K1}", ps[0], "abs", layer="global")],
    "a pad's row on the node": lambda ps: [Binding("axis:LX", ps[0], "push", 0.5)],
    "an other desk's row": lambda ps: [Binding(f"cc@launch:0:{K1}", ps[0], "abs", layer="preset")],
}


def _channels(source):
    b = Binding(source, "")
    return range(16) if b.channel is None else (b.channel,)


def reaches_what_it_says(rig, params, added):
    """By `dispatch`: every filled control reaches its param and nothing else, on every
    channel it can arrive on; every param is filled, kept or listed; a row kept stays."""
    t = rig.one.table
    now = rig.nd1._follow(DESK)
    for b in now.rows:
        for ch in _channels(b.bare):
            assert [x.target for x in t.dispatch(b.kind, ch, b.number, DESK)] == [b.target], b
    assert sorted((*[s.param for s in now.fit.slots], *now.fit.kept, *now.fit.over)) == (
        sorted(params))
    assert len({b.control for b in now.rows}) == len(now.rows)
    for b in added:
        if b.enabled and b.is_midi and t.serves(DESK, b) and b.layer in (None, "preset"):
            for ch in _channels(b.bare):
                assert any(x is b for x in t.dispatch(b.kind, ch, b.number, DESK)), (b, ch)
            assert not rig.nd1.under(b)


def modulated(rig, deck=None):
    """A node, the param its K1 fills, and an analyzer route on that param, on `deck`."""
    deck = deck or rig.one
    node, params = pick_node(deck)
    pid = next(p for p in params[:24] if deck.reg[p].modulatable)
    deck.loaded_patch.node_params = lambda _n: [pid, *[p for p in params if p != pid]]
    route = Binding("lane@analyzer:0", pid, "push", 0.5)
    deck.table.set_routes([*deck.table.routes(), route])
    deck.reg[pid].set_norm(0.25)
    return node, pid, route


def _pass(deck) -> None:
    """One pass with the analyzer's first lane full up."""
    lanes = np.zeros(32)
    lanes[:] = CEIL
    feed(deck.router, lanes)
    deck.router.modulate(1 / 60, 100.0)
    deck.reg.apply()


def rides(deck, pid) -> bool:
    """Does the route move the param, over a few frames (a follower may ease in)?"""
    for _ in range(6):
        _pass(deck)
    return deck.reg[pid].value != pytest.approx(deck.reg[pid].base)


def rides_after_load(deck, patch, stem, pid) -> bool:
    patch.load(stem)
    deck.reg[pid].set_norm(0.25)
    return rides(deck, pid)


def _at(deck, level: float) -> None:
    """One pass with the analyzer's lanes at `level` of their range."""
    lanes = np.zeros(32)
    lanes[:] = level * CEIL
    feed(deck.router, lanes)
    deck.router.modulate(1 / 60, 100.0)
    deck.reg.apply()


def settle(deck, level: float = 1.0, frames: int = 8) -> None:
    for _ in range(frames):
        _at(deck, level)


def let_through(rig, deck=None):
    """`modulated`, its analyzer route behind a pinch that is held throughout: a
    modulator's row a person lets through, which the base chase commits."""
    deck = deck or rig.one
    node, pid, route = modulated(rig, deck)
    row = next(b for b in deck.table.routes() if b == route)
    row.when = "hand:0"
    deck.router.feed("hand", [1.0] * 16)
    return node, pid, row


def committed(rig):
    """A route on a param with its offset chased into the base, the verb let go."""
    node, pid, route = let_through(rig)
    deck = rig.one
    settle(deck)
    assert deck.reg.base_chase(True)
    settle(deck)
    assert not deck.reg.base_chase(False)
    settle(deck)
    p = deck.reg[pid]
    assert p._trim and p.norm == pytest.approx(p.eff_norm)
    return node, p, route


# ---------------------------------------------------------------- a pad's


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

    def lose(self):
        self.source = None
        self.buttons, self.prev_buttons, self.hat, self.prev_hat = [], [], 0, 0


def push(**axes):
    """A frame's raw axes: `lx=1.0` a stick all the way, `rt=1.0` a trigger right down."""
    out = list(AT_REST)
    for name, v in axes.items():
        i = gamepad.AXES.index(name.upper())
        out[i] = 2 * v - 1 if name in ("lt", "rt") else v
    return out


def make_pad_rig(tmp_path, model=None, *, second=None, desk=False):
    p = _pointed(boot(tmp_path / "home"))
    for deck in (p.one, p.two):         # a channel each: its dropdowns are a node's to hold
        have_channels(deck, "a")
    ctx = devices.Context(reg=p.one.reg, table=p.one.table)
    made = []
    if desk:
        p.desk = devices.MidiDevice(DESK, {"profile": "apc40"}, ctx, io=p.r.midi)
        p.one.table.midi_roles = (DESK,)
        made.append(p.desk)
    p.io = StandIn(model)
    p.pad = devices.PadDevice(ROLE, {}, ctx, io=p.io)
    p.pad._dt = DT
    made.append(p.pad)
    if second is not None:
        p.io2 = StandIn(second)
        p.pad2 = devices.PadDevice(SECOND, {}, ctx, io=p.io2)
        p.pad2.qualify("p2")
        p.pad2._dt = DT
        made.append(p.pad2)
    p.devs = devices.DeviceRegistry(devices=made, ctx=ctx)
    ctx.devices = p.devs
    p.devs.point(p.meta.pointer, p.meta.panel_pointer)
    node_desk.install(p.meta, p.devs)
    p.nd1, p.nd2 = p.one.table.node_desk, p.two.table.node_desk
    p.patch = p.one.loaded_patch
    return p


@pytest.fixture()
def pad_rig(tmp_path):
    yield make_pad_rig(tmp_path)
    undo.install(None)


def params_for(deck, n=30, skip=()) -> list[str]:
    """Modulatable params no row of `deck` touches, on no steering job, for a node to hold."""
    used = {b.target for b in deck.table.bindings}
    jobs = ("camera.", "rot.", "ui.", "totem.", "poi.", "output.", "tempo.", "desk.", "edit.")
    out = [p.id for p in deck.reg if p.modulatable and not p.alias and p.id not in used
           and p.id not in skip and not p.id.startswith(jobs) and not p.integer]
    out = nodemode.fillable(deck.reg, out, routed=True)
    assert len(out) >= n
    return out[:n]


def a_node(deck) -> str:
    """A node `deck`'s patch can point at: `node_params` says what it holds, in these tests."""
    return min(deck.loaded_patch._pointable())


def point(p, *pids, deck=None, player=1, node=None):
    """Player `player`'s pad on a node holding `pids` (default: plenty) of `deck`."""
    deck = deck or p.one
    pids = list(pids) or params_for(deck)
    deck.loaded_patch.node_params = lambda _n: pids
    assert deck.loaded_patch.point_node_mode(player, "gamepad", node or a_node(deck)) is None
    return pids


def clear_buttons(deck) -> None:
    """A table with nothing on the pad's buttons, so its pairs are free."""
    deck.table.bindings[:] = [b for b in deck.table.bindings
                              if b.scheme not in ("pad", "hat", "pair")]


def rows(p, role=ROLE, deck=None):
    return (deck or p.one).table.node_rows(role)


def step(p, axes=AT_REST, deck=None, *, held=(), hat=0, pad=None):
    """One frame: the pad's rows and steering job, then the pass, then the land."""
    deck = deck or p.one
    pad = pad or p.pad
    pad.io.frame(axes, held, hat)
    pad.act(deck.router)
    feed(deck.router, np.zeros(32))
    deck.router.modulate(DT, 100.0)
    deck.reg.apply()


def dropdowns_for(deck, n=3) -> list[str]:
    """Dropdowns no row of `deck` touches, for a node to hold."""
    used = {b.target for b in deck.table.bindings}
    out = nodemode.dropdowns(deck.reg, [p.id for p in deck.reg if p.id not in used
                                        and not p.id.startswith(("view.", "ghost.", "pad."))])
    out = [pid for pid in out if len(deck.reg[pid].names) >= 3]
    assert len(out) >= n
    return out[:n]


def route_on(deck, pid):
    route = Binding("lane@analyzer:0", pid, "push", 0.5)
    deck.table.set_routes([*deck.table.routes(), route])
    deck.reg[pid].set_norm(0.25)
    return route


def pass_value(deck) -> None:
    lanes = np.full(32, CEIL, dtype=float)
    feed(deck.router, lanes)
    deck.router.modulate(DT, 100.0)
    deck.reg.apply()


# ---------------------------------------------------------------- the graph pane's


def cables(view):
    return [c for c in view.cables if c.kind == NM]


def block(panel, nd, monkeypatch, chips, press=None):
    """A selected node's controllers on a stand-in node mode read: the menu's
    rows (`desk_rows`) into `chips`, `press` the start of the row to pick, its
    verb answered as `nd` says; and the words under the name drawn."""
    serve(panel, nd, monkeypatch)
    m = ui_menu.Menu("t")
    ui_graph.desk_rows(panel, nd.read, "render:acid.1", m)
    chips.extend(m.labels())
    row = m.starting(press) if press is not None else None
    if row is not None:
        m.pick(row.id)
    imgui.new_frame()
    imgui.begin("t")
    ui_graph._desk_words(panel, nd.read, SimpleNamespace(id="render:acid.1"))
    imgui.end()
    imgui.end_frame()


def serve(panel, nd, monkeypatch) -> None:
    """The panel's node mode read is `nd.read`, and a node mode verb it sends
    is kept in `nd.entered` and refused in `nd.said`'s words, when it has
    words; with `nd.busy`'s words the engine will not queue it."""
    monkeypatch.setattr(ui_graph, "_node_mode", lambda _p, _nid: nd.read)
    client = ui_client.of(panel)

    def send(*commands, label="", heard=None):
        if nd.busy is not None:
            client.said = nd.busy
            return False
        nd.entered.extend(commands)
        if heard is not None:
            heard(Reply(nd.said is None, None if nd.said is None else Refusal(REFUSED, nd.said)))
        return True
    monkeypatch.setattr(client, "send", send)


def fake_nd(**kw) -> Any:
    """A node mode read of render:acid.1 holding one controller, `kw` over its fields."""
    h = {"role": "apc40", "player": 1, "node": "render:acid.1", "on_here": False,
         "refusal": None, "map": [], "targets": [], "kind": "midi"}
    h.update(kw)
    return SimpleNamespace(read={"node": "render:acid.1", "pointable": True, "controllers": [h]},
                           h=h, entered=[], said=None, busy=None)


def effect_with_slot(rig) -> tuple[str, object]:
    """An effect and a second slot on it in deck 1's section, by the picker's own verbs."""
    gs = rig.one.loaded_patch.graph
    gs.attach(Stub())
    e = graphview.Edit(graph=gs, push=lambda _label: None)
    assert e.add_node("effect", "acid") is None
    name = e.added
    assert e.add_node("slot", name) is None
    assert e.slots_on(name) == [f"{name}.slot.2"]
    return f"render:{name}", gs.spec



# ---------------------------------------------------------------- the dials'


def spy(monkeypatch):
    from hyperspace.ui import Panel
    faces, rows = [], []
    draw, row = Panel._dial, Panel._row
    monkeypatch.setattr(Panel, "_dial", lambda self, vals, names, *a:
                        faces.append((list(vals), names)) or draw(self, vals, names, *a))
    monkeypatch.setattr(Panel, "_row", lambda self, pid, *a, **kw:
                        rows.append(pid) or row(self, pid, *a, **kw))
    return faces, rows


def pane(panel, pad):
    """The pad node's details, as GRAPH draws them in its side pane."""
    from support.ui_shell import frame
    frame(panel, "graph")
    st = ui_graph._state(panel)
    n = graphview.VNode("device:pad", "device", "pad",
                        ref=graphview.node_ref(SimpleNamespace(kind="gamepad", io=pad), panel.pad))
    imgui.new_frame()
    imgui.begin("side", None)
    ui_graph._node_side(panel, st, st["view"], n)
    imgui.end()
    imgui.end_frame()
