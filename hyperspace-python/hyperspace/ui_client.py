"""The panel as a client of the control API: its session, the commands it
sends, the gestures its drags are, and the mirror its widgets read.

A page moved onto the API reaches the engine through `PanelClient` alone:

- **Reading** (`base`, `entry`): a widget asks for an id's value as the
  mirror holds it. The mirror is fed by the client's fast feed, latest-wins,
  and watches exactly the ids asked for in the frame before: an id asked for
  the first time is read at once (`Surface.values`), and one nobody asked for
  is let go. So the panel's reads cost only what it shows.
- **Writing** (`send`): commands, landed whole by the engine as one undo step
  labelled ``panel: <label>`` (none for a param undo does not keep, a panel
  setting), in the scene-setter slot after the panel's frame: the write shows
  in the next frame's picture. Until it lands, what the frame wrote is what
  `base` and `entry` read, so a handle follows the hand.
- **Asking and answering** (`ask`, `questions`): a command that asks a
  question (a device's ``drop``) or answers one lands at once, outside the
  slot, and its reply comes back to the caller: the sheet a person opened
  or answered is up, or gone, on the frame of the click, and what the
  answer landed is said there. `questions` are the engine's open questions,
  which the panel's modal draws.
- **Dragging** (`drag`): a gesture. The first write of a drag begins it,
  each later one performs it (latest-wins: at most one lands a frame), and
  it ends once no button is down and `linger` seconds have passed with no
  write (a trackpad's scroll holds no button), so a drag is one undo step
  however long it runs.

`frame(panel)` runs once a panel frame, first: what the feed sent goes into
the mirror, the subscription follows what was asked for, an ended drag ends
its gesture. A panel its host gave no client (a tool's screenshot, a test of
one page) makes one over its own registry the first time a page asks (`of`).

The latest reply's refusal is kept as `said` (a reply that lands clears it),
the panel's to show. Imports the control API (`surface`) and nothing else of
the engine."""

from __future__ import annotations

import time
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

from .surface import PANEL, Batch, ClientsDevice, Command, Reply, Surface


