"""The control loop's recent frame times, for the SYSTEM section's frame-time card.

`FrameTimes` keeps the last `CAP` whole frames (`add`, the seconds a frame
took, once a frame), and `read` says the ones inside the last `SPAN_S`
seconds: each in ms, oldest first, with their mean, standard deviation
(the jitter, ±1σ), the worst, the seconds they cover and the rate the mean
makes. A read walks at most `CAP` floats; an add is one append.

A pure leaf: the standard library only."""

from __future__ import annotations

import math
from collections import deque
from typing import Any

SPAN_S = 10.0       # the window `read` reports, seconds
CAP = 1200          # frames kept at most: `SPAN_S` at 120 fps
BUDGET_MS = 1000.0 / 60.0    # one frame at 60 fps, ms: the trace's dashed line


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
