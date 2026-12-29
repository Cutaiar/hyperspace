"""A GPU result read once the GPU has finished it, never sooner: the one way the
engine reads pixels or a reduction back.

`LateRead.pack_framebuffer` / `pack_texture` queue the GPU's copy of a
framebuffer or texture into the read's own buffer (a pack: the call returns at
once) and place a fence after it. `ready()` asks the fence, never waiting;
`take()` returns the bytes once it is ready, else None, and a read not ready
is asked again on a later frame. `at_least` holds a read back a number of
frames even when its fence is done, for a reader whose timing is part of its
behaviour. One pack is in flight at a time: a pack while one waits replaces it.

`LateRead.read_waiting()` and `read_waiting(obj)` read at once, waiting for
the GPU: for a tool, a test or a launch step, never a running frame
(ARCHITECTURE §2, "GL calls that wait"). The guard (`glguard`) records them at
their caller; the fenced read in `take` is the layer's own and is not
recorded."""

from __future__ import annotations

from typing import Any

from .. import glguard
from .fence import Fence, frame


class LateRead:
    """One buffer of `nbytes` on `ctx`, and the pack in it, if any."""

    def __init__(self, ctx: Any, nbytes: int, *, at_least: int = 0):
        self.ctx = ctx
        self.at_least = int(at_least)
        self.buf = ctx.buffer(reserve=int(nbytes), dynamic=True)
        self._fence: Fence | None = None
        self._at = -1                       # the frame count of the pack in flight
        self.packs = 0
        self.reads = 0
        self.not_yet = 0                    # `take`s that found the pack not ready

    @property
    def pending(self) -> bool:
        """A pack is in flight, not yet taken."""
        return self._at >= 0

    def _placed(self) -> None:
        if self._fence is not None:
            self._fence.release()
        self._fence = Fence()
        self._at = frame()
        self.packs += 1

    def pack_framebuffer(self, fbo: Any, **kw: Any) -> None:
        """`fbo`'s pixels (`Framebuffer.read_into`'s keywords) copied into the
        buffer by the GPU, with no wait."""
        fbo.read_into(self.buf, **kw)
        self._placed()

    def pack_texture(self, tex: Any, **kw: Any) -> None:
        """`tex`'s pixels (`Texture.read_into`'s keywords) copied into the buffer
        by the GPU, with no wait."""
        tex.read_into(self.buf, **kw)
        self._placed()

    def ready(self) -> bool:
        """The pack in flight is finished and old enough; never waits."""
        if self._at < 0 or self._fence is None:
            return False
        if frame() - self._at < self.at_least:
            return False
        return self._fence.done()

    def take(self) -> bytes | None:
        """The pack's bytes once `ready`, the pack then spent; else None."""
        if not self.ready():
            if self._at >= 0:
                self.not_yet += 1
            return None
        with glguard.layer():
            out = self.buf.read()
        self._spent()
        return out

    def read_waiting(self) -> bytes:
        """The pack's bytes now, waiting for the GPU if it must. Not in a
        running frame."""
        out = self.buf.read()
        self._spent()
        return out

    def _spent(self) -> None:
        self.reads += 1
        self._at = -1
        if self._fence is not None:
            self._fence.release()
            self._fence = None

    def release(self) -> None:
        if self._fence is not None:
            self._fence.release()
            self._fence = None
        self._at = -1
        self.buf.release()


def read_waiting(obj: Any, **kw: Any) -> bytes:
    """A framebuffer's, a texture's or a buffer's contents now (its `read`'s
    keywords), waiting for the GPU. Not in a running frame."""
    return obj.read(**kw)
