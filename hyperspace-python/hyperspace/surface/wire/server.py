"""The control API's server: ZeroMQ on one machine, read on the frame thread.

    [[devices]]
    role = "control"
    kind = "control"
    transport = "ipc"          # Unix sockets in `dir`; "tcp": 127.0.0.1, ports picked at open
    dir = "~/.hyperspace/control"   # the endpoints and the token, readable by this user alone
    roles = ["performer", "plugin"] # the roles a client may say hello as over the wire

An engine with no such entry, or with it switched off, opens no socket and
imports no `zmq`. The entry opens three sockets (DECISIONS, "The transport
is ZeroMQ"), and a fourth for what clients feed:

- **ROUTER** for the requests and their answers: `hello`, `snapshot`,
  `describe`, `subscribe`, `batch`, `ping`, `bye`. A client's DEALER sends
  one JSON object a message, with an ``op`` and an ``ask`` it picks; the
  answer carries the same ``ask``. ROUTER_MANDATORY with NOBLOCK makes an
  answer to a peer whose queue is full, or that has gone, fail at once: it
  is counted (`Server.drops`), never waited on, and a peer gone ends its
  session.
- **PUB** for the events (topic ``E``): each event the surface's log holds
  (`read.Watch`), once, in order, with its ``seq`` and the log's ``run``. A
  client that sees a ``seq`` that is not its last plus one, or another
  ``run``, has missed some and reads a snapshot.
- **PUB** for the fast feeds: topic the session's own, so a client receives
  only its own; each message is every id it watches as last read, so its
  conflating SUB, which keeps only the newest message, loses nothing.
- **PULL** for **ingest**: a performer's input as fast as its source moves
  it (a DAW's host lanes at 60–120 Hz, an XY pad under a finger), never a
  command. It writes no base: each value feeds a lane, ``client:<client>.<lane>``
  (`INGEST_SCHEME`), and a routing row on that lane makes it a performer of
  a param as an OSC or a MIDI lane is, so a param keeps one performer. A
  message is the session's ingest key (`KEY_LEN` bytes) followed by one
  JSON object, ``{"lanes": {<lane>: value | [value, at]}}`` (at most
  `MAX_LANES` entries; one with more is dropped whole): each value on 0–1
  (clamped; one that is not a finite number is dropped), `at` the sender's
  monotonic clock in seconds when it read the value. A lane is made by its
  first value (a name of `LANE` form, at most `MAX_LANES` a client); it
  holds its last value, as an OSC axis does, and goes when its session
  ends. ``<client>`` is the name the session said hello with, so a client
  that connects again feeds the lanes its rows name, unless another live
  session holds that name: then it is the session's id. Latest wins per
  lane: of the values read for a lane, the last read stands, except that
  one whose `at` is older than the newest `at` the lane has had never
  replaces it (a value with no `at` stands and leaves that `at` as it was). The key is minted at each hello and handed only in
  its `welcome` (a feed topic is no secret: any SUB of the feed PUB may
  read every topic), so a client feeds its own lanes and nobody else's;
  a message under no live session's key is dropped and counted
  (`Server.unkeyed`). Only `INGEST_ROLES` are given a key.

  Why PULL with no CONFLATE: CONFLATE keeps one message per socket, every
  peer's together, so the server's socket would drop one client's values
  for another's. Latest-wins is kept at both ends instead: the Python
  client's PUSH conflates (one message waits, the newest) and each message
  carries every lane it feeds, so nothing it dropped is lost; the server's
  PULL holds at most `INGEST_HWM` messages a client, and the frame reads at
  most `MAX_INGEST` of them, every client's together, for at most
  `INGEST_MS`, keeping the newest per lane. A sender faster than that costs
  the frame no more: what it sent waits in the socket for the next frame.

**Who may connect.** `dir` is the user's alone (mode 0700; one readable by
others is refused), and in it `control.json` (mode 0600) names the protocol,
the endpoints and a token made at each open. A `hello` must carry the
protocol's name and version as this engine speaks it, that token, and a
role from `roles`; the panel's role is not admitted over the wire unless the
entry lists it. A session is keyed by its ROUTER identity: the engine hands
`Surface.land` the session its connection said hello as, never one the
message names. A session ends on `bye`, or when its peer has gone: every
`PROBE_S` each session is sent a ``here``, which ROUTER_MANDATORY refuses at
once for a peer no longer connected (libzmq's heartbeats find a TCP peer
that went silently). A client that is idle but connected keeps its session
however long it says nothing.

**The frame.** `ControlDevice.poll` runs at its place in the scene-setter
slot, before the registry's `ClientsDevice`: it publishes the events and
feeds the slot read the frame before, then reads requests, each answered at
once but a batch, which it queues (`ClientsDevice.send`) to land in this
same frame, whose answer is sent as it lands. It reads at most
`MAX_MESSAGES` a frame, every client's together, and stops once it has
spent `READ_MS` reading (at least one is read a frame); then what clients
fed, within its own bounds (above), which the device's `feed` publishes
under `INGEST_SCHEME` in the feed slot and an armed Learn may take (a lane
moved `LEARN_TRAVEL` from where it was when the Learn was armed); ZeroMQ's ROUTER
takes them from each peer in turn. A message over `MAX_BYTES` drops its
peer (ZeroMQ's MAXMSGSIZE). A batch from a client of any role but
``panel`` holds at most `MAX_COMMANDS` commands; one with more is refused
whole in words, so no one batch costs the landing more than a few ms.
Nothing here blocks or starts a thread: libzmq's I/O thread moves the bytes.

**Hot reload.** The sockets, the sessions and the token live on the
`Server` this device holds (its `targets`), never in this module's globals,
so a reload re-classes them and every client stays connected."""

