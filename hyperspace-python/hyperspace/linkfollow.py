"""Ableton Link, listened to: the tempo and the beat of a Link session —
Rekordbox's, with its LINK button on — read off the wire, never joined.

Rekordbox has no other way to say its tempo to a program on the same
computer: Pro DJ Link wants ports 50000–50002, which Rekordbox holds, and it
sends no MIDI clock. With LINK on it is a Link peer, and a Link peer
announces itself several times a second by UDP multicast to
``224.76.78.75:20808`` on every interface it finds, the loopback among
them, with multicast loopback on there — so a listener on the same Mac
hears it with no network at all.

A follower **never announces itself**. It is no peer: no Link app counts
it, and nothing it does can move the session's tempo. It does two things:

  * **Listens** to the discovery messages (`parse_discovery`): an 8-byte
    protocol header ``_asdp_v\\x01``, the message type (alive, response,
    bye-bye), a TTL in seconds, a 2-byte group id, the peer's 8-byte node
    id, then entries — a 4-byte key, a 4-byte size, the value, all big
    endian. ``tmln`` is the session's timeline (`Timeline`: µs per beat,
    the beat origin in µbeats, the time origin in µs of the session's
    *ghost* time); ``sess`` the session's id; ``mep4`` the IPv4 address and
    port the peer answers pings on. A peer is gone after its TTL with no
    message, or at its bye-bye.
  * **Measures** where the session's ghost time is against this
    computer's clock (`ping`, `parse_pong`): a ping ``_link_v\\x01``, type 1,
    carrying ``__ht``, the host time it left; a peer's ping responder
    answers anyone with a pong, type 2, carrying ``sess``, ``__gt`` (its
    ghost time on receipt) and the ping's own entries back. One sample is
    ``gt − (sent + received) / 2``; the offset is the median of
    `SAMPLES` of them, measured again every `REMEASURE_S` and whenever the
    session changes.

Then ``beat(t) = beat_origin + (t + offset − time_origin) / µs_per_beat``.
The beat count is the session's, not a bar: Link aligns phase only within a
peer's own quantum, and Rekordbox's bar 1 is not reliable, so the clock
takes the BPM and the beat's phase and leaves the bar to its trigger
(`tempo.Clock` with `link`).

Times are seconds from `now` (``time.perf_counter`` by default); a frame
time from another clock is mapped through the moment `poll` is called.
Imports nothing from the package.
"""

from __future__ import annotations

import select
import socket
import struct
import threading
import time
from dataclasses import dataclass, field
from statistics import median

GROUP = "224.76.78.75"
PORT = 20808
DISCOVERY = b"_asdp_v\x01"
MEASURE = b"_link_v\x01"
ALIVE, RESPONSE, BYEBYE = 1, 2, 3
PING, PONG = 1, 2
_HEAD = struct.Struct(">BBH8s")          # type, ttl, group id, node id
_ENTRY = struct.Struct(">4sI")           # key, size
_TIMELINE = struct.Struct(">qqq")        # µs per beat, µbeats, µs
_MEP4 = struct.Struct(">IH")             # address, port
_MICROS = struct.Struct(">q")
MAX_DATAGRAM = 512                       # Link's own message cap
MAX_READ = 64                            # datagrams a socket gives up per poll
SAMPLES = 5                              # pongs whose median is the offset
PING_GAP_S = 0.05                        # between the pings of a measurement
PING_TIMEOUT_S = 0.5                     # a measurement with no pong starts again
REMEASURE_S = 10.0
READ_WAIT_S = 0.01                       # the reader thread's longest wait between steps


@dataclass(frozen=True)
class Timeline:
    """A session's tempo and the beat at one instant of its ghost time."""

    micros_per_beat: int
    beat_origin: int                     # µbeats
    time_origin: int                     # µs, ghost time

    @property
    def bpm(self) -> float:
        return 60e6 / self.micros_per_beat

    def beat_at(self, ghost_us: float) -> float:
        return (self.beat_origin + (ghost_us - self.time_origin) * 1e6
                / self.micros_per_beat) / 1e6


@dataclass(frozen=True)
class Announce:
    """One discovery message: who sent it and what its session reads."""

    kind: int
    ttl: int
    node: bytes
    timeline: Timeline | None = None
    session: bytes | None = None
    endpoint: tuple[str, int] | None = None


def entries(data: bytes) -> dict[bytes, bytes]:
    """The key → value entries of a payload; a size past the end is no payload."""
    out, at = {}, 0
    while at + _ENTRY.size <= len(data):
        key, size = _ENTRY.unpack_from(data, at)
        at += _ENTRY.size
        if at + size > len(data):
            raise ValueError("an entry runs past the message")
        out[key] = data[at:at + size]
        at += size
    return out


