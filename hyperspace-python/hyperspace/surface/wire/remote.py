"""The panel's side of the wire: a `Surface` and a `ClientsDevice` that speak
``hyperspace.control/1`` to an engine in another process, for
`ui_client.PanelClient` in the panel's own process (`panelmain`).

    conn = Connection.connect(folder)              # hello in the ``panel`` role
    api, device = RemoteSurface(conn), RemoteDevice(conn)
    client = PanelClient(api, device)
    while drawing:
        api.tick()                                 # once a panel frame, before the panel draws
        panel.draw(dt, fps)

**Reads.** A `Surface` read the panel makes (`RemoteSurface.<name>`, each a
name the welcome lists, `server.READS`) is answered from a read-through
mirror: the first time a read (its name and arguments) is asked it waits for
its answer, a round trip; from then on it returns the last answer at once,
and every read asked in a panel frame is asked again together, in one
``read`` request, at the next `tick`. One request is in flight at a time: a
frame whose `tick` finds the last still unanswered sends none, and its reads
are asked with the next. So a panel frame costs at most about one round trip
in steady state, and a value is a frame or two old.

The engine answers a request's reads within its time (`server.READS_MS`),
the first always, and the rest it cannot reach ``busy``. So a refresh
names its reads by their turn, the one the engine reached longest ago
first: each request moves at least its first read to the back, and with
`n` reads asked each one is reached within `n` requests, whatever the others
cost. A read refused ``busy`` keeps its place and is asked again only while
the panel still asks it (within `LAPSE_FRAMES`). `ages` says how long each
read the panel asks now has gone without a fresh answer.

A read not asked for
`FORGET_FRAMES` frames is let go. One asked on a poll's cadence is answered
from the mirror and refreshed beside it, its answer as old as its last ask.
One not asked for both `LAPSE_FRAMES` frames and `LAPSE_S` (its page was
away) is read afresh when it is asked again: the frames keep a stalled loop
from lapsing every read at once, the seconds a poll from lapsing at all.
**Reading ahead.** A round trip costs a wait for the engine's frame, however
much it asks, so a read that must wait takes others with it in one request.
One param's `describe` or `values` takes its family (the ids that share its
first dotted word, as `ids` lists them): the descriptions and values of those
the mirror does not hold, the values in one read; and a lapsed read takes the other lapsed reads last asked
within `TOGETHER` frames of it (the rest of the page it was on). What was
read ahead and not asked for `LAPSE_FRAMES` frames is read afresh, whatever
the seconds. The engine reaches what its time allows and the next miss asks
for the rest.

What the panel keeps itself across frames
(a description, `describe`) is not asked again after its first answer, and
is let go when an event may have changed it
(`STALE`) or the panel's deck moved, so the next ask waits for a fresh one.
A ``values`` read naming an id the feed begins to watch is let go, so the
read the panel makes of it then, until the feed's first word, is of the
engine as it stands, not as it stood when the id was last watched.

A read the panel asks with `read_now` is asked at once whatever the mirror
holds, and its answer kept as the mirror's: a form asks so the values it
copies into fields the user edits, which a save may write back untouched.

A read that takes what it answers, or reads the disk for a dialog, is never
mirrored: `take_dropped` and `files` are asked at once (`AT_ONCE`), and
`take_copy`'s answer is handed out once, the next ask answered None until a
refresh brings another, a refresh's None never taking the place of an answer
not yet handed out (`ONCE`).

**GRAPH** (`graph`) reads `Surface.graph_json` and keeps the view in a
`graphmodel.Held`: the first read, and a read of other nodes opened, waits
for its answer; later frames return the view held, and the next `tick` asks
for what moved since (``since``, the shape and serial held), one such read
in flight at a time, the answer taken into the held view in place.

**The rest.** The events come over the engine's event feed (`events`), the
fast feed over the session's own topic (`take_feed`); `subscribe` asks at
once. A batch sent to the device (`RemoteDevice.send`) goes as a ``batch``
and its reply reaches its ``answer`` at a later `tick` (one not come within
`LOST_S` reaches it as a refusal ``timeout``); the window's keys go
as a ``keys`` message (`RemoteDevice.keys`), its refusal said at the next.
A texture is no read: the host hands the client a pictures seam
(`media.remote.Pictures`), whose asks for where a picture is published go
over the ``picture`` op (`share_picture`): the first ask of a picture waits
for its answer, later ones return the last answer and ask again beside it.
A picture whose answer is numbers (``hue``) is read as any read is.

**Losing the engine.** The engine sends every session a ``here`` each second
(`server.PROBE_S`); `Connection.lost` is true once nothing has come for
`LOST_S` (longer than a frame stalled by a load or a shader's build), the
socket refused a request, the engine's process has ended (looked at every
`ALIVE_S`), or the engine no longer knows the session (`Connection.ended`). An engine killed and started again serves from the same
endpoints, and ZeroMQ connects the old socket to the new engine by itself:
that engine answers each request ``no-client``, which is no sign of life from
the engine that held the session, so it ends the session instead. A request that waited in vain is answered
``timeout``, and a refresh unanswered for `ASK_S` is asked again. An unasked ``bye`` from the engine
sets `Connection.told_bye`. The host then makes a new connection (`panelmain`).
`Connection.connect` refuses at once, with no hello sent, while the discovery
file names a process that has ended, so a host looking for its engine never
waits out a hello no one will answer.

Imports `zmq`, `daemon.alive`, the package's `commands`, `clients`, `refusal` and the
server's JSON (`encode`, `decode`)."""

