"""The source of Ableton Link: a program of its own that listens to the Link session this computer
hears, Rekordbox's with its LINK on (`linkfollow`), and speaks only the channel.

    python -m hyperspace.linksource --dir <the engine's control folder>

The engine starts one and keeps it running (`sourcewatch`). It offers one source, ``link:0``, which
declares:

- ``settings`` (out): JSON, ``{"open"}``: listen, or stop. Nothing is listened to before.
- ``state``: JSON, ``words`` where it is, for a person, and ``linked``.
- ``beat``: JSON, ``[bpm, beat]``, the session's as it was said, `TOLD_S` apart while it is linked and
  at once when the tempo moves. The channel carries when that was, on the engine's clock.

Imports nothing of the engine's but `channelnative`, `linkfollow` and `idle_lights`' look at what
runs."""

from __future__ import annotations

import json
import sys
import threading
import time
from collections.abc import Callable
from typing import Any

from .channelnative import MESSAGE, SAID
from .idle_lights import AppWatch
from .linkfollow import Follower

NAME = "link:0"
REKORDBOX = "rekordbox"     # the process looked for, for the words
TOLD_S = 0.05
TICK_S, REST_S = 0.01, 0.05


def follow() -> Follower:
    return Follower(watch=AppWatch([REKORDBOX]))


class LinkSource:
    """The session as a source over `link`; `make` starts the follower."""

    def __init__(self, link: Any, make: Callable[[], Any] = follow, clock: Callable[[], float] = time.monotonic):
        self.link, self.make, self.clock = link, make, clock
        self._settings = link.port("settings", MESSAGE, out=True)
        self._state, self._beat = link.port("state", MESSAGE), link.port("beat", MESSAGE)
        self.follower: Any = None
        self._said: dict[str, Any] | None = None
        self._bpm, self._next = 0.0, 0.0

    def step(self) -> None:
        self.listen()
        f = self.follower
        if f is None:
            return
        got = f.poll()
        now = {"words": f.words(), "linked": got is not None}
        if now != self._said:
            self._said = now
            self.link.say(self._state, json.dumps(now).encode())
        if got is not None and (got[0] != self._bpm or self.clock() >= self._next):
            self._bpm, self._next = got[0], self.clock() + TOLD_S
            self.link.say(self._beat, json.dumps(got).encode())

    def listen(self) -> None:
        for h in self.link.received():
            if h.port == self._settings and h.what == SAID:
                wanted = bool(json.loads(h.value).get("open"))
                self._said = None
                if wanted and self.follower is None:
                    self.follower = self.make()
                elif not wanted:
                    self.stop()

    def stop(self) -> None:
        f, self.follower = self.follower, None
        if f is not None:
            f.close()

    def close(self) -> None:
        self.stop()
        self.link.close()


def main(argv: list[str] | None = None) -> int:
    from .sourceprogram import Engine, run

    def work(engine: Engine, over: threading.Event) -> None:
        source = LinkSource(engine.source(NAME))
        try:
            while not over.is_set():
                source.step()
                over.wait(TICK_S if source.follower is not None else REST_S)
        finally:
            source.close()
    return run("linksource", "Ableton Link, as a source", work, argv)


if __name__ == "__main__":
    sys.exit(main())
