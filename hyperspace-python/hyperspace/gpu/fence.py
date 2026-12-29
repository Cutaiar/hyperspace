"""GL fences, asked without waiting: whether the GPU has finished every command
queued before a point.

moderngl has no fences, so they are reached through ctypes: ``glFenceSync``,
``glClientWaitSync`` with a timeout of 0, ``glDeleteSync`` (ARB_sync, core
since GL 3.2; the Mac's 4.1 context has them). `bind` finds them once, in
the system's GL library (`LIBS`); a fence is made and tested in the context
current at the call, as every GL call is.

`Fence.done()` never waits. Its first test flushes the context
(``GL_SYNC_FLUSH_COMMANDS_BIT``), which hands the queued commands to the GPU
and returns: without a flush a fence may never signal. Where no binding is
found, `Fence` counts frames instead: it says done `FALLBACK_FRAMES` frames
after it was placed, the lag measured to clear the
wait on the show Mac. The frames are the process's frame count (`tick_frame`,
once a frame, by `gpu.Gpu.end_frame`)."""

from __future__ import annotations

import ctypes
import sys
from typing import Any

SYNC_GPU_COMMANDS_COMPLETE = 0x9117
SYNC_FLUSH_COMMANDS_BIT = 0x1
ALREADY_SIGNALED = 0x911A
TIMEOUT_EXPIRED = 0x911B
CONDITION_SATISFIED = 0x911C
WAIT_FAILED = 0x911D
FALLBACK_FRAMES = 8
LIBS = {"darwin": ("/System/Library/Frameworks/OpenGL.framework/OpenGL",),
        "linux": ("libGL.so.1", "libOpenGL.so.0")}


class _Gl:
    """The three entry points, typed."""

    def __init__(self, lib: Any):
        self.fence_sync = lib.glFenceSync
        self.fence_sync.restype = ctypes.c_void_p
        self.fence_sync.argtypes = [ctypes.c_uint, ctypes.c_uint]
        self.client_wait = lib.glClientWaitSync
        self.client_wait.restype = ctypes.c_uint
        self.client_wait.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint64]
        self.delete = lib.glDeleteSync
        self.delete.restype = None
        self.delete.argtypes = [ctypes.c_void_p]


# module-level so they survive a reload of this module
_bound: list[_Gl | None] = globals().get("_bound", [])
_frame: list[int] = globals().get("_frame", [0])      # frames ended in this process (`tick_frame`)


def tick_frame() -> int:
    """One frame has ended; the new count."""
    _frame[0] += 1
    return _frame[0]


def frame() -> int:
    """Frames ended in this process."""
    return _frame[0]
why = ""          # why `bind` found no binding, once it has looked


def bind() -> _Gl | None:
    """The fence entry points of this platform's GL library, looked for once;
    None (with `why` said) where there are none."""
    global why
    if _bound:
        return _bound[0]
    gl: _Gl | None = None
    for name in LIBS.get(sys.platform, ()):
        try:
            gl = _Gl(ctypes.CDLL(name))
            break
        except (OSError, AttributeError) as e:
            why = f"{name}: {e}"[:160]
    if gl is None and not why:
        why = f"no GL library is known on {sys.platform}"
    _bound.append(gl)
    return gl


class Fence:
    """A point in one context's command stream. `done()` says whether the GPU
    has passed it, never waiting; `release()` frees it (idempotent)."""

    __slots__ = ("_done", "_flushed", "_gl", "_sync", "placed")

    def __init__(self, gl: _Gl | None = None):
        self._gl = bind() if gl is None else gl
        self._sync: int | None = None
        self._flushed = False
        self._done = False
        self.placed = frame()            # the frame count when it was placed
        if self._gl is not None:
            self._sync = self._gl.fence_sync(SYNC_GPU_COMMANDS_COMPLETE, 0) or None

    @property
    def counted(self) -> bool:
        """True when this fence counts frames (no binding, or the driver gave none)."""
        return self._sync is None

    @property
    def age(self) -> int:
        """Frames ended since it was placed."""
        return frame() - self.placed

    def done(self) -> bool:
        """Has the GPU finished every command queued before this fence? Never waits."""
        if self._done:
            return True
        if self._sync is None:
            self._done = self.age >= FALLBACK_FRAMES
            return self._done
        assert self._gl is not None
        flags = 0 if self._flushed else SYNC_FLUSH_COMMANDS_BIT
        self._flushed = True
        got = self._gl.client_wait(self._sync, flags, 0)
        if got in (ALREADY_SIGNALED, CONDITION_SATISFIED):
            self._done = True
            self.release()
        elif got == WAIT_FAILED:          # a lost context: count frames from here
            self.release()
        return self._done

    def release(self) -> None:
        if self._sync is not None and self._gl is not None:
            self._gl.delete(self._sync)
        self._sync = None
