"""Art-Net: a universe as an ArtDmx packet on UDP port 6454, broadcast unless
the link names one receiver. A universe is the 15-bit port address (net,
subnet, universe)."""

from __future__ import annotations

import struct

from . import udp
from .spec import CHANNELS, Link

PORT = 6454
HEADER = b"Art-Net\x00"
OP_DMX = 0x5000
VERSION = 14
BROADCAST = "255.255.255.255"


def packet(universe: int, data: bytes, sequence: int) -> bytes:
    """An ArtDmx packet. Its length is even, as Art-Net asks."""
    data = data[:CHANNELS]
    if len(data) % 2 or len(data) < 2:
        data += bytes(2 - len(data) % 2)
    return (HEADER + struct.pack("<H", OP_DMX)
            + struct.pack("!HBB", VERSION, sequence & 0xFF, 0)
            + struct.pack("<H", universe & 0x7FFF)
            + struct.pack("!H", len(data)) + data)


def parse(datagram: bytes) -> tuple[int, bytes] | None:
    """(universe, levels) of an ArtDmx packet, else None."""
    if len(datagram) < 18 or datagram[:8] != HEADER or datagram[8:10] != struct.pack("<H", OP_DMX):
        return None
    universe = int.from_bytes(datagram[14:16], "little") & 0x7FFF
    n = int.from_bytes(datagram[16:18], "big")
    return universe, datagram[18:18 + min(n, CHANNELS)]


class Out:
    def __init__(self, link: Link) -> None:
        self.universe = link.universe
        self.to = (link.host or BROADCAST, PORT)
        self.sequence = 0
        self.sock = udp.sender()
        self.words = f"Art-Net universe {link.universe} → {self.to[0]}"

    def send(self, data: bytes) -> bool:
        self.sequence = self.sequence % 255 + 1      # 0 means unsequenced
        self.sock.sendto(packet(self.universe, data, self.sequence), self.to)
        return True

    def close(self) -> None:
        self.sock.close()


class In:
    """The newest levels of one universe; the later packet stands."""

    def __init__(self, link: Link) -> None:
        self.universe = link.universe
        self.sock = udp.Receiver(PORT)
        self.words = f"Art-Net universe {link.universe} in"

    def read(self) -> bytes | None:
        got = None
        for datagram in self.sock.waiting():
            p = parse(datagram)
            if p is not None and p[0] == self.universe:
                got = p[1]
        return got

    def close(self) -> None:
        self.sock.close()
