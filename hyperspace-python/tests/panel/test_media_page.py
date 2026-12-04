"""MEDIA: the bins, the tabs, the live picture, NDI, the missing-source banner and the library list.
The page reads the channels and the folder and writes params; it never opens a source."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest
from imgui_bundle import imgui
from support.loadable import have_channels
from support.media_channels import EIGHT
from support.ui_shell import _click, _drawn, _mouse, frame, page_frame
from support.ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture
from support.undo import boot, settle

from hyperspace import ui, ui_media
from hyperspace.media import publish
from hyperspace.media.channels import BIN
from hyperspace.media.folder import Entry
from hyperspace.outputs import Slot


@pytest.fixture()
def rig(shell_rig):  # noqa: F811
    return shell_rig


class FakeFolder:
    """The media folder's face the page reads: the last scan's entries, a thumbnail path (None:
    not made yet), Add file and Copy to shared."""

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


def attach(rig, folder=None, feeds=None):
    """The page's inputs as app.py gives them: the folder and the channels (`panel.media`), the
    device registry's live feeds."""
    state = rig.reg.media
    have_channels(rig, EIGHT)
    rig.panel.media = NS(folder=folder, state=state)
    if feeds is not None:
        rig.panel.devices = NS(media_feeds=lambda: feeds, devices=[], lines=list)
    return state


def page_state(rig):
    return ui_media._state(rig.panel)


def _pngs(tmp_path, n):
    from PIL import Image
    out = []
    for k in range(n):
        p = tmp_path / f"p{k}.png"
        Image.new("RGB", (4, 4)).save(p)
        out.append(str(p))
    return out


# ---- the bins ----


def test_a_bin_edit_assigns_empties_cues_and_is_one_undo_step(rig, tmp_path):
    sid = "shared:loops/tunnel.mp4"
    state = attach(rig, FakeFolder([entry(sid, kind="video"), entry("shared:b.png")]))
    panel = rig.panel
    page_frame(panel, "media")
    page_frame(panel)
    st = page_state(rig)
    _click(panel, st["rects"][("item", sid)])
    assert st["pick"] == sid
    _click(panel, st["rects"][("cell", "a", 0)])
    assert state.channels["a"].bin[0] == sid
    _click(panel, st["rects"][("cell", "b", 5)])
    assert state.channels["b"].bin[5] == sid           # the pick stays for another cell
    _click(panel, st["rects"][("cell", "b", 5)], button=1)
    assert state.channels["b"].bin[5] is None
    # nothing picked: a click cues the cell
    st["pick"] = None
    _click(panel, st["rects"][("cell", "a", 3)])
    assert rig.reg["media.a.slot"].base == 3
    assert st["sel"] == "a"

    # dropped files fill the selected channel's next empty cells and cue the last
    folder = FakeFolder()
    state = attach(rig, folder)
    page_state(rig)["sel"] = "b"
    state.assign("b", 0, "file:/old.png")
    (tmp_path / "notes.txt").write_text("x")
    ui_media.DROPPED[:] = [*_pngs(tmp_path, 2), str(tmp_path / "notes.txt")]
    ui_media.poll_intake(panel)
    assert [s for s in state.channels["b"].bin[:3]] == [
        "file:/old.png", folder.added[0], folder.added[1]]
    assert len(folder.added) == 2                    # the text file was left out
    assert rig.reg["media.b.slot"].base == 2.0 or state.channels["b"].slot == 2.0
    assert ui_media.DROPPED == []

    # a full channel overflows into the next
    folder = FakeFolder()
    state = attach(rig, folder)
    for c in state.channels:
        for i in range(BIN):
            state.assign(c, i, None)
    for i in range(BIN):
        state.assign("a", i, f"file:/x{i}.png")
    ui_media._state(panel)["sel"] = "a"              # the full channel is the selected one
    ui_media.intake(panel, _pngs(tmp_path, 1))
    assert state.channels["b"].bin[0] == folder.added[0]
    assert ui_media._state(panel)["sel"] == "b"

    # each edit is one named undo step; undoing it puts the bin back
    r = boot(tmp_path / "home")
    settle(r)
    r.undo.clear()
    panel = NS(reg=r.reg, media=None)
    ui_media.assign(panel, "a", 2, "shared:loops/tunnel.mp4")
    settle(r)
    ui_media.assign(panel, "a", 2, None)
    settle(r)
    assert [s.label for s in r.undo.stack] == ["loops/tunnel.mp4 → A 3", "A 3 emptied"]
    assert r.undo.undo() and r.reg.media.channels["a"].bin[2] == "shared:loops/tunnel.mp4"
    settle(r)
    assert r.undo.undo() and r.reg.media.channels["a"].bin[2] is None


