"""What a file both Macs share needs, whatever it holds: the worker no
stalled Drive can hold up, a whole write, and a stat that says a folder has gone. `devicelist`
and `displays` each keep their own merge and their own words. No GL, no imgui, nothing of the
package.
"""

from __future__ import annotations

import itertools
import json
import threading
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path

OK, ABSENT, GONE, BAD, SAME = "ok", "absent", "gone", "bad", "same"
RACY_S = 2.0        # an mtime this close to now may be shared by the next write (FAT's tick is 2 s)
_racy = itertools.count()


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


def stat(path: Path, root: Path) -> tuple:
    """(mtime, size), or (`ABSENT`,) in a folder that is there, or (`GONE`,) with none.

    Two writes of one size within one tick of the file system's clock leave one (mtime,
    size), so a stat taken within `RACY_S` of the mtime can't say the file is unchanged: it
    carries a number no other stat has, and the next look reads the file."""
    try:
        st = path.stat()
    except OSError:
        return (ABSENT if root.is_dir() else GONE,)
    if abs(time.time_ns() - st.st_mtime_ns) < RACY_S * 1e9:
        return st.st_mtime_ns, st.st_size, next(_racy)
    return st.st_mtime_ns, st.st_size


def library_root(path: str, hold: bool, copy: Path, home: Path, file: str) -> tuple[Path, bool]:
    """(the library, whether to stay off it). `path` is the config's library path; `hold`: the
    config didn't read, so a "" there says nothing. Then it's where this Mac's copy says it last
    was. With no copy that says, and no `file` (the shared file's name) in the home to show
    that the library is the home, this launch doesn't know: the home is no stand-in, as what's
    written there is lost on the next good launch, so it stays on the copy alone."""
    if path:
        return Path(path), False
    if not hold:
        return home, False
    try:
        doc = json.loads(copy.read_bytes().decode("utf-8"))
        known = doc.get("library") if isinstance(doc, dict) else None
    except (OSError, ValueError, RecursionError):
        known = None
    if isinstance(known, str) and known:
        return Path(known), False
    return home, not (home / file).exists()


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
