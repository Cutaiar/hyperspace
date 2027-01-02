"""The action log as the engine fills it: the ``actions`` verb that starts,
marks and stops it, and what it takes from each landing (`actionlog` says
the records).

What is logged is what the person did: a ``panel`` session's batches and a
``controller``'s (a MIDI desk's) as they land (never a refused or a dry one,
nor a read), and what the keys and the controllers that send no command (a
pad) write and fire: the frame enters `watcher` around each, and `params`
tells it of every write through `Param.set` and every trigger (`writes.tap`),
but those of a landing logged already. Another client's writes show
only as the values the next change starts from.

With no log running, a landing costs one look for it (`of`). With one, a
value's command reads the params it names before and after; a command that
may move any param (`WIDE`) reads them all; and a context record, which
reads them all too, is written only when the deck, its patch or its graph is
another than the last one said.

Imports `actionlog`, `writes`, `params`' `Kind`, and of the surface `clients`' roles,
`commands`, `read`'s `real` and `decks_of`, and `refusal`; the surface is duck-typed."""

from __future__ import annotations

import contextlib
import time
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Any

from .. import actionlog, writes
from ..params import Kind
from .clients import CONTROLLER, PANEL
from .commands import Batch, Command
from .read import decks_of, real
from .refusal import BAD_VALUE, NOTHING, Refusal

DO = ("start", "mark", "stop", "read")       # (read: the person has read why the last one failed)
# verbs whose params are the ones they name
VALUE = frozenset({"set", "nudge", "ramp", "cancel", "touch"})
# verbs that may move any param: every one is read before and after
WIDE = frozenset({"press", "keep_live", "undo", "redo", "load", "step", "reset", "new", "patch_in", "spawn",
                  "answer", "remove_voice", "enter_node_mode", "leave_node_mode"})
# verbs a panel sends by itself, or that change nothing the person made
SILENT = frozenset({"actions", "complete", "light", "claim", "keep_layout", "dismiss", "surface_editor", "pick",
                    "retake", "find_ndi", "computers"})


def of(surface: Any) -> Recorder | None:
    """The surface's running log, or None. One that can no longer be written
    ends here, its error kept (`status`)."""
    rec = surface.__dict__.get("recorder_of_actions")
    if rec is not None and rec.log.error:
        stop(surface)
        return None
    return rec


def check(surface: Any, deck: Any, cmd: Command) -> Callable[[], dict[str, Any]] | Refusal:
    """``actions`` checked: its landing, or why not."""
    do = cmd.args.get("do")
    if do not in DO:
        return Refusal(BAD_VALUE, f"actions takes do as {', '.join(DO)}, not {do!r}")
    if (do in ("mark", "stop") and of(surface) is None
            and not (do == "stop" and status(surface)["error"])):     # it failed as Stop was on its way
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
        elif do == "read" and rec is None:
            surface.__dict__.get("last_action_log", {})["error"] = ""
            surface.__dict__.pop("last_log_written", None)
        return {"verb": "actions", "id": "", "do": do}
    return land


def stop(surface: Any) -> None:
    rec = surface.__dict__.pop("recorder_of_actions", None)
    if rec is not None:
        rec.put({"t": "stop"})
        surface.__dict__["last_action_log"] = rec.status() | {"on": False}
        surface.__dict__["last_log_written"] = rec.log      # what waits may yet fail to be
        rec.log.close(timeout=0)       # its thread writes what waits and ends


def status(surface: Any) -> dict[str, Any]:
    """Whether a log runs (``on``), its file's name, how many actions and
    marks it holds, how long it has run, why it cannot be written
    (``error``); stopped, the last one's, or empty."""
    rec = of(surface)
    if rec is not None:
        return rec.status()
    last = dict(surface.__dict__.get("last_action_log") or
                {"on": False, "file": "", "folder": "", "actions": 0, "marks": 0, "seconds": 0.0,
                 "error": ""})
    last["error"] = last["error"] or getattr(surface.__dict__.get("last_log_written"), "error", "")
    return last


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