def test_the_tabs_list_their_own_sources(rig):
    folder = FakeFolder([entry("shared:a.png"), entry("local:b.png"),
                         entry("file:/Users/x/c.mov", kind="video")])
    attach(rig, folder, feeds={"ndi:Resolume": NS(status="connected"),
                               "camera:FaceTime HD Camera": NS(status="ready")})
    st = page_state(rig)
    assert [i.sid for i in ui_media.items(rig.panel, 0)] == ["shared:a.png"]
    assert [i.sid for i in ui_media.items(rig.panel, 1)] == ["local:b.png",
                                                            "file:/Users/x/c.mov"]
    assert [i.sid for i in ui_media.items(rig.panel, 2)] == ["ndi:Resolume",
                                                            "camera:FaceTime HD Camera"]
    st["search"] = "face"
    assert [i.sid for i in ui_media.items(rig.panel, 2)] == ["camera:FaceTime HD Camera"]


def test_the_page_never_opens_a_source_and_shows_the_renderers_picture(rig, monkeypatch):
    """An opener that raises, a feed whose every call raises and a `frame` that raises never fire,
    however the page is drawn and clicked; the column's live picture is what the renderer read
    this frame."""
    calls: list = []

    def opener(*a, **k):
        calls.append(a)
        raise AssertionError("the page opened a source")

    class Feed:
        status = "connected"

        def __getattr__(self, k):
            calls.append(k)
            raise AssertionError(f"the page read the feed's {k}")

    sid = "shared:loops/tunnel.mp4"
    devices = rig.panel.devices
    state = attach(rig, FakeFolder([entry(sid, kind="video")]), feeds={"ndi:X": Feed()})
    state.opener = opener
    monkeypatch.setattr(state, "frame", lambda c: (calls.append(("frame", c)), 1 / 0))
    monkeypatch.setattr(state, "poll", lambda *a: (calls.append("poll"), 1 / 0))
    for c in state.channels:
        state.assign(c, 0, sid)
    panel = rig.panel
    page_frame(panel, "media")
    page_frame(panel)
    st = page_state(rig)
    _click(panel, st["rects"][("item", sid)])
    _click(panel, st["rects"][("cell", "c", 2)])
    for tab in range(3):
        st["tab"] = tab
        page_frame(panel)
    _mouse(panel, 0, 0)
    assert calls == []
    assert all(ch.source is None for ch in state.channels.values())

    # the live picture is the renderer's, never the page's
    panel.devices = devices
    attach(rig, FakeFolder())
    seen: list[str] = []
    panel.renderer = NS(media_watch=set(),
                        media_shown=lambda c: seen.append(c) or None,
                        ui_texture=lambda key: None, ui_upload=lambda *a: None)
    frame(panel, "media")
    assert set(seen) == set(EIGHT)
    assert set(panel.renderer.media_watch) == set(EIGHT)


# ---- NDI ----


class FakeStore:
    def __init__(self, raw=()):
        self.raw, self.here = list(raw), {}

    def adopt(self, entry):
        self.raw.append(entry)
        return entry["role"]

    def is_on(self, role):
        return self.here.get(role, True)

    def set_here(self, role, on):
        self.here[role] = on


def _panel(store):
    relisted = []
    regs = NS(store=store, relist=lambda: relisted.append(1))
    return NS(devices=regs), relisted


def test_find_ndi_and_send_ask_only_when_clicked(rig, monkeypatch):
    # drawing the Live tab asks for nothing
    attach(rig, FakeFolder())
    rig.panel.devices = NS(media_feeds=dict, store=NS(raw=[], is_on=lambda role: True))
    rig.panel.outputs = [Slot(1), Slot(2, window=False, ndi="td")]
    page_state(rig)["tab"] = 2
    page_frame(rig.panel, "media")
    page_frame(rig.panel, "media")
    assert all(sl.ndi_asked is None for sl in rig.panel.outputs)
    assert not ui_media.ndi_listening(rig.panel)
    # a Send chip sets that output's ask alone
    real = ui.lit_chip
    monkeypatch.setattr(ui, "lit_chip", lambda label, on, *a, **k: (
        label.startswith("Send output 1##") or real(label, on, *a, **k)))
    page_frame(rig.panel)
    monkeypatch.setattr(ui, "lit_chip", real)
    assert rig.panel.outputs[0].ndi_asked == publish.default_ndi_name(1)
    assert rig.panel.outputs[1].ndi_asked is None
    assert not ui_media.ndi_listening(rig.panel)

    # Find NDI adds the entry once and turns it on here
    store = FakeStore()
    panel, relisted = _panel(store)
    assert not ui_media.ndi_listening(panel)
    ui_media.listen_ndi(panel, True)
    assert store.raw == [ui_media.NDI_ENTRY] and ui_media.ndi_listening(panel) and relisted
    ui_media.listen_ndi(panel, False)
    assert not ui_media.ndi_listening(panel) and len(store.raw) == 1
    ui_media.listen_ndi(panel, True)
    assert len(store.raw) == 1 and ui_media.ndi_listening(panel)

    # an entry already listed under another role is the one used
    store = FakeStore([{"role": "net-video", "kind": "ndi"}])
    store.here["net-video"] = False
    panel, _ = _panel(store)
    ui_media.listen_ndi(panel, True)
    assert len(store.raw) == 1 and store.here["net-video"] is True


# ---- the banner and the library ----


