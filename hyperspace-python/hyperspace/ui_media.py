"""A media channel's editor — its node's side pane on GRAPH — and the
library it picks its sources from.

A selected channel's pane (`body`), top to bottom:

  picture      the live picture at the pane's width, its border the
               status's colour; on it the channel's letter and the slot
               (the slot red) and the playhead's time, large enough to read
               across a room; a source this Mac lacks said in the warning
               colour.
  hold · pos   the hold button (the rate to 0, and back to the rate it
               had: no param of its own) and the position track, which
               shows the playhead and scrubs on a drag (`channel.<c>.pos`).
  name         the source's file name, and where it lives.
  bin          sixteen thumbnails, four to a row, each numbered (the slot
               on the channel framed red). An empty cell's click opens the
               library in the pane as a picker for it (`_picker`); a full
               one's click cues it (`channel.<c>.slot`); a right-click its
               menu: another source…, copy to shared, empty.
  playback     the rate and the jog as knobs, loop as a radio group.
  picture      fit as a radio group, black is clear (keyed: its edge as
               knobs, measure and ramp as radio groups, two switches).
  sound        its switch and level. While a cell is picked for, the
               picker stands here and these are one line.

The library (`_library`): Shared · This Mac · Live, Add file…; a search
box; the list — a thumbnail, the name, the status (fetching, missing,
error) or the cell that holds it — of the shared folder, this Mac's own folder with the files added
by hand, or the device registry's live feeds, Find NDI under the Live
list. A row clicked goes into the cell the picker is for.

Elsewhere: the status line says how many channels name a source this Mac
lacks (`missing_words`, asked once a second), OUTPUT sends an output over
NDI (`ndi_send_row`), SYSTEM says the mixer's line (`mixer_line`), and a
file dropped on a window or pasted goes into the channel last selected
(`intake`).

Read across a room in the dark: the slot and the time on the picture, the
bin's cell on the channel framed red, a missing source in the warning colour. No desk binding is
made here (the desk is the operator's); Learn on any param reaches it.

This module reaches the engine through the panel's client alone
(`ui_client.PanelClient`): the channels, the folder, the live feeds and NDI
out are its reads (`media`, `media_files`, `media_feeds`,
`media_outputs`), and every edit is a command — a bin cell
filled or emptied (`bin_add`, `bin_remove`), a file put on the folder's
books or copied to the shared folder, NDI looked for or sent, and the params a person sets like every
page's (so Learn, undo and the routing see them). It never opens, reads or
polls a source: the frame thread's `Channels.poll` opens what a slot names.
The live picture and the thumbnails are pictures by name: the pane asks
for the channel it shows and the rows it draws (`ask_pictures`) and draws
what the renderer has (`picture`), so nothing here makes a GL object on
the control window's context.

A bin edit is one undo step, and a pick or a drop cues the slot in the same
step. Functions over the Panel, their state on the panel
(``panel._media_page``), so a save of this file lands live
(hotreload.MODULES)."""

from __future__ import annotations

import os
import threading
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import dataclass

from imgui_bundle import imgui

from . import ui, ui_client, ui_fields, ui_kit
from .media.spec import (
    BIN,
    EMPTY,
    FETCHING,
    MISSING,
    OFF_PAGE,
    POS_LATCH,
    READY,
    STILL_EXT,
    VIDEO_EXT,
)
from .media.spec import LIVE_HOLD_S as HOLD_S
from .paramspec import Kind, Widget
from .surface import Command

STATE = "_media_page"      # the panel's attribute: survives a reload of this module
TABS = ("Shared", "This Mac", "Live")
ROW_H = 34.0               # a library row: its thumbnail's height and padding
LIST_ROWS = 4              # library rows shown before the list scrolls (in its own child)
PICK_ROWS = 6              # …and in a cell's picker, which has the pane's lower half
THUMB_W = 54.0             # a library thumbnail's box (16:9)
CELL_GAP = 4.0
CELL_ROUND = 5.0
BAR_H = 4.0                # the position track under a channel's picture
THUMB_R = 6.0              # …and its thumb's radius
CLOCK_PX = 26.0            # the playhead's time on the picture
PAD = 10.0                 # the words on the picture, from its edges
KNOB_CELL = 78.0           # the least a knob's column is beside something
SET_MIN = 100.0            # px: the least a radio group has beside the knobs
SWITCH_CELL = 124.0        # px: the least a switch and "keep colour" take, two to a row
SOUND_MIN = 90.0           # px: the sound's switch and its word
GAIN_MIN = 160.0           # px: the least the level has beside its switch: a track and its dB
CELL_COLS = 4              # a channel node's bin: sixteen cells, four to a row
HOLD = "media.{c}.hold"                # the hold button's id, what a driver clicks
PICK_CANCEL = "media.pick.cancel"      # the picker's Cancel
CELL_MENU = "##media.cell.{c}"         # a full cell's menu
MEDIA_FILTER = ["Media", " ".join(f"*{e}" for e in sorted(STILL_EXT | VIDEO_EXT))]
DEAD = imgui.ImVec4(0.10, 0.10, 0.11, 1.0)       # a picture box with nothing in it
SHADE = imgui.ImVec4(0.0, 0.0, 0.0, 0.9)         # under the words on the picture
BADGE = imgui.ImVec4(0.0, 0.0, 0.0, 0.7)         # under a cell's number
NO_SHARED = "no shared folder: set library.path in machine.json"


@dataclass(frozen=True)
class Item:
    """One library row: its source id, the name shown, its status (the
    folder's word, or a feed's), kind ("still", "video", "live") and mtime."""

    sid: str
    name: str
    status: str
    kind: str
    mtime: float = 0.0


def _fresh() -> dict:
    return {"tab": 0, "search": "", "pick": None, "sel": "a", "rects": {}, "said": "",
            "dialog": None, "copy": None, "files": (None, []), "listing": (None, []),
            "pending": set(), "target": None, "held": {}, "placed": {}}


_KEYS = frozenset(_fresh())


def _state(panel) -> dict:
    """The pane's state on `panel`. A state kept across a hot reload is given
    every key this code reads that it lacks."""
    st = getattr(panel, STATE, None)
    if st is None:
        st = _fresh()
        setattr(panel, STATE, st)
    elif not _KEYS <= st.keys():
        for k, v in _fresh().items():
            st.setdefault(k, v)
    return st


def _said(st: dict):
    """A reply's refusal, said on the page; a landing says nothing here."""
    def heard(reply) -> None:
        if not reply.ok and reply.refusal is not None:
            st["said"] = reply.refusal.words
    return heard


def channels(panel) -> dict:
    """The channels of the deck the panel is on, by letter, as the engine
    reads them (`PanelClient.media`); {} with none."""
    client = ui_client.of(panel)
    got = client.media() if client is not None else None
    return got["channels"] if got is not None else {}


def folder(panel) -> dict:
    """The media folder as the library reads it (`PanelClient.media_files`):
    whether there is one and a shared half, and the stills and clips of its
    last scan, kept until the scan moves; while a newer scan's read is on
    its way, the last answer."""
    st = _state(panel)
    client = ui_client.of(panel)
    key, rows = st.get("files", (None, []))
    got = client.media_files(since=key) if client is not None else None
    if got is None:
        got = st.get("files_said")
    else:
        st["files_said"] = {**got, "entries": None}
    if got is None or not got["folder"]:
        return {"folder": False, "shared": False, "key": None, "entries": [], "local": None}
    if got["entries"] is not None:
        key, rows = got["key"], got["entries"]
        st["files"] = (key, rows)
    return {**got, "entries": rows}


def _name(sid: str) -> str:
    scheme, _, rest = sid.partition(":")
    if scheme == "file":
        return os.path.basename(rest) or rest
    return rest


