#!/usr/bin/env python3
"""Candidate transports for live input into the engine, under one mixed load.

A producer process sends four streams at once (two camera-sized pictures at 30 Hz,
audio blocks, button events) to a consumer process standing for the engine: a
60 Hz loop that burns ``--load`` ms of pure Python a frame. Per transport and
stream it reports delay from send to the consumer's hands (payload copied out),
messages lost, and each process's CPU.

    uv run --with eclipse-zenoh --with iceoryx2 python tools/transport_bench.py

``--take thread`` receives as messages arrive; ``--take frame`` receives once a
frame on the loop's thread and reports what that costs the frame. ``--link tcp``
carries everything over 127.0.0.1 with no shared memory, standing for two
machines; shape loopback with ``tc`` to stand for a slower link. A transport
whose library is not installed is skipped. ``--json`` writes the rows.

Pictures have a short queue, and each transport sheds what does not fit in its
own way: ZeroMQ refuses the newest, iceoryx2 overwrites the oldest. So on a full
link their pictures' delays do not compare. A picture whose shared slot was
written again before it was copied out counts as lost.

Transports: ``zmq`` (one socket a stream), ``zmq-one`` (one socket for all),
``zmq-shm`` (pictures through a shared ring, headers on ZeroMQ), ``zenoh``,
``zenoh-shm``, ``iceoryx2``."""

from __future__ import annotations

import argparse
import ctypes
import json
import multiprocessing as mp
import struct
import sys
import tempfile
import threading
import time
from collections import deque
from dataclasses import dataclass
from multiprocessing import shared_memory
from pathlib import Path

import numpy as np


@dataclass(frozen=True)
class Stream:
    name: str
    bytes: int
    hz: float
    keep_all: bool     # every message in order; False: a short queue, shed as the transport sheds

    @property
    def depth(self) -> int:
        return 256 if self.keep_all else 2


STREAMS = (
    Stream("depth", 640 * 480 * 2, 30.0, False),
    Stream("color", 640 * 480 * 3, 30.0, False),
    Stream("audio", 18 * 128 * 4, 375.0, True),
    Stream("event", 32, 100.0, True),
)
HEAD = struct.Struct("<BQQ")      # stream, sequence, monotonic ns at send
STAMP = struct.Struct("<Q")       # what a shared slot holds: its frame's sequence + 1, 0 while written
SLOTS = 4                         # a shared ring's slots
FPS = 60.0
TRANSPORTS = ("zmq", "zmq-one", "zmq-shm", "zenoh", "zenoh-shm", "iceoryx2")
LOCAL_ONLY = ("zmq-shm", "zenoh-shm", "iceoryx2")
PORT = 47610


# ---- the transports: `send` returns False when the message was not taken;
# `take` hands every waiting message to `got` as a buffer, and `wait` blocks
# until one may be there

