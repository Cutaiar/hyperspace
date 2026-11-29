"""SC3a through real GL: the real `app._draw_render`, real looks and real windows
(hidden ones) on the root's context. Goldens never run `_draw_render`, so what they
can't see is here: the frame's MSAA, overlay's alpha on the window, no display live,
and a hot reload's hooks in the right context (audit V8)."""

from __future__ import annotations

import gc
import sys
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

glfw = pytest.importorskip("glfw")

from hyperspace import app
from hyperspace.outputs import Offscreen, Root, Slot, Switches
from hyperspace.pacing import Pacer

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))


SIZE = (320, 200)


def _hints(transparent=False, visible=False):
    glfw.window_hint(glfw.CONTEXT_VERSION_MAJOR, 3)
    glfw.window_hint(glfw.CONTEXT_VERSION_MINOR, 3)
    glfw.window_hint(glfw.OPENGL_PROFILE, glfw.OPENGL_CORE_PROFILE)
    glfw.window_hint(glfw.OPENGL_FORWARD_COMPAT, True)
    glfw.window_hint(glfw.SAMPLES, 0)
    glfw.window_hint(glfw.TRANSPARENT_FRAMEBUFFER, transparent)
    glfw.window_hint(glfw.VISIBLE, visible)


class _Stage:
    """The root and its windows as `app.main` makes them, every one hidden."""

    def __init__(self, moderngl):
        self.moderngl = moderngl
        self.root_win = app._root_window()
        if not self.root_win:
            pytest.skip("no window")
        glfw.make_context_current(self.root_win)
        self.ctx = moderngl.create_context()
        self.ctx.gc_mode = "auto"
        self.root = Root(self.root_win, Offscreen(self.ctx), Pacer(glfw))
        self.wins = []

    def output(self, n=1, transparent=False, **kw) -> Slot:
        _hints(transparent)
        win = glfw.create_window(*SIZE, f"output {n}", None, self.root_win)
        self.wins.append(win)
        glfw.make_context_current(win)
        glfw.swap_interval(0)
        slot = Slot(n, win=win, presenter=app.Presenter(self.moderngl.create_context()), **kw)
        glfw.make_context_current(self.root_win)
        return slot

    def close_output(self, slot: Slot) -> None:
        """SC3b's order: the window current, its objects let go, then destroyed. GL's
        array numbers are per context (`tests/test_hotplug.py`)."""
        win = slot.win
        glfw.make_context_current(win)
        slot.presenter.release()
        glfw.destroy_window(win)
        self.wins.remove(win)
        slot.win, slot.presenter = None, None
        glfw.make_context_current(self.root_win)


@pytest.fixture
def stage(gl_window_ok):
    moderngl = pytest.importorskip("moderngl")
    if not glfw.init():
        pytest.skip("glfw.init failed")
    st = _Stage(moderngl)
    try:
        yield st
    finally:
        gc.collect()         # this context's objects, while it lives: left for the next
        #                      test's, their release is that context's GL_INVALID_VALUE
        for w in st.wins:
            glfw.destroy_window(w)
        glfw.destroy_window(st.root_win)
        glfw.default_window_hints()
        glfw.terminate()     # (not left up for the worker's later tests: row 606)


def _proxy(rig):
    """`rig.frame` as `_draw_render` calls a renderer: the same draw, clock pinned."""
    return SimpleNamespace(bg_alpha=rig.renderer.bg_alpha, max_frame=rig.renderer.max_frame,
                           draw_outputs=lambda _s, w, h, dpr, views: rig.frame(views, (w, h), dpr))


def test_a_crossfade_lines_up_on_a_further_display_of_another_shape(stage):
    """A review finding: the other deck's picture is at the first display's shape, and was
    stretched over a window of another. Both decks the same picture at k 0.5 add up to that
    picture, wherever it's laid, if and only if they line up."""
    moderngl = stage.moderngl
    w, h = 160, 90
    ctx = stage.ctx
    frame = ctx.texture((w, h), 4)
    px = np.zeros((h, w, 4), dtype=np.uint8)
    px[..., 3] = 255
    px[20:40, 30:50, 0] = 255                  # marks to miss
    px[50:70, 100:140, 1] = 255
    frame.write(px.tobytes())
    # the other deck's whole picture, at a first display's 16:10 shape: the frame in its bars
    mw, mh = 320, 200
    inner = app.fit((w, h), (mw, mh))
    mix_tex = ctx.texture((mw, mh), 4)
    tmp = np.zeros((mh, mw, 4), dtype=np.uint8)
    tmp[..., 3] = 255
    big = np.repeat(np.repeat(px, inner[2] // w, axis=1), inner[3] // h, axis=0)
    tmp[inner[1]:inner[1] + big.shape[0], inner[0]:inner[0] + big.shape[1]] = big
    mix_tex.write(tmp.tobytes())
    slot = Slot(2, switches=Switches())
    view = SimpleNamespace(handoff=app.Handoff(frame, (w, h), (0, 0, 10, 10), mix=mix_tex, mix_k=0.5))
    also = app.Also("B", size=(200, 200))     # square, not 16:10
    ho = app._also_handoff(slot, view, also, Slot(1), None, (w, h))
    plain = app.Handoff(frame, (w, h), ho.rect)
    _hints()
    win = glfw.create_window(*also.size, "x", None, stage.root_win)
    stage.wins.append(win)
    ctx.finish()
    glfw.make_context_current(win)
    pres = app.Presenter(moderngl.create_context())

    def shot(handoff):
        pres.present(handoff, also.size)
        raw = pres.ctx.screen.read(viewport=(0, 0, *also.size), components=3)
        return np.frombuffer(raw, dtype=np.uint8).reshape(also.size[1], also.size[0], 3).astype(int)

    mixed, alone = shot(ho), shot(plain)
    stretched = shot(replace(ho, mix_viewport=None))
    glfw.make_context_current(stage.root_win)
    assert alone.max() > 200
    near = np.abs(mixed - alone)
    # (scaled edges differ by a texel; everywhere inside the marks and the ground they agree)
    assert np.mean(near > 40) < 0.02, np.mean(near > 40)
    assert np.mean(np.abs(stretched - alone) > 40) > 2 * np.mean(near > 40), "and stretched, it doesn't"