from __future__ import annotations

import json
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import Any

import zmq

from ...daemon import alive
from ...graphmodel import Held, View
from ..clients import PANEL, Client
from ..commands import PROTOCOL, Batch, Reply
from ..refusal import BUSY, NO_CLIENT, REFUSED, UNFIT, Refusal
from .server import DIR, DISCOVERY, EVENT_TOPIC, MAX_READS, OWNER, READ_BUSY, decode, encode

ASK_S = 5.0            # how long a request the panel waits on may take
LOST_S = 10.0          # nothing heard for this long (a ``here`` comes each second): the engine has gone
ALIVE_S = 0.5          # how often `Connection.lost` looks whether the engine's process still runs
EVENT_HWM = 10_000
QUIET_KEEP = 256       # the asks sent unanswered whose refusal is still listened for
LOG_MAX = 10_000       # events kept until the panel reads them
STOP_LOOK_S = 0.05     # how often a wait for an answer looks whether the panel is going
FORGET_FRAMES = 36_000 # a read not asked for this many panel frames (ten minutes) is let go
LAPSE_FRAMES = 30      # …and one not asked for this many is no longer refreshed, and
LAPSE_S = 2.0          # …after this long too, is read afresh; longer than any page's poll
TOGETHER = 90          # lapsed reads last asked this near were on one page: longer than a poll
_clock = time.monotonic                 # when a read was last asked (`LAPSE_S`)
# the events after which a description the panel keeps may be out of date
STALE = ("graph", "params", "patch", "gap")
KEPT_BY_CLIENT = ("describe",)    # reads the panel keeps itself across frames
# the reads asked beside a read asked for the first time, in the same request,
# since the panel asks them next: a param's description is followed by its values
BESIDE: dict[str, str] = {"describe": "values"}
FAMILY = ("describe", "values")   # reads of one param that take its family with them
AT_ONCE = ("take_dropped", "files")   # reads that take what they answer, or read the disk for a
                                      # dialog: asked at once, never kept
ONCE: dict[str, Any] = {"take_copy": None}   # reads whose answer is handed out once, then this
NUMBERS = ("hue",)               # picture kinds whose answer is numbers, read over the wire
TIMEOUT = "timeout"
ENDED_WORDS = "the engine that served here (pid {pid}) has ended"
TIMEOUT_WORDS = "the engine did not answer {op} in time"
NO_READ = "{name!r} is no read this engine answers over the wire"


def _decoders() -> dict[str, Callable[[Any], Any]]:
    """Each answer type the panel reads back from its ``to_json``, by name."""
    out: dict[str, Callable[[Any], Any]] = {
        "Refusal": Refusal.from_json, "Reply": Reply.from_json, "Batch": Batch.from_json}
    view = getattr(View, "from_json", None)
    if callable(view):
        out["View"] = view
    return out


def answer_of(doc: Any) -> Any:
    """One read's answer (`server.Server._one_read`'s form) as the panel reads it."""
    if not isinstance(doc, dict):
        return Refusal(REFUSED, "the engine's answer did not read")
    if "r" in doc:
        r = doc["r"]
        return Refusal.from_json(r) if isinstance(r, dict) else Refusal(REFUSED, str(r))
    t = doc.get("t")
    if t is None:
        return doc.get("v")
    fn = _decoders().get(t)
    if fn is None:
        return Refusal(REFUSED, f"this panel cannot read a {t} the engine sent")
    return fn(doc.get("v"))


def provisional(answer: Any) -> Any:
    """A description's last answer, each param in it marked ``provisional``."""
    if not isinstance(answer, dict):
        return answer
    return {k: {**v, "provisional": True} if isinstance(v, dict) else v for k, v in answer.items()}


def found(folder: str | Path | None = None) -> dict[str, Any]:
    """The engine's endpoints and the token a panel says hello with: the
    owner's (`owner.json`), which admits the ``panel`` role, when this user
    may read it, else `control.json`'s, which admits it only when the
    control entry lists ``panel``. Raises FileNotFoundError when no engine
    serves from `folder`."""
    base = Path(folder if folder is not None else DIR).expanduser()
    doc = json.loads((base / DISCOVERY).read_text())
    try:
        owner = json.loads((base / OWNER).read_text())
    except (OSError, ValueError):
        owner = None
    if isinstance(owner, dict) and owner.get("pid") == doc.get("pid") and owner.get("token"):
        doc = {**doc, "token": owner["token"]}
    return doc


def _no_session(got: dict[str, Any]) -> bool:
    """`got` is the server refusing a request because its connection holds no
    session (`server.HELLO_FIRST`), not a refusal of what was asked."""
    r = got.get("refusal")
    return got.get("op") == "refusal" and isinstance(r, dict) and r.get("code") == NO_CLIENT


class EngineGone(RuntimeError):
    """The engine refused the hello or did not answer it: `code` and `words`."""

    def __init__(self, code: str, words: str):
        super().__init__(f"{code}: {words}")
        self.code, self.words = code, words


