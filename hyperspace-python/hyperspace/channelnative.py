"""The channel's two ends: ``hs_channel``, a Rust library of ours in ``native/hs_channel``
(built by ``tools/build_channel.sh``), loaded with ctypes.

`Intake` keeps the control API's sockets on a thread of its own, which takes what comes as it
comes and never takes Python's interpreter lock. The frame asks once for all that has come
(`Intake.take`) and hands over what is to be sent; neither waits for a socket. The messages cross
unread, as bytes.

Pictures and sound wait elsewhere: `Shelf` is where any thread of the engine takes them, as they
come, and waits for the next.

`Source` is a program's end: what reads hardware declares its ports, says what moved, sends its
pictures and sound and hears what the engine sets, and no call of it waits. `Standing` is a source as the engine knows it, and
`Heard` one thing said on a port, on either end.

There is no Python beside it: where the library is not built, an engine serves no client, and
`WHY_NOT` says what to run.

Between two machines everything is encrypted: each is known by its `Keys`, and is made known to the
other once (`pair`, `Intake.pair`). An `Intake` hears other machines only while it is told to
(`Intake.listen`)."""

from __future__ import annotations

import ctypes as C
import struct
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

import numpy as np

ABI = 5         # hs_channel's own (native/hs_channel/src/ffi.rs), moved with any change to what crosses
BUILD_HINT = "run tools/build_channel.sh"
_NAME = {"darwin": "libhs_channel.dylib", "win32": "hs_channel.dll"}.get(sys.platform, "libhs_channel.so")
PATH = Path(__file__).resolve().parent.parent / "native" / "hs_channel" / "out" / _NAME
WORDS = 4096                                    # the most bytes of words read back

ANSWER, REACH, EVENT, FEED, FORGET, SET, SAY, APART = range(8)   # `hc_send`'s `how`
# a port's kinds (`Port.kind`), and what `hs_send` is told of them
VALUE, TOTAL, BUTTON, MESSAGE, PICTURE, SOUND = range(6)
# what a picture is made of, by its number
ELEMENTS = (np.dtype(np.uint8), np.dtype(np.uint16), np.dtype(np.float32))
_SET, _ADD, _DOWN, _UP, _SAY = range(5)
# what is heard on a port (`Heard.what`): a value moved, or where one stands, told at a meeting; how
# far a total moved; a button pressed, let go, or held and not pressed now; a message
MOVED, STANDS, TURNED, DOWN, UP, HELD, SAID = range(7)


def _us(seconds: float) -> int:
    return max(0, round(seconds * 1e6))


class Limits(C.Structure):
    """How much each socket holds, and how long a silent client is waited for."""

    _fields_ = [(k, C.c_int32) for k in ("event_hwm", "feed_hwm", "fed_hwm", "heartbeat_ms",
                                         "heartbeat_timeout_ms")] + [
        (k, C.c_int64) for k in ("most_request", "most_fed")]


class _Taken(C.Structure):
    _fields_ = [("bytes", C.c_void_p), ("ends", C.POINTER(C.c_uint64))] + [
        (k, C.c_uint64) for k in ("requests", "fed", "gone", "sources", "heard", "not_sent")]


class _Read(C.Structure):
    _fields_ = [("held", C.c_void_p), ("bytes", C.c_void_p), ("len", C.c_uint64), ("age", C.c_uint64),
                ("missed", C.c_uint64)]


class Port(NamedTuple):
    """A port as its source declared it; `width` is how many numbers, or a sound's channels, `out`
    from the engine; a picture's `shape` and what it is made of (`dtype`); a sound's `rate`."""

    name: str
    kind: int
    width: int = 1
    out: bool = False
    shape: tuple[int, ...] = ()
    dtype: Any = None
    rate: int = 0


class Standing(NamedTuple):
    """A source: its name, whether it is there, its ports, each numbered by its place, and the
    machine it is on, by the name that was paired under ("" for this one)."""

    name: str
    open: bool
    ports: tuple[Port, ...]
    machine: str = ""


class Keys(NamedTuple):
    """A machine's own, as text: the public one is who it is, the secret one proves it."""

    public: str
    secret: str


class Card(NamedTuple):
    """What one machine keeps of another."""

    key: str
    name: str


class Pairing(NamedTuple):
    """How a pairing goes: whether its code is good still, the wrong ones tried, and who knew it."""

    open: bool
    wrong: int
    guest: Card | None


class Heard(NamedTuple):
    """Something said on port number `port` at `at` (microseconds, the hearer's clock): `value` is
    a tuple of numbers, a message's bytes, or empty for a button let go."""

    port: int
    what: int
    value: Any
    at: int


def _flat(shape: Any) -> tuple[int, ...]:
    """A shape of three, less the ones at its end."""
    a, b, c = shape
    return (a, b, c) if c > 1 else (a, b) if b > 1 else (a,)


