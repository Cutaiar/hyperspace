"""The Transfer effect's worker: its network (`transfernet`) in a process of its own, a
`pairhook.Source`. The process's life and the way pictures go there and back are
`stylework.StyleWorker`'s; what differs is what it does with them (`Desk`).

A picture of the control comes with the place the footage is at in its file. The frame of
footage nearest it is **prepared** (`Net.prepare`) once and kept, so the picture after
that costs the control's work alone:

- one drawn before it was prepared is prepared then, and kept in memory (`KEEP_BYTES`);
- while the node's Prepare is on, the rest of the clip is prepared between the live
  pictures and kept on disk (`transferclip`), from the footage's place on and round;
- footage that is no file of a channel's own (a camera, a channel through an effect) is
  prepared each time its picture changes.

    "transfer": {
      "enabled": true       false: the effect passes its picture through
      "device": "auto"      "auto" (an AMD or NVIDIA GPU, Apple's, the CPU), "cuda"
                            (AMD's too: ROCm's torch calls it that), "mps", "cpu"
      "precision": "fp16"   or "fp32"
      "weights_dir": ""     where the network's 3.7 GB go; "" = <library home>/weights,
                            a relative path is in the library home
      "cache_gb": 40        the most the prepared clips take on disk
    }
"""

from __future__ import annotations

import collections
import os
import sys
import time
from collections.abc import Callable
from multiprocessing.shared_memory import SharedMemory
from pathlib import Path
from typing import Any

import numpy as np

from . import transferclip as tc
from .stylework import StyleWorker, _bytes, _why

KEEP_BYTES = 2 << 30        # prepared frames held in memory
LIVE = "live footage: each picture is prepared as it comes, which is slower"
FIRST = "making the first picture"
PREPARING = "preparing the clip: {have} of {count}"
PREPARED = "clip prepared"
PART = "{have} of {count} frames prepared"
FULL = "{have} of {count} frames prepared: the cache is full (transfer.cache_gb in machine.json)"


def open_net(cfg: dict[str, Any], say: Callable[[str], None]) -> tuple[Any, str]:
    """The network, and what it runs on in a word (in the worker's process)."""
    # what Apple's GPU lacks runs on the CPU; read when torch is first imported
    os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")
    from . import transfernet

    net = transfernet.load(Path(cfg["weights_dir"]), cfg["device"], cfg["precision"], say)
    return net, {"cuda": "GPU", "mps": "GPU", "cpu": "CPU"}[net.device.type]


class Desk:
    """What the process holds between pictures: the frames prepared, and the last push."""

    def __init__(self, net: Any, cache: Path, most: int):
        self.net, self.cache, self.most = net, Path(cache), most
        self.kept: collections.OrderedDict[tuple, Any] = collections.OrderedDict()
        self.readers: dict[str, tuple[Path, tc.Reader]] = {}   # "live" and "ahead": each seeks only for itself
        self.push: Any = None
        self.todo: collections.deque[int] = collections.deque()
        self.have: set[int] = set()
        self.at: tuple[Path, dict[str, Any], dict[str, Any]] | None = None     # the clip on show: its folder, itself, the job
        self.full = False
        self.room = -1                              # frames there is still room for on disk; −1 not asked yet

    def forget(self) -> None:
        """Another patch or deck: nothing of the last one's control stays."""
        self.push = None
        self.todo.clear()

    # ---- a live picture

    def frame(self, footage: np.ndarray, control: np.ndarray, job: dict[str, Any]) -> np.ndarray:
        """`footage` (h, w, 4) under `control`, rows running down: (h, w, 4)."""
        got = self._prepared(footage, job)
        push = self.net.push(control, got, job)
        last = self.push
        if last is not None and getattr(last, "shape", None) == getattr(push, "shape", None):
            push = job["smoothing"] * last + (1 - job["smoothing"]) * push
        self.push = push
        out = self.net.draw(got, push, job)
        return np.dstack([out, np.full(out.shape[:2], 255, np.uint8)])

    def _prepared(self, footage: np.ndarray, job: dict[str, Any]) -> Any:
        recipe = self.net.recipe(job)
        clip = job["clip"]
        if clip is None:
            self._leave()
            last = self.kept.get(("live",))
            if last is not None and last[0] == recipe and np.array_equal(last[1].full, footage[..., :3]):
                return last[1]
            got = self.net.prepare(footage[..., :3], job)
            self.kept[("live",)] = (recipe, got)
            return got
        folder = tc.folder_of(self.cache, clip, recipe)
        if self.at is None or self.at[0] != folder:
            self._leave()
            self.have = {int(p.stem) for p in folder.glob("*.pt")} if folder.is_dir() else set()
            self.room = -1
            tc.used_now(folder)
        self.at = (folder, clip, job)
        k = tc.frame_at(clip["at"], clip["duration"])
        if not job["prepare"]:
            self.todo.clear()
            self.full = False
        elif not self.todo and not self.full:
            n = tc.frames_of(clip["duration"])
            self.todo.extend(i for i in (*range(k, n), *range(k)) if i not in self.have)
        return self._frame(folder, clip, job, k, "live")

    def _leave(self) -> None:
        self.at, self.full = None, False
        self.todo.clear()
        self.have = set()

    def _frame(self, folder: Path, clip: dict[str, Any], job: dict[str, Any], k: int, reader: str) -> Any:
        """Prepared frame `k`: from memory, from disk, or prepared now."""
        key = (folder, k)
        if key in self.kept:
            self.kept.move_to_end(key)
            return self.kept[key]
        got = None
        if k in self.have:
            try:
                got = self.net.load(folder / f"{k:06d}.pt")
            except Exception:  # noqa: BLE001 — a file cut short or gone: made again
                self.have.discard(k)
        if got is None:
            of, read = self.readers.get(reader, (None, None))
            if read is None or of != folder:        # (a file replaced in place has another folder)
                if read is not None:
                    read.close()
                read = tc.Reader(clip["path"])
                self.readers[reader] = folder, read
            got = self.net.prepare(tc.fitted(read.at(k / tc.PER_S), job["size"], clip["fit"]), job)
        self.kept[key] = got
        while len(self.kept) > 1 and sum(_nbytes(x) for x in self.kept.values()) > KEEP_BYTES:
            self.kept.popitem(last=False)
        return got

    # ---- between live pictures

    def busy(self) -> bool:
        return bool(self.todo) and self.at is not None

    def ahead(self) -> None:
        """One more frame of the clip prepared and put on disk."""
        assert self.at is not None
        folder, clip, job = self.at
        k = self.todo.popleft()
        if k in self.have:
            return
        got = self._frame(folder, clip, job, k, "ahead")
        if self.room < 0:
            each = _nbytes(got)
            self.room = tc.make_room(self.cache, folder, each * (len(self.todo) + 1), self.most) // each
        if self.room == 0:
            self.todo.clear()
            self.full = True
            return
        folder.mkdir(parents=True, exist_ok=True)
        part = folder / f"{k:06d}.part"
        self.net.save(got, part)
        part.replace(folder / f"{k:06d}.pt")
        self.have.add(k)
        self.room -= 1

    def words(self) -> str:
        if self.at is None:
            return LIVE
        count = tc.frames_of(self.at[1]["duration"])
        have = len(self.have)
        if have >= count:
            return PREPARED
        said = PREPARING if self.todo else FULL if self.full else PART
        return said.format(have=have, count=count)


