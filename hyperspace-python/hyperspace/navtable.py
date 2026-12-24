"""The panel's own binding table as data: its targets (`TARGETS`), a row, the
factory's rows, ``navigation.json`` over them (`Table.load`) and the file's
text. Keys and desk buttons that move a panel's view and no param; what a
row does to a panel is `ui_nav`'s. The engine reads it too, for the key rows
a chord is settled with (`Table.chords`).

A leaf: the standard library."""

from __future__ import annotations

import json
import math
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

SCHEMA = "hyperspace.navigation/1"
FILE = "navigation.json"
# the number row: 1–9 the side pane's first nine sections, 0 the tenth
TAB_KEYS = 10
OPS = ("fire", "toggle", "step", "set")
MODIFIERS = ("SHIFT", "SUPER", "CONTROL")
RAIL_KEY = "LEFT_BRACKET"    # the factory's key on the controls rail, at the left: [
SIDE_KEY = "RIGHT_BRACKET"   # …and on the side pane, at the right: ]
COMMAND_KEY, PATCHES_KEY = "K", "P"     # …and, with ⌘, on the command palette and its patches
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
        Target("ui.side", "Side pane", "toggle",
               "The graph's side pane, beside the canvas: shut, the canvas has the whole page "
               "and the pane's button stays in its top right corner (])."),
        Target("ui.rail", "Controls rail", "toggle",
               "The graph's controls, down the page's left edge: shut, each card is a bar "
               "that opens it, and the canvas has the room ([)."),
        Target("ui.pad_view", "Pad view", "enum"),    # its tip is the pad views' (`tip`)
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
        Target("ui.command", "Command palette", "trigger",
               "The command palette, over the panel: one field that finds a node of the "
               "canvas, a patch or a command (⌘K). Again, and it closes."),
        Target("ui.command.patches", "Command palette on the patches", "trigger",
               "The command palette showing the patches alone, the recent ones first (⌘P)."),
        Target("ui.deck.other", "Panel to the other deck", "trigger",
               "This panel shows and edits the other deck: from the one on air to the one "
               "off air, or back (the Tab key). Nothing on air moves."),
        Target("ui.deck.on_air", "Panel to the deck on air", "trigger",
               "This panel shows and edits the deck on air. Nothing on air moves."),
        Target("ui.deck.off_air", "Panel to the deck off air", "trigger",
               "This panel shows and edits the deck off air. Nothing on air moves."),
    ]
    return {t.id: t for t in out}


TARGETS = _targets()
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
    """The panel's rows under whatever ``navigation.json`` holds (`merged`): H the
    panel, [ the controls rail and ] the side pane, the number row the tab row's sections,
    - and = a step along it,
    Tab the panel to the other deck, ⌘K the command palette and ⌘P the palette on the patches;
    on an APC40, DEVICE ON/OFF the panel and DETAIL VIEW the cheat sheet,
    each lit while it is up."""
    rows = [Row("key:H", "ui.panel", "toggle"), Row(f"key:{SIDE_KEY}", "ui.side", "toggle"),
            Row(f"key:{RAIL_KEY}", "ui.rail", "toggle"),
            *(Row(f"key:{(n + 1) % 10}", f"ui.tab.{n}", "fire") for n in range(TAB_KEYS)),
            Row("key:MINUS", "ui.tab.prev", "fire"), Row("key:EQUAL", "ui.tab.next", "fire"),
            Row("key:TAB", "ui.deck.other", "fire"),
            Row(f"key:SUPER+{COMMAND_KEY}", "ui.command", "fire"),
            Row(f"key:SUPER+{PATCHES_KEY}", "ui.command.patches", "fire")]
    if profile == "apc40":
        rows += [Row(f"note:0:{DEVICE_ON}", "ui.panel", "toggle", feedback="led"),
                 Row(f"note:0:{DETAIL}", "ui.cheatsheet", "toggle", feedback="led")]
    return rows


def on_source(row: Row, other: Row) -> bool:
    """Is `other` on `row`'s source: the same key with the same modifiers,
    or the same desk or pad control on a layer both hear (a row on no layer
    hears on each, and a note row on channel ``*`` on every channel)?"""
    if row.scheme == "key" or other.scheme == "key":
        return row.key is not None and row.key == other.key
    if None not in (row.layer, other.layer) and row.layer != other.layer:
        return False
    if row.scheme != "note" or other.scheme != "note":
        return row.source == other.source
    ch, _, number = row.tail.partition(":")
    other_ch, _, other_number = other.tail.partition(":")
    return row.head == other.head and number == other_number and (
        ch == other_ch or "*" in (ch, other_ch))


def merged(rows: Iterable[Row], profile: str = "apc40") -> list[Row]:
    """The panel's table from a file's `rows`: those, in the file's order,
    then each factory row none of them is on the source of (`on_source`)."""
    rows = list(rows)
    return [*rows, *(f for f in factory(profile) if not any(on_source(r, f) for r in rows))]


def differences(rows: Iterable[Row], profile: str = "apc40") -> list[Row]:
    """What a file holds for `merged` to give the table `rows`: each row
    that is no factory row's equal (and a factory row's equal where another
    row of the table shares its source, which would else replace it), then,
    switched off, each factory row the table has no row on the source of."""
    rows, base = list(rows), factory(profile)
    own = [r for r in rows if r not in base]
    kept = [r for r in rows if r not in base or any(on_source(o, r) for o in own)]
    off = [replace(f, enabled=False) for f in base if not any(on_source(r, f) for r in rows)]
    return [*kept, *off]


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
        why = _field_refusal(d)
        if why is not None:
            return f"{d['source']} → {d['target']}: {why}"
    return None


def _field_refusal(d: dict[str, Any]) -> str | None:
    """Why a row's other fields are not what `Row.from_json` reads, or None."""
    v = d.get("value", 1.0)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        return f"a value that is no number ({v!r})"
    for k in ("on", "off"):
        n = d.get(k, 0)
        if isinstance(n, bool) or not isinstance(n, int) or not 0 <= n <= 127:
            return f"an {k} velocity that is no whole number from 0 to 127 ({n!r})"
    if not isinstance(d.get("enabled", True), bool):
        return f"an enabled that is no true or false ({d.get('enabled')!r})"
    if d.get("layer") not in (None, "preset", "global"):
        return f"no layer {d.get('layer')!r}: a row hears on the patch layer, the global or both"
    if d.get("feedback") not in (None, "led"):
        return f"no feedback {d.get('feedback')!r} (led)"
    return None


def dumps(rows: Iterable[Row]) -> str:
    """A table's file text: one row per line, as ``meta.desk`` is written."""
    lines = ",\n".join(f"  {json.dumps(r.to_json(), ensure_ascii=False)}" for r in rows)
    return f'{{\n "schema": "{SCHEMA}",\n "bindings": [\n{lines}\n ]\n}}\n'


@dataclass
class Table:
    """The panel's rows, the factory's under its file's (`merged`), and the
    file's path; `said` is why a file was not read ("" when it was, or
    there was none)."""

    rows: list[Row]
    path: Path | None = None
    said: str = ""

    def chords(self) -> list[tuple[str, frozenset[str]]]:
        """The key rows as (key name, modifiers)."""
        return [k for r in self.rows if (k := r.key) is not None]

    @classmethod
    def load(cls, path: Path | None, profile: str = "apc40") -> Table:
        """The factory's rows for `profile` under the differences the file at
        `path` holds (`merged`); with no file, the factory's. A file this
        build does not read leaves the factory's standing and says why."""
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
        return cls(merged((Row.from_json(d) for d in data["bindings"]), profile), path)