def _marks(surface: Any) -> list[tuple]:
    """`_mark` of every deck: a desk on one deck can load a patch on another."""
    return [_mark(d)[0] for d in decks_of(surface)]


def _number(surface: Any, deck: Any) -> int:
    """Which deck it is, from 1, whichever is on air."""
    return next((n for n, d in enumerate(decks_of(surface), 1) if d is deck), 1)


class Take:
    """One landing being logged: made before its writes (`Recorder.take`),
    `done` after them."""

    def __init__(self, recorder: Recorder, surface: Any, deck: Any, record: dict[str, Any],
                 ids: list[str], wide: bool):
        self.recorder, self.surface, self.deck = recorder, surface, deck
        self.record, self.wide = record, wide
        self.tap = None
        self.mark = _marks(surface)
        self.before = (_values(deck) if wide
                       else {p.id: _value(p) for i in ids if (p := _real(deck, i)) is not None
                             and p.kind is not Kind.TRIGGER})
        self.tap, writes.tap = writes.tap, None      # its writes are this record's alone

    def done(self, failed: bool = False) -> None:
        writes.tap = self.tap
        deck = self.deck
        after = (_values(deck) if self.wide
                 else {i: _value(deck.reg[i]) for i in self.before if deck.reg.get(i) is not None})
        # a running ramp is logged at the value it is bound for
        for g in self.surface.glides:
            if not g.ended and g.param.id in after and g.deck is deck:
                after[g.param.id] = _bound_for(g.param, float(g.goal))
        self.record["changes"] = {i: [was, after[i]] for i, was in self.before.items()
                                  if i in after and after[i] != was}
        self.record["reshaped"] = _marks(self.surface) != self.mark
        self.record["failed"] = failed
        if (self.record["via"] == "device" and not self.wide and not self.record["changes"]
                and not self.record["reshaped"]):
            return                  # a fader's jitter
        self.record["seq"] = self.recorder._next()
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
        self.told: dict[int, tuple] = {}   # each deck's patch and graph as last said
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
        """Say the deck as it stands, unless its patch and graph are as last said."""
        mark, landing = _mark(deck)
        number = _number(surface, deck)
        if self.told.get(number) == mark:
            return
        self.told[number] = mark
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
        self.put({"t": "context", "deck": surface.words(deck), "deck_n": number,
                  "patch": landing[0] if isinstance(landing, tuple) and landing else None,
                  # `doc` is edited in place by the next graph verb: copied for the writer
                  "graph": _copied(getattr(gs, "doc", None)),
                  "routes": [b.to_json() for b in table.routes()] if table is not None else [],
                  "values": _values(deck), "params": params})

    def take(self, surface: Any, deck: Any, batch: Batch, role: str, who: str = "") -> Take | None:
        """The landing of `batch`, to be `done` after its writes; None when
        there is nothing of the person's to log. `who`: the session, which
        names a controller."""
        commands = [c for c in batch.commands if c.verb not in SILENT]
        if role not in (PANEL, CONTROLLER) or not commands:
            return None
        hand = role == CONTROLLER
        wide = any(c.verb in WIDE for c in commands)
        self.context(surface, deck)
        record = {"t": "do", "seq": 0, "via": "device" if hand else "panel", "deck": surface.words(deck),
                  "deck_n": _number(surface, deck),
                  # a knob turning is one gesture while it goes on
                  "gesture": (None if wide else f"device:{who}") if hand else batch.gesture,
                  "label": who if hand else batch.label,
                  "commands": [{"verb": c.verb, "id": c.id, "args": dict(c.args)} for c in commands]}
        return Take(self, surface, deck, record,
                    [c.id for c in commands if c.verb in VALUE],
                    wide)

    def _next(self) -> int:
        self.seq += 1
        return self.seq


def _copied(doc: Any) -> Any:
    if isinstance(doc, dict):
        return {k: _copied(v) for k, v in doc.items()}
    if isinstance(doc, Iterable) and not isinstance(doc, str):
        return [_copied(v) for v in doc]
    return doc


