"""ZeroMQ: the engine's sockets, read and written on the frame thread, and a Python client.

Sockets:

- ROUTER (engine) / DEALER (client): hello, subscribe, batch and their replies.
  The engine reads with NOBLOCK, at most `wire.MAX_MESSAGES` a frame.
  ROUTER_MANDATORY makes a reply to a peer whose queue is full fail at once
  instead of vanishing, so it is counted.
- PUB / SUB for events: one send reaches every client; a high SNDHWM so a
  slow client still gets them in order, and a gap in `seq` once it falls
  further behind than that.
- PUB / SUB for the fast feed: each message is topic-prefixed with the
  session id, so PUB filters per client and a client gets only its own ids.
  The client's SUB sets CONFLATE: its queue holds only the newest feed.

libzmq does its socket I/O on its own I/O thread in C. The engine itself
starts no thread.
"""

from __future__ import annotations

import random
import time
from pathlib import Path

import zmq

import wire

EVENT_HWM = 10_000
FEED_HWM = 4
EVENT_TOPIC = b"E"


class ZmqServer:
    def __init__(self, kind: str, rundir: Path):
        self.ctx = zmq.Context(io_threads=1)
        self.router = self.ctx.socket(zmq.ROUTER)
        self.router.setsockopt(zmq.ROUTER_MANDATORY, 1)
        self.router.setsockopt(zmq.LINGER, 0)
        self.events = self.ctx.socket(zmq.PUB)
        self.events.setsockopt(zmq.SNDHWM, EVENT_HWM)
        self.events.setsockopt(zmq.LINGER, 0)
        self.feed = self.ctx.socket(zmq.PUB)
        self.feed.setsockopt(zmq.SNDHWM, FEED_HWM)
        self.feed.setsockopt(zmq.LINGER, 0)
        self.addr = {}
        for name, sock in (("cmd", self.router), ("events", self.events), ("feed", self.feed)):
            if kind == "ipc":
                addr = f"ipc://{rundir / name}.sock"
                sock.bind(addr)
            else:
                port = sock.bind_to_random_port("tcp://127.0.0.1")
                addr = f"tcp://127.0.0.1:{port}"
            self.addr[name] = addr
        self.reply_drops = 0
        self.sent_feeds = 0
        self.sent_events = 0

    def endpoint(self) -> dict:
        return {"transport": "zmq", **self.addr}

    def drain(self, limit: int, block_s: float = 0.0) -> list:
        out = []
        if block_s and not self.router.poll(int(block_s * 1000)):
            return out
        while len(out) < limit and self.router.getsockopt(zmq.EVENTS) & zmq.POLLIN:
            try:
                ident, data = self.router.recv_multipart(zmq.NOBLOCK)
            except zmq.Again:
                break
            out.append((ident, data, ident))
        return out

    def accept(self, handle, session: str):
        return handle

    def reply(self, handle, data: bytes) -> None:
        try:
            self.router.send_multipart([handle, data], zmq.NOBLOCK)
        except zmq.ZMQError:          # EAGAIN (peer's queue full) or EHOSTUNREACH (gone)
            self.reply_drops += 1

    def forget(self, session: str) -> None:
        pass

    def send_events(self, events: list[bytes]) -> None:
        for data in events:
            self.events.send(EVENT_TOPIC + data, zmq.NOBLOCK)
            self.sent_events += 1

    def send_feed(self, session: str, data: bytes) -> None:
        self.feed.send(session.encode() + data, zmq.NOBLOCK)
        self.sent_feeds += 1

    def stats(self) -> dict:
        return {"reply_drops": self.reply_drops, "sent_feeds": self.sent_feeds,
                "sent_events": self.sent_events, "io_threads": 1}

    def close(self) -> None:
        self.ctx.destroy(linger=0)