def items(panel, tab: int) -> list[Item]:
    """The library's rows on tab `tab` (`TABS`), narrowed by the search:
    the shared folder's files, this Mac's (its folder, then the files added
    by hand), or the live feeds the devices have found — no other kind."""
    st = _state(panel)
    want = (st.get("search") or "").strip().lower()
    out: list[Item] = []
    if tab == 2:
        client = ui_client.of(panel)
        got = client.media_feeds() if client is not None else None
        for sid, status in (got or {}).get("feeds", ()):
            out.append(Item(sid, _name(sid), status, "live"))
        if want:
            out = [i for i in out if want in i.sid.lower()]
        return out
    # a folder's rows: made again only when the scan, the tab or the search
    # moved, so a frame of a big library costs no walk over it
    files = folder(panel)
    key = (repr(files["key"]), tab, want)
    made, rows = st.get("listing", (None, []))
    if made == key:
        return rows
    heads = ("shared:",) if tab == 0 else ("local:", "file:")
    mine = [e for e in files["entries"] if e[0].startswith(heads)]
    mine.sort(key=lambda e: heads.index(e[0].partition(":")[0] + ":"))   # stable
    out = [Item(sid, _name(sid), status, kind, mtime) for sid, kind, status, mtime in mine]
    if want:
        out = [i for i in out if want in i.sid.lower()]
    st["listing"] = (key, out)
    return out


# ---------------------------------------------------------------- the library

def _library(panel, st: dict, rows_shown: int = LIST_ROWS, cell: str = "") -> None:
    """The library: its tabs, Add file…, the search and the rows. `cell`
    (`"A 3"`) draws it as the picker for that cell — a row clicked goes
    there, so there is no Copy to shared (a cell's menu has it)."""
    files = folder(panel)
    # the last thing done (an add, a copy, an assign) in the title's note; a
    # picker has its own title (`_picker`)
    if not cell:
        panel._section("library", note=_fit_note("library", st["said"] or "pick, then click a cell"))
    for k, label in enumerate(TABS):
        if k:
            ui.beside(ui.chip_w(label))
        if ui.lit_chip(f"{label}##media.tab", st["tab"] == k):
            st["tab"] = k
    add = "Add file…"
    # flush right on the tabs' line, or (the side pane) on a row of its own
    if ui.beside(ui.chip_w(add)):
        imgui.same_line(imgui.get_content_region_avail().x + imgui.get_cursor_pos_x()
                        - ui.chip_w(add))
    else:
        imgui.set_cursor_pos_x(imgui.get_cursor_pos_x() + imgui.get_content_region_avail().x
                               - ui.chip_w(add))
    imgui.begin_disabled(not files["folder"])
    if ui.chip(f"{add}##media.add"):
        st["dialog"] = panel.open_file_dialog("Add media", MEDIA_FILTER)
        if st["dialog"] is None:
            st["said"] = panel.dialog_error
    imgui.end_disabled()
    if imgui.is_item_hovered(imgui.HoveredFlags_.allow_when_disabled):
        ui.tooltip("A file anywhere on this Mac, read where it is: listed under "
                          "This Mac. Copy to shared puts it in the cloud folder.")
    copy = "Copy to shared"
    imgui.set_next_item_width(-1 if cell else
                              -(ui.button_w(copy) + imgui.get_style().item_spacing.x))
    imgui.push_font(ui._FONTS["ui"], ui.FONT_BASE)
    _, st["search"] = ui.input_text_with_hint("##media.search", "search", st["search"])
    imgui.pop_font()
    if cell:
        _rows(panel, st, rows_shown)
        return
    imgui.same_line()
    pick = st["pick"] or ""
    can = files["shared"] and pick.startswith(("local:", "file:")) and st["copy"] is None
    imgui.begin_disabled(not can)
    if ui.button(f"{copy}##media.copy"):
        copy_to_shared(panel)
    imgui.end_disabled()
    if imgui.is_item_hovered(imgui.HoveredFlags_.allow_when_disabled):
        ui.tooltip("The picked file copied into the shared folder, so the other Mac "
                          "has it too" if files["shared"] else NO_SHARED)
    _rows(panel, st, rows_shown)


def _rows(panel, st: dict, rows_shown: int) -> None:
    """The library's list on its tab, in a child of `rows_shown` rows (only
    those in view drawn, and only their thumbnails asked for), then Find NDI
    on the Live tab."""
    rows = items(panel, st["tab"])
    wants: list[str] = []
    if imgui.begin_child("##media.list", imgui.ImVec2(0, rows_shown * ROW_H + 4)):
        if not rows:
            imgui.push_text_wrap_pos(0.0)
            imgui.text_disabled(_empty_words(panel, st["tab"]))
            imgui.pop_text_wrap_pos()
        # only the rows in view are drawn — and only they ask for thumbnails
        clip = imgui.ListClipper()
        clip.begin(len(rows), ROW_H - 4 + imgui.get_style().item_spacing.y)
        while clip.step():
            for k in range(clip.display_start, clip.display_end):
                _row(panel, st, rows[k], wants)
        clip.end()
    imgui.end_child()
    client = ui_client.of(panel)
    if wants and client is not None:
        client.ask_pictures("thumb", wants)
    if st["tab"] == 2:
        _ndi_row(panel, st)


# ---- NDI both ways: the other Mac's picture as a live feed ----

def ndi_listening(panel) -> bool:
    """Does this Mac look for NDI senders (the app's own receiver, on here)?"""
    client = ui_client.of(panel)
    got = client.media_feeds() if client is not None else None
    return bool(got and got["ndi"])


def listen_ndi(panel, on: bool) -> None:
    """Look for NDI senders on this Mac, or stop (`find_ndi`): the app's own
    receiver on or off in this Mac's settings. Said when it lands."""
    st, client = _state(panel), ui_client.of(panel)
    if client is None:
        return

    def heard(reply) -> None:
        if reply.ok:
            st["said"] = reply.results[0]["said"]
        elif reply.refusal is not None:
            st["said"] = reply.refusal.words
    client.send(Command("find_ndi", "", {"on": bool(on)}), heard=heard)


def send_ndi(panel, n: int, on: bool) -> None:
    """Output `n`'s picture over NDI, or not (`send_ndi`; the next frame makes
    it so); said when it lands."""
    st, client = _state(panel), ui_client.of(panel)
    if client is None:
        return

    def heard(reply) -> None:
        if reply.ok:
            name = reply.results[0]["name"]
            st["said"] = (f"output {n} sending over NDI as \"{name}\"" if name
                          else f"output {n} not sent over NDI")
        elif reply.refusal is not None:
            st["said"] = reply.refusal.words
    client.send(Command("send_ndi", str(n), {"on": bool(on)}), heard=heard)


def _ndi_row(panel, st: dict) -> None:
    """Under the Live list: Find NDI (this Mac lists the other's senders)."""
    on = ndi_listening(panel)
    if ui.lit_chip("Find NDI##media.ndi.find", on):
        listen_ndi(panel, not on)
    if imgui.is_item_hovered():
        ui.tooltip("Look for NDI senders on the network — the other Mac's outputs, "
                   "Resolume, TouchDesigner. Each lists above as ndi:<name>: click it to "
                   "put it in the cell. On or off is this Mac's device setting.")


def ndi_send_row(panel) -> None:
    """OUTPUT's Send output N: each output this Mac can send over NDI, a
    chip lit while it sends; said in the section's line."""
    client = ui_client.of(panel)
    if client is None:
        return
    first = True
    for out in client.media_outputs():
        n, name = out["n"], out["name"]
        if not first:
            ui.beside(ui.chip_w(f"Send output {n}"))
        first = False
        if ui.lit_chip(f"Send output {n}##media.ndi.send{n}", bool(name)):
            send_ndi(panel, n, not name)
        if imgui.is_item_hovered():
            ui.tooltip((f"Sending as \"{name}\" — the other Mac finds it as ndi:{name}\n"
                        + (out["line"] if out["line"] is not None else "starting…"))
                       if name else
                       f"Send output {n} over NDI as \"{out['default']}\", "
                       "for the other Mac (Find NDI there). This Mac remembers it.")


# ---- the status line: the channels that name a source this Mac lacks ----

