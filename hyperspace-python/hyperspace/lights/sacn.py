"""sACN (ANSI E1.31): a universe as a UDP packet on port 5568, multicast to
the universe's own group unless the link names one receiver."""

from __future__ import annotations

import struct
import uuid

from . import udp
from .spec import CHANNELS, Link

PORT = 5568
ACN_ID = b"ASC-E1.17\x00\x00\x00"
PRIORITY = 100
NAME = b"Hyperspace"
TERMINATED = 0x40       # the source is ending this universe
PREVIEW = 0x80          # not for the rig


def group(universe: int) -> str:
    return f"239.255.{universe >> 8}.{universe & 0xFF}"


def _length(n: int) -> int:
    return 0x7000 | n


def packet(universe: int, data: bytes, sequence: int, cid: bytes, options: int = 0) -> bytes:
    """An E1.31 data packet: `data` (at most 512 levels) under DMX start code 0."""
    values = b"\x00" + data[:CHANNELS]
    dmp = struct.pack("!HBBHHH", _length(10 + len(values)), 0x02, 0xA1, 0, 1, len(values)) + values
    framing = struct.pack("!HI64sBHBBH", _length(77 + len(dmp)), 0x00000002, NAME, PRIORITY, 0,
                          sequence & 0xFF, options, universe) + dmp
    root = struct.pack("!HI16s", _length(22 + len(framing)), 0x00000004, cid) + framing
    return struct.pack("!HH12s", 0x0010, 0, ACN_ID) + root


def parse(datagram: bytes) -> tuple[int, int, bytes] | None:
    """(universe, options, levels) of a data packet with start code 0, else None."""
    if len(datagram) < 126 or datagram[4:16] != ACN_ID:
        return None
    if datagram[18:22] != b"\x00\x00\x00\x04" or datagram[40:44] != b"\x00\x00\x00\x02":
        return None
    options, universe = datagram[112], int.from_bytes(datagram[113:115], "big")
    count = int.from_bytes(datagram[123:125], "big")
    if datagram[117] != 0x02 or count < 1 or datagram[125] != 0:
        return None
    return universe, options, datagram[126:125 + min(count, CHANNELS + 1)]


class Out:
    def __init__(self, link: Link) -> None:
        self.universe = link.universe
        self.to = (link.host or group(link.universe), PORT)
        self.cid = uuid.uuid5(uuid.NAMESPACE_DNS, f"{uuid.getnode()}.{link.universe}.hyperspace").bytes
        self.sequence = 0
        self.sock = udp.sender()
        self.words = f"sACN universe {link.universe} → {self.to[0]}"
        self._last = bytes(CHANNELS)

    def _put(self, data: bytes, options: int = 0) -> None:
        self.sequence = (self.sequence + 1) & 0xFF
        self.sock.sendto(packet(self.universe, data, self.sequence, self.cid, options), self.to)

    def send(self, data: bytes) -> bool:
        self._last = data
        self._put(data)
        return True

    def close(self) -> None:
        """Say the universe is over, three times as E1.31 asks, and let go."""
        try:
            for _ in range(3):
                self._put(self._last, TERMINATED)
        except OSError:
            pass
        self.sock.close()


class In:
    """The newest levels of one universe. Two sources of it are not merged: the
    later packet stands."""

    def __init__(self, link: Link) -> None:
        self.universe = link.universe
        self.sock = udp.Receiver(PORT)
        self.sock.join(group(link.universe))
        self.words = f"sACN universe {link.universe} in"

    def read(self) -> bytes | None:
        got = None
        for datagram in self.sock.waiting():
            p = parse(datagram)
            if p is not None and p[0] == self.universe and not p[1] & (TERMINATED | PREVIEW):
                got = p[2]
        return got

    def close(self) -> None:
        self.sock.close()
