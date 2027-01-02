"""The source of Open Sound Control: a program of its own that holds the UDP ports phone apps and
patches send to, and speaks only the channel.

    python -m hyperspace.oscsource --dir <the engine's control folder>

The engine starts one and keeps it running (`sourcewatch`). Which ports there are is the meta
controller's to say, so the program offers one source, ``osc:in``, whose one port is:

- ``settings`` (out): JSON, ``{"who", "open", "host", "port", "axes"}``: listen there for ``who``, or stop.

Each ``who`` is then a source of its own, ``osc:<who>`` (`Sender`), which declares:

- ``state``: JSON, ``{"port", "error", "bad"}``: the port it holds (`0` asked for takes any), why it
  holds none, in words, and how many datagrams were not OSC. A port that is taken is tried again.
- each of ``axes``, an address (``/x``), as it comes: a value, a message's first number.
- ``sent``: JSON, ``[address, arguments]``: every message to any other address, in order.
- ``alive``: a total that moves while anything at all arrives.

Imports nothing of the engine's but `channelnative`, and the names both ends use (`oscin`)."""

from __future__ import annotations

import json
import select
import socket
import sys
import threading
import time
from collections.abc import Callable
from typing import Any

from pythonosc.osc_packet import OscPacket

from .channelnative import MESSAGE, SAID, TOTAL, VALUE
from .oscin import IN, number

AGAIN_S = 2.0               # a port that would not open is tried again after this long
ALIVE_S = 0.1               # `alive` moves at most this often
MOST = 512                  # datagrams read at one look, so a flood holds up no other sender
REST_S = 0.02               # the longest a look waits for a datagram


class Sender:
    """One port listened at, as a source over `link`."""

    def __init__(self, link: Any, host: str, port: int, axes: list[str], clock: Callable[[], float] = time.monotonic):
        self.link, self.host, self.asked, self.clock = link, host, port, clock
        self._state, self._sent = link.port("state", MESSAGE), link.port("sent", MESSAGE)
        self._alive = link.port("alive", TOTAL)
        self.axes = {a: link.port(a, VALUE) for a in axes}
        self.sock: socket.socket | None = None
        self.bad = 0
        self._next = self._beat = float("-inf")
        self.step()

    def _open(self) -> None:
        family = socket.AF_INET6 if ":" in self.host else socket.AF_INET
        sock = None
        try:
            sock = socket.socket(family, socket.SOCK_DGRAM)
            sock.bind((self.host, self.asked))
            sock.setblocking(False)
        except OSError as e:
            if sock is not None:
                sock.close()
            self._say(0, f"UDP {self.host}:{self.asked} — {e.strerror or e}")
            return
        self.sock = sock
        self._say(int(sock.getsockname()[1]))

    def _say(self, port: int, error: str = "") -> None:
        self.link.say(self._state, json.dumps({"port": port, "error": error, "bad": self.bad}).encode())

    def step(self) -> None:
        now = self.clock()
        if self.sock is None and now >= self._next:
            self._next = now + AGAIN_S
            self._open()
        if self.sock is None:
            return
        bad, heard = self.bad, False
        for _ in range(MOST):
            try:
                data = self.sock.recv(65536)
            except (BlockingIOError, InterruptedError):
                break
            try:
                messages = [(m.message.address, list(m.message.params)) for m in OscPacket(data).messages]
            except Exception:  # noqa: BLE001 — a stray datagram is counted, never a crash
                self.bad += 1
                continue
            heard = heard or bool(messages)
            for address, args in messages:
                self._hear(address, args)
        if heard and now - self._beat >= ALIVE_S:
            self._beat = now
            self.link.add(self._alive, 1)
        if self.bad != bad:
            self._say(int(self.sock.getsockname()[1]))

    def _hear(self, address: str, args: list[Any]) -> None:
        axis = self.axes.get(address)
        if axis is None:
            plain = [a if isinstance(a, bool | int | float | str) else str(a) for a in args]
            self.link.say(self._sent, json.dumps([address, plain]).encode())
        elif (v := number(args)) is not None:
            self.link.set(axis, v)

    def close(self) -> None:
        sock, self.sock = self.sock, None
        if sock is not None:
            sock.close()
        self.link.close()


class OscSource:
    """``osc:in`` over `link`; `make` a source of the engine's by name."""

    def __init__(self, link: Any, make: Callable[[str], Any]):
        self.link, self.make = link, make
        self._settings = link.port("settings", MESSAGE, out=True)
        self.senders: dict[str, Sender] = {}

    def step(self) -> None:
        self.listen()
        for s in self.senders.values():
            s.step()

    def listen(self) -> None:
        for h in self.link.received():
            if h.port != self._settings or h.what != SAID:
                continue
            m = json.loads(h.value)
            had = self.senders.pop(m["who"], None)
            if had is not None:
                had.close()
            if m.get("open"):
                self.senders[m["who"]] = Sender(self.make(f"osc:{m['who']}"), m["host"], int(m["port"]), m["axes"])

    def wait(self) -> None:
        """Until a datagram has come, or `REST_S`."""
        socks = [s.sock for s in self.senders.values() if s.sock is not None]
        if socks:
            select.select(socks, [], [], REST_S)
        else:
            time.sleep(REST_S)

    def close(self) -> None:
        for s in self.senders.values():
            s.close()
        self.link.close()


def main(argv: list[str] | None = None) -> int:
    from .sourceprogram import Engine, run

    def work(engine: Engine, over: threading.Event) -> None:
        source = OscSource(engine.source(IN), engine.source)
        try:
            while not over.is_set():
                source.step()
                source.wait()
        finally:
            source.close()
    return run("oscsource", "Open Sound Control, as sources", work, argv)


if __name__ == "__main__":
    sys.exit(main())
