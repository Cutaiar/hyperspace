"""The UDP socket a network protocol sends or receives on, never blocking the
frame."""

from __future__ import annotations

import contextlib
import socket
from collections import deque

MAX_DATAGRAMS = 128      # read per call at most, so a flood cannot stall the frame


def sender() -> socket.socket:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setblocking(False)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    return s


def _bound(port: int) -> socket.socket:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "SO_REUSEPORT"):
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        s.bind(("", port))
        s.setblocking(False)
    except OSError as e:
        s.close()
        raise OSError(e.errno, f"UDP port {port} — {e.strerror or e}") from e
    return s


_open: dict[int, tuple[socket.socket, list[Receiver]]] = {}     # by port


class Receiver:
    """One listener on a port, bound on every interface, beside any other app
    listening there. Listeners of one port share its socket, and each gets
    every datagram: a unicast one reaches a single socket, whatever universe
    it carries."""

    def __init__(self, port: int) -> None:
        self.port = port
        self.sock, self.peers = _open.get(port) or (_bound(port), [])
        self.queue: deque[bytes] = deque(maxlen=MAX_DATAGRAMS)
        self.groups: set[str] = set()
        self.peers.append(self)
        _open[port] = (self.sock, self.peers)

    def join(self, group: str) -> None:
        """Hear multicast `group`; a machine with no route for it still hears unicast."""
        self.groups.add(group)
        self._membership(socket.IP_ADD_MEMBERSHIP, group)

    def _membership(self, option: int, group: str) -> None:
        with contextlib.suppress(OSError):
            self.sock.setsockopt(socket.IPPROTO_IP, option,
                                 socket.inet_aton(group) + socket.inet_aton("0.0.0.0"))

    def waiting(self) -> list[bytes]:
        """The datagrams that have arrived since the last call, oldest first."""
        for _ in range(MAX_DATAGRAMS):
            try:
                datagram = self.sock.recv(2048)
            except (BlockingIOError, InterruptedError):
                break
            for peer in self.peers:
                peer.queue.append(datagram)
        out = list(self.queue)
        self.queue.clear()
        return out

    def close(self) -> None:
        if self not in self.peers:
            return
        self.peers.remove(self)
        if not self.peers:
            del _open[self.port]
            self.sock.close()
            return
        # a socket holds few memberships: give up the ones nobody else listens for
        for group in self.groups.difference(*(peer.groups for peer in self.peers)):
            self._membership(socket.IP_DROP_MEMBERSHIP, group)
