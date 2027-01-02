"""The panel's navigation, and the bindings that move it.

Navigation is the panel's own state (DECISIONS, "Navigation is each panel's
own UI state"): the section the side pane shows (`Panel.page`, an index into
`ui.PAGE_KEYS`) and its history, whether the panel, the cheat sheet, the
desk diagram and the pad diagram are up, and the pad diagram's readout. None
of it is a param of the engine's registry, and the engine's binding table
holds no row on it: the panel keeps its own rows and acts on them itself.

- **Targets** (`TARGETS`): what a row can move, by id (``ui.panel`` …
  ``ui.tab.next``, ``ui.deck.other`` / ``on_air`` / ``off_air``). A ``set`` on ``ui.page`` names a slot of `ui.PAGE_KEYS`
  by index, which is why that list is append-only.
- **The table** (`Table`): the panel's rows, the factory's (`factory`) under the
  differences ``<home>/navigation.json`` holds (`SCHEMA`, `merged`). A row of
  the file stands in place of each factory row on its source (`on_source`:
  the same key and modifiers, or the same desk or pad control on a layer
  both hear), every other factory row loads beside the file's, and a row
  with ``enabled`` false switches the factory's on its source off: it acts
  on nothing, lights and claims nothing, and holds its chord as an engine's
  disabled row does. So no file, an empty one and one that repeats the
  factory's rows are the same table, and a factory row this build adds
  reaches a machine whose file was written before it. A file this build does
  not read is refused in words and left as it is, and the factory's stand
  in. The panel never writes it; `tools/migrate_library.py` writes the
  differences (`differences`) the panel rows of an old binding table make.
- **Keys** (`keys`): the panel's key rows, each frame, from the edges of its
  window's keys (`ui_keys.Reader`). A chord is settled over the panel's rows and the
  engine's on the same key together, as one table would: ``key:B`` and
  ``key:SHIFT+B`` never hear each other's press, whichever table holds each.
- **Desk and pad** (`frame`): a desk note or a pad button pressed reaches
  the panel as the control API's ``pressed`` event (`PanelClient.take_presses`),
  and a row on it acts as a key's does. A row on a layer hears the press only
  with that layer up on its desk. An LED row lights its note through the
  API's ``light`` (`lights`), where no engine row draws the control, and
  each control a row is on is the panel's through the API's ``claim``
  (`claims`), so a Learn onto it is refused in words.

A row's op is one of `OPS`, acting as the engine's ops act on a param
(`routing.move`): ``toggle`` flips a switch, steps a choice round its end and
fires a trigger; ``step`` moves a choice by its value and stops at its ends,
flips a switch when its value is not 0, and fires a trigger; ``set`` puts a
switch or a choice at its value and fires a trigger; ``fire`` fires a
trigger and leaves a switch or a choice alone."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import glfw
from imgui_bundle import imgui

from . import ui, ui_client, ui_pad_views
from .navtable import (
    MODIFIERS,
    TARGETS,
    Row,
    Table,
    Target,
    factory,
)
from .surface import Command


def tip(t: Target) -> str:
    """`t`'s tooltip: the pad view's is `ui_pad_views.VIEW_TIP`, read when drawn
    (that module imports the panel, so not when this one is made)."""
    return ui_pad_views.VIEW_TIP if t.id == "ui.pad_view" else t.tip


# a toggle target → the panel attribute that holds it
_FLAGS = {"ui.panel": "open", "ui.cheatsheet": "cheatsheet", "ui.desk": "desk",
          "ui.pad_diagram": "pad_diagram", "ui.side": "side_open", "ui.rail": "rail_open"}
_UP = ("ui.side", "ui.rail")       # …and the ones up on a panel that holds no such attribute


def names(nid: str) -> tuple[str, ...]:
    """An enum target's choices, in order."""
    if nid == "ui.pad_view":
        return tuple(ui_pad_views.VIEW_LABELS)
    if nid == "ui.page":
        return tuple(ui.PAGE_KEYS)
    return ()


def value(panel: Any, nid: str) -> Any:
    """Where target `nid` stands on `panel`: a switch's bool, a choice's index."""
    if nid in _FLAGS:
        return bool(getattr(panel, _FLAGS[nid], nid in _UP))
    if nid == "ui.pad_view":
        return int(panel.__dict__.get("pad_view", 0) or 0)
    if nid == "ui.page":
        return int(getattr(panel, "page", 0) or 0)
    return None


