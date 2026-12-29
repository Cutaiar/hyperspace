"""A right-click menu described once and drawn two ways.

GRAPH's menus were built the way imgui wants them: `menu_item_simple` and
`begin_menu` called in place, each item's action run from inside the `if`
that drew it. dkit's menu is the other shape — it is handed the rows, it
measures them, and it hands back the id that was chosen — and the two
cannot be mixed in one panel, because a dkit panel places its rows by
screen position and an imgui menu item would land wherever the cursor
happened to be.

So a menu is DESCRIBED here and drawn by one of two renderers:

- `draw_imgui` — imgui's own menu items, which is what the panel's param
  menus still use and what the whole of GRAPH used before this;
- `draw_kit` — dkit's `menu.popup`, the measured shadcn panel, with
  submenus (`dkit/menu.py`, SUBMENUS).

A `Menu` is built with the same shape the imgui code had, so the move is
mechanical and reads as the menu it draws:

    m = Menu("graph.cable")
    m.heading(cable_tip(view, c).splitlines()[0])
    with m.sub("insert"):
        for kind in modifiers.KINDS:
            m.item(kind, partial(insert_modifier, panel, c, kind))
    m.item("delete", lambda: disconnect(panel, c), variant="destructive")

**An action runs after the draw, not during it.** A renderer returns the
chosen id and `Menu.pick` runs that row's `on_pick`; the dkit panel cannot
know what was chosen until its rows have been submitted, and the imgui
renderer follows the same order so the two cannot diverge on a menu whose
action edits the very view the menu was built from.

**Ids are the test seam.** A row's id is what follows ``##`` in the imgui
path and the dkit row's hit-target key in the kit path, so
`tests/ui_driver.py` and the graph tests find a row by the same name
either way. Where the imgui code already named one (``spawn.<slug>``,
``route_from.lfo.0``) the builder is given that name; otherwise it is the
label, under its submenu's id, with a counter where a label repeats.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace

from imgui_bundle import imgui

from . import ui, ui_kit

# A heading is drawn in the micro face (the panel's own small label); a note
# is a dimmed line of words. dkit has one row for both — shadcn's menu Label
# — and the difference only shows in the imgui path, where the two are
# `ui._micro` and `imgui.text_disabled` as the menus always drew them.
HEADING, NOTE, SEP, ITEM, SUB = "heading", "note", "sep", "item", "sub"

# A searching menu's flat list (`flat`): a row's path, so a row says what it
# applies to once it is out of the submenu that said it — "pictures › switch",
# Blender's breadcrumbs. The path is the row's `prefix`, drawn dimmed and cut
# before the label is: what is being picked is the LABEL.
CRUMB = " › "
NO_MATCH = "no match"
# How much a match on a row's PATH is worth against one on its own label
# (`score`): enough that "pictures" lists what is under pictures ▸, not
# enough to put a path above a row the query names.
PATH_WEIGHT = 0.9
# A searching panel is capped to the window, less this, so its shadow shows
# and a long list scrolls inside it rather than running off the screen.
SEARCH_MARGIN = 16.0

_ID_CUT = re.compile(r"[^0-9a-zA-Z._:-]+")


def _slug(text: str) -> str:
    """A label as an id: its words, nothing imgui's ``##`` could eat."""
    return _ID_CUT.sub("-", text.strip()).strip("-").lower() or "row"


@dataclass
class Row:
    """One row of a menu, drawn by either renderer."""

    kind: str = ITEM
    id: str = ""
    label: str = ""
    enabled: bool = True
    checked: bool | None = None
    shortcut: str = ""
    variant: str = "default"        # default | destructive
    tip: str = ""
    icon: str = ""
    rows: list = field(default_factory=list)        # a sub's rows
    on_pick: Callable[[], object] | None = None
    # Did the CALLER name this row's id? The imgui renderer then writes
    # `label##id`, as the menus it replaced did at exactly those rows
    # (``spawn.<slug>``, ``route_from.lfo.0``, a param's own id) — and
    # writes the bare label everywhere else, so the panel's param menu
    # submits the labels it always did. The kit's panel keys every row by
    # its id either way.
    named: bool = False
    # Is this row ONLY in the search? A row behind a dialog — every effect
    # file, which the picker shows as tiles rather than as rows — is still
    # something a person types the name of, so the flat list carries it and
    # the menu itself does not (`flat`).
    search_only: bool = False
    # The submenus this row came from, dimmed before its label in a search's
    # flat list ("pictures › " on "switch"); "" everywhere else.
    prefix: str = ""


