"""The media library's doubles and the road to it: a channel node selected
on GRAPH, its side pane drawn, one empty cell's source picker open."""

from __future__ import annotations

from types import SimpleNamespace as NS

from imgui_bundle import imgui

from hyperspace import ui_graph, ui_media
from hyperspace.media.folder import Entry
from support.loadable import have_channels
from support.media_channels import EIGHT
from support.ui_shell import _click, frame


class FakeFolder:
    """The media folder's face the library reads: the last scan's entries, a thumbnail path
    (None: not made yet), Add file and Copy to shared."""

    def __init__(self, entries=(), shared=True):
        self.entries = tuple(entries)
        self.changed = 1
        self.shared = "/shared" if shared else None
        self.added: list[str] = []
        self.copied: list[str] = []
        self.thumbs_asked: list[str] = []

    def thumb(self, sid):
        self.thumbs_asked.append(sid)

    def entry(self, sid):
        return next((e for e in self.entries if e.sid == sid), None)

    def add_file(self, path):
        sid = f"file:{path}"
        self.added.append(sid)
        return sid

    def copy_to_shared(self, sid):
        from concurrent.futures import Future
        if self.shared is None:
            raise ValueError("no shared folder: set [library] path")
        self.copied.append(sid)
        f = Future()
        f.set_result("shared:copy.png")
        return f


class FakeStore:
    """The shared device list's face NDI's Find reads and writes: its entries, who is on
    here, adopt."""

    def __init__(self, raw=()):
        self.raw, self.here = list(raw), {}

    def adopt(self, entry):
        self.raw.append(entry)
        return entry["role"]

    def is_on(self, role):
        return self.here.get(role, True)

    def set_here(self, role, on):
        self.here[role] = on


class FakeDevices:
    """The device list's face the library reads: the live feeds it found, its shared list
    (`store`) and its relist; no devices of its own."""

    def __init__(self, feeds=None, store=None):
        self.feeds, self.store = dict(feeds or {}), store
        self.relisted: list[int] = []

    def __iter__(self):
        return iter(())

    def midi_roles(self):
        return []

    def primaries(self):
        return {}

    def media_feeds(self):
        return dict(self.feeds)

    def relist(self):
        self.relisted.append(1)


def entry(sid, status="ready", kind="still"):
    return Entry(sid, None, kind, 1, 1.0, "", status)


def attach(rig, folder=None, feeds=None, store=None):
    """The library's inputs as app.py gives them: the folder and the channels (`panel.media`),
    and the device list the engine reaches (`Surface.devices`): the live feeds it found
    (`feeds`) and its shared list (`store`); the patch holding channels a–h."""
    state = rig.reg.media
    have_channels(rig, EIGHT)
    rig.panel.media = NS(folder=folder, state=state)
    rig.api.devices = FakeDevices(feeds, store)
    return state


def select_channel(rig, c: str = "a") -> dict:
    """Channel `c` selected on GRAPH and its side pane drawn, in a window tall enough for
    the whole pane; the library's state."""
    imgui.get_io().display_size = imgui.ImVec2(1600, 2400)
    frame(rig.panel, "graph")
    ui_graph.select_node(rig.panel, f"channel.{c}")
    for _ in range(4):
        frame(rig.panel)
    return ui_media._state(rig.panel)


def open_picker(rig, c: str = "a", i: int = 0) -> dict:
    """Channel `c` selected and its empty cell `i`'s source picker open."""
    st = select_channel(rig, c)
    _click(rig.panel, st["rects"][("cell", c, i)])
    frame(rig.panel)
    assert st["target"] == (c, i)
    return st
