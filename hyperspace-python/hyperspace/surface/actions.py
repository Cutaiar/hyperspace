"""The action log as the engine fills it: the ``actions`` verb that starts,
marks and stops it, and what it takes from each landing (`actionlog` says
the records).

What is logged is what the person did: a ``panel`` session's batches as they
land (never a refused or a dry one, nor a read), and the key rows the
panel's and the render windows' keys fire, which write without a batch
(`Recorder.key`). Another client's writes, and a desk's or a pad's, show only
as the values the next change starts from.

With no log running, a landing costs one look for it (`of`). With one, a
value's command reads the params it names before and after; a command that
may move any param (`WIDE`) reads them all; and a context record, which
reads them all too, is written only when the deck, its patch or its graph is
another than the last one said.

Imports `actionlog`, `params`' `Kind`, and of the surface `clients`' roles,
`commands`, `read`'s `real` and `refusal`; the surface is duck-typed."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from .. import actionlog
from ..params import Kind
from .clients import PANEL
from .commands import Batch, Command
from .read import real
from .refusal import BAD_VALUE, NOTHING, Refusal

DO = ("start", "mark", "stop")
# verbs whose params are the ones they name
VALUE = frozenset({"set", "nudge", "ramp", "cancel"})
# verbs that may move any param: every one is read before and after
WIDE = frozenset({"press", "undo", "redo", "load", "step", "reset", "new", "patch_in", "spawn",
                  "answer", "remove_voice", "enter_node_mode", "leave_node_mode"})
# verbs a panel sends by itself, or that change nothing the person made
SILENT = frozenset({"actions", "light", "claim", "keep_layout", "dismiss", "surface_editor", "pick",
                    "retake", "find_ndi"})


def of(surface: Any) -> Recorder | None:
    """The surface's running log, or None."""
    return surface.__dict__.get("recorder_of_actions")


def check(surface: Any, deck: Any, cmd: Command) -> Callable[[], dict[str, Any]] | Refusal:
    """``actions`` checked: its landing, or why not."""
    do = cmd.args.get("do")
    if do not in DO:
        return Refusal(BAD_VALUE, f"actions takes do as {', '.join(DO)}, not {do!r}")
    if do != "start" and of(surface) is None:
        return Refusal(NOTHING, "no actions are being logged")
    folder = _folder(deck)
    if do == "start" and of(surface) is None and folder is None:
        return Refusal(NOTHING, "there is no machine folder to log actions in")

    def land() -> dict[str, Any]:
        rec = of(surface)
        if do == "start" and rec is None and folder is not None:
            rec = surface.__dict__["recorder_of_actions"] = Recorder(folder)
            rec.context(surface, deck)
        elif do == "mark" and rec is not None:
            rec.put({"t": "mark"})
            rec.marks += 1
        elif do == "stop" and rec is not None:
            stop(surface)
        return {"verb": "actions", "id": "", "do": do}
    return land


def stop(surface: Any) -> None:
    rec = surface.__dict__.pop("recorder_of_actions", None)
    if rec is not None:
        rec.put({"t": "stop"})
        surface.__dict__["last_action_log"] = rec.status() | {"on": False}
        rec.log.close(timeout=0)       # its thread writes what waits and ends


def status(surface: Any) -> dict[str, Any]:
    """Whether a log runs (``on``), its file's name, how many actions and
    marks it holds, how long it has run, why it cannot be written
    (``error``); stopped, the last one's, or empty."""
    rec = of(surface)
    if rec is not None:
        return rec.status()
    return dict(surface.__dict__.get("last_action_log") or
                {"on": False, "file": "", "folder": "", "actions": 0, "marks": 0, "seconds": 0.0,
                 "error": ""})


def _folder(deck: Any) -> Path | None:
    lib = getattr(getattr(deck, "loaded_patch", None), "lib", None)
    home = getattr(lib, "machine", None) or getattr(lib, "home", None)
    return None if home is None else Path(home) / actionlog.FOLDER


