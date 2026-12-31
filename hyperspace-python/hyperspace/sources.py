"""The sources connected to this engine: programs that read hardware, on this computer or another,
each heard over the channel (`channelnative`) and known here by its name and the ports it
declared.

`Hub` is filled by the control server (`surface.wire.server`), which takes what every source said
once a frame. `Hub.link` is a source's place, by name, whether or not it is there: a `Link` hands
over what was said since the last look (`take`) and sets what the source hears (`set`, `say`). A
program that ends and starts again under one name takes up the same `Link`.

A source's name is ``<bus>:<unit>`` (``midi:Akai APC40``): `Hub.found` lists the units of a bus as
detection wants them (`detected`). Nothing here knows a device.

Call everything from the frame thread. Imports `channelnative` and `devicecatalog` alone."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any, NamedTuple

from .channelnative import Heard, Standing
from .devicecatalog import Found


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
        self._names: tuple[str, ...] = ()
        self._out: dict[str, int] = {}
        self._said: list[Said] = []

    def stands(self, whose: bytes, now: Standing, intake: Any) -> None:
        """The source `whose` came, went or declared ports."""
        if whose != self._whose:
            if not now.open:
                return                      # an earlier run's end, heard after this one came
            self._whose, self._said, self.open = whose, [], False
        if now.open and not self.open:
            self.met += 1
        self.open, self._intake = now.open, intake
        self._names = tuple(p.name for p in now.ports)
        self._out = {p.name: i for i, p in enumerate(now.ports) if p.out}

    def hear(self, whose: bytes, heard: Iterable[Heard]) -> None:
        if whose == self._whose:
            self._said += [Said(self._names[h.port], h.what, h.value) for h in heard if h.port < len(self._names)]

    def take(self) -> list[Said]:
        """What it has said since the last look, in its order."""
        said, self._said = self._said, []
        return said

    def set(self, port: str, *value: float) -> None:
        """The source hears `value` on `port`. One it did not declare is passed over: a desk with no
        light there."""
        i = self._out.get(port)
        if i is not None and self._intake is not None:
            self._intake.set(self._whose, i, *value)

    def say(self, port: str, message: bytes) -> bool:
        """`message` said on `port`; False while the source has declared no such port."""
        i = self._out.get(port)
        if i is None or self._intake is None:
            return False
        self._intake.say(self._whose, i, message)
        return True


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

    def found(self, bus: str, passed_over: Callable[[], Iterable[str]] = tuple) -> list[Found]:
        """The units of `bus` whose sources are there, in the order they came, but those whose name
        holds one of `passed_over`'s words."""
        head = f"{bus}:"
        names = [k.removeprefix(head) for k, link in self.links.items() if link.open and k.startswith(head)]
        words = [w.lower() for w in passed_over() if w]
        return [Found(bus, n) for n in names if not any(w in n.lower() for w in words)]
