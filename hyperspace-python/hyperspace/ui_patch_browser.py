"""The patch browser: the library's loadable patches as a grid of pictures.

It is the last thing in the pane's **patches** section (`ui_loadable.page`),
beside **open** on GRAPH's patch card (`ui_browse`), which stays the Mac's own
file dialog:

  library › party   12 patches  retake  finder  trash     where it is, what is there
  ┌──┬──┐ ┌──────┐
  │  │  │ │      │    a tile a folder directly inside (four of its patches'
  ├──┼──┤ │      │    thumbnails), then a tile a patch: its thumbnail, 16:9
  └──┴──┘ └──────┘
   deep 4   WAKE       and under each its name

**A click on a tile loads that patch onto the deck off air**, by the verb the
dialog's pick sends (`ui_browse.load_named`: the library's ``load`` with
``off_air``, the pads' road), so nothing on air changes and the fade takes it
on air. The thumbnail of the patch the panel's deck holds is outlined red.

**The grid is one place in the library's folders**, the top at first. Its
first tiles are the folders directly inside that place: each shows the
thumbnails of the first four patches it holds, a two by two for four and
fewer, larger cells for fewer (`cells`), and under
them Lucide's folder, the folder's name and how many patches are in it and
under it; a click goes down into it. After them is every patch in the place
and in the folders under it, so folders and patches are one grid. The line
above is the way back up, a link a folder passed.

**Search and keys.** Under that line is a search field. Words in it leave
the tiles that answer them, the best first (`found`: a ranked subsequence
match, so a few letters in order are enough), of the patches here and of
every folder under here. While the field is typed in, the arrow keys move a
selection through the grid (`stepped`; the grid scrolls to it), Enter loads
the selected patch or opens the selected folder (the selection on its first
tile), Esc clears the words, and with no words Backspace, or ↑ from the
first row, goes up a folder, the selection on the folder left. `/`, bare, puts the keyboard in the
field. A place's search is its own: going into a folder starts an empty one.

**One scroll.** Where the pane has room for `ROWS_MIN` rows the grid takes
all the height left and scrolls by itself, and the section around it does
not; where it has not, the grid is laid out whole in the section and the
section scrolls. No wheel ever has two things to move.

A thumbnail is a picture by name (`PanelClient.picture`, kind ``patch``): the
grid draws what the renderer has and asks each frame for every picture it
shows or soon may (`ask_pictures`): an ask is what holds a picture where the
panel reads the engine's from a process of its own (`media.remote.Pictures`),
and where it holds the renderer's, one already made costs the ask nothing.
Nothing here reads a file or makes a GL object. Only
the rows in view are drawn. The grid asks for the tiles in view first (a
folder's four with them), then
for `AHEAD` screens of rows below and above them, so a scroll at reading
speed arrives at pictures already made. A picture that arrives while its
tile is on screen fades in over `FADE_S`; one made before its tile came into
view is simply there. It fills its box, cropped to it, its corners rounded.
A patch with no thumbnail, or one whose thumbnail will not decode, shows a
dark box.

**retake**, Lucide's switch-camera on a square chip with its words in its
hover, sends the library's ``retake``: the thumbnail of the patch the
panel's deck holds is taken again from that deck's picture as it is now; the
patch's file is not written. Disabled while that patch has no file. After it,
while the trash holds something, is the trash's chip (`ui_loadable.trash_chip`).
Between them **show in Finder** (Lucide's open folder) opens the folder the
grid is in, in the Mac's Finder (`ui_browse.reveal`), and, while a spawnable
patch is saved, their chip opens their list (`ui_loadable.groups_chip`).

Everything here reaches the library through the panel's client: the patches'
names and the folders on the poll cadence (`ui_loadable.names`,
`PanelClient.folders`), the deck's patch off the strip's read.

**The start screen** (`start`) is the patches as cards over the whole panel, once,
at a launch on a Mac whose launch opens the start screen
(`Panel.start_screen`, the SYSTEM section's "a launch opens"): this Mac's recent patches, the newest first
(`PanelClient.recent`, asked once), `START_SHOWN` at most, `START_COLS` a
row. A card (`_card`) is a rounded ground a step above the screen's, lighter
under the pointer: a head with Lucide's shapes in the one red and the
patch's name, and under it its thumbnail, 16:9, inset and rounded. The
arrow keys move a selection through the cards (`stepped`), ringed, on the
newest at first. Enter, or a click on one, opens it on the panel's deck (``load``
with ``air``: at a launch that deck is the one on air) and closes the
screen; Esc, the x at its top right (``##start.close``, `ui.close_chip`) or a
click beside it closes it and leaves the launch's patch.
With no patch in the library it never opens.

Ids: a patch's tile is ``##browse.<its listed name>``, a folder's
``##browse.in.<folder>``, a step of the way back ``##browse.up.<folder>``
(``browse.up.``: the top), the retake chip ``##browse.retake``, show in
Finder ``##browse.reveal``; a start screen's tile ``##start.<its listed name>``.
"""

