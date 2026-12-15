"""The browser bridge: a browser says hello over HTTP, reads the snapshot,
sends a batch and follows the events and the feed over a WebSocket, through
the bridge process's own client of a running engine; a page elsewhere, a
DNS-rebinding host and a slow reader are each kept from the engine."""

from __future__ import annotations

import contextlib
import http.client
import json
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest
from support.wire import Engine as Rig
from websockets.exceptions import InvalidStatus
from websockets.sync.client import connect

from hyperspace.browser import bridge as browser_bridge
from hyperspace.browser.bridge import COOKIE, Bridge

wire_client = browser_bridge.wire           # the wire client as the bridge loaded it


@pytest.fixture()
def rig(tmp_path):
    r = Rig(tmp_path / "home").start()
    yield r
    r.close()


@pytest.fixture()
def bridge(rig):
    b = Bridge(rig.dir).start()
    yield b
    b.close()


def _http(b: Bridge, method: str, path: str, body=None, *, host: str | None = None,
          origin: str | None = "own", cookie: str | None = "own", kind: str = "application/json"):
    """`method` on `path` as a browser would send it: the bridge's own Host,
    Origin and cookie unless told otherwise. Its status, headers and body."""
    conn = http.client.HTTPConnection("127.0.0.1", b.port, timeout=30)
    try:
        conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        conn.putheader("Host", host or b.hosts[0])
        if origin is not None:
            conn.putheader("Origin", b.origins[0] if origin == "own" else origin)
        if cookie is not None:
            conn.putheader("Cookie", f"{COOKIE}={b.token if cookie == 'own' else cookie}")
        data = b"" if body is None else (body if isinstance(body, bytes) else json.dumps(body).encode())
        if method == "POST":
            conn.putheader("Content-Type", kind)
            conn.putheader("Content-Length", str(len(data)))
        conn.endheaders(data or None)
        r = conn.getresponse()
        return r.status, dict(r.getheaders()), r.read()
    finally:
        conn.close()


def _post(b: Bridge, path: str, msg, **kw):
    status, _, data = _http(b, "POST", path, msg, **kw)
    return status, json.loads(data)


class Browser:
    """A page's session: its welcome, its requests and its WebSocket."""

    def __init__(self, b: Bridge, name: str = "browser"):
        self.b = b
        status, self.welcome = _post(b, "/hello", {"op": "hello", "name": name})
        assert status == 200 and self.welcome["op"] == "welcome", self.welcome
        self.sid, self.client = self.welcome["session"], self.welcome["client"]
        self.snap = None

    def ask(self, msg):
        return _post(self.b, f"/s/{self.sid}", msg)[1]

    def read(self):
        got = self.ask({"op": "snapshot"})
        assert got["op"] == "snapshot", got
        self.snap = got["snapshot"]
        return self.snap

    def set(self, pid, **args):
        return self.ask({"op": "batch", "batch": {"client": self.client, "epoch": self.snap["epoch"],
                                                  "commands": [{"verb": "set", "id": pid, **args}]}})

    def events(self, **kw):
        return connect(f"ws://{self.b.hosts[0]}/s/{self.sid}/events", origin=self.b.origins[0],
                       additional_headers={"Cookie": f"{COOKIE}={self.b.token}"}, **kw)


def _until(ws, want, wait: float = 10.0):
    """The first message on `ws` that `want` accepts, and every one before it."""
    seen = []
    end = time.monotonic() + wait
    while (left := end - time.monotonic()) > 0:
        try:
            doc = json.loads(ws.recv(timeout=left))
        except TimeoutError:
            break
        seen.append(doc)
        if want(doc):
            return doc, seen
    raise AssertionError(f"no such message in {seen[-5:]}")


def _value(rig, pid):
    with rig.held() as r:
        return r.reg[pid].base


# ---- a browser on the engine ----


def test_a_browser_says_hello_reads_the_snapshot_and_its_set_lands_with_its_event(rig, bridge):
    page = Browser(bridge)
    assert page.welcome["client"] == "browser" and page.welcome["role"] == "performer"
    assert page.welcome["proto"] == wire_client.PROTOCOL and "ask" not in page.welcome
    with rig.held():
        assert list(rig.api.clients) == ["browser"]
    s = page.read()
    assert s["client"] == "browser" and s["patch"] == "kinetic/kinetic-tunnel"
    with page.events() as ws:
        got = page.set("shape.1.bright", value=2.0)
        assert got["op"] == "reply" and got["reply"]["ok"], got
        assert got["reply"]["results"][0]["id"] == "shape.1.bright"
        assert _value(rig, "shape.1.bright") == pytest.approx(2.0)
        written, seen = _until(ws, lambda d: d.get("kind") == "written")
        assert written["by"] == "browser" and written["ids"] == ["shape.1.bright"]
        seqs = [d["seq"] for d in seen if "seq" in d and d["seq"] > s["seq"]]
        assert seqs == list(range(s["seq"] + 1, s["seq"] + 1 + len(seqs)))
        assert all(d["run"] == s["run"] for d in seen if "run" in d)


