"""The patch browser: the library's loadable patches as a grid of pictures.

It sits in the pane's **patches** section under the preset strip
(`ui_loadable.page`), beside **open** on GRAPH's deck row (`ui_browse`), which
stays the Mac's own file dialog:

  browse                         12 patches
  all · top · party · party/deep            the library's folders, as chips
  ┌──────┐ ┌──────┐
  │      │ │      │    a tile a patch: its thumbnail, 16:9, and its name
  └──────┘ └──────┘
   TUMBLE   WAKE
  retake                 a new thumbnail of this deck's patch, nothing saved

**A click on a tile loads that patch onto the deck off air**, by the verb the
dialog's pick sends (`ui_browse.load_named`: the library's ``load`` with
``off_air``, the pads' road), so nothing on air changes and the fade takes it
on air. The tile of the patch the panel's deck holds is framed.

**all** shows every patch; **top** those in no folder; a folder's chip those
directly in it. The folder chips are there only once the library has a folder.

A thumbnail is a picture by name (`PanelClient.picture`, kind ``patch``): the
grid asks for those of the tiles in view (`ask_pictures`) and draws what the
renderer has, so nothing here reads a file or makes a GL object. A patch with
no thumbnail, or one whose thumbnail will not decode, shows a dark box.

**retake** sends the library's ``retake``: the thumbnail of the patch the
panel's deck holds is taken again from that deck's picture as it is now; the
patch's file is not written. Disabled while that patch has no file.

Everything here reaches the library through the panel's client: the patches'
names and the folders on the poll cadence (`ui_loadable.names`,
`PanelClient.folders`), the deck's patch off the strip's read.

Ids: a tile is ``##browse.<the patch's listed name>``, a folder's chip
``##browse.in.<folder>`` (``browse.in.*``: all; ``browse.in.``: top), the
retake chip ``##browse.retake``.
"""

from __future__ import annotations

import math

from imgui_bundle import imgui

from . import ui, ui_browse, ui_client, ui_loadable, ui_media
from .libraryspec import LOADABLE
from .surface import Command

TILE_MIN = 104.0        # px: a tile's least width; the pane's narrowest fits two
TILE_MAX = 160.0        # px: its most, a thumbnail's texels one to one on a 2× display
ROWS = 3                # rows of tiles in view before the grid scrolls
ALL = "*"               # the folder choice that shows every patch
RETAKE = "retake"
RETAKE_TIP = ("Take this deck's patch's thumbnail again, from the deck's picture as it is "
              "now. The patch is not saved.")
NO_FILE_TIP = "This patch has no file yet: save it, and its thumbnail is taken with it."
EMPTY = "no patches here yet: duplicate saves one"


def _state(panel) -> dict:
    st = getattr(panel, "_patch_browser", None)
    if st is None:
        st = panel._patch_browser = {"folder": ALL, "folders": None, "shown": None}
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
        st["folders"] = hit = (now, got if got is not None else (hit[1] if hit else []))
    return hit[1]


def folder_of(name: str) -> str:
    """The folder a listed patch name is in (``party/deep/C`` → ``party/deep``); "" at the top."""
    return name.rpartition("/")[0]


def shown(panel) -> list[str]:
    """The patches the grid shows: every one (`ALL`), or those directly in
    the chosen folder. Worked out again only when the listing or the choice
    moves, never once a frame."""
    st = _state(panel)
    names = ui_loadable.names(panel, LOADABLE)
    key = (id(names), len(names), st["folder"])
    hit = st["shown"]
    if hit is None or hit[0] != key:
        pick = st["folder"]
        st["shown"] = hit = (key, list(names) if pick == ALL
                             else [n for n in names if folder_of(n) == pick])
    return hit[1]


def retake(panel) -> bool:
    """Send ``retake`` for the panel's deck's patch; False when it was not queued."""
    return ui_loadable._send(panel, Command("retake", LOADABLE), "retake thumbnail")


def draw(panel) -> None:
    """The browser, top to bottom (the module docstring)."""
    st = _state(panel)
    kept = folders(panel)
    if st["folder"] not in (ALL, "", *kept):        # its folder went: every patch again
        st["folder"] = ALL
    names = shown(panel)
    panel._section("browse", note=f"{len(names)} patch{'' if len(names) == 1 else 'es'}")
    if kept:
        _folder_chips(st, kept)
    _grid(panel, names)
    _retake_chip(panel)


