"""A route's words: the performer ops a row writes by and the kinds a
modifier on a route may be.

A leaf of the standard library: what `routing` and `modifiers` run by and
what the panel draws a row and a modifier by."""

from __future__ import annotations

TURN_OP = "turn"                               # writes the base, not an offset
MOD_OPS = ("push", "position", TURN_OP)        # the performer ops: the Router's rows
# a modifier's kinds (`modifiers.Modifier.kind`), fixed once added
MODIFIER_KINDS = ("curve", "scale", "smooth", "combine", "threshold", "delay", "keys")
