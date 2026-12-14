"""Undo's words and numbers: how long a quiet spell ends a step, and what
`undo.where` names a stack by over the player board and over a device's own
controls.

A leaf of the standard library: what `undo` settles and picks a stack by and
what the panel says ⌘Z goes by."""

from __future__ import annotations

SETTLE_S = 0.4        # quiet time that ends a step. The knob slew must stay under it.
BOARD = "board"       # what `where` says over the player screen: the meta stack, for moves alone
DEVICE = "device:"    # …and over an environment device's own controls, `DEVICE` + its role