class Connection:
    """One panel session with the engine over ZeroMQ: a DEALER for the
    requests (several may be in flight, each answer handed to its own
    callback), a SUB on the events and a conflating SUB on the session's
    feed topic. `pump` reads what has arrived; nothing here starts a thread."""

    answering = 0           # replies being handed to their callbacks now (a pump inside one counts)
    stopping = False        # the panel is going: a wait gives up at once and no bye is asked

    def __init__(self, doc: dict[str, Any], *, name: str = "panel", timeout: float = ASK_S,
                 build: str | None = None):
        self.doc, self.timeout = doc, timeout
        self.ctx = zmq.Context()
        self.events_sock = self.feed_sock = None
        self.asked = 0
        self.waiting: dict[int, Callable[[dict[str, Any]], None]] = {}
        self.got: dict[int, dict[str, Any]] = {}       # answers to asks waited on now
        self.log: deque[dict[str, Any]] = deque(maxlen=LOG_MAX)
        self.feed: dict[str, Any] = {}                 # what the feed said since the last take
        self.heard = time.monotonic()
        self.failed = False                            # the socket refused a request
        self.unanswered: deque[int] = deque(maxlen=QUIET_KEEP)   # asks sent answered only if refused
        self.due: dict[int, float] = {}                # an ask waited on by a callback → when it times out
        self.refused: Refusal | None = None            # …the last such refusal, until taken
        self.told_bye = False
        self.ended = False                             # the engine answered that it knows no such session
        self.pid = doc.get("pid")                      # the engine's process, as its discovery file says
        self._looked = time.monotonic()                # when `pid` was last looked at
        self.requests = 0                              # requests sent, each a round trip
        try:
            self.dealer = self._socket(zmq.DEALER)
            self.dealer.connect(doc["cmd"])
            w = self.ask({"op": "hello", "proto": PROTOCOL, "name": name, "role": PANEL,
                          "token": doc.get("token", ""), **({"build": build} if build else {})})
            if w.get("op") == "refusal":
                r = w.get("refusal", {})
                raise EngineGone(r.get("code", ""), r.get("words", ""))
            if w.get("op") != "welcome":
                raise EngineGone(REFUSED, f"the engine answered the hello with {w.get('op')!r}")
            self.welcome = w
            self.id, self.role = w["client"], w["role"]
            self.reads = frozenset(w.get("reads", ()))
            self.events_sock = self._socket(zmq.SUB, RCVHWM=EVENT_HWM)
            self.events_sock.connect(w["events"])
            self.events_sock.setsockopt(zmq.SUBSCRIBE, EVENT_TOPIC)
            self.topic = w["topic"].encode()
            self.feed_sock = self._socket(zmq.SUB, CONFLATE=1)
            self.feed_sock.connect(w["feed"])
            self.feed_sock.setsockopt(zmq.SUBSCRIBE, self.topic)
        except BaseException:
            self.ctx.destroy(linger=0)
            raise

    @classmethod
    def connect(cls, folder: str | Path | None = None, **kw: Any) -> Connection:
        """A panel session with the engine serving from `folder` (`found`)."""
        try:
            doc = found(folder)
        except (OSError, ValueError) as e:
            raise EngineGone("no-engine", f"no engine serves control from {folder or DIR}: {e}") from None
        if not isinstance(doc, dict) or not isinstance(doc.get("cmd"), str):
            raise EngineGone("no-engine", f"{Path(folder or DIR).expanduser() / DISCOVERY} names no endpoint")
        pid = doc.get("pid")
        if pid is not None and not alive(pid):
            raise EngineGone("no-engine", ENDED_WORDS.format(pid=pid))
        try:
            return cls(doc, **kw)
        except zmq.ZMQError as e:
            raise EngineGone("no-engine", f"the engine's endpoint would not open: {e}") from None

    def _socket(self, kind: int, **opts: int) -> Any:
        s = self.ctx.socket(kind)
        s.setsockopt(zmq.LINGER, 0)
        for k, v in opts.items():
            s.setsockopt(getattr(zmq, k), v)
        return s

    @property
    def lost(self) -> bool:
        """Nothing heard from the engine for `LOST_S`, the socket refused a
        request, the engine's process has ended, or the engine said it knows
        no such session (`ended`)."""
        return self._gone() or time.monotonic() - self.heard > LOST_S

    def _gone(self) -> bool:
        """The socket refused a request, the engine's process has ended
        (looked at every `ALIVE_S`), or the engine knows no such session."""
        if self.failed or self.ended:
            return True
        now = time.monotonic()
        if self.pid is not None and now - self._looked >= ALIVE_S:
            self._looked = now
            if not alive(self.pid):
                self.ended = True
        return self.ended

    # ---- requests ----

    def send(self, msg: dict[str, Any], then: Callable[[dict[str, Any]], None] | None = None,
             within: float | None = None) -> int:
        """`msg` sent, its answer handed to `then` when a `pump` reads it; its
        ask. With `within`, an answer not come in that many seconds is handed
        to `then` as a refusal ``timeout`` at the next `expire`."""
        self.asked += 1
        ask = self.asked
        if then is not None:
            self.waiting[ask] = then
            if within is not None:
                self.due[ask] = time.monotonic() + within
        self.requests += 1
        try:
            self.dealer.send(encode({**msg, "ask": ask}), zmq.NOBLOCK)
        except zmq.ZMQError:
            self.waiting.pop(ask, None)
            self.due.pop(ask, None)
            self.failed = True
        return ask

    def expire(self) -> None:
        """Every answer waited on past its time (`send`'s `within`) handed
        to its callback as a refusal ``timeout``."""
        now = time.monotonic()
        for ask in [a for a, at in self.due.items() if at <= now]:
            del self.due[ask]
            then = self.waiting.pop(ask, None)
            if then is not None:
                then({"op": "refusal", "ask": ask, "refusal": Refusal(TIMEOUT, TIMEOUT_WORDS.format(
                    op="a request")).to_json()})

    def tell(self, msg: dict[str, Any]) -> None:
        """`msg` sent with no answer awaited: the engine answers it only to
        refuse it, which is kept as `refused` until taken."""
        self.unanswered.append(self.send(msg))

    def ask(self, msg: dict[str, Any], timeout: float | None = None) -> dict[str, Any]:
        """`msg` sent and its answer returned, reading whatever else arrives
        meanwhile; on no answer in time, or once the socket refused it, the
        engine's process ended or the engine said it knows no such session
        (looked at every `ALIVE_S` of the wait), a refusal ``timeout``."""
        box: list[dict[str, Any]] = []
        self.send(msg, box.append)
        end = time.monotonic() + (self.timeout if timeout is None else timeout)
        ask = self.asked
        while not box:
            left = end - time.monotonic()
            if left <= 0 or self._gone() or self.stopping:
                self.waiting.pop(ask, None)
                return {"op": "refusal", "refusal": Refusal(TIMEOUT, TIMEOUT_WORDS.format(
                    op=msg.get("op"))).to_json()}
            self.pump(min(left, STOP_LOOK_S))
        return box[0]

    def pump(self, wait: float = 0.0) -> None:
        """What has arrived on the three sockets, waiting up to `wait` s for any."""
        poller = zmq.Poller()
        for s in (self.dealer, self.events_sock, self.feed_sock):
            if s is not None:
                poller.register(s, zmq.POLLIN)
        ready = dict(poller.poll(max(0, int(wait * 1000))))
        if self.dealer in ready:
            while True:
                try:
                    got = decode(self.dealer.recv(zmq.NOBLOCK))
                except zmq.Again:
                    break
                except ValueError:
                    continue
                if not isinstance(got, dict):
                    continue
                if _no_session(got):
                    self.ended = True
                else:
                    self.heard = time.monotonic()
                ask = got.get("ask")
                then = None
                if isinstance(ask, int):
                    then = self.waiting.pop(ask, None)
                    self.due.pop(ask, None)
                if then is not None and got.get("op") == "reply":
                    self.answering += 1         # a read the reply's follow-up makes is read now
                    try:
                        then(got)
                    finally:
                        self.answering -= 1
                elif then is not None:
                    then(got)
                elif got.get("op") == "refusal" and ask in self.unanswered:
                    r = got.get("refusal")
                    self.refused = Refusal.from_json(r) if isinstance(r, dict) else Refusal(REFUSED, str(r))
                elif got.get("op") == "bye":
                    self.told_bye = True
        if self.events_sock is not None and self.events_sock in ready:
            while True:
                try:
                    data = self.events_sock.recv(zmq.NOBLOCK)
                except zmq.Again:
                    break
                self.log.append(decode(data[len(EVENT_TOPIC):]))
        if self.feed_sock is not None and self.feed_sock in ready:
            while True:
                try:
                    data = self.feed_sock.recv(zmq.NOBLOCK)
                except zmq.Again:
                    break
                said = decode(data[len(self.topic):]).get("ids", {})
                if isinstance(said, dict):
                    self.feed.update(said)

    def close(self) -> None:
        """Say bye and close the sockets; no bye when the panel is going
        (`stopping`), since an engine that is quitting answers none."""
        try:
            if not self.failed and not self.stopping and not self.dealer.closed:
                self.ask({"op": "bye"}, timeout=0.5)
        finally:
            self.ctx.destroy(linger=0)