MISSING_EVERY_S = 1.0      # how often the status line asks the engine again
MISSING_CHIP = "{n} channel{s} missing media"
MISSING_ID = "media.missing"       # its imgui id on the status line


def missing_now(panel, now: float) -> dict[str, list[str]]:
    """The channels whose bins name ids this Mac lacks, by channel, asked at
    most once a `MISSING_EVERY_S` (the status line draws every frame) and held between;
    a read with no answer yet is held as nothing."""
    st = _state(panel)
    at, got = st.get("missing", (None, {}))
    if at is None or now - at >= MISSING_EVERY_S or now < at:
        client = ui_client.of(panel)
        if client is not None and client.media() is None:
            return got                  # not heard yet, or refused: nothing kept, asked again
        chans = channels(panel)
        got = {c: ch["missing"] for c, ch in chans.items() if ch["missing"]}
        st["missing"] = (now, got)
        st["missing_nodes"] = {c: ch["node"] for c, ch in chans.items()}
    return got


def missing_words(panel, now: float) -> tuple[str, str, Callable[[], None]] | None:
    """**N channels missing media** for the status line's standing warnings
    while any is (`ui.Panel._standing`): the words, their hover — one line
    per channel and id — and a click's doing, which selects the first such
    channel. None while nothing is missing."""
    gone = missing_now(panel, now)
    if not gone:
        return None
    text = MISSING_CHIP.format(n=len(gone), s="" if len(gone) == 1 else "s")
    tip = "\n".join([f"{c.upper()}: {sid} — not on this Mac, shows black"
                     for c, sids in gone.items() for sid in sids]
                    + ["", "click: select the first"])

    def select() -> None:
        from . import ui_graph  # (GRAPH's selection; imported late: a cycle)
        first = next(iter(gone))
        ui_graph.select_node(panel, _state(panel).get("missing_nodes", {}).get(first, first))
    return text, tip, select


def _fit_note(title: str, text: str) -> str:
    """A section note cut to what its title leaves it on the line."""
    room = imgui.get_content_region_avail().x - ui._micro_width(title) - 24
    imgui.push_font(ui._FONTS["micro"], ui.FONT_MICRO)
    out = ui.fit_text(text, room)
    imgui.pop_font()
    return out


def _empty_words(panel, tab: int) -> str:
    if _state(panel)["search"]:
        return "nothing matches"
    if tab == 2:
        return ("no live feeds — Find NDI below for the other Mac's; Syphon senders and "
                "cameras show here once found")
    files = folder(panel)
    if not files["folder"]:
        return "no media folder"
    if tab == 0 and not files["shared"]:
        return NO_SHARED
    return "nothing here yet — Add file…, or drop files in the folder"


def _row(panel, st: dict, it: Item, wants: list[str]) -> None:
    w = imgui.get_content_region_avail().x
    # a pick on the click's release over the row: pressed and dragged off,
    # nothing is picked (in a cell's picker a pick lands in the cell)
    hit = imgui.invisible_button(f"##item.{it.sid}", imgui.ImVec2(w, ROW_H - 4))
    a, b = imgui.get_item_rect_min(), imgui.get_item_rect_max()
    st["rects"][("item", it.sid)] = (a.x, a.y, b.x, b.y)
    if hit:
        st["pick"] = None if st["pick"] == it.sid else it.sid
    picked = st["pick"] == it.sid
    dl = imgui.get_window_draw_list()
    if picked:
        dl.add_rect_filled(a, b, ui.u32(ui.FILL), ui.ROUND)
    elif imgui.is_item_hovered():
        dl.add_rect_filled(a, b, ui.u32(ui.LINE), ui.ROUND)
    if imgui.is_item_hovered():
        ui.tooltip(f"{it.sid}\n{it.status or READY}" + hint(it.status)
                          + ("" if picked else "\nclick: it goes in the cell"))
    th = ROW_H - 8
    box = (imgui.ImVec2(a.x + 2, a.y + 1), imgui.ImVec2(a.x + 2 + THUMB_W, a.y + 1 + th))
    _thumb(panel, it, dl, *box, wants)
    word = "" if it.status in (READY, "", "connected") else it.status.split(":")[0]
    word = word or st["placed"].get(it.sid, "")
    ww = ui._micro_width(word) if word else 0.0
    x = box[1].x + 10
    room = b.x - x - ww - 12
    imgui.push_font(ui._FONTS["ui"], ui.FONT_BASE)
    ty = a.y + (ROW_H - 4 - ui.FONT_BASE) / 2
    dl.add_text(imgui.ImVec2(x, ty), ui.u32(ui.TEXT if it.status in (READY, "connected", "")
                                            else ui.DIM), ui.fit_text(os.path.basename(it.name) or it.name, room))
    imgui.pop_font()
    if word:
        imgui.push_font(ui._FONTS["micro"], ui.FONT_MICRO)
        # expected words, and the cell that holds it, are not faults
        bad = it.status not in (FETCHING, OFF_PAGE, READY, "", "connected")
        dl.add_text(imgui.ImVec2(b.x - ww - 6, a.y + (ROW_H - 4 - ui.FONT_MICRO) / 2),
                    ui.u32(ui.WARN if bad else ui.FAINT), word)
        imgui.pop_font()


def hint(status: str) -> str:
    """The line a row's tooltip adds under a status word that needs one:
    `off page` (`panel:graph` while the panel is hidden, the only time GRAPH
    is not drawn) says why the preview is dark."""
    if status == OFF_PAGE:
        return ("\nthe graph canvas is drawn only while the panel is up (it was hidden): "
                f"a channel on it holds the last picture {HOLD_S:g} s, then shows black")
    return ""


def _thumb(panel, it: Item, dl, p0, p1, wants: list[str]) -> None:
    """A library item's thumbnail into the box p0–p1, aspect kept (the
    picture by name, `thumb`); a dark box with the item's kind until it is
    there. Its id is asked for (`wants`) every frame it is drawn: a panel in
    a process of its own holds only the pictures asked for in the last one."""
    client = ui_client.of(panel)
    tex = None
    if it.kind != "live" and client is not None:
        tex = client.picture("thumb", it.sid)
        wants.append(it.sid)
    if tex is None:
        dl.add_rect_filled(p0, p1, ui.u32(DEAD), 4.0)
        imgui.push_font(ui._FONTS["micro"], ui.FONT_MICRO)
        word = {"live": "live", "video": "clip"}.get(it.kind, "")
        if word:
            tw = imgui.calc_text_size(word).x
            dl.add_text(imgui.ImVec2((p0.x + p1.x - tw) / 2, (p0.y + p1.y - ui.FONT_MICRO) / 2),
                        ui.u32(ui.FAINT), word)
        imgui.pop_font()
        return
    _image(dl, tex, p0, p1)


def _image(dl, tex: dict, p0, p1) -> None:
    """Picture `tex` (`PanelClient.picture`: its handle, size and corners)
    into the box p0–p1, contained (aspect kept, centred)."""
    bw, bh = p1.x - p0.x, p1.y - p0.y
    sw, sh = max(tex["size"][0], 1), max(tex["size"][1], 1)
    k = min(bw / sw, bh / sh)
    w, h = sw * k, sh * k
    x0, y0 = p0.x + (bw - w) / 2, p0.y + (bh - h) / 2
    dl.add_image(imgui.ImTextureRef(tex["glo"]), imgui.ImVec2(x0, y0),
                 imgui.ImVec2(x0 + w, y0 + h), imgui.ImVec2(*tex["uv0"]),
                 imgui.ImVec2(*tex["uv1"]))


