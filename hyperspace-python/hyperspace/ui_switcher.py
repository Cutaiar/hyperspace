"""The side pane's view switcher on dkit (`ui_kit`): what replaces the bar of
chips (`ui_pane._bar`) where the kit is there.

Two rows, whatever the pane's width:

- **the view's own title** (`ui_pane.SECTIONS`), so the pane says what it is
  showing without a control having to;
- **as many sections as the width holds**, as one TabsList of icons — the
  kit's muted ground, the view's own tab lifted on the card colour with its
  icon in the one red — and, while any are left over, an **ellipsis** as the
  last tab, whose menu holds the rest.

The row answers the pane's width (`split`): one icon is `TAB_W` wide, so a
wider pane takes more sections out of the menu and a narrower one puts them
back, in `order` — the sections no canvas node leads to first (`ui_pane.TABS`:
selection, patches, audio, routing, players, system), since nothing else
reaches them, then the rest in the menu's own order. The ellipsis is the
lifted tab while the view is one it holds, so the row always says where the
pane is. Each tab's name, and what it would say live (`ui_pane._live`), is
its tooltip; a dot in a tab's corner is its group moved off its patch, as on
the chip, and the ellipsis carries the dot of every section it holds.

Every tab is ``##pane.<key>``, the ellipsis ``##pane.sections`` and each menu
row ``##pane.<key>``, so the panel driver and the tests that walk the views
(`tests/support/ui_pane.py::_click_view`) find them as they found the chips
and the menu. `SHOWN` is the keys the row drew last frame, which is how a
driver knows whether a section is a tab at this width or behind the ellipsis.
A click shows what it names (`ui_pane.show`).
"""

from __future__ import annotations

from imgui_bundle import imgui

from . import ui, ui_kit, ui_pane

HEAD_H = 24.0           # the title row
HEAD_SIZE = 16.0        # px: the title's face, CSS-sized
TAB_H = 32.0            # the TabsList: h-8, its triggers inset by its 3 px padding
TAB_PAD = 3.0
TAB_W = 36.0            # px: the least one icon trigger takes — the kit's own
                        # width for one (a 16 px glyph in 20 px of padding).
                        # How many fit is how many sections the row holds; the
                        # ones it holds then share the whole width.
MORE = "sections"       # the ellipsis trigger's key: ``pane.sections``, as the chip was
MENU_KEY = "##menu.pane.sections"
DIRTY = "●"             # a menu row's dirty mark, at its end
MENU_MARGIN = 8.0       # px: the gap the menu keeps from the window's edge
MENU_MIN_H = 160.0      # px: the menu is never squeezed below this; it scrolls
ICONS = {               # Lucide's names (hyperspace/dkit/icons.py): one a section
    ui_pane.SELECTION: "mouse_pointer_2",
    "loadable": "layers",
    "seq": "list_music",
    "hands": "hand",
    "routing": "route",
    "audio": "audio_lines",
    "output": "monitor",
    "system": "cpu",
    "players": "users",
    MORE: "ellipsis",
}
SHOWN: tuple[str, ...] = ()   # the sections the row drew last frame, in order

_KEPT: dict = {}        # what is made once of the tables above (a reload starts it afresh)


def order() -> tuple[str, ...]:
    """Every section in the order the row takes them: the ones no canvas node
    leads to first, then the rest as the menu lists them."""
    return (*ui_pane.TABS, *(k for k in ui_pane.MENU if k not in ui_pane.TABS))


