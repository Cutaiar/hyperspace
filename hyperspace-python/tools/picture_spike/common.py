"""What the picture spike's processes share: the pictures and their sizes, a
GL context made as the app makes one, the frame-number stamp a picture
carries, the stand-in painters, the shared-memory ring, the IOSurface calls
and the statistics.

The pictures (`STREAMS`):

- ``onair``: output 1's picture, output-sized, every frame (60 Hz). The ON
  AIR inset and GRAPH's backdrop both show this one picture, so one surface
  serves both.
- ``thumbs``: `THUMBS` node thumbnails of `previews.PREVIEW_W` ×
  `PREVIEW_H` in one atlas of `ATLAS_COLS` × `ATLAS_ROWS` cells, every
  `THUMB_EVERY`-th frame (15 Hz at 60).
- ``graph``: the panel's GRAPH canvas, canvas-sized, every frame, panel to
  engine (`panel:graph`).

A stamp is the frame's number written as a colour into a `STAMP` px block at
each corner of a picture, so a reader knows which frame it holds whatever
the transport and whichever way up it arrives. `StampReader` reads it back a
few frames late through pixel-pack buffers, so the reading frame never waits
on the GPU for it."""

from __future__ import annotations

import ctypes
import json
import platform
import statistics
import struct
import sys
import time
from contextlib import contextmanager
from pathlib import Path

import moderngl
import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from hyperspace.previews import PREVIEW_H, PREVIEW_W

RATE = 60                           # the render loop's and the panel's frame rate, Hz
THUMB_EVERY = 4                     # thumbnails every this many frames: 15 Hz at 60
THUMBS = 40
ATLAS_COLS, ATLAS_ROWS = 8, 5
ATLAS = (ATLAS_COLS * PREVIEW_W, ATLAS_ROWS * PREVIEW_H)
OUT = (1920, 1080)                  # output 1, px
CANVAS = (2560, 1440)               # the GRAPH canvas on a Retina control window, px
STREAMS = ("onair", "thumbs", "graph")
STAMP = 4                           # the stamp's block, px a side
LAG = 3                             # frames between a GPU read's issue and its use
MACOS = sys.platform == "darwin"

GL_TEXTURE_RECTANGLE = 0x84F5
GL_RGBA = 0x1908
GL_BGRA = 0x80E1
GL_UNSIGNED_INT_8_8_8_8_REV = 0x8367


def size_of(text: str) -> tuple[int, int]:
    """'1920x1080' → (1920, 1080)."""
    w, h = (int(v) for v in text.lower().split("x"))
    return w, h


def now_ns() -> int:
    """The clock every process stamps with: system-wide, so a time taken in
    one process compares with one taken in another."""
    return time.monotonic_ns()


# ---------------------------------------------------------------- the context


class Context:
    """A GL context as the app has one: on macOS a hidden GLFW window's (the
    app's root window), whose event poll also spins the main run loop that
    Syphon's server directory hears servers on; elsewhere, or with
    `window` False, a standalone context. `poll()` once a frame. `visible`:
    the window is shown, as a panel's is, on GLFW's monitor `screen`, so its
    swap can wait on that display (`swap_interval`, `swap`)."""

    def __init__(self, window: bool | None = None, visible: bool = False, screen: int = 0):
        window = MACOS if window is None else window
        self._glfw = None
        if window:
            import glfw

            if not glfw.init():
                raise RuntimeError("glfw.init failed")
            glfw.window_hint(glfw.VISIBLE, glfw.TRUE if visible else glfw.FALSE)
            glfw.window_hint(glfw.CONTEXT_VERSION_MAJOR, 4)
            glfw.window_hint(glfw.CONTEXT_VERSION_MINOR, 1)
            glfw.window_hint(glfw.OPENGL_PROFILE, glfw.OPENGL_CORE_PROFILE)
            glfw.window_hint(glfw.OPENGL_FORWARD_COMPAT, glfw.TRUE)
            side = 480 if visible else 64
            win = glfw.create_window(side, side, "picture spike", None, None)
            if not win:
                raise RuntimeError("glfw.create_window failed")
            monitors = glfw.get_monitors() or []
            if visible and 0 <= screen < len(monitors):
                x, y = glfw.get_monitor_pos(monitors[screen])
                glfw.set_window_pos(win, x + 100, y + 100)
            glfw.make_context_current(win)
            self._glfw, self._win = glfw, win
            self.ctx = moderngl.create_context()
        else:
            self.ctx = moderngl.create_context(standalone=True)
        self.renderer = str(self.ctx.info.get("GL_RENDERER", "?"))

    def poll(self) -> None:
        if self._glfw is not None:
            self._glfw.poll_events()

    def swap_interval(self, n: int) -> None:
        if self._glfw is not None:
            self._glfw.swap_interval(n)

    def swap(self) -> None:
        if self._glfw is not None:
            self._glfw.swap_buffers(self._win)

    def close(self) -> None:
        if self._glfw is not None:
            self._glfw.destroy_window(self._win)
            self._glfw.terminate()


