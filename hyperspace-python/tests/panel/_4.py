"""Rigs and helpers this part's pane-fit, id, undo and patch-strip tests share: the players board over
a real meta controller, and the LFO page's own panel."""

from __future__ import annotations

from contextlib import contextmanager
from types import SimpleNamespace

from imgui_bundle import imgui, implot
from support.analyzer import engine
from support.local_client import local_client
from support.ui_shell import build_rig, frame
from ui_driver import Driver

from hyperspace import deck as deck_mod
from hyperspace import devices, lfo, tempo, ui_players, undo
from hyperspace.app import CONTROL_SIZE
from hyperspace.control import Control
from hyperspace.deck import MetaController
from hyperspace.library import Library
from hyperspace.params import Registry, build_registry
from hyperspace.players import Players
from hyperspace.routing import Bindings, Router
from hyperspace.ui import PAGE_KEYS, Panel, apply_style, load_fonts
from hyperspace.view import ViewState

WIDE = (1600, 900)

# ---- the players board ----


class Fake(devices.Base):
    """A controller of `kind` with a status to read."""

    def __init__(self, role, kind="gamepad", said="connected", ctx=None):
        super().__init__(role, None, ctx)
        self.kind, self.said, self.io = kind, said, object()

    @property
    def status(self):
        return self.said


def with_meta(r, tmp_path, monkeypatch, roles=("pad", "p2", "apc40", "leap")):
    """The real meta controller over stand-in decks, and a list of controllers."""
    monkeypatch.setattr(deck_mod, "meta_stack", lambda first, moves=None: SimpleNamespace())
    monkeypatch.setattr(deck_mod.undos, "install_meta", lambda u: None)
    meta = MetaController(SimpleNamespace(name="one", undo=SimpleNamespace()),
                          SimpleNamespace(name="two", undo=SimpleNamespace()),
                          Players.load(tmp_path))
    ctx = devices.Context(players=meta.players)
    kinds = {"apc40": "midi", "leap": "hands"}
    devs = [Fake(role, kinds.get(role, "gamepad"), ctx=ctx) for role in roles]
    regs = devices.DeviceRegistry(devices=devs, ctx=ctx)
    meta.players.tell(roles, ("pad", "apc40"))
    regs.point(meta.pointer, meta.panel_pointer)
    r.panel.meta, r.panel.devices = meta, regs
    return meta


@contextmanager
def players_rig(tmp_path, monkeypatch):
    """The panel on the PLAYERS section over the real meta controller: `r.meta`, and `r.d`, a
    Driver recording every control."""
    with build_rig(tmp_path) as r:
        r.panel.desk = False
        imgui.get_io().display_size = imgui.ImVec2(*WIDE)
        r.meta = with_meta(r, tmp_path, monkeypatch)
        d = Driver(step=lambda: frame(r.panel))
        d.record(monkeypatch.setattr)
        d.run(d.wait(2))
        r.panel.go_page(PAGE_KEYS.index("players"))
        d.run(d.wait(3))
        r.d = d
        yield r


def corner(d, key):
    """A point on the lane its tokens leave free: its heading."""
    x0, y0, x1, _y1 = d.rect(key)
    return (x0 + x1) / 2, y0 + 4


def head(d, key):
    """A token's own head, its number: its controllers are their own controls."""
    x0, y0, _x1, _y1 = d.rect(key)
    return x0 + 8, y0 + 8


def said(r):
    return ui_players._state(r.panel)["said"]


def real_stack(r, monkeypatch):
    """The board's moves on a real meta stack: the fixture's decks stand in, so the stack is over
    nothing else. `r.tick` is its frames, and the meta controller's."""
    meta = r.meta
    stack = undo.Undo(Registry(), deck_mod.MetaRows(SimpleNamespace(rows=[])),
                      moves=deck_mod.MetaPlayers(meta), called="on the meta controller")
    meta.undo = stack
    meta.presence = r.panel.devices.presence
    deck = undo.Undo(Registry(), deck_mod.MetaRows(SimpleNamespace(rows=[])), called="on deck 1")
    monkeypatch.setattr(undo, "_meta", stack)
    monkeypatch.setattr(undo, "_installed", deck)
    monkeypatch.setattr(undo, "_focused", deck)
    monkeypatch.setattr(undo, "_where", r.panel.in_meta_section)
    clock = [0.0]

    def tick(n=30):
        for _ in range(n):
            clock[0] += 1 / 60
            stack.tick(clock[0])
            deck.tick(clock[0])
            meta.tick(clock[0], 1 / 60)
        r.d.run(r.d.wait(2))
    r.tick = tick
    return stack


def over(d, key="players.lane.on_air"):
    d.run(d.move(corner(d, key)), d.wait(2))


def drop(d, grip, to):
    """Press on `grip` and drop on the point `to()` gives, the mouse left where it dropped."""
    d.run(d.move(grip), d.wait(1), d.press(True), d.wait(1))
    d.run(d.move(to(), frames=6), d.wait(1), d.press(False), d.wait(1))


# ---- a panel with the clock ----


@contextmanager
def lfo_rig(tmp_path):
    """A panel with the tempo clock and the LFO bank, no envelopes or sequencer."""
    ictx = imgui.create_context()
    pctx = implot.create_context()
    io = imgui.get_io()
    io.display_size = imgui.ImVec2(*CONTROL_SIZE)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
    apply_style()
    load_fonts()
    audio, _ = engine()
    control = Control(audio)
    view = ViewState()
    lib = Library(tmp_path, period=0.0)
    reg = build_registry(view, control, audio, lib.meta_state)
    clock = tempo.Clock(now=lambda: 0.0)
    lfos = lfo.LFOs(seed=2)
    tempo.register(reg, clock)
    lfo.register(reg, lfos, clock)
    lib.attach(reg)
    panel = Panel(control, audio, bank=lib.meta_state, registry=reg, library=lib)
    local_client(panel)
    panel.clock, panel.view = clock, view
    panel.router = Router(reg, Bindings())          # the bank the LFO read finds the voices in
    panel.router.use_lfos(lfos, clock)
    try:
        yield SimpleNamespace(panel=panel, reg=reg, clock=clock, lfos=lfos)
    finally:
        implot.destroy_context(pctx)
        imgui.destroy_context(ictx)


def lfo_frame(panel):
    panel.go_page(PAGE_KEYS.index("graph"))
    imgui.new_frame()
    panel.draw(1 / 60, 60.0)
    imgui.end_frame()


def bank(lfos, ids):
    """The LFO bank holding exactly `ids`."""
    for n in list(lfos.ids()):
        if n not in ids:
            lfos.remove(n)
    for n in ids:
        if n not in lfos:
            lfos.add(n)
    assert lfos.ids() == sorted(ids)


def record_ids(monkeypatch, *fns):
    """The resolved ids and labels of every call to the imgui widgets `fns`, in order."""
    seen: list[tuple[int, str]] = []
    for fn in fns:
        real = getattr(imgui, fn)

        def rec(label, *a, _real=real, **k):
            seen.append((imgui.get_id(label), label))
            return _real(label, *a, **k)
        monkeypatch.setattr(imgui, fn, rec)
    return seen


def no_repeats(seen: list[tuple[int, str]]) -> None:
    """Fail naming the labels of any id that `seen` holds twice."""
    got = [i for i, _ in seen]
    dup = {lb for i, lb in seen if got.count(i) > 1}
    assert not dup, f"conflicting ids {sorted(dup)}"

