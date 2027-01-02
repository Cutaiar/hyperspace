"""Helpers the tests of this batch share: a stand-in monitor list and window system, and a launch
as `app.main` makes one with a `Hotplug` over it."""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace

import numpy as np
import pytest
from support import pads_joycon_real as real
from support.analyzer import feed
from support.meta_controller import _pointed
from support.pads_nintendo import joycon_pad
from support.totem import DT, FakePad, ShimRouter
from support.totem import rig as totem_rig
from support.undo import boot

from hyperspace import (
    app,
    config,
    devices,
    gamepad,
    node_desk,
    nodemode,
    padwire,
    placement,
    routing,
    undo,
)
from hyperspace.displays import CONTROL, DisplayList, Running, row, wanted
from hyperspace.hotplug import Hotplug
from hyperspace.outputs import Root
from hyperspace.overlay import GlfwBackend, Output
from hyperspace.pacing import Pacer
from hyperspace.pads import models


@dataclass(eq=False)
class Mon:
    """A display: `uid` is what the Mac calls it this boot."""

    name: str
    rect: tuple[int, int, int, int]
    uid: int


def _laptop():
    return Mon("Built-in", (0, 0, 1728, 1117), 1)


def _tv(x=1728, uid=2, name="TV"):
    return Mon(name, (x, 0, 1920, 1080), uid)


def _projector(x=3648, uid=3):
    return Mon("Projector", (x, 0, 1920, 1080), uid)


class Glfw:
    """The window system, for the rows' sake. Its callback fires inside `poll_events`, and when
    a display goes, its windows move to one still there and stay open, as macOS's did."""

    def __init__(self, mons):
        self.mons = list(mons)
        self.windows: dict = {}
        self.destroyed: list = []
        self.hints: dict = {}
        self.callback = None
        self.queue: list = []
        self.current = None
        self.log: list = []
        self.intervals: dict = {}
        self.in_poll = False
        self.fail_create = False

    def __getattr__(self, name):
        if name.isupper():
            return name
        raise AttributeError(name)

    # ---- monitors
    def get_monitors(self):
        return list(self.mons)

    def get_monitor_workarea(self, m):
        return m.rect

    def get_monitor_pos(self, m):
        return m.rect[:2]

    def get_monitor_name(self, m):
        return m.name.encode()

    def get_cocoa_monitor(self, m):
        return m.uid

    def get_video_mode(self, m):
        return SimpleNamespace(size=SimpleNamespace(width=m.rect[2], height=m.rect[3]))

    def set_monitor_callback(self, fn):
        self.callback = fn

    def unplug(self, *mons):
        for m in mons:
            self.mons.remove(m)
        self.queue.append(())
        left = self.mons[0].rect if self.mons else (0, 0, 0, 0)
        for win in self.windows.values():       # macOS moves them, and they stay open
            if any(self._on(win, m) for m in mons):
                win["pos"] = (left[0] + 40, left[1] + 40)

    def plug(self, *mons):
        self.mons.extend(mons)
        self.queue.append(())

    @staticmethod
    def _on(win, m):
        x, y = win["pos"]
        w, h = win["size"]
        cx, cy = x + w / 2, y + h / 2
        return m.rect[0] <= cx < m.rect[0] + m.rect[2] and m.rect[1] <= cy < m.rect[1] + m.rect[3]

    def poll_events(self):
        self.in_poll = True
        for _ in self.queue:
            if self.callback is not None:
                self.callback(None, 0)
        self.queue = []
        self.in_poll = False

    # ---- windows
    def window_hint(self, k, v):
        self.hints[k] = v

    def create_window(self, w, h, title, mon, share):
        assert not self.in_poll, "never inside the poll"
        if self.fail_create:
            return None
        win = f"win{len(self.windows) + len(self.destroyed) + 1}:{title}"
        self.windows[win] = {"pos": (0, 0), "size": (w, h), "title": title, "shown": True,
                             "hints": dict(self.hints), "attrs": {}}
        self.log.append(("create", win))
        return win

    def _w(self, win):
        assert win in self.windows, f"{win} has been destroyed"
        return self.windows[win]

    def destroy_window(self, win):
        self._w(win)
        del self.windows[win]
        self.destroyed.append(win)
        self.log.append(("destroy", win))

    def hide_window(self, win):
        self._w(win)["shown"] = False
        self.log.append(("hide", win))

    def show_window(self, win):
        self._w(win)["shown"] = True
        self.log.append(("show", win))

    def set_window_pos(self, win, x, y):
        self._w(win)["pos"] = (x, y)

    def get_window_pos(self, win):
        return self._w(win)["pos"]

    def set_window_size(self, win, w, h):
        self._w(win)["size"] = (w, h)

    def get_window_size(self, win):
        return self._w(win)["size"]

    def get_framebuffer_size(self, win):
        return self._w(win)["size"]

    def set_window_attrib(self, win, attr, v):
        self._w(win)["attrs"][attr] = v

    def get_window_attrib(self, win, attr):
        return self._w(win)["attrs"].get(attr, 0)

    def set_window_opacity(self, win, a):
        self._w(win)

    def make_context_current(self, win):
        if win is not None:
            self._w(win)
        self.current = win

    def get_current_context(self):
        return self.current

    def swap_interval(self, n):
        self.intervals[self.current] = n


