"""What the programs that read live pictures share (`camerasource`, `ndisource`, `syphonsource`): a source for each feed
there is, and one that says whether they can be looked for at all.

**Looking** (`Looker`) is a source of its own, ``feeds:<kind>``:

- ``settings`` (out): JSON, ``{"open", …}``: look for feeds, or stop; the rest is the kind's own.
  Nothing is looked for, and no library loaded, before the engine asks.
- ``state``: JSON, ``{"error"}``: why none can be found, in words.

**A feed** (`Feed`) is the source ``<kind>:<its name>``, on a thread of its own, which its reader is
used on alone:

- ``settings`` (out): JSON, ``{"open"}``: connect to it, or let it go.
- ``state``: JSON, ``{"port", "error"}``: the port its pictures come on now, and why there are none.
- ``frame <w>x<h>``: its pictures, RGBA, no larger than `frame.CAP_LIVE`; a feed that changes its size
  goes on on another port, and past `SIZES` of them as a source made anew.

Imports nothing of the engine's but `channelnative` and a frame's pixel helpers (`media.frame`)."""

from __future__ import annotations

import importlib
import json
import sys
import threading
import time
from collections.abc import Callable
from typing import Any, ClassVar, Protocol

import numpy as np

from .channelnative import MESSAGE, SAID
from .media.frame import CAP_LIVE, fit_within, to_rgba

LOOK_S = 2.0        # how often feeds are looked for
RETRY_S = 2.0       # a feed that would not open, or stopped with an error, is opened again after this long
IDLE_S = 1 / 240    # one with nothing new is asked again after this long
REST_S = 0.03       # how often what the engine says is looked at, nothing being open
SIZES = 8


class Fault(Exception):
    """A failure said as it is, with no exception's type in front."""


def said(e: Exception) -> str:
    return str(e) if isinstance(e, Fault) else f"{type(e).__name__}: {e}"


def need(lib: str) -> Any:
    try:
        return importlib.import_module(lib)
    except ImportError as e:
        raise Fault(f"{lib} not installed") from e


def run_loop() -> None:
    """What macOS has to say on the main thread's run loop, which nothing else in a program runs."""
    try:
        foundation = importlib.import_module("Foundation")
    except ImportError:
        return
    foundation.NSRunLoop.currentRunLoop().runUntilDate_(foundation.NSDate.dateWithTimeIntervalSinceNow_(0.001))


class Reader(Protocol):
    """One feed's connection, used on one thread."""

    def open(self) -> None:
        """Connect; may raise."""

    def read(self) -> np.ndarray | None:
        """A new frame's pixels, H×W×3 or ×4, or None for none: it may wait a little."""

    def close(self) -> None: ...


class Looker(Protocol):
    """One kind's way to find its feeds, used on the program's main thread."""

    def find(self, settings: dict[str, Any]) -> dict[str, Callable[[], Reader]]:
        """Those there now: a feed's name → its reader. May raise (`Fault`)."""
        ...

    def close(self) -> None: ...


class Feed:
    """One feed; `link` makes its source."""

    NOW: ClassVar[dict[str, Any]] = {"port": "", "error": ""}       # its ``state``, before anything was read

    def __init__(self, name: str, link: Callable[[], Any], reader: Reader):
        self.name, self.make, self.reader = name, link, reader
        self.wanted = self.opened = False
        self._next = 0.0
        self._now = dict(self.NOW)
        self._begin()
        self.over = threading.Event()
        self.thread: threading.Thread | None = None

    def _begin(self) -> None:
        self.link = self.make()
        self._settings, self._state = self.link.port("settings", MESSAGE, out=True), self.link.port("state", MESSAGE)
        self._ports: dict[tuple[int, int], int] = {}
        self._unsent: tuple[int, np.ndarray] | None = None      # the newest, not wanted yet as it came

    def start(self) -> Feed:
        self.thread = threading.Thread(target=self._run, name=f"feed-{self.name}", daemon=True)
        self.thread.start()
        return self

    def _run(self) -> None:
        try:
            while not self.over.is_set():
                if not self.step():
                    self.over.wait(IDLE_S if self.opened else REST_S)
        finally:
            self._let_go()
            self.link.close()

    def listen(self) -> None:
        for h in self.link.received():
            if h.port == self._settings and h.what == SAID:
                self.wanted = bool(json.loads(h.value).get("open"))
                self._now["error"] = ""
                self._say()

    def step(self) -> bool:
        """One look; whether there was a picture."""
        self.listen()
        if not self.wanted:
            self._let_go()
            return False
        now = time.monotonic()
        try:
            if not self.opened:
                if now < self._next:
                    return False
                self.reader.open()
                self.opened = True
            px = self.reader.read()
        except Exception as e:  # noqa: BLE001 — said, and tried again
            self._let_go()
            self._next = now + RETRY_S
            self._tell(error=said(e))
            return False
        if px is None:
            if self._unsent is not None and self.link.picture(*self._unsent):
                self._unsent = None
            return False
        self._show(px)
        return True

    def _show(self, px: np.ndarray) -> None:
        px = fit_within(to_rgba(px), CAP_LIVE)
        h, w = px.shape[:2]
        if (w, h) not in self._ports:
            if len(self._ports) >= SIZES:
                self.link.close()
                self._begin()
                return                  # (the engine asks the new one, which goes on from the next)
            self._ports[w, h] = self.link.picture_port(f"frame {w}x{h}", (h, w, 4), np.uint8)
        self._tell(port=f"frame {w}x{h}", error="")
        port = self._ports[w, h]
        self._unsent = None if self.link.picture(port, px) else (port, px)

    def _tell(self, **now: Any) -> None:
        if {**self._now, **now} != self._now:
            self._now |= now
            self._say()

    def _say(self) -> None:
        self.link.say(self._state, json.dumps(self._now).encode())

    def _let_go(self) -> None:
        self._unsent = None
        if self.opened:
            self.opened = False
            try:
                self.reader.close()
            except Exception as e:  # noqa: BLE001 — letting go is best-effort
                print(f"{self.name}: {said(e)}", file=sys.stderr, flush=True)

    def close(self, wait: float = 1.0) -> None:
        self.over.set()
        if self.thread is not None:
            self.thread.join(wait)
        else:
            self._let_go()
            self.link.close()


