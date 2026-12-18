"""Writing a file off the frame: a `Worker` that runs jobs in order on a thread of
its own, and `put`, a whole write through a temporary file beside it.

A leaf of the standard library."""

from __future__ import annotations

import threading
from collections import deque
from collections.abc import Callable
from pathlib import Path


def put(path: Path, text: str, tmp_name: str | None = None,
        still: Callable[[], bool] | None = None) -> None:
    """Whole, through a temporary file beside it; an OSError if not. `still`: asked before it
    takes the file's place, so a write outrun by a newer one doesn't land over it."""
    tmp = path.with_name(tmp_name or f"{path.name}.tmp")
    try:
        tmp.write_text(text)
        if still is not None and not still():
            tmp.unlink(missing_ok=True)
            return
        tmp.replace(path)
    except OSError:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise


class Worker:
    """Runs what it's given, in order, on a daemon thread that lasts as long as there is
    work. A thread stuck on a stalled disk holds up its own queue and nothing else."""

    def __init__(self, name: str):
        self.name = name
        self.queue: deque[Callable[[], None]] = deque()
        self.lock = threading.Lock()
        self.thread: threading.Thread | None = None

    def give(self, fn: Callable[[], None]) -> None:
        with self.lock:
            self.queue.append(fn)
            if self.thread is None:
                self.thread = threading.Thread(target=self._run, name=self.name, daemon=True)
                self.thread.start()

    def _run(self) -> None:
        while True:
            with self.lock:
                if not self.queue:
                    self.thread = None
                    return
                fn = self.queue.popleft()
            try:
                fn()
            except Exception:  # noqa: BLE001, S110 — each job says its own failures
                pass

    def wait(self, timeout: float | None) -> bool:
        """True when it has finished everything given, within `timeout`."""
        thread = self.thread
        if thread is not None:
            thread.join(timeout)
        return self.thread is None or not self.thread.is_alive()
