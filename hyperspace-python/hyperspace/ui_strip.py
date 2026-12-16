"""A group's patch strip on dkit (`ui_kit`): what `ui_loadable.strip` draws
where the kit is there — ◀ name ▶ as one joined group of the kit's outline
Buttons, the dirty dot inside the name's button, and the strip's actions
(new · save · as · reset) flush right as the kit's Buttons (on the loadable
patches' strip three square icon Buttons, `ui_loadable.STRIP_ICONS`, their
hovers saying what each does and its key): save solid in
the one red while there is something to write (the stock strip's lit
chip), the rest quiet.

What the strip shows of its group (the current patch, the dirty dot,
whether the patch has a file, its default) is the engine's library read,
and what it does is the library's verbs (`step`, `save`, `save_as`, `reset`,
`new`), both through the panel's client (`ui_client`); a verb lands in the
next frame, the group's list is read again once it has, and what the
library refuses as it lands shows on its warning line. The
rest is still `ui_loadable`'s: the list a module name opens (`_list_popup`,
in the same id scope, under ``push_id("strip.<group>")``), the save-as
field that stands in for the strip while a name is typed (`strip_name_field`),
the save's words and hover (`SAVE_WORD`, `save_words`). Each control's rect goes into the strip's
state as the stock one's does (``strip.<group>.<name|next|save|as|reset|new|dot>``,
`ui_loadable._rect`), so what reads them reads the kit's.

Narrow (the 240 px pane), the actions take a row of their own under
◀ name ▶, as the stock strip's chips do.
"""

from __future__ import annotations

from imgui_bundle import imgui

from . import ui, ui_client, ui_fields, ui_kit, ui_loadable
from .surface import Command

ARROW = "icon-sm"        # ◀ ▶: 28 px squares, the panel's frame height
NAME_MIN = 32.0          # px: the narrowest the name button is squeezed to beside the actions


def strip(panel, group: str) -> None:
    L = ui_loadable
    said = L._read(panel, group)            # once a frame, shared with the page
    if said is None:
        return
    imgui.push_id(f"strip.{group}")
    try:
        if L.strip_name_field(panel, group, said, lambda n: _save_as(panel, group, n)):
            return
        _draw(panel, group, said)
    finally:
        imgui.pop_id()


def _send(panel, group: str, cmd: Command, label: str) -> None:
    """A library verb on `group`, through the panel's client; once it has
    landed, the group's list is read again."""
    client = ui_client.of(panel)
    if client is not None:
        client.send(cmd, label=label, heard=lambda _r: ui_loadable.invalidate(panel, group))


def _save_as(panel, group: str, name: str) -> None:
    _send(panel, group, Command("save_as", group, {"name": name}), f"save {group} as {name}")


def _draw(panel, group: str, said: dict) -> None:
    L, T = ui_loadable, ui_kit.mod("tokens")
    st = L._state(panel)
    cur = said["current"]
    listing = L.names(panel, group)
    is_dirty = said["dirty"]
    on_deck = f"  ·  {said['deck']}" if said["deck"] and group == L.LOADABLE else ""
    actions = (["new"] if said["new"] else []) + ["save", "as"] + \
        ([] if said["kind"] else ["reset"])
    words = {"new": "new", "save": L.SAVE_WORD, "as": "as", "reset": "reset"}

    k = ui_kit.begin(panel)
    gap = T.SPACE[1]
    rh = ui.FIELD_ROW_H
    icons = L.STRIP_ICONS if group == L.LOADABLE else {}       # the patches': icons, no words
    aw = [rh if a in icons else ui_fields.button_w(k, words[a]) for a in actions]
    actions_w = sum(aw) + gap * (len(aw) - 1)
    x, y, w, _ = ui_kit.block(0.0)
    arrows_w = 0.0 if group == L.LOADABLE else 2 * rh      # (no ◀ ▶ on the patches' strip)
    roomy = w - actions_w - T.SPACE[2] - arrows_w >= NAME_MIN
    nav_w = min(w - actions_w - T.SPACE[2] if roomy else w, arrows_w + L.name_w())
    h = rh if roomy else 2 * rh + T.SPACE[2]
    with ui_kit.mod("uictx").chrome(k):
        _nav(panel, k, group, cur, listing, is_dirty, on_deck, x, y, nav_w, rh)
        ax = x + w - actions_w if roomy else x
        ay = y if roomy else y + rh + T.SPACE[2]
        for a, bw in zip(actions, aw):
            _action(panel, k, group, a, words[a], said, (ax, ay, bw, rh), icons.get(a))
            ax += bw + gap
    ui_kit.end_block((x, y, w, h))
    if group != L.LOADABLE:
        L._list_popup(panel, group, listing, cur)
    del st


