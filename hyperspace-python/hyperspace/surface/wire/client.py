"""A Python client of ``hyperspace.control/1`` over ZeroMQ, for a language
controller such as Telephone's bridge.

It imports nothing of the engine's (only `zmq` and the standard library), so
it may be copied into another repository as it stands.

    from client import Engine, command

    with Engine.connect(name="telephone") as eng:     # reads the token file
        snap = eng.state                               # the snapshot read at connect
        r = eng.set("hueturn.1.speed", norm=0.55, label="slow the colour")
        if not r.ok:
            print(r.refusal.code, r.refusal.words)     # the engine's own words
        eng.ramp("shape.1.bright", value=2.0, over=4, unit="beats")
        eng.batch([command("set", "shape.1.speed", value=0.25),
                   command("set", "shape.1.depth4", value=1.8)], label="slower, deeper")
        eng.undo()                                     # "undo that": its last batch, one step
        for event in eng.poll(0.1):                    # what changed; a gap re-reads the snapshot
            ...

**What it does.** `connect` reads the discovery file the engine wrote
(``~/.hyperspace/control/control.json`` unless told another), says
``hello`` with the protocol, the token and a role, subscribes to the
events and reads a snapshot. A request waits for its answer; while it
waits, the events and the feed that arrive are kept for `poll`. A batch is
answered in the frame it lands, so a reply takes up to a frame.

**The events.** Each carries the log's ``run`` and a ``seq``. One whose
``seq`` is not the last plus one, or whose ``run`` is another, means some
were missed: the client reads a snapshot again (`state`), and `poll`
hands over a ``gap`` event first; `stale` is true until it lands, and a
snapshot the engine refuses ``busy`` (it reads a client's at most every
quarter second) is asked for again at the next `poll`. Events that arrive
before a snapshot lands are held, and those it does not cover follow it.

**Commands.** `command(verb, id, **args)` is one command as the protocol
has it (``if_`` for the compare-and-set's ``if``). `batch` sends several,
landed whole or refused whole; `set`, `ramp`, `cancel`, `undo` and `redo`
send one each. A batch names the graph epoch of the last snapshot unless
told otherwise (``epoch=None`` sends none), so ids read before a graph
change are refused ``stale-epoch`` rather than land on another node.

**The fast feed.** `subscribe(ids)` asks for the ids' values each frame
they change; `feed` is the newest of them, latest-wins.

**Ingest.** `ingest(lane, value, at=None)` feeds this client's lane
``<scheme>:<prefix>.<lane>`` (the `welcome`'s ``scheme`` and ``prefix``: the
name it said hello with, or ``<name>-<instance>`` with `Engine`'s
``instance``, an id the client keeps across runs so its lanes keep their
names; a lane name of letters, digits, ``_`` and ``-``) a value
on 0–1, as a performer's input, never a command: a routing row on the lane
makes it a performer of a param. It never waits: the socket keeps only the
newest message unsent, and each message carries every lane this client
has fed, so a lane's value is never lost to another's. `at` is when the
value was read, on this machine's monotonic clock in seconds
(``time.monotonic()``); the engine never lets an older `at` replace a
newer one. A value of None lets the lane go: its rows stop acting, and their
params are back on their bases, until its next value. A ``performer`` or a
``plugin`` may ingest.

**Keys.** A ``panel`` session sends its window's keys with `keys` once a
frame; the engine reads them ahead of its next frame's key rows and keeps
none past the session.

**Pictures.** `picture("output", "1")`, or `picture("node", ids=[...])` for
the deck's node thumbnails as one atlas, names the server the picture is
published under (``transport``: ``syphon``), its ``size``, its ``frame``
count and, for the atlas, each node's ``cells``. The engine publishes it
only while asked: ask again within the answer's ``hold`` seconds."""

from __future__ import annotations

import json
import os
import re
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Self

import zmq

PROTOCOL = "hyperspace.control/1"
DIR = "~/.hyperspace/control"
DISCOVERY = "control.json"
EVENT_TOPIC = b"E"
EVENT_HWM = 10_000
TIMEOUT_S = 5.0
RETRY_S = 0.3          # a refused snapshot is asked for again after this long