# ---------------------------------------------------------------- stamps


def stamp_rgb(seq: int) -> tuple[float, float, float]:
    return ((seq & 0xFF) / 255.0, ((seq >> 8) & 0xFF) / 255.0, ((seq >> 16) & 0xFF) / 255.0)


def unstamp(px: bytes) -> int:
    """The frame number in one RGBA pixel's first three bytes."""
    return px[0] | (px[1] << 8) | (px[2] << 16)


def stamp(fbo: moderngl.Framebuffer, size: tuple[int, int], seq: int) -> None:
    """Frame `seq` into the four corners of `fbo`'s picture of `size`."""
    w, h = size
    r, g, b = stamp_rgb(seq)
    for x, y in ((0, 0), (w - STAMP, 0), (0, h - STAMP), (w - STAMP, h - STAMP)):
        fbo.clear(r, g, b, 1.0, viewport=(x, y, STAMP, STAMP))


class StampReader:
    """The stamp of a texture, read `LAG` frames after `issue` through a ring
    of 4-byte pixel-pack buffers: `issue(tex, t)` starts this frame's read and
    returns the reads that are done, as (frame number, the `t` they were
    issued at). A texture of 0 × 0 or None issues nothing."""

    def __init__(self, ctx: moderngl.Context):
        self.ctx = ctx
        self._fbos: dict[int, tuple[moderngl.Texture, moderngl.Framebuffer]] = {}
        self._free: list[moderngl.Buffer] = []
        self._pending: list[tuple[moderngl.Buffer, int]] = []

    def _fbo(self, tex: moderngl.Texture) -> moderngl.Framebuffer:
        got = self._fbos.get(tex.glo)
        if got is None or got[0] is not tex:
            got = self._fbos[tex.glo] = (tex, self.ctx.framebuffer(color_attachments=[tex]))
        return got[1]

    def issue(self, tex: moderngl.Texture | None, t: int) -> list[tuple[int, int]]:
        if tex is not None and tex.size[0] > STAMP and tex.size[1] > STAMP:
            buf = self._free.pop() if self._free else self.ctx.buffer(reserve=4)
            prev = self.ctx.fbo
            self._fbo(tex).read_into(buf, viewport=(1, 1, 1, 1), components=4)
            if prev is not None:
                prev.use()
            self._pending.append((buf, t))
        done = []
        while len(self._pending) > LAG:
            buf, t0 = self._pending.pop(0)
            seq = unstamp(buf.read())
            self._free.append(buf)
            if seq:
                done.append((seq, t0))
        return done


# ---------------------------------------------------------------- painters

_VS = """#version 330
out vec2 uv;
void main() {
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    uv = p;
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}"""