def _folder_chips(st: dict, kept: list[str]) -> None:
    for k, (key, label) in enumerate(((ALL, "all"), ("", "top"), *((f, f) for f in kept))):
        chip = f"{label}##browse.in.{key}"
        if k:
            ui.beside(ui.chip_w(chip))
        if ui.lit_chip(chip, st["folder"] == key):
            st["folder"] = key


def columns(avail: float, gap: float) -> tuple[int, float]:
    """How many tiles a row of `avail` px holds with `gap` between them, and
    each one's width: as many of `TILE_MIN` as fit, grown to share the row,
    none wider than `TILE_MAX` or than the row."""
    cols = max(1, int((avail + gap) // (TILE_MIN + gap)))
    w = (avail - gap * (cols - 1)) / cols
    return cols, max(1.0, min(w, TILE_MAX))


def _grid(panel, names: list[str]) -> None:
    if not names:
        imgui.text_disabled(EMPTY)
        return
    style = imgui.get_style()
    gap, pad = style.item_spacing, style.frame_padding
    avail = imgui.get_content_region_avail().x
    cols, w = columns(avail, gap.x)
    if math.ceil(len(names) / cols) > ROWS:         # it scrolls: room for the bar
        cols, w = columns(avail - style.scrollbar_size, gap.x)
    rows = math.ceil(len(names) / cols)
    h = (w - 2 * pad.x) * 9 / 16 + ui.FONT_BASE + 3 * pad.y
    said = ui_loadable._loaded(panel)
    current = said["current"] if said is not None and not said["unsaved"] else None
    wants: list[str] = []
    if imgui.begin_child("##browse.grid", imgui.ImVec2(0, min(rows, ROWS) * (h + gap.y))):
        # only the rows in view are drawn, and only they ask for thumbnails
        clip = imgui.ListClipper()
        clip.begin(rows, h + gap.y)
        while clip.step():
            for row in range(clip.display_start, clip.display_end):
                for k, name in enumerate(names[row * cols:(row + 1) * cols]):
                    if k:
                        imgui.same_line()
                    _tile(panel, name, w, h, name == current, wants)
        clip.end()
    imgui.end_child()
    client = ui_client.of(panel)
    if wants and client is not None:
        client.ask_pictures("patch", wants)


def _tile(panel, name: str, w: float, h: float, current: bool, wants: list[str]) -> None:
    """One patch: its thumbnail in a 16:9 box (the picture by name, kind
    ``patch``; a dark box until it is there, its name then asked for), its
    name under it. A click loads it off air."""
    pad = imgui.get_style().frame_padding
    hit = imgui.invisible_button(f"##browse.{name}", imgui.ImVec2(w, h))
    a, b = imgui.get_item_rect_min(), imgui.get_item_rect_max()
    dl = imgui.get_window_draw_list()
    hovered = imgui.is_item_hovered()
    if hovered:
        dl.add_rect_filled(a, b, ui.u32(ui.LINE), ui.ROUND)
    p0 = imgui.ImVec2(a.x + pad.x, a.y + pad.y)
    p1 = imgui.ImVec2(b.x - pad.x, a.y + pad.y + (w - 2 * pad.x) * 9 / 16)
    client = ui_client.of(panel)
    tex = client.picture("patch", name) if client is not None else None
    dl.add_rect_filled(p0, p1, ui.u32(ui_media.DEAD), ui.ROUND / 2)
    if tex is None:
        wants.append(name)
    else:
        ui_media._image(dl, tex, p0, p1)
    leaf = name.rpartition("/")[2]
    imgui.push_font(ui._FONTS["ui"], ui.FONT_BASE)
    dl.add_text(imgui.ImVec2(p0.x, p1.y + pad.y), ui.u32(ui.TEXT if current else ui.DIM),
                ui.fit_text(leaf, p1.x - p0.x))
    imgui.pop_font()
    if current:
        dl.add_rect(a, b, ui.u32(ui.RED), ui.ROUND)
    if hovered:
        ui.tooltip(f"{name}\nclick: it loads on the deck off air"
                   + ("\non this deck now" if current else ""))
    if hit:
        ui_browse.load_named(panel, name)


def _retake_chip(panel) -> None:
    said = ui_loadable._loaded(panel)
    has_file = said is not None and said["current"] is not None and not said["unsaved"]
    imgui.begin_disabled(not has_file)
    if ui.chip(f"{RETAKE}##browse.retake"):
        retake(panel)
    imgui.end_disabled()
    if imgui.is_item_hovered(imgui.HoveredFlags_.allow_when_disabled):
        ui.tooltip(RETAKE_TIP if has_file else NO_FILE_TIP)
