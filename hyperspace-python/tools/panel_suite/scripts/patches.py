"""Patches: loaded from the browser and the command palette, saved, saved
under a new name, duplicated and saved to a picked file; the files read back."""

from __future__ import annotations

import json

from common import LIBRARY, answer_dialogs, rail_open
from imgui_bundle import imgui
from kit import BASE_PATCH, OTHER_PATCH, Ui

from hyperspace import ui_command, ui_dialog


def script(d, panel, h):
    ui = Ui(d, panel, h)
    yield from ui.fresh()

    def names():
        return ui.engine.read("listing", "loadable")

    def loaded(name):
        return name in [p for _, p in ui.engine.patches()]

    def browser():
        yield from ui.pane("loadable")
        if "browse.suite/other" not in d.rects:
            yield from d.click("browse.in.suite")
            yield from d.wait(20)
        yield from ui.shows("a patch tile is drawn", "browse.suite/other", least=1.0)
        yield from ui.still("the patch tiles hold still", ["browse.suite/other", "browse.suite/base"])
        yield from d.click("browse.suite/other", frames=2)
        yield from ui.until("a click on a tile loads its patch", lambda: loaded(OTHER_PATCH), ui.engine.patches)

    def palette():
        yield from ui.chord("cmd+p")
        yield from ui.until("⌘P opens the palette", lambda: ui_command.is_open(panel))
        yield from d.wait(10)
        yield from d.type("base")
        yield from d.wait(30)
        yield from ui.drawn("the palette finds the patch", f"command.patch.{BASE_PATCH}")
        yield from ui.still("the palette's rows hold still", [k for k in d.rects if k.startswith("command.patch.")])
        yield from d.key(imgui.Key.enter)
        yield from ui.until("Enter loads it", lambda: loaded(BASE_PATCH) and not ui_command.is_open(panel),
                            ui.engine.patches)

    def save():
        yield from ui.fresh()
        yield from ui.pane("seq")
        yield from d.click("seq.head.3")
        yield from d.wait(20)
        yield from rail_open(ui, "graph.save")
        yield from d.click("graph.save")

        def saved():
            doc = json.loads((LIBRARY / "loadable" / f"{BASE_PATCH}.json").read_text())
            return doc.get("values", {}).get("seq.length") == 3

        yield from ui.until("save writes the patch's file", saved,
                            lambda: (LIBRARY / "loadable" / f"{BASE_PATCH}.json").read_text()[:400], seconds=8)

    def save_as():
        yield from rail_open(ui, "graph.duplicate.save_as")
        before = set(names())
        yield from d.click("graph.duplicate.save_as")
        yield from d.wait(10)
        yield from d.type("saved as suite")
        yield from d.wait(3)
        yield from d.key(imgui.Key.enter)
        yield from ui.until("save as makes a patch of the typed name", lambda: any(
            "saved as suite" in n for n in set(names()) - before), lambda: set(names()) - before, seconds=8)

    def duplicate():
        yield from rail_open(ui, "graph.duplicate")
        before = set(names())
        yield from d.click("graph.duplicate")
        yield from ui.until("duplicate makes one more patch", lambda: len(set(names()) - before) == 1,
                            lambda: set(names()) - before, seconds=8)

    def save_to():
        target = LIBRARY / "loadable" / "suite" / "saved-to.json"
        dialogs = answer_dialogs(str(target))
        yield from rail_open(ui, "graph.duplicate.save_to")
        yield from d.click("graph.duplicate.save_to")
        yield from d.park()
        yield from ui.until("Save to opens a dialog", lambda: dialogs.asked)
        yield from ui.until("Save to writes the picked file", target.is_file, str(target), seconds=8)
        ui_dialog.use(None)

    for name, gen in (("browser", browser), ("palette load", palette), ("save", save), ("save as", save_as),
                      ("duplicate", duplicate), ("save to", save_to)):
        yield from ui.step(name, gen())
        yield from d.key(imgui.Key.escape)
        yield from d.wait(5)
    ui.done()
