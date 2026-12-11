"""The panel's navigation, and the bindings that move it.

Navigation is the panel's own state (DECISIONS, "Navigation is each panel's
own UI state"): the section the side pane shows (`Panel.page`, an index into
`ui.PAGE_KEYS`) and its history, whether the panel, the cheat sheet, the
desk diagram and the pad diagram are up, and the pad diagram's readout. None
of it is a param of the engine's registry, and the engine's binding table
holds no row on it: the panel keeps its own rows and acts on them itself.

- **Targets** (`TARGETS`): what a row can move, by id. The ids are the ones
  the navigation had as params (``ui.panel`` … ``ui.tab.next``), so a row an
  older ``bindings.json`` held reads here as it was, and a ``set`` on
  ``ui.page`` is still an index into `ui.PAGE_KEYS`, which is append-only.
- **The table** (`Table`): the panel's rows, in ``<home>/navigation.json``
  (`SCHEMA`). With no file the panel has the factory's (`factory`); a file
  this build does not read is refused in words and left as it is, and the
  factory's stand in. The panel never writes it; `tools/migrate_library.py`
  makes it from an older ``bindings.json``'s rows.
- **Keys** (`keys`): the panel's key rows, each frame, from the edges the
  loop reads (`app.frame`). A chord is settled over the panel's rows and the
  engine's on the same key together, as one table would: ``key:B`` and
  ``key:SHIFT+B`` never hear each other's press, whichever table holds each.
- **Desk and pad** (`frame`): a desk note or a pad button pressed reaches
  the panel as the control API's ``pressed`` event (`PanelClient.take_presses`),
  and a row on it acts as a key's does. A row on a layer hears the press only
  with that layer up on its desk. An LED row lights its note through the
  API's ``light`` (`lights`), where no engine row draws the control.

A row's op is one of `OPS`: ``toggle`` flips a switch, steps a choice round
its end and fires a trigger; ``step`` moves a choice by its value, flips a
switch; ``set`` puts a switch or a choice at its value; ``fire`` fires a
trigger."""

from __future__ import annotations

import json
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import glfw
from imgui_bundle import imgui

from . import ui, ui_client, ui_pad_views
from .surface import Command

SCHEMA = "hyperspace.navigation/1"
FILE = "navigation.json"
# the number row: 1–9 the side pane's first nine sections, 0 the tenth
TAB_KEYS = 10
OPS = ("fire", "toggle", "step", "set")
MODIFIERS = ("SHIFT", "SUPER", "CONTROL")
# the APC40's buttons the factory gives the panel: DEVICE ON/OFF, DETAIL VIEW
DEVICE_ON, DETAIL = 0x3B, 0x3E
REFUSED_WORDS = ("{file}: {why} — this build reads " + SCHEMA + " only; the panel's factory "
                 "keys stand in. The file is untouched")


@dataclass(frozen=True)
class Target:
    """One thing a row moves: `kind` ``toggle``, ``enum`` or ``trigger``."""

    id: str
    label: str
    kind: str
    tip: str = ""


def _targets() -> dict[str, Target]:
    out = [
        Target("ui.panel", "Control panel", "toggle"),
        Target("ui.cheatsheet", "Cheat sheet", "toggle",
               "Keys, pad and desk legend, bottom-left of this window."),
        Target("ui.desk", "Desk diagram", "toggle",
               "The APC40 drawn left of the panel: the controls the layer that is up maps lit, "
               "each with the glyph the routing rows print. Hide the panel (H, or the desk's "
               "big chip) and it fills the window, every lit control named."),
        Target("ui.pad_diagram", "Pad diagram", "toggle",
               "The gamepad drawn over the desk, top-left: every control it sends, lit where a "
               "row maps it and named with what it does. A grey label is the app's own hand on "
               "a free axis (turn, zoom, the 4D spin)."),
        Target("ui.pad_view", "Pad view", "enum", ui_pad_views.VIEW_TIP),
        Target("ui.page", "Side pane view", "enum",
               "What the graph's side pane shows, at its full height: a section, or graph for "
               "what is selected on the canvas. ⌘[ / ⌘] step back and forward."),
        *(Target(f"ui.tab.{n}", f"Side pane section {n + 1}", "trigger",
                 f"Show section {n + 1} of the side pane's tab row (the {(n + 1) % 10} key).")
          for n in range(TAB_KEYS)),
        *(Target(f"ui.tab.{word}", f"Side pane {word} section", "trigger",
                 f"Show the section {'before' if by < 0 else 'after'} this one in the side "
                 f"pane's tab row, round the end (the {key} key).")
          for word, by, key in (("prev", -1, "-"), ("next", 1, "="))),
    ]
    return {t.id: t for t in out}


