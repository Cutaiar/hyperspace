"""The control panel drawn for another program's window: a DAW plugin's
editor, or `tools/remote_panel_viewer.py`.

The panel draws into a framebuffer of the size the client asks for instead
of the control window's, the pixels are published in a shared frame file,
and the client's mouse, keys and text arrive on a Unix socket and go to
imgui as `tests/ui_driver.Driver`'s do. The control window stays open but
hidden: it holds the panel's GL context and nothing else.

**The frame file** (`frame_path`) is a fixed-size mapped file, a 64-byte
header then RGBA8 pixels, rows top first, `stride` bytes a row:

    0   8s  magic       b"HSPANEL1"
    8   I   version     1
    12  I   width       pixels
    16  I   height      pixels
    20  I   stride      bytes a row (width × 4)
    24  Q   seq         odd while a frame is being written, even when whole
    32  i   cursor      imgui's mouse cursor (`imgui.MouseCursor_`), −1 hidden
    36  f   scale       pixels a point
    40  24x (zero)

A reader copies when `seq` is even and unchanged across its copy.

**The socket** (`socket_path`) takes one client at a time; each message is
one line of JSON with a type `t`, positions in points:

    {"t": "size", "w": 1400, "h": 900, "scale": 2.0}
    {"t": "mouse", "x": 120.5, "y": 44.0}
    {"t": "leave"}
    {"t": "button", "b": 0, "down": true}        0 left, 1 right, 2 middle
    {"t": "wheel", "x": 0.0, "y": -1.0}
    {"t": "key", "key": "left_super", "down": true}   an `imgui.Key` name
    {"t": "text", "s": "é"}
    {"t": "focus", "on": false}

An unknown type or key is ignored. A client that goes away leaves the
panel at its last size; the next one to connect sends its own.
"""

from __future__ import annotations

import json
import mmap
import os
import socket
import struct
from dataclasses import dataclass, field
from pathlib import Path

import moderngl
from imgui_bundle import imgui

MAGIC = b"HSPANEL1"
VERSION = 1
HEADER = struct.Struct("<8sIIIIQif24x")
SEQ_AT = 24
MAX_W, MAX_H = 4096, 2560          # pixels: a 2× panel up to 2048 × 1280 points
CAPACITY = HEADER.size + MAX_W * MAX_H * 4
DEFAULT_SIZE = (1400, 900)         # points, until a client says
BUTTONS = 3


def key_of(name: str):
    """The `imgui.Key` a message names, or None."""
    k = getattr(imgui.Key, name, None)
    return k if isinstance(k, imgui.Key) else None


