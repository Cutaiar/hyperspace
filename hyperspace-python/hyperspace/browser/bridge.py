"""The browser bridge: a process that is a client of the engine like any
other, speaking HTTP and a WebSocket to browsers and ZeroMQ to the engine.

    python -m hyperspace.browser.bridge [--dir FOLDER] [--port N] [--role ROLE] [--open]

It prints an address, ``http://127.0.0.1:PORT/#token=...``; opening it in a
browser on this machine opens the page. The engine must be serving the
control API over ZeroMQ; `--dir` is the folder of its discovery file (default
``~/.hyperspace/control``, or ``$HYPERSPACE_CONTROL``).

**It keeps nothing.** Its port, role and `--open` are command-line choices
only, read nowhere else; its token is made at each start and lives in memory;
the page keeps the token in the tab's session storage, which the browser
drops with the tab.

**Nothing is translated.** Every message is the protocol's JSON, as the
engine sends and takes it over ZeroMQ:

- ``POST /hello`` with a ``hello`` (``name``, ``refuse_questions``) opens a
  session: the bridge adds the protocol, the engine's token and its own
  role, and answers the engine's ``welcome`` with one field more,
  ``page``, the page's name at the bridge. A ``role`` other than the
  bridge's is refused.
- ``POST /p/<page>`` with one request (``snapshot``, ``describe``,
  ``subscribe``, ``batch``, ``ping``, ``bye``) answers what the engine
  answers: the reply, or ``{"op": "refusal", "refusal": {code, words}}`` in
  the engine's words. An ``ask`` the browser sends comes back on the answer.
- ``GET /p/<page>/events``, a WebSocket, carries the events in order,
  each with its ``run`` and ``seq``, and the fast feed as the engine sends
  it, ``{"ids": {...}}``, latest-wins. The browser sends nothing on it.

**Each browser is its own engine client**: its own DEALER and SUB sockets
and its own session, on a thread of its own, so the allowlist, the deck
pointer, the epoch guard and the rules between two clients hold unchanged.
A session with no WebSocket open ends `IDLE_S` after its last request.

**A slow browser holds nothing up.** The session's thread reads the engine
whatever the browser does. A WebSocket's bytes go out only as fast as the
browser takes them (`SNDBUF` in the kernel, one batch at a time here);
meanwhile the feed keeps only its newest value, and the events wait in
order up to `EVENT_MAX`, past which they are dropped and the browser gets a
``{"kind": "gap", "seq", "run"}``: it reads the snapshot again, as
`client.py` does.

**Who may use it.** It listens on 127.0.0.1 alone. The engine's token
stays here: no answer carries it. A browser proves it may use the bridge
with a token the bridge makes at each start, which the printed address
carries in its fragment: a fragment is never sent to a server, and the page
moves it into the tab's session storage and out of the address bar. The
page sends it on every request, as the ``X-Hyperspace-Token`` header on a
``POST`` and as a WebSocket subprotocol ``token.<token>`` beside
``hyperspace.bridge`` (a browser's WebSocket can set no header), so it goes
to this bridge alone, never to another server on this machine as a cookie
would. Every request must name this bridge as its ``Host``
(``127.0.0.1:PORT`` or ``localhost:PORT``: a DNS-rebinding page names its
own), and a ``POST`` or a WebSocket must come from this bridge's own
``Origin`` (another page in the same browser has its own) with a ``POST``'s
body ``application/json`` (which, like the header, a page elsewhere cannot
send without a preflight the bridge never grants). The page and its script
hold nothing secret and are served to any request naming this bridge's
``Host``. What is refused is refused in the same shape as the engine's
refusals, with codes ``host``, ``origin``, ``token``, ``no-client`` (the
engine's own, for a page that has not said hello or whose client ended),
``bad-command``, ``role``, ``full``, ``timeout`` and ``engine``."""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import json
import os
import queue
import re
import secrets
import select
import socket
import sys
import threading
import time
from collections import deque
from concurrent.futures import Future
from concurrent.futures import TimeoutError as FutureTimeout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import ModuleType
from typing import Any, Self
from urllib.parse import urlsplit

