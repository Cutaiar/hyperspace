"""A stub engine: a 60 Hz frame that serves the protocol through one transport.

The frame thread does everything the engine does: a fixed amount of
pure-Python work standing in for the render, then the boundary (drain
commands capped per frame, land them, reply, publish events, publish each
session's feed). The transport object only moves bytes; whether it needs
threads of its own is the transport's business and is measured, not hidden.

With `hz == 0` the engine has no frame: it blocks on the transport and
answers each batch at once, which measures the transport's own round trip.
"""

from __future__ import annotations

import json
import math
import os
import resource
import signal
import sys
import threading
import time
from pathlib import Path

import wire

try:
    import psutil
except ImportError:  # the measures that need it are left out
    psutil = None


def _calibrate(work_ms: float) -> int:
    """Loop iterations that take `work_ms` on this machine with nothing else running."""
    n = 200_000
    while True:
        t = time.perf_counter()
        _work(n)
        dt = time.perf_counter() - t
        if dt > 0.05:
            return max(1, int(n * work_ms / 1000.0 / dt))
        n *= 2


def _work(n: int) -> float:
    x = 0.0
    for i in range(n):
        x += i * 0.5
    return x


def _rss() -> int:
    if psutil is not None:
        return psutil.Process().memory_info().rss
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak if sys.platform == "darwin" else peak * 1024


def _threads() -> int:
    if psutil is not None:
        return psutil.Process().num_threads()
    return threading.active_count()


class Engine:
    def __init__(self, server, token: str):
        self.server = server
        self.token = token
        self.sessions: dict[object, str] = {}        # transport key -> session id
        self.subs: dict[str, list[str]] = {}          # session id -> subscribed ids
        self.ids = wire.feed_ids()
        self.values = {pid: 0.0 for pid in self.ids}
        self.serial = 0
        self.event_seq = 0
        self.refusals = 0
        self.io_s = 0.0
        self.codec_s = 0.0

    def _io(self, fn, *a):
        t = time.perf_counter()
        r = fn(*a)
        self.io_s += time.perf_counter() - t
        return r

    def _enc(self, msg: dict) -> bytes:
        t = time.perf_counter()
        b = wire.encode(msg)
        self.codec_s += time.perf_counter() - t
        return b

    def serve(self, block_s: float = 0.0) -> list[bytes]:
        """Drain at most `wire.MAX_MESSAGES`, land each, and reply. Returns encoded events."""
        events: list[bytes] = []
        for key, data, handle in self._io(self.server.drain, wire.MAX_MESSAGES, block_s):
            t = time.perf_counter()
            msg = wire.decode(data)
            self.codec_s += time.perf_counter() - t
            op = msg.get("op")
            if op == "hello":
                words = wire.check_hello(msg, self.token)
                if words:
                    self.refusals += 1
                    self._io(self.server.reply, handle, self._enc({"op": "refusal", "words": words}))
                    continue
                session = wire.new_token()
                self.sessions[self._io(self.server.accept, handle, session)] = session
                welcome = {"op": "welcome", "proto": wire.PROTO, "session": session}
                self._io(self.server.reply, handle, self._enc(welcome))
                continue
            session = self.sessions.get(key)
            if session is None:
                self.refusals += 1
                self._io(self.server.reply, handle, self._enc({"op": "refusal", "words": "say hello first"}))
                continue
            if op == "subscribe":
                self.subs[session] = [pid for pid in msg.get("ids", []) if pid in self.values]
                self._io(self.server.reply, handle, self._enc({"op": "reply", "id": msg.get("id"), "ok": True}))
            elif op == "batch":
                cmds = msg.get("cmds", [])
                bad = [c for c in cmds if c.get("pid") not in self.values]
                if bad:
                    reply = {"op": "reply", "id": msg.get("id"), "ok": False,
                             "words": f"no such param {bad[0].get('pid')}"}
                else:
                    for c in cmds:
                        self.values[c["pid"]] = float(c["value"])
                    self.serial += 1
                    reply = {"op": "reply", "id": msg.get("id"), "ok": True, "serial": self.serial}
                    self.event_seq += 1
                    events.append(self._enc({"op": "event", "seq": self.event_seq, "kind": "base",
                                             "ids": [c["pid"] for c in cmds], "by": session[:8]}))
                self._io(self.server.reply, handle, self._enc(reply))
            elif op == "bye":
                self.subs.pop(session, None)
                self.sessions.pop(key, None)
                self._io(self.server.forget, session)
        return events

    def publish(self, events: list[bytes], frame: int) -> None:
        if events:
            self._io(self.server.send_events, events)
        now = time.monotonic_ns()
        for session, ids in self.subs.items():
            if not ids:
                continue
            msg = {"op": "feed", "frame": frame, "t_ns": now, "ids": ids,
                   "v": [self.values[pid] for pid in ids]}
            self._io(self.server.send_feed, session, self._enc(msg))

    def animate(self, frame: int) -> None:
        for i, pid in enumerate(self.ids):
            self.values[pid] = round(math.sin(frame * 0.05 + i), 6)


