"""The audio interfaces the build knows, as node groups: the interface and one
analyzer per input channel, ready to spawn.

An **interface group** says what the hardware is: an `audio-in` device for the
interface and, for each of its channels, an `analyzer` device listening to that
channel alone, with a generic id (``scar-1`` … ``scar-18``), six bands at the
reference edges and nothing else set. It is right at every gig; what is plugged
in tonight is named on the analyzers themselves.

`group_doc` makes the group's patch document (`patches.DEVICES`, no canvas
nodes); `tools/interface_groups.py` writes it into a library, and a spawn of it
lands every device once (`patches.device_plan`).
"""

from __future__ import annotations

from dataclasses import dataclass

from . import patches


@dataclass(frozen=True)
class Interface:
    """One interface: its group's name and note, the `audio-in` entry's role and
    the device name it matches, its channels' words in order, and the prefix
    of its analyzers' ids."""

    name: str
    note: str
    role: str
    device: str
    channels: tuple[str, ...]
    prefix: str

    @property
    def slug(self) -> str:
        return patches.slug(self.name)


def _numbered(word: str, first: int, last: int) -> tuple[str, ...]:
    return tuple(f"{word} {k}" for k in range(first, last + 1))


INTERFACES: tuple[Interface, ...] = (
    Interface(
        name="Scarlett 18i20",
        note="The Focusrite Scarlett 18i20 and one analyzer per input: 1–8 mic / line "
             "(1 and 2 also instrument), 9–10 S/PDIF, 11–18 ADAT.",
        role="scarlett", device="Scarlett 18i20",
        channels=(*_numbered("mic / line", 1, 8), "S/PDIF L", "S/PDIF R",
                  *_numbered("ADAT", 1, 8)),
        prefix="scar"),
    Interface(
        name="FL Studio via BlackHole 16",
        note="FL Studio's mixer inserts routed to BlackHole 16ch's outputs 1–16, and one "
             "analyzer per insert.",
        role="fl", device="BlackHole 16ch",
        channels=_numbered("insert", 1, 16),
        prefix="fl"),
)


def by_slug(slug: str) -> Interface | None:
    return next((i for i in INTERFACES if i.slug == slug), None)


def devices_of(face: Interface) -> list[dict]:
    """The group's device members: the interface, then its analyzers in channel order."""
    out = [{"role": face.role, "kind": "audio-in", "device": face.device,
            "channels": 0, "rate": 0}]
    for k, words in enumerate(face.channels, start=1):
        out.append({"role": f"{face.prefix}-{k}", "kind": "analyzer", "source": face.role,
                    "taps": [[k, 1.0]], "name": "", "channel": words})
    return out


def group_doc(face: Interface) -> dict:
    """The interface group's patch document."""
    return {"schema": patches.SCHEMA, "name": face.name, "note": face.note,
            "nodes": [], "wires": [], "values": {}, "modifiers": [], "routes": [],
            "desk": [], "macros": {}, "lfos": [], "envs": [], "ports": [], "layout": {},
            patches.DEVICES: devices_of(face)}
