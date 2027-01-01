"""The sources connected to this engine: programs that read hardware, on this computer or another,
each heard over the channel (`channelnative`) and known here by its name and the ports it
declared.

`Hub` is filled by the control server (`surface.wire.server`), which takes what every source said
once a frame. `Hub.link` is a source's place, by name, whether or not it is there: a `Link` hands
over what was said since the last look (`take`) and sets what the source hears (`set`, `say`). A
program that ends and starts again under one name takes up the same `Link`.

A source's name is ``<bus>:<unit>`` (``midi:Akai APC40``): `Hub.units` is a bus's, which detection
lists (`detected`). Nothing here knows a device.

The hub is filled on the frame thread. A `Link` may be used from one other, a device's own: what is
said waits there, and pictures and sound never pass by the frame at all.
Imports `channelnative` alone."""

from __future__ import annotations

import threading
from collections.abc import Iterable
from typing import Any, NamedTuple

from .channelnative import Heard, Port, Standing


class Said(NamedTuple):
    """Something said on the port called `port`: `what` and `value` as `channelnative.Heard`'s."""

    port: str
    what: int
    value: Any


class Link:
    """One source, by its name. `open`: it is there. `met` moves whenever it comes: another run of
    its program, or the same found again."""

    def __init__(self, name: str):
        self.name = name
        self.open = False
        self.met = 0
        self._whose: bytes | None = None
        self._intake: Any = None
        self._ports: dict[str, tuple[int, Port]] = {}
        self._names: tuple[str, ...] = ()
        self._wants: dict[str, float] = {}
        self._said: list[Said] = []
        self._lock = threading.Lock()

    def stands(self, whose: bytes, now: Standing, intake: Any) -> None:
        """The source `whose` came, went or declared ports."""
        if whose != self._whose:
            if not now.open:
                return                      # an earlier run's end, heard after this one came
            self._whose, self.open = whose, False
            self._wants.clear()
            self.take()
        if now.open and not self.open:
            self.met += 1
        self.open, self._intake = now.open, intake
        self._names = tuple(p.name for p in now.ports)
        self._ports = {p.name: (i, p) for i, p in enumerate(now.ports)}

    def hear(self, whose: bytes, heard: Iterable[Heard]) -> None:
        if whose == self._whose:
            with self._lock:
                self._said += [Said(self._names[h.port], h.what, h.value) for h in heard if h.port < len(self._names)]

    def take(self) -> list[Said]:
        """What it has said since the last look, in its order."""
        with self._lock:
            said, self._said = self._said, []
        return said

    def port(self, name: str) -> Port | None:
        """What it declared under `name`."""
        got = self._ports.get(name)
        return None if got is None else got[1]

    def _out(self, port: str) -> int | None:
        i, p = self._ports.get(port, (0, None))
        return i if p is not None and p.out else None

    def set(self, port: str, *value: float) -> None:
        """The source hears `value` on `port`. One it did not declare is passed over: a desk with no
        light there."""
        i = self._out(port)
        if i is not None and self._intake is not None:
            self._intake.set(self._whose, i, *value)

    def say(self, port: str, message: bytes) -> bool:
        """`message` said on `port`; False while the source has declared no such port."""
        i = self._out(port)
        if i is None or self._intake is None:
            return False
        self._intake.say(self._whose, i, message)
        return True


    def want(self, port: str, often: float) -> None:
        """Have pictures of `port`, or its sound, sent: so many a second, 0 for none."""
        got = self._ports.get(port)
        if got is not None and self._intake is not None and self._wants.get(port, 0.0) != often:
            self._wants[port] = often
            self._intake.set(self._whose, got[0], often)

    def picture(self, port: str, wait: float = 0.0) -> tuple[Any, float] | None:
        """The newest picture of `port` not had yet, and how many seconds ago it was made; waits at
        most `wait` s for one (`channelnative.Shelf.picture`)."""
        got, intake = self._ports.get(port), self._intake
        return None if got is None or intake is None else intake.shelf.picture(self._whose, *got, wait)

    def sound(self, port: str, wait: float = 0.0) -> tuple[Any, int] | None:
        """All the sound of `port` not had yet, and how many samples were lost before it."""
        got, intake = self._ports.get(port), self._intake
        return None if got is None or intake is None else intake.shelf.sound(self._whose, *got, wait)


class Hub:
    def __init__(self) -> None:
        self.links: dict[str, Link] = {}
        self._of: dict[bytes, Link] = {}

    def link(self, name: str) -> Link:
        got = self.links.get(name)
        if got is None:
            got = self.links[name] = Link(name)
        return got

    def take(self, sources: Iterable[tuple[bytes, Standing]], heard: Iterable[tuple[bytes, list[Heard]]],
             intake: Any) -> None:
        """What the channel brought this frame (`channelnative.Taken`)."""
        for whose, now in sources:
            link = self._of[whose] = self.link(now.name)
            link.stands(whose, now, intake)
        for whose, said in heard:
            link = self._of.get(whose)
            if link is not None:
                link.hear(whose, said)

    def shut(self) -> None:
        """The channel closed: no source is there."""
        for link in self.links.values():
            link.open, link._intake = False, None
        self._of.clear()

    def units(self, bus: str) -> list[Link]:
        """The sources of `bus` that are there, in the order they came."""
        return [link for k, link in list(self.links.items()) if link.open and k.startswith(f"{bus}:")]