class Rig:
    """A launch as `app.main` makes one, with a `Hotplug` over it, and a clock."""

    def __init__(self, monkeypatch, tmp_path, mons, rows, **kw):
        self.g = g = Glfw(mons)
        monkeypatch.setattr(app, "glfw", g)
        self.released: list = []
        real = app.Presenter.release

        def release(p):
            self.released.append(g.current)
            g.log.append(("release", g.current))
            real(p)
        monkeypatch.setattr(app.Presenter, "release", release)
        (tmp_path / "Drive").mkdir(exist_ok=True)
        (tmp_path / "home").mkdir(exist_ok=True)
        (tmp_path / "home").mkdir(exist_ok=True)
        self.store = DisplayList(tmp_path / "home", seed=rows)
        self.store.sync()
        scr = placement.screens(g)
        cfg = {"output": dict(config.DEFAULTS["output"])}
        self.root_win = g.create_window(64, 64, "root", None, None)
        self.slots, self.ctrl = app._windows(False, cfg, tmp_path / "home", self.root_win,
                                             wanted(self.store.current, scr))
        self.contexts = []
        app._open_presenters(self.slots, self.root_win, make_context=self._context)
        self.main = Output(self.slots[0].win, GlfwBackend(g), allowed=False)
        self.main.monitor = self.slots[0].monitor
        self.main.fullscreen = self.slots[0].fullscreen
        self.slots[0].output = self.main
        for sl in self.slots[1:]:
            if sl.opened:
                sl.output = app._later_output(sl)
        for sl in self.slots:
            for a in sl.also:
                a.output = app._also_output(a)
        self.root = Root(self.root_win, SimpleNamespace(ctx=None), Pacer(g))
        self.root.pacer.choose(app._slot_windows(self.slots), self.root_win)
        self.run = Running(self.store, lambda: self.plug.screens, self.slots)
        self.t = 100.0
        self.wired = 0
        self.heard = app._slot_windows(self.slots)
        self.strict = True
        self.notes: list = []
        self.said: list = []
        self.warned: list = []
        self.plug = Hotplug(g, self.run, self.root, self.ctrl, self.main, make_context=self._context,
                            notes=self.notes, say=self.said.append, warn=self.warned.append,
                            wired=self._wired, clock=lambda: self.t, **kw)
        self.plug.start()
        g.make_context_current(self.ctrl)

    def _context(self):
        ctx = SimpleNamespace(release=lambda: None)
        self.contexts.append(ctx)
        return ctx

    def _wired(self):
        self.wired += 1
        self.heard = app._slot_windows(self.slots)

    def tick(self, dt=0.016):
        """A frame's start, and what the frame would touch: every window it holds must be alive."""
        self.t += dt
        self.g.poll_events()
        self.plug.between_frames()
        for w in app._slot_windows(self.slots):
            self.g._w(w)
        if self.strict:
            for w in self.heard:
                self.g._w(w)        # (`Keys.more`, `Mouse.win`: `glfw.get_key` on a dead window ends a show)
            assert self.g.current == self.ctrl, "what the loop has current here"
        for o in app._outputs_now(self.slots):
            o.apply()

    def run_for(self, secs):
        for _ in range(int(secs / 0.05) + 2):
            self.tick(0.05)

    def shown(self):
        """{display: output n} of what's open, by label."""
        return {(a.display if a else sl.display): sl.n
                for sl in self.slots if sl.opened for a in (None, *sl.also)}

    def live_window(self, display):
        return next((a or sl).win for sl in self.slots if sl.opened for a in (None, *sl.also)
                    if (a or sl).display == display)

    def on(self, win, m):
        return self.g._on(self.g._w(win), m)


ROWS = {"Built-in": row(CONTROL), "TV": row("output.1"), "Projector": row("output.2")}


@pytest.fixture
def rig(monkeypatch, tmp_path):
    made = []

    def make(mons=None, rows=None, **kw):
        home = tmp_path / f"launch{len(made)}"
        home.mkdir()
        r = Rig(monkeypatch, home, mons if mons is not None else [_laptop(), _tv(), _projector()],
                rows if rows is not None else ROWS, **kw)
        made.append(r)
        return r
    yield make



# ---------------------------------------------------------------- a Joy-Con's rows under the totem

JOYCON = models.MODELS["joycon-l"]
AT_REST = (0.0, 0.0, 0.0, 0.0, -1.0, -1.0)
ROLE = "pad"