def _standing(data: bytes) -> Standing:
    def name(at: int) -> tuple[str, int]:
        n = int.from_bytes(data[at:at + 2], sys.byteorder)
        return data[at + 2:at + 2 + n].decode(), at + 2 + n
    said, at = name(1)
    machine, at = name(at)
    ports = []
    while at < len(data):
        kind, out, width, a, *shape = struct.unpack_from("=BBH4I", data, at)
        port, at = name(at + 20)
        ports.append(Port(port, kind, width, bool(out), _flat(shape), ELEMENTS[a]) if kind == PICTURE else
                     Port(port, kind, width, bool(out), rate=a))
    return Standing(said, bool(data[0]), tuple(ports), machine)


def _heard(data: bytes) -> list[Heard]:
    out, at = [], 0
    while at < len(data):
        when, port, what, n = struct.unpack_from("=QHBxI", data, at)
        at += 16
        body = data[at:at + n]
        at += n
        value: Any = body if what == SAID else struct.unpack(f"={n // 4}{'i' if what == TURNED else 'f'}", body)
        out.append(Heard(port, what, value, when))
    return out


class Taken(NamedTuple):
    """What came: `requests` as (client, message), `fed` messages, the clients found `gone` as
    they were answered, and how many answers and events were `not_sent` since the start;
    the `sources` that came, went or declared ports, and what each source said (`heard`), each by
    the source it is."""

    requests: list[tuple[bytes, bytes]]
    fed: list[bytes]
    gone: list[bytes]
    not_sent: int
    sources: list[tuple[bytes, Standing]]
    heard: list[tuple[bytes, list[Heard]]]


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
    out = C.POINTER(at)
    for lib in (waits, quick):
        for name, args in (("hc_why", [at, n]), ("hc_open", [C.c_char_p, n, C.POINTER(Limits), out]),
                           ("hc_at", [at, at, n]), ("hc_close", [at]), ("hc_take", [at, n, n, C.POINTER(_Taken)]),
                           ("hc_waiting", [at, how]), ("hc_send", [at, how, C.c_char_p, n, C.c_char_p, n]),
                           ("hc_admit", [at, C.c_char_p, n]), ("hs_connect", [C.c_char_p, n, out]),
                           ("hs_port", [at, how, C.c_uint16, how, C.POINTER(C.c_uint32), C.c_char_p, n]),
                           ("hs_wanted", [at, C.c_uint16]), ("hs_picture", [at, C.c_uint16, at, n, C.c_uint64]),
                           ("hs_sound", [at, C.c_uint16, at, n, C.c_uint64]), ("hs_given_up", [at]),
                           ("hc_shelf", [at, out]), ("hc_keys", [at, n]), ("hc_now", []),
                           ("hc_afar", [at, how, C.c_char_p, n, at, n]), ("hs_pair", [C.c_char_p, n, at, n]), ("hc_release", [at, how]),
                           ("hc_read", [at, C.c_char_p, n, C.c_uint16, how, C.c_uint32, C.POINTER(_Read)]),
                           ("hs_send", [at, how, C.c_uint16, C.c_char_p, n]), ("hs_received", [at, out]),
                           ("hs_answered", [at]), ("hs_close", [at])):
            fn = getattr(lib, name)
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


def _card(line: str) -> Card:
    key, _, name = line.partition(" ")
    return Card(key, name)


def _line(card: Card) -> str:
    return f"{card.key} {' '.join(card.name.split())}"


def _said(lib: C.CDLL, call: Callable[[C.Array, int], int]) -> str:
    return _words(lambda to, n: _done(lib, call(to, n)))


def now() -> int:
    """The time now on the clock of `Heard.at`, in microseconds."""
    if QUICK is None:
        raise RuntimeError(WHY_NOT)
    return QUICK.hc_now()


def keys() -> Keys:
    """A new pair."""
    lib = WAITS
    if lib is None:
        raise RuntimeError(WHY_NOT)
    return Keys(*_said(lib, lib.hc_keys).split("\n"))


