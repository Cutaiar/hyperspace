"""Pro DJ Link, listened to: the beat of the CDJs on the DJ's network, and
which mixer channels are on air — read off the broadcast, never joined.

Pioneer players (CDJ-2000NXS2, CDJ-3000, XDJs) and mixers (DJM-900NXS2,
DJM-V10) speak Pro DJ Link over Ethernet. Every packet starts with the ten
bytes ``Qspt1WmJOL`` (`MAGIC`), then its kind at ``0x0a``, the device's name
in the twenty bytes from ``0x0b``, and for the kinds read here a device
number at ``0x21``. On UDP port 50001 (`PORT`), to the broadcast address:

  * **Beat** (kind ``0x28``, 96 bytes), from each player while it plays an
    analysed track, at the start of every beat: the track's BPM × 100 at
    ``0x5a``–``0x5b``, the pitch at ``0x55``–``0x57`` (``0x100000`` is ±0 %),
    and the beat within the bar, 1–4, at ``0x5c``. A mixer (device 33 and
    up) sends them too, all the time, with no regard for the players'
    downbeats: they are ignored.
  * **Channels on air** (kind ``0x03``), from the mixer: a flag per channel,
    1–4 at ``0x24``–``0x27``; the six-channel form (the DJM-V10's, 53
    bytes) adds 5 and 6 at ``0x2d``–``0x2e``.

The arrival of a beat packet is the beat, so a thread reads the socket and
stamps each one as it lands (`READ_WAIT_S`). Which player's beat to follow
(`Listener.choose`), with nothing sent to the network to ask: the one
followed while it still plays, else a playing one whose channel is on air,
else the one that beat last. A player is playing while its next beat is no
later than `LATE_BEATS` beats away. Which player is the tempo master is not
known this way: that needs status packets, which a player sends only to a
device that announces itself on the network.

Port 50001 is Rekordbox's too when it links to CDJs, and only one program on
a computer may hold it, so the listener holds it only while `allowed()`
says so — the caller's "Rekordbox is not running here" — and lets go when
it stops saying so.

`poll(t)` answers ``(bpm, beat, 4)``: the effective BPM and the beat counted
from the player's bar 1, so the beat's whole part mod 4 is where in the bar
it is. Imports nothing from the package.
"""

from __future__ import annotations

import select
import socket
import threading
import time
from dataclasses import dataclass

PORT = 50001
MAGIC = b"Qspt1WmJOL"
BEAT, ON_AIR = 0x28, 0x03
BEAT_LEN = 0x60
ON_AIR_LEN, ON_AIR_SIX_LEN = 0x2d, 0x35
MIXER_FROM = 33                          # device numbers from here are mixers
BAR = 4                                  # a player counts its bar in fours
NO_PITCH = 0x100000
LATE_BEATS = 1.5                         # beats with no packet before a player has stopped
ON_AIR_FOR_S = 2.0                       # how long a mixer's on-air word holds
READ_WAIT_S = 0.01
OPEN_EVERY_S = 2.0                       # between tries to open the port


@dataclass(frozen=True)
class Beat:
    device: int
    name: str
    bpm: float                           # the effective tempo: the track's × the pitch
    in_bar: int                          # 1–4

    @property
    def from_player(self) -> bool:
        return self.device < MIXER_FROM


def _name(data: bytes) -> str:
    return data[0x0b:0x1f].split(b"\x00", 1)[0].decode("ascii", "replace").strip()


def kind(data: bytes) -> int | None:
    """The packet's kind, or None for anything that is not Pro DJ Link."""
    return data[0x0a] if len(data) > 0x0a and data.startswith(MAGIC) else None


def parse_beat(data: bytes) -> Beat | None:
    if kind(data) != BEAT or len(data) < BEAT_LEN:
        return None
    pitch = int.from_bytes(data[0x55:0x58], "big") / NO_PITCH
    bpm = int.from_bytes(data[0x5a:0x5c], "big") / 100.0 * pitch
    return Beat(data[0x21], _name(data), bpm, data[0x5c])


def parse_on_air(data: bytes) -> frozenset[int] | None:
    """The channels on air, 1-based."""
    if kind(data) != ON_AIR or len(data) < ON_AIR_LEN:
        return None
    on = {c for c in range(1, 5) if data[0x23 + c]}
    if len(data) >= ON_AIR_SIX_LEN:
        on |= {c for c in (5, 6) if data[0x28 + c]}
    return frozenset(on)


