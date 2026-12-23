"""The playlist: choose one, play it, and write one. A playlist is the meta
controller's, so it is not in the side pane: a
**playlist** chip on GRAPH's patch card (save and its rail; open · new · playlist;
`ui_graph._patch_block`), lit while one plays, its hover saying where it has got to
(`where`), opens these controls in a popup under it (`popup`), `WIDTH` wide.

Top to bottom: the file to play (or a new one by name), play and stop, back and on (the
fade's seconds are the patch card's own, beside its fade), a line saying where it has got
to, then the entries, each one row `ROW_H` tall (a trackpad's target): its place and name,
its dwell and a × to take it out. The entries are a list of their own that scrolls, as tall as the screen leaves under the
popup, so a long list never runs off its edge;
the entry on air is scrolled into view as the popup opens and each time it changes. Under
them, always in view, a list to add another from. An edit is
written to the file when it is done, so a dwell typed over writes one file and not one per
key, and `Playing` reads the file before each load anyway.

The page reaches the playlist through the panel's client (`ui_client`) alone: what it
shows is `PanelClient.playlist`, read once a frame, and every edit is a playlist verb
(`surface.playlists`: choose, create, append, remove, dwell, play_at_launch), landed in the
next scene-setter slot; play, stop, back and on are the list's own params, pressed as any
button is.

The library's folders are listed only with a list open, and on the poll's cadence
(`ui_loadable.names`), so an open list globs no Drive folder a frame on the machine driving
the room. Nothing here is on an undo stack, so ⌘Z over the popup takes nothing back and
says so (`Panel.in_meta_section`: the popup sets `UNDER` as the section under
the mouse).

Ids for `tests/ui_driver.py`: ``graph.playlist`` (the chip), ``playlist.pick``,
``playlist.name``, ``playlist.new``, ``chip.playlist.play``, ``playlist.next``,
``playlist.prev``, ``playlist.add``, ``playlist.dwell.<n>``, ``playlist.out.<n>``.
"""

from __future__ import annotations

from typing import Any

from imgui_bundle import imgui

from . import ui, ui_client, ui_loadable, ui_media
from .libraryspec import LOADABLE, PLAYLISTS
from .surface import Command, Reply
from .surface.playlists import PLAYLIST

STATE = "_playlist_ui"    # on the panel: the name typed for a new one
POPUP = "graph.playlist.popup"
UNDER = "playlist"        # what `ui_pane.where` says while the mouse is over the popup
WIDTH = 340.0             # px: the popup's width (its height is what it holds)
NAME_MAX = 18             # chars of a list's name the chip shows before eliding
ROW_H = 34.0              # px: an entry's row, its dwell field and its ×: a trackpad's target
DWELL_W = 72.0            # px: an entry's dwell field
OUT_W = 34.0              # px: an entry's ×, square on its row
MIN_ROWS = 3              # the entries' list is never shorter than this many rows
EDGE = 8.0                # px kept between the popup's foot and the screen's
TIP = ("The playlist, for unattended runs: a new look every few minutes, loaded off air and "
       "faded on. Choose a list, play or stop it, edit its looks and dwells")


def _state(panel) -> dict:
    return panel.__dict__.setdefault(STATE, {"name": ""})


def _read(panel) -> dict[str, Any] | None:
    """The list as the engine says it (`PanelClient.playlist`); None: none here."""
    client = ui_client.of(panel)
    return client.playlist() if client is not None else None


def _send(panel, verb: str, args: dict[str, Any], label: str, then=None) -> None:
    """Playlist verb `verb` through the panel's client; once it has landed, the
    lists are read again and `then` is handed the reply."""
    client = ui_client.of(panel)
    if client is None:
        return

    def heard(reply: Reply) -> None:
        ui_loadable.invalidate(panel, PLAYLISTS)
        if then is not None:
            then(reply)
    client.send(Command(verb, PLAYLIST, args), label=f"playlist: {label}", heard=heard)


def where(s: dict[str, Any] | None) -> str:
    """The section's line, and the folded header's: where the list has got to.
    `s` is the list as the engine says it (`surface.playlists.state`)."""
    if s is None or s["name"] is None:
        return ""
    name, n, left = s["name"], len(s["entries"]), s["left"]
    if s["on"] and s["lost"]:
        return (f"{name}: nothing will play now, and what is on air stays"
                + (f" · trying again in {ui_media._mmss(left)}" if left is not None else ""))
    if not s["on"]:
        return f"{name}: stopped · {n} {'entry' if n == 1 else 'entries'}"
    at = s["at"]
    if at is None or at >= n:
        return f"{name}: " + (f"next in {ui_media._mmss(left)}" if left is not None else "starting")
    return (f"{name}: {at + 1} of {n}, {s['entries'][at]['loadable']}"
            + (f" · next in {ui_media._mmss(left)}" if left is not None else " · next now"))