def _nbytes(kept: Any) -> int:
    return (kept[1] if isinstance(kept, tuple) else kept).nbytes()


def serve(conn: Any, cfg: dict[str, Any], make: Callable[..., tuple[Any, str]]) -> None:
    """The process: `make`'s network over each job, ``(memory, bytes, job)`` → ``("done",
    ms, device, words)`` or ``("error", why)``, with ``("say", words)`` while it loads; the answer
    goes back in the same memory. Between jobs it prepares the clip. None ends it."""
    desk, device, shared, run, printed = None, "", None, None, ""
    try:
        while True:
            if desk is not None and desk.busy() and not conn.poll(0):
                try:
                    desk.ahead()
                except Exception as e:  # noqa: BLE001 — said, and the live pictures go on
                    desk.todo.clear()
                    desk.full = True
                    print(f"transfer: {_why(e)}", file=sys.stderr)
                continue
            msg = conn.recv()
            if msg is None:
                break
            name, job = msg
            try:
                if desk is None:
                    net, device = make(cfg, lambda words: conn.send(("say", words)))
                    conn.send(("say", FIRST))
                    desk = Desk(net, Path(cfg["cache_dir"]), int(float(cfg["cache_gb"]) * 1e9))
                if shared is None or shared.name != name:
                    if shared is not None:
                        shared.close()
                    shared = SharedMemory(name)
                if run != job["run"]:
                    desk.forget()
                    run = job["run"]
                t = time.perf_counter()
                (w, h), (cw, ch) = job["size"], job["aux"]
                # GL's rows run up: the network is shown the pictures the right way up
                a = _bytes(shared, (h + ch) * w * 4).reshape(h + ch, w, 4)
                a[:h] = desk.frame(a[:h][::-1].copy(), a[h:, :cw][::-1].copy(), job)[::-1]
                conn.send(("done", (time.perf_counter() - t) * 1e3, device, desk.words()))
            except Exception as e:  # noqa: BLE001 — said on the node; the process goes on
                conn.send(("error", _why(e)))           # raises, and ends it, when nobody listens
                if _why(e) != printed:
                    printed = _why(e)
                    print(f"transfer: {printed}", file=sys.stderr)
    except (EOFError, OSError, KeyboardInterrupt):
        pass
    finally:
        if shared is not None:
            shared.close()


class TransferWorker(StyleWorker):
    """The effect's `pairhook.Source` (the module's words). `make` stands in for the network
    in a test: a function its process can import."""

    NAME = "transfer"
    SERVE = staticmethod(serve)

    def __init__(self, cfg: dict[str, Any] | None = None, *, make: Callable[..., tuple[Any, str]] = open_net):
        from . import library

        super().__init__(cfg, make=make)
        self.cfg.setdefault("cache_dir", str(library.home() / "media-cache" / "transfer"))