class ZmqClient:
    """A minimal client: hello, subscribe, batches, events and the feed, on one thread."""

    def __init__(self, disc: dict, token: str | None = None):
        self.ctx = zmq.Context()
        self.disc = disc
        self.dealer = self.ctx.socket(zmq.DEALER)
        self.dealer.setsockopt(zmq.LINGER, 0)
        self.dealer.connect(disc["cmd"])
        self.token = disc["token"] if token is None else token
        self.session = None
        self.ev = self.fd = None

    def call(self, msg: dict, timeout_s: float = 5.0) -> dict:
        self.dealer.send(wire.encode(msg))
        if not self.dealer.poll(int(timeout_s * 1000)):
            raise TimeoutError(msg.get("op"))
        return wire.decode(self.dealer.recv())

    def hello(self, role: str = "panel") -> dict:
        r = self.call({"op": "hello", "proto": wire.PROTO, "token": self.token, "role": role})
        if r.get("op") == "welcome":
            self.session = r["session"]
        return r

    def subscribe(self, ids: list[str]) -> None:
        self.ev = self.ctx.socket(zmq.SUB)
        self.ev.setsockopt(zmq.RCVHWM, EVENT_HWM)
        self.ev.connect(self.disc["events"])
        self.ev.setsockopt(zmq.SUBSCRIBE, EVENT_TOPIC)
        self.fd = self.ctx.socket(zmq.SUB)
        self.fd.setsockopt(zmq.CONFLATE, 1)
        self.fd.connect(self.disc["feed"])
        self.fd.setsockopt(zmq.SUBSCRIBE, self.session.encode())
        self.call({"op": "subscribe", "id": 0, "ids": ids})

    def run_load(self, rate: float, end_ns: int, stall_ns: int | None, rec) -> None:
        poller = zmq.Poller()
        for s in (self.dealer, self.ev, self.fd):
            poller.register(s, zmq.POLLIN)
        cut = len(self.session)
        period_ns = int(1e9 / rate) if rate else None
        next_ns = time.monotonic_ns()
        bid = 0
        rng = random.Random()
        sent: dict[int, int] = {}
        while (now := time.monotonic_ns()) < end_ns:
            if stall_ns is not None and now >= stall_ns:
                time.sleep((end_ns - now) / 1e9)
                break
            wait_ns = min(end_ns - now, (next_ns - now) if period_ns else end_ns - now)
            ready = dict(poller.poll(max(0, wait_ns // 1_000_000)))
            if self.fd in ready:
                while True:
                    try:
                        data = self.fd.recv(zmq.NOBLOCK)
                    except zmq.Again:
                        break
                    rec.feed(time.monotonic_ns(), wire.decode(data[cut:]))
            if self.ev in ready:
                while True:
                    try:
                        data = self.ev.recv(zmq.NOBLOCK)
                    except zmq.Again:
                        break
                    rec.event(wire.decode(data[len(EVENT_TOPIC):]))
            if self.dealer in ready:
                while True:
                    try:
                        data = self.dealer.recv(zmq.NOBLOCK)
                    except zmq.Again:
                        break
                    r = wire.decode(data)
                    t = sent.pop(r.get("id"), None)
                    if t is not None:
                        rec.rtt(time.monotonic_ns() - t)
            if period_ns and time.monotonic_ns() >= next_ns:
                bid += 1
                sent[bid] = time.monotonic_ns()
                self.dealer.send(wire.encode(rec.batch(bid)))
                next_ns = max(next_ns, time.monotonic_ns()) + int(rng.expovariate(1.0) * period_ns)

    def run_echo(self, n: int, rec) -> None:
        for bid in range(1, n + 1):
            msg = wire.encode(rec.batch(bid))
            t = time.monotonic_ns()
            self.dealer.send(msg)
            r = wire.decode(self.dealer.recv())
            rec.rtt(time.monotonic_ns() - t)
            assert r.get("id") == bid, r

    def close(self) -> None:
        self.ctx.destroy(linger=0)
