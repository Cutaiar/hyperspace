"""A media channel's editor — its node's side pane on GRAPH — and the
library it picks its sources from.

A selected channel's pane (`body`), top to bottom:

  picture      the live picture at the pane's width, its border the
               status's colour, the playhead under it; a source this Mac
               lacks said in the warning colour.
  bin          sixteen cells, four to a row (the slot on the channel lit
               red). An empty cell's click opens the library as a picker
               for it (`_source_popup`); a full one's click cues it
               (`channel.<c>.slot`); a right-click its menu: another
               source…, copy to shared, empty.
  channel A    the transport and fit — rate · jog, position · loop,
               slot · fit — as the panel's own widgets, black is clear,
               the sound, what is on it, its status and its time.

The library (`_library`): Shared · This Mac · Live, Add file…; a search
box; the list — a thumbnail, the name, the status (fetching, missing,
error) — of the shared folder, this Mac's own folder with the files added
by hand, or the device registry's live feeds, Find NDI under the Live
list. A row clicked goes into the cell the picker is for.

Elsewhere: GRAPH's head says how many channels name a source this Mac
lacks (`missing_chip`, asked once a second), OUTPUT sends an output over
NDI (`ndi_send_row`) and records output 1 to a file (`record_row`), SYSTEM says the mixer's line (`mixer_line`), and a
file dropped on a window or pasted goes into the channel last selected
(`intake`).

Read across a room in the dark: the panel's own widgets, a bin cell lit
solid red, a missing source in the warning colour. No desk binding is
made here (the desk is the operator's); Learn on any param reaches it.

This module reaches the engine through the panel's client alone
(`ui_client.PanelClient`): the channels, the folder, the live feeds, NDI
out and the recorder are its reads (`media`, `media_files`, `media_feeds`,
`media_outputs`, `recorder`), and every edit is a command — a bin cell
filled or emptied (`bin_add`, `bin_remove`), a file put on the folder's
books or copied to the shared folder, NDI looked for or sent, the next
recording's preset and sound, and the params a person sets like every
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
from concurrent.futures import Future
from dataclasses import dataclass

from imgui_bundle import imgui

from . import ui, ui_client
from .media.spec import BIN, EMPTY, FETCHING, MISSING, OFF_PAGE, READY, STILL_EXT, VIDEO_EXT
from .media.spec import LIVE_HOLD_S as HOLD_S
from .surface import Command

STATE = "_media_page"      # the panel's attribute: survives a reload of this module
TABS = ("Shared", "This Mac", "Live")
ROW_H = 34.0               # a library row: its thumbnail's height and padding
LIST_ROWS = 4              # library rows shown before the list scrolls (in its own child)
THUMB_W = 54.0             # a library thumbnail's box (16:9)
CELL_H = 16.0              # a bin cell
CELL_GAP = 2.0
BAR_H = 4.0                # the playhead bar under a channel's picture
GAIN_W = 110.0             # the channel's sound level on the source's line
CELL_COLS = 4              # a channel node's bin: sixteen cells, four to a row
PICKER_W = 420.0           # the source picker's popup
SOURCE_POPUP = "##media.source.{c}"    # a channel's source picker, by its letter
CELL_MENU = "##media.cell.{c}"         # a full cell's menu
MEDIA_FILTER = ["Media", " ".join(f"*{e}" for e in sorted(STILL_EXT | VIDEO_EXT))]
DEAD = imgui.ImVec4(0.10, 0.10, 0.11, 1.0)       # a picture box with nothing in it
FULL = imgui.ImVec4(0.42, 0.42, 0.45, 1.0)       # a bin cell holding a source
JOG_HINT = "Learn the cue knob to channel.{c}.jog"
NO_SHARED = "no shared folder: set [library] path in config.toml"


@dataclass(frozen=True)
class Item:
    """One library row: its source id, the name shown, its status (the
    folder's word, or a feed's), kind ("still", "video", "live") and mtime."""

    sid: str
    name: str
    status: str
    kind: str
    mtime: float = 0.0


def _state(panel) -> dict:
    st = getattr(panel, STATE, None)
    if st is None:
        st = {"tab": 0, "search": "", "pick": None, "sel": "a", "rects": {}, "said": "",
              "dialog": None, "copy": None, "files": (None, []), "listing": (None, []),
              "pending": set()}
        setattr(panel, STATE, st)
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
    last scan, kept until the scan moves."""
    st = _state(panel)
    client = ui_client.of(panel)
    key, rows = st.get("files", (None, []))
    got = client.media_files(since=key) if client is not None else None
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
    # the last thing done (an add, a copy, an assign) in the title's note
    note = (f"click one: it goes in {cell}" if cell
            else st["said"] or "pick, then click a cell")
    panel._section("library", note=_fit_note("library", note))
    for k, label in enumerate(TABS):
        if k:
            imgui.same_line()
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
            imgui.text_disabled(_empty_words(panel, st["tab"]))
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
    """Does this Mac look for NDI senders (an `ndi` entry, on here)?"""
    client = ui_client.of(panel)
    got = client.media_feeds() if client is not None else None
    return bool(got and got["ndi"])