@dataclass
class Frame:
    """The shared frame file, mapped. `write` publishes one frame's pixels
    under the sequence lock."""

    path: Path
    seq: int = 0
    _file: int | None = None
    _map: mmap.mmap | None = None

    @property
    def mapped(self) -> mmap.mmap:
        if self._map is None:
            raise RuntimeError("the frame file is not open")
        return self._map

    def open(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        os.ftruncate(fd, CAPACITY)
        self._file = fd
        self._map = mmap.mmap(fd, CAPACITY)
        self.mapped[:HEADER.size] = HEADER.pack(MAGIC, VERSION, 0, 0, 0, 0, -1, 1.0)

    def pixels(self, width: int, height: int) -> memoryview:
        """The pixel area for a frame of this size, to read into."""
        return memoryview(self.mapped)[HEADER.size:HEADER.size + width * height * 4]

    def begin(self) -> None:
        self.seq += 1                                   # odd: being written
        struct.pack_into("<Q", self.mapped, SEQ_AT, self.seq)

    def end(self, width: int, height: int, cursor: int, scale: float) -> None:
        self.seq += 1                                   # even: whole
        self.mapped[:HEADER.size] = HEADER.pack(MAGIC, VERSION, width, height, width * 4,
                                              self.seq, cursor, scale)

    def close(self) -> None:
        if self._map is not None:
            self._map.close()
            self._map = None
        if self._file is not None:
            os.close(self._file)
            self._file = None


@dataclass
class RemotePanel:
    """The socket, the frame file and the framebuffer the panel draws into.
    Each frame: `feed(io)` after the backend's `process_inputs` and before
    `new_frame`; `target(ctx)` before the draw; `publish()` after it."""

    socket_path: Path
    frame_path: Path
    size: tuple[float, float] = DEFAULT_SIZE
    scale: float = 1.0
    events: int = 0
    _server: socket.socket | None = None
    _client: socket.socket | None = None
    _buf: bytes = b""
    _fbo: moderngl.Framebuffer | None = None
    _fbo_px: tuple[int, int] = (0, 0)
    frame: Frame = field(init=False)

    def __post_init__(self) -> None:
        self.frame = Frame(self.frame_path)

    def open(self) -> None:
        self.frame.open()
        if self.socket_path.exists():
            self.socket_path.unlink()
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.bind(str(self.socket_path))
        s.listen(1)
        s.setblocking(False)
        self._server = s

    @property
    def connected(self) -> bool:
        return self._client is not None

    @property
    def px(self) -> tuple[int, int]:
        w = min(MAX_W, max(1, round(self.size[0] * self.scale)))
        h = min(MAX_H, max(1, round(self.size[1] * self.scale)))
        return w, h

    # ---- input ----

    def _accept(self) -> None:
        if self._server is None:
            return
        try:
            c, _ = self._server.accept()
        except BlockingIOError:
            return
        if self._client is not None:
            self._client.close()
        c.setblocking(False)
        self._client, self._buf = c, b""

    def _lines(self) -> list[dict]:
        if self._client is None:
            return []
        chunks = []
        while True:
            try:
                b = self._client.recv(65536)
            except BlockingIOError:
                break
            except OSError:
                b = b""
            if not b:
                self._client.close()
                self._client = None
                break
            chunks.append(b)
        self._buf += b"".join(chunks)
        *whole, self._buf = self._buf.split(b"\n")
        out = []
        for line in whole:
            try:
                m = json.loads(line)
            except ValueError:
                continue
            if isinstance(m, dict):
                out.append(m)
        return out

    def feed(self, io) -> None:
        """This frame's messages into imgui, and the panel's size over the
        hidden window's."""
        self._accept()
        for m in self._lines():
            self.events += 1
            self.apply(io, m)
        io.display_size = imgui.ImVec2(*self.size)
        io.display_framebuffer_scale = imgui.ImVec2(self.scale, self.scale)

    def apply(self, io, m: dict) -> None:
        t = m.get("t")
        if t == "size":
            self.size = (max(1.0, float(m["w"])), max(1.0, float(m["h"])))
            self.scale = max(0.25, float(m.get("scale", 1.0)))
        elif t == "mouse":
            io.add_mouse_pos_event(float(m["x"]), float(m["y"]))
        elif t == "leave":
            io.add_mouse_pos_event(-imgui.FLT_MAX, -imgui.FLT_MAX)
        elif t == "button":
            b = int(m["b"])
            if 0 <= b < BUTTONS:
                io.add_mouse_button_event(b, bool(m["down"]))
        elif t == "wheel":
            io.add_mouse_wheel_event(float(m.get("x", 0.0)), float(m.get("y", 0.0)))
        elif t == "key":
            k = key_of(str(m.get("key", "")))
            if k is not None:
                io.add_key_event(k, bool(m["down"]))
        elif t == "text":
            for ch in str(m.get("s", "")):
                io.add_input_character(ord(ch))
        elif t == "focus":
            io.add_focus_event(bool(m["on"]))

    # ---- output ----

    def target(self, ctx: moderngl.Context) -> None:
        """Bind the framebuffer this frame's panel draws into, at its size,
        cleared to black."""
        if self._fbo is None or self._fbo_px != self.px:
            if self._fbo is not None:
                self._fbo.release()
            w, h = self.px
            self._fbo = ctx.simple_framebuffer((w, h), components=4)
            self._fbo_px = (w, h)
        fbo = self._fbo
        fbo.use()
        fbo.clear(0.0, 0.0, 0.0, 1.0)

    def publish(self) -> None:
        """The framebuffer into the frame file, rows top first."""
        if self._fbo is None:
            return
        w, h = self._fbo_px
        self.frame.begin()
        self._fbo.read_into(self.frame.pixels(w, h), components=4, alignment=1)
        flip(self.frame.pixels(w, h), w, h)
        self.frame.end(w, h, int(imgui.get_mouse_cursor()), self.scale)

    def close(self) -> None:
        if self._client is not None:
            self._client.close()
            self._client = None
        if self._server is not None:
            self._server.close()
            self._server = None
            try:
                self.socket_path.unlink()
            except FileNotFoundError:
                pass
        if self._fbo is not None:
            self._fbo.release()
            self._fbo = None
        self.frame.close()


def flip(view: memoryview, width: int, height: int) -> None:
    """GL's rows bottom first → top first, in place."""
    import numpy as np
    a = np.frombuffer(view, dtype=np.uint8).reshape(height, width * 4)
    a[:] = a[::-1].copy()


def paths(base: str) -> tuple[Path, Path]:
    """The socket and the frame file for a `--remote-panel` base path."""
    p = Path(base).expanduser()
    return p.with_suffix(".sock"), p.with_suffix(".frame")
