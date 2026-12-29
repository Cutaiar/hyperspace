"""An audio interface's analyzers as a map of its channels: which channels
each analyzer taps, a new analyzer's entry, the next free role. Pure
functions over device entries; no I/O, no drawing.

An analyzer entry is ``{"role", "kind": "analyzer", "source", "taps", "name"}``
where `source` is the interface's role and `taps` is a list of
``[channel, gain]`` pairs, channels 1-based, summed to mono. Two analyzers may
tap one channel: `rows` reports it as an overlap and never refuses it."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from . import deviceentry
from .bandrig import taps_of
from .players import NAMES

NAME_MAX = 40
EVEN_TOL = 1e-6      # how near an even share a gain is taken to be one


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


def channels_of(taps: Iterable | None) -> list[int]:
    """The channels `taps` listens to, in tap order, each once; a malformed pair is skipped."""
    out = []
    for t in taps or ():
        try:
            c = int(t[0])
        except (TypeError, ValueError, IndexError, KeyError):
            continue
        if c not in out:
            out.append(c)
    return out


def gains_of(taps: Iterable | None) -> dict[int, float]:
    """Each channel `taps` listens to and its gain, a repeated channel's summed (as the
    analysis sums them); a malformed pair is skipped."""
    out: dict[int, float] = {}
    for t in taps or ():
        try:
            c, g = int(t[0]), float(t[1])
        except (TypeError, ValueError, IndexError, KeyError):
            continue
        out[c] = out.get(c, 0.0) + g
    return out


def retaps(taps: Iterable | None, channels: Sequence[int], n_channels: int) -> list[list[float]]:
    """The taps for an analyzer holding `taps` once it listens to `channels` of an interface
    of `n_channels`. A channel the interface lacks is dropped; ValueError, in words, when none
    is left or the interface has no channels. Taps that are an even share (a new analyzer's,
    and `taps_for`'s) become the even share of `channels`; otherwise a channel that stays
    keeps its gain, and a new one takes the mean of the gains that stay (an even share when
    none stays)."""
    if n_channels < 1:
        raise ValueError("the interface has no channels to tap yet")
    picked = [c for c in dict.fromkeys(channels)
              if isinstance(c, int) and not isinstance(c, bool) and 1 <= c <= n_channels]
    if not picked:
        raise ValueError("pick at least one channel")
    held = gains_of(taps)
    even = 1.0 / len(held) if held else 1.0
    if not held or all(abs(g - even) < EVEN_TOL for g in held.values()):
        return taps_for(picked, n_channels)
    stay = [held[c] for c in picked if c in held]
    if not stay:
        return taps_for(picked, n_channels)
    fill = sum(stay) / len(stay)
    return [[c, held.get(c, fill)] for c in picked]


def next_role(entries: list[dict], interface_role: str) -> str:
    """The first free ``<interface_role>-1``, ``-2``, … in the whole device
    list: never a role in `entries`, a player's name or the DAW sink's
    (`free_role`)."""
    n = 1
    while True:
        want = f"{interface_role}-{n}"
        if free_role({"role": want}, entries) == want:
            return want
        n += 1


def validate_name(name: str) -> str:
    """`name` stripped and cut to `NAME_MAX` characters. Raises ValueError for a
    character that does not print: a tab, a newline, a zero-width or direction mark."""
    text = str(name).strip()
    if not text.isprintable():
        raise ValueError("a name can't hold a tab, a newline or another character that doesn't print")
    return text[:NAME_MAX].rstrip()


def name_is_cut(name: str) -> bool:
    """Would `validate_name` cut `name` short?"""
    return len(str(name).strip()) > NAME_MAX


def analyzer_entry(interface_role: str, role: str, name: str = "",
                   channels: Sequence[int] = (1,)) -> dict:
    """A new analyzer entry in `deviceentry.ANALYZER`'s shape, listening to
    `interface_role` on `channels` at an even share. The channels are not
    range-checked here (`taps_for` does that against the interface's count)."""
    taps = taps_of(tuple(channels))
    return {**deviceentry.ANALYZER, "role": role, "kind": "analyzer", "source": interface_role,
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


def free_role(entry: dict, raw: list[dict]) -> str:
    """The entry's role, or its first free ``-2``, ``-3``: not one in `raw`, nor a
    player's name (`@p2` always means player 2), nor the hands' DAW sink's."""
    taken = {str(e.get("role", "")) for e in raw} | NAMES | {deviceentry.DAW_ROLE}
    base, n = str(entry["role"]), 1
    role = base
    while role in taken:
        n += 1
        role = f"{base}-{n}"
    return role