def run(server, token: str, hz: float, t0_ns: int, seconds: float, work_ms: float, out: Path) -> None:
    """Serve until `t0_ns + seconds`, or SIGINT, then write what was measured to `out`."""
    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    engine = Engine(server, token)
    iters = _calibrate(work_ms) if (hz and work_ms) else 0
    frames: list[list[float]] = []   # t_ns, lateness_ms, work_ms, boundary_ms, io_ms, codec_ms
    mem: list[list[float]] = []      # t_ns, rss bytes, threads
    end_ns = t0_ns + int(seconds * 1e9)
    cpu0, thr0 = time.process_time(), time.thread_time()
    next_mem = 0
    frame = 0
    if hz:
        period = 1.0 / hz
        deadline = time.monotonic()
        while time.monotonic_ns() < end_ns and not stop.is_set():
            now = time.monotonic()
            if now < deadline:
                time.sleep(deadline - now)
            start = time.monotonic()
            late = (start - deadline) * 1000.0
            deadline += period
            if deadline < start - period:      # fell more than a frame behind: resync
                deadline = start + period
            w0 = time.perf_counter()
            _work(iters)
            engine.animate(frame)
            w1 = time.perf_counter()
            engine.io_s = engine.codec_s = 0.0
            events = engine.serve()
            engine.publish(events, frame)
            b1 = time.perf_counter()
            t_ns = time.monotonic_ns()
            frames.append([t_ns, round(late, 4), round((w1 - w0) * 1e3, 4), round((b1 - w1) * 1e3, 4),
                           round(engine.io_s * 1e3, 4), round(engine.codec_s * 1e3, 4)])
            if t_ns >= next_mem:
                mem.append([t_ns, _rss(), _threads()])
                next_mem = t_ns + 500_000_000
            frame += 1
    else:
        while time.monotonic_ns() < end_ns and not stop.is_set():
            events = engine.serve(block_s=0.1)
            if events:
                engine.publish(events, frame)
            t_ns = time.monotonic_ns()
            if t_ns >= next_mem:
                mem.append([t_ns, _rss(), _threads()])
                next_mem = t_ns + 500_000_000
    cpu1, thr1 = time.process_time(), time.thread_time()
    mem.append([time.monotonic_ns(), _rss(), _threads()])
    result = {
        "hz": hz, "work_ms": work_ms, "work_iters": iters, "frames": frames, "mem": mem,
        "cpu_process_s": cpu1 - cpu0, "cpu_frame_thread_s": thr1 - thr0,
        "refusals": engine.refusals, "batches": engine.serial, "server": server.stats(),
        "gil": getattr(sys, "_is_gil_enabled", lambda: True)(),
        "python": sys.version.split()[0], "pid": os.getpid(),
    }
    server.close()
    out.write_text(json.dumps(result))
