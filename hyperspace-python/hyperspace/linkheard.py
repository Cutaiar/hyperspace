"""A Link session as the clock follows it (`tempo.Clock` with `link`): what the program that listens
to it says (`linksource`), and the beat carried on from when that was.

Imports `channelnative` and `sources`."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from .channelnative import SAID, now
from .sources import Hub

NAME = "link:0"
STALE_US = 1_000_000        # a beat last said longer ago than this is a session no longer heard
WAITING = "Listening for Link…"


class Session:
    """The session heard at `hub`. `poll(t)` is ``(bpm, beat)`` now, or None while there is none;
    `words` where it is, for the panel. `clock` is what `sources.Said.at` is timed by."""

    def __init__(self, hub: Hub, clock: Callable[[], int] = now):
        self.link, self.clock = hub.link(NAME), clock
        self._met = 0
        self._words, self._linked = WAITING, False
        self._at: tuple[float, float, int] | None = None     # the tempo, the beat, and when

    def _take(self) -> None:
        link = self.link
        if link.open and link.met != self._met and link.say("settings", b'{"open": true}'):
            self._met = link.met
        for said in link.take():
            if said.what != SAID:
                continue
            if said.port == "state":
                m = json.loads(said.value)
                self._words, self._linked = m["words"], m["linked"]
            elif said.port == "beat":
                bpm, beat = json.loads(said.value)
                self._at = bpm, beat, said.at

    def poll(self, _t: float) -> tuple[float, float] | None:
        self._take()
        if self._at is None or not self.linked:
            return None
        bpm, beat, at = self._at
        ago = self.clock() - at
        return None if ago > STALE_US else (bpm, beat + ago * bpm / 60e6)

    @property
    def linked(self) -> bool:
        return self._linked and self.link.open

    def words(self) -> str:
        return self._words if self.link.open else WAITING

    def close(self) -> None:
        self.link.say("settings", b'{"open": false}')
        self.link.take()


def connect(clock: Any, hub: Hub) -> Session:
    """`clock` follows a Link session from now on: Rekordbox's, once its LINK is on."""
    disconnect(clock)
    clock.link = Session(hub)
    return clock.link


def disconnect(clock: Any) -> None:
    """`clock` runs free again from where the session left it."""
    link = getattr(clock, "link", None)
    if link is not None:
        link.close()
    clock.link = None
