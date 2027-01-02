"""The style worker: the Style effect's network (`stylenet`) in a process of
its own, a `stylehook.Source`.

- **A process, not a thread**: the network's Python would hold the engine's
  interpreter lock against the frame thread, and one that dies costs the show
  its style and nothing else. It is spawned by the first picture (torch is
  imported there and nowhere else), ended after `IDLE_S` with none, and
  spawned again by the next; one that dies is said and spawned again, no
  sooner than `RETRY_S`.
- `submit` never waits: it keeps the newest picture for this worker's thread,
  which copies it into shared memory, tells the process and copies its answer
  out. Newest wins; nothing queues.
- `lend` moves the worker to the other deck: a job for the deck before
  publishes nothing, and the network keeps nothing of its pictures.

    "style": {
      "enabled": true       false: the effect passes its picture through
      "device": "auto"      "auto" (an AMD or NVIDIA GPU, Apple's, the CPU), "cuda"
                            (AMD's too: ROCm's torch calls it that), "mps", "cpu"
      "precision": "fp32"   or "fp16"
      "weights_dir": ""     where the network's weights go; "" = <library home>/weights,
                            a relative path is in the library home
    }
"""

from __future__ import annotations

import collections
import multiprocessing
import statistics
import sys
import threading
import time
from collections.abc import Callable
from multiprocessing.shared_memory import SharedMemory
from pathlib import Path
from typing import Any

import numpy as np

IDLE_S = 60.0       # no picture for this long: the process ends, and its GPU memory with it
RETRY_S = 15.0      # a process that failed is not started again sooner
CLOSE_S = 2.0       # close() waits this long for the thread and for the process
NEEDS = ("torch", "torchvision", "diffusers", "transformers", "safetensors")    # what is installed with it
SETUP = "run `uv sync`, then launch with `uv run hyperspace`"


class Said(Exception):
    """Why there is no picture, in the words a person reads."""


def open_look(cfg: dict[str, Any], say: Callable[[str], None]) -> tuple[Any, str]:
    """The network, and what it runs on in a word (in the worker's process)."""
    from . import stylenet

    look = stylenet.load(Path(cfg["weights_dir"]), cfg["device"], cfg["precision"], say)
    return look, {"cuda": "GPU", "mps": "GPU", "cpu": "CPU"}[look.device.type]


def _why(e: BaseException) -> str:
    if isinstance(e, Said):
        return str(e)
    if isinstance(e, ModuleNotFoundError) and (e.name or "").split(".")[0] in NEEDS:
        return f"{e.name} is not installed: {SETUP}"
    return f"{type(e).__name__}: {e}"[:160]


def _bytes(shared: SharedMemory, n: int) -> np.ndarray:
    """The first `n` bytes of `shared`, as an array over them."""
    return np.ndarray((n,), np.uint8, shared.buf)


def _answer(look: Any, shared: SharedMemory, job: dict[str, Any]) -> None:
    """The job in `shared` drawn, its answer in the picture's place."""
    (w, h), s = job["size"], job["side"]
    # GL's rows run up: the network is shown the picture the right way up
    a = _bytes(shared, (h + s) * w * 4).reshape(h + s, w, 4)
    out = look.frame(a[:h][::-1].copy(), a[h:, :s][::-1].copy(), job)
    a[:h] = np.asarray(out.cpu() if hasattr(out, "cpu") else out)[::-1]


def serve(conn: Any, cfg: dict[str, Any], make: Callable[..., tuple[Any, str]]) -> None:
    """The process: `make`'s look over each job, ``(memory, bytes, job)`` →
    ``("done", ms, device)`` or ``("error", why)``, with ``("say", words)`` while it
    loads; the answer goes back in the same memory. None ends it."""
    look, device, shared, run, printed = None, "", None, None, ""
    try:
        while (msg := conn.recv()) is not None:
            name, job = msg
            try:
                if look is None:
                    look, device = make(cfg, lambda words: conn.send(("say", words)))
                if shared is None or shared.name != name:
                    if shared is not None:
                        shared.close()
                    shared = SharedMemory(name)
                if run != job["run"]:
                    look.forget()
                    run = job["run"]
                t = time.perf_counter()
                _answer(look, shared, job)
                conn.send(("done", (time.perf_counter() - t) * 1e3, device))
            except Exception as e:  # noqa: BLE001 — said on the node; the process goes on
                conn.send(("error", _why(e)))           # raises, and ends it, when nobody listens
                if _why(e) != printed:
                    printed = _why(e)
                    print(f"style: {printed}", file=sys.stderr)
    except (EOFError, OSError, KeyboardInterrupt):
        pass
    finally:
        if shared is not None:
            shared.close()


