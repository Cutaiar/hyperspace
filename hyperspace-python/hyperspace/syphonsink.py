"""Syphon out: a program of its own that publishes the engine's pictures to other apps on this Mac and
to its panel, and speaks only the channel.

    python -m hyperspace.syphonsink --dir <the engine's control folder>

The engine starts one and keeps it running (`sourcewatch`). A server makes the surface its clients read
(`media.iosurface`), and only says to them that it was drawn into: who draws is not its business. So the
engine draws each picture into the surface itself (`media.publish.SyphonOut`), and no picture passes
through here. The source ``syphonout:0`` declares:

- ``servers`` (out): JSON, ``{"<place>": [name, width, height]}``: every server wanted now. Nothing of
  Syphon's is loaded before there is one.
- ``state``: JSON, ``{"servers": {"<place>": [surface, width, height]}, "error"}``: the surfaces they
  have, by number, or why there are none.
- ``drawn`` (out): how often each place's surface was drawn into, `PLACES` of them: one that moved is
  published.

Syphon's servers hear who looks for them on the main thread's run loop."""

from __future__ import annotations

import json
import sys
import threading
import time
from collections.abc import Callable
from typing import Any

from .channelnative import MESSAGE, MOVED, SAID, VALUE
from .feedsource import need, run_loop, said
from .media import iosurface
from .media.syphonlist import pointer, quieten

NAME = "syphonout:0"
PLACES = 64
APP = "Hyperspace"          # what other apps list the servers under
TICK_S, REST_S = 0.001, 0.03
LOOP_S = 0.02               # how often the run loop is run


class Server:
    """One of Syphon's, on the surface it makes itself."""

    def __init__(self, name: str):
        need("syphon")          # (its framework)
        objc = need("objc")
        quieten(objc)
        self.native = objc.lookUpClass("SyphonServerBase").alloc().initWithName_options_(name, None)
        if self.native is None:
            raise RuntimeError("Syphon could not make the server")

    def surface(self, width: int, height: int) -> int:
        """The number of its surface of that size: another than before where the size is."""
        calls = iosurface.calls()
        got = self.native.newSurfaceForWidth_height_options_(width, height, None)
        if got is None:
            raise RuntimeError("Syphon could not make a surface")
        at = pointer(got)
        number = calls.number(at)
        if hasattr(got, "pointerAsInteger"):        # (an object is PyObjC's to let go)
            calls.let_go(at)
        return number

    def publish(self) -> None:
        with need("objc").autorelease_pool():
            self.native.publish()

    def stop(self) -> None:
        self.native.stop()


class Sink:
    """The servers wanted over `link`; `make` makes one by its name."""

    def __init__(self, link: Any, make: Callable[[str], Any] = Server):
        self.link, self.make = link, make
        self._wanted = link.port("servers", MESSAGE, out=True)
        self._drawn = link.port("drawn", VALUE, width=PLACES, out=True)
        self._state = link.port("state", MESSAGE)
        self.servers: dict[str, tuple[str, Any]] = {}       # place → its name, and it
        self.last: dict[str, float] = {}

    def step(self) -> None:
        for h in self.link.received():
            if h.port == self._wanted and h.what == SAID:
                self.want(json.loads(h.value))
            elif h.port == self._drawn and h.what == MOVED:
                self.publish(h.value)

    def want(self, wanted: dict[str, tuple[str, int, int]]) -> None:
        for place in [p for p, (name, _) in self.servers.items() if p not in wanted or wanted[p][0] != name]:
            self._stop(place)
        made, error = {}, ""
        for place, (name, w, h) in wanted.items():
            try:
                if place not in self.servers:
                    self.servers[place] = name, self.make(name)
                made[place] = self.servers[place][1].surface(w, h), w, h
            except Exception as e:  # noqa: BLE001 — said: one that cannot be made takes no other with it
                error = said(e)
        self.link.say(self._state, json.dumps({"servers": made, "error": error}).encode())

    def publish(self, drawn: tuple[float, ...]) -> None:
        for place, (_, server) in self.servers.items():
            n = drawn[int(place)]
            if n and n != self.last.get(place):
                self.last[place] = n
                server.publish()

    def _stop(self, place: str) -> None:
        self.last.pop(place, None)
        self.servers.pop(place)[1].stop()

    def close(self) -> None:
        for place in list(self.servers):
            self._stop(place)
        self.link.close()


def called(name: str) -> None:
    """This program is `name` to other apps."""
    try:
        need("Foundation").NSProcessInfo.processInfo().setProcessName_(name)
    except Exception as e:  # noqa: BLE001 — its name alone
        print(f"syphonsink: {said(e)}", file=sys.stderr, flush=True)


def main(argv: list[str] | None = None) -> int:
    from .sourceprogram import Engine, run

    def work(engine: Engine, over: threading.Event) -> None:
        if sys.platform == "darwin":
            called(APP)
        sink, at = Sink(engine.source(NAME)), 0.0
        try:
            while not over.is_set():
                sink.step()
                if sink.servers and time.monotonic() >= at:
                    run_loop()
                    at = time.monotonic() + LOOP_S
                over.wait(TICK_S if sink.servers else REST_S)
        finally:
            sink.close()
    return run("syphonsink", "Hyperspace's pictures as Syphon servers on this Mac", work, argv)


if __name__ == "__main__":
    sys.exit(main())
