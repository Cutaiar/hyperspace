"""The per-user engine: one Hyperspace on the system, started by
``hyperspace engine start`` and stopped by ``hyperspace engine stop``
(`cli`), serving the control API for every client that attaches.

Its files are runtime files, all in one folder per user, `folder()`:
``~/.hyperspace/control`` (the control server's own default folder), or
``$HYPERSPACE_ENGINE``. Each is written when the engine starts and removed
when it stops; none holds a choice, and none is for editing.

- ``engine.lock``: `flock`ed by the running engine for its whole life, its
  pid written in it. The kernel lets the lock go when the process ends,
  however it ends, so a lock file left by a crash holds nothing and the next
  start takes it. A pid alone is not trusted: a pid is reused.
- ``engine.log``: the engine's stdout and stderr, this run's. A clean stop
  removes it; one left by a crash or an engine that would not start stays
  until the next start writes it afresh.
- ``control.json`` for every client, ``owner.json`` (mode 0600) with the
  owner's token, which the command line reads, and the sockets: the control
  server's (`surface.wire.server`).

`pin` is the engine's own ``control`` entry over whatever the device list
says: the server on, in `folder`, with an owner token. The user's own
``control`` entry gives it its role, transport and admitted roles.

A leaf: the standard library only, so the command line imports it without
the engine."""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import sys
import time
from pathlib import Path

ENV = "HYPERSPACE_ENGINE"
HOME = "~/.hyperspace/control"
LOCK = "engine.lock"
LOG = "engine.log"
OWNER = "owner.json"
DISCOVERY = "control.json"
ROLE = "control"
HOLD_S = 0.25           # how long `hold` tries for the lock: a `holder` looking holds it a moment

TAKEN_WORDS = ("an engine already runs (pid {pid}); `hyperspace engine stop` stops it, "
               "`hyperspace engine status` says where it serves")
NO_DISPLAY_WORDS = ("{what}. On a Mac an engine needs someone logged in at the Mac, for its "
                    "window server, even with no window shown: log in there (not only over "
                    "SSH), then start it again")


def folder() -> Path:
    """The engine's runtime folder: ``$HYPERSPACE_ENGINE``, else ``~/.hyperspace/control``.
    Not created."""
    raw = os.environ.get(ENV)
    return Path(raw).expanduser() if raw else Path(HOME).expanduser()


def control_dir(base: Path | None = None) -> Path:
    """The control server's folder: the engine's runtime folder itself."""
    return folder() if base is None else Path(base)


def log_path(base: Path | None = None) -> Path:
    return (folder() if base is None else Path(base)) / LOG


def alive(pid: object) -> bool:
    """`pid` names a process that runs: one that has ended but is not yet reaped
    (a zombie, whose parent has not waited for it) does not."""
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return True
    return stat.rsplit(")", 1)[-1].split()[:1] != ["Z"]


def _made(base: Path) -> Path:
    if not base.exists():
        base.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        base.mkdir(mode=0o700)
    return base


def _pid_in(path: Path) -> int | None:
    try:
        raw = path.read_text().strip()
    except OSError:
        return None
    return int(raw) if raw.isdigit() else None


class Held:
    """The engine's lock, held: `release` once, at the exit."""

    def __init__(self, path: Path, fd: int):
        self.path, self.fd = path, fd

    def release(self, keep_log: bool = False) -> None:
        """The log removed (unless `keep_log`: it says why the engine did not
        run) and the lock file, while the lock is still held; then let go."""
        fd, self.fd = self.fd, -1
        if fd < 0:
            return
        if not keep_log:
            with contextlib.suppress(OSError):
                (self.path.parent / LOG).unlink()
        with contextlib.suppress(OSError):
            if os.fstat(fd).st_ino == os.stat(self.path).st_ino:
                self.path.unlink()
        os.close(fd)


def hold(base: Path | None = None) -> Held | str:
    """The engine's lock taken for this process, or the words why not (another
    engine holds it). A `holder` looking takes the lock shared for a moment, so
    the lock is tried for `HOLD_S`. A lock file unlinked by an engine quitting
    between this open and the lock is opened again, so two engines never hold
    two files."""
    base = _made(folder() if base is None else Path(base))
    path = base / LOCK
    end = time.monotonic() + HOLD_S
    while True:
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            if time.monotonic() < end:
                time.sleep(0.01)
                continue
            return TAKEN_WORDS.format(pid=_pid_in(path) or "unknown")
        try:
            same = os.fstat(fd).st_ino == os.stat(path).st_ino
        except FileNotFoundError:
            same = False
        if same:
            break
        os.close(fd)
    os.ftruncate(fd, 0)
    os.write(fd, f"{os.getpid()}\n".encode())
    return Held(path, fd)


def holder(base: Path | None = None) -> int | None:
    """The pid of the engine that holds the lock now, None when none does."""
    path = (folder() if base is None else Path(base)) / LOCK
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return None
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except OSError:
        return _pid_in(path) or -1
    else:
        fcntl.flock(fd, fcntl.LOCK_UN)
        return None
    finally:
        os.close(fd)


def owner(base: Path | None = None) -> dict | None:
    """What the engine wrote for its owner (`OWNER`): its pid, its token and its
    command endpoint; None with none, or one that will not read."""
    try:
        got = json.loads((control_dir(base) / OWNER).read_text())
    except (OSError, ValueError):
        return None
    return got if isinstance(got, dict) else None


def leftovers(pid: int, base: Path | None = None) -> list[Path]:
    """The files an engine of `pid` left when it ended without its teardown:
    its discovery files and their sockets, and the lock file, removed."""
    gone: list[Path] = []
    ctl = control_dir(base)
    for name in (DISCOVERY, OWNER):
        path = ctl / name
        try:
            doc = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(doc, dict) or doc.get("pid") != pid:
            continue
        for key in ("cmd", "events", "feed"):
            addr = doc.get(key)
            if isinstance(addr, str) and addr.startswith("ipc://"):
                sock = Path(addr.removeprefix("ipc://"))
                with contextlib.suppress(OSError):
                    sock.unlink()
                    gone.append(sock)
        with contextlib.suppress(OSError):
            path.unlink()
            gone.append(path)
    lock = (folder() if base is None else Path(base)) / LOCK
    if _pid_in(lock) == pid and holder(base) is None:
        with contextlib.suppress(OSError):
            lock.unlink()
            gone.append(lock)
    return gone


def pin(entries: list[dict], base: Path | None = None) -> list[dict]:
    """`entries` with the engine's ``control`` entry in place of every entry of
    kind ``control``: on, in `folder`, with an owner token; the first such
    entry's role, transport and roles kept, and it stays where it was listed.
    Another kind's entry under that role gives it up. A list it made comes
    back as it is."""
    mine = [e for e in entries if e.get("kind") == "control"]
    first = mine[0] if mine else {}
    pinned = {"role": first.get("role", ROLE), "kind": "control", "enabled": True,
              "dir": str(control_dir(base)), "owner": True}
    for key in ("transport", "roles"):
        if key in first:
            pinned[key] = first[key]
    def kept(e: dict) -> bool:
        return e.get("kind") != "control" and e.get("role") != pinned["role"]

    out = [dict(e) for e in entries if kept(e)]
    at = sum(1 for e in entries[:entries.index(first)] if kept(e)) if mine else len(out)
    out.insert(at, pinned)
    return out


def no_display(what: str) -> str:
    """`what` went wrong opening the windows: on a Mac, what an engine needs."""
    return NO_DISPLAY_WORDS.format(what=what) if sys.platform == "darwin" else what
