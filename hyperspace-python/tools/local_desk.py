"""A MIDI desk's source and the engine's end of it in one process, with no channel between: for a
test or a demo that hands a desk its messages and reads what it is sent.

`desk` is a `midi.MidiIO` over the ports it is given; `LocalHub` a `sources.Hub` whose MIDI links
open the ports `mido` has. The source is the real one (`midisource.DeskSource`), looked at each
time the engine's end takes what was said, and it hears what the engine sets at once."""

from __future__ import annotations

import time
from typing import Any

from hyperspace import sources
from hyperspace.channelnative import DOWN, MOVED, SAID, TURNED, UP, Heard, Port, Standing
from hyperspace.midi import MidiIO
from hyperspace.midisource import DeskSource

WHOSE = b"local"


class _Wire:
    """`channelnative.Source` to the desk's source, and an intake to the engine's `Link`."""

    def __init__(self) -> None:
        self.ports: list[Port] = []
        self.said: list[Heard] = []         # by the source, not taken yet
        self.told: list[Heard] = []         # by the engine, not received yet
        self.desk: DeskSource | None = None

    def port(self, name: str, kind: int, *, width: int = 1, out: bool = False) -> int:
        self.ports.append(Port(name, kind, width, out))
        return len(self.ports) - 1

    def _say(self, port: int, what: int, value: Any) -> bool:
        self.said.append(Heard(port, what, value, 0))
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

    # (a source says a value or a message with a port; an engine says whose port first)

    def set(self, *a: Any) -> None:
        if a[0] == WHOSE:
            self._tell(a[1], MOVED, tuple(a[2:]))
        else:
            self._say(a[0], MOVED, tuple(a[1:]))

    def say(self, *a: Any) -> bool:
        if a[0] == WHOSE:
            self._tell(a[1], SAID, a[2])
            return True
        return self._say(a[0], SAID, a[1])

    def _tell(self, port: int, what: int, value: Any) -> None:
        self.told.append(Heard(port, what, value, 0))
        if self.desk is not None:
            self.desk.listen()

    def close(self) -> None:
        pass


class LocalLink(sources.Link):
    def __init__(self, name: str, port: str, **ports: Any):
        super().__init__(name)
        self.wire = _Wire()
        self.desk = self.wire.desk = DeskSource(self.wire, port, clock=lambda: self.clock(), **ports)
        self.clock = time.monotonic
        self._declared()

    def _declared(self) -> None:
        self.stands(WHOSE, Standing(self.name, True, tuple(self.wire.ports)), self.wire)

    def take(self) -> list[sources.Said]:
        self.desk.step()
        self._declared()
        said, self.wire.said = self.wire.said, []
        self.hear(WHOSE, said)
        return super().take()


class LocalHub(sources.Hub):
    def link(self, name: str) -> sources.Link:
        if name not in self.links:
            self.links[name] = LocalLink(name, name.partition(":")[2])
        return self.links[name]


def desk(reg: Any, table: Any = None, *, inp: Any, out: Any, port: str = "desk", **how: Any) -> MidiIO:
    """A desk on `inp` and `out`, met and drawn."""
    io = MidiIO(reg, table, link=LocalLink(f"midi:{port}", port, inp=inp, out=out), **how)
    io.poll()
    return io