class StyleWorker:
    """The effect's `stylehook.Source` (the module's words). `make` stands in for
    the network in a test: a function its process can import."""

    NAME = "style"                  # its config section, its thread and its process, and what it calls itself
    SERVE = staticmethod(serve)     # what its process runs

    def __init__(self, cfg: dict[str, Any] | None = None, *, make: Callable[..., tuple[Any, str]] = open_look):
        from . import library
        from .config import DEFAULTS

        c = {**DEFAULTS[self.NAME], **(cfg or {})}
        folder = str(c["weights_dir"] or "")
        self.cfg = {**c, "weights_dir": str(library.home() / Path(folder or "weights").expanduser())}
        self.make = make
        self.lent = 0
        self.drops = 0
        self.error = ""
        self.said = ""
        self.device = ""
        self.note = ""          # what the process says beside its rate
        self.starts = 0
        self._cv = threading.Condition()
        self._pending: tuple[bytes, int, dict[str, Any]] | None = None
        self._latest: tuple[np.ndarray, int] | None = None
        self._stop = False
        self._retry = 0.0
        self._times: collections.deque[tuple[float, float]] = collections.deque(maxlen=120)
        self._process: Any = None
        self._conn: Any = None
        self._shared: SharedMemory | None = None
        self._thread = threading.Thread(target=self._run, name=self.NAME, daemon=True)

    # ---- the frame thread's ----

    def ready(self) -> bool:
        """A picture handed over now is the next one drawn."""
        return self._pending is None and not self._stop and time.monotonic() >= self._retry

    def submit(self, pixels: bytes, index: int, job: dict[str, Any]) -> None:
        """The two pictures (rows running up: the picture, ``size``, then the patch's
        square, ``side``) and the knobs. Never waits; one still waiting is dropped."""
        with self._cv:
            if self._stop:
                return
            self.drops += self._pending is not None
            self._pending = (pixels, index, {**job, "run": (self.lent, job.get("since", 0))})
            if self._thread.ident is None:
                self._thread.start()
            self._cv.notify()

    def latest(self) -> tuple[np.ndarray, int] | None:
        """The newest answer, (h, w, 4) uint8 with its rows running up, and the
        index it answers."""
        return self._latest

    def lend(self, reg: Any = None) -> None:
        """The worker is another deck's now (`reg`, its registry: unread)."""
        with self._cv:
            self.lent += 1
            self._pending = self._latest = None

    def words(self) -> str:
        """What the node says of it: what is wrong, what it waits for, or its rate."""
        if self.error or self.said:
            return self.error or self.said
        got = list(self._times)
        rate = f"{statistics.median(ms for _, ms in got[-30:]):.0f} ms a picture on the {self.device}" if got else ""
        return f"{rate} · {self.note}" if self.note else rate

    def stats(self) -> dict[str, Any]:
        now = time.perf_counter()
        got = [ms for t, ms in list(self._times) if now - t <= 1.0]
        return {"hz": float(len(got)), "ms": statistics.median(got) if got else 0.0, "device": self.device,
                "drops": self.drops, "error": self.error, "starts": self.starts}

    def close(self) -> None:
        """The thread and the process stopped, each waited for `CLOSE_S` at most."""
        with self._cv:
            self._stop = True
            self._pending = None
            self._cv.notify_all()
        if self._thread.ident is not None:
            self._thread.join(CLOSE_S + 1.0)

    # ---- its thread's ----

    def _run(self) -> None:
        while True:
            with self._cv:
                if self._pending is None and not self._stop:
                    self._cv.wait(IDLE_S)
                got, self._pending = self._pending, None
                if self._stop:
                    break
            if got is None:
                self._end()
                continue
            try:
                self._draw(*got)
            except Exception as e:  # noqa: BLE001 — the worker outlives its process
                self.error, self.said = _why(e), ""
                self._retry = time.monotonic() + RETRY_S
        self._end()

    def _draw(self, pixels: bytes, index: int, job: dict[str, Any]) -> None:
        self._ensure(len(pixels))
        shared, conn = self._shared, self._conn
        assert shared is not None
        _bytes(shared, len(pixels))[:] = np.frombuffer(pixels, np.uint8)
        try:
            conn.send((shared.name, job))
            while True:
                while not conn.poll(0.25):
                    if self._stop:
                        return
                    if not self._process.is_alive():
                        raise EOFError
                kind, *rest = conn.recv()
                if kind != "say":
                    break
                self.said, self.error = rest[0], ""
        except (EOFError, OSError):
            self._end()
            raise Said(f"the {self.NAME}'s process stopped: starting it again") from None
        if kind == "error":
            raise Said(rest[0])
        ms, self.device = rest[:2]
        self.note = rest[2] if len(rest) > 2 else ""
        w, h = job["size"]
        out = _bytes(shared, w * h * 4).reshape(h, w, 4).copy()
        self.said = self.error = ""
        self._times.append((time.perf_counter(), ms))
        with self._cv:                      # one step with `lend`'s clearing
            if job["run"][0] == self.lent:
                self._latest = (out, index)

    def _ensure(self, nbytes: int) -> None:
        if self._process is None or not self._process.is_alive():
            self._end()
            ctx = multiprocessing.get_context("spawn")
            self._conn, child = ctx.Pipe()
            self._process = ctx.Process(target=self.SERVE, args=(child, self.cfg, self.make), name=self.NAME, daemon=True)
            self._process.start()
            child.close()
            self.starts += 1
            self.said = "starting"
        if self._shared is None or self._shared.size < nbytes:
            self._free()
            self._shared = SharedMemory(create=True, size=nbytes)

    def _free(self) -> None:
        if self._shared is not None:
            self._shared.close()
            self._shared.unlink()
            self._shared = None

    def _end(self) -> None:
        conn, process = self._conn, self._process
        self._conn = self._process = None
        if conn is not None:
            try:
                conn.send(None)
            except (OSError, ValueError):
                pass
            conn.close()
        if process is not None:
            process.join(CLOSE_S)
            if process.is_alive():
                process.terminate()
        self._free()
