"""DMX512 over the wire, through an Enttec DMX USB Pro or an adapter that
speaks its messages, on the adapter's serial device. The adapter times the DMX
line itself; a plain FTDI "Open DMX" cable, which does not, is not this.

A message is ``7E label lenLo lenHi data E7``."""

from __future__ import annotations

import os

from .spec import CHANNELS, Link

START, END = 0x7E, 0xE7
SEND_DMX = 6
GOT_DMX = 5
RECEIVE_ON_CHANGE = 8
MAX_DATA = 600


def message(label: int, data: bytes) -> bytes:
    return bytes((START, label, len(data) & 0xFF, len(data) >> 8)) + data + bytes((END,))


def messages(buffer: bytearray) -> list[tuple[int, bytes]]:
    """The whole messages at the head of `buffer`, taken out of it; bytes
    before a start byte, and a message with no end byte, are dropped."""
    out: list[tuple[int, bytes]] = []
    while True:
        at = buffer.find(START)
        if at < 0:
            buffer.clear()
            return out
        del buffer[:at]
        if len(buffer) < 4:
            return out
        n = buffer[2] | buffer[3] << 8
        if n > MAX_DATA:
            del buffer[:1]
            continue
        if len(buffer) < 5 + n:
            return out
        if buffer[4 + n] != END:
            del buffer[:1]
            continue
        out.append((buffer[1], bytes(buffer[4:4 + n])))
        del buffer[:5 + n]


def open_serial(path: str) -> int:
    """`path` opened raw and non-blocking."""
    import termios
    import tty

    fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    try:
        tty.setraw(fd, termios.TCSANOW)
    except termios.error as e:
        os.close(fd)
        raise OSError(f"{path} is not a serial device ({e})") from e
    return fd


class Out:
    def __init__(self, link: Link, fd: int | None = None) -> None:
        self.fd = open_serial(link.serial) if fd is None else fd
        self.pending = b""      # the rest of a message the port has not taken yet
        self.writing = b""      # that message, whole
        self.words = f"DMX → {link.serial}"

    def send(self, data: bytes) -> bool:
        """Write `data`'s message; True once all of it is with the port. A
        message goes whole: a half-written one is finished first, and False
        asks for `data` again."""
        want = message(SEND_DMX, b"\x00" + data[:CHANNELS])
        for _ in range(2):      # the rest of an older message, then `data`'s
            if not self.pending:
                self.pending = self.writing = want
            try:
                self.pending = self.pending[os.write(self.fd, self.pending):]
            except BlockingIOError:
                return False
            if self.pending:
                return False
            if self.writing == want:
                return True
        return False

    def close(self) -> None:
        os.close(self.fd)


class In:
    def __init__(self, link: Link, fd: int | None = None) -> None:
        self.fd = open_serial(link.serial) if fd is None else fd
        self.buffer = bytearray()
        self.words = f"DMX in ← {link.serial}"
        os.write(self.fd, message(RECEIVE_ON_CHANGE, b"\x00"))     # every frame, not changes

    def read(self) -> bytes | None:
        try:
            self.buffer += os.read(self.fd, 4096)
        except BlockingIOError:
            return None
        got = None
        for label, data in messages(self.buffer):
            # data: a status byte (0 is a good frame), the start code, the levels
            if label == GOT_DMX and len(data) > 2 and data[0] == 0 and data[1] == 0:
                got = data[2:2 + CHANNELS]
        return got

    def close(self) -> None:
        os.close(self.fd)