_FS = """#version 330
in vec2 uv;
out vec4 frag;
uniform float t;
uniform float id;
uniform int work;
void main() {
    vec3 c = vec3(fract(uv.x + t * 0.25 + id * 0.1), uv.y, 0.5 + 0.5 * sin(t + id));
    for (int i = 0; i < work; i++) {
        c = fract(c * 1.0001 + sin(c.yzx * 3.1 + float(i)) * 0.0001);
    }
    frag = vec4(c, 1.0);
}"""


class Painter:
    """A full-frame picture that moves: what a thumbnail, the panel's canvas or
    (with `work`, iterations a pixel) a stand-in scene draws. `draw(fbo,
    viewport, t, id)`."""

    def __init__(self, ctx: moderngl.Context, work: int = 0):
        self.ctx = ctx
        self.prog = ctx.program(vertex_shader=_VS, fragment_shader=_FS)
        self.prog["work"].value = int(work)
        self.vao = ctx.vertex_array(self.prog, [])

    def draw(self, fbo: moderngl.Framebuffer, viewport: tuple[int, int, int, int],
             t: float, ident: float = 0.0) -> None:
        fbo.use()
        self.ctx.viewport = viewport
        self.prog["t"].value = float(t)
        self.prog["id"].value = float(ident)
        self.vao.render(moderngl.TRIANGLES, vertices=3)


# the renderer's graph: the faces pattern on the shape, the shape into the
# scene, the scene to every output
SCENE_WIRES = (("pattern.1", "shape.1.faces"), ("shape.1", "scene.geometry"),
               ("scene", "output.all.image"))


class Scene:
    """Output 1's picture each frame: the real `Renderer` drawing a 24-cell with
    its faces patterned, wired as `SCENE_WIRES` (`kind` "renderer"), a `Painter` with `work`
    iterations a pixel ("shader"), or a clear ("none"), into `tex`.

    The renderer times its own nodes with a `render.PassTimer` of its own,
    and GL allows one time query at a time, so its frame is never inside
    another timer's query: `timed` is False for it, and `gpu_ms()` is the
    sum of its own medians."""

    def __init__(self, ctx: moderngl.Context, size: tuple[int, int], kind: str = "renderer",
                 work: int = 64):
        self.ctx, self.size, self.kind = ctx, size, kind
        self.tex = ctx.texture(size, 4)
        self.fbo = ctx.framebuffer(color_attachments=[self.tex])
        self.t = 0.0
        if kind == "renderer":
            from hyperspace.graph import read_graph
            from hyperspace.render import Renderer
            from hyperspace.view import (
                PATTERN,
                SHAPE,
                PatternState,
                ShapeState,
                ViewState,
                orientation_of,
            )

            self.state = ViewState(nodes={
                SHAPE: ShapeState(form=10, faces=True, bright=1.0, speed=0.3),
                PATTERN: PatternState(mode=2)})
            self.state.ang = [0.3, 0.7, 1.1, 0.5, 0.9, 1.3]
            self.state.orientation = orientation_of(0.4, 0.25)
            self.renderer = Renderer(ctx)
            self.renderer.wiring = read_graph({"frame": "wired", "nodes": [], "wires": [
                {"from": a, "to": b} for a, b in SCENE_WIRES]}).wiring()
        elif kind == "shader":
            self.painter = Painter(ctx, work)
        elif kind != "none":
            raise ValueError(f"no scene {kind!r}")
        self.timed = kind != "renderer"

    def gpu_ms(self) -> float | None:
        """The renderer's own GPU ms a frame (the sum of its nodes' medians)."""
        timer = getattr(getattr(self, "renderer", None), "timer", None)
        meds = timer.medians() if timer is not None else {}
        return round(sum(meds.values()), 4) if meds else None

    def step(self, dt: float) -> None:
        self.t += dt
        w, h = self.size
        if self.kind == "renderer":
            self.state.integrate(dt)
            self.fbo.use()
            self.ctx.viewport = (0, 0, w, h)
            self.renderer.draw(self.state, w, h, t_now=self.t)
        elif self.kind == "shader":
            self.painter.draw(self.fbo, (0, 0, w, h), self.t)
        else:
            self.fbo.clear(0.1, 0.1, 0.1, 1.0)