def listen_ndi(panel, on: bool) -> None:
    """Look for NDI senders on this Mac, or stop (`find_ndi`): the shared
    device list gets an `ndi` entry the first time (both Macs then have it),
    and it is turned on or off here alone. Said when it lands."""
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
                   "put it in the cell. The entry goes in the device list both Macs "
                   "share; on and off is this Mac's.")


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


def record_row(panel) -> None:
    """OUTPUT's Record: a chip lit while output 1 is recorded (``record.on``,
    so Learn reaches it), the preset and the sound for the next recording,
    and a line — the time, the frame rate, what was dropped or filled, the
    crop — or, stopped, where the last file went."""
    client = ui_client.of(panel)
    rec = client.recorder() if client is not None else None
    if client is None or rec is None:
        return
    on = rec["recording"]
    if ui.lit_chip(f"{'Stop' if on else 'Record'}##record.on", on):
        client.send(Command("set", "record.on", {"on": not on}),
                    label="Stop" if on else "Record")
    p = rec["preset"]
    if imgui.is_item_hovered():
        ui.tooltip(f"Record output 1 to {rec['folder']} at {p['label']}, "
                   f"{p['size'][0]}×{p['size'][1]}, {p['fps']} fps, "
                   "H.264 with the chosen sound. A key or a desk can learn record.on.")
    imgui.begin_disabled(on)
    imgui.same_line()
    imgui.set_next_item_width(110)
    if imgui.begin_combo("##record.preset", p["label"]):
        for q in rec["presets"]:
            hit, _ = imgui.selectable(
                f"{q['label']}  {q['size'][0]}×{q['size'][1]} {q['fps']}##{q['key']}",
                q["key"] == p["key"])
            if hit:
                client.send(Command("record_as", "", {"preset": q["key"]}), label=q["label"])
        imgui.end_combo()
    imgui.same_line()
    imgui.set_next_item_width(-1)
    if imgui.begin_combo("##record.audio", rec["audio_label"]):
        for key, text in rec["audio_choices"]:
            hit, _ = imgui.selectable(f"{text}##record.audio.{key}", key == rec["audio"])
            if hit:
                client.send(Command("record_as", "", {"audio": key}), label=text)
        imgui.end_combo()
    if imgui.is_item_hovered():
        ui.tooltip("The sound a recording takes: AUDIO's pick, a source the device list has, "
                   "or any input device (BlackHole for what this Mac plays). More than two "
                   "channels: the first two.")
    imgui.end_disabled()
    line, crop = rec["line"], rec["crop"]
    if line:
        imgui.text_colored(ui.WARN if line.startswith("error") else
                           ui.RED if rec["on"] else ui.DIM, line)
    if crop:
        imgui.text_disabled(crop)


# ---- GRAPH's head: the channels that name a source this Mac lacks ----

MISSING_EVERY_S = 1.0      # how often the head asks the engine again
MISSING_CHIP = "{n} channel{s} missing media"


def missing_now(panel, now: float) -> dict[str, list[str]]:
    """The channels whose bins name ids this Mac lacks, by channel, asked at
    most once a `MISSING_EVERY_S` (GRAPH draws every frame) and held between."""
    st = _state(panel)
    at, got = st.get("missing", (None, {}))
    if at is None or now - at >= MISSING_EVERY_S or now < at:
        chans = channels(panel)
        got = {c: ch["missing"] for c, ch in chans.items() if ch["missing"]}
        st["missing"] = (now, got)
        st["missing_nodes"] = {c: ch["node"] for c, ch in chans.items()}
    return got


