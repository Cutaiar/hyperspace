"""The control API: the one way a client reaches the engine (DECISIONS, "The
control API"). The protocol is `PROTOCOL`, ``hyperspace.control/1``.

- `refusal`: a command not taken, as a code and the engine's words.
- `commands`: the messages, `Command`, `Batch` and `Reply`, each JSON as it
  stands.
- `clients`: a client's id and role, and the show-safety allowlist.
- `glide`: a ramp, the engine's glide on a base.
- `tempo`: the one clock as a client reads it, and the ``link`` verb.
- `engine`: `Surface`, the engine's side: sessions, a batch landed whole or
  refused whole, and the glides stepped.
- `device`: `ClientsDevice`, the device registry's last scene-setter, which
  lands the batches clients sent, capped per frame.
- `library`: the library's verbs (load, step, reset, new, save, save_as)
  and the read a strip shows, through `Library`'s own calls.
- `blob`: the loaded patch as one blob, out and back in (patch_out,
  patch_in), and what a client draws of it (`loaded`).
- `pictures`: pictures by name, and the effect files a client can add.
- `costs`: what each render node costs on the GPU, as copies of the
  renderer's last frame.
- `onair`: the two decks as a client sees them, and the crossfader's verbs
  (crossfade, copy_on_air, point).
- `playlists`: the playlist's verbs (choose, create, append, remove, dwell,
  play_at_launch) and the read the panel shows, through `playlist.Playing`.
- `projection`: a display's surface and its editor, read and edited (surface,
  surface_editor), a step on the meta controller's stack.
- `rows`: the binding table's routes, read and edited (route, unroute,
  enable) through the table's own doors.
- `listens`: the listening tags and the named inputs they match against, read
  and edited (listen, unlisten, pin, rematch, point_input).
- `graphread`: GRAPH's read, a client's deck's graph as values, built when
  what it is made of moves and its readings refreshed in place.
- `patching`: GRAPH's picker items and the library's patches as values,
  a group saved as a patch (save_patch) with the client's layout, and a
  panel's layout kept for the saves no client asks for (keep_layout).
- `seen`: what a person reads off the screen as data (frame times, GPU cost per
  node, the decks' state), for `hyperspace probe`.
- `seq`: the step sequencer and its envelopes as a client reads them, and
  the envelope bank's verbs (add_voice, remove_voice) through the bank's own.

The modules above name no transport: in process a client calls `Surface`
itself, and a transport is an adapter that moves the same messages. The one
adapter is `wire/` (ZeroMQ on one machine), which nothing here imports. Nothing in it
calls `modulate`, feeds a lane or imports the panel."""

from __future__ import annotations

from .clients import PANEL, PERFORMER, PLUGIN, ROLES, Client
from .commands import PROTOCOL, VERBS, Batch, Command, Reply
from .device import ClientsDevice
from .engine import Surface
from .refusal import CODES, Refusal

__all__ = ["CODES", "PANEL", "PERFORMER", "PLUGIN", "PROTOCOL", "ROLES", "VERBS", "Batch", "Client",
           "ClientsDevice", "Command", "Refusal", "Reply", "Surface"]