class EngineError(RuntimeError):
    """The engine did not answer, or refused a request that is not a batch:
    `code` and `words` are its own when it refused."""

    def __init__(self, code: str, words: str):
        super().__init__(f"{code}: {words}")
        self.code, self.words = code, words


# a lane's name as the engine takes it (`ingest.LANE`): a message naming one
# it refuses, or more than the welcome's ``max_lanes``, is dropped whole
LANE = re.compile(r"[A-Za-z0-9_-]{1,32}")
LANE_WORDS = "a lane is named by 1 to 32 letters, digits, '_' or '-', not {lane!r}"
LANES_WORDS = "a client feeds at most {most} lanes; {lane!r} would be one more"


@dataclass(frozen=True)
class Refusal:
    code: str
    words: str
    at: int | None = None


@dataclass
class Reply:
    """A batch's reply: `ok`, or the `refusal` and nothing written; each
    command's `results` (what it landed on); the deck, epoch and write
    serial after it."""

    ok: bool
    refusal: Refusal | None = None
    results: list[dict[str, Any]] = field(default_factory=list)
    deck: str = ""
    epoch: int = 0
    serial: int = 0
    dry: bool = False

    @classmethod
    def from_json(cls, doc: dict[str, Any]) -> Reply:
        r = doc.get("refusal")
        return cls(bool(doc.get("ok")),
                   Refusal(r["code"], r["words"], r.get("at")) if isinstance(r, dict) else None,
                   list(doc.get("results", [])), doc.get("deck", ""), int(doc.get("epoch", 0)),
                   int(doc.get("serial", 0)), bool(doc.get("dry", False)))


def command(verb: str, pid: str = "", **args: Any) -> dict[str, Any]:
    """One command: `verb` on `pid` with `args` (``if_`` is sent as ``if``)."""
    if "if_" in args:
        args["if"] = args.pop("if_")
    return {"verb": verb, "id": pid, **args}


def discovery(folder: str | Path | None = None) -> dict[str, Any]:
    """The engine's discovery file in `folder` (default `DIR`), read."""
    path = Path(folder if folder is not None else DIR).expanduser() / DISCOVERY
    try:
        return json.loads(path.read_text())
    except FileNotFoundError:
        raise EngineError("no-engine", f"no engine serves control here: {path} is missing") from None


