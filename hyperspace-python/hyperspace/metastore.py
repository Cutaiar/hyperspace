"""The meta controller saves itself: ``<machine>/machine.json``, namespace
``meta`` (`machinestore.META`). There is no Save for it and nothing to open.

**What it holds** (`KEYS`), each the meta controller's as it runs:

- ``values``: the shared meta params' bases (tempo, the hands, the band's
  analyzers' tuning, output), id → value;
- ``modules``: each shared meta group's module preset, by name or inline;
- ``bank``: the desk's pads, `library.SLOTS` loadable patch names or null,
  written only as far as the last filled one (`library.bank_doc`);
- ``startup``: the loadable patch Home and a launch bring up, or null;
- ``plays``: the playlist a launch starts, or null;
- ``layout``: GRAPH's positions of the meta controller's nodes;
- ``analyzers``: the analyzers by id, each ``{"source", "taps", "name"}``:
  ``source`` an audio input's role (`groupmeta`), ``taps`` ``[channel, gain]`` pairs
  (their tuning is in ``values``, ``band.<id>.*``);
- ``groups``: each spawned group's meta members, by the group's patch name,
  ``{"patch", "members"}`` (`groupmeta`);
- ``bridge``, ``osc``, ``midi_out``: its own outputs, the bridge's fields and
  each OSC and MIDI-out entry's by role;
- ``clouds``: each recorded point cloud's entry (kind ``cloud``) by role;
- ``inputs``: the named inputs a person pointed at a source, id → address
  (`listening.Inputs`); one that fills itself is not here.

Two more keys of ``meta`` are written by their own owners, never by a
`Saver`: ``desk``, the meta controller's rows (`routing.DESK`), and
``players``, who holds which controller (`players.KEY`).

A key the namespace lacks, or one that does not read as its type, is its
empty value (`read`): a fresh Mac starts on the defaults.

**Saving itself** (`Saver`): the main thread offers the state as it is now
(`offer`), cheaply and as often as it likes; an offer that differs from the
last one is kept, and handed to a worker `SAVE_S` after the last change
(`tick`), so a burst of edits is one write. The worker writes it through
`machinestore.write`, started with the first write; the frame thread never
touches the disk. `flush` at
quit writes what waits, on the calling thread, after any write under way.
A crash loses at most the last `SAVE_S`. A write that fails is kept in
`error` and tried again with the next offer that differs, or at `flush`.

A leaf but for `machinestore`, itself one: the standard library otherwise.
"""

from __future__ import annotations

import copy
import queue
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import machinestore

SAVE_S = 2.0            # a change is written this long after the last one
JOIN_S = 2.0            # how long a flush waits for a write under way
WORDS = {machinestore.META: "the meta controller", machinestore.DEVICES: "this Mac's device settings"}
KEYS = ("values", "modules", "bank", "startup", "plays", "layout", "analyzers", "groups",
        "bridge", "osc", "midi_out", "clouds", "inputs")
_EMPTY: dict[str, Any] = {"values": {}, "modules": {}, "bank": [], "startup": None,
                          "plays": None, "layout": {}, "analyzers": {}, "groups": {},
                          "bridge": {}, "osc": {}, "midi_out": {}, "clouds": {}, "inputs": {}}


def read(machine: Path) -> dict[str, Any]:
    """The ``meta`` namespace with every key of `KEYS`: a key missing or of
    the wrong type is its empty value. Never raises for what is on disk."""
    got = machinestore.read(machine, machinestore.META)
    out: dict[str, Any] = {}
    for key, empty in _EMPTY.items():
        v = got.get(key, empty)
        if empty is None:
            ok = v is None or (isinstance(v, str) and bool(v))
        else:
            ok = isinstance(v, type(empty))
        out[key] = copy.deepcopy(v) if ok else copy.deepcopy(empty)
    return out


class Saver:
    """Writes the ``meta`` namespace off the frame thread (the module's words);
    another owner's keys with `owner` (the display rows, `devices`). `clock` is
    the offers' time; `write` the store's writer, a test's to replace."""

    def __init__(self, machine: Path, *, clock: Callable[[], float] = time.monotonic,
                 write: Callable[[Path, str, dict], bool] = machinestore.write,
                 owner: str = machinestore.META):
        self.machine = Path(machine)
        self.owner = owner
        self.clock = clock
        self._write = write
        self.error = ""
        self.writes = 0                 # how many writes landed
        self._last: dict | None = None  # the last state offered
        self._held: dict | None = None  # …and not yet handed to the worker
        self._due = 0.0
        self._lock = threading.Lock()
        self._jobs: queue.SimpleQueue = queue.SimpleQueue()
        self._busy = threading.Lock()
        self._thread: threading.Thread | None = None     # started with the first write

    def seed(self, state: dict) -> None:
        """`state` is what the file says already: an offer of it writes nothing."""
        self._last = copy.deepcopy(state)

    def offer(self, state: dict, now: float | None = None) -> bool:
        """The meta controller's state now. True when it differs from the last
        offer: it is then written `SAVE_S` after this, unless another change
        comes first. Then `tick`."""
        now = self.clock() if now is None else now
        changed = state != self._last
        if changed:
            self._last = copy.deepcopy(state)
            self._held = self._last
            self._due = now + SAVE_S
        self.tick(now)
        return changed

    @property
    def pending(self) -> bool:
        """Is a change waiting to be handed to the worker?"""
        return self._held is not None

    def tick(self, now: float | None = None) -> None:
        """Hand what waits to the worker once `SAVE_S` has passed since the
        last change."""
        now = self.clock() if now is None else now
        if self._held is not None and now >= self._due:
            self._jobs.put(self._held)
            self._held = None
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, name="meta-save", daemon=True)
                self._thread.start()

    def _put(self, state: dict) -> None:
        with self._busy:
            try:
                if self._write(self.machine, self.owner, state):
                    self.writes += 1
                self.error = ""
            except (machinestore.StoreError, OSError) as e:
                self.error = f"{WORDS.get(self.owner, self.owner)} not saved: {e}"
                self._last = None       # the next offer is a change again

    def _run(self) -> None:
        while True:
            state = self._jobs.get()
            if state is None:
                return
            self._put(state)

    def flush(self) -> None:
        """Write what waits now, on this thread, after a write under way (at
        quit). The worker stops."""
        if self._held is not None:
            self._jobs.put(self._held)
            self._held = None
        if self._thread is not None and self._thread.is_alive():
            self._jobs.put(None)
            self._thread.join(JOIN_S)
        self._thread = None
        while True:                     # what the worker did not reach
            try:
                state = self._jobs.get_nowait()
            except queue.Empty:
                return
            if state is not None:
                self._put(state)
