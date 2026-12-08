"""An analyzer node's taps as a map of its source's channels: which channels
it taps, the taps a pick of channels makes, its name checked. Pure functions;
no I/O, no drawing.

Taps are a list of ``[channel, gain]`` pairs, channels 1-based, summed to mono
(`graph.AnalyzerAt.taps`). Two analyzers may tap one channel."""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from .bandrig import taps_of

NAME_MAX = 40
EVEN_TOL = 1e-6      # how near an even share a gain is taken to be one


def taps_for(channels: Sequence[int], n_channels: int) -> list[list[float]]:
    """Taps on `channels`, each at an even share of unity (`bandrig.taps_of`).
    Raises ValueError, in words a user can read, for none, a repeat, or a
    channel outside 1..`n_channels`."""
    if n_channels < 1:
        raise ValueError("the source has no channels to tap yet")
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
    """The taps for an analyzer holding `taps` once it listens to `channels` of a source
    of `n_channels`. A channel the source lacks is dropped; ValueError, in words, when none
    is left or the source has no channels. Taps that are an even share (a new analyzer's,
    and `taps_for`'s) become the even share of `channels`; otherwise a channel that stays
    keeps its gain, and a new one takes the mean of the gains that stay (an even share when
    none stays)."""
    if n_channels < 1:
        raise ValueError("the source has no channels to tap yet")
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