def pair(address: str, code: str, me: Card) -> Card:
    """Make this machine known to the engine that takes a pairing at `address` and shows `code`, and
    it to this one. Waits some seconds for it; `RuntimeError` in words."""
    lib = WAITS
    if lib is None:
        raise RuntimeError(WHY_NOT)
    words = "\n".join((address, code.replace("\n", " "), _line(me))).encode()
    return _card(_said(lib, lambda to, n: lib.hs_pair(words, len(words), to, n)))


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
        self.shelf = Shelf(h)

    def _open(self) -> C.c_void_p:
        if self._h is None:
            raise RuntimeError("the channel is closed")
        return self._h

    def take(self, requests: int, fed: int) -> Taken:
        """What has come since, at most so many requests, each client's in turn, and messages fed."""
        got = _Taken()
        n = _done(self._quick, self._quick.hc_take(self._open(), requests, fed, got))
        if not n:
            return Taken([], [], [], got.not_sent, [], [])
        ends = got.ends[:n]
        whole = C.string_at(got.bytes, ends[-1])
        parts = [whole[a:b] for a, b in zip([0, *ends], ends, strict=False)]
        r, f = 2 * got.requests, 2 * got.requests + got.fed
        g, s = f + got.gone, f + got.gone + 2 * got.sources
        return Taken(list(zip(parts[:r:2], parts[1:r:2], strict=True)), parts[r:f], parts[f:g], got.not_sent,
                     [(w, _standing(d)) for w, d in zip(parts[g:s:2], parts[g + 1:s:2], strict=True)],
                     [(w, _heard(d)) for w, d in zip(parts[s::2], parts[s + 1::2], strict=True)])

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

    def admit(self, tokens: list[str]) -> None:
        """Let in the sources that say one of `tokens`."""
        text = "\n".join(tokens).encode()
        _done(self._quick, self._quick.hc_admit(self._open(), text, len(text)))

    def _afar(self, how: int, words: str) -> str:
        h, text, lib = self._open(), words.encode(), self._waits
        return _said(lib, lambda to, n: lib.hc_afar(h, how, text, len(text), to, n))

    def listen(self, address: str, secret: str) -> str:
        """Hear the sources of other machines at `address`, as the one whose secret key this is: where
        that came to be. "": no more."""
        return self._afar(0, f"{address}\n{secret}" if address else "")

    def admit_machines(self, paired: list[Card]) -> None:
        """Let in these machines and no other; one that is not among them any more is gone."""
        self._afar(1, "\n".join(map(_line, paired)))

    def pair(self, address: str, code: str, me: Card | None) -> str:
        """Take one machine that knows `code` at `address`: where that came to be. "": none any more."""
        return self._afar(2, "\n".join((address, code, _line(me))) if address and me is not None else "")

    def pairing(self) -> Pairing:
        good, wrong, guest = self._afar(3, "").split("\n")
        return Pairing(good == "1", int(wrong), _card(guest) if guest else None)

    def set(self, whose: bytes, port: int, *value: float) -> None:
        """Source `whose` hears `value` on its port number `port`, one that goes out; of a port of
        pictures or sound, how often one is wanted (times a second; 0, not at all)."""
        self._send(SET, whose, struct.pack(f"=H{len(value)}f", port, *value))

    def say(self, whose: bytes, port: int, message: bytes) -> None:
        self._send(SAY, whose, struct.pack("=H", port) + message)

    def apart(self) -> None:
        """Read pictures from now on as if every source were on another machine: in pieces."""
        self._send(APART, b"", b"")

    def close(self) -> None:
        h, self._h = self._h, None
        if h is not None:
            _done(self._waits, self._waits.hc_close(h))


class _Held:
    """The bytes of something taken, where they lie; let go of when nothing reads them any more."""

    def __init__(self, got: _Read):
        self._held = got.held
        self._bytes = (C.c_uint8 * got.len).from_address(got.bytes)

    def __buffer__(self, flags: int) -> memoryview:
        return memoryview(self._bytes).toreadonly()

    def __del__(self) -> None:
        if QUICK is not None:
            QUICK.hc_release(self._held, 0)


class Shelf:
    """The pictures and the sound that have come and not been read. For any thread, and still there
    when the intake has closed, with nothing more to come."""

    def __init__(self, intake: Any):
        if WAITS is None or QUICK is None:
            raise RuntimeError(WHY_NOT)
        self._waits, self._quick = WAITS, QUICK
        self._h: C.c_void_p | None = None
        h = C.c_void_p()
        _done(self._quick, self._quick.hc_shelf(intake, h))
        self._h = h

    def _take(self, whose: bytes, port: int, sound: bool, wait: float) -> _Read | None:
        got, ms = _Read(), max(0, round(wait * 1000))
        lib = self._waits if ms else self._quick
        return got if _done(lib, lib.hc_read(self._h, whose, len(whose), port, sound, ms, got)) else None

    def picture(self, whose: bytes, number: int, port: Port, wait: float = 0.0) -> tuple[np.ndarray, float] | None:
        """The newest picture of source `whose` on its port `number`, and how many seconds ago it was
        made; waits at most `wait` s for one. The array is read only and lies in the memory the source
        wrote it in, one of a few places: keep a copy of one kept long."""
        got = self._take(whose, number, False, wait)
        if got is None:
            return None
        return np.frombuffer(_Held(got), port.dtype).reshape(port.shape), got.age / 1e6

    def sound(self, whose: bytes, number: int, port: Port, wait: float = 0.0) -> tuple[np.ndarray, int] | None:
        """All the sound there is (samples × channels), and how many samples were lost before it."""
        got = self._take(whose, number, True, wait)
        return None if got is None else (
            np.frombuffer(_Held(got), np.float32).reshape(-1, port.width), got.missed)

    def __del__(self) -> None:
        h, self._h = self.__dict__.get("_h"), None
        if h is not None:
            self._quick.hc_release(h, 1)