def _image_cover(dl, tex: dict, p0, p1, rounding: float = 0.0, alpha: float = 1.0,
                 corners: int = 0) -> None:
    """Picture `tex` filling the box p0–p1 (aspect kept, centred, what
    passes the box's edges cropped), its corners rounded by `rounding`
    (`corners`: which of them, as `imgui.ImDrawFlags_`; 0 is all four), at
    `alpha` of its own opacity."""
    bw, bh = p1.x - p0.x, p1.y - p0.y
    sw, sh = max(tex["size"][0], 1), max(tex["size"][1], 1)
    k = max(bw / sw, bh / sh)
    cx, cy = (1 - bw / (sw * k)) / 2, (1 - bh / (sh * k)) / 2    # the share cropped, each side
    (u0, v0), (u1, v1) = tex["uv0"], tex["uv1"]
    dl.add_image_rounded(imgui.ImTextureRef(tex["glo"]), p0, p1,
                         imgui.ImVec2(u0 + (u1 - u0) * cx, v0 + (v1 - v0) * cy),
                         imgui.ImVec2(u1 - (u1 - u0) * cx, v1 - (v1 - v0) * cy),
                         imgui.color_convert_float4_to_u32(imgui.ImVec4(1, 1, 1, alpha)),
                         rounding, corners)


# ---- Add file… and Copy to shared ----

def _poll_jobs(panel, st: dict) -> None:
    """The file dialog's answer (each picked file added: listed under This
    Mac, the first picked once it lands) and a copy's (its new shared id said)."""
    client = ui_client.of(panel)
    dlg = st.get("dialog")
    if dlg is not None and _heard(panel):   # else its answer taken once the folder is heard
        try:
            ready = dlg.ready()
        except Exception:  # noqa: BLE001 — a dialog that died is a dialog closed
            ready, st["dialog"] = False, None
        if ready:
            st["dialog"] = None
            picked = [str(p) for p in dlg.result() or []]
            if picked and client is not None and folder(panel)["folder"]:
                _add_files(client, st, picked)
    if st.get("copy") is not None and client is not None:
        got = client.take_copy()
        if got is None or got.get("running"):
            return
        st["copy"] = None
        st["said"] = (f"copy failed: {got['error']}" if "error" in got
                      else f"copied to {got['to']}")


def _add_files(client, st: dict, paths: list[str]) -> None:
    """`paths` on the folder's books (`file_add`), the first picked under
    This Mac once they land."""
    def heard(reply) -> None:
        if reply.ok:
            st["tab"], st["pick"] = 1, reply.results[0]["source"]
        elif reply.refusal is not None:
            st["said"] = reply.refusal.words
    client.send(*(Command("file_add", p) for p in paths), heard=heard)
    first = os.path.basename(paths[0])
    st["said"] = (f"added {first}" + (f" and {len(paths) - 1} more"
                  if len(paths) > 1 else "") + " — picked: click a cell")


# ---- drop and paste (a file onto the window, an image from the clipboard) ----

MEDIA_EXT = frozenset(STILL_EXT) | frozenset(VIDEO_EXT)
DROPPED: list[str] = []      # paths the panel window's drop callback leaves for the frame loop


def on_drop(_win, paths) -> None:
    """The panel window's drop callback (GLFW's, ``(window, paths)``): the
    files go in at the next `poll_intake`."""
    DROPPED.extend(str(p) for p in paths)


def media_paths(paths) -> list[str]:
    """The picture and clip files among `paths` (a still or a video the
    channels open), in order; anything else a drop carried is left out."""
    return [str(p) for p in paths
            if os.path.splitext(str(p))[1].lower() in MEDIA_EXT and os.path.isfile(p)]


def _sel(st: dict, chans: dict) -> str:
    """The selected channel: the page's pick while the patch has it, else
    the patch's first."""
    return st["sel"] if st["sel"] in chans else next(iter(chans))


def _free_cells(chans: dict, first: str, taken=()):
    """Every empty bin cell as (channel, index), but those `taken` (a drop
    sent and not yet landed): the selected channel's first, then the others
    in order."""
    order = [first, *(c for c in chans if c != first)]
    return [(c, i) for c in order for i, sid in enumerate(chans[c]["bin"])
            if sid is None and (c, i) not in taken]


def _cue(client, c: str, i: int) -> list[Command]:
    """Channel `c`'s slot set to cell `i`, when the deck has the param."""
    pid = f"channel.{c}.slot"
    return [Command("set", pid, {"value": float(i)})] if client.describe(pid) is not None else []


def intake(panel, paths) -> str:
    """Files dropped on the window: each into the next empty cell of the
    channel last selected on GRAPH (then the next channel with room), the
    channel's slot cued on the last one. A patch with no channel gets one
    first (GRAPH's add, its own undo step), the files put in once its reply
    is heard. One undo step for the files, landed in the next scene-setter
    slot. Returns what it said (also in the
    channel's side pane)."""
    st = _state(panel)
    client = ui_client.of(panel)
    files = media_paths(paths)
    if client is None or client.media() is None or not folder(panel)["folder"]:
        return ""
    if not files:
        st["said"] = "nothing to add: drop a picture or a clip"
        return st["said"]
    if not channels(panel):
        from . import ui_graph  # (GRAPH's edit; imported late: a cycle)

        def made(why: str | None) -> str:
            if why is not None or not channels(panel):
                st["said"] = why or NO_CHANNEL
                return st["said"]
            return _put(panel, st, client, files)
        ui_graph.add_render(panel, "channel").then(made)
        st["said"] = MAKING_CHANNEL
        return st["said"]
    return _put(panel, st, client, files)


NO_CHANNEL = "no channel to put it in"
MAKING_CHANNEL = "a channel first: the files go in once it is made"


def _put(panel, st: dict, client, files: list[str]) -> str:
    """`intake`'s files into the channels' free cells, one undo step."""
    chans = channels(panel)
    pending = st.setdefault("pending", set())
    cells = _free_cells(chans, _sel(st, chans), pending)
    put = list(zip(cells, files))
    if not put:
        st["said"] = "every channel's bin is full: empty a cell first"
        return st["said"]
    first, more = os.path.basename(put[0][1]), len(put) - 1
    (c, i) = put[-1][0]
    taken = {cell for cell, _f in put}

    def heard(reply) -> None:
        pending.difference_update(taken)
        _said(st)(reply)
    if not client.send(*(Command("bin_add", cc, {"at": ii, "file": f}) for (cc, ii), f in put),
                       *_cue(client, c, i),
                       label=f"drop {first}" + (f" and {more} more" if more else ""),
                       heard=heard):
        st["said"] = client.said
        return st["said"]
    pending.update(taken)
    st["sel"] = c
    st["said"] = (f"{first} → {c.upper()} {put[0][0][1] + 1}"
                  + (f" and {more} more" if more else "")
                  + (f" ({len(files) - len(put)} left out: no room)" if len(files) > len(put) else ""))
    return st["said"]


def _clipboard_job(local_dir) -> list[str]:  # DEBT: panel-paste-writes-the-media-folder
    """Off the UI thread: the clipboard's files, or its image written as a
    PNG in the local media folder. [] when it holds neither."""
    from PIL import ImageGrab
    got = ImageGrab.grabclipboard()
    if got is None:
        return []
    if isinstance(got, list):
        return [str(p) for p in got]
    import time
    out = os.path.join(str(local_dir), time.strftime("pasted-%Y%m%d-%H%M%S.png"))
    got.save(out)
    return [out]


def _off_thread(fn, *args) -> Future:
    """`fn(*args)` on a thread of its own, which never holds up the app's exit."""
    fut: Future = Future()

    def run() -> None:
        if fut.set_running_or_notify_cancel():
            try:
                fut.set_result(fn(*args))
            except BaseException as e:  # noqa: BLE001 — said by `poll_intake`
                fut.set_exception(e)
    threading.Thread(target=run, name="panel-paste", daemon=True).start()
    return fut


def paste(panel) -> None:
    """⌘V: read the clipboard off the UI thread (it can shell out) —
    `poll_intake` takes what it found."""
    st, files = _state(panel), folder(panel)
    if not files["folder"] or files["local"] is None or st.get("paste") is not None:
        return
    st["paste"] = _off_thread(_clipboard_job, files["local"])


def _heard(panel) -> bool:
    """Has the panel heard what `intake` reads: the channels and the folder?"""
    client = ui_client.of(panel)
    if client is None:
        return True
    folder(panel)
    return client.media() is not None and "files_said" in _state(panel)


