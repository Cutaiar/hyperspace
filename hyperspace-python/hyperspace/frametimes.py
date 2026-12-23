"""A loop's recent frame times: the engine's control loop's, and a panel process's own.

`FrameTimes` keeps the last `CAP` whole frames (`add`, the seconds a frame
took, once a frame), and `read` says the ones inside the last `SPAN_S`
seconds: each in ms, oldest first, with their mean, standard deviation
(the jitter, ±1σ), the worst, the seconds they cover and the rate the mean
makes. A read walks at most `CAP` floats; an add is one append. `numbers`
says a list of frame times as percentiles and counts (`hyperspace probe`'s).

`PanelFrames` is a panel process's record of its own loop: the same ring,
each frame split into the parts of `PARTS`, and its hitches with the part
that took the time. The loop says where it is (`at`), and a call made from
inside another part is charged to its own (`timed`, `wrap`): a picture
looked up while a page draws is ``pictures``, not ``draw``. `report` is the
summary it sends the engine once every `REPORT_S`, and SYSTEM's panel card
reads the ring and the hitches in place. `Changed` says how long a value
has stood still, so a reader can tell a live number from its last copy.

A pure leaf: the standard library only."""

from __future__ import annotations

import math
import time
from collections import deque
from collections.abc import Callable
from typing import Any

SPAN_S = 10.0       # the window `read` reports, seconds
CAP = 1200          # frames kept at most: `SPAN_S` at 120 fps
BUDGET_MS = 1000.0 / 60.0    # one frame at 60 fps, ms: the trace's dashed line
OVER_MS = (16.7, 20.0, 33.4)   # a frame over each is counted: 60 fps's budget, 50, 30

# where a panel's loop spends a frame
PACE = "pace"              # asleep until the next frame is due
EVENTS = "events"          # the window's events and imgui's new frame
WIRE = "wire"              # the engine's answers taken, the reads sent, a first read waited for
PICTURES = "pictures"      # the engine's pictures looked up and read
DRAW = "draw"              # the pages
RENDER = "render"          # imgui's draw data to the GPU
SWAP = "swap"              # the window's buffers
OTHER = "other"            # the loop's own rest
PARTS = (PACE, EVENTS, WIRE, PICTURES, DRAW, RENDER, SWAP, OTHER)

HITCH_MS = 1.5 * BUDGET_MS   # a panel frame over this is a hitch
FROZE_MS = 250.0             # …and one over this a freeze a person sees
HITCH_SPAN_S = 60.0          # a hitch is kept this long…
HITCH_KEEP = 32              # …at most this many, the shortest let go first
HITCHES = 5                  # the worst a report names
REPORT_S = 1.0               # how often a panel says its frames to the engine


def percentile(sorted_ms: list[float], q: float) -> float:
    """The nearest-rank `q` (0 to 1) of a sorted list; 0.0 for an empty one."""
    if not sorted_ms:
        return 0.0
    return sorted_ms[min(len(sorted_ms) - 1, max(0, math.ceil(q * len(sorted_ms)) - 1))]


def numbers(ms: list[float]) -> dict[str, Any]:
    """The frame times `ms` (oldest first) as numbers: ``current_ms`` (the
    newest), ``mean_ms``, ``p50_ms``, ``p99_ms``, ``max_ms``, ``count``,
    ``over`` (frames over each of `OVER_MS`), ``window_s`` (what they cover)
    and ``loop_hz`` (1000 / the mean); ``count`` 0 alone with none."""
    if not ms:
        return {"count": 0}
    s = sorted(ms)
    total = sum(ms)
    mean = total / len(ms)
    return {"current_ms": round(ms[-1], 3), "mean_ms": round(mean, 3),
            "p50_ms": round(percentile(s, 0.50), 3), "p99_ms": round(percentile(s, 0.99), 3),
            "max_ms": round(s[-1], 3), "count": len(ms),
            "over": {f"{lim:g}": sum(1 for x in ms if x > lim) for lim in OVER_MS},
            "window_s": round(total / 1000.0, 3), "loop_hz": round(1000.0 / mean, 2) if mean > 0 else 0.0}


class FrameTimes:
    """A ring of the last `cap` frame times, in seconds."""

    def __init__(self, cap: int = CAP, span_s: float = SPAN_S):
        self.span_s = float(span_s)
        self._took: deque[float] = deque(maxlen=int(cap))

    def __len__(self) -> int:
        return len(self._took)

    def add(self, took_s: float) -> None:
        """One frame took `took_s` seconds; a negative or non-finite time is dropped."""
        if math.isfinite(took_s) and took_s >= 0.0:
            self._took.append(float(took_s))

    def recent_ms(self) -> list[float]:
        """The frames inside the last `span_s` seconds, newest counted back
        until the span is full, in ms, oldest first."""
        out: list[float] = []
        total = 0.0
        for took in reversed(self._took):
            if total >= self.span_s:
                break
            out.append(took * 1000.0)
            total += took
        out.reverse()
        return out

    def read(self) -> dict[str, Any]:
        """``ms`` (`recent_ms`), ``mean_ms``, ``sd_ms`` (population ±1σ),
        ``worst_ms``, ``span_s`` (the seconds they cover) and ``fps`` (1000 ÷
        the mean); every number 0.0 before a frame has been added."""
        ms = self.recent_ms()
        if not ms:
            return {"ms": [], "mean_ms": 0.0, "sd_ms": 0.0, "worst_ms": 0.0,
                    "span_s": 0.0, "fps": 0.0}
        n = len(ms)
        mean = sum(ms) / n
        sd = math.sqrt(sum((x - mean) ** 2 for x in ms) / n)
        return {"ms": ms, "mean_ms": mean, "sd_ms": sd, "worst_ms": max(ms),
                "span_s": sum(ms) / 1000.0, "fps": 1000.0 / mean if mean > 0 else 0.0}


