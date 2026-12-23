"""Every section of the side pane: opened and timed, its controls used and
read back from the engine, and the mouse's own routes to it."""

from __future__ import annotations

from common import LIBRARY, MEDIA, answer_dialogs
from imgui_bundle import imgui
from kit import Ui

from hyperspace import ui_dialog, ui_pane

# section → controls it draws with no device plugged in
DRAWN = {"loadable": ("browse.search", "strip.loadable:save"), "seq": ("seq.head.1",),
         "routing": ("macro.1",), "audio": ("audio.device", "Load track"), "output": ("output.dim",),
         "system": ("system.setup", "desk.slew")}


def script(d, panel, h):
    ui = Ui(d, panel, h)
    yield from ui.fresh()

    def opened(key):
        yield from ui.pane(key)
        yield from ui.until(f"{key} is what the pane shows", lambda: ui_pane.shown(panel, key))
        if key in DRAWN:
            yield from ui.drawn(f"{key} draws its controls", *DRAWN[key])
        yield from h.shot(f"pane-{key}")

    for key in ui_pane.KEYS:
        yield from ui.step(f"open {key}", opened(key))

    def by_mouse(key):
        ui_pane.show(panel, "selection")
        yield from d.wait(5)
        if f"pane.{key}" not in d.rects:
            yield from d.click("pane.sections")
            yield from d.park()
            yield from d.wait(3)
        yield from d.click(f"pane.{key}")
        yield from d.park()
        yield from ui.until(f"a click on its chip or menu row shows {key}", lambda: ui_pane.showing(panel) == key,
                            lambda: f"the pane shows {ui_pane.showing(panel)}")

    for key in ui_pane.KEYS:
        if key != "selection":
            yield from ui.step(f"click to {key}", by_mouse(key))

    def clock():
        yield from ui.changes("tempo + moves the clock", "tempo.bpm", d.click("tempo.bpm.+"))

    def seq():
        yield from ui.pane("seq")
        yield from d.click("seq.head.5")
        yield from ui.until("a step number sets the length", lambda: ui.engine.value("seq.length") == 5,
                            lambda: f"seq.length {ui.engine.value('seq.length')}")
        yield from ui.changes("a lane's M mutes it", "seq.1.mute", d.click("chip.seq.1.mute"))

    def output():
        yield from ui.pane("output")
        yield from ui.changes("the master dim takes a typed value", "output.dim", d.enter("output.dim", 0.5))

    def routing():
        yield from ui.pane("routing")
        yield from ui.changes("a macro takes a typed value", "macro.1", d.enter("macro.1", 0.5))

    def system():
        yield from ui.pane("system")
        yield from ui.changes("desk slew takes a typed value", "desk.slew", d.enter("desk.slew", 0.2))

    def hands():
        yield from ui.pane("hands")
        yield from ui.drawn("hands draws its switches", "hands.mirror", "grip.on")
        yield from ui.changes("mirror toggles", "hands.mirror", d.click("hands.mirror"))
        yield from ui.changes("grip toggles", "grip.on", d.click("grip.on"))

    def track():
        yield from ui.pane("audio")
        before = ui.engine.read("audio_source")
        dialogs = answer_dialogs(str(MEDIA / "track.wav"))
        yield from d.click("Load track")
        yield from d.park()
        yield from ui.until("Load track opens a dialog", lambda: dialogs.asked)
        yield from ui.until("the picked track becomes the source", lambda: ui.engine.read("audio_source") != before,
                            lambda: f"still {before}", seconds=10)
        ui_dialog.use(None)

    def browse():
        yield from ui.pane("loadable")
        yield from d.click("browse.search")
        yield from d.type("other")
        yield from d.wait(30)
        yield from ui.until("searching the patches narrows them",
                            lambda: "browse.suite/other" in d.rects and "browse.suite/base" not in d.rects,
                            lambda: sorted(k for k in d.rects if k.startswith("browse.")))
        for _ in "other":
            yield from d.key(imgui.Key.backspace)
        yield from d.key(imgui.Key.escape)

    def players():
        yield from ui.pane("players")
        yield from ui.until("players draws", lambda: ui_pane.shown(panel, "players"))

    for name, gen in (("tempo", clock), ("seq controls", seq), ("output controls", output),
                      ("routing controls", routing), ("system controls", system), ("hands controls", hands),
                      ("load track", track), ("patch search", browse), ("players", players)):
        yield from ui.step(name, gen())
    assert LIBRARY.is_dir()
    ui.done()