def poll_intake(panel) -> None:
    """Once a frame: the files dropped on the panel window (`on_drop`) and
    those the engine handed this panel from an output window
    (`PanelClient.take_dropped`), then a finished paste, go in."""
    st = _state(panel)
    client = panel.__dict__.get("client")
    if not _heard(panel):
        return                          # the channels or the folder not heard yet: taken in later
    take = getattr(client, "take_dropped", None)
    handed = take() if take is not None else []
    if DROPPED or handed:
        paths, DROPPED[:] = [*DROPPED, *handed], []
        intake(panel, paths)
    fut = st.get("paste")
    if fut is not None and fut.done():
        st["paste"] = None
        try:
            got = fut.result()
        except Exception as e:  # noqa: BLE001 — no clipboard reader here is said, never raised
            st["said"] = f"paste: the clipboard could not be read ({type(e).__name__})"
        else:
            if got:
                intake(panel, got)
            else:
                st["said"] = "paste: the clipboard holds no picture"


def copy_to_shared(panel, sid: str | None = None) -> None:
    """The picked file (or `sid`) copied into the shared folder on the media
    pool (`copy_shared`); said when it lands."""
    st, client = _state(panel), ui_client.of(panel)
    sid = sid or st.get("pick")
    if client is None or not sid:
        return

    def heard(reply) -> None:
        if not reply.ok and reply.refusal is not None:
            st["copy"], st["said"] = None, reply.refusal.words
    if client.send(Command("copy_shared", sid), heard=heard):
        st["copy"] = sid
        st["said"] = f"copying {_name(sid)} to the shared folder…"
    else:
        st["said"] = client.said


# ---- a channel's status and its bin ----

def _status_colour(status: str) -> imgui.ImVec4:
    if status == EMPTY:
        return ui.LINE
    if status in (MISSING, "lost") or status.startswith("error"):
        return ui.WARN
    if status == FETCHING:
        return ui.FAINT
    return ui.DIM


def assign(panel, c: str, i: int, sid: str | None, cue: bool = False) -> None:
    """Put `sid` (None: empty) in channel `c`'s cell `i` (`bin_add`,
    `bin_remove`), and with `cue` the channel's slot on it — one undo step,
    named for what it did, whose undo puts the bin back. The next
    `Channels.poll` opens what the slot now names."""
    client = ui_client.of(panel)
    ch = channels(panel).get(c)
    if client is None or ch is None:
        return
    put = ch["bin"][i] != sid
    cmds = ([Command("bin_add", c, {"at": i, "source": sid}) if sid is not None
             else Command("bin_remove", c, {"at": i})] if put else [])
    cmds += _cue(client, c, i) if cue else []
    if not cmds:
        return
    said = (f"{_name(sid)} → {c.upper()} {i + 1}" if sid is not None
            else f"{c.upper()} {i + 1} emptied")
    st = _state(panel)
    if client.send(*cmds, label=said if put else f"cue {c.upper()} {i + 1}", heard=_said(st)):
        if put:
            st["said"] = said
    else:
        st["said"] = client.said


# ---------------------------------------------------------------- a channel node

def body(panel, c: str) -> None:
    """Channel `c`'s node's side pane on GRAPH, its whole editor: the
    picture with the slot and the playhead's time said on it, the hold
    button and the position track, the source's name, the bin as sixteen
    thumbnails — an empty one's click opens the library in the pane as a
    picker for that cell (one pick puts it there), a full one's click cues
    it, a right-click its menu (another source, copy to shared, empty) —
    then playback (rate, jog, loop), picture (fit, black is clear) and
    sound. While a cell is being picked for, the picker
    stands where those controls were and they are one line. The renderer
    reads this channel alone for the picture (`ask_pictures`)."""
    st = _state(panel)
    st["rects"] = {}
    _poll_jobs(panel, st)
    client = ui_client.of(panel)
    chans = channels(panel)
    if client is None or c not in chans:
        imgui.text_disabled(f"channel {c.upper()} is not this patch's")
        return
    st["sel"] = c
    ch = chans[c]
    client.ask_pictures("channel", [c])
    w = imgui.get_content_region_avail().x
    _picture(panel, ch, c, w)
    _transport_line(panel, st, ch, c)
    _name_line(ch)
    _cells(panel, st, ch, c, w)
    target = picking(st, c)
    now = imgui.get_frame_count()
    if target is not None and now - st.get("pick_frame", now) > 1:
        _pick_done(st)                  # its pane went away (another selection, the node deleted)
        target = None
    if target is not None:
        st["pick_frame"] = now
        _picker(panel, st, ch, c, target)
        _folded(panel, c)
        _reveal(st)
    else:
        _ride(panel, c)
        _picture_set(panel, c, ch)
        _sound(panel, c)
    _cell_menu(panel, st, ch, c)
    if st["said"]:
        imgui.push_text_wrap_pos(0.0)
        imgui.text_disabled(st["said"])
        imgui.pop_text_wrap_pos()


def _words(dl, x: float, y: float, s: str, font: str, size: float, col) -> float:
    """`s` in one of the panel's faces at `size`, its top left at (x, y); its width."""
    imgui.push_font(ui._FONTS[font], size)
    dl.add_text(imgui.ImVec2(round(x), round(y)), ui.u32(col), s)
    tw = imgui.calc_text_size(s).x
    imgui.pop_font()
    return tw


def _width(s: str, font: str, size: float) -> float:
    imgui.push_font(ui._FONTS[font], size)
    tw = imgui.calc_text_size(s).x
    imgui.pop_font()
    return tw


def _picture(panel, ch: dict, c: str, w: float) -> None:
    """Channel `c`'s picture at the pane's width, 16:9, its border the
    status's colour. On it, read across a room: the channel's letter and
    the slot on it (the slot in red) at the bottom left, the playhead's
    time over the clip's length at the bottom right, and the status at the
    top right while it is not `ready`. A source this Mac lacks is said under it."""
    client = ui_client.of(panel)
    dl = imgui.get_window_draw_list()
    p0 = imgui.get_cursor_screen_pos()
    h = w * 9 / 16
    p1 = imgui.ImVec2(p0.x + w, p0.y + h)
    dl.add_rect_filled(p0, p1, ui.u32(DEAD), 3.0)
    shown = client.picture("channel", c) if client is not None else None
    if shown is not None:
        _image(dl, shown, p0, p1)
    clear, shade = ui.u32(imgui.ImVec4(0, 0, 0, 0)), ui.u32(SHADE)
    dl.add_rect_filled_multi_color(imgui.ImVec2(p0.x, p0.y + h * 0.45), p1,
                                   clear, clear, shade, shade)
    status = ch["status"].split(":")[0]
    if status != READY:
        sw = ui._micro_width(status)
        _words(dl, p1.x - PAD - sw, p0.y + PAD, status, "micro", ui.FONT_MICRO,
               _status_colour(ch["status"]) if status != EMPTY else ui.DIM)
    big = min(ui.FONT_BIG, h * 0.34)
    by = p1.y - PAD - big * 0.92
    bx = p0.x + PAD
    bx += _words(dl, bx, by, c.upper(), "ui", big, ui.TEXT)
    _words(dl, bx, by, str(ch["slot"] + 1), "ui", big, ui.RED)
    head = ch["playhead"]
    if head is not None:
        of = f"of {_mmss(head[1])}"
        now = _mmss(head[0])
        oy = p1.y - PAD - ui.FONT_MICRO
        _words(dl, p1.x - PAD - ui._micro_width(of), oy, of, "micro", ui.FONT_MICRO, ui.DIM)
        _words(dl, p1.x - PAD - _width(now, "num", CLOCK_PX), oy - CLOCK_PX - 2, now, "num",
               CLOCK_PX, ui.TEXT)
    dl.add_rect(p0, p1, ui.u32(_status_colour(ch["status"])), 3.0, 1.5)
    imgui.dummy(imgui.ImVec2(w, h))
    sid = ch["bin"][ch["slot"]]
    if sid is not None and sid in ch["missing"]:
        imgui.push_text_wrap_pos(0.0)
        imgui.text_colored(ui.WARN, f"{sid}: not on this Mac — shows black")
        imgui.pop_text_wrap_pos()


