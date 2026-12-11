"""The panel as a client of the control API: its session, the commands it
sends, the gestures its drags are, and the mirror its widgets read.

A page moved onto the API reaches the engine through `PanelClient` alone:

- **Reading** (`base`, `entry`): a widget asks for an id's value as the
  mirror holds it. The mirror is fed by the client's fast feed, latest-wins,
  and watches exactly the ids asked for in the frame before: an id asked for
  the first time is read at once (`Surface.values`), and one nobody asked for
  is let go. So the panel's reads cost only what it shows.
- **Writing** (`send`): commands, landed whole by the engine as one undo step
  labelled ``panel: <label>``, in the scene-setter slot after the panel's frame:
  the write shows in the next frame's picture, as an edit in place did.
- **Dragging** (`drag`): a gesture. The first write of a drag begins it,
  each later one performs it (latest-wins: at most one lands a frame), and
  the frame the mouse is let go ends it, so a drag is one undo step however
  long it runs.

`frame(panel)` runs once a panel frame, first: what the feed sent goes into
the mirror, the subscription follows what was asked for, an ended drag ends
its gesture. A panel with no client (`panel.client` None: a test of the
panel alone) has nothing to do there.

The replies' refusals are kept as `said`, the panel's to show. Imports the
control API (`surface`) and nothing else of the engine."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .surface import PANEL, Batch, Command, Reply


class PanelClient:
    """`api` the engine's `surface.Surface`, `device` its
    `surface.ClientsDevice`; `pointer` the deck pointer the panel lands
    through (`MetaController.panel_pointer`). `held()` says whether a mouse
    button is down (a drag goes on); `pump`, where no frame polls the device
    (a test of the panel), lands what was sent, at the start of the next
    panel frame."""

    def __init__(self, api: Any, device: Any, pointer: Any = None, *,
                 held: Callable[[], bool] | None = None, pump: Callable[[], None] | None = None):
        self.api, self.device = api, device
        got = api.hello("panel", role=PANEL, pointer=pointer)
        if not hasattr(got, "id"):
            raise RuntimeError(f"the panel's hello was refused: {got}")
        self.me = got
        self.held, self.pump = held, pump
        self.mirror: dict[str, dict[str, Any]] = {}
        self.asked: set[str] = set()            # ids read this frame
        self.watching: tuple[str, ...] = ()     # ids the feed watches
        self.drags: dict[str, str] = {}         # a drag's key → its gesture
        self.dragged: set[str] = set()          # drags written to this frame
        self.said = ""                          # the last refusal's words
        self._n = 0

    # ---- the frame ----

    def frame(self) -> None:
        if self.pump is not None:
            self.pump()
        for pid, e in self.api.take_feed(self.me).items():
            self.mirror[pid] = e
        asked, self.asked = tuple(sorted(self.asked)), set()
        if asked != self.watching:
            self.api.subscribe(self.me, list(asked))
            self.watching = asked
            for pid in [p for p in self.mirror if p not in asked]:
                del self.mirror[pid]
        down = self.held() if self.held is not None else False
        for key in [k for k in self.drags if k not in self.dragged and not down]:
            self.send_batch(Batch(self.me.id, (), gesture=self.drags.pop(key), phase="end"))
        self.dragged = set()

    # ---- reading ----

    def entry(self, pid: str) -> dict[str, Any] | None:
        """What the mirror holds of `pid` (its norm, value, effective norm,
        owner and learn marks, readout), read at once the first time."""
        self.asked.add(pid)
        got = self.mirror.get(pid)
        if got is None:
            got = self.api.values(self.me, [pid]).get(pid)
            if got is not None:
                self.mirror[pid] = got
        return got

    def base(self, pid: str) -> Any:
        """`pid`'s base in its own units, as the mirror holds it (None: no such param)."""
        e = self.entry(pid)
        return None if e is None else e["value"]

    # ---- writing ----

    def send(self, *commands: Command, label: str = "") -> None:
        """`commands` as one batch: one undo step, landed in the next scene-setter slot."""
        self.send_batch(Batch(self.me.id, tuple(commands), label))

    def drag(self, key: str, *commands: Command, label: str = "") -> None:
        """`commands` as this frame's write of drag `key`: its gesture begun
        by the first, performed by each later one, ended once let go."""
        self.dragged.add(key)
        gid = self.drags.get(key)
        if gid is None:
            self._n += 1
            gid = self.drags[key] = f"{key}#{self._n}"
            self.send_batch(Batch(self.me.id, tuple(commands), label, gesture=gid, phase="begin"))
        else:
            self.send_batch(Batch(self.me.id, tuple(commands), label, gesture=gid, phase="perform"))

    def send_batch(self, batch: Batch) -> None:
        busy = self.device.send(self.me, batch, self._heard)
        if busy is not None:
            self.said = busy.words

    def _heard(self, reply: Reply) -> None:
        if not reply.ok and reply.refusal is not None:
            self.said = reply.refusal.words


def of(panel: Any) -> PanelClient | None:
    """The panel's client, or None (a panel with none)."""
    return panel.__dict__.get("client")


def frame(panel: Any) -> None:
    """Once a panel frame, first: the client's frame (`PanelClient.frame`)."""
    c = of(panel)
    if c is not None:
        c.frame()