class PanelClient:
    """`api` the engine's `surface.Surface`, `device` its
    `surface.ClientsDevice`; `pointer` the deck pointer the panel lands
    through (`MetaController.panel_pointer`). `held()` says whether a mouse
    button is down (a drag goes on). `lands`: no frame polls the device (a
    test of the panel, a tool), so the client's own frame does, first, as
    step 2 would: what it sent lands at the start of its next frame."""

    def __init__(self, api: Any, device: Any, pointer: Any = None, *,
                 held: Callable[[], bool] | None = None, lands: bool = False,
                 seconds: Callable[[], float] = time.monotonic):
        self.api, self.device = api, device
        got = api.hello("panel", role=PANEL, pointer=pointer)
        if not hasattr(got, "id"):
            raise RuntimeError(f"the panel's hello was refused: {got}")
        self.me = got
        self.held, self.lands = held, lands
        self._ticks = 0.0                       # the frames' time, when the client lands its own
        self.mirror: dict[str, dict[str, Any]] = {}
        self.asked: set[str] = set()            # ids read this frame
        self.watching: tuple[str, ...] = ()     # ids the feed watches
        self.drags: dict[str, tuple[str, float, float]] = {}   # key → (gesture, last write, linger)
        self.pending: dict[str, dict[str, Any]] = {}      # what this frame wrote, until it lands
        self.said = ""                          # the latest refusal's words
        self.seconds = seconds                  # the time a drag lingers by
        self._n = 0

    # ---- the frame ----

    def frame(self) -> None:
        if self.lands:
            self._ticks += 1 / 60
            self.device.poll(1 / 60, self._ticks)
        for pid, e in self.api.take_feed(self.me).items():
            self.mirror[pid] = e
        self.pending = {}
        asked, self.asked = tuple(sorted(self.asked)), set()
        if asked != self.watching:
            got = self.api.subscribe(self.me, list(asked))
            fresh = [p for p in (got.get("ids", ()) if isinstance(got, dict) else ())
                     if p not in self.watching]
            self.watching = tuple(got.get("ids", ())) if isinstance(got, dict) else ()
            for pid in [p for p in self.mirror if p not in asked]:
                del self.mirror[pid]
            if fresh:           # until the feed's first word on them: as they stand now
                read = self.api.values(self.me, fresh)
                self.mirror.update(read if isinstance(read, dict) else {})
        down = self.held() if self.held is not None else False
        now = self.seconds()
        for key, (gid, at, linger) in list(self.drags.items()):
            if not down and now - at >= linger:
                del self.drags[key]
                self.send_batch(Batch(self.me.id, (), gesture=gid, phase="end"))

    # ---- reading ----

    def entry(self, pid: str) -> dict[str, Any] | None:
        """What the mirror holds of `pid` (its norm, value, effective norm,
        owner and learn marks, readout), read at once the first time."""
        self.asked.add(pid)
        got = self.mirror.get(pid)
        if got is None or (pid not in self.watching and pid not in self.pending):
            read = self.api.values(self.me, [pid])
            got = read.get(pid) if isinstance(read, dict) else None
            if got is not None:
                self.mirror[pid] = got
        wrote = self.pending.get(pid)
        return got if wrote is None or got is None else {**got, **wrote}

    def base(self, pid: str) -> Any:
        """`pid`'s base in its own units, as the mirror holds it (None: no such param)."""
        e = self.entry(pid)
        return None if e is None else e["value"]

    def library(self, group: str) -> dict[str, Any] | None:
        """Library group `group` as a strip shows it (`Surface.library`); None: refused."""
        got = self.api.library(self.me, group)
        return got if isinstance(got, dict) else None

    def effects(self, query: str = "") -> dict[str, Any] | None:
        """The effect files the deck can add, by family (`Surface.effects`); None: refused."""
        got = self.api.effects(self.me, query)
        return got if isinstance(got, dict) else None

    def picture(self, kind: str, pid: str, at: float | None = None) -> dict[str, Any] | None:
        """Picture `pid` of `kind`: its texture handle and cell (`Surface.picture`);
        None while it is not made, or refused."""
        got = self.api.picture(self.me, kind, pid, at)
        return got if isinstance(got, dict) else None

    def ask_pictures(self, kind: str, ids: list[str], play: str | None = None) -> None:
        """These pictures are shown this frame, and `play`'s loop plays (`Surface.ask_pictures`)."""
        self.api.ask_pictures(self.me, kind, ids, play)

    # ---- writing ----

    def send(self, *commands: Command, label: str = "",
             heard: Callable[[Reply], object] | None = None) -> None:
        """`commands` as one batch: one undo step, landed in the next scene-setter
        slot; `heard` is handed its reply then, after the client has read it."""
        self._wrote(commands)
        self.send_batch(Batch(self.me.id, tuple(commands), label), heard)

    def drag(self, key: str, *commands: Command, label: str = "", linger: float = 0.0) -> None:
        """`commands` as this frame's write of drag `key`: its gesture begun
        by the first, performed by each later one, ended once no button is
        down and `linger` seconds have passed with no write."""
        self._wrote(commands)
        now = self.seconds()
        got = self.drags.get(key)
        if got is None:
            self._n += 1
            gid = f"{key}#{self._n}"
            self.drags[key] = (gid, now, linger)
            self.send_batch(Batch(self.me.id, tuple(commands), label, gesture=gid, phase="begin"))
        else:
            self.drags[key] = (got[0], now, linger)
            self.send_batch(Batch(self.me.id, tuple(commands), label, gesture=got[0],
                                  phase="perform"))

    def _wrote(self, commands: tuple[Command, ...]) -> None:
        """What a `set` by value writes, read back by `base` until it lands."""
        for c in commands:
            if c.verb == "set" and "value" in c.args:
                self.pending[c.id] = {"value": c.args["value"]}

    def ask(self, *commands: Command, label: str = "") -> Reply:
        """`commands` as one batch landed now, its reply returned: a question
        asked, or answered."""
        # DEBT: panel-asks-at-once
        reply = self.api.land(Batch(self.me.id, tuple(commands), label), self.me)
        self._heard(reply)
        return reply

    def questions(self) -> list[dict[str, Any]]:
        """The engine's open questions (`Surface.open_questions`), oldest first."""
        return self.api.open_questions()

    def send_batch(self, batch: Batch, heard: Callable[[Reply], object] | None = None) -> None:
        answer = self._heard if heard is None else (lambda r: (self._heard(r), heard(r)))
        busy = self.device.send(self.me, batch, answer)
        if busy is not None:
            self.said = busy.words

    def _heard(self, reply: Reply) -> None:
        self.said = reply.refusal.words if not reply.ok and reply.refusal is not None else ""

    def targets(self) -> list[tuple]:
        """The hot reloader's swap target: this client."""
        return [(self, "ui_client", "PanelClient")]


def of(panel: Any) -> PanelClient | None:
    """The panel's client: the one its host gave it (`app.main`, a test rig),
    else one over its own handles (`_local`); None for a panel with no registry."""
    got = panel.__dict__.get("client")
    return got if got is not None else _local(panel)


def _local(panel: Any) -> PanelClient | None:
    """A client for a panel no host gave one (a tool's screenshot, a test of one
    page): over its own registry, landing what it sent at its next frame.
    DEBT: panel-local-client"""
    reg = getattr(panel, "reg", None)
    if reg is None:
        return None
    api = Surface(deck=SimpleNamespace(reg=reg, table=None, router=None))
    got = panel.__dict__["client"] = PanelClient(api, ClientsDevice(api), lands=True)
    return got


def frame(panel: Any) -> None:
    """Once a panel frame, first: the client's frame (`PanelClient.frame`), if
    the panel has one yet."""
    c = panel.__dict__.get("client")
    if c is not None:
        c.frame()