# ---------------------------------------------------------------- shared memory

_HEAD = struct.Struct("<QQII")     # seq, the slot it is in, w, h
_SIGNAL = struct.Struct("<QQQ")    # a frame's seq, its stamp and when it landed, `now_ns`
SIGNALS = 16                       # the newest frames' landings kept, a ring after the header
SIGNALS_AT = 32
HEAD_BYTES = SIGNALS_AT + SIGNALS * _SIGNAL.size


class ShmRing:
    """One picture in shared memory: a header and two slots of w × h × 4 bytes,
    the writer filling the slot a reader is not about to read and then
    publishing its number. The header also keeps when each of the newest
    `SIGNALS` frames landed (`signals`), a new-frame signal as Syphon's is.
    `ShmRing(name, size, create=True)` makes it; `ShmRing(name)` opens it."""

    def __init__(self, name: str, size: tuple[int, int] | None = None, create: bool = False):
        from multiprocessing import shared_memory

        if create:
            w, h = size
            self.shm = shared_memory.SharedMemory(name=name, create=True,
                                                  size=HEAD_BYTES + 2 * w * h * 4)
            _HEAD.pack_into(self.shm.buf, 0, 0, 0, w, h)
        else:
            try:
                self.shm = shared_memory.SharedMemory(name=name, track=False)
            except TypeError:          # an interpreter whose SharedMemory has no `track`
                self.shm = shared_memory.SharedMemory(name=name)
                from multiprocessing import resource_tracker

                resource_tracker.unregister(self.shm._name, "shared_memory")
        _, _, w, h = _HEAD.unpack_from(self.shm.buf, 0)
        self.size = (w, h)
        self.owner = create
        self.seq = 0
        n = w * h * 4
        self._slots = [np.ndarray((n,), np.uint8, self.shm.buf, HEAD_BYTES + k * n)
                       for k in (0, 1)]

    def write(self, flat: np.ndarray) -> None:
        self.seq += 1
        slot = self.seq & 1
        self._slots[slot][:] = flat
        w, h = self.size
        _SIGNAL.pack_into(self.shm.buf, SIGNALS_AT + (self.seq % SIGNALS) * _SIGNAL.size,
                          self.seq, unstamp(bytes(flat[:4])), now_ns())
        _HEAD.pack_into(self.shm.buf, 0, self.seq, slot, w, h)

    def signals(self, after: int) -> list[tuple[int, int, int]]:
        """(seq, its stamp, when it landed in ns) of each frame kept newer
        than `after`, oldest first; a picture's stamp is its top-left pixel's."""
        got = [_SIGNAL.unpack_from(self.shm.buf, SIGNALS_AT + k * _SIGNAL.size)
               for k in range(SIGNALS)]
        return sorted(g for g in got if g[0] > after)

    def read(self, last: int) -> tuple[int, np.ndarray | None]:
        """(the newest number, a copy of its picture as h × w × 4, top row
        first) or (`last`, None) when nothing newer is there."""
        seq, slot, w, h = _HEAD.unpack_from(self.shm.buf, 0)
        if seq == last or seq == 0:
            return last, None
        return seq, self._slots[slot].reshape(h, w, 4).copy()

    def close(self) -> None:
        self._slots = []
        self.shm.close()
        if self.owner:
            self.shm.unlink()


class ShmSender:
    """What `media.publish.NdiOut` sends through (its `make_sender`), writing
    into a `ShmRing` instead of the network."""

    def __init__(self, ring: ShmRing):
        self.ring = ring

    def write_video(self, flat: np.ndarray) -> None:
        self.ring.write(flat)

    def close(self) -> None:
        pass


# ---------------------------------------------------------------- IOSurface (macOS)


