"""GLFW's getters called with the interpreter lock held.

The `glfw` package calls the library through `ctypes.CDLL`, which lets go of
the interpreter lock around every call. With another thread running Python,
the caller then waits up to the switch interval to get it back, and a frame
reads about a hundred keys. `ctypes.PyDLL` keeps the lock. `hold` binds the
calls in `READS` again through it, under the same names, so every caller has
it: the app's keys and mouse, `overlay`, and imgui's backend.

What may be in `READS`: a call that returns at once and waits on nothing
another Python thread could be holding. Most copy a field GLFW already has;
the window's position, size and attributes and the cursor ask the window
system (AppKit in this process; on X11, one round trip to the server). Never
one that runs the event loop, waits for the display or the driver, or fires
the app's callbacks: the poll and wait calls, a swap, a context change, a
window's create, destroy or `Set…`, a joystick read (which looks for pads
that went) or a video mode's read (which makes a display link).

A read that fails calls the package's error callback from inside the call.
That is sound here: the callback takes the lock its own thread already holds,
and what it raises is kept and raised after the call by the package's
`errcheck`, which the new binding carries.

A leaf: the standard library alone; `glfw` is handed in."""

from __future__ import annotations

import ctypes
from typing import Any

READS = ("glfwGetKey", "glfwGetMouseButton", "glfwGetCursorPos", "glfwWindowShouldClose",
         "glfwGetWindowSize", "glfwGetWindowPos", "glfwGetWindowAttrib", "glfwGetFramebufferSize",
         "glfwGetWindowMonitor", "glfwGetMonitors", "glfwGetMonitorName",
         "glfwGetCurrentContext", "glfwGetTime")


def held(fn: Any) -> bool:
    """Whether the ctypes function `fn` keeps the interpreter lock."""
    return bool(getattr(fn, "_flags_", 0) & ctypes._FUNCFLAG_PYTHONAPI)    # pyright: ignore


def hold(glfw: Any) -> None:
    """Bind `READS` in the package `glfw` so that each keeps the interpreter
    lock. Again is harmless; a call the library lacks is left out."""
    lib = getattr(glfw, "_glfw", None)
    if not isinstance(lib, ctypes.CDLL):
        return
    keeps = ctypes.PyDLL(lib._name, handle=lib._handle)
    for name in READS:
        old = getattr(lib, name, None)
        if old is None or held(old):
            continue
        new = getattr(keeps, name)
        new.restype, new.argtypes = old.restype, old.argtypes
        if getattr(old, "errcheck", None) is not None:
            new.errcheck = old.errcheck
        setattr(lib, name, new)