def blamed(parts: dict[str, float]) -> str:
    """The part of a frame that took its time, of `parts` (ms by part): the
    longest, a sleep up to one frame's budget being no part of it."""
    if not parts:
        return OTHER
    return max(parts, key=lambda k: parts[k] - (BUDGET_MS if k == PACE else 0.0))


class PanelFrames:
    """A panel loop's own frame record (see the module). Once a frame the
    loop calls `frame`, then `at` as it goes from part to part."""

    def __init__(self, clock: Callable[[], float] = time.perf_counter):
        self.clock = clock
        self.times = FrameTimes()
        self.split: deque[dict[str, float]] = deque(maxlen=CAP)      # each frame's seconds by part
        self.hitches: list[tuple[float, float, dict[str, float]]] = []   # when it ended, its ms, by part
        self.count = 0                       # frames ended
        self.reported = -math.inf            # when `report` was last due
        self.engine = Changed(clock)         # the engine's frame times, as SYSTEM last drew them
        self._in = [OTHER]                   # the part now, over the parts it interrupted
        self._spent: dict[str, float] = {}
        self._began: float | None = None
        self._mark = clock()

    # ---- the loop's side ----

    def _charge(self) -> float:
        now = self.clock()
        part = self._in[-1]
        self._spent[part] = self._spent.get(part, 0.0) + now - self._mark
        self._mark = now
        return now

    def frame(self) -> None:
        """A frame starts now, and the one before it ends."""
        now = self._charge()
        if self._began is not None:
            took = now - self._began
            self.times.add(took)
            self.split.append(self._spent)
            self.count += 1
            if took * 1000.0 > HITCH_MS:
                self._hitch(now, took * 1000.0, {k: v * 1000.0 for k, v in self._spent.items()})
        self._began, self._spent, self._in = now, {}, [OTHER]

    def at(self, part: str) -> None:
        """The loop is in `part` from now on."""
        self._charge()
        self._in[0] = part

    def timed(self, part: str, fn: Callable[..., Any]) -> Callable[..., Any]:
        """`fn`, its time charged to `part` wherever it is called from."""
        def run(*args: Any, **kwargs: Any) -> Any:
            self._charge()
            self._in.append(part)
            depth = len(self._in)
            try:
                return fn(*args, **kwargs)
            finally:
                self._charge()
                del self._in[depth - 1:]
        return run

    def wrap(self, obj: Any, part: str, *names: str) -> None:
        """`obj`'s methods `names`, those it has, timed as `part`."""
        for name in names:
            fn = getattr(obj, name, None)
            if callable(fn):
                setattr(obj, name, self.timed(part, fn))

    def _hitch(self, now: float, ms: float, parts: dict[str, float]) -> None:
        self.hitches = [h for h in self.hitches if now - h[0] <= HITCH_SPAN_S]
        self.hitches.append((now, ms, parts))
        if len(self.hitches) > HITCH_KEEP:
            self.hitches.remove(min(self.hitches, key=lambda h: h[1]))

    # ---- the readers' ----

    def worst(self, n: int = HITCHES, within_s: float = HITCH_SPAN_S) -> list[dict[str, Any]]:
        """The `n` longest hitches of the last `within_s` seconds, longest
        first: ``ms``, ``ago_s``, the ``part`` that took it (`blamed`) and its
        ``parts``."""
        now = self.clock()
        late = sorted((h for h in self.hitches if now - h[0] <= within_s), key=lambda h: h[1], reverse=True)
        return [{"ms": round(ms, 1), "ago_s": round(now - at, 1), "part": blamed(parts),
                 "parts": {k: round(v, 1) for k, v in parts.items() if v >= 0.05}}
                for at, ms, parts in late[:n]]

    def due(self) -> bool:
        """Is a report due (every `REPORT_S`)? True once each time."""
        now = self.clock()
        if now - self.reported < REPORT_S:
            return False
        self.reported = now
        return True

    def report(self) -> dict[str, Any]:
        """The last `SPAN_S` seconds in a few hundred bytes: `numbers`, with
        ``frames`` (all since the start), ``parts`` (each part's ``mean_ms``
        and ``max_ms`` a frame) and ``hitches`` (`worst`)."""
        ms = self.times.recent_ms()
        rows = list(self.split)[len(self.split) - len(ms):]
        parts = {}
        for part in PARTS:
            spent = [r[part] for r in rows if part in r]
            if spent:
                parts[part] = {"mean_ms": round(1000.0 * sum(spent) / len(rows), 3),
                               "max_ms": round(1000.0 * max(spent), 3)}
        return {"frames": self.count, **numbers(ms), "parts": parts, "hitches": self.worst()}


class Changed:
    """How long a value read again and again has been the same."""

    def __init__(self, clock: Callable[[], float] = time.perf_counter):
        self.clock = clock
        self.value: Any = None
        self.since = clock()

    def age(self, value: Any) -> float:
        """`value` as read now; the seconds since it was last another."""
        now = self.clock()
        if value != self.value:
            self.value, self.since = value, now
        return now - self.since
