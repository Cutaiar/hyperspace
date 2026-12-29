"""Which GL calls that wait for the GPU one thread makes, and from where.

On the show Mac, GL runs over Metal, and a few kinds of call return only once
the GPU has finished every command queued before them, so a frame that makes
one waits for however deep the queue is (ARCHITECTURE §2, "GL calls that
wait"). `KINDS` names those kinds as moderngl spells them:

- ``readback``: `Framebuffer.read`, and `Framebuffer.read_into` or a
  texture's `read` / `read_into` into client memory (``glReadPixels``,
  ``glGetTexImage``);
- ``upload``: a texture's `write` from client memory (``glTexSubImage*``);
- ``buffer_read``: `Buffer.read`, `read_into`, `read_chunks`,
  `read_chunks_into` (``glGetBufferSubData``, a map);
- ``finish``: `Context.finish` (``glFinish``);
- ``query``: a query's `elapsed`, `samples` or `primitives`
  (``glGetQueryObject`` with ``GL_QUERY_RESULT``).

The forms that do not wait are never recorded: a read into a `Buffer` (a pack
the GPU does in its own time) and a texture write from a `Buffer`. Nor is a
call the GPU layer makes inside `layer()`: its read of a pack a fence has said
is finished, which does not wait (`hyperspace.gpu`).

`install` replaces those methods on moderngl's classes with wrappers that note
each call made on one thread (the installing thread unless told) as a
(kind, site) pair. A site is ``module:qualname`` of the first caller outside
moderngl, this module and the GPU layer (`site`), so a waiting form of the
layer's is said at the code that asked for it. With `timed` each call's own duration is
kept too, which on the Mac is the time the frame waited. Every other thread's
calls pass straight through. `Guard.uninstall` puts the methods back. With no
guard installed nothing is patched and nothing costs anything; one guard at a
time. This module is cold (hotreload leaves it out): a reload would wrap the
wrappers.

    with glguard.watching() as g:
        renderer.draw(...)
    g.sites()        # {(kind, site): count}

Linux's Mesa does not wait the way the Mac does, but it makes the same calls,
so a test that asserts what a pass calls holds on both."""

from __future__ import annotations

import sys
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

KINDS = ("readback", "upload", "buffer_read", "finish", "query")
SKIP = ("moderngl", __name__, "hyperspace.gpu")   # modules a site never names: the library, this one, the GPU layer


@dataclass
class Seen:
    """One (kind, site)'s calls: how many, and with `timed`, their ms."""

    count: int = 0
    total_ms: float = 0.0
    max_ms: float = 0.0
    ms: list[float] = field(default_factory=list)


@dataclass(frozen=True)
class Call:
    """One recorded call: its kind, its site, its caller chain (innermost
    first, `CHAIN` frames of the package at most) and its ms (0 untimed)."""

    kind: str
    site: str
    chain: tuple[str, ...]
    ms: float


CHAIN = 6          # frames of a call's chain kept for `Guard.frame`
KEEP_MS = 4096     # durations kept per (kind, site) with `timed`, newest


def _module(frame) -> str:
    return frame.f_globals.get("__name__", "?")


def _skipped(name: str) -> bool:
    return any(name == s or name.startswith(s + ".") for s in SKIP)


def site(depth: int = 1) -> str:
    """``module:qualname`` of the first frame outside `SKIP`, `depth` frames up
    from the caller; ``?`` when there is none."""
    f = sys._getframe(depth + 1)
    while f is not None:
        name = _module(f)
        if not _skipped(name):
            return f"{name}:{f.f_code.co_qualname}"
        f = f.f_back
    return "?"


def chain(depth: int = 1, limit: int = CHAIN) -> tuple[str, ...]:
    """Up to `limit` callers outside `SKIP`, innermost first, as `site` names them."""
    out: list[str] = []
    f = sys._getframe(depth + 1)
    while f is not None and len(out) < limit:
        name = _module(f)
        if not _skipped(name):
            out.append(f"{name}:{f.f_code.co_qualname}")
        f = f.f_back
    return tuple(out)


def _not_buffer(moderngl: Any) -> Callable[[Any], bool]:
    return lambda target: not isinstance(target, moderngl.Buffer)


def _targets(moderngl: Any) -> list[tuple[type, str, str, Callable[[tuple, dict], bool]]]:
    """(class, method, kind, whether this call is that kind) for every method
    `install` wraps. A property is wrapped as a property."""
    nb = _not_buffer(moderngl)
    always: Callable[[tuple, dict], bool] = lambda a, k: True
    first = lambda a, k: nb(a[0] if a else k.get("buffer"))
    data = lambda a, k: nb(a[0] if a else k.get("data"))
    cube_data = lambda a, k: nb(a[1] if len(a) > 1 else k.get("data"))
    out: list[tuple[type, str, str, Callable[[tuple, dict], bool]]] = [
        (moderngl.Framebuffer, "read", "readback", always),
        (moderngl.Framebuffer, "read_into", "readback", first),
        (moderngl.Buffer, "read", "buffer_read", always),
        (moderngl.Buffer, "read_into", "buffer_read", always),
        (moderngl.Buffer, "read_chunks", "buffer_read", always),
        (moderngl.Buffer, "read_chunks_into", "buffer_read", always),
        (moderngl.Context, "finish", "finish", always),
        (moderngl.Query, "elapsed", "query", always),
        (moderngl.Query, "samples", "query", always),
        (moderngl.Query, "primitives", "query", always),
    ]
    for cls in (moderngl.Texture, moderngl.Texture3D, moderngl.TextureArray):
        out += [(cls, "read", "readback", always), (cls, "read_into", "readback", first),
                (cls, "write", "upload", data)]
    out += [(moderngl.TextureCube, "read", "readback", always),
            (moderngl.TextureCube, "read_into", "readback", first),
            (moderngl.TextureCube, "write", "upload", cube_data)]
    return out