def missing_chip(panel, now: float, beside: bool = True) -> None:
    """**N channels missing media** on GRAPH's head while any is, its hover
    one line per channel and id; a click selects the first such channel."""
    gone = missing_now(panel, now)
    if not gone:
        return
    text = MISSING_CHIP.format(n=len(gone), s="" if len(gone) == 1 else "s")
    if beside:
        imgui.same_line()
    if ui.chip(f"{text}##media.missing"):
        from . import ui_graph  # (GRAPH's selection; imported late: a cycle)
        first = next(iter(gone))
        ui_graph.select_node(panel, _state(panel).get("missing_nodes", {}).get(first, first))
    if imgui.is_item_hovered():
        ui.tooltip("\n".join([f"{c.upper()}: {sid} — not on this Mac, shows black"
                               for c, sids in gone.items() for sid in sids]
                              + ["", "click: select the first"]))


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
        return ("no live feeds — Find NDI below for the other Mac's; Syphon and cameras "
                "in the device list show here")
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
    ww = ui._micro_width(word) if word else 0.0
    x = box[1].x + 10
    room = b.x - x - ww - 12
    imgui.push_font(ui._FONTS["ui"], ui.FONT_BASE)
    ty = a.y + (ROW_H - 4 - ui.FONT_BASE) / 2
    dl.add_text(imgui.ImVec2(x, ty), ui.u32(ui.TEXT if it.status in (READY, "connected", "")
                                            else ui.DIM), ui.fit_text(it.name, room))
    imgui.pop_font()
    if word:
        imgui.push_font(ui._FONTS["micro"], ui.FONT_MICRO)
        bad = it.status not in (FETCHING, OFF_PAGE)     # expected words, not faults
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
    there, its id then asked for (`wants`)."""
    client = ui_client.of(panel)
    tex = None
    if it.kind != "live" and client is not None:
        tex = client.picture("thumb", it.sid)
        if tex is None:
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
    if dlg is not None:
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
DROPPED: list[str] = []      # paths the windows' drop callback leaves for the frame loop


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
    first (GRAPH's add, its own undo step). One undo step for the files,
    landed in the next scene-setter slot. Returns what it said (also in the
    channel's side pane)."""
    st = _state(panel)
    client = ui_client.of(panel)
    files = media_paths(paths)
    if client is None or client.media() is None or not folder(panel)["folder"]:
        return ""
    if not files:
        st["said"] = "nothing to add: drop a picture or a clip"
        return st["said"]
    chans = channels(panel)
    if not chans:
        from . import ui_graph  # (GRAPH's edit; imported late: a cycle)
        why = ui_graph.add_render(panel, "channel")
        chans = channels(panel)
        if why is not None or not chans:
            st["said"] = why or "no channel to put it in"
            return st["said"]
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


def _clipboard_job(local_dir) -> list[str]:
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


def poll_intake(panel) -> None:
    """Once a frame: the drop callback's paths and a finished paste go in."""
    st = _state(panel)
    if DROPPED:
        paths, DROPPED[:] = list(DROPPED), []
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


# ---- a channel's transport ----

def _selected(panel, st: dict, chans: dict) -> None:
    if not chans:
        return
    client = ui_client.of(panel)
    c = _sel(st, chans)
    ch = chans[c]
    status = ch["status"]
    # the hint is the title's note: the desk is not bound here, so no
    # binding is made — Learn the cue knob (a relative encoder) to the jog
    title = f"channel {c.upper()} · {status.split(':')[0]}"
    panel._section(title, note=_fit_note(title, JOG_HINT.format(c=c)))
    if imgui.begin_table(f"##media.{c}", 2, imgui.TableFlags_.sizing_stretch_same):
        for left, right in (("rate", "jog"), ("pos", "loop"), ("slot", "fit")):
            imgui.table_next_column()
            panel.half(f"channel.{c}.{left}", "position" if left == "pos" else left)
            imgui.table_next_column()
            panel.half(f"channel.{c}.{right}", right)
        imgui.end_table()
    _key(panel, c, ch)
    sid = ch["bin"][ch["slot"]]
    head = ch["playhead"]
    clock = f"{_mmss(head[0])} / {_mmss(head[1])}" if head is not None else ""
    if client is not None and client.describe(f"channel.{c}.audio") is not None:
        # the channel's sound on the source's own line: the page has no row to spare
        panel._check(f"channel.{c}.audio", "audio")
        imgui.same_line()
        panel._slider(f"channel.{c}.gain", GAIN_W)
        # the name beside them where it has room to read, else under them
        ui.beside(ui.NAME_ROOM + (ui._readout_width(clock) + 8 if clock else 0))
    w = imgui.get_content_region_avail().x - (ui._readout_width(clock) + 8 if clock else 0)
    imgui.align_text_to_frame_padding()
    imgui.text_colored(ui.TEXT if sid else ui.FAINT,
                       ui.fit_text(sid if sid else f"slot {ch['slot'] + 1} is empty", w))
    if sid and imgui.is_item_hovered():
        ui.tooltip(sid)
    if clock:
        imgui.same_line(imgui.get_content_region_avail().x + imgui.get_cursor_pos_x()
                        - ui._readout_width(clock))
        ui._readout(clock, ui.DIM)


