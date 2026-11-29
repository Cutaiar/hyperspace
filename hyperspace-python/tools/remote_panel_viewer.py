#!/usr/bin/env python3
"""A window that shows a `--remote-panel` app's control panel and sends it
this window's mouse, keys and text: the DAW plugin's editor, in Python, to
prove the app's half without a DAW.

    uv run python -m hyperspace --remote-panel /tmp/hs-panel      # the app
    uv run python tools/remote_panel_viewer.py /tmp/hs-panel      # this

The viewer connects to BASE.sock (retrying until the app is up), sends its
size and backing scale, draws BASE.frame's newest whole frame each vsync,
and sets its cursor to the one imgui asks for. `--timing` prints the
frame-file copy time and the frames seen a second.
"""

from __future__ import annotations

import argparse
import json
import mmap
import socket
import struct
import sys
import time
import types
from pathlib import Path

import glfw
import moderngl
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from imgui_bundle.python_backends.glfw_backend import GlfwRenderer  # noqa: E402

from hyperspace.remote_panel import CAPACITY, HEADER, MAGIC, SEQ_AT, paths  # noqa: E402

VERT = """#version 330
in vec2 pos; out vec2 uv;
void main() { uv = vec2(pos.x * 0.5 + 0.5, 0.5 - pos.y * 0.5); gl_Position = vec4(pos, 0, 1); }"""
FRAG = """#version 330
uniform sampler2D tex; in vec2 uv; out vec4 color;
void main() { color = texture(tex, uv); }"""

BUTTONS = {glfw.MOUSE_BUTTON_LEFT: 0, glfw.MOUSE_BUTTON_RIGHT: 1, glfw.MOUSE_BUTTON_MIDDLE: 2}
MODS = {"left_ctrl": "mod_ctrl", "right_ctrl": "mod_ctrl", "left_shift": "mod_shift",
        "right_shift": "mod_shift", "left_alt": "mod_alt", "right_alt": "mod_alt",
        "left_super": "mod_super", "right_super": "mod_super"}
CURSORS = {1: glfw.ARROW_CURSOR, 2: glfw.IBEAM_CURSOR, 3: glfw.RESIZE_ALL_CURSOR,
           4: glfw.VRESIZE_CURSOR, 5: glfw.HRESIZE_CURSOR, 8: glfw.HAND_CURSOR}


def key_names() -> dict[int, str]:
    """GLFW key → `imgui.Key` name, the imgui GLFW backend's own map."""
    holder = types.SimpleNamespace()
    GlfwRenderer._map_keys(holder)
    return {g: k.name for g, k in holder.key_map.items()}


class Link:
    """The socket to the app, reconnecting when it drops."""

    def __init__(self, path: Path):
        self.path, self.s = path, None

    def up(self) -> bool:
        if self.s is not None:
            return True
        try:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.connect(str(self.path))
        except OSError:
            return False
        self.s = s
        return True

    def send(self, **m) -> None:
        if self.s is None:
            return
        try:
            self.s.sendall((json.dumps(m) + "\n").encode())
        except OSError:
            self.s.close()
            self.s = None


