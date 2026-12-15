"""The command palette: one field that finds the canvas's nodes, the
library's patches and the panel's commands, over the whole panel.

⌘K opens it on everything, ⌘P on the patches alone: two rows of the panel's
own table (`ui_nav`: ``ui.command``, ``ui.command.patches``), so each chord
is settled with the bare key's row and ``navigation.json`` can move it. Words in
the field leave the rows that answer them, the best first (`ranked`: the
kit's ranked subsequence match, so a few letters in order are enough), the
letters that matched lit in each row. ↑ ↓ move the selection, Enter or a
click runs the selected row, Tab steps the scope, Esc or ⌘K closes it.

**Three kinds of row**, each drawn its own way so a glance tells them apart:

- a **node** of the canvas: a swatch in its title band's hue, its label,
  what it is and the group it is in. Enter selects it, centres it in what
  the side pane leaves of the canvas and rings it (`ui_graph.go_to`). A
  node the canvas leaves off (idle, outside the patch-only view) says so
  and is brought on;
- a **patch** of the library: its thumbnail, its name, its folder. Enter
  loads it onto the deck off air (`ui_browse.load_named`, the browser's
  own pick). The patch the panel's deck holds says "loaded";
- a **command**: an icon, its words, its own key on a cap at the right.
  Enter does what the key does.

**Scopes** (`SCOPES`): everything, or one kind. A scope is the chip row
under the field; Tab and ⇧Tab step it, and `@`, `#` or `>` typed first in
the field go to nodes, patches or commands (Backspace in an empty field
goes back to everything). In everything, each kind is a headed section of
its best few rows, the section holding the best row first; in one scope
its rows are one list.

**Under the top sheet the canvas follows the selection.** Once a word is
typed or an arrow pressed, a node row that has been selected for `PEEK_S`
is centred in the canvas the sheet leaves under it and ringed, nothing
selected (`ui_graph.frame_on`, `spot`). Esc puts the view back where it
was when the palette opened; Enter keeps it. The floating palette lies
over the middle of the canvas, where a node would be centred, so it moves
nothing until Enter.

**The patches, with no words, are the recent ones as cards** in the
floating palette: the start screen's own card (`ui_patch_browser._card`: a
head with the patch's name over its thumbnail), `CARDS` of them, `CARD_COLS`
a row, the four arrows moving the selection (`ui_patch_browser.stepped`).
A word typed puts the list back, over every patch. So "Open patch…", ⌘P
and a launch's start screen show the same thing.

**Two layouts** (`STYLES`), the same rows in each, switched by the
palette's own two commands and kept for this Mac (the panel's settings,
``graph.command_style``):

- ``float``: a modal in the upper middle of the window over a dimmed
  panel, tall rows, a footer of the keys;
- ``top``: a narrower sheet hung from the window's top edge, compact rows,
  nothing dimmed, so the canvas it moves shows beside it.

Ids: the field ``##command.query``, a scope's chip ``##command.scope.<scope>``,
a row ``##command.<kind>.<key>``, a recent patch's card ``##command.card.<name>``.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from imgui_bundle import imgui

from . import (
    graphmodel,
    ui,
    ui_browse,
    ui_client,
    ui_graph,
    ui_kit,
    ui_loadable,
    ui_media,
    ui_nav,
    ui_pane,
    ui_patch_browser,
)
from .dkit.comp_command import command_score
from .libraryspec import LOADABLE

STATE = "_command"       # the panel's attribute: survives a reload of this module
POPUP = "##command"
QUERY_ID = "##command.query"
NODE, PATCH, COMMAND = "node", "patch", "command"
ALL = "all"
SCOPES = (ALL, NODE, PATCH, COMMAND)
SCOPE_WORDS = {ALL: "all", NODE: "nodes", PATCH: "patches", COMMAND: "commands"}
PREFIX = {"@": NODE, "#": PATCH, ">": COMMAND}      # typed first in the field: its scope
PREFIX_OF = {v: k for k, v in PREFIX.items()}
HEADS = {NODE: "nodes on the canvas", PATCH: "patches", COMMAND: "commands"}
HINTS = {ALL: "find a node, a patch or a command", NODE: "go to a node",
         PATCH: "open a patch", COMMAND: "run a command"}
VERBS = {NODE: "go to node", PATCH: "load off air", COMMAND: "run"}
FLOAT, TOP = "float", "top"
STYLES = (FLOAT, TOP)
STYLE_KEY = "command_style"     # ``graph.command_style`` in the panel's settings on this Mac

# how many rows of each kind the everything scope shows: with words, and with none
CAP = {NODE: 7, PATCH: 5, COMMAND: 4}
CAP_IDLE = {NODE: 6, PATCH: 4, COMMAND: 5}
PEEK_S = 0.14            # seconds a node row is selected before the canvas goes to it
PEEK_GAP = 12.0          # px between the palette's bottom edge and the room a peek centres in
OPEN_S = 0.12            # seconds the palette takes to fade and settle in
OPEN_RISE = 8.0          # px it settles over

# each layout's measures, in px
@dataclass(frozen=True)
class Look:
    width: float         # the palette's
    field_h: float       # the field's row
    field_px: float      # …and its type
    row_h: float         # a row
    label_px: float      # a row's label
    thumb_w: float       # a patch's thumbnail (16:9)
    rows: float          # the rows the list shows before it scrolls
    footer: bool         # the keys along the bottom
    round: float         # the palette's corners
    peek: bool           # the canvas follows the selection
    cards: bool          # the patches with no words are cards


LOOKS = {FLOAT: Look(680.0, 56.0, 20.0, 40.0, 16.0, 53.0, 9.5, True, 12.0, False, True),
         TOP: Look(560.0, 40.0, 16.0, 28.0, 15.0, 36.0, 8.5, False, 8.0, True, False)}
CARDS = 6                # the recent patches shown as cards
CARD_COLS = 3            # …this many a row
CARD_TIP = "click: it loads on the deck off air"
MORE = "type to search all {n} patches"
DIM = imgui.ImVec4(0.0, 0.0, 0.0, 0.5)      # the panel under the floating palette
FLOAT_AT = 0.16          # the floating palette's top, of the window's height
EDGE = 24.0              # px the palette keeps from the window's sides
PAD = 14.0               # px from the palette's edge to a row's content
INSET = 6.0              # px from the palette's edge to a row's highlight
GAP = 10.0               # px between a row's parts
HEAD_H = 26.0            # a section's heading
SCOPE_H = 30.0           # the scope chips' row
FOOT_H = 34.0            # the footer
SWATCH = 10.0            # a node's swatch
ICON = 16.0              # a command's icon
CAP_PAD = 5.0            # a key cap's words from its ends
DETAIL = 0.86            # a row's detail, of its label's size
SELECTED = imgui.ImVec4(1.0, 1.0, 1.0, 0.07)
CAP_FILL = imgui.ImVec4(1.0, 1.0, 1.0, 0.08)


@dataclass(frozen=True)
class Entry:
    """One row: its `kind`, the `key` it is found by (a canvas id, a patch's
    listed name, a command's id), its `label`, the quieter `detail` after
    it, the `hint` at its right end (a command's key, a state word), and
    what Enter does (`run`, handed the panel). `hue` is a node's swatch,
    `icon` a command's (Lucide's name); `quiet` a node the canvas leaves
    off; `lit` a hint said in the one red; `stay` a command the palette
    stays up after; `words` more to match than is shown."""

    kind: str
    key: str
    label: str
    detail: str = ""
    hint: str = ""
    icon: str = ""
    hue: tuple[float, float, float] | None = None
    quiet: bool = False
    lit: bool = False
    stay: bool = False
    words: tuple[str, ...] = ()
    run: Callable | None = field(default=None, compare=False)


def _state(panel) -> dict:
    st = panel.__dict__.setdefault(STATE, {})
    for k, v in (("open", False), ("scope", ALL), ("query", ""), ("sel", 0), ("style", None),
                 ("focus", 0), ("seek", False), ("engaged", False), ("sel_at", 0.0),
                 ("peeked", None), ("origin", None), ("opened_at", 0.0), ("recent", None),
                 ("rows", None), ("drop", 0), ("ask", None), ("shut", False)):
        st.setdefault(k, v)
    return st


def is_open(panel) -> bool:
    """Is the palette up?"""
    return bool(panel.__dict__.get(STATE, {}).get("open"))


def style(panel) -> str:
    """The palette's layout: this Mac's (`STYLE_KEY`), `FLOAT` at first."""
    st = _state(panel)
    if st["style"] is None:
        machine = ui_graph.machine_of(panel)
        kept = None
        if machine is not None:
            try:
                kept = ui_pane.read_doc(machine)["graph"][STYLE_KEY]
            except (KeyError, TypeError):
                kept = None
        if machine is None and kept is None:
            return FLOAT                # no library yet: asked again
        st["style"] = kept if kept in STYLES else FLOAT
    return st["style"]


def set_style(panel, to: str) -> None:
    """Lay the palette out as `to` (`STYLES`), and keep that for this Mac."""
    st = _state(panel)
    st["style"] = to
    machine = ui_graph.machine_of(panel)
    if machine is not None:
        ui_graph._keep(machine, STYLE_KEY, to)


def toggle(panel, scope: str = ALL) -> None:
    """The palette's key (`ui_nav.fire`): up on `scope` from the next frame
    drawn; while it is up, down again, or over to `scope` from another."""
    st = _state(panel)
    if not st["open"]:
        st["ask"] = scope
    elif st["scope"] != scope and scope != ALL:
        _scope(st, scope)
    else:
        st["shut"] = True


def _open(panel, scope: str) -> None:
    """Put the palette up on `scope`, its field empty and holding the keyboard."""
    st = _state(panel)
    client = ui_client.of(panel)
    st.update(open=True, scope=scope, query="", sel=0, focus=2, seek=True, engaged=False,
              peeked=None, origin=ui_graph.view_box(panel), opened_at=imgui.get_time(),
              recent=client.recent() if client is not None else None, rows=None, drop=0,
              shut=False)
    imgui.open_popup(POPUP)


def close(panel, acted: bool = False) -> None:
    """Take the palette down. The canvas goes back to where it was when the
    palette opened, unless a row was run (`acted`)."""
    st = _state(panel)
    st["open"] = False
    if not acted:
        ui_graph.spot(panel, None)
        if st["peeked"] is not None and st["origin"] is not None:
            ui_graph.restore_view(panel, st["origin"])
    st["peeked"] = None


# ---------------------------------------------------------------- the rows

def kind_words(n: graphmodel.VNode) -> str:
    """What node `n` is, in a word or two: a render node's class
    ("effect · displace", "shape"), else its kind."""
    if n.kind in graphmodel.FRAME_VKINDS and n.ref is not None:
        names = graphmodel.class_names(n.ref)
        word = names[0].lower() if names else n.kind
        of = getattr(n.ref, "effect", None)
        return f"{word} · {of}" if isinstance(of, str) and of and of != word else word
    return n.kind


def node_entries(panel) -> list[Entry]:
    """The canvas's groups and nodes in the view's order, the ones the
    canvas leaves off after the ones it draws."""
    view = ui_graph.view_of(panel)
    if view is None:
        return []
    gst = ui_graph._state(panel)
    tucked = graphmodel.folded(view)
    out = []
    for g in view.groups:
        out.append(Entry(NODE, g.id, g.name or g.id, f"group · {len(g.members)} nodes",
                         hue=ui_graph.GROUP_HUE, words=("group",),
                         run=lambda p, i=g.id: ui_graph.go_to(p, i)))
    for n in view.nodes:
        g = tucked.get(n.id) or graphmodel.group_of(view, n.id)
        detail = kind_words(n) + (f" · in {g.name}" if g is not None and g.name else "")
        off = ui_graph.stand_in(gst, view, n.id) is None
        out.append(Entry(NODE, n.id, n.label, detail, "off the canvas" if off else "",
                         hue=ui_graph.node_hue(n), quiet=off, words=(n.id,),
                         run=lambda p, i=n.id: ui_graph.go_to(p, i)))
    return sorted(out, key=lambda e: e.quiet)       # stable: each half keeps the view's order


def patch_entries(panel) -> list[Entry]:
    """The library's loadable patches: this Mac's recent ones first (the
    list asked when the palette opened), then the rest as the library lists
    them."""
    st = _state(panel)
    names = ui_loadable.names(panel, LOADABLE)
    had = set(names)
    first = [n for n in st["recent"] or () if n in had]
    seen = set(first)
    said = ui_loadable._loaded(panel)
    current = said["current"] if said is not None and not said["unsaved"] else None
    return [Entry(PATCH, n, n.rpartition("/")[2], n.rpartition("/")[0],
                  "loaded" if n == current else "", lit=n == current,
                  run=lambda p, name=n: ui_browse.load_named(p, name))
            for n in (*first, *(n for n in names if n not in seen))]


def command_entries(panel) -> list[Entry]:
    """The panel's commands: the scopes, the canvas's keys, the two side
    toggles, a section each, and the palette's own layout."""
    st = _state(panel)

    def scope(to: str) -> Callable:
        return lambda p: _scope(st, to)

    def graph(fn: Callable) -> Callable:
        def run(p) -> None:
            view = ui_graph.view_of(p)
            if view is not None:
                fn(ui_graph._state(p), view)
        return run

    def flip(target: str) -> Callable:
        return lambda p: ui_nav.put(p, target, not ui_nav.value(p, target))

    def section(key: str) -> Callable:
        def run(p) -> None:
            ui_nav.put(p, "ui.side", True)
            ui_pane.show(p, key)
        return run

    now = style(panel)
    out = [
        Entry(COMMAND, "go.node", "Go to node…", hint="@", icon="search", stay=True,
              run=scope(NODE), words=("find", "search", "jump")),
        Entry(COMMAND, "go.patch", "Open patch…", hint="⌘P", icon="folder_open", stay=True,
              run=scope(PATCH), words=("load", "switch", "file", "quick")),
        Entry(COMMAND, "canvas.fit", "Fit every node in view", hint="`", icon="expand",
              run=graph(lambda g, v: ui_graph.ask_fit(g)), words=("zoom", "canvas", "all")),
        Entry(COMMAND, "canvas.tidy", "Turbo Tidy the canvas", hint="T", icon="sparkles",
              run=graph(lambda g, v: g.__setitem__("tidy", True)), words=("layout", "arrange")),
        Entry(COMMAND, "canvas.expand", "Expand every node", hint="⇧C", icon="chevron_down",
              run=graph(lambda g, v: ui_graph.expand_all(g, v, True)), words=("open", "ports")),
        Entry(COMMAND, "canvas.collapse", "Collapse every node", hint="C", icon="chevron_up",
              run=graph(lambda g, v: ui_graph.expand_all(g, v, False)), words=("fold", "shut")),
        Entry(COMMAND, "side.toggle", "Toggle the side pane", hint="]", icon="panel_right",
              run=flip("ui.side"), words=("show", "hide", "details")),
        Entry(COMMAND, "rail.toggle", "Toggle the controls rail", hint="[", icon="panel_left",
              run=flip("ui.rail"), words=("show", "hide", "decks", "tempo")),
        *(Entry(COMMAND, f"section.{key}", f"Show {title} in the side pane", icon="layers",
                run=section(key), words=("section", "page", "view"))
          for key, title, _g, _d in ui_pane.SECTIONS),
        Entry(COMMAND, "palette.float", "Palette: float in the middle", icon="square_function",
              hint="now" if now == FLOAT else "", stay=True,
              run=lambda p: set_style(p, FLOAT), words=("layout", "modal", "style", "command")),
        Entry(COMMAND, "palette.top", "Palette: drop from the top", icon="square_function",
              hint="now" if now == TOP else "", stay=True,
              run=lambda p: set_style(p, TOP), words=("layout", "bar", "style", "command")),
    ]
    return out


def _scope(st: dict, to: str) -> None:
    """Show scope `to`, the field emptied and the selection on its first row."""
    st.update(scope=to, query="", sel=0, seek=True, focus=1, drop=st["drop"] + 1)


def score(e: Entry, query: str) -> float:
    """How well row `e` answers `query`, 0 for not at all: its label, then,
    for less, its detail and its words with it."""
    return command_score(e.label, query, (e.detail, *e.words) if e.detail or e.words else ())


def ranked(entries: list[Entry], query: str) -> list[tuple[float, Entry]]:
    """The rows of `entries` that answer `query`, the best first, each with
    its score; all of them, in their own order, for no words. Pure."""
    if not query.strip():
        return [(0.0, e) for e in entries]
    out = [(s, e) for s, e in ((score(e, query), e) for e in entries) if s > 0.0]
    out.sort(key=lambda t: -t[0])               # stable: ties keep the listing's order
    return out


def laid_out(by_kind: dict[str, list[Entry]], scope: str, query: str) -> list[Entry | str]:
    """The list as drawn: a row an `Entry`, a heading a kind's name. One
    scope: its ranked rows. Everything: a headed section a kind that has
    rows, each cut to its cap (`CAP`, `CAP_IDLE` for no words), the section
    whose best row scores highest first. Pure."""
    if scope != ALL:
        return [e for _s, e in ranked(by_kind.get(scope, []), query)]
    caps = CAP if query.strip() else CAP_IDLE
    parts = []
    for order, kind in enumerate((NODE, PATCH, COMMAND)):
        got = ranked(by_kind.get(kind, []), query)
        if got:
            parts.append((-got[0][0], order, kind, [e for _s, e in got[:caps[kind]]], len(got)))
    out: list[Entry | str] = []
    for _best, _order, kind, rows, _n in sorted(parts):
        out.append(kind)
        out.extend(rows)
    return out


def lit(label: str, query: str) -> list[int]:
    """The indexes of `label`'s letters that `query` lights: the query as it
    stands where the label holds it whole, else its letters in order, each
    at a word's start where there is one. Pure."""
    q = "".join(query.lower().split())
    low = label.lower()
    if not q:
        return []
    at = low.find(q)
    if at >= 0:
        return list(range(at, at + len(q)))
    out, i = [], 0
    for ch in q:
        starts = [k for k in range(i, len(low)) if low[k] == ch
                  and (k == 0 or not low[k - 1].isalnum())]
        k = starts[0] if starts else low.find(ch, i)
        if k < 0:
            return []
        out.append(k)
        i = k + 1
    return out


def rows_of(panel) -> list[Entry | str]:
    """The list this frame (`laid_out`), ranked again only when the words,
    the scope or what there is to find moves."""
    st = _state(panel)
    view = ui_graph.view_of(panel)
    gst = ui_graph._state(panel)
    names = ui_loadable.names(panel, LOADABLE)
    key = (st["query"], st["scope"], style(panel),
           None if view is None else (view.epoch, len(view.nodes), len(view.groups)),
           gst.get("hide"), len(gst.get("revealed", ())), id(names), len(names),
           ui_pane.showing(panel))
    hit = st["rows"]
    if hit is None or hit[0] != key:
        by_kind = {NODE: node_entries(panel), PATCH: patch_entries(panel),
                   COMMAND: command_entries(panel)}
        st["rows"] = hit = (key, laid_out(by_kind, st["scope"], st["query"]))
    return hit[1]


# ---------------------------------------------------------------- keys

def _again(key) -> bool:
    """⌘ or Ctrl with `key`, pressed this frame, the palette up: the field
    has the keyboard, so the loop's key rows hear nothing (`app.Keys`)."""
    io = imgui.get_io()
    return imgui.is_key_pressed(key, False) and (io.key_super or io.key_ctrl) and not io.key_alt


def _step(st: dict, rows: list[Entry | str], by: int) -> None:
    """The selection `by` rows on, round the list's ends."""
    n = sum(1 for r in rows if isinstance(r, Entry))
    if n:
        st["sel"] = (st["sel"] + by) % n
        st["seek"] = st["engaged"] = True
        st["sel_at"] = imgui.get_time()


# ---------------------------------------------------------------- drawing

def _text(dl, x: float, y: float, s: str, px: float, col, font: str = "ui") -> float:
    """`s` at (x, y) in the panel's `font` at `px`; the width it took."""
    imgui.push_font(ui._FONTS[font], px)
    w = imgui.calc_text_size(s).x
    dl.add_text(imgui.ImVec2(round(x), round(y)), ui.u32(col), s)
    imgui.pop_font()
    return w


def _width(s: str, px: float, font: str = "ui") -> float:
    imgui.push_font(ui._FONTS[font], px)
    w = imgui.calc_text_size(s).x
    imgui.pop_font()
    return w


def _fit(s: str, px: float, room: float, font: str = "ui") -> str:
    imgui.push_font(ui._FONTS[font], px)
    out = ui.fit_text(s, max(room, 1.0))
    imgui.pop_font()
    return out


def _label(dl, x: float, y: float, s: str, px: float, query: str, room: float,
           quiet: bool) -> float:
    """A row's label, cut to `room`: every letter bright for no words, else
    the letters the words light bright and the rest dim. The width it took."""
    s = _fit(s, px, room)
    marks = set(lit(s, query))
    rest = ui.FAINT if quiet else (ui.DIM if marks else ui.TEXT)
    if not marks:
        return _text(dl, x, y, s, px, rest)
    w, i = 0.0, 0
    while i < len(s):                           # a run of letters lit alike at a time
        j = i
        while j < len(s) and (j in marks) == (i in marks):
            j += 1
        w += _text(dl, x + w, y, s[i:j], px, ui.TEXT if i in marks else rest)
        i = j
    return w


def _cap(dl, right: float, mid: float, s: str, col=None) -> float:
    """A key cap whose right end is at `right`, centred on `mid`; its width."""
    w = _width(s, ui.FONT_MICRO, "micro") + 2 * CAP_PAD
    h = ui.FONT_MICRO + 6.0
    a = imgui.ImVec2(right - w, mid - h / 2)
    dl.add_rect_filled(a, imgui.ImVec2(right, mid + h / 2), ui.u32(CAP_FILL), 4.0)
    _text(dl, a.x + CAP_PAD, a.y + 3.0, s, ui.FONT_MICRO, col or ui.DIM, "micro")
    return w


def _row(panel, e: Entry, look: Look, selected: bool, tag: bool, wants: list[str]) -> bool:
    """One row at the cursor, the list's full width (the module docstring
    says how each kind is drawn). `tag` says its kind at its right end,
    where the list holds more than one. True when clicked."""
    w = imgui.get_content_region_avail().x
    hit = imgui.invisible_button(f"##command.{e.kind}.{e.key}", imgui.ImVec2(w, look.row_h))
    a, b = imgui.get_item_rect_min(), imgui.get_item_rect_max()
    dl = imgui.get_window_draw_list()
    if selected:
        dl.add_rect_filled(imgui.ImVec2(a.x + INSET, a.y + 1), imgui.ImVec2(b.x - INSET, b.y - 1),
                           ui.u32(SELECTED), 6.0)
    mid = (a.y + b.y) / 2
    x, right = a.x + PAD, b.x - PAD
    lead = look.thumb_w                         # every kind's mark is centred in the same room
    if e.kind == NODE:
        hue = e.hue or (ui.DIM.x, ui.DIM.y, ui.DIM.z)
        c = imgui.ImVec4(hue[0], hue[1], hue[2], 0.35 if e.quiet else 1.0)
        dl.add_rect_filled(imgui.ImVec2(x + (lead - SWATCH) / 2, mid - SWATCH / 2),
                           imgui.ImVec2(x + (lead + SWATCH) / 2, mid + SWATCH / 2), ui.u32(c), 3.0)
    elif e.kind == PATCH:
        th = lead * 9 / 16
        p0, p1 = imgui.ImVec2(x, mid - th / 2), imgui.ImVec2(x + lead, mid + th / 2)
        client = ui_client.of(panel)
        tex = client.picture("patch", e.key) if client is not None else None
        if tex is None:
            dl.add_rect_filled(p0, p1, ui.u32(ui_media.DEAD), 3.0)
            wants.append(e.key)
        else:
            ui_media._image_cover(dl, tex, p0, p1, 3.0)
    elif ui_kit.ready() and e.icon:
        ui_kit.mod("draw").icon(dl, e.icon, x + (lead - ICON) / 2, mid - ICON / 2, ICON,
                                (ui.DIM.x, ui.DIM.y, ui.DIM.z, 1.0))
    x += lead + GAP
    if tag:
        right -= _width(e.kind, ui.FONT_MICRO, "micro")
        _text(dl, right, mid - ui.FONT_MICRO / 2 - 1, e.kind, ui.FONT_MICRO, ui.LINE if not selected
              else ui.FAINT, "micro")
        right -= GAP
    if e.hint:
        if e.kind == COMMAND:
            right -= _cap(dl, right, mid, e.hint)
        else:
            right -= _width(e.hint, ui.FONT_MICRO, "micro")
            _text(dl, right, mid - ui.FONT_MICRO / 2 - 1, e.hint, ui.FONT_MICRO,
                  ui.RED if e.lit else ui.FAINT, "micro")
        right -= GAP
    query = _state(panel)["query"]
    y = mid - look.label_px / 2 - 1
    x += _label(dl, x, y, e.label, look.label_px, query, right - x, e.quiet) + GAP
    if e.detail and right - x > 40.0:
        px = look.label_px * DETAIL
        _text(dl, x, mid - px / 2 - 1, _fit(e.detail, px, right - x), px, ui.FAINT)
    if imgui.is_item_hovered():
        imgui.set_mouse_cursor(imgui.MouseCursor_.hand)
    return hit


def _field(panel, st: dict, look: Look, x: float, y: float, w: float) -> None:
    """The field's row: Lucide's search, the field itself, and at its right
    end the scope's prefix on a cap, or esc."""
    dl = imgui.get_window_draw_list()
    mid = y + look.field_h / 2
    at = x + PAD
    if ui_kit.ready():
        ui_kit.mod("draw").icon(dl, "search", at, mid - ICON / 2, ICON,
                                (ui.FAINT.x, ui.FAINT.y, ui.FAINT.z, 1.0))
        at += ICON + GAP
    right = x + w - PAD
    right -= _cap(dl, right, mid, "esc") + GAP

    def typed(data) -> int:
        # a scope's prefix typed first goes to that scope and leaves the field
        buf = data.buf or ""
        to = PREFIX.get(buf[:1])
        if to is not None:
            data.delete_chars(0, 1)
            st["scope"], st["rows"] = to, None
        return 0

    if st["focus"] > 0:
        st["focus"] -= 1
        imgui.set_keyboard_focus_here()
    imgui.push_font(ui._FONTS["ui"], look.field_px)
    clear = imgui.ImVec4(0, 0, 0, 0)
    for col in (imgui.Col_.frame_bg, imgui.Col_.frame_bg_hovered, imgui.Col_.frame_bg_active,
                imgui.Col_.nav_cursor):
        imgui.push_style_color(col, clear)
    imgui.push_style_var(imgui.StyleVar_.frame_padding, imgui.ImVec2(0.0, 0.0))
    imgui.push_style_var(imgui.StyleVar_.frame_border_size, 0.0)
    imgui.set_cursor_screen_pos(imgui.ImVec2(at, mid - imgui.get_text_line_height() / 2))
    imgui.set_next_item_width(right - at)
    was = st["query"]
    # (an id per scope switch: a field made anew is the one way its text is put from here)
    imgui.push_id(st["drop"])
    _entered, query = imgui.input_text_with_hint(
        QUERY_ID, HINTS[st["scope"]], was, imgui.InputTextFlags_.callback_edit, typed)
    imgui.pop_id()
    imgui.pop_style_var(2)
    imgui.pop_style_color(4)
    imgui.pop_font()
    if query != was:
        st.update(query=query, sel=0, seek=True, engaged=True, sel_at=imgui.get_time())


def _scopes(st: dict, x: float, y: float, w: float) -> None:
    """The scope chips: each its word and its prefix, the one up lit."""
    dl = imgui.get_window_draw_list()
    at = x + PAD
    for scope in SCOPES:
        word = SCOPE_WORDS[scope]
        pre = PREFIX_OF.get(scope, "")
        ww = _width(word, ui.FONT_MICRO + 1, "ui")
        pw = _width(pre, ui.FONT_MICRO, "micro") + 6.0 if pre else 0.0
        cw, ch = ww + pw + 16.0, SCOPE_H - 8.0
        imgui.set_cursor_screen_pos(imgui.ImVec2(at, y))
        hit = imgui.invisible_button(f"##command.scope.{scope}", imgui.ImVec2(cw, ch))
        on = scope == st["scope"]
        if on or imgui.is_item_hovered():
            dl.add_rect_filled(imgui.ImVec2(at, y), imgui.ImVec2(at + cw, y + ch),
                               ui.u32(CAP_FILL if on else SELECTED), ch / 2)
        ty = y + (ch - ui.FONT_MICRO - 1) / 2 - 1
        _text(dl, at + 8.0, ty, word, ui.FONT_MICRO + 1, ui.TEXT if on else ui.DIM)
        if pre:
            _text(dl, at + 8.0 + ww + 6.0, ty + 1, pre, ui.FONT_MICRO, ui.FAINT, "micro")
        if hit and not on:
            _scope(st, scope)
        at += cw + 4.0
    tab = "tab"
    _cap(dl, x + w - PAD, y + (SCOPE_H - 8.0) / 2, tab, ui.FAINT)


def _footer(st: dict, sel: Entry | None, n: int, x: float, y: float, w: float) -> None:
    """The keys, and how many rows there are."""
    dl = imgui.get_window_draw_list()
    dl.add_line(imgui.ImVec2(x, y), imgui.ImVec2(x + w, y), ui.u32(ui.LINE))
    mid = y + FOOT_H / 2
    at = x + PAD
    for cap, words in (("↑↓", "select"), ("enter", VERBS[sel.kind] if sel else "run"),
                       ("esc", "close")):
        cw = _width(cap, ui.FONT_MICRO, "micro") + 2 * CAP_PAD
        _cap(dl, at + cw, mid, cap)
        at += cw + 6.0
        at += _text(dl, at, mid - ui.FONT_MICRO / 2 - 1, words, ui.FONT_MICRO, ui.FAINT,
                    "micro") + 16.0
    count = f"{n} row" + ("" if n == 1 else "s")
    _text(dl, x + w - PAD - _width(count, ui.FONT_MICRO, "micro"), mid - ui.FONT_MICRO / 2 - 1,
          count, ui.FONT_MICRO, ui.FAINT, "micro")


def _list_height(rows: list[Entry | str], look: Look) -> float:
    return sum(HEAD_H if isinstance(r, str) else look.row_h for r in rows)


def as_cards(st: dict, look: Look) -> bool:
    """Are the rows drawn as cards: the patches, no words, a layout that has them."""
    return look.cards and st["scope"] == PATCH and not st["query"].strip()


def _card_w(w: float) -> float:
    return (w - 2 * PAD - (CARD_COLS - 1) * ui_patch_browser.CARD_GAP) / CARD_COLS


def _cards_height(n: int, w: float, look: Look) -> float:
    lines = -(-n // CARD_COLS)
    gap = ui_patch_browser.CARD_GAP
    return HEAD_H + lines * (ui_patch_browser.card_h(_card_w(w)) + gap) + look.row_h * 0.7


def _cards(panel, st: dict, entries: list[Entry], total: int, w: float, look: Look,
           wants: list[str], moved: bool) -> Entry | None:
    """The recent patches as the start screen's cards, then how many more a
    word would search. The card clicked, or None."""
    dl = imgui.get_window_draw_list()
    c = imgui.get_cursor_screen_pos()
    _text(dl, c.x + PAD, c.y + HEAD_H - ui.FONT_MICRO - 5.0,
          ui_patch_browser.START_HEAD.upper(), ui.FONT_MICRO - 1.0, ui.FAINT, "micro")
    cw, gap = _card_w(w), ui_patch_browser.CARD_GAP
    ch = ui_patch_browser.card_h(cw)
    picked = None
    for k, e in enumerate(entries):
        imgui.set_cursor_screen_pos(imgui.ImVec2(c.x + PAD + (k % CARD_COLS) * (cw + gap),
                                                 c.y + HEAD_H + (k // CARD_COLS) * (ch + gap)))
        if ui_patch_browser._card(panel, e.key, cw, wants, k == st["sel"], "command.card",
                                  CARD_TIP):
            picked = e
        if imgui.is_item_hovered() and moved:
            st["sel"] = k
    lines = -(-len(entries) // CARD_COLS)
    y = c.y + HEAD_H + lines * (ch + gap)
    _text(dl, c.x + PAD, y + 2.0, MORE.format(n=total), ui.FONT_MICRO, ui.FAINT, "micro")
    imgui.set_cursor_screen_pos(imgui.ImVec2(c.x, y))
    imgui.dummy(imgui.ImVec2(w, look.row_h * 0.7))
    return picked


def draw(panel) -> None:
    """Each frame: the palette while it is up, from the frame after its key."""
    st = _state(panel)
    ask = st["ask"]
    st["ask"] = None
    if ask is not None and not st["open"] and not imgui.is_popup_open(
            "", imgui.PopupFlags_.any_popup_id):
        _open(panel, ask)
    if not st["open"]:
        return
    now_style = style(panel)
    look = LOOKS[now_style]
    rows = rows_of(panel)
    entries = [r for r in rows if isinstance(r, Entry)]
    total = len(entries)
    cards = as_cards(st, look) and bool(entries)
    if cards:
        entries = entries[:CARDS]
    st["sel"] = min(st["sel"], max(len(entries) - 1, 0))
    sel = entries[st["sel"]] if entries else None

    vp = imgui.get_main_viewport()
    w = min(look.width, vp.size.x - 2 * EDGE)
    content = _list_height(rows, look) if rows else look.row_h
    if cards:
        content = _cards_height(len(entries), w, look)
    most = max(look.row_h * 3, min(look.rows * look.row_h, vp.size.y * 0.6))
    if cards:
        most = content
    list_h = min(content, most) + INSET
    top_pad = look.round if now_style == TOP else 0.0   # its top corners are past the window's edge
    h = top_pad + look.field_h + SCOPE_H + 1.0 + list_h + (FOOT_H if look.footer else 0.0)
    ease = min(1.0, (imgui.get_time() - st["opened_at"]) / OPEN_S)
    ease = 1.0 - (1.0 - ease) ** 3
    rise = (1.0 - ease) * OPEN_RISE
    if now_style == TOP:
        pos = imgui.ImVec2(vp.pos.x + (vp.size.x - w) / 2, vp.pos.y - top_pad - rise)
    else:
        pos = imgui.ImVec2(vp.pos.x + (vp.size.x - w) / 2, vp.pos.y + vp.size.y * FLOAT_AT - rise)
    imgui.set_next_window_pos(pos, imgui.Cond_.always)
    imgui.set_next_window_size(imgui.ImVec2(w, h))
    F = imgui.WindowFlags_
    flags = (F.no_title_bar | F.no_resize | F.no_move | F.no_saved_settings | F.no_scrollbar
             | F.no_scroll_with_mouse)
    imgui.push_style_var(imgui.StyleVar_.alpha, imgui.get_style().alpha * (0.4 + 0.6 * ease))
    imgui.push_style_var(imgui.StyleVar_.window_padding, imgui.ImVec2(0.0, 0.0))
    imgui.push_style_var(imgui.StyleVar_.window_rounding, look.round)
    imgui.push_style_var(imgui.StyleVar_.popup_rounding, look.round)
    imgui.push_style_var(imgui.StyleVar_.item_spacing, imgui.ImVec2(0.0, 0.0))
    if now_style == FLOAT:
        imgui.push_style_color(imgui.Col_.modal_window_dim_bg, DIM)
        opened, _ = imgui.begin_popup_modal(POPUP, None, flags)
        imgui.pop_style_color()
    else:
        opened = imgui.begin_popup(POPUP, flags)
    if not opened:                      # closed, by itself (a click beside it) or by another popup
        imgui.pop_style_var(5)
        close(panel)
        return
    acted = shut = False
    x, y = pos.x, pos.y + top_pad
    _field(panel, st, look, x, y, w)
    _scopes(st, x, y + look.field_h, w)
    dl = imgui.get_window_draw_list()
    rule = y + look.field_h + SCOPE_H
    dl.add_line(imgui.ImVec2(x, rule), imgui.ImVec2(x + w, rule), ui.u32(ui.LINE))

    io = imgui.get_io()
    if cards:
        for key, dx, dy in ui_patch_browser.ARROWS:
            if imgui.is_key_pressed(key, True):
                st["sel"] = ui_patch_browser.stepped(st["sel"], len(entries), CARD_COLS, dx, dy)
                st["focus"] = 1         # imgui's own ↑ ↓ leave the field: it takes them back
    else:
        for key, by in ((imgui.Key.down_arrow, 1), (imgui.Key.up_arrow, -1)):
            if imgui.is_key_pressed(key, True):
                _step(st, rows, by)
                st["focus"] = 1
    if imgui.is_key_pressed(imgui.Key.tab, False):
        at = SCOPES.index(st["scope"])
        _scope(st, SCOPES[(at + (-1 if io.key_shift else 1)) % len(SCOPES)])
    if (imgui.is_key_pressed(imgui.Key.backspace, False) and not st["query"]
            and st["scope"] != ALL):
        _scope(st, ALL)
    entered = (imgui.is_key_pressed(imgui.Key.enter, False)
               or imgui.is_key_pressed(imgui.Key.keypad_enter, False))
    if _again(imgui.Key.p) and st["scope"] != PATCH:
        _scope(st, PATCH)
    elif _again(imgui.Key.k) or imgui.is_key_pressed(imgui.Key.escape, False) or st["shut"]:
        shut = True

    imgui.set_cursor_screen_pos(imgui.ImVec2(x, rule + 1.0))
    wants: list[str] = []
    picked = None
    moved = io.mouse_delta.x != 0.0 or io.mouse_delta.y != 0.0
    if imgui.begin_child("##command.list", imgui.ImVec2(w, list_h)):
        k = 0
        tag = st["scope"] == ALL
        ldl = imgui.get_window_draw_list()
        if not rows:
            c = imgui.get_cursor_screen_pos()
            _text(ldl, c.x + PAD, c.y + (look.row_h - ui.FONT_BASE) / 2,
                  f"nothing answers “{st['query']}”", ui.FONT_BASE, ui.FAINT)
        if cards:
            picked = _cards(panel, st, entries, total, w, look, wants, moved)
        for r in () if cards else rows:
            if isinstance(r, str):
                c = imgui.get_cursor_screen_pos()
                _text(ldl, c.x + PAD, c.y + HEAD_H - ui.FONT_MICRO - 5.0, HEADS[r].upper(),
                      ui.FONT_MICRO - 1.0, ui.FAINT, "micro")
                imgui.dummy(imgui.ImVec2(w, HEAD_H))
                continue
            if _row(panel, r, look, k == st["sel"], tag, wants):
                picked = r
            if imgui.is_item_hovered() and moved and k != st["sel"]:
                st["sel"], st["sel_at"] = k, imgui.get_time()
            if k == st["sel"] and st["seek"]:
                if k:
                    imgui.set_scroll_here_y(0.5)
                else:
                    imgui.set_scroll_y(0.0)     # the first row: its heading with it
            k += 1
        st["seek"] = False
    imgui.end_child()
    if look.footer:
        _footer(st, sel, total, x, rule + 1.0 + list_h, w)
    if picked is None and entered:
        picked = sel
    if picked is not None and picked.run is not None:
        picked.run(panel)
        if picked.stay:
            st["rows"] = None
        else:
            acted = shut = True
    beside = (now_style == FLOAT and imgui.is_mouse_clicked(0) and not imgui.is_window_hovered(
        imgui.HoveredFlags_.root_and_child_windows
        | imgui.HoveredFlags_.allow_when_blocked_by_active_item))
    if shut or beside:
        imgui.close_current_popup()
        close(panel, acted)
    imgui.end_popup()
    imgui.pop_style_var(5)
    if wants:
        client = ui_client.of(panel)
        if client is not None:
            client.ask_pictures("patch", wants)
    if st["open"] and look.peek:
        _peek(panel, st, sel, pos.y + h)


def _peek(panel, st: dict, sel: Entry | None, foot: float) -> None:
    """The canvas follows the selection: a node row selected for `PEEK_S`,
    once a word is typed or an arrow pressed, is centred under the palette,
    whose bottom edge is at `foot` on screen, and ringed."""
    if not st["engaged"]:
        return
    if sel is None or sel.kind != NODE or sel.quiet:
        if st["peeked"] is not None:
            ui_graph.spot(panel, None)
        return
    if imgui.get_time() - st["sel_at"] < PEEK_S:
        return
    px = getattr(panel, "canvas_px", None)
    above = max(0.0, foot + PEEK_GAP - px[0][1]) if px else 0.0
    if st["peeked"] == (sel.key, above):
        return
    if ui_graph.frame_on(panel, sel.key, above=above):
        ui_graph.spot(panel, sel.key)
        st["peeked"] = (sel.key, above)