def test_the_banner_lists_each_missing_source_once_capped(rig, monkeypatch):
    state = attach(rig, FakeFolder())
    drawn = _drawn(monkeypatch)
    frame(rig.panel, "media")
    banner = lambda: [s for s in drawn if s.endswith(" — shows black")]
    assert not banner()
    state.assign("a", 0, "local:gone.mp4")
    state.assign("c", 3, "camera:FaceTime HD Camera")
    state.assign("d", 1, "local:gone.mp4")              # once each
    drawn.clear()
    frame(rig.panel, "media")
    assert banner() == ["local:gone.mp4 — shows black", "camera:FaceTime HD Camera — shows black"]
    # many: the first few, then how many more — the page still fits
    for i in range(BIN):
        state.assign("h", i, f"local:x{i}.png")
    drawn.clear()
    frame(rig.panel, "media")
    assert len(banner()) == ui_media.BANNER_LINES
    assert any(s.startswith("and ") and "more" in s for s in drawn)


def test_the_library_decodes_and_draws_only_rows_in_view(rig, tmp_path, monkeypatch):
    from PIL import Image

    from hyperspace.media_tex import UI_UPLOADS, UiTextures

    # a thumbnail is decoded once per (id, mtime) off the UI thread, then uploaded
    png = tmp_path / "t.png"
    Image.new("RGB", (16, 9), (255, 0, 0)).save(png)
    folder = FakeFolder([entry("shared:a.png")])
    folder.thumb = lambda sid: png
    attach(rig, folder)
    decodes: list = []
    real = ui_media._decode
    monkeypatch.setattr(ui_media, "_decode", lambda p: (decodes.append(p), real(p))[1])
    uploads: dict = {}
    rig.panel.renderer = NS(media_watch=set(), media_shown=lambda c: None,
                            ui_texture=lambda key: uploads.get(key),
                            ui_upload=lambda key, size, data: uploads.setdefault(
                                key, NS(glo=1, size=size)))
    for _ in range(4):
        frame(rig.panel, "media")
        ui_media.wait_thumbs(rig.panel)
    assert len(decodes) == 1
    (key, tex), = uploads.items()
    assert key[0] == "shared:a.png" and tex.size == (16, 9)

    # 2000 items scrolled for 120 frames: only the rows in view draw, ask and decode
    monkeypatch.undo()
    n = 2000
    folder = FakeFolder([entry(f"shared:clip{i:04d}.png") for i in range(n)])
    png = tmp_path / "t2.png"
    png.write_bytes(b"")
    asked: list[str] = []
    folder.thumb = lambda sid: (asked.append(sid), png)[1]
    attach(rig, folder)
    decodes = []
    monkeypatch.setattr(ui_media, "_decode",
                        lambda p: (decodes.append(p), ((4, 4), bytes(64)))[1])
    made: list[int] = []

    class Ctx:
        def texture(self, size, comps, data):
            made[-1] += 1
            return NS(size=size, glo=1, release=lambda: None, repeat_x=0, repeat_y=0)

    ut = UiTextures(Ctx())
    handed: list[int] = []
    rig.panel.renderer = NS(media_watch=set(), media_shown=lambda c: None,
                            ui_texture=ut.get,
                            ui_upload=lambda key, size, data: (handed.__setitem__(
                                -1, handed[-1] + 1), ut.put(key, size, data)))
    rows: list[list[str]] = []
    row = ui_media._row
    monkeypatch.setattr(ui_media, "_row",
                        lambda panel, st, it: (rows[-1].append(it.sid), row(panel, st, it)))

    class NoClear(dict):
        def clear(self):
            raise AssertionError("a thumbnail cache cleared wholesale")

    st = page_state(rig)
    st["thumbs"] = NoClear()
    panel = rig.panel
    rows.append([]), handed.append(0), made.append(0)
    frame(panel, "media")
    listing = st["listing"][1]
    x0, y0, x1, y1 = st["rects"][("item", "shared:clip0000.png")]
    io = imgui.get_io()
    per_frame_asks = []
    for _ in range(120):
        rows.append([]), handed.append(0), made.append(0)
        before = len(asked)
        io.add_mouse_pos_event((x0 + x1) / 2, (y0 + y1) / 2)
        io.add_mouse_wheel_event(0.0, -1.0)
        frame(panel)
        ut.upload()                                  # the renderer's end of frame
        ui_media.wait_thumbs(panel)
        per_frame_asks.append(len(asked) - before)
        assert len(st["decoding"]) <= ui_media.DECODES
        assert len(st["thumbs"]) <= ui_media.THUMBS_KEPT
    visible = ui_media.LIST_ROWS + 2                 # the clipper's partial rows
    assert max(len(d) for d in rows) <= visible
    assert max(per_frame_asks) <= visible
    seen = {sid for d in rows for sid in d}
    first = sorted(seen)
    assert seen and max(int(s[11:15]) for s in first) < 600   # scrolled, nowhere near 2000
    assert int(first[-1][11:15]) > visible                     # …but it did scroll
    assert len(decodes) <= len(seen)                 # one per row that was drawn, once
    assert max(handed) <= ui_media.UPLOADS and max(made) <= UI_UPLOADS
    assert st["listing"][1] is listing               # not rebuilt: the scan stood still