class NoPictures:
    """No pictures: what a panel host with no way to read the engine's GPU hands
    `RemoteSurface`. A provider answers `picture` and `ask_pictures` as
    `Surface` does (`ui_client.PanelClient.picture`)."""

    def picture(self, kind: str, pid: str, at: float | None = None) -> dict[str, Any] | None:
        return None

    def ask_pictures(self, kind: str, ids: Any, play: str | None = None) -> None:
        return None


def _holds(answer: Any, args: list[Any]) -> bool:
    """Does a description's `answer` hold every id its read asked (its first argument)?"""
    ids = args[0] if args and isinstance(args[0], list) else []
    return isinstance(answer, dict) and all(i in answer for i in ids)


def _unreached(answer: Any) -> bool:  # DEBT: wire-unreached-by-words
    """Is `answer` the server saying its request's time ran out before this read?"""
    return isinstance(answer, Refusal) and answer.code == BUSY and answer.words == READ_BUSY


def _unfit(answer: Any) -> bool:
    """Is `answer` the engine saying the read cannot cross the wire? Never asked again."""
    return isinstance(answer, Refusal) and answer.code == UNFIT


class _Read:
    """A read as the panel last asked it: its request and its answer, the
    panel frame and time it was last asked (`frame`, `at`), when the engine last reached
    it (`turn`) and last answered it afresh (`fresh`), `time.monotonic`."""

    __slots__ = ("ahead", "answer", "asked", "at", "frame", "fresh", "name", "pending", "spec", "turn")

    def __init__(self, name: str, spec: list[Any], answer: Any, frame: int):
        self.name, self.spec, self.answer, self.frame = name, spec, answer, frame
        self.asked = True
        self.at = _clock()
        self.ahead = False              # read before the panel asked for it
        self.pending = False            # its answer is a stand-in until the refresh brings it
        self.fresh = self.turn = time.monotonic()


