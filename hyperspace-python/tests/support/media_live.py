"""Helpers the media live tests share with other test modules."""

from __future__ import annotations


def _gl_context():
    """A hidden GLFW window's GL 3.3 core context, current on this thread,
    as the spike made one; None where none can be made."""
    try:
        import glfw
        import moderngl
    except ImportError:
        return None
    if not glfw.init():         # (its caller asks for gl_window_ok first)
        return None
    glfw.window_hint(glfw.VISIBLE, False)
    glfw.window_hint(glfw.CONTEXT_VERSION_MAJOR, 3)
    glfw.window_hint(glfw.CONTEXT_VERSION_MINOR, 3)
    glfw.window_hint(glfw.OPENGL_PROFILE, glfw.OPENGL_CORE_PROFILE)
    glfw.window_hint(glfw.OPENGL_FORWARD_COMPAT, True)
    win = glfw.create_window(64, 64, "t8", None, None)
    glfw.default_window_hints()
    if not win:
        return None
    glfw.make_context_current(win)
    try:
        return glfw, win, moderngl.create_context()
    except Exception:  # noqa: BLE001
        glfw.destroy_window(win)
        return None
