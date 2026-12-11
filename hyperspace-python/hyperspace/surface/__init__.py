"""The control API: the one way a client reaches the engine (DECISIONS, "The
control API"). The protocol is `PROTOCOL`, ``hyperspace.control/1``.

- `refusal`: a command not taken, as a code and the engine's words.
- `commands`: the messages, `Command`, `Batch` and `Reply`, each JSON as it
  stands.
- `clients`: a client's id and role, and the show-safety allowlist.
- `engine`: `Surface`, the engine's side: sessions, and a batch landed whole
  or refused whole.

The package names no transport: in process a client calls `Surface` itself,
and a transport is an adapter that moves the same messages. Nothing in it
calls `modulate`, feeds a lane or imports the panel."""

from __future__ import annotations

from .clients import PANEL, PERFORMER, PLUGIN, ROLES, Client
from .commands import PROTOCOL, VERBS, Batch, Command, Reply
from .engine import Surface
from .refusal import CODES, Refusal

__all__ = ["CODES", "PANEL", "PERFORMER", "PLUGIN", "PROTOCOL", "ROLES", "VERBS", "Batch", "Client",
           "Command", "Refusal", "Reply", "Surface"]