def _pick(panel, s: dict[str, Any]) -> None:
    imgui.set_next_item_width(-1)
    if imgui.begin_combo("##playlist.pick", s["name"] if s["name"] is not None else "choose a list"):
        for name in ui_loadable.names(panel, PLAYLISTS):
            if imgui.selectable(name, s["name"] is not None and name == s["name"])[0]:
                _send(panel, "choose", {"name": name}, f"choose {name}")
        imgui.end_combo()
    st = _state(panel)
    imgui.set_next_item_width(max(60.0, imgui.get_content_region_avail().x - ui.chip_w("new") - 8))
    _, st["name"] = ui.input_text_with_hint("##playlist.name", "a new list's name", st["name"])
    ui.beside(ui.chip_w("new"))
    if ui.chip("new##playlist.new") and st["name"].strip():
        _new(panel, st)


def _new(panel, st: dict) -> None:
    """A new, empty list by the name typed, opened once written; the field is
    cleared then. A name that resolves to a list there is (`Cart!` is `cart`)
    is refused and said by the playlist: writing it would empty that list."""
    name = st["name"].strip()

    def written(reply: Reply) -> None:
        if reply.ok:
            st["name"] = ""
    _send(panel, "create", {"name": name}, f"new list {name}", written)


def _transport(panel, s: dict[str, Any]) -> None:
    on = s["on"]
    panel._lit_button("playlist.play", "stop" if on else "play", on)
    for pid, label in (("playlist.prev", "back"), ("playlist.next", "on")):
        ui.beside(ui.chip_w(label))
        panel._button(pid, label, small=True)
    at_launch = s["at_launch"]
    if ui.checkbox("start this list at launch##playlist.at_launch", at_launch)[0] and s["key"]:
        _send(panel, "play_at_launch", {"on": not at_launch},
              "start at launch" if not at_launch else "start nothing at launch")
    if imgui.is_item_hovered():
        ui.tooltip("A cart: when the app opens, this list plays by itself. Kept by this Mac's meta controller.")


def _room(rows: int) -> float:
    """The entries' height: all `rows` where they fit, else what is left of the screen
    under them, less the add list and the popup's edge, never under `MIN_ROWS` rows."""
    pitch = ROW_H + imgui.get_style().item_spacing.y
    under = imgui.get_frame_height_with_spacing() + 2 * imgui.get_style().window_padding.y + EDGE
    left = imgui.get_io().display_size.y - imgui.get_cursor_screen_pos().y - under
    return max(min(rows, MIN_ROWS) * pitch, min(rows * pitch, left))


def _row(s: dict[str, Any], i: int, entry: dict[str, Any], name_w: float):
    """One entry on one row, `ROW_H` tall: its place and name, its dwell, its ×. The edit
    it asks for, as (verb, args, label), or None."""
    act = None
    loadable = entry["loadable"]
    playing = s["on"] and i == s["at"]
    words = f"{'▸' if playing else ' '} {i + 1}  {loadable}"
    imgui.align_text_to_frame_padding()
    imgui.push_style_color(imgui.Col_.text, ui.TEXT if playing else ui.DIM)
    imgui.text(ui.fit_text(words, name_w))
    imgui.pop_style_color()
    if imgui.is_item_hovered():
        ui.tooltip(loadable)
    imgui.same_line(name_w + imgui.get_style().item_spacing.x)
    imgui.set_next_item_width(DWELL_W)
    _, dwell = imgui.input_float(f"##playlist.dwell.{i}", entry["dwell_s"], 0.0, 0.0, "%.0f s")
    if imgui.is_item_deactivated_after_edit():
        act = ("dwell", {"at": i, "name": loadable, "value": float(dwell)},
               f"{loadable} for {dwell:g} s")
    elif imgui.is_item_hovered():
        ui.tooltip("Seconds from this look's fade to the next one's.")
    imgui.same_line()
    if ui.chip(f"×##playlist.out.{i}", imgui.ImVec2(OUT_W, ROW_H)):
        act = ("remove", {"at": i, "name": loadable}, f"take out {loadable}")
    return act


