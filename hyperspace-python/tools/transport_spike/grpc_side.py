"""gRPC: the engine's server, and a Python client.

grpcio's server runs every RPC on a worker thread from a pool, so the frame
thread cannot read the sockets itself. The workers and the frame meet at
queues:

- `Call` (hello, subscribe, batch) puts the request in an inbox and waits
  on a slot; the frame drains the inbox, at most `wire.MAX_MESSAGES` a frame,
  and fills the slot.
- `Events` streams from a per-session deque (bounded: when it overflows the
  oldest go and the client sees a gap in `seq`).
- `Feed` streams from a per-session slot that holds only the newest feed.

Each open stream holds a worker thread for its whole life, so the pool must
have at least two workers per client plus room for calls.
"""

from __future__ import annotations

import collections
import queue
import random
import subprocess
import sys
import tempfile
import threading
import time
from concurrent import futures
from pathlib import Path

import grpc

import wire

HERE = Path(__file__).resolve().parent
EVENT_MAX = 10_000
WORKERS = 64


def _generated():
    """Import the stubs generated from control.proto, generating them if missing."""
    out = Path(tempfile.gettempdir()) / "hyperspace-transport-spike-gen"
    proto = HERE / "control.proto"
    stamp = out / "control.proto"
    if not stamp.exists() or stamp.read_bytes() != proto.read_bytes():
        out.mkdir(parents=True, exist_ok=True)
        subprocess.run([sys.executable, "-m", "grpc_tools.protoc", f"-I{HERE}",
                        f"--python_out={out}", f"--grpc_python_out={out}", str(proto)], check=True)
        stamp.write_bytes(proto.read_bytes())
    if str(out) not in sys.path:
        sys.path.insert(0, str(out))
    import control_pb2
    import control_pb2_grpc
    return control_pb2, control_pb2_grpc


pb, pb_grpc = _generated()


class _Slot:
    __slots__ = ("done", "data")

    def __init__(self):
        self.done = threading.Event()
        self.data = b""


class _EventQ:
    def __init__(self):
        self.q: collections.deque[bytes] = collections.deque(maxlen=EVENT_MAX)
        self.cond = threading.Condition()


class _FeedSlot:
    def __init__(self):
        self.latest: bytes | None = None
        self.cond = threading.Condition()


def _session(context) -> str | None:
    for k, v in context.invocation_metadata():
        if k == "x-session":
            return v
    return None


class _Servicer(pb_grpc.ControlServicer):
    def __init__(self, srv: "GrpcServer"):
        self.srv = srv

    def Call(self, request, context):
        slot = _Slot()
        self.srv.inbox.put((_session(context), request.body, slot))
        if not slot.done.wait(5.0):
            context.abort(grpc.StatusCode.DEADLINE_EXCEEDED, "the engine did not answer")
        return pb.Msg(body=slot.data)

    def _stream(self, context, table, make, take):
        session = _session(context)
        if session not in self.srv.sessions:
            context.abort(grpc.StatusCode.PERMISSION_DENIED, "say hello first")
        box = make()
        table[session] = box

        def wake():
            with box.cond:
                box.cond.notify()
        context.add_callback(wake)
        try:
            while context.is_active():
                with box.cond:
                    while context.is_active() and not take(box, peek=True):
                        box.cond.wait(0.5)
                    items = take(box, peek=False)
                for data in items:
                    yield pb.Msg(body=data)
        finally:
            if table.get(session) is box:
                del table[session]

    def Events(self, request, context):
        def take(box, peek):
            if peek:
                return bool(box.q)
            items = list(box.q)
            box.q.clear()
            return items
        yield from self._stream(context, self.srv.event_qs, _EventQ, take)

    def Feed(self, request, context):
        def take(box, peek):
            if peek:
                return box.latest is not None
            data, box.latest = box.latest, None
            return [data] if data is not None else []
        yield from self._stream(context, self.srv.feed_slots, _FeedSlot, take)