def _value(p: Any) -> list[Any]:
    """``[norm, value]`` of `p`'s base."""
    try:
        base = p.base
        if p.kind is Kind.TEXT:
            return [None, str(base)]
        if p.kind is Kind.TOGGLE:
            value: Any = bool(base)
        elif p.kind is Kind.ENUM:
            names, i = p.names, int(base)
            value = names[i] if 0 <= i < len(names) else i
        else:
            value = round(float(base), 6)
        return [round(float(p.norm), 6), value]
    except Exception:  # noqa: BLE001 — a getter that will not read now is said as nothing
        return [None, None]


def _bound_for(p: Any, goal: float) -> list[Any]:
    """``[norm, value]`` a ramp on `p` to norm `goal` ends at."""
    value = p._value_of_norm(goal)
    if p.kind is Kind.ENUM:
        names = p.names
        value = names[value] if 0 <= value < len(names) else value
    elif p.kind is Kind.CONTINUOUS:
        value = round(float(value), 6)
    return [round(goal, 6), value]


def _values(deck: Any) -> dict[str, list[Any]]:
    # DEBT: action-log-reads-every-param
    return {p.id: _value(p) for p in deck.reg if p.kind is not Kind.TRIGGER and not p.alias}


def _real(deck: Any, pid: str) -> Any:
    p = deck.reg.get(pid)
    if p is not None and p.alias:
        p = real(deck.reg, p)
    return p


def _mark(deck: Any) -> tuple:
    """What moves when the deck's patch or graph is another."""
    lp = getattr(deck, "loaded_patch", None)
    landing = getattr(lp, "landing", None)
    gs = getattr(lp, "graph", None)
    return (id(deck), id(landing), getattr(gs, "epoch", 0)), landing


class Take:
    """One landing being logged: made before its writes (`Recorder.take`),
    `done` after them."""

    def __init__(self, recorder: Recorder, surface: Any, deck: Any, record: dict[str, Any],
                 ids: list[str], wide: bool):
        self.recorder, self.surface, self.deck = recorder, surface, deck
        self.record, self.wide = record, wide
        self.mark = _mark(deck)[0]
        self.before = (_values(deck) if wide
                       else {p.id: _value(p) for i in ids if (p := _real(deck, i)) is not None
                             and p.kind is not Kind.TRIGGER})

    def done(self, failed: bool = False) -> None:
        deck = self.deck
        after = (_values(deck) if self.wide
                 else {i: _value(deck.reg[i]) for i in self.before if deck.reg.get(i) is not None})
        # a running ramp is logged at the value it is bound for
        for g in self.surface.glides:
            if not g.ended and g.param.id in after and g.deck is deck:
                after[g.param.id] = _bound_for(g.param, float(g.goal))
        self.record["changes"] = {i: [was, after[i]] for i, was in self.before.items()
                                  if i in after and after[i] != was}
        self.record["reshaped"] = _mark(deck)[0] != self.mark
        self.record["failed"] = failed
        self.recorder.put(self.record)