def parse_discovery(data: bytes) -> Announce | None:
    """A discovery message, or None for anything else (a short or foreign packet)."""
    if not data.startswith(DISCOVERY) or len(data) < len(DISCOVERY) + _HEAD.size:
        return None
    kind, ttl, _group, node = _HEAD.unpack_from(data, len(DISCOVERY))
    try:
        found = entries(data[len(DISCOVERY) + _HEAD.size:])
    except ValueError:
        return None
    timeline = session = endpoint = None
    if len(found.get(b"tmln", b"")) == _TIMELINE.size:
        mpb, beats, origin = _TIMELINE.unpack(found[b"tmln"])
        timeline = Timeline(mpb, beats, origin) if mpb > 0 else None
    if len(found.get(b"sess", b"")) == 8:
        session = found[b"sess"]
    if len(found.get(b"mep4", b"")) == _MEP4.size:
        addr, port = _MEP4.unpack(found[b"mep4"])
        endpoint = (socket.inet_ntoa(struct.pack(">I", addr)), port)
    return Announce(kind, ttl, node, timeline, session, endpoint)


def ping(host_us: int) -> bytes:
    """A measurement ping stamped with this computer's time, µs."""
    return MEASURE + bytes([PING]) + _ENTRY.pack(b"__ht", 8) + _MICROS.pack(host_us)


def parse_pong(data: bytes) -> tuple[bytes, int, int] | None:
    """A pong's (session, ghost time, the ping's host time), µs; else None."""
    if not data.startswith(MEASURE) or len(data) < len(MEASURE) + 1:
        return None
    if data[len(MEASURE)] != PONG:
        return None
    try:
        found = entries(data[len(MEASURE) + 1:])
    except ValueError:
        return None
    if not all(len(found.get(k, b"")) == 8 for k in (b"sess", b"__gt", b"__ht")):
        return None
    return (found[b"sess"], _MICROS.unpack(found[b"__gt"])[0],
            _MICROS.unpack(found[b"__ht"])[0])


# ---------------------------------------------------------------- the follower

@dataclass
class Peer:
    timeline: Timeline | None
    session: bytes | None
    endpoint: tuple[str, int] | None
    until: float                         # s, `now`'s: gone after this with no word


@dataclass
class _Measuring:
    session: bytes
    endpoint: tuple[str, int]
    samples: list[float] = field(default_factory=list)
    sent: float = -1.0                   # s, the last ping