from __future__ import annotations

import math

from imgui_bundle import imgui

from . import ui, ui_browse, ui_client, ui_kit, ui_loadable, ui_media
from .libraryspec import LOADABLE
from .surface import Command

TILE_MIN = 104.0        # px: a tile's least width; the pane's narrowest fits two
TILE_MAX = 160.0        # px: its most, a thumbnail's texels one to one on a 2× display
ROWS_MIN = 2            # rows the grid needs in view to scroll by itself
AHEAD = 1.5             # screens of rows past the view, each way, whose thumbnails are asked for
FADE_S = 0.14           # seconds a thumbnail that arrives on screen takes to fade in
NAME_GAP = 4.0          # px between a thumbnail and its name
FOLDER_ICON = 0.85      # a folder's icon, of a text line
FOLDER_GAP = 5.0        # px between a folder's icon, its name and its count
FOLDER_PICS = 4         # the patches a folder's tile shows, as a two by two
FOLDER_SEAM = 2.0       # px between them
TOP = ""                # the place that is the whole library
TOP_WORD = "library"
REVEAL = "show in Finder"
REVEAL_TIP = "Show this folder in Finder"
RETAKE = "retake"
RETAKE_TIP = ("Retake: take this deck's patch's thumbnail again, from the deck's picture as it is "
              "now. The patch is not saved.")
NO_FILE_TIP = "This patch has no file yet: save it, and its thumbnail is taken with it."
EMPTY = "no patches here yet: duplicate saves one"
SEARCH_ID = "##browse.search"
SEARCH_KEY = "/"
FIRST = "\0"            # `_state`'s ``land``: the first tile, not a folder's
FOCUS_RING = 3.0        # px a focused field's ring reaches past its frame
NO_MATCH = "nothing here matches"
PATH_WEIGHT = 0.6       # a match in a patch's folders, beside one in its own name
SEARCH_TIP = ("Search the patches and folders here by name; a few letters in order are enough "
              "(drf finds dragonfly). The arrow keys move through the grid, Enter loads the "
              "patch or opens the folder, Esc clears; with an empty search, Backspace or Up "
              "from the first row goes up a folder. / starts a search from anywhere on the panel.")
OFF_AIR_TIP = "click: it loads on the deck off air"
START = "##start"       # the start screen's popup
START_SHOWN = 6         # the recent patches it shows, at most
START_COLS = 3          # …this many a row, where the window has the room
CARD_W = 248.0          # px: a card's width, at most
CARD_PAD = 8.0          # px: from a card's edge to its head and its picture
CARD_HEAD = 30.0        # px: a card's head, its icon and name
CARD_ICON = 16.0        # px: the head's icon
CARD_R = 12.0           # px: a card's corners
CARD_GAP = 12.0         # px between cards
START_EDGE = 48.0       # px the screen keeps from the window's edges
START_HEAD = "recent patches"
START_HEAD_PX = 22.0    # px: its title's face, over the cards' names at the panel's own size
START_TIP = "click: it opens on this deck"
ARROWS = ((imgui.Key.left_arrow, -1, 0), (imgui.Key.right_arrow, 1, 0),
          (imgui.Key.up_arrow, 0, -1), (imgui.Key.down_arrow, 0, 1))


def _state(panel) -> dict:
    st = getattr(panel, "_patch_browser", None)
    if st is None:
        st = panel._patch_browser = {"folder": TOP, "folders": None, "shown": None}
    st.setdefault("waited", set())      # tiles drawn as a dark box, their picture not made yet
    st.setdefault("fading", {})         # tile → when its picture arrived on screen
    return st


def folders(panel) -> list[str]:
    """The library's folders as the client reads them (`PanelClient.folders`),
    on the listings' poll cadence; a read refused keeps the last."""
    st = _state(panel)
    now = imgui.get_time()
    hit = st["folders"]
    if hit is None or now - hit[0] >= ui_loadable.LIST_POLL:
        client = ui_client.of(panel)
        got = client.folders() if client is not None else None
        if got is None:
            if hit is None:
                return []                       # its first answer on its way: asked again next frame
            got = hit[1]
        st["folders"] = hit = (now, got)
    return hit[1]


def folder_of(name: str) -> str:
    """The folder a listed patch name is in (``party/deep/C`` → ``party/deep``); "" at the top."""
    return name.rpartition("/")[0]


def inside(folder: str, place: str) -> bool:
    """Is `folder` the place `place` or under it? Everything is under `TOP`."""
    return place == TOP or folder == place or folder.startswith(place + "/")