from __future__ import annotations

import contextlib
import json
import math
import os
import re
import secrets
import stat
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ... import __version__
from ...devices import CLIENT_SCHEME, Base, Port
from ..clients import PANEL, PERFORMER, PLUGIN, ROLES, VERBS_OF
from ..commands import PROTOCOL, VERBS, Batch, Reply
from ..refusal import BAD_COMMAND, BAD_TOKEN, NO_CLIENT, ROLE, WRONG_PROTOCOL, Refusal

DIR = "~/.hyperspace/control"
DISCOVERY = "control.json"
TRANSPORTS = ("ipc", "tcp")
LOOPBACK = "127.0.0.1"
MAX_MESSAGES = 64          # requests read a frame, every client's together
READ_MS = 2.0              # the reading's time a frame; one request is always read
MAX_BYTES = 1 << 16        # a request's largest; a peer that sends more is dropped
MAX_COMMANDS = 64          # a batch's commands over the wire, but a panel's
EVENT_HWM = 10_000         # events queued a subscriber before it loses the oldest
FEED_HWM = 4
EVENT_TOPIC = b"E"
PROBE_S = 1.0              # how often each session's peer is asked whether it is still there
HEARTBEAT_MS = (1000, 5000)   # libzmq's heartbeat on the ROUTER: its interval, and silence that drops a peer
IPC_MAX = 100              # an ipc:// path's longest, in bytes (macOS's sun_path is 104)
INGEST_SCHEME = CLIENT_SCHEME   # the lanes clients feed: client:<client>.<lane>
INGEST_ROLES = (PERFORMER, PLUGIN)  # the roles given an ingest key
MAX_INGEST = 256           # ingest messages read a frame, every client's together
INGEST_MS = 1.0            # the ingest's time a frame; one message is always read
INGEST_HWM = 16            # ingest messages queued from one client before it waits
MAX_LANES = 32             # the lanes one client feeds
LANE = re.compile(r"[A-Za-z0-9_-]{1,32}")   # a lane's name: no dot, so <client>.<lane> is one client's
KEY_LEN = 32               # an ingest key's length, in bytes (hex)
LEARN_TRAVEL = 0.25        # a lane this far from where it was when a Learn was armed completes it
OPS = ("hello", "snapshot", "describe", "subscribe", "batch", "ping", "bye")

