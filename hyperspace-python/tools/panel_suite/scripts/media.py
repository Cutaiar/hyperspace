"""The media bin: files dropped on the window, a cell emptied, `panel:graph`
picked as a channel's source, Add file…, and the cells' pictures."""

from __future__ import annotations

from common import MEDIA, answer_dialogs, node_selected
from imgui_bundle import imgui
from kit import Ui

from hyperspace import ui_dialog, ui_media


def script(d, panel, h):
    ui = Ui(d, panel, h)
    yield from ui.fresh()

    def bins():
        return ui.engine.channels()

    def cell(i):
        return bins()["a"]["bin"][i]

    def drop():
        ui_media.on_drop(None, [str(MEDIA / "red.png"), str(MEDIA / "blue.png")])
        yield from ui.until("files dropped on the window fill a channel's cells", lambda: "a" in bins() and str(
            cell(0)).endswith("red.png") and str(cell(1)).endswith("blue.png"),
            lambda: f"the panel said {ui_media._state(panel).get('said')!r}; {bins()}", seconds=10)

    def pictures():
        yield from node_selected(ui, "channel.a")
        yield from ui.drawn("the channel draws its cells", "cell.a.0", "cell.a.1")
        yield from d.wait(90)
        yield from h.shot("media-bin")
        yield from ui.still("the cells hold still", ["cell.a.0", "cell.a.1"])

    def empty():
        yield from d.click("cell.a.1", button=1)
        yield from d.wait(10)
        yield from d.click("media.cell.a.empty")
        yield from ui.until("a right-click empties a cell", lambda: cell(1) is None, bins)

    def panel_graph():
        yield from d.click("cell.a.2")
        yield from d.wait(10)
        yield from d.click("Live##media.tab")
        yield from ui.drawn("the live sources list the GRAPH canvas", "item.panel:graph", seconds=8)
        yield from d.click("item.panel:graph")
        yield from ui.until("panel:graph goes into the cell", lambda: cell(2) == "panel:graph", bins)
        yield from d.click("cell.a.2")
        yield from ui.until("and plays without an error", lambda: bins()["a"]["slot"] == 2 and not str(
            bins()["a"]["status"]).lower().startswith("error"), lambda: bins()["a"], seconds=8)

    def add_file():
        dialogs = answer_dialogs(str(MEDIA / "green.png"))
        yield from d.click("cell.a.4")
        yield from d.wait(10)
        yield from d.click("media.add")
        yield from d.park()
        yield from ui.until("Add file… opens a dialog", lambda: dialogs.asked)
        def listed():
            got = panel.client.media_files() or {}
            return any("green.png" in str(e[0]) for e in got.get("entries") or [])

        yield from ui.until("the added file is listed", listed, panel.client.media_files, seconds=8)
        ui_dialog.use(None)
        yield from d.key(imgui.Key.escape)

    for name, gen in (("drop files", drop), ("cell pictures", pictures), ("empty a cell", empty),
                      ("panel:graph", panel_graph), ("add file", add_file)):
        yield from ui.step(name, gen())
        yield from d.key(imgui.Key.escape)
        yield from d.wait(5)
    ui.done()