class IOSurfaces:
    """IOSurfaces made, looked up by id from another process, and bound to GL
    rectangle textures of the current context, through PyObjC's Quartz and
    ctypes on the IOSurface and OpenGL frameworks. A surface is made global
    (``IOSurfaceIsGlobal``) so `IOSurfaceLookup` finds it by its id in
    another process."""

    def __init__(self):
        import objc
        import Quartz

        self.Quartz, self.objc = Quartz, objc
        gl = ctypes.CDLL("/System/Library/Frameworks/OpenGL.framework/OpenGL")
        gl.CGLGetCurrentContext.restype = ctypes.c_void_p
        gl.CGLTexImageIOSurface2D.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_uint,
                                              ctypes.c_int, ctypes.c_int, ctypes.c_uint,
                                              ctypes.c_uint, ctypes.c_void_p, ctypes.c_uint]
        io = ctypes.CDLL("/System/Library/Frameworks/IOSurface.framework/IOSurface")
        io.IOSurfaceGetID.restype = ctypes.c_uint32
        io.IOSurfaceGetID.argtypes = [ctypes.c_void_p]
        io.IOSurfaceLookup.restype = ctypes.c_void_p
        io.IOSurfaceLookup.argtypes = [ctypes.c_uint32]
        self.gl, self.io = gl, io
        self._held: list = []

    def make(self, size: tuple[int, int]) -> tuple[object, int, int]:
        """A new surface of `size`: (the object, its pointer, its id)."""
        w, h = size
        surf = self.Quartz.IOSurface.alloc().initWithProperties_({
            "IOSurfaceWidth": w, "IOSurfaceHeight": h, "IOSurfaceBytesPerElement": 4,
            "IOSurfacePixelFormat": 0x42475241, "IOSurfaceIsGlobal": True})
        if surf is None:
            raise RuntimeError("IOSurface alloc failed")
        self._held.append(surf)
        ptr = self.objc.pyobjc_id(surf)
        return surf, ptr, int(self.io.IOSurfaceGetID(ptr))

    def lookup(self, sid: int) -> int:
        """The pointer of the surface with id `sid`, made in another process."""
        ptr = self.io.IOSurfaceLookup(int(sid))
        if not ptr:
            raise RuntimeError(f"IOSurfaceLookup({sid}) found nothing")
        return int(ptr)

    def texture(self, ptr: int, size: tuple[int, int]) -> int:
        """A GL rectangle texture of the current context over surface `ptr`."""
        from OpenGL import GL

        tex = int(GL.glGenTextures(1))
        GL.glBindTexture(GL_TEXTURE_RECTANGLE, tex)
        err = self.gl.CGLTexImageIOSurface2D(self.gl.CGLGetCurrentContext(), GL_TEXTURE_RECTANGLE,
                                             GL_RGBA, size[0], size[1], GL_BGRA,
                                             GL_UNSIGNED_INT_8_8_8_8_REV, ptr, 0)
        GL.glBindTexture(GL_TEXTURE_RECTANGLE, 0)
        if err:
            raise RuntimeError(f"CGLTexImageIOSurface2D: error {err}")
        return tex


def rect_framebuffer(ctx: moderngl.Context, tex: int) -> tuple[int, moderngl.Framebuffer]:
    """A framebuffer on rectangle texture `tex`: (GL's name, moderngl's
    wrapper). The wrapper's own size reads 0 × 0: draw and clear through it
    with an explicit viewport."""
    from OpenGL import GL

    glo = int(GL.glGenFramebuffers(1))
    GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, glo)
    GL.glFramebufferTexture2D(GL.GL_FRAMEBUFFER, GL.GL_COLOR_ATTACHMENT0,
                              GL_TEXTURE_RECTANGLE, tex, 0)
    status = GL.glCheckFramebufferStatus(GL.GL_FRAMEBUFFER)
    GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, 0)
    if status != GL.GL_FRAMEBUFFER_COMPLETE:
        raise RuntimeError(f"rectangle framebuffer incomplete: {status:#x}")
    wrapped = ctx.detect_framebuffer(glo)
    # on macOS moderngl's detect leaves GL_INVALID_OPERATION pending for a
    # rectangle attachment (the cause of its 0 × 0 size); PyOpenGL raises a
    # pending error at its next call, so it is taken here
    while GL.glGetError() != GL.GL_NO_ERROR:
        pass
    return glo, wrapped


