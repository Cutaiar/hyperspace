"""Helpers the output and hand-mesh render tests share: the frame through a
bound framebuffer, the eight states, a mirrored picture, the dim rig, the
overlay's window backend and the root's hidden windows."""

from __future__ import annotations

import gc
from types import SimpleNamespace

import numpy as np
import pytest
from support.faces_view import faces_view
from support.ghost import tracker
from support.outputs import VIEW, H, W, fbo, px, scene_view
from wiredframe import Thru

from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.control import Control
from hyperspace.params import build_registry
from hyperspace.view import SHAPE, ShapeState, shape_of
from tools.migration.graphmigrate import wired_wiring

ECHOES = 8
DW, DH = 480, 320
SIZE = (320, 200)

EIGHT = [Thru(scene=a, hands=b, through=c)
         for a in (True, False) for b in (True, False) for c in (False, True)]


def today(ctx, r, frames=4, t0=2.0, spin=0.05, samples=0, size=(W, H)):
    """The same frames through `Renderer.draw` on a bound framebuffer."""
    s = scene_view()
    win = fbo(ctx, *size, samples=samples)
    for k in range(frames):
        shape_of(s).ang = [a + spin for a in shape_of(s).ang]
        win.use()
        ctx.viewport = (0, 0, *size)
        r.draw(s, W, H, t_now=t0 + k / 30)
        assert ctx.fbo is win
    # not released: a framebuffer released while bound makes the next
    # framebuffer made on this context raise GL_INVALID_OPERATION (moderngl
    # rebinds the old one after building the new)
    return px(ctx, win, samples)


def mirror(pic, fx, fy):
    """`pic` (top row first) mirrored as an output flip would."""
    if fx:
        pic = pic[:, ::-1]
    if fy:
        pic = pic[::-1]
    return np.ascontiguousarray(pic)


def dim_renderer(ctx, *, effect=True, hands=True, bg_alpha=1.0):
    """A renderer with an effect on and the ghost hands over it."""
    from hyperspace.fx import FxState
    from hyperspace.render import Renderer
    from tools.migration.graphmigrate import wiring_of
    fx = FxState()
    fx.values["warp.1"]["on"] = effect
    r = Renderer(ctx, fx=fx)
    r.wiring = wired_wiring(wiring_of(fx))  # its run, as a load lands it
    r.bg_alpha = bg_alpha
    r.ghost_of("hands.1").state.on, r.ghost_of("hands.1").state.alpha = hands, 1.0
    r.hands_source = tracker() if hands else None
    return r


def dim_frames(ctx, r, dim, frames=4, t0=2.0, spin=0.0):
    """RGBA (as ints) after `frames` frames at 30 fps with the master at
    `dim` (None: left as the renderer has it)."""
    from hyperspace.view import DelayState

    target = ctx.framebuffer(color_attachments=[ctx.renderbuffer((DW, DH), 4)])
    if dim is not None:
        r.dim = dim
    s = faces_view(mode=2, nodes={SHAPE: ShapeState.at(form=10, ang=list(VIEW["ang"]),
                                                         yaw=VIEW["yaw"], pitch=VIEW["pitch"],
                                                         faces=True)})
    s.nodes["delay.1"] = DelayState(depth=ECHOES)
    for k in range(frames):
        shape_of(s).ang = [a + spin for a in shape_of(s).ang]
        target.use()
        ctx.viewport = (0, 0, DW, DH)
        r.draw(s, DW, DH, t_now=t0 + k / 30)
        assert ctx.fbo is target and ctx.viewport == (0, 0, DW, DH)   # ends on its target
    out = np.frombuffer(target.read(components=4), dtype=np.uint8).reshape(DH, DW, 4)[::-1]
    target.release()
    assert ctx.error == "GL_NO_ERROR"
    return out.astype(int)


def lay(ctx, blend: str, under, over, opaque: bool) -> np.ndarray:
    from hyperspace.render import Renderer

    r = Renderer(ctx)
    size = (4, 1)
    tex = ctx.texture(size, 4, np.array(over, np.uint8).tobytes())
    dst = ctx.texture(size, 4, np.array(under, np.uint8).tobytes())
    target = ctx.framebuffer(color_attachments=[dst])
    assert r.lay(tex, target, (0, 0, *size), blend=blend, alpha=1.0, opaque=opaque)
    return np.frombuffer(dst.read(), np.uint8).reshape(4, 4).astype(int)


class FakeBackend:
    """Records every window-system call; two monitors, window on the first."""

    def __init__(self):
        self.calls = []
        self.rect = (100, 100, 1280, 820)
        self.mons = [("Built-in", (0, 0, 1728, 1117)), ("Studio", (1728, 0, 2560, 1440))]

    def monitors(self):
        return [m[0] for m in self.mons]

    def monitor_name(self, m):
        return m

    def monitor_rect(self, m):
        return dict(self.mons)[m]

    def window_rect(self, win):
        return self.rect

    def set_rect(self, win, x, y, w, h):
        self.rect = (x, y, w, h)
        self.calls.append(("rect", (x, y, w, h)))

    def set_attrib(self, win, name, on):
        self.calls.append((name, on))

    def set_opacity(self, win, a):
        self.calls.append(("opacity", a))

    def raise_over_spaces(self, win, on):
        self.calls.append(("spaces", on))


def registry():
    chain = Analyzer(Analyser())
    return build_registry(faces_view(), Control(chain), SimpleNamespace(chain=chain))


class Stage:
    """The root and its windows as `app.main` makes them, every one hidden."""

    def __init__(self, moderngl):
        import glfw

        from hyperspace import app
        from hyperspace.outputs import Offscreen, Root
        from hyperspace.pacing import Pacer

        self.glfw = glfw
        self.moderngl = moderngl
        self.root_win = app._root_window()
        if not self.root_win:
            pytest.skip("no window")
        glfw.make_context_current(self.root_win)
        self.ctx = moderngl.create_context()
        self.ctx.gc_mode = "auto"
        self.root = Root(self.root_win, Offscreen(self.ctx), Pacer(glfw))
        self.wins = []

    def hints(self, transparent=False, visible=False):
        g = self.glfw
        g.window_hint(g.CONTEXT_VERSION_MAJOR, 3)
        g.window_hint(g.CONTEXT_VERSION_MINOR, 3)
        g.window_hint(g.OPENGL_PROFILE, g.OPENGL_CORE_PROFILE)
        g.window_hint(g.OPENGL_FORWARD_COMPAT, True)
        g.window_hint(g.SAMPLES, 0)
        g.window_hint(g.TRANSPARENT_FRAMEBUFFER, transparent)
        g.window_hint(g.VISIBLE, visible)

    def close(self):
        glfw = self.glfw
        gc.collect()         # this context's objects, while it lives
        for w in self.wins:
            glfw.destroy_window(w)
        glfw.destroy_window(self.root_win)
        glfw.default_window_hints()
        glfw.terminate()
