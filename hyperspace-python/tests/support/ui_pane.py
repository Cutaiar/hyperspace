"""GRAPH side-pane test helpers: the panel driver rigs and the pane readers."""

from imgui_bundle import imgui
from ui_driver import Driver

from hyperspace import ui_graph, ui_pane
from support.ui_shell import frame
from support.wire import settled

WIDE = (1600, 900)      # a page wider than ui_graph.WIDE: the pane beside the canvas


def _st(r):
    return ui_graph._state(r.panel)


def _only(r, key):
    """Section `key` the pane's view, as its chip or its menu row would."""
    ui_pane.show(r.panel, key)


def _click_view(d, key: str):
    """Bring view `key` up by the mouse: its own tab, or the ellipsis and then
    its row in the menu — which of the two depends on the pane's width
    (`ui_switcher.split`)."""
    from hyperspace import ui_kit, ui_switcher
    tabs = ui_switcher.SHOWN if ui_kit.ready() else ui_pane.TABS
    if key not in tabs:
        yield from d.click("pane.sections")
        yield from d.park()
        yield from d.wait(1)
    yield from d.click(f"pane.{key}")
    yield from d.park()


def _spills(d, st) -> list[tuple[str, float]]:
    """The controls drawn in the pane last frame whose right edge passes
    the pane's: (id, by how many px). A control that starts beyond the pane's right
    edge is the canvas's, not the pane's (the camera node's removal moved one there)."""
    (x, y), (w, h) = st["details_rect"]
    out = []
    for k, (x0, y0, x1, _y1) in d.rects.items():
        if x - 1 <= x0 < x + w and y - 1 <= y0 <= y + h and x1 > x + w + 1:
            out.append((k, round(x1 - (x + w), 1)))
    return out


def _tall_driver(r, monkeypatch, size=(1600, 2400)):
    def tall() -> None:
        imgui.get_io().display_size = imgui.ImVec2(*size)
        imgui.new_frame()
        r.panel.draw(1 / 60, 60.0)
        imgui.end_frame()
    d = Driver(step=lambda: settled(r.panel, tall))
    if monkeypatch is not None:
        d.record(monkeypatch.setattr)
    return d


def _focus_rig(r, monkeypatch, layout):
    """The real route at a real window: "band" the desk's narrow panel,
    "min" / "default" the column beside the canvas at its two widths."""
    r.panel.desk = layout == "band"
    size = (960, 900) if layout == "band" else WIDE
    imgui.get_io().display_size = imgui.ImVec2(*size)
    d = Driver(step=lambda: frame(r.panel))
    d.record(monkeypatch.setattr)
    d.run(d.wait(2))
    if layout != "band":
        _st(r)["side_w"] = ui_graph.SIDE_MIN if layout == "min" else ui_graph.SIDE_W
    return d


def _sideways(st) -> dict[str, float]:
    """How far each window of the pane drawn last frame scrolls sideways
    (the pane's own, the view's body, and any child a body opens), for
    those that do at all. A window scrolls as far as its widest item,
    whatever that item is: a line of text, a plot, a hit area."""
    g = imgui.get_current_context()
    last = imgui.get_frame_count()
    return {w.name: w.scroll_max.x for w in g.windows
            if w.name.startswith(st["pane_window"]) and w.last_frame_active >= last - 1
            and w.scroll_max.x > 0}