def shown(panel) -> list[str]:
    """The patches the grid shows: those in the chosen folder and under it.
    Worked out again only when the listing or the choice moves, never once
    a frame."""
    st = _state(panel)
    names = ui_loadable.names(panel, LOADABLE)
    key = (id(names), len(names), st["folder"])
    hit = st["shown"]
    if hit is None or hit[0] != key:
        place = st["folder"]
        st["shown"] = hit = (key, [n for n in names if inside(folder_of(n), place)])
    return hit[1]


def held(names: list[str], folder: str) -> list[str]:
    """Those of the patches `names` that are in `folder` or under it."""
    return [n for n in names if inside(folder_of(n), folder)]


def grid_columns() -> tuple[int, float]:
    """The grid's columns in the room left on this line (`columns`), less
    the room its scrollbar takes whether or not it shows one, so the folders
    over the tiles and the tiles stand on the same columns."""
    style = imgui.get_style()
    return columns(imgui.get_content_region_avail().x - style.scrollbar_size,
                   style.item_spacing.x)


def retake(panel) -> bool:
    """Send ``retake`` for the panel's deck's patch; False when it was not queued."""
    return ui_loadable._send(panel, Command("retake", LOADABLE), "retake thumbnail")


def draw(panel) -> None:
    """The browser, top to bottom (the module docstring)."""
    st = _state(panel)
    kept = folders(panel)
    if st["folder"] not in (TOP, *kept):            # its folder went: the top again
        st["folder"] = TOP
    names = shown(panel)
    place = st["folder"]
    if st.get("searched") != place:                 # another place: a search of its own
        st["searched"], st["query"], st["sel"] = place, "", None
    query = st.get("query", "")
    if query:
        all_ = found(panel, query, names, [f for f in kept if f != place and inside(f, place)])
    else:
        all_ = tiles(panel, [f for f in kept if folder_of(f) == place], names)
    land = st.pop("land", None)         # where the keys left a place: the selection, here
    if land is not None and all_:
        at = [k for k, (f, _h) in enumerate(all_) if f == land]
        st["sel"], st["seek"] = (at[0] if at else 0), True
    _where(panel, st, sum(1 for f, _h in all_ if not f))
    _search(panel, st, all_)
    _grid(panel, all_)


def _where(panel, st: dict, n: int) -> None:
    """The line over the grid: the way back up as links, the place as text;
    at the right the count, where the line has room for it, retake, show in
    Finder, the spawnable patches' chip while one is saved, and the trash's
    while the trash holds something."""
    place = st["folder"]
    y = imgui.get_cursor_pos_y()
    drop = (imgui.get_frame_height() - imgui.get_text_line_height()) / 2
    imgui.set_cursor_pos_y(y + drop)                # its words on the chip's centre line
    steps = place.split("/") if place else []
    if not steps:
        imgui.text(TOP_WORD)
    for k, leaf in enumerate(steps):
        up = "/".join(steps[:k])
        if k:
            imgui.same_line(0, 2.0 + ui.CRUMB_PAD)
        if ui.crumb(f"{steps[k - 1] if k else TOP_WORD}##browse.up.{up}"):
            st["folder"] = up
        if k < len(steps) - 1:
            imgui.same_line(0, 2.0)
            ui._line_icon("chevron_right", 0.7, ui.DIM)
        else:
            ui.crumb_tail(leaf)
    chip = f"{RETAKE}##browse.retake"
    count = f"{n} patch{'' if n == 1 else 'es'}"
    gap = imgui.get_style().item_spacing.x
    cw = ui._micro_width(count)
    tw = ui_loadable.trash_chip_w(panel)
    reveal = f"{REVEAL}##browse.reveal"
    gw = ui_loadable.groups_chip_w(panel)
    chips = (ui.icon_chip_w(chip) + gap + ui.icon_chip_w(reveal) + (gap + gw if gw else 0.0)
             + (gap + tw if tw else 0.0))
    if ui.fits_beside(cw + gap + chips):
        ui.flush_right(cw + gap + chips)
        ui._micro(count, ui.FAINT)
        imgui.same_line()
        imgui.set_cursor_pos_y(y)
    elif ui.fits_beside(chips):
        ui.flush_right(chips)
        imgui.set_cursor_pos_y(y)
    _retake_chip(panel, chip)
    imgui.same_line()
    imgui.set_cursor_pos_y(y)
    if ui.icon_chip(reveal, "folder_open"):
        ui_browse.reveal(panel, place)
    if imgui.is_item_hovered():
        ui.tooltip(REVEAL_TIP)
    if gw:
        imgui.same_line()
        imgui.set_cursor_pos_y(y)
        ui_loadable.groups_chip(panel)
    if tw:
        imgui.same_line()
        imgui.set_cursor_pos_y(y)
        ui_loadable.trash_chip(panel)


