"""A driven GRAPH panel on a headless rig."""

from imgui_bundle import imgui
from ui_driver import Driver

from hyperspace import ui_players
from hyperspace.ui import PAGE_KEYS
from support.wire import settled


def _driver(r, monkeypatch, size=(1280, 900)) -> Driver:
    def step() -> None:
        imgui.get_io().display_size = imgui.ImVec2(*size)
        imgui.new_frame()
        r.panel.draw(1 / 60, 60.0)
        imgui.end_frame()
    d = Driver(step=lambda: settled(r.panel, step))
    d.record(monkeypatch.setattr)
    return d


def _graph(r, monkeypatch, **kw) -> Driver:
    if getattr(r.panel, "meta", None) is not None:      # (the stand-in is the patch card's alone)
        monkeypatch.setattr(ui_players, "_view", lambda _panel: None)
    r.panel.desk = False
    r.panel.page = PAGE_KEYS.index("graph")
    return _driver(r, monkeypatch, **kw)
