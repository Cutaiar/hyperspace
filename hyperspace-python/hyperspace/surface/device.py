"""The control API's clients as the device registry's last scene-setter.

`ClientsDevice` holds the batches clients have sent, in the order they
arrived, and lands them in the scene-setter slot (frame step 2), after every
listed device has delivered its rows (`DeviceRegistry.poll`). So the last
writer wins: a client's base written in a frame lands after a desk's
(DECISIONS, "The control API"). Clients take turns: each client's batches
land in the order it sent them, and next is always the oldest waiting of
the client whose last landing is the longest ago (one with nothing landed
since it last had nothing waiting goes first). So with no client's batches
left waiting from an earlier frame, and one batch each, the batch that
arrived last lands last; and one client's backlog never holds up another's
next batch, in this frame or the next, which can land the newer batch of
a client with nothing waiting before the older batches of one with a
backlog. Then the ramps step, and the events and the fast feeds are read
(`Surface.observe`).

The drain is capped per frame, as the OSC device caps its datagrams: at
most `MAX_BATCHES` land, and once it has spent `BUDGET_MS` landing, only a
``panel`` client's batches still land (a batch is never cut, and at least
one lands a frame), so the person at the control window sees each write in
the frame after it however busy the other clients are. Each client may have
at most `QUEUE` batches waiting: a client that sends faster than the frame
lands them is refused (`busy`) at once rather than let its queue grow. A gesture's
``perform`` takes the place of the same gesture's perform when that is the
last batch the client has waiting (and both are dry or neither is); the
answer of the one replaced is told, in the next slot, that it was
superseded. A drag at any rate lands once a frame. A batch's reply goes
to the `answer` it was sent with, in the frame it lands. A landing, an answer,
a ramp or the events' reading that raises is this device's error line, never the frame's end:
the batch is answered `failed`, and the rest of the queue and the ramps go on.

A ``panel`` session's keys (`keys.PanelKeys`) are kept here too, by client id:
`keys` takes a panel's ``keys`` message as it arrives, and `panel_keys` hands
the host's key source every live panel session's, ahead of the frame's key
rows; a session that has ended holds none.

Imports the package's `clients`, `commands`, `engine` and `refusal`; names no
transport."""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable
from typing import Any

from .clients import PANEL, Client
from .commands import Batch, Reply
from .engine import Surface
from .keys import PanelKeys, read
from .refusal import BUSY, FAILED, ROLE, Refusal

MAX_BATCHES = 16      # batches landed a frame, every client's together
BUDGET_MS = 4.0       # the drain's time a frame, every client's together; one batch always lands
QUEUE = 64            # batches one client may have waiting

_clock = time.perf_counter
_keys_clock = time.monotonic     # when a panel's keys arrived, and whether they went stale

KEYS_ROLE = "only a panel sends its keys, not a {role}"

Answer = Callable[[Reply], Any]


