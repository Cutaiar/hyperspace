"""Pads and the engine's end of them in one process (`tools.local_source`): the program's own source
object over each (`padsource.PadSource`), and what a pad entry borrows from (`padlink.PadHub`)."""

from __future__ import annotations

from hyperspace import gamepad, padsource, sources
from hyperspace.channelnative import Standing
from hyperspace.padlink import PadHub
from tools.local_source import WHOSE, LocalLink, Wire


class LocalPads(sources.Hub):
    def plug(self, unit: str, make: padsource.Make) -> LocalLink:
        """The pad called `unit` (`pads.frames.unit`) is there, or there again; `make` opens its reader."""
        name = f"pad:{unit}"
        link = self.links.get(name)
        if link is None:
            link = self.links[name] = LocalLink(name, lambda wire: padsource.PadSource(wire, make))
        else:
            link.wire = Wire()
            link.source = link.wire.source = padsource.PadSource(link.wire, make)
            link.declared()
        return link

    def unplug(self, unit: str) -> None:
        link = self.links[f"pad:{unit}"]
        link.source.close()
        link.stands(WHOSE, Standing(link.name, False, ()), link.wire)

    def offer(self, here: dict[str, padsource.Make]) -> None:
        """Those there now (`padsource.offered`), as the program's look."""
        for link in self.units("pad"):
            if link.unit not in here:
                self.unplug(link.unit)
        there = {link.unit for link in self.units("pad")}
        for unit, make in here.items():
            if unit not in there:
                self.plug(unit, make)

    def claims(self) -> gamepad.Claims:
        """What pad entries share, borrowing from these."""
        return gamepad.Claims(PadHub(self))
