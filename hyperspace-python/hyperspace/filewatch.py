"""Files watched for edits by a small process of their own, so the frame
thread stats none of them while nothing changes.

A `stat` lets go of the interpreter lock, and with another thread running
Python the caller waits up to the switch interval to get it back: hundreds
of them in a frame are a hitch, on whichever thread they run. So the looking
is done by another interpreter. This module run as a script (`main`) is that
process: it holds a list of files and folders for each name it is given,
stats them every `LOOK_S`, and writes one line when a name's files moved.

**What a consumer does.** `serial(key, entries)` answers where `key`'s files
stand: a value that differs from the last one after any change to them, or
None when nobody is looking for it. A consumer keeps the value it last looked
at, asked *before* it looked, and does its own scan only when the answer is
None or another value::

    at = filewatch.serial("fx", entries)
    if at is not None and at == self._looked:
        return              # nothing moved
    ...                     # stat, compare and reload, here on this thread
    self._looked = at       # once its stats are taken

The line only says *look*: what changed, whether it is an edit or the app's
own write, and what to do about it stay the consumer's to decide from its own
scan. `entries` (`files`, `folder`) may name more than the consumer reads,
which costs it a scan that finds nothing, never less.

**No change is lost between the two lookers.** New or different `entries` are
sent to the process, and `serial` is None until it has scanned them once; its
first line then counts as a change, so the consumer scans once more after the
process's first scan. Every later change is seen by the process against that.

**When the process is not there** (`start` never called, as in a test or a
tool; it would not start; it died) `serial` is None, and every consumer looks
for itself at its own pace.

**Its end.** It reads its stdin and goes at end of file, which it also reads
when the engine ends however it ends, and it goes when its parent is no longer
the engine. It is in a session of its own, so a terminal's Ctrl-C is the
engine's, which stops it (`close`).

**The threads.** ``file-watch`` starts the process and writes to it, so a full
pipe never holds the frame; ``file-watch-heard`` reads its lines. Both sleep
while nothing changes. The process runs the code it was started with: a save
of this file reaches it at the next launch.

A leaf: the standard library alone, as the process imports nothing else."""

from __future__ import annotations

import json
import os
import select
import sys
import time
from collections.abc import Callable, Iterable
from typing import Any

LOOK_S = 0.25           # how often the process looks at the files
CLOSE_S = 0.3           # how long `close` waits for it to go, before a kill

Entry = tuple           # (path,) a file; (path, suffix, first, last, links, hidden) a folder
Entries = tuple[Entry, ...]
Serial = tuple[int, int]


def files(paths: Iterable[str | os.PathLike[str]]) -> Entries:
    """Each of `paths`, a file that may not be there."""
    return tuple((os.fspath(p),) for p in paths)


def folder(path: str | os.PathLike[str], suffix: str, first: int = 0, last: int | None = 0, *,
           links: bool = True, hidden: bool = False) -> Entries:
    """The files ending in `suffix` from `first` to `last` folders below
    `path` (0: in `path` itself; `last` None: every folder down). `links`:
    folders reached through a link are entered; `hidden`: dot-named ones are."""
    return ((os.fspath(path), suffix, first, -1 if last is None else last, links, hidden),)


# ---- the looking: what the process runs ----

def scan(entries: Iterable[Any]) -> dict[str, int]:
    """Every file `entries` name that is there → its modified time in ns."""
    out: dict[str, int] = {}
    for e in entries:
        if len(e) == 1:
            try:
                out[e[0]] = os.stat(e[0]).st_mtime_ns
            except OSError:
                pass
        else:
            _scan_folder(out, e[0], 0, *e[1:])
    return out


def _scan_folder(out: dict[str, int], path: str, depth: int, suffix: str, first: int, last: int,
                 links: bool, hidden: bool) -> None:
    try:
        with os.scandir(path) as it:
            found = list(it)
    except OSError:
        return
    for d in found:
        try:
            if depth >= first and d.name.endswith(suffix):
                out[d.path] = d.stat().st_mtime_ns
            if ((last < 0 or depth < last) and (hidden or not d.name.startswith("."))
                    and d.is_dir(follow_symlinks=links)):
                _scan_folder(out, d.path, depth + 1, suffix, first, last, links, hidden)
        except OSError:
            pass


