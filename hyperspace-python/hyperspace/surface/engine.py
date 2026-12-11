"""The engine's side of the control API: the clients that said hello, and a
batch landed whole or refused whole.

`Surface.land(batch, by)` lands a batch for the session `by` that sent it:
the transport hands over the session its connection said hello as, never one
the message names, so no client can act in another's role. It checks every
command first, against the client's role (`clients.Client.may`,
`may_write`), the param's kind and the value's form, compare-and-set and the
graph epoch of the client's deck (`epoch_of`). One refusal refuses the batch, in the
engine's words, and nothing is written. Otherwise one undo step is pushed,
named by the batch's label and its client, before the first write, on each
stack the batch touches (the client's deck's, the meta controller's); then
every command lands, in order, through `Param.set*`, the one path a base is
written by. `dry` stops after the checks. A batch that ramps holds its deck's
step open while its glides run (`glide.Hold`); `step` moves the glides once a
frame, in the scene-setter slot (`device.ClientsDevice`).

A client writes **bases** only. A param a performer owns has its base
written, and the reply says who owns it in `Router.describe`'s words: the
performer rides on the new base. Nothing here calls `modulate` or feeds a
lane.

Each client lands on the deck its pointer is on (`pointer.Pointer`): a new
client's starts on the deck the panel is on (`MetaController.panel`). With no
meta controller (a test, a headless tool) every client lands on the one
deck. The reply names the deck as the panel says it.

The surface names no transport: a transport hands it `Batch` objects and
moves its `Reply` back."""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from .. import undo, writes
from ..params import Kind, Param, is_meta_id
from ..pointer import Pointer
from .clients import PERFORMER, ROLES, Client
from .commands import UNITS, Batch, Command, Reply, finite
from .glide import Glide, Hold
from .read import Watch, describe, snapshot, subscribe
from .refusal import (
    BAD_COMMAND,
    BAD_VALUE,
    BUSY,
    FAILED,
    KIND,
    MOVED,
    NO_CHOICE,
    NO_CLIENT,
    NO_PARAM,
    STALE_EPOCH,
    STALE_WORDS,
    Refusal,
)

# what landing one checked command does: writes, and says what it landed on
Landing = Callable[[], dict[str, Any]]

MAX_OVER = 3600       # the longest ramp, in its unit: an hour, or that many beats or bars
SNAPSHOT_S = 0.25     # a client's snapshots are at least this far apart, in frame time
DESCRIBE_S = 2.0      # …and its descriptions, which are larger and change with the graph
PRESS_LAST = "a press lands last in its batch (it may load a patch); send what follows it in a batch of its own"

NOT_KIND = {
    Kind.CONTINUOUS: "a norm or a value",
    Kind.ENUM: "a norm or a choice",
    Kind.TOGGLE: "a norm or on",
}


