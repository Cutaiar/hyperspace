"""The GRAPH-page driver shared by the save-live and graph-head tests."""

from imgui_bundle import imgui
from ui_driver import Driver

from hyperspace import ui_players
from hyperspace.ui import PAGE_KEYS


def _driver(r, monkeypatch, size=(1280, 900)) -> Driver:
    def step() -> None:
        imgui.get_io().display_size = imgui.ImVec2(*size)
        imgui.new_frame()
        r.panel.draw(1 / 60, 60.0)
        imgui.end_frame()
    d = Driver(step=step)
    d.record(monkeypatch.setattr)
    return d


def _graph(r, monkeypatch, **kw) -> Driver:
    if getattr(r.panel, "meta", None) is not None:      # (the stand-in is the deck row's alone)
        monkeypatch.setattr(ui_players, "_meta", lambda _panel: None)
    r.panel.desk = False
    r.panel.page = PAGE_KEYS.index("graph")
    return _driver(r, monkeypatch, **kw)
