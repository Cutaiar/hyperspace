"""GRAPH by hand: a node selected, one added from the add menu, wired by a
drag, and deleted; an effect from the tile picker; the inset of what is on air."""

from __future__ import annotations

from common import add_menu
from imgui_bundle import imgui
from kit import Ui

from hyperspace import probe, ui_client, ui_command, ui_graph, ui_nav, ui_pane


def script(d, panel, h):
    ui = Ui(d, panel, h)
    yield from ui.fresh()
    yield from d.wait(30)
    made: list[str] = []

    def select():
        nodes = [n for n in ui.nodes if n.startswith("render:") and ui.on_canvas(n)]
        ui.need("the canvas draws the patch's nodes", bool(nodes), sorted(ui.nodes))
        nid = nodes[0]
        yield from d.click(ui.on_canvas(nid))
        yield from ui.until("a click selects a node", lambda: panel.graph_selected == nid,
                            lambda: f"selected {panel.graph_selected}, clicked {nid}")
        yield from ui.until("the pane shows the selection", lambda: ui_pane.showing(panel) == "selection")
        yield from d.click(ui.empty_point())
        yield from ui.until("a click on the canvas selects nothing", lambda: panel.graph_selected is None,
                            lambda: panel.graph_selected)

    def steps():
        return probe.state(ui.engine.eng)["undo"]["deck"]["undo"]

    def add():
        before, undoable = ui.view_nodes(), steps()
        yield from add_menu(ui, ui.empty_point())
        yield from d.type("composite")
        yield from d.wait(5)
        yield from d.key(imgui.Key.enter)
        yield from d.wait(10)
        yield from d.click(d.mouse)          # the new node is in hand: this places it
        yield from ui.until("add composite makes a node", lambda: ui.view_nodes() - before,
                            lambda: ui_graph._state(panel).get("said"))
        made.extend(sorted(ui.view_nodes() - before))
        yield from ui.until("the engine keeps the add as an undo step", lambda: steps() > undoable,
                            lambda: f"{steps()} steps, {undoable} before")

    def wire():
        ui.need("there is a node to wire", bool(made), "the add made none")
        nid = made[0]
        name = nid.split(":", 1)[1]
        src = next(p for p in ("nout:render:scene", "rout:scene") if p in ui.pins)
        before = ui.engine.wires()
        inlets = [p for p in ui.pins if name in p and p.startswith(("nin:", "rin:"))]
        ui.need("the new node has an inlet to drop on", bool(inlets), sorted(ui.pins))
        yield from d.move(ui.pins[src])
        yield from d.press(True)
        yield from d.move(ui.pins[inlets[0]], frames=20)
        yield from d.wait(3)
        yield from d.press(False)
        yield from d.wait(10)
        if not ui.engine.wires() - before:       # several inlets: the menu asks which
            yield from d.type("under")
            yield from d.key(imgui.Key.enter)
        yield from ui.until("a drag from a pin wires it", lambda: any(
            dst.startswith(name) for _, dst in ui.engine.wires() - before),
            lambda: f"new wires {ui.engine.wires() - before}; {ui_graph._state(panel).get('said')}")

    def delete():
        ui.need("there is a node to delete", bool(made), "the add made none")
        nid = made[0]
        name = nid.split(":", 1)[1]
        yield from d.click(ui.on_canvas(nid))
        yield from d.wait(5)
        yield from d.key(imgui.Key.delete)
        yield from ui.until("Delete removes the node", lambda: nid not in ui.view_nodes(),
                            lambda: ui_graph._state(panel).get("said"))
        yield from ui.until("…and its wires", lambda: not any(
            name in (a.split(".slot")[0], b.rsplit(".", 1)[0]) for a, b in ui.engine.wires()), ui.engine.wires)

    def pane_toggle():
        yield from d.click("graph.side.toggle")
        yield from ui.until("the pane shuts", lambda: not ui_nav.value(panel, "ui.side"))
        yield from d.click("graph.side.toggle")
        yield from ui.until("the pane opens again", lambda: ui_nav.value(panel, "ui.side"))

    def effects():
        before = ui.view_nodes()
        yield from add_menu(ui, ui.empty_point())
        entry = next((k for k in d.rects if k.startswith("graph.pick.") and "effect" in k), None)
        ui.need("the add menu offers effects", entry is not None, sorted(d.rects))
        yield from d.click(entry)
        yield from ui.until("the effect picker shows tiles",
                            lambda: any(k.startswith("effects.pick.") for k in d.rects), seconds=8)
        tiles = [k for k in d.rects if k.startswith("effects.pick.")]
        yield from d.park()
        yield from d.wait(90)
        yield from h.shot("effects")
        yield from ui.shows("an effect tile has a picture", tiles[0])
        yield from ui.still("the effect tiles hold still", tiles[:8])
        yield from d.type("wobble")
        yield from d.wait(30)
        left = [k for k in d.rects if k.startswith("effects.pick.")]
        ui.check("searching the picker narrows it", 0 < len(left) < len(tiles), left)
        yield from d.click("effects.pick.wobble")
        yield from d.wait(10)
        yield from d.click(d.mouse)
        yield from ui.until("a tile adds its effect", lambda: any("wobble" in n for n in ui.view_nodes() - before),
                            lambda: sorted(ui.view_nodes() - before))

    def inset():
        chips = sorted(k for k in d.rects if k.startswith("graph.deck."))
        ui.need("the deck chips are drawn", len(chips) > 1, sorted(d.rects))
        client = ui_client.of(panel)
        off = next((c for c, deck in zip(chips, client.decks()["decks"], strict=False) if not deck["on_air"]), None)
        ui.need("there is a deck off air", off is not None, client.decks())
        yield from d.click(off)
        yield from d.park()
        yield from ui.until("the inset's picture of what is on air arrives",
                            lambda: ui_graph.panel_off_air(panel) and client.picture("canvas", "on_air") is not None,
                            client.decks, seconds=8)
        yield from d.wait(30)
        yield from h.shot("inset")
        back = next(c for c in chips if c != off)
        yield from d.click(back)
        yield from d.park()
        yield from ui.until("the other chip goes back", lambda: not ui_graph.panel_off_air(panel), client.decks)

    for name, gen in (("select", select), ("add a node", add), ("wire", wire), ("delete", delete),
                      ("shut the pane", pane_toggle), ("effect picker", effects), ("inset", inset)):
        yield from ui.step(name, gen())
        ui_command.close(panel) if ui_command.is_open(panel) else None
        yield from d.key(imgui.Key.escape)
        yield from d.wait(5)
    ui.done()
