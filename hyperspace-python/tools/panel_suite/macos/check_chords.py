"""Key chords as macOS delivers them: ⌘Z, ⇧⌘Z, ⌘[, ⌘] and ⌘K pressed on the
panel's window."""

from __future__ import annotations

from common import pane_point
from kit import Ui

from hyperspace import ui_command, ui_pane
from macos.common_os import capture, front, guard
from macos.os_input import Input


def script(d, panel, h):
    ui = Ui(d, panel, h)
    keys = Input(guard())
    yield from ui.fresh()
    yield from front(ui)

    def length():
        return ui.engine.value("seq.length")

    def undo():
        yield from ui.pane("seq")
        before = length()
        yield from d.click("seq.head.2" if before != 2 else "seq.head.4")
        yield from ui.until("the edit lands", lambda: length() != before, length)
        after = length()
        yield from d.move(pane_point(ui))
        yield from d.wait(30)
        yield from keys.chord("cmd+z")
        yield from ui.until("macOS delivers ⌘Z", lambda: length() == before, length)
        yield from keys.chord("shift+cmd+z")
        yield from ui.until("macOS delivers ⇧⌘Z", lambda: length() == after, length)

    def views():
        for key in ("audio", "system"):
            yield from ui.pane(key)
        yield from keys.chord("cmd+[")
        yield from ui.until("macOS delivers ⌘[", lambda: ui_pane.showing(panel) == "audio",
                            lambda: ui_pane.showing(panel))
        yield from keys.chord("cmd+]")
        yield from ui.until("macOS delivers ⌘]", lambda: ui_pane.showing(panel) == "system",
                            lambda: ui_pane.showing(panel))

    def palette():
        yield from keys.chord("cmd+k")
        yield from ui.until("macOS delivers ⌘K", lambda: ui_command.is_open(panel))
        yield from keys.text("sys")
        yield from d.wait(20)
        capture(ui, "palette")
        yield from keys.chord("esc")
        yield from ui.until("macOS delivers Esc", lambda: not ui_command.is_open(panel))

    try:
        for name, gen in (("undo", undo), ("back and forward", views), ("palette", palette)):
            yield from ui.step(name, gen())
    finally:
        keys.release()
    ui.done()
