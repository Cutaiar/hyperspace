"""Syphon in: another app on this Mac — Resolume, VDMX, a
TouchDesigner window — as `syphon:<app>/<server>` sources, zero-copy.

Syphon hands over a GL texture in our own context, so a frame here is a
texture `MediaFrame` (no pixels) and never touches the CPU.

- **The servers** (`Directory`): Syphon keeps one list of servers a process,
  which it changes only on the *main* thread's run loop, as servers announce
  themselves and retire; the window system's event poll spins that loop every
  frame. Reading the list waits for nothing, so any thread may, the frame
  thread among them. syphon-python's `SyphonServerDirectory.servers` is never
  read: it spins the asking thread's run loop first, for up to
  `run_loop_interval` (a second), which on the frame thread is a frame that
  long and on any other hears nothing. `Directory` keeps its own copy of the
  list, taken again only once a notification said that it changed.
- **The client** (`SyphonSource.gl_poll`, the frame thread only, with the
  render context current — the renderer's `MediaTextures` calls it): the
  client is made there, and `new_frame_image` / `textureName()` are read
  there, as Syphon requires. A frame is read when the client's
  `has_new_frame` is up: it compares the seed of the server's surface with the
  one last read, so a frame shows the moment its pixels are there, whether or
  not its signal has come, and a surface that did not change is never copied
  again. The client's new-frame callback runs on a Syphon thread and only
  counts (`signalled`) and tells the time (`heard`). The
  image object is kept while its texture may be sampled. Letting the
  client go (`release`, `inline`) runs on the frame thread too, in the
  kind's `poll`, so the context is never used from two threads.

**A server that comes back** has the same name and a new uuid. One that
retired left the list as it went; one whose process was killed never retires
and stays in the list, and the clients it had still say they are valid. So of
the servers of one name the newest announced is read (`Directory.find`), and
one that refuses a client is never tried again (`Directory.refuse`). A killed
server is also found without a client: Syphon's clients reach a server
through a CFMessagePort named by its uuid, which goes with its process, so
`Directory.sweep` looks that port up (``CFMessagePortCreateRemote``, no
message sent) for each server listed, but this process's own app's, and
refuses one whose port has been gone `MISSES` sweeps running (one that comes
back is let back); a
daemon thread (``syphon-alive``) sweeps every `ALIVE_S`, off the frame
thread, and the kind scans again at its next poll when one went, so the feed
leaves the list within about a second of its app. The next
`gl_poll` sees the new uuid and makes a new client; the old server's last
image is kept until the new one's first.

The texture is the size the server publishes; `CAP_LIVE` caps the CPU feeds
only."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from typing import Any

from . import live
from .frame import TEX_RECT, MediaFrame

ALIVE_S = 0.4      # how often the listed servers' ports are looked up (`Directory.sweep`)
MISSES = 2         # sweeps running a server's port must be missing before it is refused


def _own_apps() -> frozenset[str]:
    """The names this process's own servers say as their app (Syphon's
    ``app_name``), as AppKit and Foundation give them; none where neither can."""
    names = set()
    try:
        names.add(str(live.need("AppKit").NSRunningApplication.currentApplication().localizedName()))
    except Exception:  # noqa: BLE001, S110 — no AppKit: the next name, or none
        pass
    try:
        names.add(str(live.need("Foundation").NSProcessInfo.processInfo().processName()))
    except Exception:  # noqa: BLE001, S110 — no Foundation: none
        pass
    return frozenset(names)


def _port_lookup() -> Callable[[str], bool] | None:
    """Whether a server's port is there, by its uuid (see the module); None
    where CoreFoundation cannot be imported."""
    try:
        cf = live.need("CoreFoundation")
    except live.Fault:
        return None
    return lambda uuid: cf.CFMessagePortCreateRemote(None, uuid) is not None


class Directory:
    """The Syphon servers on this Mac, read from any thread without waiting
    (see the module). Made where its library may be imported, off the frame
    thread or at launch; `there(uuid)`, whether a server's port is there
    (default: CoreFoundation's lookup; none: no sweep); `close` lets its
    observers and its sweeps go."""

    def __init__(self, *, there: Callable[[str], bool] | None = None) -> None:
        syphon, objc = live.need("syphon"), live.need("objc")
        self._there = there if there is not None else _port_lookup()
        self._stop: threading.Event | None = None    # set: the sweeps (`watch`) end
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
        (see the module); whether the list changed. A server of this process's
        own app is never looked up: its port is this process's. Never on the
        frame thread: a lookup asks launchd."""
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
        mine = _own_apps()
        for d in self.servers():
            if d.app_name in mine or there(d.uuid):
                self._missed.pop(d.uuid, None)
                continue
            self._missed[d.uuid] = self._missed.get(d.uuid, 0) + 1
            if self._missed[d.uuid] >= MISSES:
                del self._missed[d.uuid]
                self._swept.add(d.uuid)
                self.refuse(d.uuid)
                changed = True
        return changed

    def watch(self, went: Callable[[], None], every: float = ALIVE_S) -> None:
        """`sweep` every `every` s on a daemon thread, `went()` called when a
        server went; until `close`."""
        if self._there is None or self._stop is not None:
            return
        stop = self._stop = threading.Event()

        def run() -> None:
            while not stop.wait(every):
                try:
                    if self.sweep():
                        went()
                except Exception:  # noqa: BLE001, S112 — a lookup that fails is tried at the next sweep
                    continue

        threading.Thread(target=run, name="syphon-alive", daemon=True).start()

    def close(self) -> None:
        stop = getattr(self, "_stop", None)       # (a directory made before a hot reload has none)
        if stop is not None:
            stop.set()
        live._quiet(self._observers.close)


class SyphonSource(live.LiveSource):
    """One Syphon server, read by `gl_poll` on the frame thread. `lookup()`
    is the server's description now (None while gone); it is asked every
    poll, so it must not wait. `refuse(uuid)`, when given, is told of a
    server no client can reach, so `lookup` passes it over. `still`: a
    server that sends nothing new keeps its frame for as long as it is
    there, instead of `HOLD_S`.
    `heard(t)`, when given, is told each signal's time on `clock`, on
    Syphon's thread (`media.remote.Pace`)."""

    inline = True

    def __init__(self, sid: str, lookup: Callable[[], Any], *, clock=time.monotonic,
                 still: bool = False, heard=None, refuse: Callable[[str], None] | None = None):
        super().__init__(sid, None, kind="syphon", clock=clock)
        self.lookup = lookup
        self.still = still
        self.heard = heard
        self.refuse = refuse
        self.signalled = 0          # new frames the server signalled, counted on Syphon's thread
        self._new_at = 0.0          # when the surface was last seen changed
        self._client: Any = None
        self._uuid = ""
        self._img: Any = None
        self._retry_at = 0.0

    def _start(self) -> None:
        self._thread = self       # no thread: the client is made by the next gl_poll

    def _detach(self):
        self._thread, self._opened_at = None, None
        return self._drop

    def _drop(self, timeout: float = 0.0) -> None:
        cl, self._client, self._uuid = self._client, None, ""
        self._latest.put(None)      # its texture goes with the image
        self._img = None
        if cl is not None:
            live._quiet(cl.stop)

    def _flag(self, _client) -> None:
        """Syphon's thread: a new frame is there. A count and its time, nothing else."""
        self.signalled += 1
        if self.heard is not None:
            self.heard(self.clock())

    def _connect(self, desc: Any) -> None:
        """A client of `desc`'s server in place of the one there is, whose
        image stays (its frame may still be drawn) until the new client's
        first. One that cannot be made, or whose server is gone, changes
        nothing."""
        now = self.clock()
        if now < self._retry_at:
            return
        try:
            cl = live.need("syphon").SyphonOpenGLClient(desc, new_frame_handler=self._flag)
        except Exception as e:  # noqa: BLE001 — said, and tried again
            self._fault = live._said(e)
            self._retry_at = now + live.RETRY_S
            return
        if not cl.is_valid:
            live._quiet(cl.stop)
            if self.refuse is not None:
                self.refuse(desc.uuid)
            else:
                self._retry_at = now + live.RETRY_S
            return
        old, self._client, self._uuid = self._client, cl, desc.uuid
        if old is not None:
            live._quiet(old.stop)

    def latest(self) -> MediaFrame | None:
        """The newest frame while it is held: under `HOLD_S` old or, for a
        `still` source, while its server is there."""
        if not self.still:
            return super().latest()
        cl = self._client
        return self._latest.get() if cl is not None and cl.is_valid else None

    def gl_poll(self) -> MediaFrame | None:
        """The frame thread, the render context current: the newest frame
        as a texture, the same `MediaFrame` until the server's surface
        changes, held as `latest` says."""
        if self._thread is None:
            return None
        desc = self.lookup()
        cl = self._client
        if desc is not None and (cl is None or desc.uuid != self._uuid or not cl.is_valid):
            self._connect(desc)
        cl = self._client
        if cl is not None:
            new = cl.has_new_frame         # before the read, which lowers it
            if new:
                self._new_at = self.clock()
            img = cl.new_frame_image if new else None
            if img is not None:
                sz = img.textureSize()
                self._img = img
                self._n += 1
                self._latest.put(MediaFrame(None, self._new_at, self._n,
                                            texture=int(img.textureName()),
                                            tex_size=(int(sz.width), int(sz.height)),
                                            tex_target=TEX_RECT))   # an IOSurface's
                self._fault = ""
        return self.latest()


def _sid(desc: Any) -> str:
    """The source id of a server's description."""
    return f"syphon:{desc.app_name}/{desc.name}"


class SyphonKind(live.LiveKind):
    """The Syphon servers on this Mac as sources (see the module docstring).
    A scan lists them; a source finds its server in the `Directory` itself,
    so one that comes back is read at the next frame, not the next scan."""

    kind = "syphon"
    lib = "syphon"

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._dir: Directory | None = None      # made by the first scan, which imports the library
        self._named: set[str] = set()     # the sources `named` made, kept past the scans

    def discover(self) -> dict[str, object]:
        d = self._dir
        if d is None:
            d = Directory()
            with self._lock:
                if not self._on:          # closed while this scan was importing
                    d.close()
                    return {}
                self._dir = d
            d.watch(self._soon)
        return {_sid(s): s for s in d.servers()}

    def _soon(self) -> None:
        """The sweep's thread: a server went, so the next `poll` scans. One assignment."""
        self._scanned = None

    def source(self, sid: str) -> SyphonSource:
        return self._reader(sid, lambda d: _sid(d) == sid)

    def _reader(self, sid: str, match: Callable[[Any], bool]) -> SyphonSource:
        """A source of the newest server that `match`es: none before the first scan."""
        return SyphonSource(sid, lambda: None if self._dir is None else self._dir.find(match),
                            clock=self.clock, refuse=self._refuse)

    def _refuse(self, uuid: str) -> None:
        if self._dir is not None:
            self._dir.refuse(uuid)

    def named(self, server: str) -> SyphonSource:
        """A source on the server called `server`, whichever app publishes
        it: a picture published under a name the control API handed out (`media.shared`), the GRAPH canvas
        of a panel in another process among them (`media.panel`). One per
        name, kept among the kind's sources, so it is opened by its
        holders and let go by the kind's `poll` as a scanned one is."""
        sid = f"syphon:{server}"
        with self._lock:
            src = self._sources.get(sid)
            if not isinstance(src, SyphonSource):
                src = self._sources[sid] = self._reader(sid, lambda d: d.name == server)
            self._named.add(sid)
        return src

    def forget(self) -> None:
        with self._lock:              # against a scan making the directory now (`discover`)
            d, self._dir = self._dir, None
        if d is not None:
            d.close()
