"""The source of Rekordbox: a program of its own that reads the tempo and the beat off Rekordbox's
window on this computer (`rekordboxfollow`), and speaks only the channel.

    python -m hyperspace.rekordboxsource --dir <the engine's control folder>

The engine starts one and keeps it running (`sourcewatch`). It offers one source, ``rekordbox:0``,
which declares:

- ``settings`` (out): JSON, ``{"open"}``: read, or stop. Nothing is read before.
- ``state``: JSON, ``words`` where it is, for a person, ``found`` whether a Rekordbox is being read,
  and ``linked`` whether a deck is followed.
- ``beat``: JSON, ``{"bpm", "beat"}``, the followed deck's as it was said, `TOLD_S` apart; a null beat is
  the tempo alone. The channel carries when that was, on the engine's clock.

Imports nothing of the engine's but `channelnative` and `rekordboxfollow`."""

from __future__ import annotations

import json
import sys
import threading
import time
from collections.abc import Callable
from typing import Any

from .channelnative import MESSAGE, SAID
from .rekordboxfollow import Follower

NAME = "rekordbox:0"
TOLD_S = 1 / 30             # the engine carries the beat on in between
REST_S = 0.05


class RekordboxSource:
    """What a follower reads, as a source over `link`; `make` starts the follower."""

    def __init__(self, link: Any, make: Callable[[], Any] = Follower):
        self.link, self.make = link, make
        self._settings = link.port("settings", MESSAGE, out=True)
        self._state, self._beat = link.port("state", MESSAGE), link.port("beat", MESSAGE)
        self.follower: Any = None
        self._said: dict[str, Any] | None = None

    def step(self) -> None:
        self.listen()
        f = self.follower
        if f is None:
            return
        got = f.poll(time.perf_counter())
        now = {"words": f.words(), "found": f.found, "linked": got is not None}
        if now != self._said:
            self._said = now
            self.link.say(self._state, json.dumps(now).encode())
        if got is not None:
            self.link.say(self._beat, json.dumps({"bpm": got[0], "beat": got[1]}).encode())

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
        source = RekordboxSource(engine.source(NAME))
        try:
            while not over.is_set():
                source.step()
                over.wait(TOLD_S if source.follower is not None else REST_S)
        finally:
            source.close()
    return run("rekordboxsource", "Rekordbox's tempo and beat, as a source", work, argv)


if __name__ == "__main__":
    sys.exit(main())
