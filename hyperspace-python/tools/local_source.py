"""A source and the engine's end of it in one process, with no channel between: for a test or a demo
that plays the hardware by hand and reads what the engine makes of it.

`LocalLink` is a `sources.Link` over any source's own object (`make`, given what stands in for a
`channelnative.Source`), which is looked at (`step`) each time the engine's end takes what was said,
and hears what the engine sets at once. Pictures and sound are handed over as they are."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

import numpy as np

from hyperspace import sources
from hyperspace.channelnative import (
    DOWN,
    MOVED,
    PICTURE,
    SAID,
    SOUND,
    TURNED,
    UP,
    Heard,
    Port,
    Standing,
    now,
)

WHOSE = b"local"


class Wire:
    """A `channelnative.Source` to the source, and an intake and its shelf to the engine's `Link`."""

    answered = True
    given_up = 0

    def __init__(self) -> None:
        self.ports: list[Port] = []
        self.said: list[Heard] = []         # by the source, not taken yet
        self.told: list[Heard] = []         # by the engine, not received yet
        self.wants: dict[int, float] = {}
        self.pictures: dict[int, tuple[np.ndarray, float]] = {}
        self.sounds: dict[int, list[np.ndarray]] = {}
        self.source: Any = None
        self.shelf = self

    # ---- the source's end ----

    def _add(self, port: Port) -> int:
        self.ports.append(port)
        return len(self.ports) - 1

    def port(self, name: str, kind: int, *, width: int = 1, out: bool = False) -> int:
        return self._add(Port(name, kind, width, out))

    def picture_port(self, name: str, shape: tuple[int, ...], dtype: Any) -> int:
        return self._add(Port(name, PICTURE, 0, shape=shape, dtype=np.dtype(dtype)))

    def sound_port(self, name: str, rate: int, channels: int) -> int:
        return self._add(Port(name, SOUND, channels, rate=rate))

    def _say(self, port: int, what: int, value: Any) -> bool:
        self.said.append(Heard(port, what, value, now()))
        return True

    def add(self, port: int, *by: int) -> None:
        self._say(port, TURNED, by)

    def down(self, port: int, how_hard: float = 1.0) -> bool:
        return self._say(port, DOWN, (how_hard,))

    def up(self, port: int) -> bool:
        return self._say(port, UP, ())

    def received(self) -> list[Heard]:
        got, self.told = self.told, []
        return got

    def wanted(self, port: int) -> float:
        return self.wants.get(port, 0.0)

    # (a picture or sound is sent with its port first, and taken with whose)

    def picture(self, *a: Any) -> Any:
        if a[0] == WHOSE:
            self.source.step()
            got = self.pictures.pop(a[1], None)
            return None if got is None else (got[0], time.monotonic() - got[1])
        port, picture, age = (*a, 0.0)[:3]
        if not self.wanted(port):
            return False
        kept = np.array(picture)
        kept.flags.writeable = False
        self.pictures[port] = kept, time.monotonic() - age
        return True

    def sound(self, *a: Any) -> Any:
        if a[0] == WHOSE:
            got = self.sounds.pop(a[1], None)
            return None if got is None else (np.concatenate(got), 0)
        if self.wanted(a[0]):
            self.sounds.setdefault(a[0], []).append(np.array(a[1], np.float32))
        return None

    # (a source says a value or a message with a port; an engine says whose port first)

    def set(self, *a: Any) -> None:
        if a[0] != WHOSE:
            self._say(a[0], MOVED, tuple(a[1:]))
        elif self.ports[a[1]].kind in (PICTURE, SOUND):
            self.wants[a[1]] = a[2]
            if not a[2]:
                self.pictures.pop(a[1], None)
                self.sounds.pop(a[1], None)
        else:
            self._tell(a[1], MOVED, tuple(a[2:]))

    def say(self, *a: Any) -> bool:
        if a[0] == WHOSE:
            self._tell(a[1], SAID, a[2])
            return True
        return self._say(a[0], SAID, a[1])

    def _tell(self, port: int, what: int, value: Any) -> None:
        self.told.append(Heard(port, what, value, 0))
        listen = getattr(self.source, "listen", None)
        if listen is not None:
            listen()

    def close(self) -> None:
        pass


class LocalLink(sources.Link):
    def __init__(self, name: str, make: Callable[[Any], Any]):
        super().__init__(name)
        self.wire = Wire()
        self.source = self.wire.source = make(self.wire)
        self.declared()

    def declared(self) -> None:
        self.stands(WHOSE, Standing(self.name, True, tuple(self.wire.ports)), self.wire)

    def take(self) -> list[sources.Said]:
        if getattr(self, "source", None) is not None:
            self.source.step()
            self.declared()
            said, self.wire.said = self.wire.said, []
            self.hear(WHOSE, said)
        return super().take()


class _Stepped:
    """The source of a link that is another's to step."""

    def __init__(self, step: Callable[[], None]):
        self.step = step


class LocalHub(sources.Hub):
    """A hub where the source `name` (`make`, given its stand-in and a maker of more by name) makes
    the others it offers, as a program does with the engine's (`sourceprogram.Engine.source`)."""

    def __init__(self, name: str, make: Callable[[Any, Callable[[str], Any]], Any]):
        super().__init__()
        self.links[name] = self.first = LocalLink(name, lambda wire: make(wire, self.make))

    def link(self, name: str, machine: str = "") -> sources.Link:
        if name not in self.links:
            self.links[name] = LocalLink(name, lambda wire: _Stepped(lambda: self.first.source.step()))
        return self.links[name]

    def make(self, name: str) -> Wire:
        link = self.link(name)
        source = link.wire.source
        link.wire = Wire()
        link.wire.source = source
        link.met += 1
        return link.wire
