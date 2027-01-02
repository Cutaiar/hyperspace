"""The media library — the source picker a channel's empty cell opens on
GRAPH — its tabs, the live picture, NDI both ways, the channels missing
media, and the list. It reads the channels and the folder and writes params
and bins; it never opens a source."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest
from imgui_bundle import imgui
from support.graph_edit import panel_edit
from support.loadable import have_channels
from support.local_client import with_client
from support.media_library import FakeFolder, attach, entry, open_picker, select_channel
from support.ui_shell import _click, _mouse, deck_of, frame
from support.ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture
from support.undo import boot, settle
from support.wire import heard, inner
from ui_driver import Driver

from hyperspace import devicesettings, ui, ui_client, ui_graph, ui_media
from hyperspace.media import publish
from hyperspace.media import shared as shared_pictures
from hyperspace.media.channels import BIN
from hyperspace.outputs import Slot
from hyperspace.surface import media as surface_media


@pytest.fixture()
def rig(shell_rig):  # noqa: F811
    return shell_rig


def _pngs(tmp_path, n):
    from PIL import Image
    out = []
    for k in range(n):
        p = tmp_path / f"p{k}.png"
        Image.new("RGB", (4, 4)).save(p)
        out.append(str(p))
    return out


# ---- the bins ----

def _scanned(panel) -> None:
    """The media folder read until the panel holds its last scan: each answer
    may name a newer scan, asked again in turn."""
    client = ui_client.of(panel)
    key = object()
    for _ in range(4):
        got = heard(client, lambda: ui_media.folder(panel))
        if got["key"] == key:
            return
        key = got["key"]

def _seen(panel) -> None:
    """Two panel frames: a change made to the engine directly is read by a panel
    process in the frame after one that asked for it."""
    frame(panel)
    frame(panel)


def test_a_pick_lands_in_the_cell_the_picker_is_for_and_each_edit_is_one_undo_step(rig, tmp_path):
    sid = "shared:loops/tunnel.mp4"
    state = attach(rig, FakeFolder([entry(sid, kind="video"), entry("shared:b.png")]))
    panel = rig.panel
    st = open_picker(rig, "b", 5)
    _click(panel, st["rects"][("item", sid)])
    ui_client.frame(panel)                           # the pick lands in the next slot
    assert state.channels["b"].bin[5] == sid and st["pick"] is None
    assert rig.reg["channel.b.slot"].base == 5
    assert all(c == "b" or ch.bin == [None] * BIN for c, ch in state.channels.items())

    # dropped files fill the selected channel's next empty cells and cue the last
    folder = FakeFolder()
    state = attach(rig, folder)
    ui_media._state(panel)["sel"] = "b"
    state.assign("b", 0, "file:/old.png")
    _seen(panel)
    (tmp_path / "notes.txt").write_text("x")
    ui_media.DROPPED[:] = [*_pngs(tmp_path, 2), str(tmp_path / "notes.txt")]
    ui_media.poll_intake(panel)
    ui_client.frame(panel)
    assert [s for s in state.channels["b"].bin[:3]] == [
        "file:/old.png", folder.added[0], folder.added[1]]
    assert len(folder.added) == 2                    # the text file was left out
    assert rig.reg["channel.b.slot"].base == 2.0 or state.channels["b"].slot == 2.0
    assert ui_media.DROPPED == []

    # a full channel overflows into the next
    folder = FakeFolder()
    state = attach(rig, folder)
    for c in state.channels:
        for i in range(BIN):
            state.assign(c, i, None)
    for i in range(BIN):
        state.assign("a", i, f"file:/x{i}.png")
    _seen(panel)
    ui_media._state(panel)["sel"] = "a"              # the full channel is the selected one
    ui_media.intake(panel, _pngs(tmp_path, 1))
    ui_client.frame(panel)
    assert state.channels["b"].bin[0] == folder.added[0]
    assert ui_media._state(panel)["sel"] == "b"

    # two intakes before either lands take different cells
    first, second = _pngs(tmp_path, 2)
    _scanned(panel)
    ui_media.intake(panel, [first])
    ui_media.intake(panel, [second])
    ui_client.frame(panel)
    assert state.channels["b"].bin[1:3] == [f"file:{first}", f"file:{second}"]
    assert ui_media._state(panel)["pending"] == set()

    # each edit is one named undo step; undoing it puts the bin back
    r = boot(tmp_path / "home")
    have_channels(r, "a")
    settle(r)
    r.undo.clear()
    stand_in = with_client(NS(reg=r.reg, media=None))
    heard(ui_client.of(stand_in), lambda: ui_media.channels(stand_in))   # the channels a pick is made on
    ui_media.assign(stand_in, "a", 2, "shared:loops/tunnel.mp4")
    ui_client.frame(stand_in)
    settle(r)
    ui_media.assign(stand_in, "a", 2, None)
    ui_client.frame(stand_in)
    settle(r)
    assert [s.label for s in r.undo.stack] == ["panel: loops/tunnel.mp4 → A 3",
                                               "panel: A 3 emptied"]
    assert r.undo.undo() and r.reg.media.channels["a"].bin[2] == "shared:loops/tunnel.mp4"
    settle(r)
    assert r.undo.undo() and r.reg.media.channels["a"].bin[2] is None


def test_the_tabs_list_their_own_sources(rig):
    folder = FakeFolder([entry("shared:a.png"), entry("local:b.png"),
                         entry("file:/Users/x/c.mov", kind="video")])
    attach(rig, folder, feeds={"ndi:Resolume": NS(status="connected"),
                               "camera:FaceTime HD Camera": NS(status="ready")})
    st = ui_media._state(rig.panel)
    _scanned(rig.panel)
    heard(ui_client.of(rig.panel), lambda: ui_media.items(rig.panel, 2))
    assert [i.sid for i in ui_media.items(rig.panel, 0)] == ["shared:a.png"]
    assert [i.sid for i in ui_media.items(rig.panel, 1)] == ["local:b.png",
                                                            "file:/Users/x/c.mov"]
    assert [i.sid for i in ui_media.items(rig.panel, 2)] == ["ndi:Resolume",
                                                            "camera:FaceTime HD Camera"]
    st["search"] = "face"
    assert [i.sid for i in ui_media.items(rig.panel, 2)] == ["camera:FaceTime HD Camera"]


def test_the_pane_never_opens_a_source_and_shows_the_renderers_picture(rig, monkeypatch):
    """An opener that raises, a feed whose every call raises and a `frame` that raises never
    fire, however the pane and its picker are drawn and clicked; the pane's live picture is
    what the renderer read this frame, of the selected channel alone."""
    calls: list = []

    def opener(*a, **k):
        calls.append(a)
        raise AssertionError("the pane opened a source")

    class Feed:
        status = "connected"

        def __getattr__(self, k):
            calls.append(k)
            raise AssertionError(f"the pane read the feed's {k}")

    sid = "shared:loops/tunnel.mp4"
    state = attach(rig, FakeFolder([entry(sid, kind="video")]), feeds={"ndi:X": Feed()})
    state.opener = opener
    monkeypatch.setattr(state, "frame", lambda c: (calls.append(("frame", c)), 1 / 0))
    monkeypatch.setattr(state, "poll", lambda *a: (calls.append("poll"), 1 / 0))
    panel = rig.panel
    st = open_picker(rig, "c", 2)
    for tab in (2, 1, 0):
        st["tab"] = tab
        frame(panel)
    _click(panel, st["rects"][("item", sid)])
    _mouse(panel, 0, 0)
    ui_client.frame(panel)
    assert calls == []
    assert state.channels["c"].bin[2] == sid
    assert all(ch.source is None for ch in state.channels.values())

    # the live picture is the renderer's, never the pane's
    attach(rig, FakeFolder())
    seen: list[str] = []
    deck_of(panel).renderer = NS(media_watch=set(),
                        media_shown=lambda c: seen.append(c) or None,
                        ui_texture=lambda key: None, ui_upload=lambda *a: None)
    select_channel(rig, "e")
    seen.clear()
    deck_of(panel).renderer.media_watch = set()               # the renderer lets it go at its frame's end
    client, asks = ui_client.of(panel), []
    ask = client.ask_pictures
    monkeypatch.setattr(client, "ask_pictures",
                        lambda kind, ids, play=None: (asks.append((kind, list(ids))), ask(kind, ids, play))[1])
    frame(panel)
    assert [ids for kind, ids in asks if kind == "channel"] == [["e"]]     # the pane asks for it alone
    # the channels the engine still publishes for a panel in a process of its own,
    # each for `media.shared.HOLD_S` after its last ask; none in the engine's process
    shared = inner(rig.api).shared
    held = {k.rpartition(" ")[2] for k in (shared.asked if shared is not None else ())
            if k.startswith(f"{shared_pictures.CHANNEL} ")}
    assert "e" in seen and set(seen) <= {"e"} | held
    assert {"e"} <= deck_of(panel).renderer.media_watch <= {"e"} | held


# ---- NDI ----


def _listen(panel, on):
    ui_media.listen_ndi(panel, on)
    ui_client.frame(panel)                           # lands in the next slot
    ui_media.ndi_listening(panel)                    # the chip's read, as each frame draws it…
    ui_client.frame(panel)                           # …which a panel process has answered a frame on


def test_find_ndi_and_send_ask_only_when_clicked(rig, monkeypatch):
    # drawing the picker's Live tab and OUTPUT asks for nothing
    home = rig.lib.machine
    attach(rig, FakeFolder(), feeds={}, home=home)
    rig.panel.outputs = [Slot(1), Slot(2, window=False, ndi="td")]
    st = open_picker(rig)
    st["tab"] = 2
    frame(rig.panel)
    frame(rig.panel, "output")
    assert all(sl.ndi_asked is None for sl in rig.panel.outputs)
    assert ui_media.ndi_listening(rig.panel), "the app's own receiver is on"
    # a Send chip on OUTPUT sets that output's ask alone
    real = ui.lit_chip
    monkeypatch.setattr(ui, "lit_chip", lambda label, on, *a, **k: (
        label.startswith("Send output 1##") or real(label, on, *a, **k)))
    imgui.new_frame()                                # one frame: one click
    rig.panel.draw(1 / 60, 60.0)
    imgui.end_frame()
    monkeypatch.setattr(ui, "lit_chip", real)
    ui_client.frame(rig.panel)
    assert rig.panel.outputs[0].ndi_asked == publish.default_ndi_name(1)
    assert rig.panel.outputs[1].ndi_asked is None
    assert ui_media._state(rig.panel)["said"] == (
        f"output 1 sending over NDI as \"{publish.default_ndi_name(1)}\"")

    # Find NDI turns the app's own receiver off and on, on this Mac alone
    panel = rig.panel
    _listen(panel, False)
    assert not ui_media.ndi_listening(panel) and rig.api.devices.relisted
    assert devicesettings.stored(home, "ndi") == {"enabled": False}
    _listen(panel, True)
    assert ui_media.ndi_listening(panel)


# ---- the channels missing media, and the library ----


def test_a_click_on_missing_media_selects_a_folded_channels_group(rig, monkeypatch):
    state = attach(rig, FakeFolder())
    e = panel_edit(rig.panel)
    entry, _ = e.group(["render:channel.c"])
    assert entry is not None
    state.assign("c", 0, "local:gone.mp4")
    d = Driver(step=lambda: frame(rig.panel))
    d.record(monkeypatch.setattr)
    frame(rig.panel, "graph")
    d.run(d.wait(2), d.click("media.missing"), d.wait(3))
    st = ui_graph._state(rig.panel)
    ed = ui_graph.ed
    ed.set_current_editor(st["editor"])
    assert ui_graph.selected_ids(st) == [entry["id"]]


def test_graph_says_the_channels_missing_media_and_a_click_selects_the_first(rig, monkeypatch):
    state = attach(rig, FakeFolder())
    heard(ui_client.of(rig.panel), lambda: ui_client.of(rig.panel).media())   # the channels as they stand
    assert ui_media.missing_now(rig.panel, 10.0) == {}
    state.assign("c", 3, "local:gone.mp4")
    state.assign("c", 4, "local:gone.mp4")              # once each
    state.assign("f", 1, "camera:FaceTime HD Camera")
    ui_client.frame(rig.panel)                          # a panel process sees the change a frame on
    assert ui_media.missing_now(rig.panel, 10.5) == {}  # asked at most once a second
    assert ui_media.missing_now(rig.panel, 11.0) == {
        "c": ["local:gone.mp4"], "f": ["camera:FaceTime HD Camera"]}
    d = Driver(step=lambda: frame(rig.panel))
    d.record(monkeypatch.setattr)
    ui_media._state(rig.panel)["missing"] = (None, {})
    frame(rig.panel, "graph")
    d.run(d.wait(2), d.click("media.missing"), d.wait(2))
    assert ui_graph._state(rig.panel).get("select_node") in (None, "render:channel.c")
    assert rig.panel.graph_selected == "render:channel.c"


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
    real = surface_media.decode
    monkeypatch.setattr(surface_media, "decode", lambda p: (decodes.append(p), real(p))[1])
    uploads: dict = {}
    rig.deck.renderer = NS(media_watch=set(), media_shown=lambda c: None,
                            ui_texture=lambda key: uploads.get(key),
                            ui_upload=lambda key, size, data: uploads.setdefault(
                                key, NS(glo=1, size=size)))
    open_picker(rig)
    for _ in range(4):
        frame(rig.panel)
        surface_media.wait_thumbs(rig.api)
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
    monkeypatch.setattr(surface_media, "decode",
                        lambda p: (decodes.append(p), ((4, 4), bytes(64)))[1])
    made: list[int] = []

    class Ctx:
        def texture(self, size, comps, data):
            made[-1] += 1
            return NS(size=size, glo=1, release=lambda: None, repeat_x=0, repeat_y=0)

    ut = UiTextures(Ctx())
    handed: list[int] = []
    rig.deck.renderer = NS(media_watch=set(), media_shown=lambda c: None,
                            ui_texture=ut.get,
                            ui_upload=lambda key, size, data: (handed.__setitem__(
                                -1, handed[-1] + 1), ut.put(key, size, data)))
    rows: list[list[str]] = []
    row = ui_media._row
    monkeypatch.setattr(ui_media, "_row", lambda panel, st, it, wants: (
        rows[-1].append(it.sid), row(panel, st, it, wants)))

    class NoClear(dict):
        def clear(self):
            raise AssertionError("a thumbnail cache cleared wholesale")

    rows.append([]), handed.append(0), made.append(0)
    st = open_picker(rig, "b")
    panel = rig.panel
    # the opening frame's decodes land before the counts start, and stay cached
    surface_media.wait_thumbs(rig.api)
    kept = surface_media.thumbs(rig.api)
    kept["thumbs"] = NoClear(kept["thumbs"])
    rows.clear(), handed.clear(), made.clear(), decodes.clear()
    rows.append([]), handed.append(0), made.append(0)
    frame(panel)
    listing = st["listing"][1]
    x0, y0, x1, y1 = st["rects"][("item", "shared:clip0000.png")]
    io = imgui.get_io()
    per_frame_asks = []
    for _ in range(120):
        rows.append([]), handed.append(0), made.append(0)
        before = len(asked)
        io.add_mouse_pos_event((x0 + x1) / 2, (y0 + y1) / 2)
        io.add_mouse_wheel_event(0.0, -1.0)
        imgui.new_frame()                            # one frame drawn, counted alone
        panel.draw(1 / 60, 60.0)
        imgui.end_frame()
        ut.upload()                                  # the renderer's end of frame
        surface_media.wait_thumbs(rig.api)
        per_frame_asks.append(len(asked) - before)
        assert len(kept["decoding"]) <= surface_media.DECODES
        assert len(kept["thumbs"]) <= surface_media.THUMBS_KEPT
    visible = ui_media.PICK_ROWS + 2                 # the clipper's partial rows
    assert max(len(d) for d in rows) <= visible
    assert max(per_frame_asks) <= visible
    seen = {sid for d in rows for sid in d}
    first = sorted(seen)
    assert seen and max(int(s[11:15]) for s in first) < 600   # scrolled, nowhere near 2000
    assert int(first[-1][11:15]) > visible                     # …but it did scroll
    assert len(decodes) <= len(seen)                 # one per row that was drawn, once
    assert max(handed) <= surface_media.UPLOADS and max(made) <= UI_UPLOADS
    assert st["listing"][1] is listing               # not rebuilt: the scan stood still


def test_a_row_asks_for_its_thumbnail_every_frame_it_is_drawn_picture_or_none(rig, monkeypatch):
    attach(rig, FakeFolder([entry(f"shared:{n}.mp4") for n in "abc"]))
    open_picker(rig)
    frame(rig.panel)
    client = ui_client.of(rig.panel)
    asked: list[list[str]] = []
    picture, ask = client.picture, client.ask_pictures
    held = {"glo": 1, "size": [16, 9], "uv0": [0, 0], "uv1": [1, 1]}
    monkeypatch.setattr(client, "picture", lambda kind, pid, at=None: (
        (held if pid != "shared:c.mp4" else None) if kind == "thumb" else picture(kind, pid, at)))
    monkeypatch.setattr(client, "ask_pictures", lambda kind, ids, play=None: (
        asked.append(sorted(ids)) if kind == "thumb" else ask(kind, ids, play)))
    for _ in range(3):
        frame(rig.panel)
    assert asked == [["shared:a.mp4", "shared:b.mp4", "shared:c.mp4"]] * 3


def test_a_right_click_on_the_bin_heading_opens_the_slot_menu(rig, monkeypatch):
    attach(rig, FakeFolder([]))
    panel = rig.panel
    st = select_channel(rig, "b")
    opened = []
    real = imgui.begin_popup_context_item

    def context(*a):
        got = real(*a)
        if got and a and "channel.b.slot" in str(a[0]):
            opened.append(a[0])
        return got
    monkeypatch.setattr(imgui, "begin_popup_context_item", context)
    x0, y0, x1, y1 = st["rects"][("bin", "b")]
    io = imgui.get_io()
    io.add_mouse_pos_event((x0 + x1) / 2, (y0 + y1) / 2)
    _seen(panel)
    for down in (True, False):
        io.add_mouse_button_event(1, down)
        _seen(panel)
    _seen(panel)
    assert opened