class RemoteSurface:
    """A `Surface` reached over `conn` (see the module). The panel's session
    is the connection's: `hello` hands back `me`, and a `Client` among a
    read's arguments is not sent."""

    remote = True                 # a panel in its own process: no device object, no texture of the engine's

    def __init__(self, conn: Connection, pictures: Any = None):
        self.conn = conn
        self.pictures = pictures if pictures is not None else NoPictures()
        self.me = Client(conn.id, conn.role)
        self.kept: dict[str, _Read] = {}
        self.frames = 0
        self.inflight: int | None = None             # the ask of the refresh not yet answered
        self.inflight_reads: list[_Read] = []         # …the reads it asks
        self.sent_at = 0.0                            # …and when it went
        self.misses = 0                               # reads asked for the first time, each a wait
        self.refreshes = 0                            # refresh requests sent
        self._deck: Any = None                        # the deck id the last refresh read
        self.stale_frame = -1                         # the frame what the panel keeps last went stale
        self.held = Held()                            # GRAPH's view as the engine last said it
        self.graph_opened: list[str] | None = None    # …for these nodes opened
        self.graph_said: Refusal | None = None        # …or why the engine would not
        self.param_ids: list[str] | None = None       # the deck's param ids, for reading ahead
        self.graph_want: list[str] | None = None      # the nodes opened a frame read the graph for
        self.graph_inflight = False                   # a graph read on its way
        self.graph_frame = -1                         # the panel frame GRAPH's view was last asked in
        self.graph_fresh = time.monotonic()           # …and when the engine last answered it
        self.shared: dict[str, Any] = {}              # a picture's ask → the engine's last answer
        self.watched: frozenset[str] = frozenset()    # the ids the fast feed watches

    # ---- the frame ----

    def tick(self) -> None:
        """Once a panel frame, before the panel draws: what has arrived read,
        and every read asked since the last refresh sent was answered asked
        again, in one request, unless the last is still on its way."""
        self.conn.pump(0.0)
        self.conn.expire()
        self.frames += 1
        if self.inflight is not None and time.monotonic() - self.sent_at > ASK_S:
            self.conn.waiting.pop(self.inflight, None)       # its answer lost: asked again
            for r in self.inflight_reads:
                r.asked = r.asked or self._in_use(r)
            self.inflight = None
        if self.inflight is None:
            most = int(self.conn.welcome.get("max_reads", MAX_READS))
            asked = sorted((r for r in self.kept.values() if r.asked and not _unfit(r.answer)),
                           key=lambda r: r.turn)[:most]
            if asked:
                for r in asked:
                    r.asked = False
                specs = [r.spec for r in asked]
                self.inflight = self.conn.send(
                    {"op": "read", "reads": specs},
                    lambda got, rs=asked, at=self.frames: self._refreshed(rs, got, at))
                self.sent_at, self.inflight_reads = time.monotonic(), asked
                self.refreshes += 1
        if self.graph_want is not None and not self.graph_inflight:
            self.graph_inflight = True
            want, self.graph_want = self.graph_want, None
            self.conn.send({"op": "read", "reads": [["graph_json", [want], {"since": self.held.since()}]]},
                           lambda got, w=want: self._graph_heard(w, got), within=ASK_S)
        if self.frames % 60 == 0:
            old = self.frames - FORGET_FRAMES
            for key in [k for k, r in self.kept.items() if r.frame < old and not r.asked]:
                del self.kept[key]

    def _in_use(self, r: _Read) -> bool:
        """Has the panel asked `r` within `LAPSE_FRAMES`? Past that, its next
        ask reads it afresh, so it is no longer refreshed."""
        return r.frame >= self.frames - LAPSE_FRAMES

    def _refreshed(self, reads: list[_Read], got: dict[str, Any], sent: int) -> None:
        self.inflight, self.inflight_reads = None, []
        answers = got.get("read")
        if not isinstance(answers, list) or len(answers) != len(reads):
            for r in reads:
                r.asked = r.asked or self._in_use(r)
            return
        now = time.monotonic()
        for r, doc in zip(reads, answers, strict=True):
            a = answer_of(doc)
            if _unreached(a):
                r.asked = r.asked or self._in_use(r)    # asked again with the next, its turn kept
                continue
            r.turn = now
            if isinstance(a, Refusal) and a.code == BUSY:
                r.asked = r.asked or self._in_use(r)    # the engine's own "not now"
                continue
            if r.pending and r.name in KEPT_BY_CLIENT and sent <= self.stale_frame:
                r.asked = r.asked or self._in_use(r)    # read before what made it stale was heard
                continue
            r.fresh = now
            if r.name in ONCE and a == ONCE[r.name] and r.answer != ONCE[r.name]:
                continue                            # an answer not yet handed out stays
            r.answer, r.pending = a, False
            if r.name == "deck_id" and a != self._deck:
                if self._deck is not None:
                    self._forget_kept()
                self._deck = a

    def _forget_kept(self) -> None:
        """What the panel keeps itself may have changed: until a fresh answer
        comes, a read of it is answered with the last, marked provisional
        (`provisional`), which the panel uses and does not keep."""
        self.stale_frame = self.frames
        self.param_ids = None
        for r in self.kept.values():
            if r.name in KEPT_BY_CLIENT:
                r.pending = True

    # ---- reads ----

    def _now(self, specs: list[list[Any]]) -> list[Any] | Refusal:
        """`specs` read at once, waiting for the answers."""
        got = self.conn.ask({"op": "read", "reads": specs})
        answers = got.get("read") if got.get("op") == "read" else None
        if not isinstance(answers, list) or len(answers) != len(specs):
            r = got.get("refusal")
            return Refusal.from_json(r) if isinstance(r, dict) else Refusal(REFUSED, "no answer")
        return [answer_of(a) for a in answers]

    def read_now(self, name: str, *args: Any, **kwargs: Any) -> Any:
        """Read `name` (`Surface.<name>`) at once, waiting for the engine's
        answer, whatever the mirror holds of it, and keep that answer as the
        mirror's: what a form copies into the fields it lets the user edit is
        read so as it opens, as a read in a batch reply's follow-up is."""
        if name.startswith("_") or name not in self.conn.reads:
            raise AttributeError(NO_READ.format(name=name))
        return self._read(name, args, kwargs, now=True)

    def _read(self, name: str, args: tuple, kwargs: dict[str, Any], now: bool = False) -> Any:
        sent = [a for a in args if not isinstance(a, Client)]
        named = {k: v for k, v in kwargs.items() if not isinstance(v, Client)}
        spec = [name, sent, named]
        if name in AT_ONCE:
            got = self._now([spec])
            return got if isinstance(got, Refusal) else got[0]
        key = encode(spec).decode()
        # asked now, or after a landing, when the mirror's answer is from before it
        if (now or self.conn.answering) and name not in ONCE:
            got = self._now([spec])
            if isinstance(got, Refusal):
                return got
            if not (isinstance(got[0], Refusal) and got[0].code in (BUSY, TIMEOUT)):
                self.kept[key] = _Read(name, spec, got[0], self.frames)
            return got[0]
        r = self.kept.get(key)
        if r is not None and r.pending and r.name in KEPT_BY_CLIENT and not _holds(r.answer, sent):
            del self.kept[key]               # what it lacked may be there now: asked afresh
            r = None
        page: list[list[Any]] = []
        if r is not None and self._lapsed(r):
            page = [x.spec for x in self.kept.values()
                    if x is not r and abs(x.frame - r.frame) <= TOGETHER and self._lapsed(x)]
            del self.kept[key]               # its answer is as old as its last ask: asked afresh
            r = None
        if r is not None:
            r.asked, r.frame, r.at, r.ahead = True, self.frames, _clock(), False
            if name in ONCE:
                out, r.answer = r.answer, ONCE[name]
                return out
            return provisional(r.answer) if r.pending and r.name in KEPT_BY_CLIENT else r.answer
        self.misses += 1
        specs = [spec]
        beside = BESIDE.get(name)
        if beside is not None and beside in self.conn.reads:
            also = [beside, sent, named]
            if encode(also).decode() not in self.kept:
                specs.append(also)
        mine = len(specs)                   # what the panel asks; the rest is read ahead
        have = {encode(one).decode() for one in specs}
        describes, many = self._family(name, sent, named)
        bulk = ["values", [many], {}] if many else None      # one read for all of their values
        for one in [*([bulk] if bulk else []), *page, *describes]:
            k = encode(one).decode()
            if k not in have:
                have.add(k)
                specs.append(one)
        specs = specs[:int(self.conn.welcome.get("max_reads", MAX_READS))]
        answers = self._now(specs)
        if isinstance(answers, Refusal):
            return answers
        out = answers[0]
        for i, (one, a) in enumerate(zip(specs, answers, strict=True)):
            if one is bulk:
                if isinstance(a, dict):
                    self._keep_each(many, a)
                continue
            if not (isinstance(a, Refusal) and a.code in (BUSY, TIMEOUT)):
                r = self.kept[encode(one).decode()] = _Read(one[0], one, a, self.frames)
                # refreshed at the next tick, before the next draw; but what the
                # panel keeps itself, or is handed out once, has just been answered
                r.asked = i < mine and (one is not spec or (name not in ONCE and name not in KEPT_BY_CLIENT))
                r.ahead = i >= mine
                if one is spec and name in ONCE:
                    r.answer = ONCE[name]          # handed out now
        return out

    def _lapsed(self, r: _Read) -> bool:
        """Is `r`'s answer too old to hand out: not asked, nor refreshed, since
        its page was away (read ahead: since it was read)?"""
        return (not r.asked and r.frame < self.frames - LAPSE_FRAMES
                and (r.ahead or _clock() - r.at > LAPSE_S)
                and r.name not in KEPT_BY_CLIENT and r.name not in ONCE)

    def _family(self, name: str, sent: list[Any], named: dict[str, Any]) -> tuple[list[list[Any]], list[str]]:
        """What to take along with read `name` of one param, of the other ids
        of its family: the descriptions the mirror lacks (for a `describe`),
        and the ids whose values it does not hold, or holds lapsed."""
        ids = sent[0] if len(sent) == 1 and not named else None
        if name not in FAMILY or not isinstance(ids, list) or len(ids) != 1 or "ids" not in self.conn.reads:
            return [], []
        first, dot, _ = str(ids[0]).partition(".")
        if not dot:
            return [], []
        if self.param_ids is None:
            got = self._now([["ids", [], {}]])
            if isinstance(got, Refusal) or not isinstance(got[0], list):
                return [], []
            self.param_ids = got[0]
        describes: list[list[Any]] = []
        values: list[str] = []
        for pid in self.param_ids:
            if pid == ids[0] or not pid.startswith(first + dot):
                continue
            if name == "describe" and self._lacks(["describe", [[pid]], {}]):
                describes.append(["describe", [[pid]], {}])
            if "values" in self.conn.reads and self._lacks(["values", [[pid]], {}]):
                values.append(pid)
        return describes, values

    def _lacks(self, spec: list[Any]) -> bool:
        r = self.kept.get(encode(spec).decode())
        return r is None or self._lapsed(r)

    def _keep_each(self, ids: list[str], values: dict[str, Any]) -> None:
        """One read of many ids' values, read ahead, kept as the read of each."""
        for pid in ids:
            spec = ["values", [[pid]], {}]
            r = self.kept[encode(spec).decode()] = _Read("values", spec, {pid: values[pid]} if pid in values else {},
                                                         self.frames)
            r.asked, r.ahead = False, True

    def graph(self, by: Any = None, opened: Any = ()) -> Any:
        """GRAPH's view of the deck, `opened` nodes expanded (`Surface.graph`'s
        answer), from the view held here (see the module); a refusal in the
        engine's words."""
        want = sorted(str(i) for i in opened)
        self.graph_frame = self.frames
        if "graph_json" not in self.conn.reads:
            return Refusal(UNFIT, NO_READ.format(name="graph_json"))
        if self.held.view is None or want != self.graph_opened:
            got = self._now([["graph_json", [want], {"since": self.held.since()}]])
            self._graph_took(want, got if isinstance(got, Refusal) else got[0])
            return self.graph_said if self.graph_said is not None else self.held.view
        self.graph_want = want
        return self.graph_said if self.graph_said is not None else self.held.view

    def _graph_heard(self, want: list[str], got: dict[str, Any]) -> None:
        self.graph_inflight = False
        answers = got.get("read")
        if isinstance(answers, list) and len(answers) == 1:
            a = answer_of(answers[0])
            if not (isinstance(a, Refusal) and a.code in (BUSY, TIMEOUT)):
                self._graph_took(want, a)

    def _graph_took(self, want: list[str], answer: Any) -> None:
        if isinstance(answer, Refusal):
            if answer.code not in (BUSY, TIMEOUT):
                self.graph_said, self.graph_opened = answer, want
                self.graph_fresh = time.monotonic()
            return
        self.graph_fresh = time.monotonic()
        self.graph_said = None
        if answer is None:                     # no router: no view
            self.held = Held()
            self.graph_opened = want
            return
        self.graph_opened = want if self.held.take(answer) is not None else None

    def ages(self) -> dict[str, float]:
        """Seconds since each read the panel asks now (in this frame or the
        last) last had a fresh answer from the engine, by read name, the
        oldest where a name is asked with several arguments; GRAPH's view
        under ``graph``. Not listed: a read asked at once (`AT_ONCE`), which
        is never kept; one the panel keeps itself (`KEPT_BY_CLIENT`), which is
        not refreshed; one refused `unfit`, never asked again."""
        now, since = time.monotonic(), self.frames - 1
        out: dict[str, float] = {}
        for r in self.kept.values():
            if r.frame >= since and r.name not in KEPT_BY_CLIENT and not _unfit(r.answer):
                out[r.name] = max(out.get(r.name, 0.0), now - r.fresh)
        if self.graph_frame >= since:
            out["graph"] = now - self.graph_fresh
        return out

    def __getattr__(self, name: str) -> Any:
        conn = self.__dict__.get("conn")
        if name.startswith("_") or conn is None or name not in conn.reads:
            raise AttributeError(NO_READ.format(name=name))
        return lambda *args, **kwargs: self._read(name, args, kwargs)

    def say_frames(self, frames: dict[str, Any]) -> None:
        """This panel's report of its own loop, sent to an engine that keeps
        one (the ``panel_frames`` op) and not waited for."""
        if "panel_frames" in self.conn.welcome.get("ops", ()):
            self.conn.tell({"op": "panel_frames", "frames": frames})

    # ---- the session, the events and the feed ----

    def hello(self, name: str, role: str = PANEL, **said: Any) -> Client | Refusal:
        """The connection's session: it said hello when it connected."""
        if role != PANEL:
            return Refusal(REFUSED, f"this connection is a panel's, not a {role}'s")
        return self.me

    def events(self, since: int, run: str | None = None) -> dict[str, Any]:
        """The events after `since` in the log named `run`, as the event feed
        brought them; a lone ``gap`` when it lost some or the log is another
        (`Surface.events`). With no place yet (`since` below 0), the engine's
        own answer, asked now."""
        if since < 0 or run is None:
            got = self.conn.ask({"op": "read", "reads": [["events", [since], {}]]})
            answers = got.get("read")
            a = answer_of(answers[0]) if isinstance(answers, list) and answers else None
            if isinstance(a, dict):
                return a
            return {"seq": since, "run": run, "events": [{"seq": since, "kind": "gap"}]}
        self.conn.pump(0.0)
        log, seq, out, gap = self.conn.log, since, [], False
        while log:
            e = log.popleft()
            s = e.get("seq")
            if not isinstance(s, int):
                continue
            if e.get("run") != run:
                gap, run, seq = True, e.get("run"), s
                continue
            if s <= seq:
                continue                      # read before
            if s != seq + 1:
                gap = True
            seq = s
            out.append({k: v for k, v in e.items() if k != "run"})
        if gap or any(e.get("kind") in STALE for e in out):
            self._forget_kept()
        if gap:
            return {"seq": seq, "run": run, "events": [{"seq": seq, "kind": "gap"}]}
        return {"seq": seq, "run": run, "events": out}

    def take_feed(self, by: Any = None) -> dict[str, dict[str, Any]]:
        """What the session's fast feed said since the last take."""
        self.conn.pump(0.0)
        got, self.conn.feed = self.conn.feed, {}
        return got

    def subscribe(self, by: Any, ids: Any) -> dict[str, Any] | Refusal:
        """The session's fast feed watches `ids`, asked now."""
        got = self.conn.ask({"op": "subscribe", "ids": list(ids)})
        if got.get("op") == "refusal":
            return Refusal.from_json(got.get("refusal", {}))
        sub = got.get("subscribed", {})
        watching = frozenset(sub.get("ids", ())) if isinstance(sub, dict) else frozenset()
        self.conn.feed = {k: v for k, v in self.conn.feed.items() if k in watching}
        fresh, self.watched = watching - self.watched, watching
        self._let_values_go(fresh)
        return sub

    def _let_values_go(self, ids: frozenset[str]) -> None:
        """Forget every kept ``values`` read that names one of `ids`, the ids
        the feed has just begun to watch. The panel reads them at once
        (`ui_client.PanelClient.frame`) to stand in until the feed's first
        word: answered from the mirror, an id watched again would read as it
        stood when it was last let go, however long ago that was."""
        if not ids:
            return
        for key in [k for k, r in self.kept.items() if r.name == "values" and r.spec[1]
                    and isinstance(r.spec[1][0], list) and ids.intersection(r.spec[1][0])]:
            del self.kept[key]

    # ---- pictures: the host's provider ----

    def share_picture(self, by: Any, kind: Any, pid: Any = "", ids: Any = None,
                      page: Any = 0) -> dict[str, Any] | Refusal:
        """Where picture `pid` of `kind` (an atlas's page `page`) is published
        for another process (`Surface.share_picture`, the ``picture`` op):
        the first ask of it waits for the answer; later ones return the last
        answer and ask again, its answer kept for the next."""
        msg: dict[str, Any] = {"op": "picture", "kind": kind, "id": pid}
        if ids is not None:
            msg["ids"] = dict(ids) if isinstance(ids, dict) else list(ids)
        if page:
            msg["page"] = page
        key = encode(msg).decode()
        last = self.shared.get(key)
        if last is not None:
            self.conn.send(msg, lambda got, k=key: self._keep(k, got))
            return last
        return self._shared(key, self.conn.ask(msg))

    def _keep(self, key: str, got: dict[str, Any]) -> None:
        self._shared(key, got)

    def _shared(self, key: str, got: dict[str, Any]) -> dict[str, Any] | Refusal:
        if got.get("op") == "picture":
            out = got.get("picture", {})
            self.shared[key] = out
            return out
        self.shared.pop(key, None)
        r = got.get("refusal")
        return Refusal.from_json(r) if isinstance(r, dict) else Refusal(REFUSED, "no answer")

    def picture(self, by: Any, kind: str, pid: str, at: float | None = None) -> Any:
        if kind in NUMBERS and "picture" in self.conn.reads:
            return self._read("picture", (kind, pid), {})
        return self.pictures.picture(kind, pid, at)

    def ask_pictures(self, by: Any, kind: str, ids: Any, play: str | None = None) -> None:
        if kind in NUMBERS and "ask_pictures" in self.conn.reads:
            self._read("ask_pictures", (kind, list(ids)), {})
            return
        self.pictures.ask_pictures(kind, ids, play)