def split(w: float) -> tuple[list[str], list[str]]:
    """(the sections the row of width `w` holds, the sections left for the
    ellipsis). As many as `TAB_W` allows; every section fits: no ellipsis, and
    nothing is left. One slot goes to the ellipsis whenever anything is."""
    whole = list(order())
    fits = int((w - 2 * TAB_PAD) // TAB_W)
    if fits >= len(whole):
        return whole, []
    return whole[:max(1, fits - 1)], whole[max(1, fits - 1):]


def pick(panel, n: int) -> None:
    """Show the `n`-th section of `order` (0-based) in the pane: the number
    row's keys (`ui_nav`'s ``ui.tab.<n>``). Past the last section, nothing."""
    whole = order()
    if 0 <= n < len(whole):
        ui_pane.show(panel, whole[n])


def step(panel, by: int) -> None:
    """Show the section `by` places on from the one up, round the end of
    `order`: ``ui.tab.prev`` and ``ui.tab.next``. It walks the menu's
    sections as it does the row's."""
    whole = order()
    ui_pane.show(panel, whole[(whole.index(ui_pane.showing(panel)) + by) % len(whole)])


def height() -> float:
    """The switcher's title, its tabs and the step between them."""
    return HEAD_H + ui_kit.mod("tokens").SPACE[2] + TAB_H


def bar(panel, key: str, said: str = "", corner: float = 0.0) -> None:
    """The switcher at the cursor, `key` the view up; the window's flow told
    its size after (`ui_kit.end_block`). The title stops `corner` px short
    of the right edge."""
    k = ui_kit.begin(panel)
    x, y, w, _ = ui_kit.block(0.0)
    h = height()
    with ui_kit.mod("uictx").chrome(k):
        _title(k, key, x, y, w - corner)
        _tabs(panel, k, key, said, x, y + HEAD_H + ui_kit.mod("tokens").SPACE[2], w)
    ui_kit.end_block((x, y, w, h))


def _by_key() -> tuple[dict, dict]:
    """(the views' titles, their groups) by key, made once of `ui_pane.SECTIONS`."""
    of = ui_pane.SECTIONS
    if _KEPT.get("sections") is not of:
        _KEPT.update(sections=of, by_key=({kk: t for kk, t, _, _ in of},
                                          {kk: g for kk, _, g, _ in of}))
    return _KEPT["by_key"]


def _plain_items(M, titles: dict, rest: list[str]) -> list:
    """The menu's rows with no dirty mark, for the frames it is down (the one
    that opens it among them): made once for the rows it holds. Each carries
    its section's icon, the same glyph the row's tab would show."""
    of = (M.Item, titles, tuple(rest))
    got = _KEPT.get("items")
    if got is None or got[0] != of:
        got = _KEPT["items"] = (of, [M.Item(id=kk, label=titles[kk], icon=ICONS[kk])
                                     for kk in rest])
    return got[1]


def _room(ty: float, th: float) -> float:
    """The tallest the menu may be: the room under the ellipsis, or over it
    where that is more. Past it the rows scroll rather than the panel running
    off the window."""
    vp = imgui.get_main_viewport()
    below = vp.work_pos.y + vp.work_size.y - (ty + th) - MENU_MARGIN
    above = ty - vp.work_pos.y - MENU_MARGIN
    return max(below, above, MENU_MIN_H)


def _title(k, key: str, x: float, y: float, w: float) -> None:
    """The view's own name at the pane's head, in the kit's heading face."""
    D = ui_kit.mod("draw")
    D.label(k.dl, x, y, _by_key()[0][key], k.faces, "semibold", HEAD_SIZE,
            k.col("foreground"), baseline_box=HEAD_H, max_w=w)


def _tabs(panel, k, key: str, said: str, x: float, y: float, w: float) -> None:
    """The sections the width holds and the ellipsis as the kit's Tabs — its
    triggers ``##pane.<key>``, its icons Lucide's, the active one's in the one
    red — then each tab's dirty dot and tooltip over the rects it hands back,
    and the ellipsis's menu."""
    global SHOWN
    I = ui_kit.mod("interact")
    titles, groups = _by_key()
    shown, rest = split(w)
    SHOWN = tuple(shown)
    tabs = [*shown, MORE] if rest else list(shown)
    words = {**titles, MORE: ui_pane.SECTIONS_WORD}
    active = tabs.index(key) if key in tabs else (len(tabs) - 1 if rest else -1)
    rects: list = []
    hit, _w = I.tabs(k, "pane.tabs", x, y, TAB_H, [words[kk] for kk in tabs], active,
                     pad=TAB_PAD, keys=[f"pane.{kk}" for kk in tabs],
                     icons=[ICONS[kk] for kk in tabs],
                     w=w, active_ink="primary", rects=rects)
    m = imgui.get_io().mouse_pos
    over = imgui.is_window_hovered()
    for kk, (tx, ty, tw, th) in zip(tabs, rects):
        dot = (any(ui_pane._dirty(panel, groups[g]) for g in rest) if kk == MORE
               else ui_pane._dirty(panel, groups[kk]))
        if dot:
            k.dl.add_circle_filled(imgui.ImVec2(tx + tw - ui_pane.CHIP_DOT_R - 3,
                                                ty + ui_pane.CHIP_DOT_R + 3),
                                   ui_pane.CHIP_DOT_R, ui.u32(ui.RED))
        if over and tx <= m.x < tx + tw and ty <= m.y < ty + th:
            if kk == MORE:
                ui.tooltip(ui_pane.MENU_TIP)
            else:
                live = ui_pane._live(panel, kk, said)
                # what it would say live first, as the chip's tooltip does; then
                # the name the icon stands for
                ui.tooltip("\n".join(t for t in (live, titles[kk], ui_pane.VIEW_TIP) if t))
    if hit is not None and tabs[hit] == MORE:
        _open_menu(k)
    elif hit is not None and tabs[hit] != key:
        ui_pane.show(panel, tabs[hit])
    if rest:
        _menu(panel, k, key, rest, rects[-1])


def _open_menu(k) -> None:
    """The ellipsis's half of the menu's model, as a Select trigger's click is
    (`dkit.menu.open_from_trigger`): the highlight on no row, then open."""
    M = ui_kit.mod("menu")
    M.arm(k, MENU_KEY, M.SEL_NONE)
    imgui.open_popup(MENU_KEY)


def _menu(panel, k, key: str, rest: list[str], rect) -> None:
    """The sections the ellipsis holds, hung under it. Called every frame, open
    or not: `dkit.menu.popup`'s closed branch resets the open animation and
    pops its rect, which is how a test knows whether it is up."""
    M, B = ui_kit.mod("menu"), ui_kit.mod("box")
    titles, groups = _by_key()
    # the rows' dirty marks only while the menu is up: asking every group
    # each frame for a menu nobody sees was the switcher's largest cost
    # (tools/profile_kit.py; a group's dirt is a snapshot compare)
    up = imgui.is_popup_open(MENU_KEY)
    items = ([M.Item(id=kk, label=titles[kk], icon=ICONS[kk],
                     shortcut=DIRTY if ui_pane._dirty(panel, groups[kk]) else "")
              for kk in rest] if up else _plain_items(M, titles, rest))
    tx, ty, tw, th = rect
    chosen = M.popup(k, MENU_KEY, items, anchor=B.Rect(tx, ty, tw, th), side="bottom",
                     align="end", offset=6.0, max_h=_room(ty, th),
                     row_id=lambda it, i: f"pane.{it.id}")
    if chosen is not None and chosen != key:
        ui_pane.show(panel, chosen)