PROTOCOL_WORDS = "this engine speaks {ours}, not {theirs!r}; update the client"
TOKEN_WORDS = "the token is not this engine's; read it again from {path}"
ROLE_WORDS = "this engine admits {roles} over the wire, not {role!r}"
COMMANDS_WORDS = "a batch holds at most {most} commands over the wire, not {n}; send them as more batches"
HELLO_FIRST = "say hello first"


@dataclass
class Session:
    """One connection that said hello: its ROUTER identity, its surface
    `client`, its feed topic, its feed's ids as last read (`feed`), sent
    whole, its ingest `key` (empty: its role may not ingest), the `prefix`
    its lanes are named under and the lanes it feeds (`lanes`: its name →
    the lane's under `INGEST_SCHEME`)."""

    ident: bytes
    client: Any
    topic: bytes
    feed: dict[str, Any] = field(default_factory=dict)
    key: bytes = b""
    prefix: str = ""
    lanes: dict[str, str] = field(default_factory=dict)


def _number(x: Any) -> float | None:
    """`x` as a finite float, or None (a bool is no number)."""
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    x = float(x)
    return x if math.isfinite(x) else None


_clock = time.perf_counter


def _folder(raw: Any) -> Path:
    if not isinstance(raw, str) or not raw:
        raise ValueError(f"dir = {raw!r} is not a folder")
    return Path(raw).expanduser()


def _private(folder: Path) -> None:
    """`folder` made if missing, mode 0700; refused when anyone else may read it."""
    if not folder.exists():
        folder.mkdir(parents=True, mode=0o700)
    st = folder.stat()
    if not stat.S_ISDIR(st.st_mode):
        raise ValueError(f"{folder} is not a folder")
    if st.st_uid != os.getuid():
        raise ValueError(f"{folder} is another user's")
    if st.st_mode & 0o077:
        raise ValueError(f"{folder} can be read by other users; give the control files a "
                         "folder of their own")


def _alive(pid: Any) -> bool:
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _write_private(path: Path, text: str) -> None:
    """`text` into `path`, mode 0600, replaced whole."""
    tmp = path.with_name(f".{path.name}.{os.getpid()}")
    with contextlib.suppress(FileNotFoundError):
        tmp.unlink()
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(text)
    os.replace(tmp, path)


