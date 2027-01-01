"""A MIDI desk's source and the engine's end of it in one process, with no channel between: for a
test or a demo that hands a desk its messages and reads what it is sent.

`desk` is a `midi.MidiIO` over the ports it is given; `LocalHub` a `sources.Hub` whose MIDI links
open the ports `mido` has. The source is the real one (`midisource.DeskSource`, over
`local_source`)."""

from __future__ import annotations

import time
from typing import Any

from hyperspace import sources
from hyperspace.midi import MidiIO
from hyperspace.midisource import DeskSource

if __package__:
    from .local_source import LocalLink as Link
else:
    from local_source import LocalLink as Link


class LocalLink(Link):
    def __init__(self, name: str, port: str, **ports: Any):
        self.clock = time.monotonic
        super().__init__(name, lambda wire: DeskSource(wire, port, clock=lambda: self.clock(), **ports))

    @property
    def desk(self) -> DeskSource:
        return self.source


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
