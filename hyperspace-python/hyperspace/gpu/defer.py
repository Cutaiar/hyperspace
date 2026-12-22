"""GPU work that can wait: run while the frame has budget left, otherwise on a
later frame.

What the show needs this frame (its passes, its outputs) is never put here. A
job here is something no one sees missing for a frame or two: a thumbnail, a
preview, a readback's pack, an atlas copy, the GPU timer's reads. `add(fn,
priority, key)` queues a job (a job of the same `key` still waiting is
replaced: only the newest matters); `run(left_ms)` runs the waiting jobs,
the highest `priority` first and the oldest first within one, each only
while its estimated ms fits what is left, and returns how many ran. A job's
estimate is its key's measured ms, smoothed (`EST_MS` until a job of that
key has run, and always for a job with no key). So
that nothing waits for ever, a job left `STARVE` frames runs on the next
frame whatever the budget, one a frame. A job that raises is dropped and
counted in `errors`."""

from __future__ import annotations

import itertools
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

# priorities, highest first
READBACK, PREVIEW, THUMBNAIL, ATLAS, TIMER = 40, 30, 20, 10, 0
EST_MS = 0.5          # a job's estimate before it has run
STARVE = 120          # frames a job may wait before it runs regardless
SMOOTH = 0.3          # the estimate's weight on each new measure


@dataclass
class _Job:
    fn: Callable[[], Any]
    priority: int
    key: Any
    born: int
    seq: int
    keyed: bool


@dataclass
class Deferred:
    clock: Callable[[], float] = time.perf_counter
    jobs: dict[Any, _Job] = field(default_factory=dict)
    est: dict[Any, float] = field(default_factory=dict)
    frames: int = 0
    ran: int = 0
    put_off: int = 0      # job-frames spent waiting for budget
    errors: int = 0
    _seq: Any = field(default_factory=itertools.count)

    def add(self, fn: Callable[[], Any], priority: int, key: Any = None) -> None:
        """Queue `fn`; one of the same `key` still waiting is replaced, keeping its place."""
        k = key if key is not None else ("job", next(self._seq))
        old = self.jobs.get(k)
        born = old.born if old is not None else self.frames
        seq = old.seq if old is not None else next(self._seq)
        self.jobs[k] = _Job(fn, int(priority), k, born, seq, key is not None)

    def __len__(self) -> int:
        return len(self.jobs)

    def run(self, left_ms: float) -> int:
        """Run what fits in `left_ms` (see the module); once a frame."""
        self.frames += 1
        order = sorted(self.jobs.values(), key=lambda j: (-j.priority, j.seq))
        starved = next((j for j in order if self.frames - j.born >= STARVE), None)
        n = 0
        for j in order:
            cost = self.est.get(j.key, EST_MS)
            if cost > left_ms and j is not starved:
                continue
            del self.jobs[j.key]
            t0 = self.clock()
            try:
                j.fn()
            except Exception:  # noqa: BLE001 — deferred work never takes the frame down
                self.errors += 1
            ms = (self.clock() - t0) * 1000.0
            left_ms -= ms
            if j.keyed:
                old = self.est.get(j.key)
                self.est[j.key] = ms if old is None else old + (ms - old) * SMOOTH
            n += 1
        self.ran += n
        self.put_off += len(self.jobs)
        return n