LOOPBACK = "127.0.0.1"
HEADER = "X-Hyperspace-Token"
SUBPROTOCOL = "hyperspace.bridge"
TOKEN_PROTOCOL = "token."     # the WebSocket subprotocol that carries the token, before it
MAX_SESSIONS = 8           # browsers at once
MAX_BYTES = 1 << 20        # a request's largest, as the engine's server takes
EVENT_MAX = 1000           # events kept for a browser that reads slowly; past it, a gap
IDLE_S = 30.0              # a session with no WebSocket open ends this long after its last request
TICK_S = 0.01              # the longest a session's thread waits on the engine before its requests
ANSWER_S = 15.0            # the longest a request waits for its session's thread
SNDBUF = 64 * 1024         # a WebSocket's kernel send buffer, bytes
CLOSE_S = 2.0              # the longest a WebSocket waits for the browser's answer to its close
OPS = ("snapshot", "describe", "subscribe", "batch", "ping", "bye")
FILES = {"/": ("page.html", "text/html; charset=utf-8"),
         "/page.js": ("page.js", "text/javascript; charset=utf-8")}
PAGE_PATH = re.compile(r"/p/([A-Za-z0-9_-]{1,64})(/events)?")
CSP = ("default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")

HOST_WORDS = "this bridge answers {hosts} only, not {host!r}"
ORIGIN_WORDS = "this bridge answers its own page only ({origins}), not {origin!r}"
TOKEN_WORDS = "open the address the bridge printed when it started"
ENDED_WORDS = "this page's client has ended; say hello again"
ROLE_WORDS = "this bridge says hello as {ours}, not {theirs!r}"
FULL_WORDS = "this bridge serves {n} browsers at once; close one"