def _entries(panel, s: dict[str, Any]) -> None:
    """The entries in a list of their own that scrolls: as tall as the screen
    leaves, so forty never run off its edge, with the add list under it. The entry on
    air is scrolled to the list's middle when the popup opens and each time it changes,
    and the hand's scroll is left alone between."""
    entries, st = s["entries"], _state(panel)
    act = None           # one edit a frame, once the rows are drawn: it changes the list
    pad_y = max(imgui.get_style().frame_padding.y, (ROW_H - imgui.get_font_size()) / 2)
    imgui.begin_child("##playlist.entries", imgui.ImVec2(0, _room(len(entries))))
    imgui.push_style_var(imgui.StyleVar_.frame_padding,
                         imgui.ImVec2(imgui.get_style().frame_padding.x, pad_y))
    name_w = max(0.0, imgui.get_content_region_avail().x - DWELL_W - OUT_W
                 - 2 * imgui.get_style().item_spacing.x)
    on_air = s["at"] if s["on"] else None
    for i, entry in enumerate(entries):
        imgui.push_id(i)
        act = _row(s, i, entry, name_w) or act
        if i == on_air and st.get("seen") != on_air:
            imgui.set_scroll_here_y(0.5)            # the look on air, into view
            st["seen"] = on_air
        imgui.pop_id()
    imgui.pop_style_var()
    at, size = imgui.get_window_pos(), imgui.get_window_size()
    st["rect"] = (at.x, at.y, at.x + size.x, at.y + size.y)    # (for the tests)
    imgui.end_child()
    imgui.set_next_item_width(-1)
    if imgui.begin_combo("##playlist.add", "add a look"):
        for name in ui_loadable.names(panel, LOADABLE):
            if imgui.selectable(name, False)[0]:
                act = ("append", {"name": name}, f"add {name}")
        imgui.end_combo()
    if act is not None:
        _send(panel, *act)


def page(panel, dt: float = 0.0) -> None:
    """The section's body."""
    s = _read(panel)
    if s is None:
        imgui.text_disabled("no playlist here")
        return
    _pick(panel, s)
    if s["name"] is None:
        return
    _transport(panel, s)
    imgui.text_wrapped(where(s))
    imgui.spacing()
    _entries(panel, s)


def label(panel) -> str | None:
    """The patch card's chip: "playlist", or "playlist: <name>" once one is chosen;
    None: there is no playlist here."""
    s = _read(panel)
    if s is None:
        return None
    name = s["name"]
    if name is None:
        return "playlist"
    name = name if len(name) <= NAME_MAX else name[:NAME_MAX - 1] + "…"
    return f"playlist: {name}"


SHORT = "playlist"       # the chip's words where its card has no room for the list's name


def chip(panel, st: dict, words: str | None = None) -> None:
    """The **playlist** chip on GRAPH's patch card and its popup (`popup`). Lit while a list
    plays; the hover says where it has got to. `st`: GRAPH's state, where ⌘Z reads what
    is under the mouse (``pane_under``). Nothing with no playlist here (a test's panel)."""
    s = _read(panel)
    if s is None:
        return
    if ui.lit_chip(f"{words or label(panel)}##graph.playlist", s["on"]):
        imgui.open_popup(POPUP)
    under = imgui.ImVec2(imgui.get_item_rect_min().x, imgui.get_item_rect_max().y + 4)
    if imgui.is_item_hovered():
        said = where(s)
        ui.tooltip(f"{said}\n\n{TIP}" if said else TIP)
    popup(panel, st, under)


def popup(panel, st: dict, at=None) -> None:
    """The playlist's controls (`page`), in a popup `WIDTH` wide, its corner at `at`
    (under the chip) as it opens, so it never covers the row it came from."""
    if at is not None:
        imgui.set_next_window_pos(at, imgui.Cond_.appearing)
    imgui.set_next_window_size(imgui.ImVec2(WIDTH, 0))
    if not imgui.begin_popup(POPUP):
        return
    if imgui.is_window_appearing():
        _state(panel)["seen"] = None    # the look on air, scrolled to as it opens
    ui._micro("playlist")
    page(panel)
    at, size = imgui.get_window_pos(), imgui.get_window_size()
    st["playlist_rect"] = (at.x, at.y, at.x + size.x, at.y + size.y)    # (for the tests)
    st["playlist_entries_rect"] = _state(panel).get("rect")
    if imgui.is_window_hovered(imgui.HoveredFlags_.child_windows
                               | imgui.HoveredFlags_.allow_when_blocked_by_popup):
        st["pane_under"] = UNDER        # ⌘Z here takes nothing back
    imgui.end_popup()