def test_a_refusal_comes_back_in_the_engines_words(rig, bridge):
    page = Browser(bridge)
    page.read()
    got = page.ask({"op": "batch", "ask": 7, "batch": {"client": page.client, "commands": [
        {"verb": "ramp", "id": "output.dim", "value": 0, "over": 16, "unit": "bars"}]}})
    assert got["ask"] == 7 and got["reply"]["ok"] is False
    assert got["reply"]["refusal"] == {
        "code": "meta", "at": 0,
        "words": "output.dim is the meta controller's, set by a person at the desk or before the "
                 "show; a performer's command may not write it"}
    assert _value(rig, "output.dim") == pytest.approx(1.0)
    got = page.ask({"op": "subscribe", "ids": "shape.1.bright"})
    assert got["op"] == "refusal" and got["refusal"]["code"] == "bad-command"
    got = page.ask({"op": "hello"})
    assert got["refusal"]["code"] == "bad-command"
    assert got["refusal"]["words"] == "no op 'hello' here: the ops are " + ", ".join(browser_bridge.OPS)


def test_the_feed_arrives_on_the_websocket_and_holds_the_newest(rig, bridge):
    page = Browser(bridge)
    page.read()
    got = page.ask({"op": "subscribe", "ids": ["shape.1.bright", "no.such.param"]})
    assert got == {"op": "subscribed", "subscribed": {"ids": ["shape.1.bright"],
                                                      "unknown": ["no.such.param"], "unwatched": []}}
    with page.events() as ws:
        feed, _ = _until(ws, lambda d: "kind" not in d)
        assert feed["ids"]["shape.1.bright"]["norm"] == pytest.approx(0.736, abs=1e-3)
        assert page.set("shape.1.bright", value=2.0)["reply"]["ok"]
        feed, _ = _until(ws, lambda d: "kind" not in d and d["ids"]["shape.1.bright"]["norm"] == pytest.approx(0.8))
        assert feed["ids"]["shape.1.bright"]["text"] == "2.00×"


def test_the_browser_never_sees_the_engines_token(rig, bridge):
    token = wire_client.discovery(rig.dir)["token"].encode()
    page = Browser(bridge)
    bodies = [json.dumps(page.welcome).encode(), json.dumps(page.read()).encode(),
              json.dumps(page.ask({"op": "describe"})).encode()]
    for path in ("/", "/page.js"):
        status, _, data = _http(bridge, "GET", path, origin=None)
        assert status == 200
        bodies.append(data)
    status, refused = _post(bridge, "/hello", {"op": "hello", "role": "plugin"})
    bodies.append(json.dumps(refused).encode())
    assert not [b for b in bodies if token in b]


def test_a_role_other_than_the_bridges_is_refused_and_bye_ends_the_session(rig, bridge):
    status, got = _post(bridge, "/hello", {"op": "hello", "role": "panel"})
    assert status == 403 and got["refusal"] == {"code": "role",
                                                 "words": "this bridge says hello as performer, not 'panel'"}
    page = Browser(bridge)
    with rig.held():
        assert list(rig.api.clients) == ["browser"]
    assert page.ask({"op": "bye"}) == {"op": "bye"}
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline and rig.api.clients:
        time.sleep(0.01)
    assert rig.api.clients == {}
    status, got = _post(bridge, f"/s/{page.sid}", {"op": "snapshot"})
    assert status == 404 and got["refusal"]["code"] == "no-session"


def test_a_session_with_no_websocket_ends_once_idle(rig):
    with Bridge(rig.dir, idle=0.3).start() as b:
        Browser(b)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and rig.api.clients:
            time.sleep(0.02)
        assert rig.api.clients == {}


def test_the_bridge_refuses_when_no_engine_serves(tmp_path):
    with pytest.raises(wire_client.EngineError) as e:
        Bridge(tmp_path)
    assert e.value.code == "no-engine"


# ---- who may use it ----


def test_the_printed_address_sets_the_cookie_and_leaves_the_address_bar(bridge):
    assert bridge.url == f"http://127.0.0.1:{bridge.port}/?token={bridge.token}"
    status, headers, _ = _http(bridge, "GET", f"/?token={bridge.token}", origin=None, cookie=None)
    assert status == 303 and headers["Location"] == "/"
    assert headers["Set-Cookie"] == f"{COOKIE}={bridge.token}; HttpOnly; SameSite=Strict; Path=/"
    status, headers, page = _http(bridge, "GET", "/", origin=None)
    assert status == 200 and b'<script src="/page.js">' in page
    assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
    assert headers["Referrer-Policy"] == "no-referrer"
    for path in (f"/?token={'x' * 32}", "/", "/page.js"):
        status, _, data = _http(bridge, "GET", path, origin=None, cookie=None)
        assert status == 403 and json.loads(data)["refusal"]["code"] == "token"