class RemoteDevice:
    """A `ClientsDevice` reached over `conn`: a batch sent as a ``batch``,
    its reply handed to its ``answer`` when it arrives. The engine's own
    frame lands it; `poll` does nothing."""

    def __init__(self, conn: Connection):
        self.conn = conn

    def send(self, by: Any, batch: Batch, answer: Callable[[Reply], object] | None = None) -> Refusal | None:
        def heard(got: dict[str, Any]) -> None:
            if answer is None:
                return
            if got.get("op") == "reply":
                answer(Reply.from_json(got.get("reply", {})))
            else:
                r = got.get("refusal")
                answer(Reply(False, Refusal.from_json(r) if isinstance(r, dict)
                             else Refusal(REFUSED, "no reply")))
        self.conn.send({"op": "batch", "batch": batch.to_json()}, heard, within=LOST_S)
        return None

    def keys(self, by: Any, doc: Any) -> Refusal | None:
        """The panel window's keys (`ClientsDevice.keys`), sent as a ``keys``
        message and not waited for; the refusal of an earlier one, if the
        engine refused one since the last call."""
        said, self.conn.refused = self.conn.refused, None
        self.conn.tell({"op": "keys", "keys": doc})
        return said

    def poll(self, dt: float, now: float) -> None:
        return None

