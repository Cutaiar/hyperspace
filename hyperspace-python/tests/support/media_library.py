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


def entry(sid, status="ready", kind="still"):
    return Entry(sid, None, kind, 1, 1.0, "", status)


def attach(rig, folder=None, feeds=None, monkeypatch=None):
    """The library's inputs as app.py gives them: the folder and the channels (`panel.media`),
    and (`feeds`, through `monkeypatch`) the live feeds the devices found; the patch holding
    channels a–h."""
    state = rig.reg.media
    have_channels(rig, EIGHT)
    rig.panel.media = NS(folder=folder, state=state)
    if feeds is not None:
        monkeypatch.setattr(ui_media, "_feeds", lambda panel: dict(feeds))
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