class Shared:
    """BASE.frame, mapped read-only once the app has made it."""

    def __init__(self, path: Path):
        self.path, self.m, self.seq = path, None, -1

    def latest(self):
        """(width, height, cursor, pixels) for a new whole frame, else None."""
        if self.m is None:
            try:
                with open(self.path, "rb") as f:
                    self.m = mmap.mmap(f.fileno(), CAPACITY, access=mmap.ACCESS_READ)
            except (OSError, ValueError):
                return None
        magic, _v, w, h, stride, seq, cursor, _scale = HEADER.unpack_from(self.m, 0)
        if magic != MAGIC or seq % 2 or seq == self.seq or w == 0:
            return None
        px = bytes(self.m[HEADER.size:HEADER.size + stride * h])
        if struct.unpack_from("<Q", self.m, SEQ_AT)[0] != seq:
            return None                                  # torn: the next vsync takes it
        self.seq = seq
        return w, h, cursor, px


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("base", help="the app's --remote-panel BASE")
    ap.add_argument("--size", default="1400x900", help="points, WxH")
    ap.add_argument("--timing", action="store_true")
    a = ap.parse_args()
    sock_path, frame_path = paths(a.base)
    w0, h0 = (int(v) for v in a.size.split("x"))

    if not glfw.init():
        raise SystemExit("GLFW failed to initialise")
    for hint, v in ((glfw.CONTEXT_VERSION_MAJOR, 3), (glfw.CONTEXT_VERSION_MINOR, 3),
                    (glfw.OPENGL_PROFILE, glfw.OPENGL_CORE_PROFILE),
                    (glfw.OPENGL_FORWARD_COMPAT, True)):
        glfw.window_hint(hint, v)
    win = glfw.create_window(w0, h0, "Hyperspace — remote panel viewer", None, None)
    glfw.make_context_current(win)
    glfw.swap_interval(1)
    ctx = moderngl.create_context()
    prog = ctx.program(vertex_shader=VERT, fragment_shader=FRAG)
    quad = ctx.buffer(np.array([-1, -1, 1, -1, -1, 1, 1, 1], dtype="f4"))
    vao = ctx.vertex_array(prog, [(quad, "2f", "pos")])
    tex = None

    link, shared, names = Link(sock_path), Shared(frame_path), key_names()
    cursors = {k: glfw.create_standard_cursor(c) for k, c in CURSORS.items()}
    shown_cursor = [None]

    def size() -> None:
        w, h = glfw.get_window_size(win)
        fw, _ = glfw.get_framebuffer_size(win)
        link.send(t="size", w=w, h=h, scale=fw / max(w, 1))

    glfw.set_cursor_pos_callback(win, lambda _w, x, y: link.send(t="mouse", x=x, y=y))
    glfw.set_cursor_enter_callback(win, lambda _w, on: None if on else link.send(t="leave"))
    glfw.set_mouse_button_callback(
        win, lambda _w, b, act, _m: b in BUTTONS and link.send(
            t="button", b=BUTTONS[b], down=act == glfw.PRESS))
    glfw.set_scroll_callback(win, lambda _w, x, y: link.send(t="wheel", x=x, y=y))
    glfw.set_char_callback(win, lambda _w, c: link.send(t="text", s=chr(c)))
    glfw.set_window_focus_callback(win, lambda _w, on: link.send(t="focus", on=bool(on)))
    glfw.set_window_size_callback(win, lambda *_: size())

    def key(_w, k, _sc, act, _m) -> None:
        name = names.get(k)
        if name is None or act == glfw.REPEAT:
            return
        down = act == glfw.PRESS
        link.send(t="key", key=name, down=down)
        if name in MODS:
            link.send(t="key", key=MODS[name], down=down)
    glfw.set_key_callback(win, key)

    was_up, seen, copy_s, last = False, 0, 0.0, time.perf_counter()
    while not glfw.window_should_close(win):
        glfw.poll_events()
        up = link.up()
        if up and not was_up:
            size()
        was_up = up
        t0 = time.perf_counter()
        got = shared.latest()
        if got is not None:
            w, h, cursor, px = got
            if tex is None or tex.size != (w, h):
                if tex is not None:
                    tex.release()
                tex = ctx.texture((w, h), 4)
                tex.filter = (moderngl.NEAREST, moderngl.NEAREST)
            tex.write(px)
            copy_s += time.perf_counter() - t0
            seen += 1
            if cursor != shown_cursor[0]:
                shown_cursor[0] = cursor
                glfw.set_cursor(win, cursors.get(cursor))
        fw, fh = glfw.get_framebuffer_size(win)
        ctx.viewport = (0, 0, fw, fh)
        ctx.clear(0.1, 0.1, 0.1)
        if tex is not None:
            tex.use(0)
            vao.render(moderngl.TRIANGLE_STRIP)
        glfw.swap_buffers(win)
        if a.timing and time.perf_counter() - last >= 1.0:
            print(f"{seen} frames/s, copy {1000 * copy_s / max(seen, 1):.2f} ms a frame",
                  file=sys.stderr)
            seen, copy_s, last = 0, 0.0, time.perf_counter()
    glfw.terminate()


if __name__ == "__main__":
    main()