class Menu:
    """A menu's rows, and the action behind each.

    `key` names the menu for ids and for the popup: the kit's panel is
    keyed by it and every row's id is unique inside it.
    """

    def __init__(self, key: str) -> None:
        self.key = key
        self.hint = ""                       # the search field's placeholder
        self.rows: list[Row] = []
        self._open: list[Row] = []           # the sub being filled
        self._acts: dict[str, Callable[[], object]] = {}
        self._seen: set[str] = set()

    # ---------------------------------------------------------------- build

    def _at(self) -> list[Row]:
        return self._open[-1].rows if self._open else self.rows

    def _id(self, label: str, rid: str | None) -> str:
        """A row's id: the one the caller gave, else the label under the
        submenu it sits in — with a counter where a label repeats, so two
        rows can never answer to one name.

        An id the caller GAVE is absolute: it is not put under the sub it
        sits in. Those are the ids the imgui menus already wrote after
        ``##`` — ``spawn.<slug>``, ``route_from.lfo.0``, a param's own id,
        a pin's — and the tests and the panel driver find rows by them, so
        a submenu must not rename them.
        """
        if rid is not None:
            base = rid
        else:
            base = _slug(label)
            if self._open:
                base = f"{self._open[-1].id}.{base}"
        out, n = base, 2
        while out in self._seen:
            out, n = f"{base}~{n}", n + 1
        self._seen.add(out)
        return out

    def search(self, hint: str) -> None:
        """Say this menu SEARCHES: a field at its head (`hint` its
        placeholder), and a query flattens every row under it to one
        breadcrumbed list, ranked (`flat`).

        The field and its keys are the kit's (`dkit.menu.popup`'s `search`);
        the filter is here, because only this side knows a row's path. The
        imgui renderer has none: it draws the menu it always did.
        """
        self.hint = hint

    def heading(self, text: str) -> None:
        """A label over the rows under it (the subject, usually)."""
        if text:
            self._at().append(Row(HEADING, label=text))

    def note(self, text: str) -> None:
        """A dimmed line of words: what a thing is, or why it cannot be."""
        if text:
            self._at().append(Row(NOTE, label=text))

    def sep(self) -> None:
        """A rule, dropped where it would be the first or a second row."""
        at = self._at()
        if at and at[-1].kind != SEP:
            at.append(Row(SEP))

    def item(self, label: str, on_pick: Callable[[], object] | None = None, *,
             id: str | None = None, enabled: bool = True,
             checked: bool | None = None, shortcut: str = "",
             variant: str = "default", tip: str = "", icon: str = "",
             search_only: bool = False) -> str:
        """One pickable row. Returns its id.

        `search_only`: the row is in the SEARCH's list and not in the menu
        (`Row.search_only`) — what a dialog shows instead of rows, still
        reachable by typing its name.
        """
        rid = self._id(label, id)
        self._at().append(Row(ITEM, rid, label, enabled, checked, shortcut,
                              variant, tip, icon, named=id is not None,
                              search_only=search_only))
        if on_pick is not None:
            self._acts[rid] = on_pick
        return rid

    @contextmanager
    def sub(self, label: str, *, id: str | None = None,
            enabled: bool = True, tip: str = "") -> Iterator[Row]:
        """A submenu. Its rows are what is added inside the `with`.

        A sub that ends up empty is dropped: the menus this replaced wrote
        that as `if not rows or not imgui.begin_menu(...)`, and a submenu
        that opens onto nothing is worse in a panel that measures its rows
        than in one that does not.
        """
        row = Row(SUB, self._id(label, id), label, enabled, tip=tip,
                  named=id is not None)
        self._at().append(row)
        self._open.append(row)
        try:
            yield row
        finally:
            self._open.pop()
            if not row.rows:
                self._at().remove(row)

    # ---------------------------------------------------------------- read

    def empty(self) -> bool:
        """Is there nothing to pick: no item and no sub, headings aside."""
        return not any(r.kind in (ITEM, SUB) for r in self.rows)

    def pick(self, rid: str | None) -> bool:
        """Run the action behind `rid`. True if there was one."""
        fn = self._acts.get(rid or "")
        if fn is None:
            return False
        fn()
        return True

    def walk(self) -> Iterator[Row]:
        """Every row, subs included, depth first — for the tests."""
        def go(rows):
            for r in rows:
                yield r
                yield from go(r.rows)
        yield from go(self.rows)

    def labels(self) -> list[str]:
        """Every pickable row's label, subs included: what a test reads."""
        return [r.label for r in self.walk() if r.kind in (ITEM, SUB)]

    def row(self, *labels: str) -> Row | None:
        """The row at a path of LABELS: `m.row("insert", "effects", "acid")`.

        For the tests, which read a menu the way a person does — by the
        words on the rows — rather than by the ids the builder derives from
        them. Returns None where the path is not there, which is itself
        what a test often wants to assert.
        """
        rows, hit = self.rows, None
        for label in labels:
            hit = next((r for r in rows if r.label == label), None)
            if hit is None:
                return None
            rows = hit.rows
        return hit

    def id_of(self, *labels: str) -> str | None:
        """The id of the row at a path of labels (`row`)."""
        r = self.row(*labels)
        return None if r is None else r.id

    def choose(self, *labels: str) -> bool:
        """Pick the row at a path of labels: what a click on it does."""
        return self.pick(self.id_of(*labels))

    def starting(self, prefix: str) -> Row | None:
        """The first pickable row ANYWHERE whose label starts with
        `prefix` — for a test that knows the words and not the path."""
        return next((r for r in self.walk()
                     if r.kind == ITEM and r.label.startswith(prefix)), None)


