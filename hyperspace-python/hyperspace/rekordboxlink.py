"""Rekordbox as the clock follows it (`tempo.Clock` with `link`): what the program that reads its
window says (`rekordboxsource`), here or on another computer, and the beat carried on from when that
was.

Imports `channelnative` and `sources`."""

from __future__ import annotations

import math
from collections.abc import Callable
from types import NoneType
from typing import Any

from .channelnative import now
from .sources import Hub, Link, told

BUS = "rekordbox"
STALE_US = 1_000_000        # a beat last said longer ago than this is no longer followed
MAX_BPM, MAX_BEAT = 1000.0, 1e9     # past these a reading is nonsense, and its arithmetic unsafe
WAITING = "Reading Rekordbox…"


class Heard:
    """What the source on `link` says."""

    def __init__(self, link: Link):
        self.link, self.met = link, 0
        self.words, self.found, self.linked = WAITING, False, False
        self.at: tuple[float, float | None, int] | None = None      # the tempo, the beat, and when

    def take(self) -> None:
        link = self.link
        if link.open and link.met != self.met and link.say("settings", b'{"open": true}'):
            self.met = link.met
            self.words, self.found, self.linked, self.at = WAITING, False, False, None
        for said in link.take():
            if said.port == "state" and (m := told(said, words=str, found=bool, linked=bool)) is not None:
                self.words, self.found, self.linked = m["words"], m["found"], m["linked"]
            elif said.port == "beat" and (m := told(said, bpm=(int, float), beat=(int, float, NoneType))) is not None:
                bpm, beat = m["bpm"], m["beat"]
                if 0.0 < bpm <= MAX_BPM and (beat is None or math.isfinite(beat) and abs(beat) <= MAX_BEAT):
                    self.at = bpm, beat, said.at

    def poll(self, t_us: int) -> tuple[float, float | None] | None:
        if self.at is None or not (self.linked and self.link.open):
            return None
        bpm, beat, at = self.at
        ago = t_us - at
        if ago > STALE_US:
            return None
        return bpm, None if beat is None else beat + ago * bpm / 60e6


class Session:
    """The Rekordbox heard at `hub`: the one followed while a deck of it plays, else the first that
    one plays on, this computer's before another's. `poll(t)` is ``(bpm, beat)`` now, None while
    there is none and a None beat for the tempo alone; `words` where it is, for the panel. `clock`
    is what `sources.Said.at` is timed by."""

    def __init__(self, hub: Hub, clock: Callable[[], int] = now):
        self.hub, self.clock = hub, clock
        self.heard: dict[str, Heard] = {}
        self.on: Heard | None = None

    def poll(self, _t: float) -> tuple[float, float | None] | None:
        there = []
        for link in self.hub.units(BUS):
            h = self.heard.get(link.name)
            if h is None:
                h = self.heard[link.name] = Heard(link)
            h.take()
            there.append(h)
        if self.on is not None:             # the one followed stays so while it plays
            there.sort(key=lambda h: h is not self.on)
        t = self.clock()
        for h in there:
            got = h.poll(t)
            if got is not None:
                self.on = h
                return got
        if self.on is None or self.on not in there or not self.on.found:
            self.on = next((h for h in there if h.found), there[0] if there else None)
        return None

    @property
    def linked(self) -> bool:
        return self.on is not None and self.on.poll(self.clock()) is not None

    def words(self) -> str:
        on = self.on
        if on is None or not on.link.open:
            return WAITING
        return f"{on.words} ({on.link.machine})" if on.link.machine else on.words

    def close(self) -> None:
        for h in self.heard.values():
            h.link.say("settings", b'{"open": false}')
            h.link.take()


def connect(clock: Any, hub: Hub) -> Session:
    """`clock` follows Rekordbox from now on."""
    disconnect(clock)
    clock.link = Session(hub)
    return clock.link


def disconnect(clock: Any) -> None:
    """`clock` runs free again from where Rekordbox left it."""
    link = getattr(clock, "link", None)
    if link is not None:
        link.close()
    clock.link = None
