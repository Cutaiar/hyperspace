"""Syphon's servers on this Mac (`Directory`), for a process that has them read: the program that hands
them to the engine (`syphonsource`) and the panel (`media.syphonclient`).

Syphon keeps one list of servers a process, which it changes only on the *main* thread's run loop, as
servers announce themselves and retire: the panel's event poll spins that loop every frame, and the
program runs it itself. Reading the list waits for nothing, so any thread may. syphon-python's
`SyphonServerDirectory.servers` is never read: it spins the asking thread's run loop first, for up to
`run_loop_interval` (a second). `Directory` keeps its own copy of the list, taken again only once a
notification said that it changed.

**A server that comes back** has the same name and a new uuid. One that retired left the list as it
went; one whose process was killed never retires and stays in the list, and the clients it had still
say they are valid. So of the servers of one name the newest announced is read (`Directory.find`), and
one that refuses a client is never tried again (`Directory.refuse`). A killed server is also found
without a client: Syphon's clients reach a server through a CFMessagePort named by its uuid, which goes
with its process, so `Directory.sweep` looks that port up (``CFMessagePortCreateRemote``, no message
sent) for each server listed and refuses one whose port has been gone `MISSES` sweeps running (one that
comes back is let back). The program sweeps every `ALIVE_S`, so a killed app's feed leaves the list
within half a second."""

from __future__ import annotations

import contextlib
import importlib
import threading
import warnings
from collections.abc import Callable
from typing import Any

ALIVE_S = 0.1      # how often the listed servers' ports are looked up (`Directory.sweep`)
MISSES = 2         # sweeps running a server's port must be missing before it is refused


def quieten(objc: Any) -> None:
    """PyObjC warns of each pointer whose type it does not know, as a surface's is (`pointer`)."""
    warns = getattr(objc, "ObjCPointerWarning", None)
    if warns is not None:
        warnings.simplefilter("ignore", warns)


def pointer(surface: Any) -> int:
    """A surface as PyObjC hands it over: an opaque pointer, or an object where a framework that knows
    the type was loaded."""
    at = getattr(surface, "pointerAsInteger", None)
    return int(at if at is not None else importlib.import_module("objc").pyobjc_id(surface))


def _port_lookup() -> Callable[[str], bool] | None:
    """Whether a server's port is there, by its uuid (see the module); None
    where CoreFoundation cannot be imported."""
    try:
        cf = importlib.import_module("CoreFoundation")
    except ImportError:
        return None
    return lambda uuid: cf.CFMessagePortCreateRemote(None, uuid) is not None


class Directory:
    """The Syphon servers on this Mac, read from any thread without waiting
    (see the module). Made where its library may be imported, off the frame
    thread or at launch; `there(uuid)`, whether a server's port is there
    (default: CoreFoundation's lookup; none: no sweep); `heard` is called on
    the main thread as the list changes; `close` lets its observers go."""

    def __init__(self, *, there: Callable[[str], bool] | None = None) -> None:
        syphon, objc = importlib.import_module("syphon"), importlib.import_module("objc")
        self.heard: Callable[[], None] = lambda: None
        self._there = there if there is not None else _port_lookup()
        self._missed: dict[str, int] = {}            # uuid → sweeps running its port was not there
        self._swept: set[str] = set()                # the refused a sweep refused: let back if seen again
        self._describe = syphon.SyphonServerDescription.from_native
        self._pool = objc.autorelease_pool
        self._native = objc.lookUpClass("SyphonServerDirectory").sharedDirectory()
        self._servers: tuple[Any, ...] = ()       # oldest announced first
        self._refused: set[str] = set()           # uuids no client could reach
        self._lock = threading.Lock()
        self._moved = True                        # the list changed since `_servers` was taken
        self._observers = syphon.SyphonServerDirectory()     # for its observers only
        for said in syphon.SyphonServerNotification:
            self._observers.add_observer(said, self._changed)

    def _changed(self, _note: Any) -> None:
        """The main thread, inside the event poll, the list changed already."""
        self._moved = True
        self.heard()

    def servers(self) -> tuple[Any, ...]:
        """Every server's description (`uuid`, `name`, `app_name`) but the
        refused ones', the one announced last at the end."""
        if self._moved:
            with self._lock:
                self._moved = False               # first: a change while the list is read is read next time
                with self._pool():
                    listed = [self._describe(raw) for raw in self._native.servers()]
                self._refused &= {d.uuid for d in listed}
                self._servers = tuple(d for d in listed if d.uuid not in self._refused)
        return self._servers

    def find(self, match: Callable[[Any], bool]) -> Any:
        """The newest server whose description `match`es, or None."""
        return next((d for d in reversed(self.servers()) if match(d)), None)

    def named(self, server: str) -> Any:
        """The newest server called `server`, whichever app's (`find`)."""
        return self.find(lambda d: d.name == server)

    def refuse(self, uuid: str) -> None:
        """No client can reach the server `uuid`: its process is gone, and
        it is listed no more."""
        with self._lock:
            self._refused.add(uuid)
            self._moved = True

    def sweep(self) -> bool:
        """Each server listed whose port has been gone `MISSES` sweeps running
        refused, and one this refused whose port is there again let back
        (see the module); whether the list changed. Never on a frame thread: a lookup asks launchd."""
        there = self._there
        if there is None:
            return False
        changed = False
        for uuid in list(self._swept):
            if there(uuid):
                with self._lock:
                    self._swept.discard(uuid)
                    self._refused.discard(uuid)
                    self._moved = True
                changed = True
        for d in self.servers():
            if there(d.uuid):
                self._missed.pop(d.uuid, None)
                continue
            self._missed[d.uuid] = self._missed.get(d.uuid, 0) + 1
            if self._missed[d.uuid] >= MISSES:
                del self._missed[d.uuid]
                self._swept.add(d.uuid)
                self.refuse(d.uuid)
                changed = True
        return changed

    def close(self) -> None:
        with contextlib.suppress(Exception):
            self._observers.close()