class GrpcServer:
    def __init__(self, kind: str, rundir: Path):
        self.inbox: queue.SimpleQueue = queue.SimpleQueue()
        self.sessions: set[str] = set()
        self.event_qs: dict[str, _EventQ] = {}
        self.feed_slots: dict[str, _FeedSlot] = {}
        self.server = grpc.server(futures.ThreadPoolExecutor(max_workers=WORKERS))
        pb_grpc.add_ControlServicer_to_server(_Servicer(self), self.server)
        if kind == "ipc":
            self.target = f"unix://{rundir / 'control.sock'}"
            self.server.add_insecure_port(self.target)
        else:
            port = self.server.add_insecure_port("127.0.0.1:0")
            self.target = f"127.0.0.1:{port}"
        self.server.start()
        self.sent_feeds = 0
        self.sent_events = 0
        self.event_overflow = 0
        self.feed_overwritten = 0

    def endpoint(self) -> dict:
        return {"transport": "grpc", "target": self.target}

    def drain(self, limit: int, block_s: float = 0.0) -> list:
        out = []
        try:
            if block_s:
                out.append(self.inbox.get(timeout=block_s))
            while len(out) < limit:
                out.append(self.inbox.get_nowait())
        except queue.Empty:
            pass
        return out

    def accept(self, handle, session: str):
        self.sessions.add(session)
        return session

    def reply(self, handle, data: bytes) -> None:
        handle.data = data
        handle.done.set()

    def forget(self, session: str) -> None:
        self.sessions.discard(session)

    def send_events(self, events: list[bytes]) -> None:
        for box in list(self.event_qs.values()):
            with box.cond:
                over = len(box.q) + len(events) - EVENT_MAX
                if over > 0:
                    self.event_overflow += over
                box.q.extend(events)
                box.cond.notify()
        self.sent_events += len(events)

    def send_feed(self, session: str, data: bytes) -> None:
        box = self.feed_slots.get(session)
        if box is None:
            return
        with box.cond:
            if box.latest is not None:
                self.feed_overwritten += 1
            box.latest = data
            box.cond.notify()
        self.sent_feeds += 1

    def stats(self) -> dict:
        return {"sent_feeds": self.sent_feeds, "sent_events": self.sent_events, "workers": WORKERS,
                "event_overflow": self.event_overflow, "feed_overwritten": self.feed_overwritten}

    def close(self) -> None:
        self.server.stop(grace=None)


class GrpcClient:
    """A minimal client. The two streams each need a thread: grpcio's sync iterators block."""

    def __init__(self, disc: dict, token: str | None = None):
        self.channel = grpc.insecure_channel(disc["target"])
        self.stub = pb_grpc.ControlStub(self.channel)
        self.token = disc["token"] if token is None else token
        self.session = None
        self.meta = ()
        self.stalled = threading.Event()
        self.threads: list[threading.Thread] = []

    def call(self, msg: dict, timeout_s: float = 5.0) -> dict:
        return wire.decode(self.stub.Call(pb.Msg(body=wire.encode(msg)), metadata=self.meta,
                                          timeout=timeout_s, wait_for_ready=True).body)

    def hello(self, role: str = "panel") -> dict:
        r = self.call({"op": "hello", "proto": wire.PROTO, "token": self.token, "role": role})
        if r.get("op") == "welcome":
            self.session = r["session"]
            self.meta = (("x-session", self.session),)
        return r

    def subscribe(self, ids: list[str]) -> None:
        self.call({"op": "subscribe", "id": 0, "ids": ids})

    def _consume(self, stream, on_msg):
        try:
            for m in stream:
                if self.stalled.is_set():
                    time.sleep(3600)
                on_msg(wire.decode(m.body))
        except grpc.RpcError:
            pass

    def run_load(self, rate: float, end_ns: int, stall_ns: int | None, rec) -> None:
        self.ev_stream = self.stub.Events(pb.Msg(), metadata=self.meta)
        self.fd_stream = self.stub.Feed(pb.Msg(), metadata=self.meta)
        for stream, cb in ((self.ev_stream, rec.event),
                           (self.fd_stream, lambda m: rec.feed(time.monotonic_ns(), m))):
            t = threading.Thread(target=self._consume, args=(stream, cb), daemon=True)
            t.start()
            self.threads.append(t)
        period_ns = int(1e9 / rate) if rate else None
        next_ns = time.monotonic_ns()
        bid = 0
        rng = random.Random()
        while (now := time.monotonic_ns()) < end_ns:
            if stall_ns is not None and now >= stall_ns:
                self.stalled.set()
                time.sleep((end_ns - now) / 1e9)
                break
            if not period_ns:
                time.sleep(min(0.1, (end_ns - now) / 1e9))
                continue
            if now < next_ns:
                time.sleep((next_ns - now) / 1e9)
            bid += 1
            t = time.monotonic_ns()
            self.call(rec.batch(bid))
            rec.rtt(time.monotonic_ns() - t)
            next_ns = max(next_ns, time.monotonic_ns()) + int(rng.expovariate(1.0) * period_ns)

    def run_echo(self, n: int, rec) -> None:
        for bid in range(1, n + 1):
            t = time.monotonic_ns()
            r = self.call(rec.batch(bid))
            rec.rtt(time.monotonic_ns() - t)
            assert r.get("id") == bid, r

    def close(self) -> None:
        for s in ("ev_stream", "fd_stream"):
            if hasattr(self, s):
                getattr(self, s).cancel()
        self.channel.close()