class Engine:
    """One session with the engine (see the module)."""

    def __init__(self, found: dict[str, Any], *, name: str = "telephone", role: str = "performer",
                 timeout: float = TIMEOUT_S, token: str | None = None,
                 refuse_questions: bool = True, read: bool = True, instance: str | None = None,
                 wait: bool = False):
        self.found, self.timeout = found, timeout
        self.ctx = zmq.Context()
        self.dealer = self._socket(zmq.DEALER)
        self.dealer.connect(found["cmd"])
        self.events_sock = self.feed_sock = self.ingest_sock = None
        self.lanes: dict[str, list[float | None]] = {}   # every lane fed, as last fed
        self.asked = 0
        self.kept: deque[dict[str, Any]] = deque()       # events arrived, for `poll`
        self.held: deque[dict[str, Any]] = deque(maxlen=EVENT_HWM)   # events before a snapshot
        self.early: dict[int, dict[str, Any]] = {}       # answers to asks no longer waited on
        self.feed: dict[str, dict[str, Any]] = {}
        self.watching: frozenset[str] | None = None      # the ids subscribed; None: any the feed says
        self.state: dict[str, Any] | None = None
        self.seq: int | None = None
        self.run: str | None = None
        self.stale = False
        self.retry_at = 0.0
        self.pending: set[int] = set()                   # asks waited on now
        try:
            hello = self.ask({"op": "hello", "proto": PROTOCOL, "name": name, "role": role,
                              "token": found.get("token", "") if token is None else token,
                              "refuse_questions": refuse_questions,
                              **({} if instance is None else {"instance": instance}),
                              **({"wait": True} if wait else {})})
            self.welcome = hello
            self.id, self.role = hello["client"], hello["role"]
            self.events_sock = self._socket(zmq.SUB, RCVHWM=EVENT_HWM)
            self.events_sock.connect(hello["events"])
            self.events_sock.setsockopt(zmq.SUBSCRIBE, EVENT_TOPIC)
            self.feed_sock = self._socket(zmq.SUB, CONFLATE=1)
            self.feed_sock.connect(hello["feed"])
            self.feed_sock.setsockopt(zmq.SUBSCRIBE, hello["topic"].encode())
            self.topic = hello["topic"].encode()
            if hello.get("ingest"):
                self.ingest_key = hello["ingest_key"].encode()
                self.ingest_sock = self._socket(zmq.PUSH, CONFLATE=1)
                self.ingest_sock.connect(hello["ingest"])
            if read:
                self.snapshot()
        except BaseException:
            self.ctx.destroy(linger=0)
            raise

    @classmethod
    def connect(cls, folder: str | Path | None = None, **kw: Any) -> Engine:
        """A session with the engine whose discovery file is in `folder`."""
        return cls(discovery(folder), **kw)

    def _socket(self, kind: int, **opts: int) -> Any:
        s = self.ctx.socket(kind)
        s.setsockopt(zmq.LINGER, 0)
        for k, v in opts.items():
            s.setsockopt(getattr(zmq, k), v)
        return s

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ---- requests ----

    def ask(self, msg: dict[str, Any], timeout: float | None = None) -> dict[str, Any]:
        """`msg` sent and its answer returned; a refusal raises `EngineError`."""
        self.asked += 1
        ask = self.asked
        self.pending.add(ask)
        try:
            self.dealer.send(json.dumps({**msg, "ask": ask}).encode())
            end = time.monotonic() + (self.timeout if timeout is None else timeout)
            while True:
                got = self.early.pop(ask, None)
                if got is None:
                    left = end - time.monotonic()
                    if left <= 0:
                        raise EngineError("timeout", f"the engine did not answer {msg.get('op')} in time")
                    self._read(left)
                    continue
                if got.get("op") == "refusal":
                    r = got.get("refusal", {})
                    raise EngineError(r.get("code", ""), r.get("words", ""))
                return got
        finally:
            self.pending.discard(ask)

    def _wait(self, seconds: float) -> None:
        """`seconds` pass, reading whatever arrives meanwhile."""
        end = time.monotonic() + seconds
        while (left := end - time.monotonic()) > 0:
            self._read(left)

    def _read(self, wait: float) -> None:
        """Whatever has arrived on the three sockets, waiting up to `wait` s for any."""
        poller = zmq.Poller()
        for s in (self.dealer, self.events_sock, self.feed_sock):
            if s is not None:
                poller.register(s, zmq.POLLIN)
        ready = dict(poller.poll(max(0, int(wait * 1000))))
        if self.dealer in ready:
            while True:
                try:
                    got = json.loads(self.dealer.recv(zmq.NOBLOCK))
                except zmq.Again:
                    break
                if got.get("ask") in self.pending:      # an answer no one waits for is dropped
                    self.early[got.get("ask")] = got
        if self.events_sock is not None and self.events_sock in ready:
            while True:
                try:
                    data = self.events_sock.recv(zmq.NOBLOCK)
                except zmq.Again:
                    break
                self._event(json.loads(data[len(EVENT_TOPIC):]))
        if self.feed_sock is not None and self.feed_sock in ready:
            while True:
                try:
                    data = self.feed_sock.recv(zmq.NOBLOCK)
                except zmq.Again:
                    break
                said = json.loads(data[len(self.topic):]).get("ids", {})
                w = self.watching
                self.feed = said if w is None else {k: v for k, v in said.items() if k in w}

    def _event(self, e: dict[str, Any]) -> None:
        if self.seq is None or self.stale:
            self.held.append(e)              # read once the snapshot lands
            return
        seq, run = e.get("seq"), e.get("run")
        if run == self.run and isinstance(seq, int) and seq <= self.seq:
            return                           # the snapshot already holds it
        if run != self.run or seq != self.seq + 1:
            self.kept.append({"kind": "gap", "seq": seq, "run": run})
            self.stale = True
            self.held.append(e)
            return
        self.seq = seq
        self.kept.append(e)

    def snapshot(self, *, wait: float | None = None) -> dict[str, Any]:
        """The client's deck as it stands; the events go on from it. The
        engine reads a client's snapshots at most every quarter second: one
        it refuses ``busy`` is asked for again, for up to `wait` s (default
        the timeout)."""
        end = time.monotonic() + (self.timeout if wait is None else wait)
        while True:
            try:
                got = self.ask({"op": "snapshot"})["snapshot"]
                break
            except EngineError as e:
                if e.code != "busy" or time.monotonic() >= end:
                    raise
                self._wait(min(RETRY_S, max(end - time.monotonic(), 0.0)))
        self.state, self.seq, self.run = got, got["seq"], got["run"]
        self.stale = False
        held, self.held = list(self.held), deque(maxlen=EVENT_HWM)
        for e in held:
            self._event(e)
        return got

    def describe(self, ids: list[str] | None = None) -> dict[str, Any]:
        """Every param of the client's deck as the parameter surface describes
        it; with `ids`, only those, by id, each with what a control drawing it
        needs (its fader marks, its readouts at its ends, a taper's detents)."""
        msg: dict[str, Any] = {"op": "describe"}
        if ids is not None:
            msg["ids"] = list(ids)
        return self.ask(msg)["describe"]

    def subscribe(self, ids: list[str]) -> dict[str, Any]:
        """The fast feed watches `ids` (none: nothing); `feed` holds their
        newest values, and no id it no longer watches. The feed and the
        answer travel on different sockets, so the feed's first message may
        land before the answer: it is kept. One the earlier subscription
        sent may land after it, but always before the message that answers
        this one, which the engine sends whole."""
        before, self.watching = self.watching, None      # the new ids are not known until the answer
        try:
            got = self.ask({"op": "subscribe", "ids": list(ids)})["subscribed"]
        except BaseException:
            self.watching = before
            raise
        self.watching = frozenset(got["ids"])
        self.feed = {k: v for k, v in self.feed.items() if k in self.watching}
        return got

    def picture(self, kind: str, pid: str = "", ids: list[str] | None = None,
                page: int = 0) -> dict[str, Any]:
        """Where picture `pid` of `kind` (an atlas's page `page`) is published
        (see the module), and kept published for the answer's ``hold`` seconds."""
        msg: dict[str, Any] = {"op": "picture", "kind": kind, "id": pid}
        if ids is not None:
            msg["ids"] = list(ids)
        if page:
            msg["page"] = int(page)
        return self.ask(msg)["picture"]

    @property
    def epoch(self) -> int | None:
        return None if self.state is None else self.state.get("epoch")

    def batch(self, commands: list[dict[str, Any]], *, label: str = "", dry: bool = False,
              epoch: int | None | str = "read") -> Reply:
        """`commands` landed whole or refused whole, as one undo step named
        `label`. `epoch`: ``"read"``, the last snapshot's; None, none."""
        doc: dict[str, Any] = {"client": self.id, "label": label, "commands": list(commands)}
        e = self.epoch if epoch == "read" else epoch
        if e is not None:
            doc["epoch"] = e
        if dry:
            doc["dry"] = True
        return Reply.from_json(self.ask({"op": "batch", "batch": doc})["reply"])

    def set(self, pid: str, *, label: str = "", dry: bool = False, **args: Any) -> Reply:
        """One `set`: ``norm=``, ``value=``, ``choice=`` or ``on=``, and ``if_=``."""
        return self.batch([command("set", pid, **args)], label=label, dry=dry)

    def ramp(self, pid: str, *, over: float, unit: str = "s", label: str = "", dry: bool = False,
             **args: Any) -> Reply:
        """One `ramp` to what `set` takes, over `over` ``s``, ``beats`` or ``bars``."""
        return self.batch([command("ramp", pid, over=over, unit=unit, **args)], label=label, dry=dry)

    def cancel(self, pid: str) -> Reply:
        """The ramps on `pid` end where they are."""
        return self.batch([command("cancel", pid)])

    def undo(self, stack: str = "deck") -> Reply:
        """One step back on `stack`: this client's newest step there, taken at
        once (a ramp still running is cancelled and its before put back).
        Refused ``not-yours`` when the newest step there is another's, a
        person's change still being made among them."""
        return self.batch([command("undo", stack=stack)], epoch=None)

    def redo(self, stack: str = "deck") -> Reply:
        """The step this client's last undo on `stack` took back, landed again
        (a ramp's target at once)."""
        return self.batch([command("redo", stack=stack)], epoch=None)

    def ingest(self, lane: str, value: float | None, at: float | None = None) -> None:
        """`lane` fed `value` (0–1; None lets it go), read at `at` on this machine's
        monotonic clock (None: unsaid); never waits (see the module)."""
        if self.ingest_sock is None:
            raise EngineError("role", f"a {self.role} client may not ingest")
        if lane not in self.lanes:
            if not LANE.fullmatch(lane):
                raise EngineError("bad-value", LANE_WORDS.format(lane=lane))
            most = int(self.welcome.get("max_lanes", 0))
            if len(self.lanes) >= most:
                raise EngineError("refused", LANES_WORDS.format(most=most, lane=lane))
        self.lanes[lane] = [None if value is None else float(value), None if at is None else float(at)]
        try:
            self.ingest_sock.send(self.ingest_key + json.dumps({"lanes": self.lanes}).encode(), zmq.NOBLOCK)
        except zmq.Again:
            pass                             # the next message carries this lane too

    def tempo(self, said: dict[str, Any]) -> None:
        """A tempo reading (`tempo.Said`) on the ingest socket, which the engine
        takes from its Rekordbox source alone; never waits."""
        if self.ingest_sock is None:
            raise EngineError("role", f"a {self.role} client may not ingest")
        try:
            self.ingest_sock.send(self.ingest_key + json.dumps({"tempo": said, "lanes": self.lanes}).encode(),
                                  zmq.NOBLOCK)
        except zmq.Again:
            pass

    def keys(self, keys: dict[str, Any]) -> None:
        """A panel's keys this frame (``keys``: what its window holds down,
        what went down since the last, its typing and menu flags, what ⌘Z
        goes by), the engine's next frame's to read. It never waits: the
        engine answers only a refusal, which is dropped."""
        self.asked += 1
        self.dealer.send(json.dumps({"op": "keys", "ask": self.asked, "keys": keys}).encode())

    def patch_out(self) -> Reply:
        """The client's deck's loaded patch as one blob: the result's
        ``patch`` (its file's text), ``schema``, ``name``, ``dirty`` and
        ``unsaved``."""
        return self.batch([command("patch_out")], epoch=None)

    def patch_in(self, patch: str, *, air: bool = False) -> Reply:
        """`patch`, the text `patch_out` gave, loaded on the client's deck as
        one undo step; refused on a deck on air unless `air`."""
        return self.batch([command("patch_in", patch=patch, air=air)], epoch=None)

    # ---- the stream ----

    def poll(self, wait: float = 0.0) -> list[dict[str, Any]]:
        """The events that arrived, waiting up to `wait` s for the first;
        a gap reads the snapshot again (a ``gap`` event first)."""
        end = time.monotonic() + wait
        self._read(0.0)
        while not self.kept and (left := end - time.monotonic()) > 0:
            self._read(left)
        now = time.monotonic()
        if self.stale and now >= self.retry_at:
            try:
                self.snapshot(wait=0)
            except EngineError as e:
                if e.code != "busy":
                    raise
                self.retry_at = now + RETRY_S
        out = list(self.kept)
        self.kept.clear()
        return out

    def close(self) -> None:
        """Say bye and close the sockets."""
        try:
            if not self.dealer.closed:
                self.ask({"op": "bye"}, timeout=0.5)
        except EngineError:
            pass
        finally:
            self.ctx.destroy(linger=0)


def main() -> None:
    """``python client.py [folder]``: say hello, print the snapshot's head and follow the events."""
    import sys

    with Engine.connect(sys.argv[1] if len(sys.argv) > 1 else os.environ.get("HYPERSPACE_CONTROL")) as eng:
        s = eng.state or {}
        print(f"{eng.id} ({eng.role}) on {s.get('deck')}: {s.get('patch')}, epoch {s.get('epoch')}, "
              f"{len(s.get('values', {}).get('rows', []))} params")
        while True:
            for e in eng.poll(1.0):
                print(e)


if __name__ == "__main__":
    main()
