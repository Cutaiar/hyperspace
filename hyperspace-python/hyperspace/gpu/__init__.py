"""The GPU layer: the only code that makes a GL call which can wait for the GPU,
and the frame's budget.

On the show Mac, GL runs over Metal, and a read of GPU pixels into memory, a
texture written from memory, a buffer or query read before the GPU has
finished with it and ``glFinish`` each wait for the GPU's whole queue
(ARCHITECTURE §2, "GL calls that wait"). Code outside this package makes none
of them (`tools/gpu_wall.py`, and `glguard` at run time); it uses the safe
forms here instead:

- `upload` fills a texture from memory by way of an orphaned buffer, and
  `refill` a vertex buffer in fresh storage;
- `LateRead` packs a framebuffer or texture into a buffer and reads it once
  a fence (`fence.Fence`) says the GPU has finished, returning None until
  then; it never waits;
- `read_waiting` reads at once, waiting: for tools, tests and launch steps
  alone;
- `Fence` asks whether the GPU has passed a point, never waiting; where the
  platform's GL has no fences it counts `fence.FALLBACK_FRAMES` frames;
- `Deferred` runs work that can wait (thumbnails, previews, the timer's
  reads) only while the frame has budget left;
- `Stages` keeps each stage's ms, the hitch log and the pressure a panel in
  another process reads to shed its own GPU work.

What differs between platforms (where the fences are found, the fallback)
lives here alone, so a backend other than GL replaces the inside of this
package, not its callers.

`Gpu` holds one engine's `Stages` and `Deferred`: `begin_frame()` opens a
frame, the frame marks its stages (`mark`), `run_deferred()` runs the
deferred work in what is left of the frame before the swap, and `end_frame()`
closes the frame's row and counts the frame (`tick_frame`), which a fence
with no binding counts by."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .budget import BUDGETS, FRAME_MS, HITCH_MS, Row, Stages, slowdown
from .defer import ATLAS, PREVIEW, READBACK, THUMBNAIL, TIMER, Deferred
from .fence import FALLBACK_FRAMES, Fence, bind, frame, tick_frame
from .late import LateRead, read_waiting
from .upload import refill, upload

__all__ = ["ATLAS", "BUDGETS", "FALLBACK_FRAMES", "FRAME_MS", "HITCH_MS", "PREVIEW", "READBACK",
           "THUMBNAIL", "TIMER", "Deferred", "Fence", "Gpu", "LateRead", "Row", "Stages", "bind",
           "frame", "read_waiting", "refill", "slowdown", "tick_frame", "upload"]


@dataclass
class Gpu:
    """One engine's frame accounting and deferred work."""

    stages: Stages = field(default_factory=Stages)
    deferred: Deferred = field(default_factory=Deferred)

    def defer(self, fn: Callable[[], Any], priority: int, key: Any = None) -> None:
        """`fn` run on this frame or a later one, while there is budget (`Deferred.add`)."""
        self.deferred.add(fn, priority, key)

    def begin_frame(self) -> None:
        self.stages.begin()

    def mark(self, stage: str) -> None:
        """The stage that ran since the last mark ends now (`Stages.mark`)."""
        self.stages.mark(stage)

    def run_deferred(self) -> int:
        """The deferred work run in what is left of the frame, marked
        ``deferred``; how many jobs ran."""
        n = self.deferred.run(self.stages.left_ms())
        self.stages.mark("deferred")
        return n

    def end_frame(self) -> Row | None:
        """The frame's row closed (`Stages.end`), the frame counted (`tick_frame`)."""
        row = self.stages.end()
        tick_frame()
        return row