class Zmq:
    def __init__(self, role: str, where: str, link: str, one: bool = False, shm: bool = False):
        import zmq

        self.zmq, self.one, self.shm = zmq, one, shm
        self.ctx = zmq.Context(io_threads=1)
        self.socks = []
        for i in range(1 if one else len(STREAMS)):
            s = self.ctx.socket(zmq.PUSH if role == "send" else zmq.PULL)
            keep = one or STREAMS[i].keep_all
            s.setsockopt(zmq.SNDHWM if role == "send" else zmq.RCVHWM, 256 if keep else 2)
            s.setsockopt(zmq.LINGER, 0)
            end = f"tcp://127.0.0.1:{PORT + i}" if link == "tcp" else f"ipc://{where}/z{i}"
            (s.connect if role == "send" else s.bind)(end)
            self.socks.append(s)
        self.poller = zmq.Poller()
        if role == "take":
            for s in self.socks:
                self.poller.register(s, zmq.POLLIN)
        self.rings: dict[int, shared_memory.SharedMemory] = {}
        if shm:
            for i, st in enumerate(STREAMS):
                if not st.keep_all:
                    name = f"{Path(where).name}_{i}"
                    self.rings[i] = (shared_memory.SharedMemory(name, create=True, size=SLOTS * (STAMP.size + st.bytes))
                                     if role == "take" else shared_memory.SharedMemory(name))
        self.role = role

    def send(self, i: int, seq: int, body: np.ndarray) -> bool:
        s = self.socks[0 if self.one else i]
        head = HEAD.pack(i, seq, time.monotonic_ns())
        if i in self.rings:
            n = STREAMS[i].bytes
            ring, at = self.rings[i].buf, (seq % SLOTS) * (STAMP.size + n)
            STAMP.pack_into(ring, at, 0)
            ring[at + STAMP.size:at + STAMP.size + n] = body
            STAMP.pack_into(ring, at, seq + 1)
            msg = head
        else:
            msg = head + body.tobytes()
        try:
            s.send(msg, flags=self.zmq.NOBLOCK, copy=len(msg) < 65536)
        except self.zmq.Again:
            return False
        return True

    def wait(self) -> None:
        self.poller.poll(20)

    def take(self, got) -> None:
        for s in self.socks:
            for _ in range(512):
                try:
                    frame = s.recv(flags=self.zmq.NOBLOCK, copy=False)
                except self.zmq.Again:
                    break
                buf = frame.buffer
                i, seq, t = HEAD.unpack_from(buf)
                if i in self.rings:
                    n = STREAMS[i].bytes
                    ring, at = self.rings[i].buf, (seq % SLOTS) * (STAMP.size + n)
                    got(i, seq, t, ring[at + STAMP.size:at + STAMP.size + n],
                        lambda ring=ring, at=at, seq=seq: STAMP.unpack_from(ring, at)[0] == seq + 1)
                else:
                    got(i, seq, t, buf[HEAD.size:])

    def close(self) -> None:
        for s in self.socks:
            s.close(0)
        self.ctx.term()
        for r in self.rings.values():
            r.close()
            if self.role == "take":
                r.unlink()


class Zenoh:
    def __init__(self, role: str, where: str, link: str, shm: bool = False):
        import zenoh

        self.z, self.shm = zenoh, shm
        end = f"tcp/127.0.0.1:{PORT + 20}" if link == "tcp" else f"unixsock-stream/{where}/zenoh"
        conf = zenoh.Config()
        conf.insert_json5("mode", '"peer"')
        conf.insert_json5("scouting/multicast/enabled", "false")
        conf.insert_json5("listen/endpoints" if role == "take" else "connect/endpoints", json.dumps([end]))
        if role == "send":
            conf.insert_json5("listen/endpoints", "[]")
        conf.insert_json5("transport/shared_memory/enabled", "true" if shm else "false")
        self.session = zenoh.open(conf)
        self.woke = threading.Event()
        self.pubs, self.boxes = [], []
        self.provider = None
        if role == "send":
            if shm:
                self.provider = zenoh.shm.ShmProvider.default_backend(64 * 1024 * 1024)
            priority = {"depth": zenoh.Priority.DATA, "color": zenoh.Priority.DATA_LOW,
                        "audio": zenoh.Priority.INTERACTIVE_HIGH, "event": zenoh.Priority.REAL_TIME}
            for st in STREAMS:
                self.pubs.append(self.session.declare_publisher(
                    f"bench/{st.name}", priority=priority[st.name], express=True,
                    congestion_control=(zenoh.CongestionControl.BLOCK if st.keep_all
                                        else zenoh.CongestionControl.DROP)))
        else:
            for st in STREAMS:
                box: deque = deque(maxlen=None if st.keep_all else 2)

                def on(sample, box=box):
                    box.append(sample.payload)
                    self.woke.set()
                self.boxes.append(box)
                self.pubs.append(self.session.declare_subscriber(f"bench/{st.name}", on))

    def send(self, i: int, seq: int, body: np.ndarray) -> bool:
        head = HEAD.pack(i, seq, time.monotonic_ns())
        if self.provider is not None and not STREAMS[i].keep_all:
            n = HEAD.size + len(body)
            buf = self.provider.alloc(n, policy=self.z.shm.BlockOn(self.z.shm.GarbageCollect()))
            buf[0:n] = head + body.tobytes()     # a ZShmMut is no buffer: bytes only
            self.pubs[i].put(buf)
        else:
            self.pubs[i].put(head + body.tobytes())
        return True

    def wait(self) -> None:
        self.woke.wait(0.02)
        self.woke.clear()

    def take(self, got) -> None:
        for box in self.boxes:
            while box:
                payload = box.popleft()
                held = payload.as_shm() if self.shm else None
                view = memoryview(bytes(held) if held is not None else payload.to_bytes())
                i, seq, t = HEAD.unpack_from(view)
                got(i, seq, t, view[HEAD.size:HEAD.size + STREAMS[i].bytes])
                del view

    def close(self) -> None:
        self.session.close()


