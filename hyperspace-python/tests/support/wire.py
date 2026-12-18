"""A headless engine serving the control API over ZeroMQ, its frames on a
thread of their own, for the tests and tools that drive it through a client
over the real socket."""

from __future__ import annotations

import contextlib
import shutil
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from hyperspace import devices, library, surface, undo
from support.undo import DT, boot

ROOT = Path(__file__).resolve().parents[2]
KINETIC_TUNNEL = ROOT / "loadable" / "kinetic" / "kinetic-tunnel.json"


class Engine:
    """`boot`'s deck with `patch` loaded, a `surface.Surface` on it, and a
    device registry whose first entry is the control server (`entry` merged
    over the defaults), then `more`, with the `ClientsDevice` last; `quit` is
    the host's door out an owner's ``quit`` asks. `start` runs frames on
    a thread at about `hz` (frame time advances `DT` a frame whatever the
    wall clock does); `held` stops them while a test reads the engine."""

    def __init__(self, home: Path, *, patch: Path | None = KINETIC_TUNNEL, entry: dict | None = None,
                 more: list[dict] | None = None, quit: Callable[[], None] | None = None):
        self.r = r = boot(home)
        if patch is not None:
            folder = Path(home) / library.LOADABLE / patch.parent.name
            folder.mkdir(parents=True, exist_ok=True)
            shutil.copy(patch, folder / patch.name)
            assert r.loaded_patch.load(f"{patch.parent.name}/{patch.stem}") == []
        r.undo.clear()
        # ipc paths are short: a folder of mode 0700 straight under the temp dir
        self.dir = Path(tempfile.mkdtemp(prefix="hs-"))
        self.api = surface.Surface(deck=r.deck)
        self.clients = surface.ClientsDevice(self.api)
        e = {"role": "control", "kind": "control", "enabled": True, "dir": str(self.dir), **(entry or {})}
        self.devices = devices.DeviceRegistry([e, *(more or [])], devices.Context(reg=r.reg, table=r.table, quit=quit))
        self.devices.clients = self.clients
        self.devices.open_all()
        self.control = self.devices.get("control")
        self.lock = threading.RLock()
        self.costs: list[float] = []            # the control device's poll, ms a frame
        self.reads: list[int] = []              # the requests it read a frame
        self.ingested: list[int] = []           # the ingest messages it read a frame
        self.ingest_costs: list[float] = []     # its ingest, ms a frame
        self.landing: list[float] = []          # the clients device's poll, ms a frame
        self.errors: list[str] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def frame(self) -> None:
        r = self.r
        with self.lock:
            r.t += DT
            r.clock.tick(r.t)
            t0 = time.perf_counter()
            self.devices.poll(DT, r.t, router=r.router, learn=r.learn)
            self.landing.append((time.perf_counter() - t0) * 1000.0)
            io = self.control.io
            self.costs.append(io.cost if io is not None else 0.0)
            self.reads.append(io.reads if io is not None else 0)
            self.ingested.append(io.ingested if io is not None else 0)
            self.ingest_costs.append(io.ingest_cost if io is not None else 0.0)
            if self.devices.error:
                self.errors.append(self.devices.error)
            self.devices.feed(r.router.sources)
            r.undo.tick(r.t)
            r.meta_undo.tick(r.t)
            r.router.modulate()
            r.reg.apply()

    def start(self, hz: float = 1000.0) -> Engine:
        def run() -> None:
            while not self._stop.is_set():
                self.frame()
                time.sleep(1.0 / hz)
        self._thread = threading.Thread(target=run, name="frames", daemon=True)
        self._thread.start()
        return self

    @contextlib.contextmanager
    def held(self) -> Iterator[SimpleNamespace]:
        """The engine between two frames: what a test may read or write."""
        with self.lock:
            yield self.r

    def frames(self, n: int, read: Callable[[SimpleNamespace], Any] | None = None) -> Any:
        """Wait until `n` more frames have run on the thread; `read(r)`,
        if given, is called before the next one and its answer returned."""
        with self.lock:
            k = len(self.costs)
        while True:
            with self.lock:
                if len(self.costs) >= k + n:
                    return read(self.r) if read is not None else None
            time.sleep(0.001)

    def close(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
        self.devices.close()
        undo.install(None)
        shutil.rmtree(self.dir, ignore_errors=True)