class Source:
    """A program's end: a source called `name` of the engine at `address` (its requests), let in by
    `token`; or with `own`, of an engine on another machine, at the address it listens at, whose public
    key is `token`. The engine need not be there yet, and is found again whenever it goes. For one
    thread."""

    def __init__(self, address: str, name: str, token: str, own: Keys | None = None):
        if WAITS is None or QUICK is None:
            raise RuntimeError(WHY_NOT)
        self._waits, self._quick = WAITS, QUICK
        self._h: C.c_void_p | None = None
        h, text = C.c_void_p(), "\n".join((address, name.replace("\n", " "), token, *(own or ()))).encode()
        _done(self._waits, self._waits.hs_connect(text, len(text), h))
        self._h = h

    def _open(self) -> C.c_void_p:
        if self._h is None:
            raise RuntimeError("the source is closed")
        return self._h

    def port(self, name: str, kind: int, *, width: int = 1, out: bool = False) -> int:
        """Declare a port: its number."""
        return self._port(name, kind, width, out, (0, 0, 0, 0))

    def picture_port(self, name: str, shape: tuple[int, ...], dtype: Any) -> int:
        """Declare a port of pictures, all of one `shape` (at most three long)."""
        return self._port(name, PICTURE, 0, False,
                          (ELEMENTS.index(np.dtype(dtype)), *shape, *(1,) * (3 - len(shape))))

    def sound_port(self, name: str, rate: int, channels: int) -> int:
        return self._port(name, SOUND, channels, False, (rate, 0, 0, 0))

    def _port(self, name: str, kind: int, width: int, out: bool, more: tuple[int, ...]) -> int:
        said = name.encode()
        return _done(self._quick, self._quick.hs_port(self._open(), kind, width, out, (C.c_uint32 * 4)(*more),
                                                      said, len(said)))

    def wanted(self, port: int) -> float:
        """How often the engine wants a picture of `port`, or its sound: times a second, 0 for not now."""
        return _done(self._quick, self._quick.hs_wanted(self._open(), port)) / 1000

    def picture(self, port: int, picture: np.ndarray, age: float = 0.0) -> bool:
        """`picture`, made `age` s ago, sent if the engine wants one now: whether it was."""
        a = np.ascontiguousarray(picture)
        return bool(_done(self._waits, self._waits.hs_picture(self._open(), port, a.ctypes.data, a.nbytes, _us(age))))

    def sound(self, port: int, samples: np.ndarray, age: float = 0.0) -> None:
        """`samples` (samples × channels), which go on from the last, the first made `age` s ago."""
        a = np.ascontiguousarray(samples, np.float32)
        _done(self._quick, self._quick.hs_sound(self._open(), port, a.ctypes.data, a.size, _us(age)))

    @property
    def given_up(self) -> int:
        """Pictures, and blocks of sound, that were wanted and not sent since it began: a newer one
        came, or the engine was reading too many."""
        return _done(self._quick, self._quick.hs_given_up(self._open()))

    def _send(self, how: int, port: int, data: bytes) -> bool:
        return not _done(self._quick, self._quick.hs_send(self._open(), how, port, data, len(data)))

    def set(self, port: int, *value: float) -> None:
        self._send(_SET, port, struct.pack(f"={len(value)}f", *value))

    def add(self, port: int, *by: int) -> None:
        """A total moved by so many whole steps."""
        self._send(_ADD, port, struct.pack(f"={len(by)}i", *by))

    def down(self, port: int, how_hard: float = 1.0) -> bool:
        """Pressed. False: not taken, since so much waits for an engine that is not there."""
        return self._send(_DOWN, port, struct.pack("=f", how_hard))

    def up(self, port: int) -> bool:
        return self._send(_UP, port, b"")

    def say(self, port: int, message: bytes) -> bool:
        return self._send(_SAY, port, message)

    def received(self) -> list[Heard]:
        """What the engine has said since on the ports that go out."""
        at = C.c_void_p()
        n = _done(self._quick, self._quick.hs_received(self._open(), at))
        return _heard(C.string_at(at, n)) if n else []

    @property
    def answered(self) -> bool:
        """The engine is there."""
        return bool(_done(self._quick, self._quick.hs_answered(self._open())))

    def close(self) -> None:
        h, self._h = self._h, None
        if h is not None:
            _done(self._waits, self._waits.hs_close(h))