# ---- hold and position: the line under the picture ----

def held(panel, c: str) -> bool:
    """Is channel `c` held: its rate's base at 0 (the frame it is on stays,
    unless a source riding the rate moves it: `ridden`)."""
    return panel._view(f"channel.{c}.rate").base == 0


def ridden(panel, c: str) -> float:
    """The rate a source riding channel `c`'s rate moves it at while its base
    holds it at 0; 0.0 when it is not held, or nothing moves it."""
    p = panel._view(f"channel.{c}.rate")
    if p.base != 0 or not p.modulated:
        return 0.0
    return float(p.value or 0.0)


def _rate_key(panel, c: str) -> tuple:
    """Whose rate a held one is: channel `c` of the patch loaded on the deck
    the panel is on (every deck has its channel a; a load makes another
    patch's, whatever rate it brings)."""
    from . import ui_graph  # (the deck and the load GRAPH reads; imported late: a cycle)
    return (*ui_graph._hand_of(panel), c)


def hold(panel, c: str) -> None:
    """Hold channel `c`, or play it on: its rate to 0, the rate it had kept
    by the pane, and back to that rate (×1 when the pane never held it) —
    a write of `channel.<c>.rate` like the knob's, one undo step. The rate
    held at stays kept while the channel runs at it, so an undo of the play
    holds it again and the next play goes back to it."""
    st = _state(panel)
    p = panel._view(f"channel.{c}.rate")
    key = _rate_key(panel, c)
    if p.base != 0:
        st["held"][key] = float(p.base)
        panel._set(p, {"value": 0.0}, label=f"hold {c.upper()}")
    else:
        panel._set(p, {"value": st["held"].get(key, 1.0)}, label=f"play {c.upper()}")


def _transport_line(panel, st: dict, ch: dict, c: str) -> None:
    """Under the picture, one frame tall: the hold button, the position
    track — it shows the playhead and a drag on it scrubs
    (`channel.<c>.pos`, with the param's menu, Learn frame and tooltip) —
    and where the playhead is along the clip, 0 … 1."""
    stopped = held(panel, c)
    rate = panel._view(f"channel.{c}.rate").base
    # read every frame: a panel in its own process answers a first ask a frame
    # late, and a press on the button must not file the held rate under no deck
    key = _rate_key(panel, c)
    if not stopped and st["held"] and st["held"].get(key, rate) != rate:
        del st["held"][key]             # the rate moved by another hand: nothing to go back to
    moving = ridden(panel, c) if stopped else 0.0
    if ui.icon_chip(f"{'play' if stopped else 'hold'}##{HOLD.format(c=c)}",
                    "play" if stopped else "pause", lit=stopped and not moving):
        hold(panel, c)
    if imgui.is_item_hovered():
        if moving:
            ui.tooltip(f"Held at 0, but a route on its rate moves it at ×{moving:.2f}.\n"
                       "Play on at the rate it had")
        else:
            ui.tooltip("Play on at the rate it had" if stopped else
                       "Hold this frame: the rate to 0. Again plays on at the rate it had.")
    imgui.same_line()
    pid = f"channel.{c}.pos"
    p = panel._view(pid)
    fh = imgui.get_frame_height()
    sample = "0.000"
    gap = imgui.get_style().item_spacing.x
    tw = max(imgui.get_content_region_avail().x - ui._readout_width(sample) - gap, 24.0)
    a = imgui.get_cursor_screen_pos()
    imgui.invisible_button(f"##{pid}", imgui.ImVec2(tw, fh))
    st["rects"][("pos", c)] = (a.x, a.y, a.x + tw, a.y + fh)
    x0, x1 = a.x + THUMB_R, a.x + tw - THUMB_R
    head = ch["playhead"]
    at = min(max(head[0] / head[1], 0.0), 1.0) if head is not None and head[1] > 0 else float(p.base)
    if imgui.is_item_active():
        at = min(max((imgui.get_mouse_pos().x - x0) / max(x1 - x0, 1.0), 0.0), 1.0)
        if imgui.is_item_activated() and abs(at - float(p.base)) <= POS_LATCH:
            # a press where the last one was: a step off it, so the channel seeks
            # DEBT: channel-seek-same-position
            off = 2 * POS_LATCH
            panel._set(p, {"value": at + off if at + off <= 1.0 else at - off}, drag=pid)
        elif at != p.base:
            panel._set(p, {"value": at}, drag=pid)
    hot = imgui.is_item_hovered() or imgui.is_item_active()
    panel._tip(p)
    panel._ctx(p)
    panel._learn_frame(p)
    dl = imgui.get_window_draw_list()
    cy = a.y + fh / 2
    dl.add_rect_filled(imgui.ImVec2(x0, cy - BAR_H / 2), imgui.ImVec2(x1, cy + BAR_H / 2),
                       ui.u32(ui.LINE), BAR_H / 2)
    tx = x0 + (x1 - x0) * at
    dl.add_rect_filled(imgui.ImVec2(x0, cy - BAR_H / 2), imgui.ImVec2(tx, cy + BAR_H / 2),
                       ui.u32(ui.RED), BAR_H / 2)
    dl.add_circle_filled(imgui.ImVec2(tx, cy), THUMB_R + (1 if hot else 0), ui.u32(ui.TEXT))
    imgui.same_line()
    imgui.align_text_to_frame_padding()
    ui._readout(f"{at:.3f}", ui.DIM)


def where(sid: str) -> str:
    """Where a source id lives, in the pane's words: ``shared / loops``,
    ``this Mac``, or a live feed's kind."""
    scheme, _, rest = sid.partition(":")
    if scheme == "shared":
        group = os.path.dirname(rest)
        return f"shared / {group}" if group else "shared"
    if scheme in ("local", "file"):
        return "this Mac"
    return scheme


def _name_line(ch: dict) -> None:
    """The source on the channel by its file name, and where it lives at
    the line's end; its whole id in the hover."""
    sid = ch["bin"][ch["slot"]]
    if sid is None:
        imgui.text_colored(ui.FAINT, f"slot {ch['slot'] + 1} is empty")
        return
    place = where(sid)
    pw = ui._micro_width(place)
    room = imgui.get_content_region_avail().x - pw - 8
    a = imgui.get_cursor_screen_pos()
    imgui.text_colored(ui.TEXT, ui.fit_text(os.path.basename(_name(sid)) or _name(sid), room))
    if imgui.is_item_hovered():
        ui.tooltip(sid)
    _words(imgui.get_window_draw_list(),
           a.x + imgui.get_content_region_avail().x - pw,
           a.y + (imgui.get_text_line_height() - ui.FONT_MICRO) / 2, place, "micro",
           ui.FONT_MICRO, ui.DIM)


# ---- the bin ----

def _live(sid: str) -> bool:
    """Is `sid` a live feed's id (no file: no thumbnail is made for it)?"""
    return sid.partition(":")[0] not in ("shared", "local", "file")


