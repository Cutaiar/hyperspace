"""The engine's Syphon servers, which a program of their own runs (`syphonsink`): which are wanted,
and the surface each has for the engine to draw into (`media.publish.SyphonOut`). For the frame thread.

Imports `channelnative` and `sources`."""

from __future__ import annotations

import json
from typing import Any

from ..channelnative import SAID
from ..sources import Hub

NAME = "syphonout:0"
PLACES = 64                 # servers at once
TURN = 1 << 20              # a count of pictures begins again after this many (a port's numbers are 32 bit floats)


class Servers:
    def __init__(self, hub: Hub):
        self.link = hub.link(NAME)
        self.error = ""                                     # why there are none
        self.made: dict[int, tuple[int, int, int]] = {}     # place → its surface's number, and its size
        self._wanted: dict[int, tuple[str, int, int]] = {}
        self._told: dict[int, tuple[str, int, int]] | None = None
        self._met = 0
        self._drawn = [0] * PLACES
        self._taken: set[int] = set()

    def place(self) -> int | None:
        """A place for one more; None where there is none left."""
        got = next((i for i in range(PLACES) if i not in self._taken), None)
        if got is not None:
            self._taken.add(got)
            self._drawn[got] = 0
        return got

    def want(self, place: int, name: str, size: tuple[int, int]) -> None:
        self._wanted[place] = name, *size

    def drop(self, place: int) -> None:
        self._taken.discard(place)
        self._wanted.pop(place, None)
        self.made.pop(place, None)
        self.hear()

    def hear(self) -> None:
        """What the program says, and it told what is wanted once that is another or it is new."""
        link = self.link
        if not link.open:
            self.made.clear()                   # its servers went with it
            return
        if link.met != self._met:
            self._met, self._told, self._drawn = link.met, None, [0] * PLACES
            self.made.clear()
        if self._told != self._wanted and link.say("servers", json.dumps(self._wanted).encode()):
            self._told = dict(self._wanted)
        for said in link.take():
            if said.port == "state" and said.what == SAID:
                m: dict[str, Any] = json.loads(said.value)
                self.error = m["error"]
                self.made = {int(p): tuple(got) for p, got in m["servers"].items() if int(p) in self._wanted}

    def drew(self, place: int) -> None:
        """Its surface has another picture, and the drawing was handed to the GPU."""
        self._drawn[place] = self._drawn[place] % TURN + 1
        self.link.set("drawn", *self._drawn)
