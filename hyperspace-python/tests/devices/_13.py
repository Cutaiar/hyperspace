"""Helpers the display-hotplug tests of this part share: a stand-in monitor list and window
system, a launch as `app.main` makes one with a `Hotplug` over it, and its rows; and the
device list of a meta controller holding a kit of analyzers."""

from __future__ import annotations

from dataclasses import dataclass
from types import SimpleNamespace

import pytest

from hyperspace import app, config, detected, groupmeta, placement
from hyperspace.displays import CONTROL, DisplayList, Running, row, wanted
from hyperspace.hotplug import Hotplug
from hyperspace.outputs import Root
from hyperspace.overlay import GlfwBackend, Output
from hyperspace.pacing import Pacer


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
        r = Rig(monkeypatch, tmp_path, mons if mons is not None else [_laptop(), _tv(), _projector()],
                rows if rows is not None else ROWS, **kw)
        made.append(r)
        return r
    yield make


def _pair(rig):
    rows = {"Built-in": row(CONTROL), "TV": row("output.1", fullscreen=True, flip_x=True),
            "Projector": row("output.1", flip_y=True)}
    return rig(mons=[_laptop(), _tv(), _projector()], rows=rows)


# ---------------------------------------------------------------- the shared device list

class Clock:
    t = 100.0

    def __call__(self):
        return self.t


def homes(tmp_path):
    """The library, and two homes."""
    root, one, two = tmp_path / "Drive", tmp_path / "one", tmp_path / "two"
    for d in (root, one, two):
        d.mkdir()
    return root, one, two


@pytest.fixture()
def macs(tmp_path):
    return homes(tmp_path)


def analyzer_set(home, kit) -> detected.DeviceSet:
    """The device list a launch on `home` watches, its meta controller holding `kit`'s
    analyzers (an interface is listed by the analyzers that tap it)."""
    held = {str(e["role"]): groupmeta.definition(e) for e in kit if e.get("kind") == "analyzer"}
    store = detected.DeviceSet(detected.Detector(home, scans={}), analyzers=lambda: held)
    store.checked()
    return store