class Heard:
    """What one controller, or the keys, wrote in a frame: told of each
    write and trigger (`writes.tap`), logged at `done`."""

    def __init__(self, recorder: Recorder, surface: Any, deck: Any, via: str, role: str):
        self.recorder, self.surface, self.deck = recorder, surface, deck
        self.via, self.role = via, role
        self.before: dict[str, tuple[Any, list[Any]]] = {}
        self.pressed_ids: list[str] = []
        self.all: dict[str, list[Any]] = {}     # every value, as at the first trigger
        self.mark: list[tuple] | None = None
        self.broke: Exception | None = None

    def _begin(self) -> None:
        if self.mark is None:
            self.recorder.context(self.surface, self.deck)
            self.mark = _marks(self.surface)

    def wrote(self, p: Any) -> None:
        try:
            if p.kind is Kind.TRIGGER:
                return
            if p.alias:
                p = real(self.deck.reg, p)
            if p.id not in self.before:
                self._begin()
                self.before[p.id] = (p, _value(p))
        except Exception as e:  # noqa: BLE001 — the log never stops a write
            self.broke = e

    def pressed(self, p: Any) -> None:
        try:
            self._begin()
            self.pressed_ids.append(p.id)
            if not self.all:
                self.all = _values(self.deck)
        except Exception as e:  # noqa: BLE001 — the log never stops a press
            self.broke = e

    def done(self) -> None:
        if self.broke is not None:
            raise self.broke
        if self.mark is None:
            return
        after = _values(self.deck) if self.pressed_ids else {}
        was = {**self.all, **{i: v for i, (_, v) in self.before.items()}}
        now = {**after, **{i: _value(p) for i, (p, _) in self.before.items()}}
        changes = {i: [v, now[i]] for i, v in was.items() if i in now and now[i] != v}
        reshaped = _marks(self.surface) != self.mark
        if not (changes or reshaped or self.pressed_ids):
            return
        commands = ([{"verb": "press", "id": i, "args": {}} for i in self.pressed_ids]
                    or [{"verb": "set", "id": i, "args": {}} for i in changes])
        self.recorder.put({
            "t": "do", "seq": self.recorder._next(), "via": self.via,
            "deck": self.surface.words(self.deck), "deck_n": _number(self.surface, self.deck),
            # a knob turning or a stick held is one gesture while it goes on
            "gesture": None if self.pressed_ids else f"{self.via}:{self.role}",
            "label": self.role, "commands": commands, "changes": changes,
            "reshaped": reshaped, "failed": False})


@contextlib.contextmanager
def _heard(surface: Any, deck: Any, via: str, role: str) -> Iterator[None]:
    rec = of(surface)
    if rec is None:
        yield
        return
    heard = Heard(rec, surface, deck, via, role)
    was, writes.tap = writes.tap, heard
    try:
        yield
    finally:
        writes.tap = was
        try:
            heard.done()
        except Exception as e:  # noqa: BLE001
            fail(surface, e)


# DEBT: action-log-taps-param-writes
def watcher(surface: Any) -> Callable[..., contextlib.AbstractContextManager] | None:
    """What the frame enters around the writes that are the person's but no
    batch: ``watch(via, role, router)``, around the keys (``key``) and each
    controller's turn (``device``), on the deck that `router` is; None with
    no log running."""
    if of(surface) is None:
        return None
    decks = decks_of(surface)

    def watch(via: str, role: str, router: Any) -> contextlib.AbstractContextManager:
        deck = next((d for d in decks if d.router is router), decks[0])
        return _heard(surface, deck, via, role)
    return watch


def fail(surface: Any, e: Exception) -> None:
    """The log raised: stopped, its error kept for the panel to say."""
    stop(surface)
    last = surface.__dict__.get("last_action_log")
    if last is not None:
        last["error"] = f"{type(e).__name__}: {e}"