def test_a_page_elsewhere_or_a_rebound_host_cannot_drive_the_engine(rig, bridge):
    hello = {"op": "hello"}
    cases = [
        ({"origin": "http://evil.example"}, 403, "origin"),          # another page in the same browser
        ({"origin": f"http://127.0.0.1:{bridge.port + 1}"}, 403, "origin"),   # another port on this machine
        ({"origin": None}, 403, "origin"),
        ({"host": f"evil.example:{bridge.port}",                     # DNS rebinding to 127.0.0.1
          "origin": f"http://evil.example:{bridge.port}"}, 403, "host"),
        ({"cookie": None}, 403, "token"),
        ({"cookie": "x" * 32}, 403, "token"),
        ({"kind": "text/plain"}, 415, "bad-command"),               # a form, or a fetch with no preflight
    ]
    for kw, status, code in cases:
        got_status, got = _post(bridge, "/hello", hello, **kw)
        assert (got_status, got["refusal"]["code"]) == (status, code), kw
    assert rig.api.clients == {}
    page = Browser(bridge)
    for kw, code in (({"origin": "http://evil.example"}, "origin"), ({"cookie": None}, "token"),
                     ({"host": f"evil.example:{bridge.port}"}, "host")):
        got_status, got = _post(bridge, f"/s/{page.sid}", {"op": "snapshot"}, **kw)
        assert got_status == 403 and got["refusal"]["code"] == code
    with pytest.raises(InvalidStatus) as e:
        connect(f"ws://{bridge.hosts[0]}/s/{page.sid}/events", origin="http://evil.example",
                additional_headers={"Cookie": f"{COOKIE}={bridge.token}"})
    assert e.value.response.status_code == 403
    with pytest.raises(InvalidStatus) as e:
        connect(f"ws://{bridge.hosts[0]}/s/{page.sid}/events", origin=bridge.origins[0])
    assert e.value.response.status_code == 403


def test_the_bridge_listens_on_loopback_alone(bridge):
    assert bridge.httpd.server_address[0] == "127.0.0.1"


# ---- a slow browser ----


def test_a_slow_websocket_reader_holds_up_neither_the_engine_nor_another_browser(rig):
    """A page that stops reading its WebSocket: its feed keeps only the
    newest, its events are dropped past the bound and a gap said, and the
    engine's frame, another page's set and its event go on as before."""
    with Bridge(rig.dir, event_max=16, sndbuf=4096).start() as b, contextlib.ExitStack() as stack:
        slow, fast = Browser(b, "slow"), Browser(b, "fast")
        slow_snap = slow.read()
        fast.read()
        ids = ["shape.1.speed", "shape.1.bright", *[row[0] for row in slow_snap["values"]["rows"]][:38]]
        assert slow.ask({"op": "subscribe", "ids": ids})["op"] == "subscribed"
        sock = socket.create_connection(("127.0.0.1", b.port))
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
        stalled = stack.enter_context(connect(
            f"ws://{b.hosts[0]}/s/{slow.sid}/events", sock=sock, origin=b.origins[0],
            additional_headers={"Cookie": f"{COOKIE}={b.token}"}, max_queue=1, close_timeout=0.1))
        held = b.sessions[slow.sid]
        before = sorted(rig.frames(60, lambda _h: rig.costs[-60:]))
        with fast.events(max_queue=None) as ws:
            assert fast.ask({"op": "batch", "batch": {"client": fast.client, "commands": [
                {"verb": "ramp", "id": "shape.1.speed", "value": 0.1, "over": 60}]}})["reply"]["ok"]
            most = 0
            for i in range(10):                 # the ramp says something every frame meanwhile
                got = fast.set("shape.1.bright", value=1.0 + (i % 2))
                assert got["reply"]["ok"], got
                _until(ws, lambda d: d.get("kind") == "written" and d.get("by") == "fast", wait=5)
                with held.cond:
                    most = max(most, len(held.events))
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline and not held.gaps:
                with held.cond:
                    most = max(most, len(held.events))
                time.sleep(0.005)
            during = sorted(rig.frames(60, lambda _h: rig.costs[-60:]))
            assert fast.ask({"op": "batch", "batch": {"client": fast.client, "commands": [
                {"verb": "cancel", "id": "shape.1.speed"}]}})["reply"]["ok"]
        assert most <= 17 and held.gaps > 0
        assert during[30] < before[30] + 1.0, (before, during)     # the median frame, ms
        assert not rig.errors
        gap, _ = _until(stalled, lambda d: d.get("kind") == "gap")
        assert gap["run"] == slow_snap["run"] and gap["seq"] > slow_snap["seq"]
        _until(stalled, lambda d: "kind" not in d)


# ---- what it imports ----


def test_importing_the_bridge_imports_nothing_of_the_engines():
    script = ("import sys, hyperspace.browser.bridge as b\n"
              "print(sorted(m for m in sys.modules if m.split('.')[0] == 'hyperspace'), "
              "'websockets' in sys.modules, b.wire.Engine.__module__)")
    out = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, check=False,
                         cwd=str(Path(__file__).parents[2]), timeout=60)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == ("['hyperspace', 'hyperspace.browser', 'hyperspace.browser.bridge'] "
                                  "False hyperspace_wire_client")