def main(argv: list[str]) -> int:
    """The process: `argv` is the engine's pid and the seconds between looks.
    Reads ``{"key", "gen", "entries"}`` lines from stdin, writes ``[key, gen]``
    lines to stdout: one once a key's entries are first scanned, one at every
    look that finds them changed."""
    parent, period = int(argv[0]), float(argv[1])
    held: dict[str, list[Any]] = {}         # key → [gen, entries, the last scan]
    waiting = b""
    due = time.monotonic() + period

    def say(key: str) -> None:
        sys.stdout.write(json.dumps([key, held[key][0]]) + "\n")
        sys.stdout.flush()

    try:
        while os.getppid() == parent:
            if select.select([0], [], [], max(0.0, due - time.monotonic()))[0]:
                got = os.read(0, 1 << 16)
                if not got:
                    break
                *lines, waiting = (waiting + got).split(b"\n")
                for line in lines:
                    doc = json.loads(line)
                    held[doc["key"]] = [doc["gen"], doc["entries"], scan(doc["entries"])]
                    say(doc["key"])
            if time.monotonic() >= due:
                for key, h in held.items():
                    now = scan(h[1])
                    if now != h[2]:
                        h[2] = now
                        say(key)
                due = time.monotonic() + period
    except BrokenPipeError:
        os.dup2(os.open(os.devnull, os.O_WRONLY), 1)    # so the interpreter's own flush says nothing
    return 0


# ---- the engine's side ----

class Watch:
    """The process and what it has said (see the module). `serial` is the
    frame thread's: dict reads, no system call. `period` is the seconds
    between the process's looks."""

    def __init__(self, period: float = LOOK_S):
        import queue
        import threading

        self.period = period
        self.asks: Any = queue.SimpleQueue()        # (key, gen, entries) to send; None: stop
        self.held: dict[str, tuple[int, Entries]] = {}
        self.heard: dict[str, Serial] = {}          # key → (gen, lines heard for it)
        self.gen = 0
        self.up = False                             # the process is there to be asked
        self.closing = False
        self.proc: Any = None
        self.thread = threading.Thread(target=self._run, name="file-watch", daemon=True)

    def start(self) -> Watch:
        self.up = True
        self.thread.start()
        return self

    def serial(self, key: str, entries: Entries) -> Serial | None:
        """Where `key`'s files stand (see the module); `entries` that differ
        from the last ones asked for `key` take their place."""
        if not self.up:
            return None
        held = self.held.get(key)
        if held is None or held[1] != entries:
            self.gen += 1
            self.held[key] = (self.gen, entries)
            self.asks.put((key, self.gen, entries))
            return None
        at = self.heard.get(key)
        return at if at is not None and at[0] == held[0] else None

    def close(self) -> None:
        """Stop the process and wait for it, `CLOSE_S` and then a kill."""
        self.up, self.closing = False, True
        self.asks.put(None)
        if self.thread.is_alive():
            self.thread.join(2 * CLOSE_S)

    # ---- the threads ----

    def _run(self) -> None:
        import subprocess
        import threading

        try:
            proc: Any = subprocess.Popen(
                [sys.executable, "-I", "-S", os.path.abspath(__file__), str(os.getpid()), str(self.period)],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, start_new_session=True)
            self.proc = proc
        except OSError as e:
            self._lost(f"did not start ({e})")
            return
        threading.Thread(target=self._hear, args=(proc.stdout,), name="file-watch-heard", daemon=True).start()
        try:
            while (ask := self.asks.get()) is not None:
                key, gen, entries = ask
                proc.stdin.write(json.dumps({"key": key, "gen": gen, "entries": entries}).encode() + b"\n")
                proc.stdin.flush()
        except OSError:
            pass                    # it is gone: `_hear` reads that and says it
        try:
            proc.stdin.close()
        except OSError:
            pass
        try:
            proc.wait(CLOSE_S)
        except subprocess.TimeoutExpired:       # stuck in a `stat`, on a drive that went
            proc.kill()
            try:
                proc.wait(CLOSE_S)
            except subprocess.TimeoutExpired:
                pass

    def _hear(self, lines: Any) -> None:
        for line in lines:
            key, gen = json.loads(line)
            at = self.heard.get(key)
            self.heard[key] = (gen, at[1] + 1 if at is not None and at[0] == gen else 1)
        if not self.closing:
            self._lost("ended")
            self.asks.put(None)     # `_run` reaps it

    def _lost(self, why: str) -> None:
        self.up = False
        print(f"file watch: its process {why}; the frame looks for edits itself", file=sys.stderr, flush=True)


# the app's one watch, kept through a reload of this module
_watch: Watch | None = globals().get("_watch")


def start(period: float = LOOK_S) -> Watch:
    """The app's watch, started: what `serial` answers from until it is closed."""
    global _watch
    _watch = Watch(period).start()
    return _watch


def serial(key: str, entries: Entries | Callable[[], Entries]) -> Serial | None:
    """The app's watch asked where `key`'s files stand (`Watch.serial`); None
    with no watch. `entries` may be a function, called only when there is one."""
    if _watch is None or not _watch.up:
        return None
    return _watch.serial(key, entries() if callable(entries) else entries)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