TARGETS = _targets()
# a toggle target → the panel attribute that holds it
_FLAGS = {"ui.panel": "open", "ui.cheatsheet": "cheatsheet", "ui.desk": "desk",
          "ui.pad_diagram": "pad_diagram"}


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
        return bool(getattr(panel, _FLAGS[nid], False))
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
    """A trigger target: a section of the tab row by its place, or a step along it."""
    from . import ui_switcher  # (late: it imports the pane, which imports the panel)
    tail = nid.rpartition(".")[2]
    if tail.isdigit():
        ui_switcher.pick(panel, int(tail))
    elif tail in ("prev", "next"):
        ui_switcher.step(panel, -1 if tail == "prev" else 1)


# ---- rows ----

@dataclass
class Row:
    """One binding of the panel's: `source` as the engine's rows name a
    control (``key:SHIFT+B``, ``note:0:59``, ``note@launch:0:59``,
    ``pad:S``, ``hat:N``), the `target` it moves by `op` and `value`, and,
    on a desk note, the `layer` it hears on (None: both) and its LED's
    velocities when `feedback` is ``led``."""

    source: str
    target: str
    op: str
    value: float = 1.0
    feedback: str | None = None
    layer: str | None = None
    enabled: bool = True
    on: int = 1
    off: int = 0
    # the parsed source, made once: (scheme with its qualifier, the rest)
    head: str = field(default="", init=False, repr=False)
    tail: str = field(default="", init=False, repr=False)

    def __post_init__(self) -> None:
        self.value = float(self.value)
        self.head, _, self.tail = self.source.partition(":")

    @property
    def scheme(self) -> str:
        return self.head.partition("@")[0]

    @property
    def key(self) -> tuple[str, frozenset[str]] | None:
        """A key row's (key name, modifiers), else None."""
        if self.scheme != "key":
            return None
        *mods, name = self.tail.upper().split("+")
        return name, frozenset(mods)

    def hears(self, source: str, layer: str | None) -> bool:
        """Does a press of `source`, read with `layer` up, reach this row?"""
        if self.layer is not None and self.layer != layer:
            return False
        if self.scheme != "note":
            return source == self.source
        head, _, tail = source.partition(":")
        ch, _, number = tail.partition(":")
        mine_ch, _, mine_number = self.tail.partition(":")
        return head == self.head and number == mine_number and mine_ch in ("*", ch)

    def to_json(self) -> dict[str, Any]:
        out: dict[str, Any] = {"source": self.source, "target": self.target, "op": self.op}
        for k, default in (("value", 1.0), ("feedback", None), ("layer", None),
                           ("enabled", True), ("on", 1), ("off", 0)):
            v = getattr(self, k)
            if v != default:
                out[k] = v
        return out

    @classmethod
    def from_json(cls, d: dict[str, Any]) -> Row:
        return cls(str(d["source"]), str(d["target"]), str(d["op"]),
                   float(d.get("value", 1.0)), d.get("feedback"), d.get("layer"),
                   bool(d.get("enabled", True)), int(d.get("on", 1)), int(d.get("off", 0)))


def factory(profile: str = "apc40") -> list[Row]:
    """The panel's rows on a machine with no ``navigation.json``: H the
    panel, the number row the tab row's sections, - and = a step along it;
    on an APC40, DEVICE ON/OFF the panel and DETAIL VIEW the cheat sheet,
    each lit while it is up."""
    rows = [Row("key:H", "ui.panel", "toggle"),
            *(Row(f"key:{(n + 1) % 10}", f"ui.tab.{n}", "fire") for n in range(TAB_KEYS)),
            Row("key:MINUS", "ui.tab.prev", "fire"), Row("key:EQUAL", "ui.tab.next", "fire")]
    if profile == "apc40":
        rows += [Row(f"note:0:{DEVICE_ON}", "ui.panel", "toggle", feedback="led"),
                 Row(f"note:0:{DETAIL}", "ui.cheatsheet", "toggle", feedback="led")]
    return rows


def refusal(data: object) -> str | None:
    """Why `data` is not a navigation table this build reads, or None: a
    ``hyperspace.navigation/1`` document whose rows each name a source, a
    target this panel has and one of `OPS`."""
    if not isinstance(data, dict):
        return "not a navigation table"
    if data.get("schema") != SCHEMA:
        return f"schema {data.get('schema')!r}"
    rows = data.get("bindings")
    if not isinstance(rows, list):
        return "no bindings list"
    for d in rows:
        if not isinstance(d, dict) or not isinstance(d.get("source"), str):
            return "a row that is no source → target"
        if d.get("target") not in TARGETS:
            return f"{d.get('source')} → {d.get('target')}: no such target"
        if d.get("op") not in OPS:
            return f"{d['source']} → {d['target']}: no op {d.get('op')!r} ({', '.join(OPS)})"
    return None