def _cells(panel, st: dict, ch: dict, c: str, w: float) -> None:
    """Channel `c`'s bin under its line (how many cells are full), four
    thumbnails to a row in reading order, each with its number: the slot on
    the channel framed red, its number on red; a missing source framed in
    the warning colour; the cell being picked for framed white. An empty
    cell's click opens the picker for it (again: closes it), a full one's
    cues it; a right-click opens the cell's menu."""
    client = ui_client.of(panel)
    on = ch["slot"]
    gone = set(ch["missing"])
    target = picking(st, c)
    dl = imgui.get_window_draw_list()
    a0 = imgui.get_cursor_screen_pos()
    count = f"{sum(s is not None for s in ch['bin'])} of {BIN}"
    _words(dl, a0.x, a0.y, "BIN", "micro", ui.FONT_MICRO, ui.DIM)
    _words(dl, a0.x + w - ui._micro_width(count), a0.y, count, "micro", ui.FONT_MICRO, ui.FAINT)
    imgui.dummy(imgui.ImVec2(w, ui.FONT_MICRO + 2))
    if client is not None and client.describe(f"channel.{c}.slot") is not None:
        # the cells are the slot's control; the heading is where it is learned
        slot = panel._view(f"channel.{c}.slot")
        a = imgui.get_item_rect_min()
        st["rects"][("bin", c)] = (a.x, a.y, a.x + w, a.y + imgui.get_item_rect_size().y)
        panel._ctx(slot)
        panel._learn_frame(slot)
        panel._mod_dot(slot)
    cell_w = (w - CELL_GAP * (CELL_COLS - 1)) / CELL_COLS
    cell_h = round(cell_w * 9 / 16)
    top = imgui.get_cursor_screen_pos()
    wants: list[str] = []
    for i in range(BIN):
        cx = top.x + (i % CELL_COLS) * (cell_w + CELL_GAP)
        cy = top.y + (i // CELL_COLS) * (cell_h + CELL_GAP)
        imgui.set_cursor_screen_pos(imgui.ImVec2(cx, cy))
        hit = imgui.invisible_button(
            f"##cell.{c}.{i}", imgui.ImVec2(cell_w, cell_h),
            imgui.ButtonFlags_.mouse_button_left | imgui.ButtonFlags_.mouse_button_right)
        a, b = imgui.get_item_rect_min(), imgui.get_item_rect_max()
        st["rects"][("cell", c, i)] = (a.x, a.y, b.x, b.y)
        sid = ch["bin"][i]
        if hit and imgui.is_mouse_released(imgui.MouseButton_.right):
            if sid is not None:
                st["menu"] = i
                imgui.open_popup(CELL_MENU.format(c=c))
        elif hit and sid is None:
            if target == i:
                _pick_done(st)
            else:
                _pick_for(st, c, i)
        elif hit and client is not None and (cue := _cue(client, c, i)):
            client.send(*cue, label=f"cue {c.upper()} {i + 1}")
        if imgui.is_item_hovered():
            words = [f"{c.upper()} {i + 1}: {sid or 'empty'}"]
            if sid in gone:
                words.append("not on this Mac: shows black")
            words.append("click: cue it" if sid else "click: pick its source")
            if sid:
                words.append("right-click: another source, copy to shared, empty")
            ui.tooltip("\n".join(words))
        num = str(i + 1)
        if sid is None:
            if target == i:
                dl.add_rect_filled(a, b, ui.u32(ui.LINE), CELL_ROUND)
            nw = ui._micro_width(num)
            _words(dl, (a.x + b.x - nw) / 2, (a.y + b.y - ui.FONT_MICRO) / 2, num, "micro",
                   ui.FONT_MICRO, ui.TEXT if target == i else ui.FAINT)
        else:
            tex = None
            if client is not None and not _live(sid):
                wants.append(sid)       # asked while shown: an unasked picture is let go
                tex = client.picture("thumb", sid)
            if tex is not None:
                _image_cover(dl, tex, a, b, CELL_ROUND)
            else:
                # no thumbnail (a live feed, or one not made yet): its name
                dl.add_rect_filled(a, b, ui.u32(DEAD), CELL_ROUND)
                imgui.push_font(ui._FONTS["micro"], ui.FONT_MICRO)
                name = ui.fit_text(os.path.basename(_name(sid)) or _name(sid), cell_w - 8)
                imgui.pop_font()
                _words(dl, a.x + 4, b.y - ui.FONT_MICRO - 4, name, "micro", ui.FONT_MICRO, ui.DIM)
            nw = ui._micro_width(num)
            dl.add_rect_filled(imgui.ImVec2(a.x + 2, a.y + 2),
                               imgui.ImVec2(a.x + nw + 10, a.y + ui.FONT_MICRO + 6),
                               ui.u32(ui.RED if i == on else BADGE), 3.0)
            _words(dl, a.x + 6, a.y + 4, num, "micro", ui.FONT_MICRO, ui.TEXT)
        if sid in gone:
            dl.add_rect(a, b, ui.u32(ui.WARN), CELL_ROUND, 2.0)
        elif i == on:
            dl.add_rect(a, b, ui.u32(ui.RED), CELL_ROUND, 2.0)
        elif target == i:
            dl.add_rect(a, b, ui.u32(ui.TEXT), CELL_ROUND, 2.0)
        elif sid is None:
            dl.add_rect(a, b, ui.u32(ui.LINE), CELL_ROUND, 1.0)
    if wants and client is not None:
        client.ask_pictures("thumb", wants)
    rows = BIN // CELL_COLS
    imgui.set_cursor_screen_pos(imgui.ImVec2(top.x, top.y + rows * (cell_h + CELL_GAP)))
    imgui.dummy(imgui.ImVec2(w, 4))


# ---- the picker: the library in the pane, for one cell ----

def picking(st: dict, c: str) -> int | None:
    """The cell of channel `c` the picker is open for, or None."""
    target = st.get("target")
    return target[1] if target is not None and target[0] == c else None


def _pick_for(st: dict, c: str, i: int) -> None:
    """The source picker opened for channel `c`'s cell `i`."""
    st["target"], st["pick"] = (c, i), None
    st["pick_frame"] = imgui.get_frame_count()


def _pick_done(st: dict) -> None:
    """The picker closed, nothing picked."""
    st["target"], st["pick"], st["shown"] = None, None, (None, 0)


def close_picker(panel) -> bool:
    """Close the picker, the cell left empty. True when one was open: Esc is
    the picker's before it is the selection's (`ui_graph`)."""
    st = _state(panel)
    shown = imgui.get_frame_count() - st.get("pick_frame", 0) <= 1
    if st["target"] is None or not shown:
        return False
    _pick_done(st)
    return True


def _picker(panel, st: dict, ch: dict, c: str, i: int) -> None:
    """The library as a picker for channel `c`'s cell `i`, framed, where
    the channel's controls stand: its title names the cell, Cancel closes it
    (and Esc: `close_picker`); then the tabs, search, Add file… and Find NDI. A row says the
    cell that already holds it. A row picked goes into the cell, cued, one
    undo step, and the picker closes."""
    cell = f"{c.upper()} {i + 1}"
    st["placed"] = {sid: f"in {c.upper()}{k + 1}" for k, sid in enumerate(ch["bin"])
                    if sid is not None}
    flags = imgui.ChildFlags_.borders | imgui.ChildFlags_.auto_resize_y
    if imgui.begin_child(f"##media.picker.{c}", imgui.ImVec2(0, 0), flags):
        imgui.align_text_to_frame_padding()
        imgui.text_colored(ui.TEXT, f"Source for {cell}")
        cancel = f"Cancel##{PICK_CANCEL}"
        imgui.same_line(imgui.get_content_region_avail().x + imgui.get_cursor_pos_x()
                        - ui.chip_w(cancel))
        closed = ui.chip(cancel)
        if imgui.is_item_hovered():
            ui.tooltip("Close the picker, the cell left empty (Esc)")
        _library(panel, st, PICK_ROWS, cell=cell)
        imgui.push_font(ui._FONTS["micro"], ui.FONT_MICRO)
        imgui.text_colored(ui.FAINT, ui.fit_text(f"click one: it goes in {cell}, cued",
                                                 imgui.get_content_region_avail().x))
        imgui.pop_font()
        if st["pick"]:
            assign(panel, c, i, st["pick"], cue=True)
            closed = True
        if closed:
            _pick_done(st)
    imgui.end_child()
    st["placed"] = {}


def _reveal(st: dict) -> None:
    """A picker opened under the pane's fold is brought up into it, with the
    line under it, on its second frame: the picker sizes itself, and its
    height is known by then."""
    seen, frames = st.get("shown", (None, 0))
    if st["target"] is not None and (seen != st["target"] or frames < 2):
        frames = 1 if seen != st["target"] else frames + 1
        if frames == 2:
            imgui.set_scroll_here_y(1.0)
        st["shown"] = (st["target"], frames)


def _folded(panel, c: str) -> None:
    """The channel's controls as one line while the picker has their room:
    the rate, the loop and the fit, read from their params."""
    words = " · ".join(panel._view(f"channel.{c}.{k}").text() for k in ("rate", "loop", "fit"))
    panel._section("controls", note=_fit_note("controls", words))


# ---- the controls: playback, picture, sound ----

def _form(panel, spec) -> None:
    """`spec` (`ui_fields.rows`) as the kit's form, each cell's key a param
    id or `(id, words)`: drawn as the control its param asks for, a switch
    for a toggle and a slider field for a level."""
    k = ui_kit.begin(panel)

    def cell(key, rect) -> None:
        pid, words = key
        p = panel._view(pid)
        if p.kind is Kind.TOGGLE:
            ui_fields.switch(panel, k, pid, rect, words)
        elif p.kind is Kind.ENUM:
            ui_fields.radio(panel, k, pid, rect, words)
        elif p.widget is Widget.KNOB:
            ui_fields.knob_upright(panel, k, pid, rect, label=words)
        else:
            ui_fields.slider(panel, k, pid, rect, words)
    with ui_kit.mod("uictx").chrome(k):
        ui_fields.form(panel, k, spec, cell)


def _radio_cell(panel, pid: str, words: str) -> tuple:
    """A form cell for a radio group, as tall as its cells wrap to."""
    return ((pid, words), lambda w: ui_fields.labelled_h(panel, pid, w))


def _ride(panel, c: str) -> None:
    """Playback: the rate and the jog as knobs, and what the clip does at its
    end beside them where the pane has room, under them where it has not. The
    slot is the bin's cells, the position the track under the picture."""
    pre = f"channel.{c}."
    panel._section("playback")
    if not ui_kit.ready():
        for key in ("rate", "jog", "loop"):
            panel.half(pre + key, key)
        return
    kh = ui_fields.knob_upright_h()
    knobs = [((pre + key, key), kh) for key in ("rate", "jog")]
    loop = _radio_cell(panel, pre + "loop", "at the end")
    if imgui.get_content_region_avail().x >= 2 * KNOB_CELL + SET_MIN:
        _form(panel, [[*knobs, (*loop, 1.7)]])
    else:
        _form(panel, [knobs, [loop]])


def _picture_set(panel, c: str, ch: dict) -> None:
    """How the picture sits in the frame and over what is under it: fit, then
    black is clear."""
    pid = f"channel.{c}.fit"
    panel._section("picture")
    if not ui_kit.ready():
        panel.half(pid, "fit")
    else:
        _form(panel, [[_radio_cell(panel, pid, "fit")]])
    _key(panel, c, ch)


def _sound(panel, c: str) -> None:
    """The clip's own sound: its switch and, on its row where there is room,
    its level."""
    client = ui_client.of(panel)
    if client is None or client.describe(f"channel.{c}.audio") is None:
        return
    on, level = f"channel.{c}.audio", f"channel.{c}.gain"
    panel._section("sound")
    if not ui_kit.ready():
        panel._check(on, "sound")
        panel._slider(level)
        return
    switch = ((on, "sound"), ui.FIELD_ROW_H)
    fader = ((level, "level"), ui_fields.slider_h())
    if imgui.get_content_region_avail().x >= SOUND_MIN + GAIN_MIN:
        _form(panel, [[switch, (*fader, 1.6)]])
    else:
        _form(panel, [[switch], [fader]])


def _cell_menu(panel, st: dict, ch: dict, c: str) -> None:
    """A full cell's menu: another source (the picker), copy it to the
    shared folder (a file only this Mac has), empty it."""
    if not imgui.begin_popup(CELL_MENU.format(c=c)):
        return
    got = st.get("menu")
    i = got if isinstance(got, int) and 0 <= got < len(ch["bin"]) else -1
    sid = ch["bin"][i] if i >= 0 else None
    if sid is None:
        imgui.close_current_popup()
        imgui.end_popup()
        return
    if imgui.selectable(f"another source…##media.cell.{c}.pick", False)[0]:
        imgui.close_current_popup()
        imgui.end_popup()
        _pick_for(st, c, i)
        return
    can = (folder(panel)["shared"] and sid.startswith(("local:", "file:"))
           and st["copy"] is None)
    imgui.begin_disabled(not can)
    if imgui.selectable(f"copy to shared##media.cell.{c}.copy", False)[0]:
        copy_to_shared(panel, sid)
    imgui.end_disabled()
    if imgui.selectable(f"empty##media.cell.{c}.empty", False)[0]:
        assign(panel, c, i, None)
    imgui.end_popup()


# the switch's id, what a driver clicks
KEY_SWITCH = "media.{c}.key"
# black is clear's params (`channel.<c>.key.*`) under its switch while the channel is keyed:
# the edge as knobs, how it is read as radio groups, then the switches
KEY_KNOBS = ("level", "soft", "feather")
KEY_PICKS = (("measure", 1.0), ("ramp", 1.4))      # (key, its share of their row: its words are longer)
KEY_SWITCHES = (("keep", "keep colour"), ("invert", "invert"))


def keyed(panel, c: str) -> bool:
    """Whether the loaded patch's graph keys channel `c` (black is clear):
    its node's name in the section's `keys`, as the engine reads it."""
    ch = channels(panel).get(c)
    return bool(ch and ch["keyed"])


def set_keyed(panel, c: str, on: bool) -> ui_client.Asked:
    """Black is clear on channel `c`, or off: GRAPH's node verb on its node
    (``set_node`` with ``key``), one undo step, said on the status line. Comes to
    the refusal, or None."""
    from . import ui_graph  # (the page's edits are GRAPH's; imported late: a cycle)
    ch = channels(panel).get(c)
    if ch is None:
        return ui_client.Asked.now(f"channel {c.upper()} is not this patch's")
    return ui_graph.set_node(panel, ch["node"], "key", on)


def _key(panel, c: str, ch: dict) -> None:
    """Channel `c`'s black is clear: the switch — the same edit as
    GRAPH's node menu, on `channel.<c>` — and while it is on, its params."""
    client = ui_client.of(panel)
    on = bool(ch["keyed"])
    changed, want = ui.checkbox(f"black is clear##{KEY_SWITCH.format(c=c)}", on)
    if imgui.is_item_hovered():
        ui.tooltip("This channel's dark parts become transparent wherever it is wired, "
                   "so what is under it shows through (GRAPH: the node's menu, the same).")
    if changed and want != on:
        set_keyed(panel, c, want)
    pre = ch["key"]
    if not on or client is None or client.describe(f"{pre}level") is None:
        return
    if not ui_kit.ready():
        for key in (*KEY_KNOBS, *(key for key, _ in KEY_PICKS)):
            panel.half(pre + key, key)
        for key, words in KEY_SWITCHES:
            panel._check(pre + key, words)
        return
    kh = ui_fields.knob_upright_h()
    switches = [((pre + key, words), ui.FIELD_ROW_H) for key, words in KEY_SWITCHES]
    paired = imgui.get_content_region_avail().x >= 2 * SWITCH_CELL
    _form(panel, [[((pre + key, key), kh) for key in KEY_KNOBS],
                  [(*_radio_cell(panel, pre + key, key), grow) for key, grow in KEY_PICKS],
                  *([switches] if paired else [[s] for s in switches])])


def mixer_line(panel) -> tuple[str, bool]:
    """SYSTEM's line for the media sound (`Mixer.line`) and
    whether it warns (`Mixer.failed`: the stream would not open or stopped
    — a contained read error does not); '' until a channel's audio has
    first been turned on."""
    client = ui_client.of(panel)
    got = client.media_sound() if client is not None else None
    if got is None:
        return "", False
    return got["line"], got["failed"]


def _mmss(s: float) -> str:
    s = max(float(s), 0.0)
    return f"{int(s // 60)}:{int(s % 60):02d}"