class Feeds:
    """Every feed of `kind` as a source, `make` making one of the engine's by name. Without `threads`
    each is stepped here; `feed` is what each is."""

    def __init__(self, kind: str, looker: Looker, make: Callable[[str], Any], *, threads: bool = True,
                 feed: type[Feed] = Feed):
        self.kind, self.looker, self.make, self.threads, self.feed = kind, looker, make, threads, feed
        self.link = make(f"feeds:{kind}")
        self._settings = self.link.port("settings", MESSAGE, out=True)
        self._state = self.link.port("state", MESSAGE)
        self.asked: dict[str, Any] | None = None
        self.feeds: dict[str, Feed] = {}
        self.next = 0.0
        self._error: str | None = None

    def step(self) -> None:
        self.listen()
        if self.asked is not None and time.monotonic() >= self.next:
            self.next = time.monotonic() + LOOK_S
            self.look()
        if not self.threads:
            for f in list(self.feeds.values()):
                f.step()

    def listen(self) -> None:
        for h in self.link.received():
            if h.port != self._settings or h.what != SAID:
                continue
            m = json.loads(h.value)
            self._error = None
            if m.get("open"):
                self.asked, self.next = m, 0.0
            else:
                self.stop()

    def look(self) -> None:
        assert self.asked is not None
        try:
            here, error = self.looker.find(self.asked), ""
        except Exception as e:  # noqa: BLE001 — said, and looked again
            here, error = {}, said(e)
        for name in [n for n in self.feeds if n not in here]:
            self.feeds.pop(name).close()
        for name, reader in here.items():
            if name not in self.feeds:
                feed = self.feed(name, lambda name=name: self.make(f"{self.kind}:{name}"), reader())
                self.feeds[name] = feed.start() if self.threads else feed
        if error != self._error:
            self._error = error
            self.link.say(self._state, json.dumps({"error": error}).encode())

    def soon(self, *_: Any) -> None:
        """Looked for at the next step; from any thread."""
        self.next = 0.0

    def stop(self) -> None:
        self.asked = None
        feeds, self.feeds = self.feeds, {}
        for f in feeds.values():
            f.over.set()
        for f in feeds.values():
            f.close()
        self.looker.close()

    def close(self) -> None:
        self.stop()
        self.link.close()


def serve(kind: str, looker: Looker, engine: Any, over: threading.Event, feed: type[Feed] = Feed) -> None:
    """`kind`'s feeds as `engine`'s sources until `over`. A looker with `on_change` is given what has it
    asked at once, and one with `turn` has that run every step."""
    feeds = Feeds(kind, looker, engine.source, feed=feed)
    getattr(looker, "on_change", lambda _soon: None)(feeds.soon)
    turn = getattr(looker, "turn", lambda: None)
    try:
        while not over.is_set():
            turn()
            feeds.step()
            over.wait(REST_S)
    finally:
        feeds.close()


def main(kind: str, what: str, looker: Callable[[], Looker], argv: list[str] | None) -> int:
    from .sourceprogram import run

    return run(f"{kind}source", what, lambda engine, over: serve(kind, looker(), engine, over), argv)