class Surface:
    """The control API's engine side. `meta`: the meta controller, whose
    decks the clients' pointers move between; `deck`: the one deck, when
    there is no meta controller."""

    # the frame's time, as the scene-setter slot last stepped it (`step`): when a
    # ramp landed this frame starts
    now: float = 0.0

    def __init__(self, *, meta: Any = None, deck: Any = None):
        if meta is None and deck is None:
            raise ValueError("a surface needs a meta controller or a deck")
        self.meta, self.deck = meta, deck
        self.clients: dict[str, Client] = {}
        self.glides: list[Glide] = []
        self._hold: Hold | None = None       # the hold of the batch landing now

    # ---- sessions ----

    def hello(self, name: str, role: str = PERFORMER, *, pointer: Pointer | None = None,
              refuse_questions: bool = False, **said: Any) -> Client | Refusal:
        """A client arrives as `name` in `role`: its session, under an id no
        connected client has (`name`, else `name.2`, `name.3` …). `pointer`:
        the deck pointer it lands through (the in-process panel's is
        `MetaController.panel_pointer`); None: a new one on the panel's deck."""
        if role not in ROLES:
            return Refusal(BAD_COMMAND, f"no role {role!r}: the roles are {', '.join(ROLES)}")
        if not name:
            return Refusal(BAD_COMMAND, "a hello names its client")
        cid, n = name, 1
        while cid in self.clients:
            n += 1
            cid = f"{name}.{n}"
        if pointer is None and self.meta is not None:
            pointer = Pointer(self.meta.panel)
        c = Client(cid, role, pointer, refuse_questions, dict(said))
        self.clients[cid] = c
        self.watched.say({"kind": "client", "id": cid, "role": role, "here": True})
        return c

    def bye(self, cid: str) -> None:
        """The client `cid` has gone: its session ends."""
        c = self.clients.pop(cid, None)
        if c is not None:
            self.watched.say({"kind": "client", "id": cid, "role": c.role, "here": False})

    # ---- reading ----

    @property
    def watched(self) -> Watch:
        """The event feed (`read.Watch`), made on first use, so a surface
        from before a hot reload has one too."""
        got = self.__dict__.get("watch")
        if got is None:
            got = self.__dict__["watch"] = Watch()
        return got

    def snapshot(self, by: Client) -> dict[str, Any] | Refusal:
        """`by`'s deck as it stands, built now (`read.snapshot`); at most one
        a client every `SNAPSHOT_S` of frame time, else refused `busy`: a
        snapshot is built on the frame thread."""
        return self._paced("snapshot_at", SNAPSHOT_S, by, "a snapshot") or snapshot(self, by)

    def describe(self, by: Client) -> dict[str, Any] | Refusal:
        """Every param of `by`'s deck as the parameter surface describes it
        (`read.describe`); at most one a client every `DESCRIBE_S` of frame
        time, else refused `busy`."""
        return self._paced("describe_at", DESCRIBE_S, by, "the descriptions") or describe(self, by)

    def _paced(self, key: str, every: float, by: Client, what: str) -> Refusal | None:
        """A refusal when `by` asked for `what` less than `every` seconds of
        frame time ago; else None, and the ask is noted."""
        last = self.__dict__.setdefault(key, {})
        at = last.get(by.id)
        if at is not None and self.now - at < every:
            return Refusal(BUSY, f"{by.id} read {what} {self.now - at:.2f} s ago; once every "
                                 f"{every} s at most, and the events say what changed since")
        last[by.id] = self.now
        return None

    def events(self, since: int, run: str | None = None) -> dict[str, Any]:
        """The events after sequence number `since` in the log named `run`
        (`read.Watch.since`; the snapshot gives both)."""
        return self.watched.since(since, run)

    def subscribe(self, by: Client, ids: Any) -> dict[str, Any] | Refusal:
        """`by`'s fast feed watches `ids`, a list of param ids (`read.subscribe`)."""
        if not isinstance(ids, (list, tuple)) or not all(isinstance(i, str) for i in ids):
            return Refusal(BAD_COMMAND, "a subscription is a list of param ids")
        return subscribe(self, by, ids)

    def take_feed(self, by: Client) -> dict[str, dict[str, Any]]:
        """What changed of `by`'s watched ids since it last took them."""
        feed = getattr(by, "feed", None)
        return feed.take() if feed is not None else {}

    def observe(self) -> None:
        """Once a frame, in the scene-setter slot: the events, and every fast feed read."""
        self.watched.observe(self)
        for c in list(self.clients.values()):
            feed = getattr(c, "feed", None)
            if feed is not None:
                feed.read(self.deck_of(c))

    # ---- where a client lands ----

    def deck_of(self, c: Client) -> Any:
        return c.pointer.deck if c.pointer is not None else self.deck

    def words(self, deck: Any) -> str:
        """`deck` as the panel says it ("deck 1 · on air")."""
        return self.meta.words(deck) if self.meta is not None else "the deck"

    @staticmethod
    def epoch_of(deck: Any) -> int:
        """The graph epoch `deck`'s ids are good for: its graph section's
        (`GraphSection.epoch`); 0 before any landed."""
        lp = getattr(deck, "loaded_patch", None)
        return int(getattr(getattr(lp, "graph", None), "epoch", 0))

    # ---- a batch ----

    def land(self, batch: Batch, by: Client) -> Reply:
        """`batch` from session `by`, landed whole, or refused whole with
        nothing written. A batch that names another client, or a session that
        has said bye, is refused."""
        if self.clients.get(by.id) is not by:
            return self._refused(Refusal(NO_CLIENT, f"no client {by.id} has said hello"))
        c = by
        if batch.client != c.id:
            return self._refused(Refusal(NO_CLIENT, f"this connection said hello as {c.id}, not {batch.client}"))
        deck = self.deck_of(c)
        if batch.epoch is not None and batch.epoch != self.epoch_of(deck):
            return self._refused(Refusal(STALE_EPOCH, STALE_WORDS), deck)
        landings: list[Landing] = []
        stacks: set[str] = set()
        for i, cmd in enumerate(batch.commands):
            if cmd.verb == "press" and i < len(batch.commands) - 1:
                # a press may load a patch, and what follows was checked against the old
                # graph: it would land after the load or not at all, never whole
                return self._refused(Refusal(BAD_COMMAND, PRESS_LAST, i), deck)
            got = self._check(c, deck, cmd)
            if isinstance(got, Refusal):
                return self._refused(got.placed(i), deck)
            landings.append(got)
            stacks.add("meta" if is_meta_id(cmd.id) else "deck")
        if batch.dry:
            return self._reply(deck, dry=True,
                               results=[{"id": cmd.id, "verb": cmd.verb} for cmd in batch.commands])
        label = f"{c.id}: {batch.label}" if batch.label else f"{c.id}: {_summary(batch)}"
        hold = Hold(landing=True)
        ramps = {"meta" if is_meta_id(x.id) else "deck" for x in batch.commands if x.verb == "ramp"}
        joined: Hold | None = None
        for part in sorted(stacks):
            stack = (getattr(deck, "undo", None) or undo.watching(deck.reg) if part == "deck"
                     else undo.installed_meta())
            if stack is not None and stack.keeping:
                # a held control's step, or one a client's glides hold: the batch lands in
                # it (a glide's later writes never fall into a step of the batch's own)
                joined = joined or self._holding(stack)
                continue
            if part in ramps and stack is not None:      # held open while the glides run
                hold.stacks.append(stack)
                undo.keep_open(label, stack, on_end=lambda u=stack: hold.ended(u), opens=True)
            elif part == "deck":
                undo.push_on(deck.reg, label, own=True)
            else:
                undo.push_meta(label, own=True)
        if joined is not None:          # the batch's glides join the hold already there
            joined.stacks += hold.stacks
            joined.landing, hold = True, joined
        results = []
        self._hold = hold
        try:
            for i, landing in enumerate(landings):
                try:
                    results.append(landing())
                except Exception as e:  # noqa: BLE001 — a write that raises is said, never the frame's end
                    words = (f"{batch.commands[i].id} raised {type(e).__name__}: {e}; what landed "
                             "before it stays, in one undo step")
                    if i:
                        self._written(c, deck, batch.commands[:i])
                    return self._reply(deck, ok=False, refusal=Refusal(FAILED, words, i),
                                       results=results)
        finally:
            self._hold = None
            hold.landing = False
            hold.close()
        self._written(c, deck, batch.commands)
        return self._reply(deck, results=results)

    def _written(self, c: Client, deck: Any, commands: Any) -> None:
        self.watched.say({"kind": "written", "by": c.id, "deck": self.words(deck),
                          "ids": list(dict.fromkeys(x.id for x in commands))})

    # ---- the glides, once a frame ----

    def step(self, now: float) -> str:
        """The scene-setter slot: every glide moved one frame, the ended ones
        dropped. A glide that raises ends there, and the others go on; the
        first such raise is returned in words ("" when none raised)."""
        self.now = now
        glides = self.__dict__.setdefault("glides", [])     # (a surface from before a hot reload)
        said, kept = "", []
        for g in glides:
            try:
                over = g.step(now)
            except Exception as e:  # noqa: BLE001 — one glide never stops the others
                g.end()
                over = True
                said = said or f"{g.client}'s ramp on {g.param.id} raised {type(e).__name__}: {e}"
            if not over:
                kept.append(g)
            else:
                self.watched.say({"kind": "ramp", "id": g.param.id, "by": g.client,
                                "deck": self.words(g.deck), "landed": getattr(g, "landed", False)})
        self.glides = kept
        return said

    def _glide(self, c: Client, deck: Any, p: Param, args: Any) -> Landing | Refusal:
        over, unit = args["over"], args.get("unit", "s")
        if not finite(over) or not 0 < over <= MAX_OVER:
            return Refusal(BAD_VALUE, f"{p.id} takes a ramp over a time above 0 and at most "
                                      f"{MAX_OVER}, not {over!r}")
        if unit not in UNITS:
            return Refusal(BAD_VALUE, f"a ramp's unit is {', '.join(UNITS)}, not {unit!r}")
        clock = getattr(deck, "clock", None)
        if unit != "s" and clock is None:
            return Refusal(BAD_VALUE, f"{self.words(deck)} has no clock to ramp in {unit} by; "
                                      "ramp in seconds")
        target = {k: v for k, v in args.items() if k not in ("over", "unit")}
        final = _set(p, target, deck)
        if isinstance(final, Refusal):
            return final
        goal = _goal(p, target)

        def start() -> dict[str, Any]:
            self._cancel(p)
            hold = self._hold if self._hold is not None else Hold()
            beats = unit != "s"
            length = float(over) * (clock.beats_per_bar if unit == "bars" and clock is not None else 1)
            g = Glide(p, deck, c.id, p.norm, goal, length, "beats" if beats else "s",
                      lambda: final(), hold)
            g.begin(self.now)
            hold.live += 1
            self.__dict__.setdefault("glides", []).append(g)
            out = _result(p, deck)
            out["ramp"] = {"over": float(over), "unit": unit}
            return out
        return start

    def _holding(self, stack: Any) -> Hold | None:
        """The hold of a client's glides that keeps `stack`'s step open, if
        any (None: a held control's, or nothing kept)."""
        return next((g.hold for g in self.__dict__.get("glides", [])
                     if not g.ended and stack in g.hold.stacks), None)

    def _cancel(self, p: Param) -> int:
        """End the glides on `p` where they are; how many ended. A param both
        decks share is one param, whichever deck the glide began on."""
        n = 0
        for g in self.__dict__.get("glides", []):
            if g.param is p and not g.ended:
                g.end()
                n += 1
        return n

    def _reply(self, deck: Any, *, ok: bool = True, refusal: Refusal | None = None,
               results: list[dict[str, Any]] | None = None, dry: bool = False) -> Reply:
        return Reply(ok, refusal, list(results or []), self.words(deck) if deck is not None else "",
                     self.epoch_of(deck) if deck is not None else 0, writes.serial(), dry)

    def _refused(self, r: Refusal, deck: Any = None) -> Reply:
        return self._reply(deck, ok=False, refusal=r)

    # ---- one command, checked ----

    def _check(self, c: Client, deck: Any, cmd: Command) -> Landing | Refusal:
        if (why := c.may(cmd.verb)) is not None:
            return why
        p = deck.reg.get(cmd.id)
        if p is None:
            return Refusal(NO_PARAM, f"there is no param {cmd.id} on {self.words(deck)}")
        if (why := c.may_write(p)) is not None:
            return why
        if cmd.verb == "set":
            return _set(p, cmd.args, deck)
        if cmd.verb == "nudge":
            return _nudge(p, cmd.args, deck)
        if cmd.verb == "ramp":
            return self._glide(c, deck, p, cmd.args)
        if cmd.verb == "cancel":
            def cancel() -> dict[str, Any]:
                out = _result(p, deck)
                out["cancelled"] = self._cancel(p)
                return out
            return cancel
        if cmd.verb == "press":
            if p.kind is not Kind.TRIGGER:
                return Refusal(KIND, f"{p.id} is {_kind(p)}, not a trigger: set it")
            return lambda: (p.fire(), _result(p, deck))[1]
        return Refusal(BAD_COMMAND, f"no verb {cmd.verb!r}")