class Iceoryx:
    def __init__(self, role: str, where: str, link: str):
        import iceoryx2 as iox2

        self.iox2 = iox2
        iox2.set_log_level(iox2.LogLevel.Fatal)
        self.node = iox2.NodeBuilder.new().create(iox2.ServiceType.Ipc)
        tag = Path(where).name
        self.ports = []
        for st in STREAMS:
            svc = (self.node.service_builder(iox2.ServiceName.new(f"{tag}/{st.name}"))
                   .publish_subscribe(iox2.Slice[ctypes.c_uint8])
                   .subscriber_max_buffer_size(st.depth)
                   .enable_safe_overflow(not st.keep_all)
                   .open_or_create())
            if role == "send":
                self.ports.append(svc.publisher_builder()
                                  .initial_max_slice_len(HEAD.size + st.bytes).create())
            else:
                self.ports.append(svc.subscriber_builder().create())
        bell = self.node.service_builder(iox2.ServiceName.new(f"{tag}/bell")).event().open_or_create()
        self.bell = (bell.notifier_builder().create() if role == "send"
                     else bell.listener_builder().create())

    def send(self, i: int, seq: int, body: np.ndarray) -> bool:
        n = HEAD.size + len(body)
        sample = self.ports[i].loan_slice_uninit(n)
        view = sample.payload().as_memory_view().cast("B")
        view[:HEAD.size] = HEAD.pack(i, seq, time.monotonic_ns())
        view[HEAD.size:n] = body
        del view
        sample.assume_init().send()
        self.bell.notify()
        return True

    def wait(self) -> None:
        self.bell.timed_wait(self.iox2.Duration.from_millis(20))

    def take(self, got) -> None:
        self.bell.try_wait()
        for port in self.ports:
            for _ in range(512):
                sample = port.receive()
                if sample is None:
                    break
                view = sample.payload().as_memory_view().cast("B")
                i, seq, t = HEAD.unpack_from(view)
                got(i, seq, t, view[HEAD.size:])
                del view
                sample.delete()

    def close(self) -> None:
        for p in self.ports:
            p.delete()


def make(name: str, role: str, where: str, link: str):
    if name.startswith("zmq"):
        return Zmq(role, where, link, one=name == "zmq-one", shm=name == "zmq-shm")
    if name.startswith("zenoh"):
        return Zenoh(role, where, link, shm=name == "zenoh-shm")
    return Iceoryx(role, where, link)


# ---- the two processes

def produce(name: str, where: str, link: str, seconds: float, pipe) -> None:
    t = make(name, "send", where, link)
    bodies = [np.random.default_rng(i).integers(0, 255, s.bytes, dtype=np.uint8)
              for i, s in enumerate(STREAMS)]
    time.sleep(1.0)                               # the transports find each other
    sent = [0] * len(STREAMS)
    refused = [0] * len(STREAMS)
    start = time.monotonic()
    due = [start] * len(STREAMS)
    cpu = time.process_time()
    while time.monotonic() - start < seconds:
        i = min(range(len(STREAMS)), key=due.__getitem__)
        wait = due[i] - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        if t.send(i, sent[i] + refused[i], bodies[i]):
            sent[i] += 1
        else:
            refused[i] += 1
        due[i] += 1.0 / STREAMS[i].hz
    pipe.send({"sent": sent, "refused": refused, "cpu": (time.process_time() - cpu) / seconds})
    pipe.recv()                                   # held open until the consumer has drained
    t.close()


def burn(ms: float) -> None:
    end = time.perf_counter() + ms / 1000.0
    x = 0
    while time.perf_counter() < end:
        x += 1


