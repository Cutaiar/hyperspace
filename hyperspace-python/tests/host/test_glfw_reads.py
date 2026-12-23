"""GLFW's getters keep the interpreter lock, read what they read before, and a frame's
reads of keys, mouse and windows let go of it nowhere."""

import ctypes
import subprocess
import sys
import warnings
from types import SimpleNamespace

import pytest

from hyperspace import app, glfwreads
from hyperspace.overlay import GlfwBackend, Output

# what may block, run the event loop or call back into Python
NEVER = ("glfwPollEvents", "glfwWaitEvents", "glfwWaitEventsTimeout", "glfwPostEmptyEvent", "glfwSwapBuffers",
         "glfwSwapInterval", "glfwMakeContextCurrent", "glfwCreateWindow", "glfwDestroyWindow", "glfwInit",
         "glfwTerminate", "glfwSetWindowSize", "glfwSetWindowPos", "glfwFocusWindow", "glfwShowWindow",
         "glfwJoystickPresent", "glfwGetJoystickAxes", "glfwGetJoystickButtons", "glfwGetJoystickHats",
         "glfwGetJoystickGUID", "glfwGetVideoMode", "glfwGetClipboardString")


@pytest.fixture
def lib(monkeypatch):
    """The package's library object, whatever `hold` binds put back after."""
    lib = app.glfw._glfw
    before = {n: getattr(lib, n) for n in glfwreads.READS if hasattr(lib, n)}
    yield lib
    for n, f in before.items():
        setattr(lib, n, f)


@pytest.fixture
def window(lib, gl_window_ok):
    glfw = app.glfw
    if not glfw.init():
        pytest.skip("glfw.init failed")
    glfw.default_window_hints()
    glfw.window_hint(glfw.VISIBLE, glfw.FALSE)
    win = glfw.create_window(320, 240, "reads", None, None)
    yield win
    glfw.destroy_window(win)


def test_hold_binds_the_getters_and_nothing_that_can_block(lib):
    old = {n: (getattr(lib, n).restype, getattr(lib, n).argtypes, getattr(lib, n).errcheck)
           for n in glfwreads.READS}
    glfwreads.hold(app.glfw)
    for n in glfwreads.READS:
        new = getattr(lib, n)
        assert glfwreads.held(new) and (new.restype, new.argtypes, new.errcheck) == old[n], n
    assert not set(NEVER) & set(glfwreads.READS)
    assert [n for n in NEVER if glfwreads.held(getattr(lib, n))] == []
    kept = lib.glfwGetKey
    glfwreads.hold(app.glfw)
    assert lib.glfwGetKey is kept                       # bound once
    glfwreads.hold(SimpleNamespace(_glfw=object()))     # not the package's library: left alone


@pytest.mark.live
def test_the_reads_say_what_they_said_before(window):
    glfw = app.glfw

    def said():
        return (glfw.get_key(window, glfw.KEY_A), glfw.get_mouse_button(window, 0), glfw.get_cursor_pos(window),
                glfw.get_window_size(window), glfw.get_window_pos(window), glfw.get_framebuffer_size(window),
                glfw.get_window_attrib(window, glfw.VISIBLE), glfw.window_should_close(window),
                [glfw.get_monitor_name(m) for m in glfw.get_monitors()])

    before = said()
    glfwreads.hold(glfw)
    assert said() == before and glfw.get_window_size(window) == (320, 240)
    glfw.set_window_should_close(window, True)
    assert glfw.window_should_close(window)


@pytest.mark.live
def test_a_read_that_fails_calls_back_under_the_lock_and_is_raised_or_warned(window):
    glfw = app.glfw
    glfwreads.hold(glfw)
    with pytest.warns(glfw.GLFWError):
        assert glfw.get_key(window, 9999) == glfw.RELEASE
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        with pytest.raises(glfw.GLFWError):
            glfw.get_key(window, 9999)
        assert glfw.get_key(window, glfw.KEY_A) == glfw.RELEASE     # …once


@pytest.mark.live
def test_a_frames_reads_of_keys_mouse_and_windows_never_let_go_of_the_lock(window, lib, monkeypatch):
    glfw = app.glfw
    glfwreads.hold(glfw)
    called: list[str] = []

    class Heard:
        def __getattr__(self, name):
            fn = getattr(lib, name)
            called.append(name)
            return fn

    from imgui_bundle import imgui

    from hyperspace.imgui_gl import ControlRenderer

    ctx = imgui.create_context()
    try:
        monkeypatch.setattr(glfw, "_glfw", Heard())
        keys = app.Keys(window, window, more=(window,))
        keys.begin()
        for k in (glfw.KEY_R, glfw.KEY_F1, glfw.KEY_UP):
            assert not keys.pressed(k) and not keys.shift() and keys.held(k, 1.0) == 0.0
        backend = GlfwBackend(glfw)
        out = Output(window, backend, allowed=True)
        out.apply()
        called.clear()
        out.apply()
        assert backend.window_state(window)["framebuffer"][0] > 0
        ControlRenderer.process_inputs(SimpleNamespace(window=window, io=imgui.get_io(), _gui_time=None))
        for k in (glfw.KEY_R, glfw.KEY_F1, glfw.KEY_UP):
            keys.pressed(k)
        assert {"glfwGetKey", "glfwGetWindowSize", "glfwGetFramebufferSize"} <= set(called)
        assert [n for n in called if isinstance(getattr(lib, n), ctypes._CFuncPtr)
                and not glfwreads.held(getattr(lib, n))] == []
    finally:
        imgui.destroy_context(ctx)


def test_a_key_is_read_once_a_window_an_ask(monkeypatch):
    asked = []
    monkeypatch.setattr(app.glfw, "get_key", lambda win, k: asked.append((win, k)) or app.glfw.RELEASE)
    keys = app.Keys("render", "ctrl")
    assert not keys.pressed(app.glfw.KEY_R)
    assert sorted(asked) == [("ctrl", app.glfw.KEY_R), ("render", app.glfw.KEY_R)]


def test_the_module_imports_only_the_standard_library():
    code = f"import runpy, sys; runpy.run_path({glfwreads.__file__!r}); " \
           "print([m for m in sys.modules if m.split('.')[0] in ('hyperspace', 'numpy', 'glfw')])"
    out = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, check=True).stdout
    assert out.strip() == "[]"