def _kind(p: Param) -> str:
    return {Kind.CONTINUOUS: "continuous", Kind.ENUM: "a choice", Kind.TOGGLE: "on or off",
            Kind.TRIGGER: "a trigger", Kind.TEXT: "text"}[p.kind]


def _norm_arg(p: Param, u: Any, what: str) -> Refusal | None:
    if not finite(u) or not 0.0 <= u <= 1.0:
        return Refusal(BAD_VALUE, f"{p.id} takes {what} as a number from 0 to 1, not {u!r}")
    return None


def _moved(p: Param, now: float, read: float) -> bool:
    """Has `p`'s base moved from the norm a client `read`? A continuous param
    by more than a detent (the short way round on a wrapped range); a choice
    or a toggle by any detent at all."""
    steps = max(p.steps, 1)
    if p.kind is not Kind.CONTINUOUS:
        return round(now * steps) != round(read * steps)
    d = abs(now - read)
    d = min(d, 1.0 - d) if p.wrap else d
    return d > 1.0 / steps + 1e-9


def _set(p: Param, args: Any, deck: Any) -> Landing | Refusal:
    if p.kind is Kind.TRIGGER:
        return Refusal(KIND, f"{p.id} is a trigger: press it")
    if p.kind is Kind.TEXT:
        return Refusal(KIND, f"{p.id} is text, which no command sets")
    if "if" in args:
        if (why := _norm_arg(p, args["if"], "if")) is not None:
            return why
        now = p.norm
        if _moved(p, now, float(args["if"])):
            return Refusal(MOVED, f"{p.id} has moved since it was read: its base is {now:.3f} "
                                  f"({p.text()}), not {float(args['if']):.3f}; read it again")
    if "norm" in args:
        if (why := _norm_arg(p, args["norm"], "a norm")) is not None:
            return why
        u = float(args["norm"])
        return lambda: (p.set_norm(u), _result(p, deck))[1]
    if "value" in args:
        if p.kind is not Kind.CONTINUOUS:
            return Refusal(KIND, f"{p.id} is {_kind(p)}: set it by {NOT_KIND[p.kind]}")
        v = args["value"]
        if not finite(v):
            return Refusal(BAD_VALUE, f"{p.id} takes a value in its own units, not {v!r}")
        return lambda: (p.set_value(float(v)), _result(p, deck))[1]
    if "choice" in args:
        if p.kind is not Kind.ENUM:
            return Refusal(KIND, f"{p.id} is {_kind(p)}: set it by {NOT_KIND[p.kind]}")
        names = list(p.names)
        name = args["choice"]
        if name not in names:
            return Refusal(NO_CHOICE, f"{p.id} has no choice {name!r}: its choices are "
                                      f"{', '.join(map(str, names)) or 'none'}")
        i = names.index(name)
        return lambda: (p.set(i), _result(p, deck))[1]
    on = args["on"]
    if p.kind is not Kind.TOGGLE:
        return Refusal(KIND, f"{p.id} is {_kind(p)}: set it by {NOT_KIND[p.kind]}")
    if not isinstance(on, bool):
        return Refusal(BAD_VALUE, f"{p.id} takes on as true or false, not {on!r}")
    return lambda: (p.set(on), _result(p, deck))[1]


