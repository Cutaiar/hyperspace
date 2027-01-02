"""The UDP socket a network protocol sends or receives on, never blocking the
frame."""

from __future__ import annotations

import contextlib
import socket

MAX_DATAGRAMS = 128      # read per call at most, so a flood cannot stall the frame


def sender() -> socket.socket:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setblocking(False)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    return s


def receiver(port: int) -> socket.socket:
    """Bound to `port` on every interface, beside any other app listening there."""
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


def join(s: socket.socket, group: str) -> None:
    """Hear multicast `group`; a machine with no route for it still hears unicast."""
    with contextlib.suppress(OSError):
        s.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                     socket.inet_aton(group) + socket.inet_aton("0.0.0.0"))


def waiting(s: socket.socket) -> list[bytes]:
    """The datagrams that have arrived, oldest first."""
    out: list[bytes] = []
    for _ in range(MAX_DATAGRAMS):
        try:
            out.append(s.recv(2048))
        except (BlockingIOError, InterruptedError):
            break
    return out