def beat_socket() -> socket.socket:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("", PORT))
    s.setblocking(False)
    return s


@dataclass
class Heard:
    beat: Beat
    at: float                            # s, `now`'s: when it landed


class Listener:
    """The players' beats on port 50001, read on a thread of its own.

    `allowed` says whether the port may be held now (default always);
    `opener` makes the socket. Handed `sockets` (tests), it opens nothing
    and starts no thread: `poll` reads them.
    """

    def __init__(self, now=time.perf_counter, *, allowed=lambda: True, opener=beat_socket,
                 sock=None, threaded: bool = True):
        self.now, self.allowed, self.opener = now, allowed, opener
        self.heard: dict[int, Heard] = {}
        self.on_air: frozenset[int] | None = None
        self.on_air_at = -1e9
        self.following: int | None = None
        self.error = ""
        self.held_back = False            # not allowed the port just now
        self.sock = sock
        self._tried = -1e9
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        if sock is None and threaded:
            self._thread = threading.Thread(target=self._run, name="prolink-beats", daemon=True)
            self._thread.start()

    # ---- the port ----

    def _hold(self) -> None:
        """Open the port while allowed, let it go when not."""
        if not self.allowed():
            self.held_back = True
            if self.sock is not None:
                self.sock.close()
                self.sock = None
            return
        self.held_back = False
        if self.sock is None and self.now() - self._tried >= OPEN_EVERY_S:
            self._tried = self.now()
            try:
                self.sock = self.opener()
                self.error = ""
            except OSError as e:
                self.error = str(e)

    # ---- what arrived ----

    def hear(self, data: bytes, at: float | None = None) -> None:
        at = self.now() if at is None else at
        with self._lock:
            b = parse_beat(data)
            if b is not None:
                if b.from_player and 1 <= b.in_bar <= BAR and b.bpm > 0:
                    self.heard[b.device] = Heard(b, at)
                return
            on = parse_on_air(data)
            if on is not None:
                self.on_air, self.on_air_at = on, at

    def step(self) -> None:
        self._hold()
        if self.sock is None:
            return
        for _ in range(64):
            try:
                data = self.sock.recv(1500)
            except (BlockingIOError, InterruptedError):
                return
            except OSError as e:
                self.error = str(e)
                return
            self.hear(data)

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                if self.sock is not None:
                    select.select([self.sock], [], [], READ_WAIT_S)
                else:
                    self._stop.wait(READ_WAIT_S * 10)
                self.step()
            except (OSError, ValueError):
                if self._stop.is_set():
                    return
                time.sleep(READ_WAIT_S)

    # ---- which player ----

    def playing(self, host: float) -> dict[int, Heard]:
        return {d: h for d, h in self.heard.items()
                if host - h.at <= LATE_BEATS * 60.0 / h.beat.bpm}

    def live_on_air(self, host: float) -> frozenset[int] | None:
        return self.on_air if host - self.on_air_at <= ON_AIR_FOR_S else None

    def choose(self, host: float) -> int | None:
        """The player to follow: the one followed while it still plays, else a
        playing one on air, else the one that beat last."""
        playing = self.playing(host)
        if not playing:
            return None
        if self.following in playing:
            return self.following
        on_air = self.live_on_air(host)
        pool = [d for d in playing if on_air is not None and d in on_air] or list(playing)
        return max(pool, key=lambda d: playing[d].at)

    # ---- once a frame ----

    def poll(self, t: float) -> tuple[float, float, int] | None:
        """``(bpm, beat from bar 1, 4)`` at frame time `t`, taken as now, or None."""
        if self._thread is None:
            self.step()
        with self._lock:
            host = self.now()
            self.following = self.choose(host)
            if self.following is None:
                return None
            h = self.heard[self.following]
            return (h.beat.bpm, (h.beat.in_bar - 1) + (host - h.at) * h.beat.bpm / 60.0, BAR)

    @property
    def linked(self) -> bool:
        return self.following is not None

    def words(self) -> str:
        """What the listener hears, for the panel; "" when it has heard no player."""
        with self._lock:
            host = self.now()
            if self.following is not None and self.following in self.heard:
                on_air = self.live_on_air(host)
                air = " · on air" if on_air is not None and self.following in on_air else ""
                return f"Following player {self.following}{air}"
            if self.heard:
                return "CDJs found · none playing"
            return ""

    def close(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(1.0)
        if self.sock is not None:
            self.sock.close()
            self.sock = None