def _nav(panel, k, group, cur, listing, is_dirty, on_deck: str, x, y, w, h) -> None:
    """◀ name ● ▶, one joined group; the arrows step by name order, a module
    strip's name opens its list. The loadable patches' strip is the name
    alone (and its dot): which patch a deck holds is the meta controller's
    to choose — open on GRAPH's patch card, a pad, the walk. The dirty dot
    (a 12 px disc between the name and ▶) is a segment of its
    own, there only while the group has moved off its patch."""
    L, C, T = ui_loadable, ui_kit.mod("comp_button"), ui_kit.mod("tokens")
    st = L._state(panel)
    arrows = group != L.LOADABLE
    aw = h if arrows else 0.0
    dot_w = 2 * ui.DOT_R + 2 * T.SPACE[1] if is_dirty else 0.0
    seg: dict = {}
    if arrows:
        seg["prev"] = (x, y, h, h)
    seg["name"] = (x + aw, y, w - 2 * aw - dot_w, h)
    if is_dirty:
        seg["dot"] = (x + w - aw - dot_w, y, dot_w, h)
    if arrows:
        seg["next"] = (x + w - h, y, h, h)
    join = dict(zip(seg, C.button_group(list(seg.values()), "horizontal")))
    off = not listing
    if arrows:          # ◀
        s = C.ui_button(k, f"strip.{group}:prev", *seg["prev"], "", variant="outline",
                        size=ARROW, icon="chevron_left", join=join["prev"], in_group=True,
                        disabled=off)
        if s.clicked:
            _send(panel, group, Command("step", group, {"by": -1}), f"previous {group}")
    # the name: cut to its button; "—" while nothing is loaded
    nx, ny, nw, nh = seg["name"]
    label = L.elide(cur) if cur else "—"
    imgui.push_font(ui._FONTS["ui"], ui.FONT_BASE)
    label = ui.fit_text(label, nw - 2 * T.SPACE[2])
    imgui.pop_font()
    s = C.ui_button(k, f"strip.{group}:name", nx, ny, nw, nh, label, variant="outline",
                    size="sm", join=join["name"], in_group=True, disabled=off)
    L._rect(panel, f"strip.{group}.name")
    st.setdefault("names", {})[group] = label       # what the name says (the tests)
    if s.hovered:
        if cur is None:
            ui.tooltip(f"no patch loaded{on_deck}")
        elif group == L.LOADABLE:
            ui.tooltip(f"{cur}{on_deck}  ·  the loaded patch — open on the graph's "
                       "patch card picks another")
        else:
            ui.tooltip(f"{cur}  ·  click for the list")
    if s.clicked and group != L.LOADABLE:
        imgui.open_popup("list")
    st["rects"].pop(f"strip.{group}.dot", None)
    if is_dirty:
        dx, dy, dw, dh = seg["dot"]
        d = C.ui_button(k, f"strip.{group}:dot", dx, dy, dw, dh, "", variant="outline",
                        size="sm", join=join["dot"], in_group=True)
        cx, cy, r = dx + dw / 2, dy + dh / 2, ui.DOT_R
        k.dl.add_circle_filled(imgui.ImVec2(cx, cy), r, ui.u32(ui.RED))
        st["rects"][f"strip.{group}.dot"] = (cx - r, cy - r, cx + r, cy + r)
        if d.hovered:
            ui.tooltip(L.EDITED_TIP)
    if arrows:          # ▶
        s = C.ui_button(k, f"strip.{group}:next", *seg["next"], "", variant="outline",
                        size=ARROW, icon="chevron_right", join=join["next"], in_group=True,
                        disabled=off)
        L._rect(panel, f"strip.{group}.next")
        if s.clicked:
            _send(panel, group, Command("step", group, {"by": 1}), f"next {group}")


def _action(panel, k, group, what, words, said: dict, rect, icon: str | None = None) -> None:
    """One of the strip's actions in `rect`: its words on a Button, or with
    `icon` a square Button of that Lucide icon alone, its hover saying what
    it does."""
    L, C = ui_loadable, ui_kit.mod("comp_button")
    cur, unsaved = said["current"], said["unsaved"]
    x, y, w, h = rect
    look = {"size": ui_fields.BUTTON_SIZE} if icon is None else {"size": ARROW, "icon": icon}
    label = words if icon is None else ""
    if what == "save":
        lit = bool(said["dirty"] and cur is not None)
        s = C.ui_button(k, f"strip.{group}:save", x, y, w, h, label,
                        variant="default" if lit else "secondary", disabled=cur is None, **look)
        L._rect(panel, f"strip.{group}.save")
        st = L._state(panel)
        st["save"][f"strip.{group}"] = (words, lit)
        if imgui.is_item_hovered(imgui.HoveredFlags_.allow_when_disabled):
            ui.tooltip(L.save_words(cur, unsaved))
        if s.clicked:
            if unsaved:
                L._begin_save_as(panel, group, said)   # unnamed: save acts as the as chip
            else:
                _send(panel, group, Command("save", group), f"save {group}")
        return
    s = C.ui_button(k, f"strip.{group}:{what}", x, y, w, h, label,
                    variant="ghost" if icon is None else "outline", **look)
    L._rect(panel, f"strip.{group}.{what}")
    if what == "new":
        if s.hovered:
            ui.tooltip(L.STRIP_NEW_TIP)
        if s.clicked:            # the panel's deck, on air or off: a person chose it
            from . import ui_graph  # (late, as ui_loadable's)
            at = list(ui_graph.in_view(panel))
            _send(panel, group, Command("new", group, {"at": at, "air": True}), "new patch")
    elif what == "as":
        if s.hovered:
            ui.tooltip(L.as_tip(group))
        if s.clicked:
            L._begin_save_as(panel, group, said)
    elif what == "reset":
        if s.hovered:
            d = said["default"]
            ui.tooltip(f"Back to the default patch — {d}" if d
                       else "Back to the values the module started with")
        if s.clicked:
            _send(panel, group, Command("reset", group), f"reset {group}")