# ---------------------------------------------------------------- a channel node

def body(panel, c: str) -> None:
    """Channel `c`'s node's side pane on GRAPH, its whole editor: the
    picture with its status and playhead, the bin as sixteen cells — an
    empty one's click opens the library as a picker for that cell (one pick
    puts it there), a full one's click cues it, a right-click its menu
    (another source, copy to shared, empty) — then its transport, sound and
    black is clear. The renderer reads this channel alone for the picture
    (`ask_pictures`)."""
    st = _state(panel)
    st["rects"] = {}
    _poll_jobs(panel, st)
    client = ui_client.of(panel)
    chans = channels(panel)
    if client is None or c not in chans:
        imgui.text_disabled(f"channel {c.upper()} is not this patch's")
        return
    st["sel"] = c
    client.ask_pictures("channel", [c])
    w = imgui.get_content_region_avail().x
    _picture(panel, chans[c], c, w)
    _cells(panel, st, chans[c], c, w)
    _selected(panel, st, chans)
    _source_popup(panel, st, c)
    _cell_menu(panel, st, chans[c], c)
    if st["said"]:
        imgui.push_text_wrap_pos(0.0)
        imgui.text_disabled(st["said"])
        imgui.pop_text_wrap_pos()


def _picture(panel, ch: dict, c: str, w: float) -> None:
    """Channel `c`'s picture at the pane's width, 16:9, its border the
    status's colour, the playhead under it; a source this Mac lacks said."""
    client = ui_client.of(panel)
    dl = imgui.get_window_draw_list()
    p0 = imgui.get_cursor_screen_pos()
    p1 = imgui.ImVec2(p0.x + w, p0.y + w * 9 / 16)
    dl.add_rect_filled(p0, p1, ui.u32(DEAD), 3.0)
    shown = client.picture("channel", c) if client is not None else None
    if shown is not None:
        _image(dl, shown, p0, p1)
    dl.add_rect(p0, p1, ui.u32(_status_colour(ch["status"])), 3.0, 1.5)
    y = p1.y + 3
    head = ch["playhead"]
    dl.add_rect_filled(imgui.ImVec2(p0.x, y), imgui.ImVec2(p1.x, y + BAR_H), ui.u32(ui.LINE))
    if head is not None and head[1] > 0:
        u = min(max(head[0] / head[1], 0.0), 1.0)
        dl.add_rect_filled(imgui.ImVec2(p0.x, y), imgui.ImVec2(p0.x + w * u, y + BAR_H),
                           ui.u32(ui.RED))
    imgui.dummy(imgui.ImVec2(w, p1.y - p0.y + BAR_H + 6))
    sid = ch["bin"][ch["slot"]]
    if sid is not None and sid in ch["missing"]:
        imgui.push_text_wrap_pos(0.0)
        imgui.text_colored(ui.WARN, f"{sid}: not on this Mac — shows black")
        imgui.pop_text_wrap_pos()