def put(panel: Any, nid: str, v: Any) -> None:
    """Target `nid` to `v`: a switch on or off, a choice by index (one out of
    range is no choice, and nothing moves)."""
    if nid in _FLAGS:
        setattr(panel, _FLAGS[nid], bool(v))
        return
    k = int(v)
    if not 0 <= k < len(names(nid)):
        return
    if nid == "ui.pad_view":
        panel.pad_view = k
    elif nid == "ui.page":
        go(panel, k)


def go(panel: Any, k: int) -> None:
    """The side pane shows `ui.PAGE_KEYS[k]` from the next draw (`Panel.go_page`)."""
    go_page = getattr(type(panel), "go_page", None)
    if go_page is not None:
        go_page(panel, k)
    else:
        panel.page = int(k)


def fire(panel: Any, nid: str) -> None:
    """A trigger target: a section of the tab row by its place, a step along
    it, the command palette (``ui.command``, ``ui.command.patches``:
    `ui_command.toggle`), or the panel to another deck (``ui.deck.<which>``, `ui_decks.deck_for`;
    nothing with no meta controller, or on that deck already)."""
    from . import ui_switcher  # (late: it imports the pane, which imports the panel)
    if nid.startswith("ui.deck."):
        from . import ui_decks, ui_graph  # (late, as above)
        decks = ui_decks.now(panel)
        to = None if decks is None else ui_decks.deck_for(decks, nid.rpartition(".")[2])
        if to is not None:
            ui_graph.go_deck(panel, to)
        return
    if nid.startswith("ui.command"):
        from . import ui_command  # (late, as above)
        ui_command.toggle(panel, ui_command.PATCH if nid.endswith(".patches") else ui_command.ALL)
        return
    tail = nid.rpartition(".")[2]
    if tail.isdigit():
        ui_switcher.pick(panel, int(tail))
    elif tail in ("prev", "next"):
        ui_switcher.step(panel, -1 if tail == "prev" else 1)


# ---- rows ----

def table_of(panel: Any) -> Table:
    """The panel's table: the one its host loaded (`app.main`), else the factory's."""
    got = panel.__dict__.get("nav")
    if got is None or not hasattr(got, "rows"):      # (one made before a reload is kept)
        got = panel.__dict__["nav"] = Table(factory())
    return got


def act(panel: Any, row: Row) -> None:
    """One press of `row` (`OPS`); a disabled row or one on no target acts on nothing."""
    t = TARGETS.get(row.target)
    if t is None or not row.enabled:
        return
    if t.kind == "trigger":
        fire(panel, t.id)
        return
    if row.op == "fire":
        return
    v = value(panel, t.id)
    if t.kind == "toggle":
        if row.op == "set":
            put(panel, t.id, bool(row.value))
        elif row.op == "toggle" or int(row.value):
            put(panel, t.id, not v)
        return
    n = len(names(t.id))
    if row.op == "set":
        put(panel, t.id, int(row.value))
    elif row.op == "toggle" and n:
        put(panel, t.id, (v + 1) % n)
    elif row.op == "step" and n:
        put(panel, t.id, min(max(v + int(row.value), 0), n - 1))


# ---- each frame ----

def key_chords(panel: Any) -> list[tuple[str, frozenset[str]]]:
    """The panel's key rows as (key name, modifiers), for the engine's own
    rows to settle a chord with (`Router.keys`); none for no panel."""
    if panel is None:
        return []
    return table_of(panel).chords()


def keys(panel: Any, edges: Any, beside: Iterable[tuple[str, frozenset[str]]] = ()) -> None:
    """The panel's key rows for one frame. `edges` is the panel window's keys
    (`ui_keys.Reader`): pressed(glfw key), an edge asked once, and shift() /
    super() / control(). `beside`: the engine's key rows as (key name, modifiers).
    On a pressed key a row fires when its modifiers equal the held
    modifiers some row on the key, of either table, names."""
    by_name = _by_key(panel)
    if not by_name:
        return
    beside = list(beside)
    held: frozenset[str] | None = None
    for name in by_name:
        code = getattr(glfw, f"KEY_{name}", None)
        if code is None or not edges.pressed(code):
            continue
        if held is None:
            held = frozenset(m for m in MODIFIERS if getattr(edges, m.lower(), bool)())
        for r in _chord(by_name, name, held, beside):
            act(panel, r)