def columns(avail: float, gap: float) -> tuple[int, float]:
    """How many tiles a row of `avail` px holds with `gap` between them, and
    each one's width: as many of `TILE_MIN` as fit, grown to share the row,
    none wider than `TILE_MAX` or than the row."""
    cols = max(1, int((avail + gap) // (TILE_MIN + gap)))
    w = (avail - gap * (cols - 1)) / cols
    return cols, max(1.0, min(w, TILE_MAX))


def tile_h(w: float) -> float:
    """A tile `w` wide: its 16:9 thumbnail, then its name's line."""
    return w * 9 / 16 + NAME_GAP + ui.FONT_BASE + NAME_GAP


Tile = tuple[str, list[str]]    # a folder and the patches it holds, or "" and the one patch


def tiles(panel, inner: list[str], names: list[str]) -> list[Tile]:
    """The grid's tiles in order: the folders `inner`, each with the patches
    it holds, then the patches `names`. Worked out again only when the
    patches shown or the folders move."""
    st = _state(panel)
    key = (id(names), len(names), tuple(inner))
    hit = st.get("tiles")
    if hit is None or hit[0] != key:
        st["tiles"] = hit = (key, [*((f, held(names, f)) for f in inner),
                                   *(("", [n]) for n in names)])
    return hit[1]


def match(name: str, query: str) -> float:
    """How well the patch or folder `name` (``party/deep/moo``) answers
    `query`, 0 for not at all: a ranked subsequence match
    (`dkit.comp_command.command_score`) on its own name, and, for less, on
    its folders with it."""
    from .dkit.comp_command import command_score
    return max(command_score(name.rpartition("/")[2], query),
               PATH_WEIGHT * command_score(name.replace("/", " "), query))


def found(panel, query: str, names: list[str], under: list[str]) -> list[Tile]:
    """The tiles that answer `query`, the best first: of the patches `names`
    and the folders `under` (every one under the place, not only those
    directly in it). Worked out again only when the query, the patches or
    the folders move."""
    st = _state(panel)
    key = (query, id(names), len(names), tuple(under))
    hit = st.get("found")
    if hit is None or hit[0] != key:
        scored = [(match(f, query), (f, held(names, f))) for f in under]
        scored += [(match(n, query), ("", [n])) for n in names]
        scored = [s for s in scored if s[0] > 0.0]
        scored.sort(key=lambda s: -s[0])            # stable: ties keep the listing's order
        st["found"] = hit = (key, [t for _s, t in scored])
    return hit[1]


def stepped(sel: int | None, n: int, cols: int, dx: int, dy: int) -> int | None:
    """Where the selection goes from tile `sel` of `n`, `cols` a row, on an
    arrow: a tile left or right (on to the next row at a row's end), a row
    up or down (the last tile where the row below is short of it). From no
    selection, the first tile. None with no tiles."""
    if n <= 0:
        return None
    if sel is None:
        return 0
    to = sel + dx + dy * cols
    if dy > 0 and to >= n and sel // cols < (n - 1) // cols:
        to = n - 1
    return to if 0 <= to < n else sel


def _search(panel, st: dict, all_: list[Tile]) -> None:
    """The search field over the grid, and the keys it hears while it is
    typed in: the arrows move the selection through the tiles `all_`, Enter
    opens the selected one, Esc clears the words, Backspace on none goes up
    a folder. `SEARCH_KEY`, bare, puts the keyboard in it."""
    from . import ui_graph  # (late: it imports ui_routing, which imports ui_loadable)

    if ui_graph._bare(imgui.Key.slash, panel, SEARCH_KEY):
        st["focus"] = True
    if st.pop("focus", False):
        imgui.set_keyboard_focus_here()
    place = st["folder"]
    was = st.get("query", "")

    def pin(data) -> int:               # ← →: the grid's, so the caret stays at the end
        if st.get("sel") is not None and any(imgui.is_key_pressed(k) for k, dx, _dy in ARROWS
                                             if dx):
            data.cursor_pos = data.buf_text_len
            data.clear_selection()
        return 0

    # the field's focus ring is drawn outside its frame: room for it inside the pane's clip
    imgui.set_cursor_pos_x(imgui.get_cursor_pos_x() + FOCUS_RING)
    imgui.set_next_item_width(imgui.get_content_region_avail().x - FOCUS_RING)
    F = imgui.InputTextFlags_
    entered, query = ui.input_text_with_hint(
        SEARCH_ID, f"search {place.rpartition('/')[2] or TOP_WORD}    {SEARCH_KEY}", was,
        F.enter_returns_true | F.escape_clears_all | F.callback_always, pin)
    typing = imgui.is_item_active()
    if imgui.is_item_hovered() and not typing:
        ui.tooltip(SEARCH_TIP)
    if query != was:
        st["query"], st["sel"] = query, (0 if query else None)
        st["seek"] = True
        return                          # the tiles are the old words': nothing to open yet
    n = len(all_)
    if st.get("sel") is not None and st["sel"] >= n:
        st["sel"] = n - 1 if n else None
    if entered:
        st["focus"] = True              # Enter lets the field go: it takes the keyboard back
        sel = st.get("sel")
        if sel is not None:
            folder, held_ = all_[sel]
            if folder:
                st["folder"], st["land"] = folder, FIRST
            else:
                ui_browse.load_named(panel, held_[0])
        return
    if not typing:
        return
    cols = grid_columns()[0]
    sel = st.get("sel")
    top = sel is not None and sel < cols            # ↑ from the first row leaves the folder
    if not was and place and (imgui.is_key_pressed(imgui.Key.backspace, False)
                              or (top and imgui.is_key_pressed(imgui.Key.up_arrow, False))):
        st["folder"], st["land"] = folder_of(place), place
        st["focus"] = True
        return
    for key, dx, dy in ARROWS:
        if imgui.is_key_pressed(key, True):
            st["sel"] = stepped(st.get("sel"), n, cols, dx, dy)
            st["seek"] = True
            if dy and imgui.get_io().config_flags & imgui.ConfigFlags_.nav_enable_keyboard:
                st["focus"] = True      # imgui's own ↑ ↓ leave the field: it takes them back


def _seek(st: dict, cols: int, row_h: float) -> None:
    """Scroll the window the grid is in so the selected tile's row shows,
    once after the selection moved; called where the grid's first row is."""
    sel = st.get("sel")
    if not st.pop("seek", False) or sel is None:
        return
    top = imgui.get_cursor_pos_y() + (sel // cols) * row_h
    at, view = imgui.get_scroll_y(), imgui.get_window_height()
    if top < at:
        imgui.set_scroll_y(top - imgui.get_style().window_padding.y)
    elif top + row_h > at + view:
        imgui.set_scroll_y(top + row_h - view)


def _grid(panel, all_: list[Tile]) -> None:
    st = _state(panel)
    if not all_:
        imgui.text_disabled(f"{NO_MATCH} {st['query']!r}" if st.get("query") else EMPTY)
        return
    style = imgui.get_style()
    gap = style.item_spacing
    # the height the section still shows under here, wherever it is scrolled to
    room = math.floor(imgui.get_window_height() - imgui.get_cursor_pos_y()
                      - style.window_padding.y)
    cols, w = grid_columns()
    own = room >= ROWS_MIN * (tile_h(w) + gap.y)    # it scrolls by itself, else the section does
    rows = math.ceil(len(all_) / cols)
    h = tile_h(w)
    said = ui_loadable._loaded(panel)
    current = said["current"] if said is not None and not said["unsaved"] else None
    wants: list[str] = []
    first, last = rows, 0               # the rows drawn
    sel = st.get("sel")
    if not own or imgui.begin_child("##browse.grid", imgui.ImVec2(0, room)):
        _seek(st, cols, h + gap.y)
        clip = imgui.ListClipper()      # only the rows in view are drawn
        clip.begin(rows, h + gap.y)
        while clip.step():
            first, last = min(first, clip.display_start), max(last, clip.display_end)
            for row in range(clip.display_start, clip.display_end):
                for k, (folder, held_) in enumerate(all_[row * cols:(row + 1) * cols]):
                    if k:
                        imgui.same_line()
                    if folder:
                        _folder_tile(panel, folder, held_, w, h, wants)
                    elif _tile(panel, held_[0], w, h, held_[0] == current, wants):
                        ui_browse.load_named(panel, held_[0])
                    if row * cols + k == sel:       # the keys' tile: a ring round its picture
                        a = imgui.get_item_rect_min()
                        imgui.get_window_draw_list().add_rect(      # inside it: the grid clips
                            imgui.ImVec2(a.x + 1, a.y + 1),
                            imgui.ImVec2(a.x + w - 1, a.y + w * 9 / 16 - 1),
                            ui.u32(ui.TEXT), ui.ROUND, 2.0)
        clip.end()
    if own:
        imgui.end_child()
    client = ui_client.of(panel)
    if client is None or last <= first:
        return
    wants.extend(near(all_, cols, first, last))
    if wants:
        client.ask_pictures("patch", wants)


def near(all_: list[Tile], cols: int, first: int, last: int) -> list[str]:
    """The patches whose pictures the tiles just out of view show, rows
    `first` to `last` drawn: `AHEAD` screens of rows below, then as many
    above, the nearest row first."""
    reach = max(1, math.ceil((last - first) * AHEAD))
    rows = [*range(last, last + reach), *range(first - 1, first - 1 - reach, -1)]
    return [n for row in rows if row >= 0 for _f, held_ in all_[row * cols:(row + 1) * cols]
            for n in held_[:FOLDER_PICS]]


def cells(n: int) -> list[tuple[float, float, float, float, int]]:
    """Where a folder's tile puts `n` pictures so they fill its box whole,
    each (x0, y0, x1, y1) as shares of the box and which of its corners are
    the box's own (`imgui.ImDrawFlags_`): one fills it; two are halves side
    by side; three a half and two quarters; four a two by two."""
    F = imgui.ImDrawFlags_
    tl, tr = int(F.round_corners_top_left), int(F.round_corners_top_right)
    bl, br = int(F.round_corners_bottom_left), int(F.round_corners_bottom_right)
    if n <= 0:
        return []
    if n == 1:
        return [(0.0, 0.0, 1.0, 1.0, tl | tr | bl | br)]
    if n == 2:
        return [(0.0, 0.0, 0.5, 1.0, tl | bl), (0.5, 0.0, 1.0, 1.0, tr | br)]
    if n == 3:
        return [(0.0, 0.0, 0.5, 1.0, tl | bl), (0.5, 0.0, 1.0, 0.5, tr), (0.5, 0.5, 1.0, 1.0, br)]
    return [(0.0, 0.0, 0.5, 0.5, tl), (0.5, 0.0, 1.0, 0.5, tr),
            (0.0, 0.5, 0.5, 1.0, bl), (0.5, 0.5, 1.0, 1.0, br)]


def _folder_tile(panel, folder: str, held_: list[str], w: float, h: float,
                 wants: list[str]) -> None:
    """One folder: the thumbnails of the first `FOLDER_PICS` patches it holds
    filling a patch tile's 16:9 box (`cells`: a two by two for four, fewer
    cells for fewer, so none is left dark; dark where a picture is not made
    yet; Lucide's folder, faint, in one that holds none), and under them Lucide's folder,
    its name and dim after it how many patches it holds. The box is
    outlined under the pointer, which is a hand. A click goes into it."""
    st = _state(panel)
    hit = imgui.invisible_button(f"##browse.in.{folder}", imgui.ImVec2(w, h))
    a = imgui.get_item_rect_min()
    dl = imgui.get_window_draw_list()
    hovered = imgui.is_item_hovered()
    p1 = imgui.ImVec2(a.x + w, a.y + w * 9 / 16)
    dl.add_rect_filled(a, p1, ui.u32(ui_media.DEAD), ui.ROUND)
    client = ui_client.of(panel)
    pics = held_[:FOLDER_PICS]
    for name, (x0, y0, x1, y1, corners) in zip(pics, cells(len(pics))):
        tex = client.picture("patch", name) if client is not None else None
        alpha = _arrived(st, name, tex is not None)
        wants.append(name)
        if tex is None:
            continue
        bw, bh = w + FOLDER_SEAM, p1.y - a.y + FOLDER_SEAM      # a cell and its seam
        c0 = imgui.ImVec2(a.x + x0 * bw, a.y + y0 * bh)
        c1 = imgui.ImVec2(a.x + x1 * bw - FOLDER_SEAM, a.y + y1 * bh - FOLDER_SEAM)
        ui_media._image_cover(dl, tex, c0, c1, ui.ROUND, alpha, corners)
    if not pics and ui_kit.ready():     # an empty folder: the folder itself, large and faint
        big = (p1.y - a.y) * 0.4
        ui_kit.mod("draw").icon(dl, "folder", (a.x + p1.x - big) / 2, (a.y + p1.y - big) / 2, big,
                                (ui.LINE.x, ui.LINE.y, ui.LINE.z, ui.LINE.w))
    if hovered:
        dl.add_rect(a, p1, ui.u32(ui.DIM), ui.ROUND)
    ink = ui.TEXT if hovered else ui.DIM
    line = imgui.get_text_line_height()
    g = line * FOLDER_ICON
    y = p1.y + NAME_GAP
    if ui_kit.ready():
        ui_kit.mod("draw").icon(dl, "folder", a.x, y + (line - g) / 2, g,
                                (ink.x, ink.y, ink.z, ink.w))
    imgui.push_font(ui._FONTS["ui"], ui.FONT_BASE)
    count = str(len(held_))
    x = a.x + g + FOLDER_GAP
    leaf = ui.fit_text(folder.rpartition("/")[2],
                       max(1.0, w - g - 2 * FOLDER_GAP - imgui.calc_text_size(count).x))
    dl.add_text(imgui.ImVec2(x, y), ui.u32(ink), leaf)
    dl.add_text(imgui.ImVec2(x + imgui.calc_text_size(leaf).x + FOLDER_GAP, y),
                ui.u32(ui.FAINT), count)
    imgui.pop_font()
    if hovered:
        imgui.set_mouse_cursor(imgui.MouseCursor_.hand)
        ui.tooltip(f"{folder}\n{count} patch{'' if count == '1' else 'es'}")
    if hit:
        st["folder"] = folder


def _tile(panel, name: str, w: float, h: float, current: bool, wants: list[str]) -> bool:
    """One patch: its thumbnail filling a 16:9 box the tile's width (the
    picture by name, kind ``patch``, its name asked for; a dark box until it
    is there), its name under it. The box is outlined under the
    pointer, and in red on the deck's patch. True when clicked: the grid
    then loads it off air."""
    hit = imgui.invisible_button(f"##browse.{name}", imgui.ImVec2(w, h))
    a = imgui.get_item_rect_min()
    dl = imgui.get_window_draw_list()
    hovered = imgui.is_item_hovered()
    p1 = imgui.ImVec2(a.x + w, a.y + w * 9 / 16)
    client = ui_client.of(panel)
    tex = client.picture("patch", name) if client is not None else None
    alpha = _arrived(_state(panel), name, tex is not None)
    if alpha < 1.0:
        dl.add_rect_filled(a, p1, ui.u32(ui_media.DEAD), ui.ROUND)
    wants.append(name)
    if tex is not None:
        ui_media._image_cover(dl, tex, a, p1, ui.ROUND, alpha)
    if current or hovered:
        dl.add_rect(a, p1, ui.u32(ui.RED if current else ui.DIM), ui.ROUND)
    leaf = name.rpartition("/")[2]
    imgui.push_font(ui._FONTS["ui"], ui.FONT_BASE)
    dl.add_text(imgui.ImVec2(a.x, p1.y + NAME_GAP),
                ui.u32(ui.TEXT if current or hovered else ui.DIM), ui.fit_text(leaf, w))
    imgui.pop_font()
    if hovered:
        ui.tooltip(f"{name}\n{OFF_AIR_TIP}" + ("\non this deck now" if current else ""))
    return hit


def card_h(w: float) -> float:
    """A card `w` wide: its head, then its 16:9 picture inset by `CARD_PAD`."""
    return CARD_HEAD + (w - 2 * CARD_PAD) * 9 / 16 + CARD_PAD


def _card(panel, name: str, w: float, wants: list[str], selected: bool,
          key: str = "start", tip: str = START_TIP) -> bool:
    """One patch as a card (the module docstring), its id ``##<key>.<name>``
    — the start screen's, and the command palette's recent patches
    (`ui_command`, ``command.card``); its name asked for, a dark box where its
    picture is not made; ringed while it is the keys' `selected`
    one; `tip` under its name in its hover. True when clicked."""
    hit = imgui.invisible_button(f"##{key}.{name}", imgui.ImVec2(w, card_h(w)))
    a, b = imgui.get_item_rect_min(), imgui.get_item_rect_max()
    dl = imgui.get_window_draw_list()
    hovered = imgui.is_item_hovered()
    dl.add_rect_filled(a, b, ui.u32(ui.CARD_TRACK if hovered else ui.CARD_EDGE), CARD_R)
    if selected:
        dl.add_rect(imgui.ImVec2(a.x + 1, a.y + 1), imgui.ImVec2(b.x - 1, b.y - 1),
                    ui.u32(ui.TEXT), CARD_R, 2.0)
    x = a.x + CARD_PAD + 2.0
    if ui_kit.ready():
        ui_kit.mod("draw").icon(dl, "shapes", x, a.y + (CARD_HEAD - CARD_ICON) / 2, CARD_ICON,
                                (ui.RED.x, ui.RED.y, ui.RED.z, ui.RED.w))
        x += CARD_ICON + CARD_PAD
    imgui.push_font(ui._FONTS["ui"], ui.FONT_BASE)
    leaf = ui.fit_text(name.rpartition("/")[2], max(1.0, b.x - CARD_PAD - x))
    dl.add_text(imgui.ImVec2(x, a.y + (CARD_HEAD - imgui.get_text_line_height()) / 2),
                ui.u32(ui.TEXT), leaf)
    imgui.pop_font()
    p0 = imgui.ImVec2(a.x + CARD_PAD, a.y + CARD_HEAD)
    p1 = imgui.ImVec2(b.x - CARD_PAD, b.y - CARD_PAD)
    client = ui_client.of(panel)
    tex = client.picture("patch", name) if client is not None else None
    alpha = _arrived(_state(panel), name, tex is not None)
    if alpha < 1.0:
        dl.add_rect_filled(p0, p1, ui.u32(ui_media.DEAD), ui.ROUND)
    wants.append(name)
    if tex is not None:
        ui_media._image_cover(dl, tex, p0, p1, ui.ROUND, alpha)
    if hovered:
        imgui.set_mouse_cursor(imgui.MouseCursor_.hand)
        ui.tooltip(f"{name}\n{tip}")
    return hit


def show_start(panel) -> None:
    """Put the start screen up, its cards asked afresh of the engine that answers now."""
    st = _state(panel)
    st.pop("start", None)
    st.pop("start_sel", None)
    panel.start_screen = True


def start(panel) -> None:
    """The start screen (the module docstring), while `Panel.start_screen`
    is up: a popup over the whole panel, drawn each frame until a tile, Esc
    or a click beside it closes it."""
    if not getattr(panel, "start_screen", False):
        return
    client = ui_client.of(panel)
    if client is None:
        return
    st = _state(panel)
    names = st.get("start")
    if names is None:                   # the launch's first frame: asked once it is answered
        got = client.recent()
        if got is None:
            return                      # its answer on its way to a panel in its own process
        names = st["start"] = got[:START_SHOWN]
        if names:
            imgui.open_popup(START)
    if not names:
        panel.start_screen = False
        return
    vp = imgui.get_main_viewport()
    pad = imgui.get_style().window_padding.x
    room = vp.size.x - 2 * (START_EDGE + pad)
    cols = max(1, min(START_COLS, len(names), int((room + CARD_GAP) // (CARD_W + CARD_GAP))))
    w = max(1.0, min(CARD_W, room))
    imgui.set_next_window_pos(vp.get_center(), imgui.Cond_.always, imgui.ImVec2(0.5, 0.5))
    imgui.set_next_window_size(imgui.ImVec2(cols * w + (cols - 1) * CARD_GAP + 2 * pad, 0))
    F = imgui.WindowFlags_
    opened, _ = imgui.begin_popup_modal(
        START, None, F.no_saved_settings | F.no_resize | F.no_move | F.no_title_bar)
    if not opened:                      # closed, by itself or by another popup
        panel.start_screen = False
        return
    y = imgui.get_cursor_pos_y()
    imgui.push_font(ui._FONTS["ui"], START_HEAD_PX)
    line = imgui.get_text_line_height()
    imgui.text(START_HEAD)
    imgui.pop_font()
    imgui.same_line()
    imgui.set_cursor_pos_y(y + (line - imgui.get_frame_height()) / 2)   # the x on its centre line
    closed = ui.close_chip("start")
    imgui.set_cursor_pos_y(y + line + CARD_GAP)
    wants: list[str] = []
    done = False
    sel = min(st.get("start_sel", 0), len(names) - 1)
    for key, dx, dy in ARROWS:
        if imgui.is_key_pressed(key, True):
            sel = stepped(sel, len(names), cols, dx, dy)
    st["start_sel"] = sel
    entered = (imgui.is_key_pressed(imgui.Key.enter, False)
               or imgui.is_key_pressed(imgui.Key.keypad_enter, False))
    imgui.push_style_var(imgui.StyleVar_.item_spacing, imgui.ImVec2(CARD_GAP, CARD_GAP))
    for k, name in enumerate(names):
        if k % cols:
            imgui.same_line()
        if _card(panel, name, w, wants, k == sel) or (entered and k == sel):
            ui_loadable._send(panel, Command("load", LOADABLE, {"name": name, "air": True}),
                              f"open {name}")
            done = True
    imgui.pop_style_var()
    beside = imgui.is_mouse_clicked(0) and not imgui.is_window_hovered(
        imgui.HoveredFlags_.root_and_child_windows
        | imgui.HoveredFlags_.allow_when_blocked_by_active_item)
    if done or beside or closed or imgui.is_key_pressed(imgui.Key.escape, False):
        panel.start_screen = False
        imgui.close_current_popup()
    imgui.end_popup()
    if wants:
        client.ask_pictures("patch", wants)


def _arrived(st: dict, name: str, made: bool) -> float:
    """How much of tile `name`'s picture shows, 0 to 1: nothing until it is
    made; then, where the tile was drawn waiting for it, a fade over
    `FADE_S`; all of it where it was made before the tile was first drawn."""
    waited, fading = st["waited"], st["fading"]
    if not made:
        if len(waited) > 4096:          # tiles long out of view
            waited.clear()
        waited.add(name)
        fading.pop(name, None)
        return 0.0
    now = imgui.get_time()
    if name in waited:
        waited.discard(name)
        fading[name] = now
    at = fading.get(name)
    if at is None:
        return 1.0
    u = (now - at) / FADE_S
    if u >= 1.0:
        del fading[name]
        return 1.0
    return u * u * (3.0 - 2.0 * u)      # eased at both ends


def _retake_chip(panel, chip: str) -> None:
    said = ui_loadable._loaded(panel)
    has_file = said is not None and said["current"] is not None and not said["unsaved"]
    imgui.begin_disabled(not has_file)
    if ui.icon_chip(chip, "switch_camera"):
        retake(panel)
    imgui.end_disabled()
    if imgui.is_item_hovered(imgui.HoveredFlags_.allow_when_disabled):
        ui.tooltip(RETAKE_TIP if has_file else NO_FILE_TIP)
