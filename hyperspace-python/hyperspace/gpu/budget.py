"""The frame's budget, kept by stage: what each stage of a frame took, which
went over, and how much of the frame is left.

`Stages.begin()` opens a frame; `mark(stage)` closes the stage that ran since
the last mark (or the begin) under that name; `end()` closes the frame and
keeps its row: each stage's ms and the whole frame's. A frame whose whole time
passes `HITCH_MS`, or any of whose stages passes its budget (`BUDGETS`), goes
into the hitch log (`hitches`), the last `HITCHES` of them, with the stages
over. `left_ms()` is the frame's budget less what this frame has used so
far: what deferred work (`defer.Deferred`) may still spend. `pressure` is the
recent frames' work (every stage but the `IDLE` ones: the swap's wait for the
display) over the frame's budget, smoothed: 0 idle, 1 a full frame of work,
above 1 late. A panel in another process reads it (`slowdown`) and sheds its
own GPU work while it is high.

The budgets are ms of frame-thread time at 60 Hz. GPU time read late
(`gpu_ms`) is kept beside them, a node's median, never waited for. A mark is a clock read and a list append."""

from __future__ import annotations

import math
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

FRAME_MS = 1000.0 / 60.0
BUDGETS: dict[str, float] = {
    "input": 0.3,      # the crossfader, keys, the clock, the reload poll (`app.frame` steps 0–1)
    "setters": 3.0,    # the scene-setter slot: the devices (1.0) and the control server's clients (2.0) (step 2)
    "pass": 1.5,       # media, macros, undo, modulate, apply, sinks, the world (steps 2–13a)
    "render": 5.0,     # the render graph, recorded (step 14)
    "panel": 4.0,      # a panel drawn in the engine's process (step 15)
    "deferred": 2.0,   # deferred GPU work (`defer.Deferred`), in what was left
}
IDLE = frozenset({"swap"})     # stages that wait for the display, not work: no budget, no pressure
HITCH_MS = 25.0
HITCHES = 256          # hitch rows kept
KEEP = 1200            # frame rows kept: 10 s at 120 Hz
PRESSURE_TAU = 0.2     # the pressure's smoothing, in frames' weight per frame


SHED_AT = 0.75         # pressure from which a panel in another process slows
SLOWEST = 4.0          # the most it slows: its frame interval times this
FULL_AT = 1.1          # pressure at which it is slowest


def slowdown(pressure: float) -> float:
    """How much longer a panel in another process makes its frames at the
    engine's `pressure`: 1 below `SHED_AT`, rising straight to `SLOWEST` at
    `FULL_AT` and above."""
    if not math.isfinite(pressure) or pressure <= SHED_AT:
        return 1.0
    f = min(1.0, (pressure - SHED_AT) / (FULL_AT - SHED_AT))
    return 1.0 + (SLOWEST - 1.0) * f


@dataclass
class Row:
    """One frame: when it began (the clock's seconds), its whole ms, each
    stage's ms in the order marked, and the stages over their budgets."""

    at: float
    ms: float
    stages: dict[str, float]
    over: tuple[str, ...] = ()


@dataclass
class Stages:
    clock: Callable[[], float] = time.perf_counter
    budgets: dict[str, float] = field(default_factory=lambda: dict(BUDGETS))
    frame_ms: float = FRAME_MS
    hitch_ms: float = HITCH_MS
    rows: deque = field(default_factory=lambda: deque(maxlen=KEEP))
    hitches: deque = field(default_factory=lambda: deque(maxlen=HITCHES))
    gpu_ms: dict[str, float] = field(default_factory=dict)
    pressure: float = 0.0
    _t0: float | None = None
    _last: float = 0.0
    _marks: list = field(default_factory=list)

    def begin(self) -> None:
        """A frame starts now."""
        self._t0 = self._last = self.clock()
        self._marks = []

    def mark(self, stage: str) -> None:
        """The stage that ran since the last mark ends now; a mark outside a frame is ignored."""
        if self._t0 is None:
            return
        now = self.clock()
        self._marks.append((stage, now - self._last))
        self._last = now

    def used_ms(self) -> float:
        """The frame's ms so far; 0 outside a frame."""
        return 0.0 if self._t0 is None else (self.clock() - self._t0) * 1000.0

    def left_ms(self) -> float:
        """The frame's budget less what it has used so far (may be negative)."""
        return self.frame_ms - self.used_ms()

    def end(self) -> Row | None:
        """The frame ends now: its row, kept, and logged as a hitch if it is one."""
        if self._t0 is None:
            return None
        now = self.clock()
        stages: dict[str, float] = {}
        for name, s in self._marks:
            stages[name] = stages.get(name, 0.0) + s * 1000.0
        ms = (now - self._t0) * 1000.0
        over = tuple(n for n, v in stages.items() if v > self.budgets.get(n, math.inf))
        row = Row(self._t0, ms, stages, over)
        self.rows.append(row)
        if ms > self.hitch_ms or over:
            self.hitches.append(row)
        work = sum(v for n, v in stages.items() if n not in IDLE)
        use = work / self.frame_ms if self.frame_ms > 0 else 0.0
        self.pressure += (use - self.pressure) * PRESSURE_TAU
        self._t0 = None
        return row

    def read(self, last: int | None = None) -> dict[str, Any]:
        """Each stage's p50, p99 and worst ms over the last `last` frames (all
        kept by default), the frames', the hitches' count and the pressure."""
        rows = list(self.rows)[-last:] if last else list(self.rows)
        per: dict[str, list[float]] = {}
        for r in rows:
            for n, v in r.stages.items():
                per.setdefault(n, []).append(v)
        return {"frames": len(rows), "frame": _stats([r.ms for r in rows]),
                "stages": {n: {**_stats(v), "budget_ms": self.budgets.get(n)} for n, v in per.items()},
                "hitches": len(self.hitches), "pressure": round(self.pressure, 3),
                "gpu_ms": dict(self.gpu_ms)}


def _stats(xs: list[float]) -> dict[str, float]:
    if not xs:
        return {"p50_ms": 0.0, "p99_ms": 0.0, "max_ms": 0.0}
    s = sorted(xs)

    def q(f: float) -> float:
        return round(s[min(len(s) - 1, max(0, math.ceil(f * len(s)) - 1))], 3)
    return {"p50_ms": q(0.5), "p99_ms": q(0.99), "max_ms": round(s[-1], 3)}