def _by_key(panel: Any) -> dict[str, list[tuple[frozenset[str], Row]]]:
    by_name: dict[str, list[tuple[frozenset[str], Row]]] = {}
    for r in table_of(panel).rows:
        k = r.key
        if k is not None:
            by_name.setdefault(k[0], []).append((k[1], r))
    return by_name


def _chord(by_name: dict[str, list[tuple[frozenset[str], Row]]], name: str,
           held: frozenset[str], beside: Iterable[tuple[str, frozenset[str]]]) -> list[Row]:
    """The panel's rows on key `name` a press with `held` fires: those whose
    modifiers equal the held ones some row on the key, of either table, names."""
    rows = by_name.get(name, [])
    used = set().union(*(m for n, m in beside if n == name), *(m for m, _ in rows))
    chord = held & used
    return [r for mods, r in rows if mods == chord]


def fires(panel: Any, name: str, held: Iterable[str],
          beside: Iterable[tuple[str, frozenset[str]]] = ()) -> bool:
    """Does an enabled row of the panel's own fire on key `name` (a GLFW name)
    pressed with `held` modifiers, its chord settled with the engine's rows
    (`beside`)? A panel key of its own stands down where it does."""
    held = frozenset(m.upper() for m in held)
    return any(r.enabled for r in _chord(_by_key(panel), name.upper(), held, beside))


def frame(panel: Any) -> None:
    """Once a panel frame, after the client's (`ui_client.frame`): the desk's
    and the pads' presses the engine said (`PanelClient.take_presses`) act on
    the rows that hear them, then the LEDs follow (`lights`)."""
    client = panel.__dict__.get("client")
    if client is None:
        return
    take = getattr(client, "take_presses", None)
    presses = take() if take is not None else []
    rows = [r for r in table_of(panel).rows if r.scheme != "key"]
    for source, layer in presses:
        for r in rows:
            if r.hears(source, layer):
                act(panel, r)
    lights(panel, client, rows)
    claims(panel, client, rows)


# what a row on each target does, as a refused Learn says it
DOES = {"ui.panel": "shows and hides the panel", "ui.cheatsheet": "shows and hides the cheat sheet",
        "ui.desk": "shows and hides the desk diagram",
        "ui.pad_diagram": "shows and hides the pad diagram",
        "ui.side": "shuts and opens the side pane",
        "ui.rail": "shuts and opens the controls rail",
        "ui.pad_view": "steps the pad diagram's view", "ui.page": "shows a section of the side pane",
        "ui.command": "opens the command palette",
        "ui.command.patches": "opens the command palette on the patches"}


def does(row: Row) -> str:
    """What `row` does, in words: "shows and hides the panel"."""
    if row.target == "ui.page" and row.op == "set" and 0 <= int(row.value) < len(ui.PAGE_KEYS):
        return f"shows the side pane's {ui.PAGE_KEYS[int(row.value)]}"
    return DOES.get(row.target, "shows a section of the side pane")


def claims(panel: Any, client: ui_client.PanelClient, rows: Iterable[Row]) -> None:
    """Each desk and pad control an enabled row of the panel's is on, the
    panel's through the API's ``claim``, in the first such row's words: sent
    once for each client the panel has, and again when the engine did not
    take it."""
    who = getattr(getattr(client, "me", None), "id", None)
    st = panel.__dict__.setdefault("_nav_claimed", {})
    if st.get("client") != who:
        st.clear()
        st["client"] = who
    sent = st.setdefault("sources", set())
    for r in rows:
        if not r.enabled or r.source in sent:
            continue
        taken = client.send(Command("claim", r.source, {"words": f"the panel's: {does(r)}"}),
                            label="claim")
        if taken is not False:
            sent.add(r.source)
def lit(panel: Any, row: Row) -> bool:
    """Is `row`'s LED on (`is_lit`); a disabled row's never."""
    return row.enabled and is_lit(panel, row.target, row.op, row.value)


