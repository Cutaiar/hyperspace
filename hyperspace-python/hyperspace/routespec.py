"""A route's words: the performer ops a row writes by, the kinds a modifier
on a route may be, and which keys of the octave a pitch falls on.

A leaf of the standard library: what `routing` and `modifiers` run by and
what the panel draws a row and a modifier by."""

from __future__ import annotations

import math

TURN_OP = "turn"                               # writes the base, not an offset
MOD_OPS = ("push", "position", TURN_OP)        # the performer ops: the Router's rows
# a modifier's kinds (`modifiers.Modifier.kind`), fixed once added
MODIFIER_KINDS = ("curve", "scale", "smooth", "combine", "threshold", "delay", "keys")

NOTE_TOP = 127              # a pitch lane's 1.0 as a MIDI number (`tones.NOTE_TOP`, restated)
# the keys of an octave: a `keys` modifier's param and what the panel calls it
KEYS = (("c", "C"), ("cs", "C#"), ("d", "D"), ("eb", "Eb"), ("e", "E"), ("f", "F"),
        ("fs", "F#"), ("g", "G"), ("ab", "Ab"), ("a", "A"), ("bb", "Bb"), ("b", "B"))


def keys_at(x: float, blend: float) -> tuple[tuple[int, float], ...]:
    """The keys (indices into `KEYS`) a pitch lane's reading `x` falls on and
    each one's share, the shares summing to 1; none while no note sounds.
    `blend` is how much of the way from one key to the next crosses over: 0
    steps halfway, 1 crosses all the way, between them a key is flat about its
    centre and crosses at its edge."""
    pitch = min(max(x, 0.0), 1.0) * NOTE_TOP
    if pitch < 0.5:
        return ()
    low = math.floor(pitch)
    f = pitch - low
    b = min(max(blend, 0.0), 1.0)
    share = min(max((f - 0.5) / b + 0.5, 0.0), 1.0) if b > 1e-6 else float(f >= 0.5)
    pair = ((low % len(KEYS), 1.0 - share), ((low + 1) % len(KEYS), share))
    return tuple((k, s) for k, s in pair if s > 0.0)


def loudness_of(address: str) -> str | None:
    """The lane saying how loud the note on pitch lane `address` is: the `level`
    an analyzer publishes beside it; None for a lane that has none."""
    scheme = address.partition(":")[0]
    return f"{scheme}:level" if scheme.startswith("tone@") else None