def _finite(x: Any) -> Any:
    """`x` with every float JSON cannot hold (NaN, ±inf) as None, an array
    (a stream's spectrum) as its list, and anything else it cannot hold as
    its words."""
    if hasattr(x, "tolist"):
        return _finite(x.tolist())
    if isinstance(x, float):
        return x if math.isfinite(x) else None
    if isinstance(x, dict):
        return {str(k): _finite(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_finite(v) for v in x]
    if x is None or isinstance(x, (str, int)):
        return x
    return str(x)


def _listed(x: Any) -> Any:
    """An array (a stream's spectrum) as its list, at C speed; anything else JSON cannot hold refused."""
    if hasattr(x, "tolist"):
        return x.tolist()
    raise TypeError(type(x).__name__)


def _encode(doc: dict[str, Any]) -> bytes:
    """`doc` as strict JSON; never raises: what JSON cannot hold is made so (`_finite`)."""
    try:  # DEBT: wire-spectrum-whole
        return json.dumps(doc, separators=(",", ":"), allow_nan=False, default=_listed).encode()
    except (ValueError, TypeError):
        return json.dumps(_finite(doc), separators=(",", ":"), allow_nan=False).encode()


class Server:
    """The sockets, the sessions and the token (see the module). Made by
    `ControlDevice.open`; `serve` once a frame; `close` once. A server made
    by a build without ingest and re-classed by a hot reload reads these
    class defaults: no PULL, no lanes, no keys, so it serves on as it did."""

    # never written on the class: a server with a PULL holds its own
    pull: Any = None
    keys: dict[bytes, Session] = {}     # noqa: RUF012
    order: list[str] = []               # noqa: RUF012
    names: dict[str, int] = {}          # noqa: RUF012
    values: list[float] = []            # noqa: RUF012
    ats: list[float | None] = []        # noqa: RUF012
    moved: set[int] = set()             # noqa: RUF012
    ingested = 0
    ingest_cost = 0.0
    unkeyed = unread = late = 0

    def __init__(self, folder: Path, transport: str = "ipc", roles: tuple[str, ...] = (PERFORMER, PLUGIN)):
        import zmq

        self.zmq = zmq
        self.folder, self.transport, self.roles = folder, transport, tuple(roles)
        self.path = folder / DISCOVERY
        _private(folder)
        try:
            other = json.loads(self.path.read_text()).get("pid")
        except (OSError, ValueError, AttributeError):
            other = None
        if other == os.getpid():
            raise ValueError(f"this engine already serves control from {folder}")
        if _alive(other):
            raise ValueError(f"another engine (pid {other}) serves control from {folder}; if none "
                             f"runs, remove {self.path}")
        self.ctx = zmq.Context(io_threads=1)
        self.router = self._socket(zmq.ROUTER, ROUTER_MANDATORY=1, MAXMSGSIZE=MAX_BYTES,
                                   HEARTBEAT_IVL=HEARTBEAT_MS[0], HEARTBEAT_TIMEOUT=HEARTBEAT_MS[1])
        self.events = self._socket(zmq.PUB, SNDHWM=EVENT_HWM)
        self.feeds = self._socket(zmq.PUB, SNDHWM=FEED_HWM)
        self.pull = self._socket(zmq.PULL, RCVHWM=INGEST_HWM, MAXMSGSIZE=MAX_BYTES)
        self.addr: dict[str, str] = {}
        try:
            for name, sock in (("cmd", self.router), ("events", self.events), ("feed", self.feeds),
                               ("ingest", self.pull)):
                if transport == "ipc":
                    addr = f"ipc://{folder / name}.sock"
                    if len(addr.encode()) - len("ipc://") > IPC_MAX:
                        raise ValueError(f"{folder} is too long a path for a Unix socket; "
                                         "give `dir` a shorter one, or transport = \"tcp\"")
                    sock.bind(addr)
                else:
                    addr = f"tcp://{LOOPBACK}:{sock.bind_to_random_port(f'tcp://{LOOPBACK}')}"
                self.addr[name] = addr
            self.token = secrets.token_hex(16)
            _write_private(self.path, json.dumps({
                "proto": PROTOCOL, "pid": os.getpid(), "token": self.token,
                "roles": list(self.roles), **self.addr}, indent=1) + "\n")
        except Exception:
            self.ctx.destroy(linger=0)
            raise
        self.sessions: dict[bytes, Session] = {}
        self.sent: int | None = None        # the last event seq published
        self.probed = 0.0
        self.drops = 0                      # answers a full or gone peer could not take
        self.gone: list[str] = []           # clients whose peer went while answered, ended next frame
        self.cost = 0.0                     # the last frame's serve, in ms
        self.reads = 0                      # the last frame's requests read
        self.keys = {}                      # ingest key → its session
        self.order = []                     # the lanes clients feed, in their index order
        self.names = {}                     # lane → index; a new dict whenever a lane comes or goes
        self.values = []
        self.ats = []                       # each lane's newest host time, None: none said
        self.moved = set()                  # the lanes a value reached this frame
        self.ingested = 0                   # the last frame's ingest messages read
        self.ingest_cost = 0.0              # the last frame's ingest, in ms
        self.unkeyed = 0                    # ingest messages under no live session's key
        self.unread = 0                     # ingest messages or values that could not be read
        self.late = 0                       # values older, by host time, than their lane's

    def _socket(self, kind: int, **opts: int) -> Any:
        s = self.ctx.socket(kind)
        s.setsockopt(self.zmq.LINGER, 0)
        for k, v in opts.items():
            s.setsockopt(getattr(self.zmq, k), v)
        return s

    @property
    def endpoint(self) -> str:
        return self.addr.get("cmd", "")

    # ---- the frame ----

    def serve(self, clients: Any, now: float) -> None:
        """One frame: the events and feeds published, then the requests read."""
        t0 = time.perf_counter()
        surface = clients.surface
        self._publish(surface)
        zmq = self.zmq
        self.reads = 0
        start = _clock()
        for n in range(MAX_MESSAGES):
            if n and (_clock() - start) * 1000.0 >= READ_MS:
                break
            try:
                frames = self.router.recv_multipart(zmq.NOBLOCK)
            except zmq.Again:
                break
            self.reads += 1
            if len(frames) != 2:
                continue                     # not a DEALER's one-part message
            ident, data = frames
            self._handle(ident, data, clients, surface)
        if self.pull is not None:
            self.ingest()
        if now - self.probed >= PROBE_S or now < self.probed:
            self.probed = now
            for s in list(self.sessions.values()):
                self.send(s.ident, {"op": "here"})
            self.settle(surface)
        self.cost = (time.perf_counter() - t0) * 1000.0

    def _publish(self, surface: Any) -> None:
        w = surface.watched
        if self.sent is None:
            self.sent = w.seq                # what was said before the server opened is the snapshot's
        if w.seq > self.sent:
            new = []
            for e in reversed(w.log):
                if e["seq"] <= self.sent:
                    break
                new.append(e)
            run = w.run
            for e in reversed(new):
                self._pub(self.events, EVENT_TOPIC + _encode({"run": run, **e}))
            self.sent = w.seq
        for s in self.sessions.values():
            if getattr(s.client, "feed", None) is None:
                continue
            got = surface.take_feed(s.client)
            if got:
                s.feed.update(got)
                self._pub(self.feeds, s.topic + _encode({"ids": s.feed}))

    # ---- ingest ----

    def ingest(self) -> None:
        """What clients fed since the last frame, within `MAX_INGEST`
        messages and `INGEST_MS`, into the lanes (see the module)."""
        t0 = _clock()
        zmq, recv, keys = self.zmq, self.pull.recv, self.keys
        self.moved = set()
        n = 0
        while n < MAX_INGEST:
            if n and (_clock() - t0) * 1000.0 >= INGEST_MS:
                break
            try:
                data = recv(zmq.NOBLOCK)
            except zmq.Again:
                break
            n += 1
            s = keys.get(data[:KEY_LEN])
            if s is None:
                self.unkeyed += 1
                continue
            self._fed(s, data[KEY_LEN:])
        self.ingested = n
        self.ingest_cost = (_clock() - t0) * 1000.0

    def _fed(self, s: Session, body: bytes) -> None:
        try:
            lanes = json.loads(body).get("lanes")
        except (ValueError, AttributeError, RecursionError):
            lanes = None
        if not isinstance(lanes, dict) or len(lanes) > MAX_LANES:
            self.unread += 1
            return
        names, values, ats = self.names, self.values, self.ats
        for name, got in lanes.items():
            if isinstance(got, list) and len(got) == 2:
                v, at = _number(got[0]), got[1]
                if at is not None:
                    at = _number(at)
                    if at is None:
                        v = None
            else:
                v, at = _number(got), None
            if v is None:
                self.unread += 1
                continue
            full = s.lanes.get(name)
            if full is None:
                full = self._lane(s, name)
                if full is None:
                    self.unread += 1
                    continue
                names = self.names
            i = names[full]
            was = ats[i]
            if at is not None and was is not None and at < was:
                self.late += 1
                continue
            values[i] = 0.0 if v < 0.0 else min(v, 1.0)
            if at is not None:
                ats[i] = at
            self.moved.add(i)

    def _lane(self, s: Session, name: Any) -> str | None:
        """A new lane `name` of session `s`; None when the name has not `LANE`'s
        form or the session feeds `MAX_LANES` already."""
        if not isinstance(name, str) or not LANE.fullmatch(name) or len(s.lanes) >= MAX_LANES:
            return None
        full = s.lanes[name] = f"{s.prefix}.{name}"     # DEBT: ingest-lanes-by-session-id
        self.names = {**self.names, full: len(self.order)}
        self.order.append(full)
        self.values.append(0.0)
        self.ats.append(None)
        return full

    def _drop_lanes(self, s: Session) -> None:
        """Session `s`'s lanes gone, the others kept in their order (and
        what moved this frame among them)."""
        lanes = getattr(s, "lanes", None)
        if not lanes:
            return
        gone = set(lanes.values())
        s.lanes = {}
        keep = [i for i, full in enumerate(self.order) if full not in gone]
        now = {old: new for new, old in enumerate(keep)}
        self.order = [self.order[i] for i in keep]
        self.values = [self.values[i] for i in keep]
        self.ats = [self.ats[i] for i in keep]
        self.names = {full: i for i, full in enumerate(self.order)}
        self.moved = {now[i] for i in self.moved if i in now}

    def publish_lanes(self, sources: Any) -> None:
        """The lanes clients feed, under `INGEST_SCHEME` in `sources` (the
        feed slot): their names, labels and rests when they changed, then
        the vector; nothing under the scheme while no client feeds one."""
        if not self.order:
            unpublish(sources)
            return
        if sources.names.get(INGEST_SCHEME) is not self.names:
            sources.labels[INGEST_SCHEME] = list(self.order)
            sources.rests[INGEST_SCHEME] = [0.0] * len(self.order)
            sources.names[INGEST_SCHEME] = self.names
        sources.feed(INGEST_SCHEME, self.values)

    def _pub(self, sock: Any, data: bytes) -> None:
        try:
            sock.send(data, self.zmq.NOBLOCK)
        except self.zmq.Again:
            self.drops += 1

    # ---- one request ----

    def _handle(self, ident: bytes, data: bytes, clients: Any, surface: Any) -> None:
        try:
            msg = json.loads(data)
        except ValueError as e:
            self._refuse(ident, None, Refusal(BAD_COMMAND, f"a message is one JSON object: {e}"))
            return
        if not isinstance(msg, dict):
            self._refuse(ident, None, Refusal(BAD_COMMAND, "a message is one JSON object"))
            return
        op, ask = msg.get("op"), msg.get("ask")
        if op == "hello":
            self._hello(ident, ask, msg, surface)
            return
        s = self.sessions.get(ident)
        if s is None:
            self._refuse(ident, ask, Refusal(NO_CLIENT, HELLO_FIRST))
            return
        c = s.client
        if op == "snapshot":
            self._answer(ident, ask, "snapshot", surface.snapshot(c))
        elif op == "describe":
            self._answer(ident, ask, "describe", surface.describe(c))
        elif op == "subscribe":
            got = surface.subscribe(c, msg.get("ids"))
            if not isinstance(got, Refusal):
                s.feed = {}
            self._answer(ident, ask, "subscribed", got)
        elif op == "batch":
            self._batch(s, ask, msg.get("batch"), clients)
        elif op == "ping":
            self.send(ident, {"op": "pong", "ask": ask})
        elif op == "bye":
            self._end(s, surface)
            self.send(ident, {"op": "bye", "ask": ask})
        else:
            self._refuse(ident, ask, Refusal(BAD_COMMAND, f"no op {op!r}: the ops are {', '.join(OPS)}"))

    def _hello(self, ident: bytes, ask: Any, msg: dict[str, Any], surface: Any) -> None:
        # DEBT: control-token-names-no-role
        proto = msg.get("proto")
        if proto != PROTOCOL:
            self._refuse(ident, ask, Refusal(WRONG_PROTOCOL, PROTOCOL_WORDS.format(ours=PROTOCOL, theirs=proto)))
            return
        if not secrets.compare_digest(str(msg.get("token", "")).encode(), self.token.encode()):
            self._refuse(ident, ask, Refusal(BAD_TOKEN, TOKEN_WORDS.format(path=self.path)))
            return
        role = msg.get("role", PERFORMER)
        if role not in self.roles:
            self._refuse(ident, ask, Refusal(ROLE, ROLE_WORDS.format(roles=", ".join(self.roles), role=role)))
            return
        old = self.sessions.get(ident)
        if old is not None:
            self._end(old, surface)
        build = msg.get("build")
        got = surface.hello(msg.get("name", ""), role, refuse_questions=msg.get("refuse_questions") is True,
                            build=build if isinstance(build, str) else None)
        if isinstance(got, Refusal):
            self._refuse(ident, ask, got)
            return
        topic = secrets.token_hex(6).encode()
        s = self.sessions[ident] = Session(ident, got, topic)
        verbs = VERBS_OF.get(got.role)
        welcome = {"op": "welcome", "ask": ask, "proto": PROTOCOL, "build": __version__,
                   "client": got.id, "role": got.role, "topic": topic.decode(),
                   "events": self.addr["events"], "feed": self.addr["feed"],
                   "ops": list(OPS), "verbs": sorted(VERBS if verbs is None else verbs),
                   "max_bytes": MAX_BYTES,
                   "max_commands": None if got.role == PANEL else MAX_COMMANDS}
        if got.role in INGEST_ROLES and self.pull is not None:
            s.key = secrets.token_hex(KEY_LEN // 2).encode()
            self.keys[s.key] = s
            name = msg.get("name", "")
            held = {o.prefix for o in self.sessions.values() if o is not s}
            s.prefix = name if name not in held else got.id
            welcome.update(ingest=self.addr["ingest"], ingest_key=s.key.decode(), scheme=INGEST_SCHEME,
                           max_lanes=MAX_LANES, clock=time.monotonic())
        self.send(ident, welcome)

    def _batch(self, s: Session, ask: Any, doc: Any, clients: Any) -> None:
        got = Batch.from_json(doc)
        if not isinstance(got, Refusal) and s.client.role != PANEL and len(got.commands) > MAX_COMMANDS:
            got = Refusal(BAD_COMMAND, COMMANDS_WORDS.format(most=MAX_COMMANDS, n=len(got.commands)))
        if isinstance(got, Refusal):
            self.send(s.ident, {"op": "reply", "ask": ask, "reply": Reply(False, got).to_json()})
            return
        why = clients.send(s.client, got, self._replier(s.ident, ask))
        if why is not None:
            self.send(s.ident, {"op": "reply", "ask": ask, "reply": Reply(False, why).to_json()})

    def _replier(self, ident: bytes, ask: Any) -> Callable[[Reply], None]:
        return lambda reply: self.send(ident, {"op": "reply", "ask": ask, "reply": reply.to_json()})

    def _answer(self, ident: bytes, ask: Any, op: str, got: Any) -> None:
        if isinstance(got, Refusal):
            self._refuse(ident, ask, got)
        else:
            self.send(ident, {"op": op, "ask": ask, op: got})

    def _refuse(self, ident: bytes, ask: Any, r: Refusal) -> None:
        self.send(ident, {"op": "refusal", "ask": ask, "refusal": r.to_json()})

    def send(self, ident: bytes, doc: dict[str, Any]) -> None:
        """`doc` to the peer `ident`, now or never: a full peer's answer is
        counted, a gone peer's session ended."""
        data = _encode(doc)
        zmq = self.zmq
        try:
            self.router.send_multipart([ident, data], zmq.NOBLOCK)
        except zmq.Again:
            self.drops += 1
        except zmq.ZMQError:                 # EHOSTUNREACH: the peer has gone
            self.drops += 1
            s = self.sessions.get(ident)
            if s is not None:
                self._forget(s)
                self.gone.append(s.client.id)

    def _forget(self, s: Session) -> None:
        """Session `s` gone from the server: its key and its lanes with it."""
        self.sessions.pop(s.ident, None)
        self.keys.pop(s.key, None)
        self._drop_lanes(s)

    def _end(self, s: Session, surface: Any) -> None:
        self._forget(s)
        surface.bye(s.client.id)

    def settle(self, surface: Any) -> None:
        """Sessions whose peer went while being answered end on `surface`."""
        gone, self.gone = self.gone, []
        for cid in gone:
            surface.bye(cid)

    def close(self, surface: Any = None) -> None:
        """Every session ended, the sockets closed and the files removed."""
        if surface is not None:
            self.settle(surface)
            for s in list(self.sessions.values()):
                self._end(s, surface)
        self.sessions.clear()
        if self.pull is not None:
            self.keys.clear()
        self.ctx.destroy(linger=0)
        try:
            mine = json.loads(self.path.read_text()).get("token") == self.token
        except (OSError, ValueError, AttributeError):
            mine = False
        if mine:
            with contextlib.suppress(OSError):
                self.path.unlink()
        if mine and self.transport == "ipc":
            for addr in self.addr.values():
                with contextlib.suppress(OSError):
                    Path(addr.removeprefix("ipc://")).unlink()


def unpublish(sources: Any) -> None:
    """Nothing under `INGEST_SCHEME` in `sources`: no lanes, no names."""
    for d in (sources.feeds, sources.labels, sources.rests, sources.names):
        d.pop(INGEST_SCHEME, None)


class ControlDevice(Base):
    """The server as a `[[devices]]` entry (see the module). It delivers no
    row: what its clients send lands through the registry's `ClientsDevice`,
    after every listed device. It feeds the lanes its clients ingest, under
    `INGEST_SCHEME`, every deck's alike (it is no controller a player holds)."""

    kind = "control"
    controller = False
    schemes = (INGEST_SCHEME,)
    feeds = (INGEST_SCHEME,)

    @property
    def wants(self) -> tuple[str, ...]:
        return (INGEST_SCHEME,)

    def _clients(self) -> Any:
        return getattr(getattr(self.ctx, "devices", None), "clients", None)

    def open(self) -> None:
        transport = self.entry.get("transport", "ipc")
        if transport not in TRANSPORTS:
            raise ValueError(f"transport = {transport!r}: one of {', '.join(TRANSPORTS)}")
        roles = self.entry.get("roles", [PERFORMER, PLUGIN])
        if not isinstance(roles, list) or not roles or any(r not in ROLES for r in roles):
            raise ValueError(f"roles = {roles!r}: a list of {', '.join(ROLES)}")
        self.io = Server(_folder(self.entry.get("dir", DIR)), transport, tuple(roles))

    def poll(self, dt: float, now: float) -> None:
        io, clients = self.io, self._clients()
        if io is None:
            return
        if clients is None:
            raise RuntimeError("this engine has no control API to serve")
        io.settle(clients.surface)
        io.serve(clients, now)

    def learn(self, learn) -> bool:
        """An armed Learn a lane may complete: one a value moved
        `LEARN_TRAVEL` from where it was when the Learn was armed (a lane
        made since: from its first value) lands a route on it
        (`learn_source`). The lanes where they were are kept while that arm
        lasts; arming again, another param or the same, reads them afresh."""
        io = self.io
        if io is None or learn is None or getattr(learn, "learning", None) is None:
            self.__dict__.pop("_armed", None)
            return False
        arm = (learn.learning, getattr(learn, "armed_n", 0))
        got = self.__dict__.get("_armed")
        if got is None or got[0] != arm:
            got = self.__dict__["_armed"] = (arm, dict(zip(io.order, io.values, strict=True)))
        armed = got[1]
        if not io.moved or not learn.routable(learn.target_for(learn.learning)):
            return False
        for i in sorted(io.moved):
            full, v = io.order[i], io.values[i]
            was = armed.setdefault(full, v)
            source = f"{INGEST_SCHEME}:{full}"
            if abs(v - was) >= LEARN_TRAVEL and learn.accepts(source):
                learn.learn_source(source)
                return False
        return False

    def feed(self, sources) -> None:
        io = self.io
        self.__dict__["_sources"] = sources     # told on close that the lanes are gone
        if io is not None:
            io.publish_lanes(sources)

    @property
    def sources(self) -> tuple[Port, ...]:
        io = self.io
        if io is None:
            return ()
        return tuple(Port(full, full, group="clients", scheme=INGEST_SCHEME) for full in io.order)

    def close(self) -> None:
        io, self.io = self.io, None
        if io is not None:
            clients = self._clients()
            io.close(clients.surface if clients is not None else None)
        sources = self.__dict__.pop("_sources", None)
        if sources is not None:
            unpublish(sources)

    @property
    def last(self) -> str:
        io = self.io
        if io is None:
            return ""
        n = len(io.sessions)
        out = f"{n} client{'' if n == 1 else 's'}  ·  {io.endpoint}  ·  {io.cost:.2f} ms"
        if io.order:
            out += f"  ·  {len(io.order)} lane{'' if len(io.order) == 1 else 's'} fed"
        return out + (f"  ·  {io.drops} not sent" if io.drops else "")

    def targets(self) -> list[tuple]:
        return [(self.io, "surface.wire.server", "Server")] if self.io is not None else []