def _nudge(p: Param, args: Any, deck: Any) -> Landing | Refusal:
    if p.kind is not Kind.CONTINUOUS:
        return Refusal(KIND, f"{p.id} is {_kind(p)}: a nudge moves only a continuous param; set it")
    if "norm" in args:
        d = args["norm"]
        if not finite(d) or not -1.0 <= d <= 1.0:
            return Refusal(BAD_VALUE, f"{p.id} takes a nudge as a norm from -1 to 1, not {d!r}")

        def by_norm() -> dict[str, Any]:
            u = p.norm + float(d)
            p.set(p._value_of_norm(u % 1.0 if p.wrap else min(max(u, 0.0), 1.0)))
            return _result(p, deck)
        return by_norm
    d = args["value"]
    if not finite(d):
        return Refusal(BAD_VALUE, f"{p.id} takes a nudge in its own units, not {d!r}")
    return lambda: (p.nudge(float(d)), _result(p, deck))[1]


def _goal(p: Param, target: Any) -> float:
    """The norm a glide heads for: a ramp's target in `set`'s forms."""
    if "norm" in target:
        return float(target["norm"])
    if "value" in target and p.kind is Kind.CONTINUOUS:
        v = float(target["value"])
        lo, hi = p._bounds()
        v = lo + (v - lo) % (hi - lo) if p.wrap else min(max(v, lo), hi)
        return float(p._norm_of(v))
    if "choice" in target:
        return float(p._norm_of(list(p.names).index(target["choice"])))
    return 1.0 if target.get("on") else 0.0