def _wire() -> ModuleType:
    """`surface/wire/client.py`, loaded by its path so that importing it
    imports nothing of the engine's (the `surface` package's own init does)."""
    for name in ("hyperspace.surface.wire.client", "hyperspace_wire_client"):
        if name in sys.modules:
            return sys.modules[name]
    path = Path(__file__).resolve().parents[1] / "surface" / "wire" / "client.py"
    spec = importlib.util.spec_from_file_location("hyperspace_wire_client", path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


wire = _wire()


def refusal(code: str, words: str) -> dict[str, Any]:
    return {"op": "refusal", "refusal": {"code": code, "words": words}}


class Session:
    """One browser's engine client, on a thread of its own that owns its
    sockets. Requests reach it through `ask`; what the engine says reaches
    the browser's WebSocket through `take`."""

    def __init__(self, bridge: Bridge, sid: str, hello: dict[str, Any]):
        self.bridge, self.sid = bridge, sid
        self.jobs: queue.Queue[tuple[dict[str, Any], Future]] = queue.Queue()
        self.cond = threading.Condition()
        self.events: deque[dict[str, Any]] = deque()
        self.feed: dict[str, Any] | None = None          # the newest feed not yet sent
        self.gaps = 0                                     # times events were dropped
        self.socket: Any = None                           # the WebSocket's wake-up, when one is open
        self.claimed = False                              # a WebSocket has this session's events
        self.seen = time.monotonic()
        self.ended = threading.Event()
        self.done = False                                 # its thread has stopped taking requests
        self.lock = threading.Lock()                      # `done` and the requests queued
        self.welcome: Future = Future()
        self.thread = threading.Thread(target=self._run, args=(hello,), name=f"bridge {sid}",
                                       daemon=True)
        self.thread.start()

    # ---- the session's thread ----

    def _run(self, hello: dict[str, Any]) -> None:
        b = self.bridge
        try:
            eng = wire.Engine(wire.discovery(b.folder), name=hello.get("name") or "browser",
                              role=b.role, timeout=b.timeout, read=False,
                              refuse_questions=hello.get("refuse_questions", True) is not False)
        except wire.EngineError as e:
            self.welcome.set_result(refusal(e.code, e.words))
            self.ended.set()
            return
        except Exception as e:  # noqa: BLE001 - a bad discovery file, a socket that will not connect
            self.welcome.set_result(refusal("no-engine", f"the engine cannot be reached: {e}"))
            self.ended.set()
            return
        self.welcome.set_result({**{k: v for k, v in eng.welcome.items() if k != "ask"},
                                 "page": self.sid})
        feed = eng.feed
        try:
            while not self.ended.is_set():
                while True:
                    try:
                        msg, fut = self.jobs.get_nowait()
                    except queue.Empty:
                        break
                    if not fut.set_running_or_notify_cancel():
                        continue                    # its asker stopped waiting: it never lands
                    try:
                        fut.set_result(self._do(eng, msg))
                    except Exception as e:
                        fut.set_result(refusal("engine", f"the bridge's engine client failed: {e}"))
                        raise
                got = eng.poll(TICK_S if self.jobs.empty() else 0.0)  # DEBT: bridge-session-polls
                fresh = eng.feed if eng.feed is not feed and eng.feed else None
                feed = eng.feed
                if got or fresh is not None:
                    self._keep(got, fresh)
        except Exception as e:  # noqa: BLE001 - the session ends; the bridge goes on
            print(f"bridge: page {self.sid} ended: {e}", file=sys.stderr)
        finally:
            self.ended.set()
            with self.lock:
                self.done = True
                while True:
                    try:
                        _, fut = self.jobs.get_nowait()
                    except queue.Empty:
                        break
                    if fut.set_running_or_notify_cancel():
                        fut.set_result(refusal("no-client", ENDED_WORDS))
            eng.close()
            self._wake()

    def _do(self, eng: Any, msg: dict[str, Any]) -> dict[str, Any]:
        op = msg.get("op")
        if op == "bye":
            self.ended.set()
            return {"op": "bye"}
        try:
            if op == "snapshot":
                return {"op": "snapshot", "snapshot": eng.snapshot()}
            if op == "subscribe" and isinstance(msg.get("ids"), list):
                return {"op": "subscribed", "subscribed": eng.subscribe(msg["ids"])}
            got = dict(eng.ask(msg))                # a subscription the engine cannot read: its refusal
            got.pop("ask", None)
            return got
        except wire.EngineError as e:
            return refusal(e.code, e.words)

    def _keep(self, events: list[dict[str, Any]], feed: dict[str, Any] | None) -> None:
        cap = self.bridge.event_max
        with self.cond:
            for e in events:
                if len(self.events) >= cap:
                    self.events.clear()
                    self.events.append({"kind": "gap", "seq": e.get("seq"), "run": e.get("run")})
                    self.gaps += 1
                self.events.append(e)
            if feed is not None:
                self.feed = feed
        self._wake()

    def _wake(self) -> None:
        s = self.socket
        if s is not None:
            with contextlib.suppress(OSError):
                s.send(b"\0")

    # ---- the bridge's threads ----

    def ask(self, msg: dict[str, Any]) -> dict[str, Any]:
        """`msg` handed to the session's thread, and its answer."""
        self.seen = time.monotonic()
        fut: Future = Future()
        with self.lock:
            if self.done or self.ended.is_set():
                return refusal("no-client", ENDED_WORDS)
            self.jobs.put((msg, fut))
        try:
            return fut.result(ANSWER_S)
        except FutureTimeout:
            if fut.cancel():
                return refusal("timeout", "the bridge did not take the request in time; "
                                          "nothing of it landed")
        return fut.result()                         # taken already: it ends within the engine's timeout

    def take(self) -> list[dict[str, Any]]:
        """The events kept, in order, then the newest feed; none kept after."""
        with self.cond:
            out = list(self.events)
            self.events.clear()
            if self.feed is not None:
                out.append({"ids": self.feed})
                self.feed = None
        return out

    def claim(self) -> bool:
        """This session's events for one WebSocket: false when another has them."""
        with self.lock:
            if self.claimed:
                return False
            self.claimed = True
            return True

    def end(self) -> None:
        self.ended.set()


class Bridge:
    """The HTTP server and its sessions (see the module). `start` serves on
    a thread; `close` ends every session."""

    def __init__(self, folder: str | Path | None = None, *, port: int = 0, role: str = "performer",
                 event_max: int = EVENT_MAX, idle: float = IDLE_S, timeout: float | None = None,
                 sndbuf: int = SNDBUF, quiet: bool = True):
        self.folder, self.role = folder, role
        self.event_max, self.idle, self.sndbuf, self.quiet = event_max, idle, sndbuf, quiet
        self.timeout = wire.TIMEOUT_S if timeout is None else timeout
        wire.discovery(folder)                   # no engine serving here: refused now, in its words
        self.token = secrets.token_urlsafe(24)
        self.sessions: dict[str, Session] = {}
        self.lock = threading.Lock()
        self.httpd = ThreadingHTTPServer((LOOPBACK, port), Handler, bind_and_activate=True)
        self.httpd.daemon_threads = True
        self.httpd.bridge = self                 # type: ignore[attr-defined]
        self.port = self.httpd.server_address[1]
        self.hosts = (f"127.0.0.1:{self.port}", f"localhost:{self.port}")
        self.origins = tuple(f"http://{h}" for h in self.hosts)
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []

    @property
    def url(self) -> str:
        """The address to open: the page, with the token that admits the browser."""
        return f"http://{LOOPBACK}:{self.port}/#token={self.token}"

    def start(self) -> Self:
        for target, name in ((self._serve, "bridge http"), (self._reap, "bridge reaper")):
            t = threading.Thread(target=target, name=name, daemon=True)
            t.start()
            self._threads.append(t)
        return self

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _serve(self) -> None:
        self.httpd.serve_forever(poll_interval=0.05)

    def _reap(self) -> None:
        while not self._stop.wait(min(1.0, self.idle / 4)):
            now = time.monotonic()
            with self.lock:
                for sid, s in list(self.sessions.items()):
                    if not s.claimed and now - s.seen > self.idle:
                        s.end()
                    if s.ended.is_set() and not s.claimed:
                        self.sessions.pop(sid, None)

    def close(self) -> None:
        self._stop.set()
        if self._threads:
            self.httpd.shutdown()
        self.httpd.server_close()
        with self.lock:
            sessions = list(self.sessions.values())
            self.sessions.clear()
        for s in sessions:
            s.end()
        for s in sessions:
            s.thread.join(timeout=2)
        for t in self._threads:
            t.join(timeout=2)

    # ---- what a request must carry ----

    def host_refused(self, host: str | None) -> dict[str, Any] | None:
        if host in self.hosts:
            return None
        return refusal("host", HOST_WORDS.format(hosts=" or ".join(self.hosts), host=host))

    def origin_refused(self, origin: str | None) -> dict[str, Any] | None:
        if origin in self.origins:
            return None
        return refusal("origin", ORIGIN_WORDS.format(origins=" or ".join(self.origins), origin=origin))

    def token_ok(self, token: str | None) -> bool:
        return isinstance(token, str) and secrets.compare_digest(token.encode(), self.token.encode())

    def subprotocols_ok(self, header: str | None) -> bool:
        """Whether a WebSocket's offered subprotocols carry this bridge's token."""
        offered = [p.strip() for p in (header or "").split(",")]
        return SUBPROTOCOL in offered and any(
            p.startswith(TOKEN_PROTOCOL) and self.token_ok(p.removeprefix(TOKEN_PROTOCOL)) for p in offered)

    # ---- sessions ----

    def hello(self, msg: dict[str, Any]) -> dict[str, Any]:
        role = msg.get("role", self.role)
        if role != self.role:
            return refusal("role", ROLE_WORDS.format(ours=self.role, theirs=role))
        name = msg.get("name")
        hello = {"name": name if isinstance(name, str) and name else "browser",
                 "refuse_questions": msg.get("refuse_questions", True)}
        with self.lock:
            live = [s for s in self.sessions.values() if not s.ended.is_set()]
            if len(live) >= MAX_SESSIONS:
                return refusal("full", FULL_WORDS.format(n=MAX_SESSIONS))
            sid = secrets.token_urlsafe(12)
            s = Session(self, sid, hello)
            self.sessions[sid] = s
        try:
            got = s.welcome.result(self.timeout + ANSWER_S)
        except FutureTimeout:
            got = refusal("timeout", "the engine did not answer hello in time")
            s.end()
        if got.get("op") == "refusal":
            with self.lock:
                self.sessions.pop(sid, None)
        return got

    def session(self, sid: str) -> Session | None:
        with self.lock:
            s = self.sessions.get(sid)
        return s if s is not None and not s.ended.is_set() else None


def _status(doc: dict[str, Any]) -> int:
    if doc.get("op") != "refusal":
        return 200
    return {"host": 403, "origin": 403, "token": 403, "no-client": 404, "bad-command": 400,
            "role": 403, "full": 503, "engine": 502, "timeout": 504}.get(doc["refusal"]["code"], 200)


class Handler(BaseHTTPRequestHandler):
    """One HTTP connection (see the module for what it answers)."""

    protocol_version = "HTTP/1.1"
    server_version = "hyperspace-bridge"
    sys_version = ""

    @property
    def bridge(self) -> Bridge:
        return self.server.bridge  # type: ignore[attr-defined]

    def log_message(self, format: str, *args: Any) -> None:
        if not self.bridge.quiet:
            super().log_message(format, *args)

    def _send(self, status: int, body: bytes, kind: str, headers: dict[str, str] | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", CSP)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, doc: dict[str, Any], status: int | None = None) -> None:
        self._send(_status(doc) if status is None else status, json.dumps(doc).encode(),
                   "application/json")

    def _admitted(self, *, page: bool = False, upgrade: bool = False) -> bool:
        """Whether the request names this bridge's host and, unless it asks
        for the `page`, comes from the bridge's own page with the token (in
        the subprotocols of a WebSocket's `upgrade`); answered if not."""
        b = self.bridge
        why = b.host_refused(self.headers.get("Host"))
        if why is None and not page:
            why = b.origin_refused(self.headers.get("Origin"))
            if why is None and not (b.subprotocols_ok(self.headers.get("Sec-WebSocket-Protocol")) if upgrade
                                    else b.token_ok(self.headers.get(HEADER))):
                why = refusal("token", TOKEN_WORDS)
        if why is not None:
            self.close_connection = True
            self._json(why)
            return False
        return True

    def do_GET(self) -> None:
        b = self.bridge
        url = urlsplit(self.path)
        if url.path in FILES:
            if self._admitted(page=True):
                name, kind = FILES[url.path]
                self._send(200, Path(__file__).with_name(name).read_bytes(), kind)
            return
        m = PAGE_PATH.fullmatch(url.path)
        if m is None or not m.group(2):
            self._json(refusal("bad-command", f"nothing at {url.path}"), 404)
            return
        if not self._admitted(upgrade=True):
            return
        s = b.session(m.group(1))
        if s is None:
            self._json(refusal("no-client", f"no page {m.group(1)!r} here: say hello first"))
            return
        if not s.claim():
            self._json(refusal("bad-command", "this page's events already go to a WebSocket"), 409)
            return
        try:
            self._websocket(s)
        finally:
            with s.lock:
                s.claimed = False
            s.seen = time.monotonic()

    def do_POST(self) -> None:
        url = urlsplit(self.path)
        if not self._admitted():
            return
        kind = self.headers.get("Content-Type", "").split(";")[0].strip().lower()
        if kind != "application/json":
            self.close_connection = True
            self._json(refusal("bad-command", "a request's body is application/json"), 415)
            return
        try:
            n = int(self.headers.get("Content-Length", ""))
        except ValueError:
            n = -1
        if not 0 <= n <= MAX_BYTES:
            self.close_connection = True
            self._json(refusal("bad-command", f"a request is one JSON object of at most {MAX_BYTES} bytes"),
                       413)
            return
        try:
            msg = json.loads(self.rfile.read(n))
        except ValueError as e:
            self._json(refusal("bad-command", f"a message is one JSON object: {e}"))
            return
        if not isinstance(msg, dict):
            self._json(refusal("bad-command", "a message is one JSON object"))
            return
        ask = msg.pop("ask", None)
        if url.path == "/hello":
            got = self.bridge.hello(msg)
        else:
            m = PAGE_PATH.fullmatch(url.path)
            s = self.bridge.session(m.group(1)) if m is not None and not m.group(2) else None
            if m is None or m.group(2):
                got = refusal("bad-command", f"nothing at {url.path}")
            elif s is None:
                got = refusal("no-client", f"no page {m.group(1)!r} here: say hello first")
            elif msg.get("op") not in OPS:
                got = refusal("bad-command", f"no op {msg.get('op')!r} here: the ops are {', '.join(OPS)}")
            else:
                got = s.ask(msg)
        if ask is not None:
            got = {**got, "ask": ask}
        self._json(got)

    # ---- the WebSocket ----

    def _websocket(self, s: Session) -> None:
        """The upgrade answered, then `s`'s events and feed sent until either side closes."""
        from websockets.datastructures import Headers
        from websockets.http11 import Request
        from websockets.protocol import State
        from websockets.server import ServerProtocol
        from websockets.typing import Subprotocol

        shake = ServerProtocol(subprotocols=[Subprotocol(SUBPROTOCOL)], max_size=MAX_BYTES)
        shake.send_response(shake.accept(Request(self.path, Headers(list(self.headers.items())))))
        self.wfile.write(b"".join(shake.data_to_send()))
        self.wfile.flush()
        self.close_connection = True
        if shake.state is not State.OPEN:
            return
        proto = ServerProtocol(state=State.OPEN, max_size=MAX_BYTES)     # its frames, from here
        sock: socket.socket = self.connection
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, self.bridge.sndbuf)
        sock.setblocking(False)
        wake, s.socket = socket.socketpair()
        wake.setblocking(False)
        s.socket.setblocking(False)
        out = bytearray()
        eof = False
        closing: float | None = None
        try:
            s._wake()
            while True:
                if s.ended.is_set() and proto.state is State.OPEN:
                    proto.send_close(1001, ENDED_WORDS)
                if proto.state is not State.OPEN:
                    closing = time.monotonic() if closing is None else closing
                    if time.monotonic() - closing > CLOSE_S:
                        break                       # the browser never answered the close
                if not out and proto.state is State.OPEN:
                    for doc in s.take():
                        proto.send_text(json.dumps(doc).encode())
                for data in proto.data_to_send():
                    if data:
                        out += data
                    else:
                        eof = True
                if eof and not out:
                    break
                r, w, _ = select.select([sock, wake], [sock] if out else [], [],
                                        1.0 if closing is None else CLOSE_S / 4)
                if wake in r:
                    with contextlib.suppress(BlockingIOError):
                        wake.recv(4096)
                if sock in r:
                    try:
                        data = sock.recv(65536)
                    except (BlockingIOError, InterruptedError):
                        data = None
                    except OSError:
                        break
                    if data == b"":
                        proto.receive_eof()
                    elif data:
                        proto.receive_data(data)
                    proto.events_received()          # a browser's frames are not read
                if w:
                    try:
                        del out[:sock.send(out)]
                    except (BlockingIOError, InterruptedError):
                        pass
                    except OSError:
                        break
                if proto.state is State.CLOSED and not out:
                    break
        finally:
            w_, s.socket = s.socket, None
            for x in (wake, w_):
                with contextlib.suppress(OSError):
                    x.close()
            with contextlib.suppress(OSError):
                sock.shutdown(socket.SHUT_RDWR)


def main(argv: list[str] | None = None) -> None:
    """``python -m hyperspace.browser.bridge``: serve until interrupted."""
    p = argparse.ArgumentParser(prog="python -m hyperspace.browser.bridge",
                                description="Serve the engine's control API to browsers on this machine.")
    p.add_argument("--dir", default=os.environ.get("HYPERSPACE_CONTROL"),
                   help="the folder of the engine's control.json (default ~/.hyperspace/control)")
    p.add_argument("--port", type=int, default=0, help="the port on 127.0.0.1 (default: any free one)")
    p.add_argument("--role", default="performer", help="the role each browser says hello as")
    p.add_argument("--open", action="store_true", help="open the page in the default browser")
    p.add_argument("--verbose", action="store_true", help="log each request")
    a = p.parse_args(argv)
    try:
        bridge = Bridge(a.dir, port=a.port, role=a.role, quiet=not a.verbose)
    except wire.EngineError as e:
        sys.exit(f"{e.code}: {e.words}")
    with bridge:
        print(f"browsers open {bridge.url}", flush=True)
        if a.open:
            import webbrowser
            webbrowser.open(bridge.url)
        bridge.start()
        with contextlib.suppress(KeyboardInterrupt):
            while True:
                time.sleep(3600)


if __name__ == "__main__":
    main()