def is_lit(panel: Any, target: str, op: str, v: float = 1.0) -> bool:
    """Is a row's LED on: its switch up, its choice the one a ``set`` names
    (any but the first, else); a trigger's never."""
    t = TARGETS.get(target)
    if t is None or t.kind == "trigger":
        return False
    now = value(panel, t.id)
    if t.kind == "enum" and op == "set":
        return now == int(v)
    return bool(now)


def words(target: str, op: str, v: float = 1.0) -> str:
    """What a row on `target` does, in the panel's words: a ``set`` on a
    choice that choice's name, else the target's label."""
    t = TARGETS.get(target)
    if t is None:
        return target
    choices = names(target)
    if op == "set" and choices and 0 <= int(v) < len(choices):
        return f"{t.label}: {choices[int(v)]}"
    return t.label


def says(row: Any) -> str | None:
    """`words` for a row the desk diagram draws (`ui_desk.text`) when it is
    on a navigation target, else None."""
    target = getattr(row, "target", None)
    return words(target, row.op, row.value) if target in TARGETS else None


def led(panel: Any, row: Any) -> bool | None:
    """Whether a desk diagram's row on a navigation target is lit (an LED
    row while `is_lit`), else None: not the panel's."""
    target = getattr(row, "target", None)
    if target not in TARGETS:
        return None
    return row.feedback == "led" and is_lit(panel, target, row.op, row.value)


def desk_rows(panel: Any, layer: str | None) -> list[Row]:
    """The panel's enabled rows on the first desk's notes that hear with
    `layer` up: what the desk diagram draws beside the engine's (`ui_desk`)."""
    return [r for r in table_of(panel).rows
            if r.enabled and r.head == "note" and r.layer in (None, layer)]


def lights(panel: Any, client: ui_client.PanelClient, rows: Iterable[Row]) -> None:
    """Each desk note's light through the API's ``light``, sent when it
    changes: of the enabled LED rows on a note, an invariant one draws it, else
    the first, whichever layer is up. A light the engine did not take is
    sent again."""
    drawn: dict[str, Row] = {}
    for r in rows:
        if r.feedback != "led" or r.scheme != "note" or not r.enabled:
            continue
        if r.source not in drawn or (r.layer is None and drawn[r.source].layer is not None):
            drawn[r.source] = r
    was = panel.__dict__.setdefault("_nav_lit", {})
    for source, r in drawn.items():
        v = r.on if lit(panel, r) else r.off
        if was.get(source) != v:
            taken = client.send(Command("light", source, {"velocity": v}), label="light")
            if taken is not False:
                was[source] = v


# ---- the controls on the SYSTEM section and the pad's pane ----

def check(panel: Any, nid: str) -> bool:
    """Target `nid`, a switch, as a check with its label: flipped by a
    click. True when flipped."""
    from . import ui_fields, ui_kit
    t = TARGETS[nid]
    on = bool(value(panel, nid))
    if ui_kit.ready():
        flipped = ui_fields.switch_row(panel, nid, t.label, on, tip(t))
    else:
        flipped, _ = imgui.checkbox(f"{t.label}##{nid}", on)
        if tip(t) and imgui.is_item_hovered():
            ui.tooltip(tip(t))
    if flipped:
        put(panel, nid, not on)
    return flipped


def combo(panel: Any, nid: str, width: float = -1) -> bool:
    """Target `nid`, a choice, as a drop-down. True when another is chosen."""
    from . import ui_fields, ui_kit
    t = TARGETS[nid]
    cur, choices = value(panel, nid), names(nid)
    if ui_kit.ready():
        k = ui_kit.begin(panel)
        avail = imgui.get_content_region_avail().x
        w = avail if width == -1 else (avail + width if width < 0 else width)
        fh = imgui.get_frame_height()
        x, y, _, _ = ui_kit.block(fh)
        with ui_kit.mod("uictx").chrome(k):
            got = ui_fields.choice(panel, k, nid, (x, y, w, fh), list(choices), cur, tip(t))
        ui_kit.end_block((x, y, w, fh))
    else:
        imgui.set_next_item_width(width)
        changed, i = imgui.combo(f"##{nid}", cur, list(choices))
        if tip(t) and imgui.is_item_hovered():
            ui.tooltip(tip(t))
        got = i if changed else None
    if got is None or got == cur:
        return False
    put(panel, nid, got)
    return True