# ------------------------------------------------------------------- search

def _walk_paths(rows: list[Row], path: tuple[str, ...] = ()):
    """Every pickable LEAF under `rows`, with the submenu labels above it."""
    for r in rows:
        if r.kind == SUB:
            yield from _walk_paths(r.rows, (*path, r.label))
        elif r.kind == ITEM:
            yield path, r


def crumbs(path: tuple[str, ...]) -> str:
    """The dimmed lead-in a row out of `path` carries: its submenus, in
    order, ending in the separator before its own label."""
    return (CRUMB.join(path) + CRUMB) if path else ""


def score(path: tuple[str, ...], label: str, query: str) -> float:
    """How well a row answers `query`; 0 for not at all.

    cmdk's `commandScore` (`dkit.comp_command`), which is a ranked
    SUBSEQUENCE match — "sw" finds "switch", "dod" puts "Dodecahedron"
    above "Great Dodecahedron" — asked twice: on the row's own label and on
    its whole path. The label's answer wins, because that is the word the
    person is typing; the path still matches, so "pictures" finds every row
    under pictures ▸, a little below a row called that.
    """
    from .dkit.comp_command import command_score
    whole = " ".join((*path, label))
    return max(command_score(label, query), PATH_WEIGHT * command_score(whole, query))


def flat(m: Menu, query: str) -> list[Row]:
    """`m`'s rows as ONE list for `query`: every leaf under it, ranked,
    carrying the path it came from as its dimmed prefix (`crumbs`).

    Headings, notes and rules go: they belong to the shape the search has
    just dissolved. A row's id does not change, so the action behind it is
    still `Menu.pick`'s and a test still finds it by the name it had. A
    query that leaves nothing gives one note (`NO_MATCH`), because a panel
    of no rows reads as a panel that failed to open.
    """
    hits = []
    for path, r in _walk_paths(m.rows):
        s = score(path, r.label, query)
        if s > 0.0:
            hits.append((s, Row(ITEM, r.id, r.label, r.enabled, r.checked,
                                r.shortcut, r.variant, r.tip, r.icon,
                                named=r.named, prefix=crumbs(path))))
    hits.sort(key=lambda h: -h[0])              # stable: ties keep menu order
    return [r for _s, r in hits] or [Row(NOTE, label=NO_MATCH)]


def shown(rows: list[Row]) -> list[Row]:
    """`rows` as the MENU draws them: without the search-only ones."""
    out = []
    for r in rows:
        if r.search_only:
            continue
        out.append(replace(r, rows=shown(r.rows)) if r.kind == SUB else r)
    return [r for r in out if r.kind != SUB or r.rows]


# -------------------------------------------------------------------- imgui

