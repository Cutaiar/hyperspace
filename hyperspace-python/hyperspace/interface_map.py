"""An audio interface's analyzers as a map of its channels: which channels
each analyzer taps, a new analyzer's entry, the next free role. Pure
functions over device-list entries; no I/O, no drawing.

An analyzer entry is ``{"role", "kind": "analyzer", "source", "taps", "name"}``
where `source` is the interface's role and `taps` is a list of
``[channel, gain]`` pairs, channels 1-based, summed to mono. Two analyzers may
tap one channel: `rows` reports it as an overlap and never refuses it."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from . import config
from .bandrig import taps_of
from .devicelist import free_role

NAME_MAX = 40


@dataclass(frozen=True)
class Row:
    """One analyzer on an interface: its entry's `name` (may be empty), its
    `role`, the 1-based `channels` it taps in tap order, and the `overlap`: the
    roles of the interface's other analyzers that tap any of those channels."""

    name: str
    role: str
    channels: tuple[int, ...]
    overlap: tuple[str, ...]


def taps_for(channels: Sequence[int], n_channels: int) -> list[list[float]]:
    """Taps on `channels`, each at an even share of unity (`bandrig.taps_of`).
    Raises ValueError, in words a user can read, for none, a repeat, or a
    channel outside 1..`n_channels`."""
    if n_channels < 1:
        raise ValueError("the interface has no channels to tap yet")
    picked = list(channels)
    if not picked:
        raise ValueError("pick at least one channel")
    for c in picked:
        if isinstance(c, bool) or not isinstance(c, int) or not 1 <= c <= n_channels:
            raise ValueError(f"channel {c} is not a channel from 1 to {n_channels}")
    for c in dict.fromkeys(picked):
        if picked.count(c) > 1:
            raise ValueError(f"channel {c} is picked twice")
    return taps_of(tuple(picked))


def channels_of(taps: Iterable) -> list[int]:
    """The channels `taps` listens to, in tap order; a malformed pair is skipped."""
    out = []
    for t in taps or ():
        try:
            c = int(t[0])
        except (TypeError, ValueError, IndexError, KeyError):
            continue
        out.append(c)
    return out


def next_role(entries: list[dict], interface_role: str) -> str:
    """The first free ``<interface_role>-1``, ``-2``, … in the whole device
    list: never a role in `entries`, a player's name or the DAW sink's
    (`devicelist.free_role`)."""
    n = 1
    while True:
        want = f"{interface_role}-{n}"
        if free_role({"role": want}, entries) == want:
            return want
        n += 1


def validate_name(name: str) -> str:
    """`name` stripped and cut to `NAME_MAX` characters. Raises ValueError for
    a control character (a tab, a newline)."""
    text = str(name).strip()
    if any(ch < " " or ch == "\x7f" for ch in text):
        raise ValueError("a name can't hold a tab, a newline or another control character")
    return text[:NAME_MAX].rstrip()


def analyzer_entry(interface_role: str, role: str, name: str = "",
                   channels: Sequence[int] = (1,)) -> dict:
    """A new analyzer entry in `config.ANALYZER`'s shape, listening to
    `interface_role` on `channels` at an even share. The channels are not
    range-checked here (`taps_for` does that against the interface's count)."""
    taps = taps_of(tuple(channels))
    return {**config.ANALYZER, "role": role, "kind": "analyzer", "source": interface_role,
            "taps": taps, "name": validate_name(name)}


def rows(entries: list[dict], interface_role: str) -> list[Row]:
    """The analyzers listening to `interface_role`, in list order."""
    mine = [(str(e.get("role", "")), e) for e in entries
            if e.get("kind") == "analyzer" and e.get("source") == interface_role]
    tapped = {role: set(channels_of(e.get("taps"))) for role, e in mine}
    return [Row(name=str(e.get("name") or ""), role=role,
                channels=tuple(channels_of(e.get("taps"))),
                overlap=tuple(o for o, _ in mine if o != role and tapped[o] & tapped[role]))
            for role, e in mine]


def channel_labels(channel_names: Sequence[str] | None, n: int) -> list[str]:
    """A label for each of channels 1..`n`: the interface's name for it
    (``scarlett:3``, `AudioInDevice.channel_names`), else its number."""
    names = list(channel_names or ())
    return [str(names[k]) if k < len(names) and names[k] else str(k + 1) for k in range(n)]
