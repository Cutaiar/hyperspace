"""The native Load track, Add file… and Save to dialogs, each opened from the
panel and answered with real keys (⇧⌘G, the path, Enter); and ``kill -URG``,
which brings the panel forward."""

from __future__ import annotations

import os
import select
import signal
import subprocess
import sys
from pathlib import Path

from common import LIBRARY, MEDIA, node_selected, rail_open
from kit import Ui

from macos import os_input
from macos.common_os import capture, front, guard, on_screen
from macos.os_input import Input

SOURCE = Path(__file__).with_name("drag_source.py")


def script(d, panel, h):
    ui = Ui(d, panel, h)
    hand = Input(guard())
    yield from ui.fresh()
    yield from front(ui)

    def answer(path: str, name: str):
        """The dialog that is up given `path`."""
        yield from d.wait(120)
        capture(ui, name)
        yield from hand.chord("shift+cmd+g")
        yield from d.wait(40)
        yield from hand.text(path)
        yield from d.wait(20)
        yield from hand.chord("enter")
        yield from d.wait(60)
        yield from hand.chord("enter")
        yield from d.wait(30)

    def track():
        yield from ui.pane("audio")
        before = ui.engine.read("audio_source")
        yield from d.reveal("Load track")
        yield from hand.click(on_screen(ui, "Load track"))
        yield from answer(str(MEDIA / "track.wav"), "load-track")
        yield from ui.until("the native Load track dialog sets the source",
                            lambda: ui.engine.read("audio_source") != before, before, seconds=10)

    def add_file():
        yield from node_selected(ui, "channel.a")
        yield from d.click("cell.a.4")
        yield from d.wait(10)
        yield from hand.click(on_screen(ui, "media.add"))
        yield from answer(str(MEDIA / "green.png"), "add-file")
        yield from ui.until("the native Add file… dialog adds the file", lambda: any(
            "green.png" in str(e[0]) for e in (panel.client.media_files() or {}).get("entries") or []),
            panel.client.media_files, seconds=10)

    def save_to():
        target = LIBRARY / "loadable" / "suite" / "saved-by-dialog.json"
        yield from rail_open(ui, "graph.duplicate.save_to")
        yield from hand.click(on_screen(ui, "graph.duplicate.save_to"))
        yield from d.wait(120)
        capture(ui, "save-to")
        yield from hand.chord("cmd+a")
        yield from hand.text(target.stem)
        yield from hand.chord("shift+cmd+g")
        yield from d.wait(40)
        yield from hand.text(str(target.parent))
        yield from hand.chord("enter")
        yield from d.wait(60)
        yield from hand.chord("enter")
        yield from ui.until("the native Save to dialog writes the file", target.is_file, str(target), seconds=10)

    def urg():
        # another app of this run's takes the focus first, so there is something to take back
        other = subprocess.Popen([sys.executable, str(SOURCE), str(MEDIA / "red.png"), "40", "80"],
                                 stdout=subprocess.PIPE, text=True)
        try:
            ui.check("another app opens", bool(select.select([other.stdout], [], [], 10)[0]), "no window")
            os_input.activate(other.pid)
            yield from ui.until("the focus moves to it", lambda: os_input.Mac.frontmost() == other.pid,
                                os_input.Mac.frontmost)
            os.kill(os.getpid(), signal.SIGURG)
            yield from ui.until("kill -URG brings the panel forward",
                                lambda: os_input.Mac.frontmost() == os.getpid(), os_input.Mac.frontmost)
        finally:
            other.kill()
            other.wait()

    try:
        for name, gen in (("load track dialog", track), ("add file dialog", add_file),
                          ("save to dialog", save_to), ("kill -URG", urg)):
            yield from ui.step(name, gen())
    finally:
        hand.release()
    ui.done()