def draw_imgui(m: Menu) -> str | None:
    """Draw `m` with imgui's own menu items, inside an open popup.

    The renderer the panel's param menus use, and GRAPH's fallback with
    ``HYPERSPACE_KIT=0``. Returns the chosen id, having run its action.
    """
    # the search-only rows are the SEARCH's (`Row.search_only`), and this
    # renderer has no search: it draws the menu it always drew
    rid = _rows_imgui(shown(m.rows))
    m.pick(rid)
    return rid


def _rows_imgui(rows: list[Row]) -> str | None:
    out = None
    for r in rows:
        if r.kind is SEP or r.kind == SEP:
            imgui.separator()
        elif r.kind == HEADING:
            ui._micro(r.label)
        elif r.kind == NOTE:
            imgui.text_disabled(r.label)
        elif r.kind == SUB:
            if imgui.begin_menu(_label_imgui(r), r.enabled):
                out = _rows_imgui(r.rows) or out
                imgui.end_menu()
            _tip_imgui(r)
        elif r.checked is None and not r.shortcut:
            # `menu_item_simple`, which is what these rows were drawn with
            # before they were described: a plain row has no tick and no
            # shortcut, and the tests that read the panel's param menu
            # watch this call by name.
            if imgui.menu_item_simple(_label_imgui(r), enabled=r.enabled):
                out = r.id
            _tip_imgui(r)
        else:
            hit, _ = imgui.menu_item(_label_imgui(r), r.shortcut,
                                     bool(r.checked), r.enabled)
            if hit:
                out = r.id
            _tip_imgui(r)
    return out


def _label_imgui(r: Row) -> str:
    """A row's imgui label: ``label##id`` where the caller named the id,
    the bare label otherwise (`Row.named`)."""
    label = f"{r.prefix}{r.label}"
    return f"{label}##{r.id}" if r.named else label


def _tip_imgui(r: Row) -> None:
    # `allow_when_disabled`: a refused row's tooltip is the whole reason it
    # is drawn rather than left out
    if r.tip and imgui.is_item_hovered(imgui.HoveredFlags_.allow_when_disabled):
        ui.tooltip(r.tip)


# ---------------------------------------------------------------------- dkit

def kit_items(rows: list[Row]):
    """`rows` as dkit menu items (`dkit.menu.Item`), subs and all."""
    M = ui_kit.mod("menu")
    out = []
    for r in rows:
        if r.kind == SEP:
            out.append(M.sep())
        elif r.kind in (HEADING, NOTE):
            out.append(M.heading(r.label))
        elif r.kind == SUB:
            out.append(M.Item(id=r.id, label=r.label, enabled=r.enabled,
                              items=tuple(kit_items(r.rows))))
        else:
            out.append(M.Item(id=r.id, label=r.label, icon=r.icon,
                              shortcut=r.shortcut, variant=r.variant,
                              checked=r.checked, enabled=r.enabled,
                              prefix=r.prefix))
    return out


def draw_kit(panel, m: Menu, at: tuple[float, float] | None = None,
             anchor: tuple[float, float, float, float] | None = None) -> str | None:
    """Draw `m` as dkit's ContextMenu panel at `at` (screen px).

    The popup is ImGui's — `imgui.open_popup(m.key)` is the caller's, on the
    gesture — and everything inside it is the kit's: the measured panel, the
    rows, the submenus and the keyboard (`dkit/menu.py`). Returns the chosen
    id, having run its action.

    Placement is `comp_context_menu.place_at_pointer`, the measured law for
    a panel opened at a pointer rather than against a trigger, so a menu on
    the canvas lands where the one on the side pane would. A menu a control
    opened gives `anchor`, that control's rect (x, y, w, h), in place of
    `at`: it hangs under the control, their right edges in line
    (`rect.place_popover`), wherever the pointer pressed it.

    A menu that SEARCHES (`Menu.search`) is drawn with the field at its head
    and, while anything has been typed, with the flat ranked list in place of
    its own rows (`flat`). The query is read here, before the rows are made,
    because the kit's panel owns the field and this side owns what a row
    means. Such a panel is capped to the window and its rows scroll: a
    search can leave more rows than any menu was shaped for, and a panel that
    grew to the window on the first letter would not read as a menu at all.
    """
    CX, M = ui_kit.mod("comp_context_menu"), ui_kit.mod("menu")
    B = ui_kit.mod("box")
    kit = ui_kit.begin(panel)
    hint = m.hint or None
    query = M.query(kit, m.key) if hint else ""
    items = kit_items(flat(m, query) if query else shown(m.rows))
    max_h = min(M.search_max_h(hint),
                max(kit.viewport.h - 2.0 * SEARCH_MARGIN, M.SEARCH_H)) if hint else None
    if imgui.is_popup_open(m.key):
        w, h = M.panel_size(kit, items, CX.MIN_W, search=hint, max_h=max_h)
        px, py = at if at is not None else (0.0, 0.0)
        if anchor is not None:
            R = ui_kit.mod("rect")
            panel_rect = R.place_popover(R.Rect(*anchor), w, h, kit.viewport)[0]
        else:
            panel_rect = CX.place_at_pointer(px, py, w, h, kit.viewport)
        imgui.set_next_window_pos(imgui.ImVec2(panel_rect.x, panel_rect.y))
    rid = M.popup(kit, m.key, items, min_w=CX.MIN_W,
                  row_id=lambda it, i: it.id or f"{m.key}.{i}",
                  search=hint, max_h=max_h)
    _tips_kit(kit, m, items, B, M, M.head_h(hint))
    m.pick(rid)
    return rid