class ClientsDevice:
    """The registry's slot for the control API: `send` queues, `poll` lands."""

    role = "clients"
    kind = "clients"

    def __init__(self, surface: Surface):
        self.surface = surface
        self.waiting: deque[tuple[Client, Batch, Answer | None]] = deque()
        self.error = ""

    def send(self, by: Client, batch: Batch, answer: Answer | None = None) -> Refusal | None:
        """Queue `batch` from session `by` for the next scene-setter slot;
        `answer` is handed its reply there. A refusal now: the queue is full."""
        if batch.phase == "perform":
            # latest-wins: the same gesture's perform, the last this client has waiting
            last = next((i for i in range(len(self.waiting) - 1, -1, -1)
                         if self.waiting[i][0] is by), None)
            if last is not None:
                _, was, told = self.waiting[last]
                if (was.gesture, was.phase, was.dry) == (batch.gesture, "perform", batch.dry):
                    # it takes the place of the older as this client's newest waiting
                    del self.waiting[last]
                    self.waiting.append((by, batch, answer))
                    if told is not None:
                        self.__dict__.setdefault("superseded", []).append((by, told))
                    return None
        if sum(1 for w in self.waiting if w[0] is by) >= QUEUE:
            return Refusal(BUSY, f"{by.id} has {QUEUE} batches waiting; wait for their replies")
        self.waiting.append((by, batch, answer))
        return None

    def keys(self, by: Client, doc: Any, now: float | None = None) -> Refusal | None:
        """Session `by`'s ``keys`` message (`keys.read`), kept as its keys
        now; why not: `by` is no panel, or the message does not read."""
        if by.role != PANEL:
            return Refusal(ROLE, KEYS_ROLE.format(role=by.role))
        got = read(doc)
        if isinstance(got, Refusal):
            return got
        held = self.__dict__.setdefault("held_keys", {})
        if by.id not in held:
            self.surface.draws(by)                  # its keys come from a window: a panel's
        held.setdefault(by.id, PanelKeys()).take(got, _keys_clock() if now is None else now)
        return None

    def panel_keys(self) -> list[PanelKeys]:
        """Every live panel session's keys, in the order they first sent
        some; a session that has ended is let go here."""
        held = self.__dict__.get("held_keys")
        if not held:
            return []
        live = self.surface.clients
        for cid in [c for c in held if c not in live]:
            del held[cid]
        return list(held.values())

    def _next(self, panel_only: bool) -> int | None:
        """The index in `waiting` of the batch to land next: the oldest
        waiting of the client whose last landing is the longest ago, a
        client that has not landed first (of a ``panel`` client, with
        `panel_only`); None when there is none."""
        turns = self.__dict__.setdefault("turns", {})
        best, key, seen = None, None, set()
        for i, w in enumerate(self.waiting):
            c = w[0]
            if c.id in seen or (panel_only and c.role != PANEL):
                continue
            seen.add(c.id)                     # a client's first waiting is its oldest
            k = turns.get(c.id, -1)
            if key is None or k < key:
                best, key = i, k
                if k < 0:
                    break
        return best

    def poll(self, dt: float, now: float) -> None:
        """The scene-setter slot, after every listed device: batches landed
        within the frame's cap, clients taking turns (see the module), then
        the ramps."""
        self.surface.now = now
        said = ""
        superseded, self.__dict__["superseded"] = self.__dict__.get("superseded", []), []
        for by, told in superseded:
            try:
                told(self.surface.superseded(by))
            except Exception as e:  # noqa: BLE001 — one client's answer never stops the frame
                said = said or f"{by.id}'s answer raised {type(e).__name__}: {e}"[:120]
        turns = self.__dict__.setdefault("turns", {})
        start = _clock()
        for n in range(min(MAX_BATCHES, len(self.waiting))):
            i = self._next(bool(n) and (_clock() - start) * 1000.0 >= BUDGET_MS)
            if i is None:
                break
            by, batch, answer = self.waiting[i]
            del self.waiting[i]
            self.landings = self.__dict__.get("landings", 0) + 1
            turns[by.id] = self.landings
            try:
                reply = self.surface.land(batch, by)
            except Exception as e:  # noqa: BLE001 — one batch never stops the frame
                words = f"{by.id}'s batch raised {type(e).__name__}: {e}"
                said = said or words[:120]
                reply = Reply(False, Refusal(FAILED, words))
            if answer is None:
                continue
            try:
                answer(reply)
            except Exception as e:  # noqa: BLE001 — one client's answer never stops the frame
                said = said or f"{by.id}'s answer raised {type(e).__name__}: {e}"[:120]
        if turns:
            waiting = {w[0].id for w in self.waiting}
            for cid in [c for c in turns if c not in waiting]:
                del turns[cid]             # a client with nothing waiting goes first next time
        stepped = self.surface.step(now)          # the ramps step whatever the batches did
        said = said or stepped[:120]
        try:
            self.surface.observe()                # the events and the fast feeds
        except Exception as e:  # noqa: BLE001 — the reading never stops the frame
            said = said or f"the events raised {type(e).__name__}: {e}"[:120]
        self.error = said
        if said:
            raise RuntimeError(said)

    def targets(self) -> list[tuple]:
        """The hot reloader's swap targets: the surface that holds the sessions."""
        return [(self.surface, "surface.engine", "Surface")]
