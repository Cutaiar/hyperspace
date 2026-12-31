"""An action log on disk: what the person at the panel did, one JSON record a
line, under ``<machine>/actions/``.

The records, by their ``t`` (every one but ``start`` carries ``at``, seconds
since the start):

- ``start``: ``schema`` (`SCHEMA`) and ``when``, the local time it began.
- ``context``: what the changes after it on its deck are read against: ``deck``
  in words, ``deck_n`` (its number, which going on air leaves alone),
  ``patch`` (its name), ``graph`` (the loaded patch's graph section),
  ``routes``, ``values`` (each param's ``[norm, value]``) and ``params``
  (``label``, ``kind`` and a choice's ``choices``, for the ids no earlier
  context said).
- ``do``: one batch or one frame's key row that landed: ``seq``, ``via``
  (``panel``, ``key`` or ``device``), ``deck`` and ``deck_n``, ``gesture`` (the drag it is part of, or null),
  ``commands`` (each ``verb``, ``id``, ``args``), ``changes`` (id →
  ``[before, after]``, each ``[norm, value]``), ``reshaped`` (the graph or
  the loaded patch is another after it) and ``failed``.
- ``mark``: the person cut a stretch here.
- ``stop``.

A ``value`` is the param's own units, a choice by its name, a toggle's state
or a text's words; ``norm`` is 0–1 along the param's taper.

A `Log` writes on a thread of its own: the caller hands it a record it will
not touch again and never waits. A log cut off mid-line reads up to its last
whole record (`read`).

Imports the standard library alone."""

from __future__ import annotations

import atexit
import json
import queue
import threading
from pathlib import Path
from typing import Any

SCHEMA = "hyperspace.actions/1"
FOLDER = "actions"
SUFFIX = ".jsonl"


class Log:
    """A log being written to `path`, made by the writer's thread with its
    folder; a name already taken gets a number. `error`: why writing stopped,
    in words, "" while it goes."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.error = ""
        self._queue: queue.SimpleQueue = queue.SimpleQueue()
        self._thread = threading.Thread(target=self._run, name="actionlog", daemon=True)
        self._thread.start()
        atexit.register(self.close)

    def put(self, record: dict[str, Any]) -> None:
        if not self.error:
            self._queue.put(record)

    def close(self, timeout: float = 2.0) -> None:
        """Write what waits and end the thread."""
        atexit.unregister(self.close)
        if not self.error:
            self._queue.put(None)
        self._thread.join(timeout)

    def _open(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        stem, n = self.path.stem, 1
        while True:
            try:
                return self.path.open("x", encoding="utf-8")
            except FileExistsError:
                n += 1
                self.path = self.path.with_name(f"{stem}-{n}{SUFFIX}")

    def _run(self) -> None:
        try:
            with self._open() as f:
                while (record := self._queue.get()) is not None:
                    f.write(json.dumps(record, default=str, separators=(",", ":")) + "\n")
                    if self._queue.empty():
                        f.flush()
        except (OSError, ValueError, TypeError) as e:
            self.error = f"{self.path.name}: {type(e).__name__}: {e}"
            while not self._queue.empty():      # nothing will write what waits
                self._queue.get()


def read(path: Path) -> list[dict[str, Any]]:
    """The records of the log at `path`, up to the first line that is not a
    whole one. A file that is no action log raises `ValueError`."""
    out: list[dict[str, Any]] = []
    with Path(path).open(encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                record = json.loads(line)
            except ValueError:
                break
            if not isinstance(record, dict):
                break
            out.append(record)
    if not out or out[0].get("schema") != SCHEMA:
        raise ValueError(f"{Path(path).name} is no {SCHEMA} log")
    return out