def layout_rig(model=JOYCON, table_rows=()):
    """A real router and table over the factory's pad rows, and a pad of `model`."""
    reg, state, _ = totem_rig()
    table = routing.Bindings([
        routing.Binding("pad:S", "shape.1.faces", "toggle"),
        routing.Binding("pad:LB", "shape.1.form", "step", -1.0),
        routing.Binding("pad:RB", "shape.1.form", "step", 1.0),
        routing.Binding("pad:VIEW", "tempo.tap", "fire"),
        routing.Binding("pad:LSTICK", "shape.1.points", "toggle"),     # an old row: not heard
        routing.Binding("pad:LP", "shape.1.lines", "toggle"),          # the ridiculous one
        routing.Binding("pad:MENU", "shape.1.lines", "toggle"),
        *table_rows,
    ])
    router = routing.Router(reg, table)
    pad = FakePad()
    pad.model = model
    pad.buttons_named = {**gamepad.BUTTONS, "LP": models.LP, "RP": models.RP}
    return reg, state, router, pad


def stick_rig(model=JOYCON):
    """A route on the stick, a stick pushed right, the real router and device."""
    reg, _, router, pad = layout_rig(model, [routing.Binding("axis:0", "shape.1.position.x", "push")])
    pad.axis = lambda i: 1.0 if i == gamepad.AX_LX else 0.0
    pad.lanes = lambda: [1.0, 0.5, 0.5, 0.5, 0.0, 0.0]
    dev = devices.PadDevice("joy", {}, devices.Context(reg=reg), io=pad)
    dev._dt = DT
    return reg, router, pad, dev


def lane(router):
    return float(router.sources.feeds["axis"][gamepad.AX_LX])


def driven(name, totem_on=False):
    """One of the owner's button and stick recordings through the real pad and the pad device,
    as a frame runs them: the registry, the buttons seen down, the rows' last keywords."""
    reg, _, _ = totem_rig()
    pad, reader = joycon_pad()
    reader.calibration = real.calibration()
    dev = devices.PadDevice("joy", {}, devices.Context(reg=reg), io=pad)
    dev._dt = DT
    router = ShimRouter(reg)
    reg["totem.on"].set(totem_on)
    down: set[str] = set()
    tape = {"S": "A", "N": "Y", "E": "B", "W": "X"}.get(name, name)   # (the tape's own words)
    for _t, r in real.windows()[tape]:
        reader._take(r)
        pad.poll(dt=DT)
        down |= {n for n, code in pad.buttons_named.items() if pad.down(code)}
        dev.act(router)
    return reg, down, router.calls[-1]


# ---------------------------------------------------------------- a node-mode rig over two decks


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


def push(**axes):
    """A frame's raw axes: `lx=1.0` a stick all the way, `rt=1.0` a trigger right down."""
    out = list(AT_REST)
    for name, v in axes.items():
        i = gamepad.AXES.index(name.upper())
        out[i] = 2 * v - 1 if name in ("lt", "rt") else v
    return out


def node_rig(tmp_path, model=None):
    p = _pointed(boot(tmp_path / "home"))
    ctx = devices.Context(reg=p.one.reg, table=p.one.table)
    p.io = StandIn(model)
    p.pad = devices.PadDevice(ROLE, {}, ctx, io=p.io)
    p.pad._dt = DT
    p.devs = devices.DeviceRegistry(devices=[p.pad], ctx=ctx)
    ctx.devices = p.devs
    p.devs.point(p.meta.pointer, p.meta.panel_pointer)
    node_desk.install(p.meta, p.devs)
    p.nd1, p.nd2 = p.one.table.node_desk, p.two.table.node_desk
    p.patch = p.one.loaded_patch
    return p


def params_for(deck, n=30, skip=()) -> list[str]:
    """Modulatable params no row of `deck` touches, on no steering job, for a node to hold."""
    used = {b.target for b in deck.table.bindings}
    jobs = ("camera.", "rot.", "ui.", "totem.", "poi.", "output.", "tempo.", "desk.", "edit.")
    out = [p.id for p in deck.reg if p.modulatable and not p.alias and p.id not in used
           and p.id not in skip and not p.id.startswith(jobs)]
    out = nodemode.fillable(deck.reg, out, routed=True)
    assert len(out) >= n
    return out[:n]


def point(p, *pids, deck=None, player=1, node=None):
    """Player `player`'s pad on a node holding `pids` (default: plenty) of `deck`."""
    deck = deck or p.one
    pids = list(pids) or params_for(deck)
    deck.loaded_patch.node_params = lambda _n: pids
    assert deck.loaded_patch.point_node_mode(player, "gamepad", node or min(deck.loaded_patch._pointable())) is None
    return pids


def step(p, axes=AT_REST, deck=None, *, held=(), hat=0, pad=None):
    """One frame: the pad's rows and steering job, then the pass, then the land."""
    deck = deck or p.one
    pad = pad or p.pad
    pad.io.frame(axes, held, hat)
    pad.act(deck.router)
    feed(deck.router, np.zeros(32))
    deck.router.modulate(DT, 100.0)
    deck.reg.apply()


@pytest.fixture
def node_pad(tmp_path):
    yield lambda model=None: node_rig(tmp_path, model)
    undo.install(None)