def _cells(panel, st: dict, ch: dict, c: str, w: float) -> None:
    """Channel `c`'s bin, four cells to a row in reading order: the slot on
    the channel solid red, a held source grey, a missing one outlined in the
    warning colour. An empty cell's click opens the source picker for it, a
    full one's cues it; a right-click opens the cell's menu."""
    client = ui_client.of(panel)
    on = ch["slot"]
    gone = set(ch["missing"])
    cell_w = (w - CELL_GAP * (CELL_COLS - 1)) / CELL_COLS
    top = imgui.get_cursor_screen_pos()
    dl = imgui.get_window_draw_list()
    for i in range(BIN):
        cx = top.x + (i % CELL_COLS) * (cell_w + CELL_GAP)
        cy = top.y + (i // CELL_COLS) * (CELL_H + CELL_GAP)
        imgui.set_cursor_screen_pos(imgui.ImVec2(cx, cy))
        hit = imgui.invisible_button(
            f"##cell.{c}.{i}", imgui.ImVec2(cell_w, CELL_H),
            imgui.ButtonFlags_.mouse_button_left | imgui.ButtonFlags_.mouse_button_right)
        a, b = imgui.get_item_rect_min(), imgui.get_item_rect_max()
        st["rects"][("cell", c, i)] = (a.x, a.y, b.x, b.y)
        sid = ch["bin"][i]
        if hit and imgui.is_mouse_released(imgui.MouseButton_.right):
            if sid is not None:
                st["menu"] = i
                imgui.open_popup(CELL_MENU.format(c=c))
        elif hit and sid is None:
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
        if i == on and sid:
            dl.add_rect_filled(a, b, ui.u32(ui.RED), 3.0)
        elif sid:
            dl.add_rect_filled(a, b, ui.u32(FULL), 3.0)
        if sid in gone:
            dl.add_rect(a, b, ui.u32(ui.WARN), 3.0, 2.0)
        elif i == on and not sid:
            dl.add_rect(a, b, ui.u32(ui.RED), 3.0, 2.0)
        elif not sid:
            dl.add_rect(a, b, ui.u32(ui.LINE), 3.0, 1.0)
    rows = BIN // CELL_COLS
    imgui.set_cursor_screen_pos(imgui.ImVec2(top.x, top.y + rows * (CELL_H + CELL_GAP)))
    imgui.dummy(imgui.ImVec2(w, 4))


def _pick_for(st: dict, c: str, i: int) -> None:
    """The source picker opened for channel `c`'s cell `i`."""
    st["target"], st["pick"] = (c, i), None
    imgui.open_popup(SOURCE_POPUP.format(c=c))


def _source_popup(panel, st: dict, c: str) -> None:
    """The library as a picker for one cell (`st["target"]`): its tabs,
    search, Add file… and Find NDI; a row picked goes into the cell, cued,
    one undo step, and the picker closes."""
    imgui.set_next_window_size(imgui.ImVec2(PICKER_W, 0))
    if not imgui.begin_popup(SOURCE_POPUP.format(c=c)):
        return
    target = st.get("target")
    if target is None or target[0] != c:
        imgui.close_current_popup()
        imgui.end_popup()
        return
    _library(panel, st, cell=f"{c.upper()} {target[1] + 1}")
    if st["pick"]:
        assign(panel, c, target[1], st["pick"], cue=True)
        st["pick"], st["target"] = None, None
        imgui.close_current_popup()
    imgui.end_popup()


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
# black is clear's knobs (`channel.<c>.key.*`), two to a row under
# its switch while the channel is keyed
KEY_ROWS = (("level", "level", "soft", "soft"), ("measure", "measure", "feather", "feather"),
            ("ramp", "ramp", None, None))


def keyed(panel, c: str) -> bool:
    """Whether the loaded patch's graph keys channel `c` (black is clear):
    its node's name in the section's `keys`, as the engine reads it."""
    ch = channels(panel).get(c)
    return bool(ch and ch["keyed"])


def set_keyed(panel, c: str, on: bool) -> str | None:
    """Black is clear on channel `c`, or off: GRAPH's node verb on its node
    (``set_node`` with ``key``), one undo step, said on GRAPH's head. The
    refusal, or None."""
    from . import ui_graph  # (the page's edits are GRAPH's; imported late: a cycle)
    ch = channels(panel).get(c)
    if ch is None:
        return f"channel {c.upper()} is not this patch's"
    return ui_graph.set_node(panel, ch["node"], "key", on)


def _key(panel, c: str, ch: dict) -> None:
    """Channel `c`'s black is clear: the switch — the same edit as
    GRAPH's node menu, on `channel.<c>` — and while it is on its knobs, two
    to a row, then keep colour and invert."""
    client = ui_client.of(panel)
    on = bool(ch["keyed"])
    changed, want = imgui.checkbox(f"black is clear##{KEY_SWITCH.format(c=c)}", on)
    if imgui.is_item_hovered():
        ui.tooltip("This channel's dark parts become transparent wherever it is wired, "
                   "so what is under it shows through (GRAPH: the node's menu, the same).")
    if changed and want != on:
        set_keyed(panel, c, want)
    pre = ch["key"]
    if not on or client is None or client.describe(f"{pre}level") is None:
        return
    if imgui.begin_table(f"##media.{c}.key", 2, imgui.TableFlags_.sizing_stretch_same):
        for left, ll, right, rl in KEY_ROWS:
            imgui.table_next_column()
            panel.half(pre + left, ll)
            imgui.table_next_column()
            if right is not None:
                panel.half(pre + right, rl)
        imgui.end_table()
    panel._check(pre + "keep", "keep colour")
    imgui.same_line()
    panel._check(pre + "invert", "invert")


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