class Recorder:
    """A running log, in `folder`."""

    def __init__(self, folder: Path):
        now = time.localtime()
        self.log = actionlog.Log(folder / (time.strftime("%Y-%m-%d_%H-%M-%S", now)
                                           + actionlog.SUFFIX))
        self.start = time.monotonic()
        self.seq = self.marks = 0
        self.said: set[str] = set()        # the params a context has described
        self.told: tuple | None = None     # the deck, patch and graph last said
        self.put({"t": "start", "schema": actionlog.SCHEMA,
                  "when": time.strftime("%Y-%m-%dT%H:%M:%S", now)})

    def put(self, record: dict[str, Any]) -> None:
        record["at"] = round(time.monotonic() - self.start, 3)
        self.log.put(record)

    def status(self) -> dict[str, Any]:
        return {"on": True, "file": self.log.path.name, "folder": str(self.log.path.parent),
                "actions": self.seq, "marks": self.marks,
                "seconds": round(time.monotonic() - self.start, 1), "error": self.log.error}

    def context(self, surface: Any, deck: Any) -> None:
        """Say the deck as it stands, unless it is the one last said."""
        mark, landing = _mark(deck)
        if mark == self.told:
            return
        self.told = mark
        params = {}
        for p in deck.reg:
            if p.id in self.said or p.kind is Kind.TRIGGER or p.alias:
                continue
            self.said.add(p.id)
            entry = {"label": p.label, "kind": p.kind.value}
            if p.kind is Kind.ENUM:
                entry["choices"] = [str(n) for n in p.names]
            params[p.id] = entry
        gs = getattr(getattr(deck, "loaded_patch", None), "graph", None)
        table = getattr(deck, "table", None)
        self.put({"t": "context", "deck": surface.words(deck),
                  "patch": landing[0] if isinstance(landing, tuple) and landing else None,
                  # `doc` is edited in place by the next graph verb: copied for the writer
                  "graph": _copied(getattr(gs, "doc", None)),
                  "routes": [b.to_json() for b in table.routes()] if table is not None else [],
                  "values": _values(deck), "params": params})

    def take(self, surface: Any, deck: Any, batch: Batch, role: str) -> Take | None:
        """The landing of `batch`, to be `done` after its writes; None when
        there is nothing of the person's to log."""
        commands = [c for c in batch.commands if c.verb not in SILENT]
        if role != PANEL or not commands:
            return None
        self.context(surface, deck)
        record = {"t": "do", "seq": self._next(), "via": "panel", "deck": surface.words(deck),
                  "gesture": batch.gesture, "label": batch.label,
                  "commands": [{"verb": c.verb, "id": c.id, "args": dict(c.args)} for c in commands]}
        return Take(self, surface, deck, record,
                    [c.id for c in commands if c.verb in VALUE],
                    any(c.verb in WIDE for c in commands))

    def key(self, surface: Any, deck: Any, pid: str, held: bool = False) -> Callable[[], None]:
        """A key row about to write param `pid` (or fire it); the call that
        logs it once it has. `held`: a key held down, one gesture while it
        is."""
        self.context(surface, deck)
        p = deck.reg.get(pid)
        wide = p is not None and p.kind is Kind.TRIGGER
        record = {"t": "do", "seq": self._next(), "via": "key", "deck": surface.words(deck),
                  "gesture": f"key:{pid}" if held else None, "label": "",
                  "commands": [{"verb": "press" if wide else "set", "id": pid, "args": {}}]}
        return Take(self, surface, deck, record, [pid], wide).done

    def _next(self) -> int:
        self.seq += 1
        return self.seq


def _copied(doc: Any) -> Any:
    if isinstance(doc, dict):
        return {k: _copied(v) for k, v in doc.items()}
    if isinstance(doc, Iterable) and not isinstance(doc, str):
        return [_copied(v) for v in doc]
    return doc


def key_watch(surface: Any, deck: Any) -> Callable[..., Callable[[], None]] | None:
    """What the frame tells of each key row it is about to act on `deck`
    (``watch(pid)``, then the call it returns), or None with no log running:
    a log that raises stops, and the key still acts."""
    rec = of(surface)
    if rec is None:
        return None

    def watch(pid: str, held: bool = False) -> Callable[[], None]:
        try:
            done = rec.key(surface, deck, pid, held)
        except Exception as e:  # noqa: BLE001 — the log never stops a key
            fail(surface, e)
            return lambda: None

        def after() -> None:
            try:
                done()
            except Exception as e:  # noqa: BLE001
                fail(surface, e)
        return after
    return watch


def fail(surface: Any, e: Exception) -> None:
    """The log raised: stopped, its error kept for the panel to say."""
    stop(surface)
    last = surface.__dict__.get("last_action_log")
    if last is not None:
        last["error"] = f"{type(e).__name__}: {e}"
