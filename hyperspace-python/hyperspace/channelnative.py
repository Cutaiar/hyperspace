"""The engine's end of the channel: ``hs_channel``, a Rust library of ours in
``native/hs_channel`` (built by ``tools/build_channel.sh``), loaded with ctypes.

`Intake` keeps the control API's sockets on a thread of its own, which takes what comes as it
comes and never takes Python's interpreter lock. The frame asks once for all that has come
(`Intake.take`) and hands over what is to be sent; neither waits for a socket. The messages cross
unread, as bytes.

There is no Python beside it: where the library is not built, an engine serves no client, and
`WHY_NOT` says what to run."""

from __future__ import annotations

import ctypes as C
import sys
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

ABI = 1         # hs_channel's own (native/hs_channel/src/ffi.rs), moved with any change to what crosses
BUILD_HINT = "run tools/build_channel.sh"
_NAME = {"darwin": "libhs_channel.dylib", "win32": "hs_channel.dll"}.get(sys.platform, "libhs_channel.so")
PATH = Path(__file__).resolve().parent.parent / "native" / "hs_channel" / "out" / _NAME
WORDS = 4096                                    # the most bytes of words read back

ANSWER, REACH, EVENT, FEED, FORGET = range(5)   # `hc_send`'s `how`


class Limits(C.Structure):
    """How much each socket holds, and how long a silent client is waited for."""

    _fields_ = [(k, C.c_int32) for k in ("event_hwm", "feed_hwm", "fed_hwm", "heartbeat_ms",
                                         "heartbeat_timeout_ms")] + [
        (k, C.c_int64) for k in ("most_request", "most_fed")]


class _Taken(C.Structure):
    _fields_ = [("bytes", C.c_void_p), ("ends", C.POINTER(C.c_uint64))] + [
        (k, C.c_uint64) for k in ("requests", "fed", "gone", "not_sent")]


class Taken(NamedTuple):
    """What came: `requests` as (client, message), `fed` messages, the clients found `gone` as
    they were answered, and how many answers and events were `not_sent` since the start."""

    requests: list[tuple[bytes, bytes]]
    fed: list[bytes]
    gone: list[bytes]
    not_sent: int


def _load(path: Path) -> tuple[C.CDLL | None, C.PyDLL | None, str]:
    """The library at `path` twice: letting the interpreter lock go for a call, for the calls that
    wait; and keeping it, for those that return at once, which would spend longer getting the lock
    back. Or None and why there is none."""
    try:
        waits, quick = C.CDLL(str(path)), C.PyDLL(str(path))
        waits.hc_abi.restype, waits.hc_abi.argtypes = C.c_int32, []
        abi = waits.hc_abi()
    except (OSError, AttributeError) as e:
        return None, None, f"hs_channel is not built: {BUILD_HINT}" if not path.exists() else str(e)
    if abi != ABI:
        return None, None, f"hs_channel is ABI {abi}, this build needs {ABI}: {BUILD_HINT} again"
    at, n, how = C.c_void_p, C.c_size_t, C.c_int32
    for lib in (waits, quick):
        for name, args in (("why", [at, n]), ("open", [C.c_char_p, n, C.POINTER(Limits), C.POINTER(at)]),
                           ("at", [at, at, n]), ("close", [at]), ("take", [at, n, n, C.POINTER(_Taken)]),
                           ("waiting", [at, how]), ("send", [at, how, C.c_char_p, n, C.c_char_p, n])):
            fn = getattr(lib, f"hc_{name}")
            fn.restype, fn.argtypes = C.c_int64, args
    return waits, quick, ""


WAITS, QUICK, WHY_NOT = _load(PATH)


def built() -> bool:
    return WAITS is not None


def _words(say: Callable[[C.Array, int], int]) -> str:
    """What `say` writes into the buffer it is handed, whose length it returns."""
    to = C.create_string_buffer(WORDS)
    n = say(to, WORDS)
    return to.raw[:n].decode(errors="replace")


def _done(lib: C.CDLL, said: int) -> int:
    if said == -1:
        raise RuntimeError(f"the channel: {_words(lib.hc_why)}")
    if said < 0:
        raise ValueError("hs_channel refused its arguments")
    return said


class Intake:
    """The door on four `addresses` (requests, events, feeds, fed), open until `close`; `at` is
    where each came to be. For one thread at a time."""

    def __init__(self, addresses: list[str], limits: Limits):
        if WAITS is None or QUICK is None:
            raise RuntimeError(WHY_NOT)
        self._waits, self._quick = WAITS, QUICK
        self._h: C.c_void_p | None = None
        h, text = C.c_void_p(), "\n".join(addresses).encode()
        _done(self._waits, self._waits.hc_open(text, len(text), limits, h))
        self._h = h
        self.at = _words(lambda to, n: self._quick.hc_at(h, to, n)).split("\n")

    def _open(self) -> C.c_void_p:
        if self._h is None:
            raise RuntimeError("the channel is closed")
        return self._h

    def take(self, requests: int, fed: int) -> Taken:
        """What has come since, at most so many requests, each client's in turn, and messages fed."""
        got = _Taken()
        n = _done(self._quick, self._quick.hc_take(self._open(), requests, fed, got))
        if not n:
            return Taken([], [], [], got.not_sent)
        ends = got.ends[:n]
        whole = C.string_at(got.bytes, ends[-1])
        parts = [whole[a:b] for a, b in zip([0, *ends], ends, strict=False)]
        r, f = 2 * got.requests, 2 * got.requests + got.fed
        return Taken(list(zip(parts[:r:2], parts[1:r:2], strict=True)), parts[r:f], parts[f:], got.not_sent)

    def waiting(self) -> tuple[int, int]:
        """How many requests, and messages fed, have come and not been taken."""
        h = self._open()
        return self._quick.hc_waiting(h, 0), self._quick.hc_waiting(h, 1)

    def _send(self, how: int, to: bytes, data: bytes, lib: C.CDLL | None = None) -> int:
        lib = lib or self._quick
        return _done(lib, lib.hc_send(self._open(), how, to, len(to), data, len(data)))

    def answer(self, whose: bytes, data: bytes) -> None:
        """`data` to the client `whose`, now or never; one that is gone is in a later `take`."""
        self._send(ANSWER, whose, data)

    def reach(self, whose: bytes, data: bytes) -> bool:
        """`data` sent, and whether the client is there: waits for the sockets' thread to say."""
        return bool(self._send(REACH, whose, data, self._waits))

    def event(self, data: bytes) -> None:
        self._send(EVENT, b"", data)

    def newest(self, topic: bytes, data: bytes) -> None:
        """`data` is what `topic` says now: sent to whoever has joined it, and whole to each who
        joins it later; a newer one takes its place if it has not gone."""
        self._send(FEED, topic, data)

    def forget(self, topic: bytes) -> None:
        self._send(FORGET, topic, b"")

    def close(self) -> None:
        h, self._h = self._h, None
        if h is not None:
            _done(self._waits, self._waits.hc_close(h))