def multicast_socket() -> socket.socket:
    """Bound to Link's port beside every Link app on this computer (each
    sets SO_REUSEADDR, as this does) and in its group on the loopback and on
    the default interface."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("", PORT))
    joined = 0
    for iface in ("127.0.0.1", "0.0.0.0"):
        try:
            s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                         socket.inet_aton(GROUP) + socket.inet_aton(iface))
            joined += 1
        except OSError:
            pass
    if not joined:
        s.close()
        raise OSError(f"could not join {GROUP} on any interface")
    s.setblocking(False)
    return s


def unicast_socket() -> socket.socket:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    s.bind(("0.0.0.0", 0))
    s.setblocking(False)
    return s


class Follower:
    """A Link session followed, read once a frame by `poll`.

    `watch` is anything whose `running` says whether Rekordbox runs (the
    idle lights' `AppWatch`) and whose `stop` ends it; None says nothing.
    `step` reads what arrived, drops peers past their TTL and pings while a
    measurement is due. With its own sockets a thread runs it (`READ_WAIT_S`
    at most between steps), so a pong is stamped when it lands rather than
    at the next frame, which would put the offset half a frame out; handed
    sockets, `poll` runs it. `poll(t)` answers ``(bpm, beat at t)`` once a
    session has a timeline and a measured offset, else None. `words` says
    where it is in words for the panel. `close` stops the thread and lets go
    of its sockets and its watch.
    """

    def __init__(self, now=time.perf_counter, *, sockets=None, watch=None):
        self.now = now
        self.peers: dict[bytes, Peer] = {}
        self.offset_us: float | None = None   # ghost − host, of `session`
        self.session: bytes | None = None
        self.measured_at = 0.0
        self.error = ""
        self._measuring: _Measuring | None = None
        self.watch = watch
        own = sockets is None
        if own:
            try:
                sockets = (multicast_socket(), unicast_socket())
            except OSError as e:
                self.error, sockets = str(e), (None, None)
        self.mcast, self.ucast = sockets
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        if own and self.mcast is not None:
            self._thread = threading.Thread(target=self._run, name="link-follow", daemon=True)
            self._thread.start()

    # ---- what arrived ----

    def hear(self, data: bytes, at: float | None = None) -> None:
        """One datagram from either socket, at `now` unless given."""
        at = self.now() if at is None else at
        a = parse_discovery(data)
        if a is not None:
            if a.kind == BYEBYE:
                self.peers.pop(a.node, None)
            elif a.kind in (ALIVE, RESPONSE):
                self.peers[a.node] = Peer(a.timeline, a.session, a.endpoint, at + a.ttl)
            return
        pong = parse_pong(data)
        m = self._measuring
        if pong is None or m is None:
            return
        session, ghost_us, sent_us = pong
        if session != m.session:
            return
        m.samples.append(ghost_us - (sent_us + at * 1e6) / 2)
        if len(m.samples) >= SAMPLES:
            self.offset_us, self.session = median(m.samples), m.session
            self.measured_at, self._measuring = at, None

    def _read(self, sock) -> None:
        if sock is None:
            return
        for _ in range(MAX_READ):
            try:
                data = sock.recv(MAX_DATAGRAM)
            except (BlockingIOError, InterruptedError):
                return
            except OSError as e:
                self.error = str(e)
                return
            with self._lock:
                self.hear(data)

    def step(self) -> None:
        """Read what arrived, drop the peers past their TTL, ping when due."""
        self._read(self.mcast)
        self._read(self.ucast)
        with self._lock:
            host = self.now()
            self.peers = {k: p for k, p in self.peers.items() if p.until >= host}
            self._measure(host)

    def _run(self) -> None:
        socks = [s for s in (self.mcast, self.ucast) if s is not None]
        while not self._stop.is_set():
            try:
                select.select(socks, [], [], READ_WAIT_S)
                self.step()
            except (OSError, ValueError):        # a socket closed under it
                if self._stop.is_set():
                    return
                time.sleep(READ_WAIT_S)

    # ---- once a frame ----

    def poll(self, t: float) -> tuple[float, float, int] | None:
        """``(bpm, beat, 1)`` at frame time `t` — taken as now — or None: the
        session's beat says nothing of a bar, so only its phase counts."""
        if self._thread is None:
            self.step()
        with self._lock:
            tl = self.timeline()
            if tl is None or self.offset_us is None:
                return None
            return tl.bpm, tl.beat_at(self.now() * 1e6 + self.offset_us), 1

    def timeline(self) -> Timeline | None:
        """The timeline of the measured session, from whichever of its peers
        spoke last."""
        best = None
        for p in self.peers.values():
            if p.timeline is not None and p.session == self.session and (
                    best is None or p.until > best.until):
                best = p
        return best.timeline if best is not None else None

    def _target(self) -> Peer | None:
        """A peer to measure against: the measured session's if it is still
        here, else whichever session spoke last."""
        ready = [p for p in self.peers.values()
                 if p.session is not None and p.endpoint is not None]
        same = [p for p in ready if p.session == self.session]
        pool = same or ready
        return max(pool, key=lambda p: p.until) if pool else None

    def _measure(self, host: float) -> None:
        target = self._target()
        if target is None:
            self._measuring = None
            return
        assert target.session is not None and target.endpoint is not None
        due = (self.offset_us is None or target.session != self.session
               or host - self.measured_at > REMEASURE_S)
        m = self._measuring
        if m is not None and (m.session != target.session
                              or host - m.sent > PING_TIMEOUT_S):
            m = self._measuring = None
        if m is None:
            if not due:
                return
            m = self._measuring = _Measuring(target.session, target.endpoint)
        if host - m.sent >= PING_GAP_S:
            self._send(ping(int(host * 1e6)), m.endpoint)
            m.sent = host

    def _send(self, data: bytes, to: tuple[str, int]) -> None:
        if self.ucast is None:
            return
        try:
            self.ucast.sendto(data, to)
        except OSError as e:
            self.error = str(e)

    # ---- in words ----

    @property
    def linked(self) -> bool:
        return self.offset_us is not None and self.timeline() is not None

    def words(self) -> str:
        """The link's state for the panel, short enough for the tempo block's row."""
        if self.error and self.mcast is None:
            return f"Link failed: {self.error}"
        if self.linked:
            n = len(self.peers)
            return f"Linked · {n} Link peer{'s' if n != 1 else ''}"
        if self.peers:
            return "Linking…"
        running = getattr(self.watch, "running", None)
        if running is False:
            return "Rekordbox isn't running"
        if running is True:
            return "Turn on LINK in Rekordbox"
        return "Listening for Link…"

    def close(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(2 * READ_WAIT_S + 1.0)
        for s in (self.mcast, self.ucast):
            if s is not None:
                s.close()
        self.mcast = self.ucast = None
        if self.watch is not None:
            self.watch.stop()


def connect(clock, source=None, watch=None):
    """`clock` follows `source` from now on (anything with `poll` and `close`):
    by default a Link session, Rekordbox's once its LINK is on."""
    disconnect(clock)
    clock.link = source if source is not None else Follower(watch=watch)
    return clock.link


def disconnect(clock) -> None:
    """`clock` runs free again from where the session left it."""
    link = getattr(clock, "link", None)
    if link is not None:
        link.close()
    clock.link = None
