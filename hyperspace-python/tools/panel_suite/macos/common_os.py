"""What the macOS scripts share: the guard over this run's processes and where
the panel's controls are on the screen."""

from __future__ import annotations

import os
from typing import Any

import glfw

from macos import os_input


def guard() -> os_input.Guard:
    """Input allowed to the engine the runner started and to this panel."""
    pids = [os.getpid(), int(os.environ["HYPERSPACE_SUITE_ENGINE_PID"])]
    return os_input.Guard(pids, os_input.Mac.frontmost, os_input.Mac.windows, os_input.Mac.table)


def origin() -> tuple[float, float]:
    """The panel window's top left, in screen points; call from inside its frame."""
    x, y = glfw.get_window_pos(glfw.get_current_context())
    return float(x), float(y)


def on_screen(ui: Any, key: str) -> tuple[float, float]:
    """The middle of control `key`, in screen points."""
    x, y = ui.d.centre(key)
    ox, oy = origin()
    return ox + x, oy + y


def front(ui: Any) -> Any:
    """The panel brought forward and seen to be."""
    os_input.activate(os.getpid())
    yield from ui.until("the panel is frontmost", lambda: os_input.Mac.frontmost() == os.getpid(),
                        os_input.Mac.frontmost, seconds=5)


def capture(ui: Any, name: str) -> None:
    """This panel's window alone, to the script's out folder."""
    mine = [w for w in os_input.Mac.windows() if w["pid"] == os.getpid() and w["layer"] == 0]
    if mine:
        os_input.picture(mine[0]["id"], str(ui.h.out / f"{name}.png"))
