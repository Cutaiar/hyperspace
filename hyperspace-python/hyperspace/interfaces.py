"""The audio interfaces the build knows, as groups: one analyzer per input
channel, ready to spawn.

An **interface group** says what the hardware is: for each of the interface's
channels, an analyzer listening to that channel alone, with a generic id
(``scar-1`` … ``scar-18``), named by the channel, with the default bands and
nothing else set. Its `source` is the role detection gives the interface on
every Mac (`devicecatalog.audio_role` of the name the system lists it under).
It is right at every gig; what is plugged in tonight is named on the analyzers
themselves.

`group_doc` makes the group's patch document (its ``analyzers``, `groupmeta`;
no canvas nodes); `tools/interface_groups.py` writes it into a library, and a
spawn of it lands the analyzers in the meta controller (`groupmeta.land`).
"""

from __future__ import annotations

from dataclasses import dataclass

from . import devicecatalog, groupmeta, patches


@dataclass(frozen=True)
class Interface:
    """One interface: its group's name and note, the name the system lists it
    under, its channels' words in order, and the prefix of its analyzers' ids."""

    name: str
    note: str
    device: str
    channels: tuple[str, ...]
    prefix: str

    @property
    def slug(self) -> str:
        return patches.slug(self.name)

    @property
    def source(self) -> str:
        """The interface's role: what its analyzers name as their `source`."""
        return devicecatalog.audio_role(self.device)


def _numbered(word: str, first: int, last: int) -> tuple[str, ...]:
    return tuple(f"{word} {k}" for k in range(first, last + 1))


INTERFACES: tuple[Interface, ...] = (
    Interface(
        name="Scarlett 18i20",
        note="The Focusrite Scarlett 18i20 and one analyzer per input: 1–8 mic / line "
             "(1 and 2 also instrument), 9–10 S/PDIF, 11–18 ADAT.",
        device="Scarlett 18i20",
        channels=(*_numbered("mic / line", 1, 8), "S/PDIF L", "S/PDIF R",
                  *_numbered("ADAT", 1, 8)),
        prefix="scar"),
    Interface(
        name="FL Studio via BlackHole 16",
        note="FL Studio's mixer inserts routed to BlackHole 16ch's outputs 1–16, and one "
             "analyzer per insert.",
        device="BlackHole 16ch",
        channels=_numbered("insert", 1, 16),
        prefix="fl"),
)


def by_slug(slug: str) -> Interface | None:
    return next((i for i in INTERFACES if i.slug == slug), None)


def analyzers_of(face: Interface) -> dict[str, dict]:
    """The group's analyzers, by id, in channel order: each on one channel of
    the interface, named by it."""
    return {f"{face.prefix}-{k}": {"source": face.source, "taps": [[k, 1.0]], "name": words}
            for k, words in enumerate(face.channels, start=1)}


def group_doc(face: Interface) -> dict:
    """The interface group's patch document."""
    return {"schema": patches.SCHEMA, "name": face.name, "note": face.note,
            "nodes": [], "wires": [], "values": {}, "modifiers": [], "routes": [],
            "desk": [], "macros": {}, "lfos": [], "envs": [], "ports": [], "layout": {},
            groupmeta.ANALYZERS: analyzers_of(face)}