def blit(ctx: moderngl.Context, src: int, dst: int, size: tuple[int, int]) -> None:
    """Framebuffer `src` into `dst` at `size`, on the GPU, leaving bound what
    moderngl thinks is bound."""
    from OpenGL import GL

    prev = ctx.fbo
    w, h = size
    GL.glBindFramebuffer(GL.GL_READ_FRAMEBUFFER, src)
    GL.glBindFramebuffer(GL.GL_DRAW_FRAMEBUFFER, dst)
    GL.glBlitFramebuffer(0, 0, w, h, 0, 0, w, h, GL.GL_COLOR_BUFFER_BIT, GL.GL_NEAREST)
    GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, 0)
    if prev is not None:
        prev.use()


# ---------------------------------------------------------------- timing

TIMINGS = ("query", "finish")


class FinishTimer:
    """Each pass's wall ms from a `ctx.finish()` before it to one after it:
    the CPU's time to issue the pass plus the GPU's to run it. Apple's
    OpenGL time queries count draws only (a clear, a blit, a pixel-pack
    readback, an upload and mipmaps all read 0), so on the Mac this is the
    only figure a transport pass has. Waiting on the GPU twice a pass
    serialises the frame: a run timed this way gives the passes' cost and
    nothing else (not latency, not frame CPU).

    The calls `producer` and `reader` make of `render.PassTimer`:
    `time(name)`, `end_frame(names)` (a name not timed that frame counts 0),
    `_ms`, `note`, `WINDOW`."""

    WINDOW = 60

    def __init__(self, ctx: moderngl.Context):
        self.ctx = ctx
        self.note = "finish"
        self._ms: dict[str, list[float]] = {}
        self._frame: dict[str, float] = {}

    @contextmanager
    def time(self, name: str):
        self.ctx.finish()
        t0 = time.perf_counter()
        try:
            yield
        finally:
            self.ctx.finish()
            ms = (time.perf_counter() - t0) * 1e3
            self._frame[name] = self._frame.get(name, 0.0) + ms

    def end_frame(self, names=()) -> None:
        for name in names:
            window = self._ms.setdefault(name, [])
            window.append(self._frame.get(name, 0.0))
            del window[:-self.WINDOW]
        self._frame = {}


def timer(ctx: moderngl.Context, how: str):
    """The timer for `how`: "query" a `render.PassTimer`, "finish" a
    `FinishTimer`."""
    if how == "finish":
        return FinishTimer(ctx)
    from hyperspace.render import PassTimer

    return PassTimer(ctx)


# ---------------------------------------------------------------- numbers


def summary(values) -> dict | None:
    """n, mean, p50, p90, p99 and max of `values` (ms), None for none."""
    v = sorted(float(x) for x in values)
    if not v:
        return None

    def q(p: float) -> float:
        return v[min(len(v) - 1, round(p * (len(v) - 1)))]

    return {"n": len(v), "mean": round(statistics.fmean(v), 4), "p50": round(q(0.5), 4),
            "p90": round(q(0.9), 4), "p99": round(q(0.99), 4), "max": round(v[-1], 4)}


def machine() -> dict:
    out = {"system": platform.system(), "machine": platform.machine(),
           "python": platform.python_version(), "moderngl": moderngl.__version__}
    if MACOS:
        out["macos"] = platform.mac_ver()[0]
        try:
            import subprocess

            out["chip"] = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"],
                                         capture_output=True, text=True, timeout=5,
                                         check=False).stdout.strip()
        except Exception as e:  # noqa: BLE001 — the chip's name is a nicety
            out["chip"] = f"? ({type(e).__name__})"
    return out


def dump(obj, path: Path) -> None:
    Path(path).write_text(json.dumps(obj, indent=1) + "\n")
