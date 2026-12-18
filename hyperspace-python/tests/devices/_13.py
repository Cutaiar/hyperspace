"""Helpers the display-hotplug tests of this part share: a stand-in monitor list and window
system, a launch as `app.main` makes one with a `Hotplug` over it, and its rows."""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import pytest
from support.devicelist import XBOX, toml

from hyperspace import app, config, devicelist, placement
from hyperspace.devicelist import FILE, SCHEMA, DeviceList, midi_entry, pad_entry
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

LIST = [{"role": "pad", "kind": "gamepad", "controller": "any"},
        {"role": "apc40", "kind": "midi", "port": "APC40"},
        {"role": "p2", "kind": "gamepad", "controller": "edge", "light": "#ff0000"}]
EDGE = pad_entry(models.MODELS["edge"])
LAUNCH = midi_entry("Launch Control XL")
WAIT_S = devicelist.SYNC_S       # how long a test waits on a worker's own signal: a ceiling, never a pace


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


def looked(store) -> bool:
    """A whole cycle of the worker, then what the registry's `watch` would ask."""
    store.sync()
    return store.look()


def opened(cfg, home) -> DeviceList:
    """A launch, and its own files written, as they are long before the next one."""
    store = DeviceList.open(cfg, home)
    store.sync()
    return store


def lands(root, raw) -> None:
    """Drive puts a list in the folder, from the other Mac."""
    (root / FILE).write_text(json.dumps({"schema": SCHEMA, "devices": raw}))


def broken(root, home):
    """A launch whose config.toml didn't read, though the library's path is known."""
    cfg = toml(home, "[library")
    cfg["library"]["path"] = str(root)
    return opened(cfg, home)


class Stalled:
    """The shared folder as a File Provider having a bad day: every touch of it blocks its
    worker until `free` is set. This Mac's own folder answers at once. **The frame's thread
    doesn't block here, it fails by name:** a touch of the disk, a wait on a worker or a
    `_put`, from the thread that built this while `watching`. A stopwatch would only say how
    busy the machine was."""

    PATH_CALLS = ("stat", "read_bytes", "read_text", "write_text", "write_bytes", "replace",
                  "unlink", "is_dir", "exists", "open")

    def __init__(self, monkeypatch, *folders):
        self.free = threading.Event()
        self.touched = threading.Event()
        self.touches = 0
        self.frame = threading.current_thread()
        self.watching = False
        self.on_frame: list[str] = []
        self.folders = tuple(str(f) for f in folders)
        real_stat, real_read, real_put, real_wait = (devicelist._stat, devicelist._read, devicelist._put,
                                                     devicelist._Worker.wait)

        def stalled(what):
            self.frame_may_not(what)
            self.touches += 1
            self.touched.set()
            self.free.wait(WAIT_S)

        def stat(path, r):
            stalled("_stat")
            return real_stat(path, r)

        def read(path, r):
            stalled("_read")
            return real_read(path, r)

        def put(path, *a, **k):
            self.frame_may_not("_put")
            return real_put(path, *a, **k)

        def wait(worker, timeout):
            self.frame_may_not("_Worker.wait")
            return real_wait(worker, timeout)
        monkeypatch.setattr(devicelist, "_stat", stat)
        monkeypatch.setattr(devicelist, "_read", read)
        monkeypatch.setattr(devicelist, "_put", put)
        monkeypatch.setattr(devicelist._Worker, "wait", wait)
        for name in self.PATH_CALLS:
            monkeypatch.setattr(Path, name, self._watched(getattr(Path, name), name))

    def _watched(self, real, name):
        def call(path, *a, **k):
            if str(path).startswith(self.folders):
                self.frame_may_not(f"Path.{name}")
            return real(path, *a, **k)
        return call

    def frame_may_not(self, what: str) -> None:
        if self.watching and threading.current_thread() is self.frame:
            self.on_frame.append(what)
            raise AssertionError(f"{what} on the frame's thread")


def frames(store, clock, disk) -> None:
    """All a frame or the panel asks of the list, with the library stalled."""
    disk.watching = True
    try:
        for _ in range(200):
            clock.t += 0.5
            store.look()
            store.role_for(XBOX)
        assert store.adopt(XBOX) == "xbox"
        store.set_here("xbox", True)
        store.look()
        assert store.checked()[0][-1]["role"] != ""
    finally:
        disk.watching = False



class BusyHome:
    """This Mac's folder too busy for the worker: its writes wait at `gate`. The quit's own
    doesn't, as it's on the thread that built this."""

    def __init__(self, monkeypatch):
        self.gate = threading.Event()
        self.reached = threading.Event()
        frame, real = threading.current_thread(), devicelist._put

        def put(path, *a, **k):
            if threading.current_thread() is not frame:
                self.reached.set()
                self.gate.wait(WAIT_S)
            return real(path, *a, **k)
        monkeypatch.setattr(devicelist, "_put", put)

