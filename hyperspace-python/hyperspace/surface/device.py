"""The control API's clients as the device registry's last scene-setter.

`ClientsDevice` holds the batches clients have sent, in the order they
arrived, and lands them in the scene-setter slot (frame step 2), after every
listed device has delivered its rows (`DeviceRegistry.poll`). So the last
writer wins: a client's base written in a frame lands after a desk's, as the
panel's edit does today, and between clients the batch that arrived last
lands last (DECISIONS, "The control API"). Then the ramps step.

The drain is capped per frame (`MAX_BATCHES`, all clients together), as the
OSC device caps its datagrams, and each client may have at most `QUEUE`
batches waiting: a client that sends faster than the frame lands them is
refused (`busy`) at once rather than let its queue grow. A batch's reply goes
to the `answer` it was sent with, in the frame it lands; an answer that
raises is this device's error line, never the frame's end.

Imports the package's `engine`, `commands` and `refusal`; names no transport."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from typing import Any

from .clients import Client
from .commands import Batch, Reply
from .engine import Surface
from .refusal import BUSY, Refusal

MAX_BATCHES = 16      # batches landed a frame, every client's together
QUEUE = 64            # batches one client may have waiting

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
        if sum(1 for w in self.waiting if w[0] is by) >= QUEUE:
            return Refusal(BUSY, f"{by.id} has {QUEUE} batches waiting; wait for their replies")
        self.waiting.append((by, batch, answer))
        return None

    def poll(self, dt: float, now: float) -> None:
        """The scene-setter slot, after every listed device: up to
        `MAX_BATCHES` batches landed in the order they arrived, then the ramps."""
        self.surface.now = now
        said = ""
        for _ in range(min(MAX_BATCHES, len(self.waiting))):
            by, batch, answer = self.waiting.popleft()
            reply = self.surface.land(batch, by)
            if answer is None:
                continue
            try:
                answer(reply)
            except Exception as e:  # noqa: BLE001 — one client's answer never stops the frame
                said = said or f"{by.id}'s answer raised {type(e).__name__}: {e}"[:120]
        self.surface.step(now)
        self.error = said
        if said:
            raise RuntimeError(said)

    def targets(self) -> list[tuple]:
        """The hot reloader's swap targets: the surface that holds the sessions."""
        return [(self.surface, "surface.engine", "Surface")]