def _tips_kit(kit, m: Menu, items, B, M, head: float = 0.0) -> None:
    """The tooltip of whichever row the pointer is on, in any open panel.

    dkit's rows carry no tooltip of their own, and a row's rect is only
    known once the stride has walked to it — so the stride is walked here,
    off `menu.LAST_RECT`, which is where every panel says it was drawn. The
    tooltip itself is the panel's own (`ui.tooltip`): an imgui tooltip
    window sits above the popup stack, where a tooltip drawn into the
    panel's draw list would be clipped to the panel.

    A row with no tip of its own gets one when its LABEL did not fit: the
    panel is capped at `menu.MAX_W` and a long row is ellipsised there, so
    the words that were cut have to be reachable. The graph's refusals are
    what need it — "faces pattern: Faces pattern is in the graph already:
    drag it onto the cable" is a whole sentence on one row.
    """
    tips = {r.id: r.tip for r in m.walk() if r.tip}
    mouse = imgui.get_mouse_pos()
    for key, rect in list(M.LAST_RECT.items()):
        if not key.startswith(m.key):
            continue
        rows = _rows_at(items, key, m.key)
        if rows is None:
            continue
        x, y, w, _h = rect
        inset = M.PAD + (0.0 if key == m.key else M.SUB_BORDER)
        # the search field sits above the TOP panel's rows, and nothing
        # above a submenu's
        iy = y + inset + (head if key == m.key else 0.0)
        for it in rows:
            rh = M.row_h(it)
            if x <= mouse.x < x + w and iy <= mouse.y < iy + rh:
                tip = tips.get(getattr(it, "id", "")) or _cut_label(kit, it, w - 2 * inset, M)
                if tip:
                    ui.tooltip(tip)
                return
            iy += rh


def _cut_label(kit, it, cw: float, M) -> str:
    """The row's whole label, where the panel's cap cut it; "" otherwise."""
    label = f'{getattr(it, "prefix", "")}{getattr(it, "label", "")}'
    if not label or getattr(it, "kind", "item") == "sep":
        return ""
    D = ui_kit.mod("draw")
    size = 12 if getattr(it, "kind", "item") == "label" else 14
    variant = "medium" if getattr(it, "kind", "item") == "label" else "regular"
    # `label_room` has already taken the prefix off, and `label` carries it:
    # give it back, so the row is only "cut" when the two together do not fit
    room = M.label_room(it, cw, kit) if size == 14 else cw - 2 * M.ITEM_PAD_X
    room += D.text_w(getattr(it, "prefix", ""), kit.faces, "regular", 14)
    return label if D.text_w(label, kit.faces, variant, size) > room + 0.5 else ""


def _rows_at(items, key: str, root: str):
    """The items of the panel keyed `key`: the root's, or a sub's, found by
    walking the ``parent>id`` key `dkit.menu` builds for a submenu."""
    if key == root:
        return items
    rest = key[len(root):].lstrip(">")
    rows = items
    for step in rest.split(">"):
        hit = next((it for it in rows
                    if getattr(it, "id", "") == step and getattr(it, "items", ())), None)
        if hit is None:
            return None
        rows = list(hit.items)
    return rows
