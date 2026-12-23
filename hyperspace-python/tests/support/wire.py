"""A headless engine serving the control API over ZeroMQ, its frames on a
thread of their own, for the tests and tools that drive it through a client
over the real socket; and the panel's client with every call put through the
wire's JSON (`Encoded`), the mode the panel suite runs in on CI."""

from __future__ import annotations

import contextlib
import shutil
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from hyperspace import devices, graphmodel, lfo, library, surface, ui_client, undo
from hyperspace.deck import Deck, MetaController
from hyperspace.media import remote as media_remote
from hyperspace.media import shared as media_shared
from hyperspace.surface import Batch, Client, Refusal, Reply, patchpics
from hyperspace.surface.wire import remote
from hyperspace.surface.wire import server as wire_server
from support.undo import DT, boot

ROOT = Path(__file__).resolve().parents[2]
KINETIC_TUNNEL = ROOT / "loadable" / "kinetic" / "kinetic-tunnel.json"


class Engine:
    """`boot`'s deck with `patch` loaded, a `surface.Surface` on it, and a
    device registry whose first entry is the control server (`entry` merged
    over the defaults), then `more`, with the `ClientsDevice` last; `quit` is
    the host's door out an owner's ``quit`` asks; `meta`: the surface over a
    meta controller of the deck and a second (`MetaController`), whose panel
    pointer a panel's session lands through. `start` runs frames on
    a thread at about `hz` (frame time advances `DT` a frame whatever the
    wall clock does); `held` stops them while a test reads the engine.
    `panels`, a `panelwatch.Watch` a test hands over, is ticked each frame,
    as the app's loop ticks it; `stamps` is each frame's wall clock."""

    def __init__(self, home: Path, *, patch: Path | None = KINETIC_TUNNEL, entry: dict | None = None,
                 more: list[dict] | None = None, quit: Callable[[], None] | None = None,
                 meta: bool = False):
        self.r = r = boot(home)
        if patch is not None:
            folder = Path(home) / library.LOADABLE / patch.parent.name
            folder.mkdir(parents=True, exist_ok=True)
            shutil.copy(patch, folder / patch.name)
            assert r.loaded_patch.load(f"{patch.parent.name}/{patch.stem}") == []
        r.undo.clear()
        # ipc paths are short: a folder of mode 0700 straight under the temp dir
        self.dir = Path(tempfile.mkdtemp(prefix="hs-"))
        self.meta = None
        if meta:            # a meta controller over the deck and a second, as `app.main` makes it
            self.meta = MetaController(r.deck, Deck.beside(r.deck, lfos=lfo.LFOs(seed=1)))
        self.api = surface.Surface(deck=r.deck) if self.meta is None else surface.Surface(meta=self.meta)
        self.clients = surface.ClientsDevice(self.api)
        e = {"role": "control", "kind": "control", "enabled": True, "dir": str(self.dir), **(entry or {})}
        self.devices = devices.DeviceRegistry([e, *(more or [])], devices.Context(reg=r.reg, table=r.table, quit=quit))
        self.devices.clients = self.clients
        self.devices.open_all()
        self.control = self.devices.get("control")
        self.lock = threading.RLock()
        self.costs: list[float] = []            # the control device's poll, ms a frame
        self.reads: list[int] = []              # the requests it read a frame
        self.ingested: list[int] = []           # the ingest messages it read a frame
        self.ingest_costs: list[float] = []     # its ingest, ms a frame
        self.landing: list[float] = []          # the clients device's poll, ms a frame
        self.errors: list[str] = []
        self.stamps: list[float] = []           # each frame's end, `time.perf_counter`
        self.panels: Any = None
        self.said: list[str] = []               # what the panel watch said for the log
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def frame(self) -> None:
        r = self.r
        with self.lock:
            r.t += DT
            r.clock.tick(r.t)
            t0 = time.perf_counter()
            self.devices.poll(DT, r.t, router=r.router, learn=r.learn)
            self.landing.append((time.perf_counter() - t0) * 1000.0)
            io = self.control.io
            self.costs.append(io.cost if io is not None else 0.0)
            self.reads.append(io.reads if io is not None else 0)
            self.ingested.append(io.ingested if io is not None else 0)
            self.ingest_costs.append(io.ingest_cost if io is not None else 0.0)
            if self.devices.error:
                self.errors.append(self.devices.error)
            self.devices.feed(r.router.sources)
            r.undo.tick(r.t)
            r.meta_undo.tick(r.t)
            r.router.modulate()
            r.reg.apply()
            if self.panels is not None:
                self.panels.tick(self.api, log=self.said.append)
            self.stamps.append(time.perf_counter())

    def start(self, hz: float = 1000.0) -> Engine:
        def run() -> None:
            while not self._stop.is_set():
                self.frame()
                time.sleep(1.0 / hz)
        self._thread = threading.Thread(target=run, name="frames", daemon=True)
        self._thread.start()
        return self

    @contextlib.contextmanager
    def held(self) -> Iterator[SimpleNamespace]:
        """The engine between two frames: what a test may read or write."""
        with self.lock:
            yield self.r

    def frames(self, n: int, read: Callable[[SimpleNamespace], Any] | None = None) -> Any:
        """Wait until `n` more frames have run on the thread; `read(r)`,
        if given, is called before the next one and its answer returned."""
        with self.lock:
            k = len(self.costs)
        while True:
            with self.lock:
                if len(self.costs) >= k + n:
                    return read(self.r) if read is not None else None
            time.sleep(0.001)

    def close(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
        self.devices.close()
        undo.install(None)
        shutil.rmtree(self.dir, ignore_errors=True)


# ---- the panel's client as a client in another process would be ----
#
# Every call `PanelClient` makes into the control API, and every answer, put
# through the wire's JSON (`surface.wire.server.encode`) on the way.
# `Encoded` stands in for a `Surface` and `EncodedDevice` for a
# `ClientsDevice`: a call's arguments are encoded and decoded before the
# surface sees them, and its answer before the panel does; a `Batch`, a
# `Reply` and a `Refusal` as their `to_json`, read back with `from_json`,
# anything else as the server would send it. The client's session (a
# `Client`) is not sent: over the wire the connection is the session. What
# JSON has no form for (`unfit`) fails the call, naming the call and where in
# it. A read of an attribute that is no call fails: a client in another
# process can only ask. A test that reaches the engine itself reads
# `inner(api)`; one that writes an attribute (a spy) writes the surface's.
# The hello crosses as the wire's does: its name and role, never the pointer,
# which the engine holds for a panel (the server hands `Surface.hello` the
# meta controller's panel pointer); its answer as the welcome's client id and
# role, the session then found by that id, as a connection finds its own.
# GRAPH's read crosses as a client in another process reads it: the JSON read
# (`Surface.graph_json`) and the view held on this side (`graphmodel.Held`),
# so the canvas draws the decoded view and is sent only what moved.
# `EXEMPT` names the calls that cannot cross yet, each with its DEBT entry.
# `encode_clients(monkeypatch)` makes every `PanelClient` built while it
# holds speak through these (`tests/conftest.py`, for `tests/panel/` under
# ``HYPERSPACE_ENCODED=1``).

ENCODED_ENV = "HYPERSPACE_ENCODED"

# call → the DEBT entry that says why it cannot cross the wire yet
EXEMPT: dict[str, str] = {}


class Unfit(TypeError):
    """A call or its answer holds what JSON cannot carry."""


class Traffic:
    """The bytes the encoded calls carried, both ways, and how many calls."""

    def __init__(self) -> None:
        self.bytes = 0
        self.calls = 0
        self.by: dict[str, int] = {}

    def add(self, name: str, n: int) -> None:
        self.bytes += n
        self.by[name] = self.by.get(name, 0) + n


def crossed(x: Any, where: str, traffic: Traffic | None = None, name: str = "") -> Any:
    """`x` as the other side of the wire reads it."""
    if isinstance(x, Batch):
        doc = x.to_json()
        got = Batch.from_json(_through(doc, where, traffic, name))
        if isinstance(got, Refusal):
            raise Unfit(f"{where}: the batch does not read back: {got.words}")
        return got
    if isinstance(x, Reply):
        return Reply.from_json(_through(x.to_json(), where, traffic, name))
    if isinstance(x, Refusal):
        return Refusal.from_json(_through(x.to_json(), where, traffic, name))
    return _through(x, where, traffic, name)


def _through(doc: Any, where: str, traffic: Traffic | None, name: str) -> Any:
    bad = wire_server.unfit(doc)
    if bad is not None:
        raise Unfit(f"{where}: JSON cannot carry {bad}")
    data = wire_server.encode(doc)
    if traffic is not None:
        traffic.add(name, len(data))
    return wire_server.decode(data)


class Encoded:
    """A `Surface` reached as over the wire (see the module)."""

    def __init__(self, api: Any, traffic: Traffic | None = None):
        self.__dict__["_api"] = api
        self.__dict__["traffic"] = traffic if traffic is not None else Traffic()

    def __getattr__(self, name: str) -> Any:
        got = getattr(self._api, name)
        if name in EXEMPT:
            return got
        if name == "hello":
            return lambda *args, **kwargs: self._hello(got, args, kwargs)
        if not callable(got):
            raise Unfit(f"Surface.{name} is no call: a client in another process cannot read it")
        return lambda *args, **kwargs: self._call(name, got, args, kwargs)

    def __setattr__(self, name: str, value: Any) -> None:
        setattr(self._api, name, value)     # a test changing the engine's side (a spy)

    def _hello(self, fn: Callable[..., Any], args: tuple, kwargs: dict[str, Any]) -> Any:
        t = self.traffic
        t.calls += 1
        pointer = kwargs.pop("pointer", None)          # the engine's side of the session
        sent = [crossed(a, f"Surface.hello argument {i}", t, "hello") for i, a in enumerate(args)]
        named = {k: crossed(v, f"Surface.hello argument {k}", t, "hello") for k, v in kwargs.items()}
        got = fn(*sent, pointer=pointer, **named)
        if isinstance(got, Refusal):
            return crossed(got, "Surface.hello's answer", t, "hello")
        said = crossed({"client": got.id, "role": got.role}, "Surface.hello's answer", t, "hello")
        return self._api.clients[said["client"]]

    def graph(self, by: Client, opened: Any = ()) -> Any:
        """GRAPH's read as a client in another process makes it: the JSON
        read (`Surface.graph_json`) saying what this side holds, its answer
        taken into the view held here (`graphmodel.Held`)."""
        held = self.__dict__.setdefault("held", {}).setdefault(by.id, graphmodel.Held())
        got = self._call("graph", self._api.graph_json, (by, list(opened)), {"since": held.since()})
        return got if isinstance(got, Refusal) else held.take(got)

    def _call(self, name: str, fn: Callable[..., Any], args: tuple, kwargs: dict[str, Any]) -> Any:
        t = self.traffic
        t.calls += 1
        sent = [a if isinstance(a, Client) else crossed(a, f"Surface.{name} argument {i}", t, name)
                for i, a in enumerate(args)]
        named = {k: v if isinstance(v, Client) else crossed(v, f"Surface.{name} argument {k}", t, name)
                 for k, v in kwargs.items()}
        return crossed(fn(*sent, **named), f"Surface.{name}'s answer", t, name)


class EncodedDevice:
    """A `ClientsDevice` reached as over the wire: a batch sent, its reply
    and a refusal read back, a panel's keys sent (see the module). `poll` is the engine's frame,
    which the test stands in for, and passes as it is."""

    def __init__(self, device: Any, traffic: Traffic):
        self.device, self.traffic = device, traffic

    def send(self, by: Client, batch: Batch, answer: Callable[[Reply], object] | None = None) -> Any:
        t = self.traffic
        t.calls += 1
        heard = None if answer is None else (
            lambda r: answer(crossed(r, "a batch's reply", t, "reply")))
        got = self.device.send(by, crossed(batch, "a batch", t, "batch"), heard)
        return None if got is None else crossed(got, "a batch's refusal", t, "batch")

    def keys(self, by: Client, doc: Any) -> Any:
        t = self.traffic
        t.calls += 1
        got = self.device.keys(by, crossed(doc, "a keys message", t, "keys"))
        return None if got is None else crossed(got, "a keys message's refusal", t, "keys")

    def poll(self, dt: float, now: float) -> None:
        self.device.poll(dt, now)


def inner(api: Any) -> Any:
    """The `Surface` itself behind `api`, for a test that reads the engine's side."""
    if isinstance(api, Encoded):
        return api._api
    return api.__dict__.get("_inner", api)


def encode_clients(monkeypatch: Any) -> None:
    """Every `PanelClient` built while `monkeypatch` holds speaks through
    `Encoded` and `EncodedDevice`."""
    made = ui_client.PanelClient.__init__

    def init(self: Any, api: Any, device: Any, *args: Any, **kwargs: Any) -> None:
        if not isinstance(api, Encoded):
            traffic = Traffic()
            api, device = Encoded(api, traffic), EncodedDevice(device, traffic)
        made(self, api, device, *args, **kwargs)

    monkeypatch.setattr(ui_client.PanelClient, "__init__", init)


# ---- the panel's client over the real transport, in the test's own process ----
#
# `Inline` is the engine's side of a real control server (`wire.server.Server`,
# its ipc sockets in a temp folder) over a test's own `Surface` and
# `ClientsDevice`, with no frame thread: it is served by the test's thread
# whenever the panel's side waits. `InlineConnection` is a real
# `remote.Connection` whose `pump` serves the engine first, so a read that
# waits for its answer is answered in the same thread; `InlineDevice` is a
# real `remote.RemoteDevice` whose `poll` is one engine slot (the requests
# read, the batches landed, the answers sent) and then the panel's side's
# tick (`RemoteSurface.tick`: one read request, what has arrived read).
# `wire_clients(monkeypatch)` makes every `PanelClient` built over a `Surface`
# while it holds speak through these: the panel reaches the engine only over
# the sockets, the way a panel in its own process does.

WIRE_ENV = "HYPERSPACE_WIRE"
PUMP_S = 0.001          # how long a pump waits on the sockets between two serves
DELIVER_TRIES = 200     # at most this many serves for the requests sent to arrive
REFRESH_PUMPS = 200     # at most this many pumps for a frame's refresh to be answered


class Inline:
    """A real control server over `api` and `clients`, served by `serve`."""

    def __init__(self, api: Any, clients: Any):
        self.api, self.clients = api, clients
        self.dir = Path(tempfile.mkdtemp(prefix="hs-"))       # ipc paths are short
        self.server = wire_server.Server(self.dir, owner=True)
        self.t = 0.0
        self.serving = False
        self.conns: list[InlineConnection] = []
        self.read = 0                   # the requests the server has read, every serve's
        # the pictures: the engine's shared pictures published to a stand-in
        # transport read in this process, on a GL context of the harness's own
        # (none where there is no GL: the panel's pictures then answer nothing)
        self.gl = _standalone_gl()
        self.loop = media_remote.Loopback(self.clock)
        self.own_shared = getattr(api, "shared", None) is None and self.gl is not None
        if self.own_shared:
            api.shared = media_shared.Shared(self.loop.out, kind=media_remote.LoopOut.kind,
                                             clock=self.clock)

    def clock(self) -> float:
        """The engine's time, as the pictures' holds read it."""
        return self.t

    def pictures(self) -> Any:
        """A panel's pictures seam over the stand-in transport; None with no GL."""
        if self.gl is None:
            return None
        return media_remote.Pictures(self.loop.source, ctx=self.gl, clock=self.clock)

    def serve(self) -> None:
        """The control server's share of a frame: the gone sessions ended,
        the events and feeds published, the requests read and answered."""
        if self.serving:                # a landing's reply that pumps: served already
            return
        self.serving = True
        try:
            self.server.settle(self.api)
            self.server.serve(self.clients, self.t)
            self.read += self.server.reads
        finally:
            self.serving = False

    def slot(self) -> None:
        """One engine frame's scene-setter slot: every request the panel's
        side has sent read (the sockets deliver on a thread of their own, so
        a request sent just now may not have arrived), the batches landed,
        and what that said sent."""
        self.t += DT
        self.serve()
        for _ in range(DELIVER_TRIES):
            if self.read >= sum(c.requests for c in self.conns):
                break
            time.sleep(PUMP_S)
            self.serve()
        self.clients.poll(DT, self.t)
        if self.own_shared:             # after the frame's draw: what a client holds published
            self.api.shared.frame(self.gl)
            patchpics.wait(self.api)
        self.serve()

    def connect(self) -> InlineConnection:
        doc = remote.found(self.dir)
        doc["token"] = self.server.owner_token or doc.get("token", "")
        conn = InlineConnection(doc, inline=self)
        self.conns.append(conn)
        return conn

    def close(self) -> None:
        for conn in self.conns:
            conn.ctx.destroy(linger=0)
        with contextlib.suppress(Exception):
            self.server.close(self.api)
        if self.own_shared:
            self.api.shared = None
        if self.gl is not None:
            self.gl.release()
        shutil.rmtree(self.dir, ignore_errors=True)


def _standalone_gl() -> Any:
    try:
        import moderngl

        return moderngl.create_context(standalone=True)
    except Exception:  # noqa: BLE001 — any GL failure: no pictures
        return None


class InlineConnection(remote.Connection):
    """A real `remote.Connection` whose every pump serves `inline` first."""

    def __init__(self, doc: dict[str, Any], *, inline: Inline, **kw: Any):
        self.inline = inline
        super().__init__(doc, **kw)

    def pump(self, wait: float = 0.0) -> None:
        self.inline.serve()
        super().pump(min(wait, PUMP_S))


class InlineDevice(remote.RemoteDevice):
    """A real `remote.RemoteDevice` whose `poll` is an engine slot and the panel side's tick."""

    def __init__(self, conn: InlineConnection, api: remote.RemoteSurface):
        super().__init__(conn)
        self.api = api

    def poll(self, dt: float, now: float) -> None:
        """The engine's slot, then the panel side's tick, its refresh answered
        before the panel draws: as a panel process's is while it sleeps to its
        next frame."""
        conn = self.conn
        assert isinstance(conn, InlineConnection)
        conn.inline.slot()
        conn.pump(PUMP_S)
        api = self.api
        api.tick()
        for _ in range(REFRESH_PUMPS):
            if not api.asking():
                break
            conn.pump(PUMP_S)


class InlineSurface(remote.RemoteSurface):
    """A real `remote.RemoteSurface`; `inner` reads the `Surface` behind it."""

    def __init__(self, conn: InlineConnection):
        super().__init__(conn)
        self.__dict__["_inner"] = conn.inline.api


def wire_clients(monkeypatch: Any, opened: list[Inline]) -> None:
    """Every `PanelClient` built over a `Surface` while `monkeypatch` holds
    reaches it over the real transport (see above), landing at its own
    frame; each server made is added to `opened`, for the caller to close."""
    made = ui_client.PanelClient.__init__
    servers: dict[int, Inline] = {}

    def init(self: Any, api: Any, device: Any, *args: Any, **kwargs: Any) -> None:
        if isinstance(api, surface.Surface):
            inline = servers.get(id(api))
            if inline is None or inline.clients is not device:
                inline = servers[id(api)] = Inline(api, device)
                opened.append(inline)
            conn = inline.connect()
            api = InlineSurface(conn)
            device = InlineDevice(conn, api)
            args = args[1:]                     # the pointer is the engine's: the hello names none
            kwargs.pop("pointer", None)
            kwargs["lands"] = True
            if kwargs.get("pictures") is None:
                kwargs["pictures"] = inline.pictures()
        made(self, api, device, *args, **kwargs)

    monkeypatch.setattr(ui_client.PanelClient, "__init__", init)


class Turns:
    """How many answered refresh requests each read a panel asks every frame
    has gone without a fresh answer, over a `remote.RemoteSurface`: `count`
    once a frame, after the frame's refresh is answered and the page has
    asked its reads; then `worst`, the most requests a read waited (by read
    name in `names`), and `most`, the most reads one request asked."""

    def __init__(self, api: remote.RemoteSurface):
        self.api = api
        self.last: dict[str, float] = {}
        self.waited: dict[str, int] = {}
        self.worst = 0
        self.most = 0
        self.names: dict[str, int] = {}

    def count(self) -> None:
        api = self.api
        self.most = max(self.most, sum(1 for r in api.kept.values() if r.asked))   # the next request's
        for key, r in api.kept.items():
            if r.frame != api.frames:
                continue                        # not asked this frame
            self.names.setdefault(r.name, 0)
            if r.fresh != self.last.get(key):
                self.last[key], self.waited[key] = r.fresh, 0
                continue
            n = self.waited[key] = self.waited.get(key, 0) + 1
            self.worst = max(self.worst, n)
            self.names[r.name] = max(self.names[r.name], n)


# ---- a frame drawn once its reads are in ----
#
# A panel in its own process draws a read its mirror lacks as nothing for a
# frame ("not yet"), and the next frame draws its answer. A test that looks at
# what a page shows draws it with `settled`: the frame again while the one
# before asked a read not answered yet, as the panel's own window would show
# it a frame later. In the engine's process every frame is settled.

SETTLE_FRAMES = 8       # at most this many frames for a page's reads to come in


def _waiting(api: Any) -> bool:
    """Did the last frame of `api`'s panel ask a read its mirror answered
    "not yet": one of its own, or GRAPH's view?"""
    if not isinstance(api, remote.RemoteSurface):
        return False
    since = api.frames - 1
    if any(r.first and not r.ahead and r.frame >= since for r in api.kept.values()):
        return True
    return api.graph_frame >= since and api.held.view is None and api.graph_said is None


def reads_in(panel: Any) -> bool:
    """Has every read `panel`'s last frame asked an answer (`_waiting`)?"""
    client = ui_client.of(panel)
    return not _waiting(getattr(client, "api", None))


def heard(client: Any, ask: Callable[[], Any]) -> Any:
    """`ask()` (a read through `client`, outside a drawn frame) once its
    answer is in: asked, then the client's frame and asked again while the
    read is on its way, at most `SETTLE_FRAMES` times. In the engine's
    process, `ask()` at once."""
    got = ask()
    for _ in range(SETTLE_FRAMES):
        if not _waiting(client.api):
            break
        client.frame()
        got = ask()
    return got


def settled(panel: Any, draw: Callable[[], None]) -> None:
    """`draw()` (one frame of `panel`), again while the frame drawn asked a
    read whose answer was not in (`reads_in`), at most `SETTLE_FRAMES` times."""
    for _ in range(SETTLE_FRAMES):
        draw()
        if reads_in(panel):
            return