def dumps(rows: Iterable[Row]) -> str:
    """A table's file text: one row per line, as ``bindings.json`` is written."""
    lines = ",\n".join(f"  {json.dumps(r.to_json(), ensure_ascii=False)}" for r in rows)
    return f'{{\n "schema": "{SCHEMA}",\n "bindings": [\n{lines}\n ]\n}}\n'


@dataclass
class Table:
    """The panel's rows and where they came from; `said` is why a file
    was not read ("" when it was, or there was none)."""

    rows: list[Row]
    path: Path | None = None
    said: str = ""

    @classmethod
    def load(cls, path: Path | None, profile: str = "apc40") -> Table:
        """The file at `path`, else the factory's rows; a file this build does
        not read leaves the factory's standing and says why."""
        if path is None or not path.exists():
            return cls(factory(profile), path)
        try:
            data = json.loads(path.read_text())
            why = refusal(data)
        except (OSError, ValueError) as e:
            data, why = None, str(e)
        if why is not None or not isinstance(data, dict):
            said = REFUSED_WORDS.format(file=path.name, why=why)
            print(said, file=sys.stderr)
            return cls(factory(profile), path, said)
        return cls([Row.from_json(d) for d in data["bindings"]], path)


def table_of(panel: Any) -> Table:
    """The panel's table: the one its host loaded (`app.main`), else the factory's."""
    got = panel.__dict__.get("nav")
    if not isinstance(got, Table):
        got = panel.__dict__["nav"] = Table(factory())
    return got


def act(panel: Any, row: Row) -> None:
    """One press of `row` (`OPS`); a disabled row or one on no target acts on nothing."""
    t = TARGETS.get(row.target)
    if t is None or not row.enabled:
        return
    if t.kind == "trigger":
        if row.op != "step":
            fire(panel, t.id)
        return
    v = value(panel, t.id)
    if t.kind == "toggle":
        put(panel, t.id, bool(row.value) if row.op == "set" else not v)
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
    return [k for r in table_of(panel).rows if (k := r.key) is not None]


def keys(panel: Any, edges: Any, beside: Iterable[tuple[str, frozenset[str]]] = ()) -> None:
    """The panel's key rows for one frame. `edges` is the loop's keys
    (`app.Keys`, asked through one frame's edges so the engine's rows and
    these see the same press): pressed(glfw key), shift() / super() /
    control(). `beside`: the engine's key rows as (key name, modifiers).
    On a pressed key a row fires when its modifiers equal the held
    modifiers some row on the key, of either table, names."""
    by_name: dict[str, list[tuple[frozenset[str], Row]]] = {}
    for r in table_of(panel).rows:
        k = r.key
        if k is not None:
            by_name.setdefault(k[0], []).append((k[1], r))
    if not by_name:
        return
    used: dict[str, set[str]] = {}
    for name, mods in beside:
        if name in by_name:
            used.setdefault(name, set()).update(mods)
    held: frozenset[str] | None = None
    for name, rows in by_name.items():
        code = getattr(glfw, f"KEY_{name}", None)
        if code is None or not edges.pressed(code):
            continue
        if held is None:
            held = frozenset(m for m in MODIFIERS if getattr(edges, m.lower(), bool)())
        chord = held & used.get(name, set()).union(*(m for m, _ in rows))
        for mods, r in rows:
            if mods == chord:
                act(panel, r)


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
    """Each desk LED row's light through the API's ``light``, sent when it changes."""
    was = panel.__dict__.setdefault("_nav_lit", {})
    for r in rows:
        if r.feedback != "led" or r.scheme != "note":
            continue
        v = r.on if lit(panel, r) else r.off
        if was.get(r.source) != v:
            was[r.source] = v
            client.send(Command("light", r.source, {"velocity": v}), label="light")


# ---- the controls on the SYSTEM section and the pad's pane ----

def check(panel: Any, nid: str) -> bool:
    """Target `nid`, a switch, as a check with its label: flipped by a
    click. True when flipped."""
    from . import ui_fields, ui_kit
    t = TARGETS[nid]
    on = bool(value(panel, nid))
    if ui_kit.ready():
        flipped = ui_fields.switch_row(panel, nid, t.label, on, t.tip)
    else:
        flipped, _ = imgui.checkbox(f"{t.label}##{nid}", on)
        if t.tip and imgui.is_item_hovered():
            ui.tooltip(t.tip)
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
            got = ui_fields.choice(panel, k, nid, (x, y, w, fh), list(choices), cur, t.tip)
        ui_kit.end_block((x, y, w, fh))
    else:
        imgui.set_next_item_width(width)
        changed, i = imgui.combo(f"##{nid}", cur, list(choices))
        if t.tip and imgui.is_item_hovered():
            ui.tooltip(t.tip)
        got = i if changed else None
    if got is None or got == cur:
        return False
    put(panel, nid, got)
    return True