def _json_value(p: Param) -> Any:
    v: Any = p.base
    if p.kind is Kind.TOGGLE:
        return bool(v)
    if p.kind is Kind.ENUM:
        return int(v)
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v) if math.isfinite(v) else None
    return None


def _result(p: Param, deck: Any) -> dict[str, Any]:
    """What `p` landed on, in the three forms, and who owns it."""
    out: dict[str, Any] = {"id": p.id, "text": p.text()}
    if p.kind is not Kind.TRIGGER:
        out["norm"] = round(p.norm, 6)
        out["value"] = _json_value(p)
    if p.kind is Kind.CONTINUOUS:
        out["detent"] = p.position()
    elif p.kind is Kind.ENUM:
        names = list(p.names)
        i = int(_json_value(p))
        out["choice"] = names[i] if 0 <= i < len(names) else None
    table = getattr(deck, "table", None)
    b = table.owner(p.id) if table is not None else None
    if b is not None:
        out["owner"] = (f"{deck.router.describe(b)}: the base is {p.text()}; "
                        "the performer rides on it")
    return out


def _summary(batch: Batch) -> str:
    """The undo step's name for a batch with no label: what it set."""
    ids = list(dict.fromkeys(c.id for c in batch.commands))
    head = ", ".join(ids[:3])
    return f"{batch.commands[0].verb} {head}" + (f" and {len(ids) - 3} more" if len(ids) > 3 else "")
