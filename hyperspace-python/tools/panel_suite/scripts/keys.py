"""The chords: ⌘Z and ⇧⌘Z, ⌘[ and ⌘], and the command palette's keys."""

from __future__ import annotations

from common import add_menu, pane_point
from imgui_bundle import imgui
from kit import Ui

from hyperspace import ui_command, ui_pane


def script(d, panel, h):
    ui = Ui(d, panel, h)
    yield from ui.fresh()

    def length():
        return ui.engine.value("seq.length")

    def undo_in_section():
        yield from ui.pane("seq")
        before = length()
        yield from d.click("seq.head.2" if before != 2 else "seq.head.4")
        yield from ui.until("the edit lands", lambda: length() != before, length)
        after = length()
        yield from d.wait(30)
        yield from d.move(pane_point(ui))
        yield from ui.chord("cmd+z")
        yield from ui.until("⌘Z undoes it", lambda: length() == before, lambda: f"{length()} {ui.engine.undo_said()}")
        yield from ui.chord("shift+cmd+z")
        yield from ui.until("⇧⌘Z does it again", lambda: length() == after,
                            lambda: f"{length()} {ui.engine.undo_said()}")

    def undo_on_canvas():
        before = ui.view_nodes()
        yield from add_menu(ui, ui.empty_point())
        yield from d.type("composite")
        yield from d.wait(5)
        yield from d.key(imgui.Key.enter)
        yield from d.wait(10)
        yield from d.click(d.mouse)
        yield from ui.until("a node is added", lambda: ui.view_nodes() - before)
        yield from d.wait(30)
        yield from d.move(ui.empty_point())
        yield from ui.chord("cmd+z")
        yield from ui.until("⌘Z over the canvas takes it out", lambda: ui.view_nodes() == before,
                            lambda: f"{ui.view_nodes() - before} {ui.engine.undo_said()}")
        ui.need("there is an undone node to redo", ui.view_nodes() == before, "⌘Z did not take it out")
        yield from ui.chord("shift+cmd+z")
        yield from ui.until("⇧⌘Z brings it back", lambda: ui.view_nodes() - before, ui.engine.undo_said)

    def back_and_forward():
        for key in ("audio", "system"):
            yield from ui.pane(key)
        yield from ui.chord("cmd+[")
        yield from ui.until("⌘[ goes back a view", lambda: ui_pane.showing(panel) == "audio",
                            lambda: ui_pane.showing(panel))
        yield from ui.chord("cmd+]")
        yield from ui.until("⌘] goes forward again", lambda: ui_pane.showing(panel) == "system",
                            lambda: ui_pane.showing(panel))

    def palette():
        yield from ui.chord("cmd+k")
        yield from ui.until("⌘K opens the palette", lambda: ui_command.is_open(panel))
        yield from d.wait(10)
        yield from ui.chord("cmd+k")
        yield from ui.until("⌘K closes it", lambda: not ui_command.is_open(panel))
        yield from ui.chord("cmd+k")
        yield from d.wait(10)
        yield from d.click("command.close")
        yield from ui.until("its × closes it", lambda: not ui_command.is_open(panel))
        ui_pane.show(panel, "audio")
        yield from d.wait(5)
        yield from ui.chord("cmd+k")
        yield from d.wait(10)
        yield from d.type(">system")
        yield from d.wait(20)
        rows = [k for k in d.rects if k.startswith("command.command.")]
        ui.check("typing finds a command", bool(rows), sorted(d.rects))
        yield from d.key(imgui.Key.enter)
        yield from ui.until("Enter runs the command", lambda: not ui_command.is_open(panel)
                            and ui_pane.showing(panel) == "system", lambda: (rows, ui_pane.showing(panel)))

    for name, gen in (("undo in a section", undo_in_section), ("undo on the canvas", undo_on_canvas),
                      ("back and forward", back_and_forward), ("palette", palette)):
        yield from ui.step(name, gen())
        yield from d.key(imgui.Key.escape)
        yield from d.wait(5)
    ui.done()