class Guard:
    """The installed wrappers and what they saw. Made by `install`."""

    def __init__(self, thread: int, timed: bool):
        self.thread = thread
        self.timed = timed
        self.seen: dict[tuple[str, str], Seen] = {}
        self.calls: list[Call] = []            # since the last `frame()`
        self._kept: list[tuple[type, str, Any]] = []
        self._lock = threading.Lock()

    def note(self, kind: str, ms: float) -> None:
        """Record one call of `kind` made on the watched thread from the caller's
        caller's site."""
        where = chain(2)
        s = where[0] if where else "?"
        with self._lock:
            one = self.seen.get((kind, s))
            if one is None:
                one = self.seen[(kind, s)] = Seen()
            one.count += 1
            if self.timed:
                one.total_ms += ms
                one.max_ms = max(one.max_ms, ms)
                one.ms.append(ms)
                del one.ms[:-KEEP_MS]
            self.calls.append(Call(kind, s, where, ms))

    def frame(self) -> list[Call]:
        """The calls since the last `frame()`, which starts a new list."""
        with self._lock:
            out, self.calls = self.calls, []
        return out

    def sites(self, kinds: tuple[str, ...] = KINDS) -> dict[tuple[str, str], int]:
        """(kind, site) → calls, for the kinds asked."""
        with self._lock:
            return {k: v.count for k, v in sorted(self.seen.items()) if k[0] in kinds}

    def clear(self) -> None:
        with self._lock:
            self.seen.clear()
            self.calls.clear()

    def uninstall(self) -> None:
        """Every wrapped method back as it was; idempotent."""
        global _current
        for cls, name, orig in reversed(self._kept):
            setattr(cls, name, orig)
        self._kept.clear()
        if _current is self:
            _current = None

    @property
    def installed(self) -> bool:
        return bool(self._kept)


_current: Guard | None = None
_inside = threading.local()      # `depth`: `layer()` blocks open on this thread


@contextmanager
def layer() -> Iterator[None]:
    """A block of the GPU layer's own calls, proven not to wait: not recorded."""
    _inside.depth = getattr(_inside, "depth", 0) + 1
    try:
        yield
    finally:
        _inside.depth -= 1


def _in_layer() -> bool:
    return getattr(_inside, "depth", 0) > 0


def current() -> Guard | None:
    """The installed guard, or None."""
    return _current


def _wrap_method(guard: Guard, orig: Callable, kind: str, applies: Callable[[tuple, dict], bool]):
    ident = guard.thread
    clock = time.perf_counter

    def wrapped(self, *a, **k):
        if threading.get_ident() != ident or not applies(a, k) or _in_layer():
            return orig(self, *a, **k)
        t0 = clock()
        try:
            return orig(self, *a, **k)
        finally:
            guard.note(kind, (clock() - t0) * 1000.0)

    wrapped.__name__ = getattr(orig, "__name__", kind)
    wrapped.__qualname__ = getattr(orig, "__qualname__", kind)
    wrapped.__doc__ = getattr(orig, "__doc__", None)
    wrapped.__wrapped__ = orig      # type: ignore[attr-defined]
    return wrapped


def _wrap_property(guard: Guard, orig: property, kind: str) -> property:
    ident = guard.thread
    clock = time.perf_counter
    fget = orig.fget
    assert fget is not None

    def get(self):
        if threading.get_ident() != ident or _in_layer():
            return fget(self)
        t0 = clock()
        try:
            return fget(self)
        finally:
            guard.note(kind, (clock() - t0) * 1000.0)

    return property(get, orig.fset, orig.fdel, orig.__doc__)


def install(thread: int | None = None, *, timed: bool = False) -> Guard:
    """Wrap moderngl's waiting calls and return the guard that records them.
    `thread` is the ident of the thread to watch (`threading.get_ident()`),
    by default the caller's. Raises RuntimeError while another guard is
    installed."""
    global _current
    if _current is not None:
        raise RuntimeError("a GL guard is already installed")
    import moderngl

    guard = Guard(threading.get_ident() if thread is None else int(thread), bool(timed))
    for cls, name, kind, applies in _targets(moderngl):
        orig = cls.__dict__.get(name)
        if orig is None:
            continue
        if isinstance(orig, property):
            new: Any = _wrap_property(guard, orig, kind)
        else:
            new = _wrap_method(guard, orig, kind, applies)
        guard._kept.append((cls, name, orig))
        setattr(cls, name, new)
    _current = guard
    return guard


@contextmanager
def watching(thread: int | None = None, *, timed: bool = False) -> Iterator[Guard]:
    """`install` for the length of a ``with`` block."""
    guard = install(thread, timed=timed)
    try:
        yield guard
    finally:
        guard.uninstall()


def of_package(sites: dict[tuple[str, str], int], package: str = "hyperspace") -> dict[tuple[str, str], int]:
    """The entries of `sites` whose site is a module of `package` (a test's or a
    tool's own read is left out)."""
    def ours(s: str) -> bool:
        mod = s.split(":", 1)[0]
        return mod == package or mod.startswith(package + ".")
    return {k: v for k, v in sites.items() if ours(k[1])}