def run(name: str, args) -> dict:
    with tempfile.TemporaryDirectory(prefix="tb", dir="/tmp") as where:
        taker = make(name, "take", where, args.link)
        here, there = mp.get_context("spawn").Pipe()
        child = mp.get_context("spawn").Process(
            target=produce, args=(name, where, args.link, args.seconds, there), daemon=True)
        child.start()
        lat: list[list[float]] = [[] for _ in STREAMS]
        seen: list[set] = [set() for _ in STREAMS]
        sinks = [np.empty(s.bytes, dtype=np.uint8) for s in STREAMS]

        def got(i, seq, sent_ns, view, whole=None) -> None:
            np.copyto(sinks[i], np.frombuffer(view, dtype=np.uint8, count=STREAMS[i].bytes))
            if whole is not None and not whole():       # written again under the copy, or before it
                return
            lat[i].append((time.monotonic_ns() - sent_ns) / 1e6)
            seen[i].add(seq)

        stop = threading.Event()
        thread = None
        if args.take == "thread":
            def receive() -> None:
                while not stop.is_set():
                    taker.wait()
                    taker.take(got)
            thread = threading.Thread(target=receive, daemon=True)
            thread.start()
        costs: list[float] = []
        report = None
        cpu, began = time.process_time(), time.monotonic()
        next_frame = began
        while report is None:
            burn(args.load)
            if args.take == "frame":
                at = time.perf_counter()
                taker.take(got)
                costs.append((time.perf_counter() - at) * 1000.0)
            if here.poll():
                report = here.recv()
            elif not child.is_alive():
                raise RuntimeError(f"the {name} producer died")
            next_frame += 1.0 / FPS
            time.sleep(max(0.0, next_frame - time.monotonic()))
        used = (time.process_time() - cpu) / (time.monotonic() - began)
        time.sleep(0.3)
        stop.set()
        if thread is not None:
            thread.join()
        taker.take(got)
        here.send("done")
        child.join(10)
        taker.close()
    out = {"transport": name, "link": args.link, "take": args.take, "load_ms": args.load, "switch_ms": sys.getswitchinterval() * 1000.0,
           "cpu_send": report["cpu"], "cpu_take": used, "streams": {}}
    if costs:
        out["frame_cost_ms"] = {"p50": float(np.percentile(costs, 50)),
                                "p99": float(np.percentile(costs, 99))}
    for i, st in enumerate(STREAMS):
        offered = report["sent"][i] + report["refused"][i]
        v = np.array(lat[i]) if lat[i] else np.array([np.nan])
        out["streams"][st.name] = {
            "p50": float(np.percentile(v, 50)), "p99": float(np.percentile(v, 99)),
            "max": float(v.max()), "offered": offered, "got": len(seen[i]),
            "lost_share": 1.0 - len(seen[i]) / max(1, offered)}
    return out


def show(row: dict) -> None:
    cost = row.get("frame_cost_ms")
    print(f"\n{row['transport']}  (cpu send {row['cpu_send']:.2f}, take {row['cpu_take']:.2f} cores"
          + (f"; frame cost p50 {cost['p50']:.2f} p99 {cost['p99']:.2f} ms" if cost else "") + ")")
    for name, s in row["streams"].items():
        print(f"  {name:6} p50 {s['p50']:8.2f}  p99 {s['p99']:8.2f}  max {s['max']:8.2f} ms"
              f"  lost {100 * s['lost_share']:5.1f}%")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--only", nargs="*", choices=TRANSPORTS, default=list(TRANSPORTS))
    ap.add_argument("--seconds", type=float, default=10.0)
    ap.add_argument("--load", type=float, default=8.0, help="ms of Python the consumer burns a frame")
    ap.add_argument("--switch", type=float, help="the consumer's sys.setswitchinterval, ms")
    ap.add_argument("--take", choices=("thread", "frame"), default="thread")
    ap.add_argument("--link", choices=("local", "tcp"), default="local")
    ap.add_argument("--json", help="append the rows to this file, one object a line")
    args = ap.parse_args()
    if args.switch:
        sys.setswitchinterval(args.switch / 1000.0)
    for name in args.only:
        if args.link == "tcp" and name in LOCAL_ONLY:
            continue
        try:
            __import__({"zen": "zenoh", "ice": "iceoryx2"}.get(name[:3], "zmq"))
        except ImportError:
            print(f"\n{name}: not installed", file=sys.stderr)
            continue
        row = run(name, args)
        show(row)
        if args.json:
            with open(args.json, "a") as f:
                f.write(json.dumps(row) + "\n")


if __name__ == "__main__":
    main()
