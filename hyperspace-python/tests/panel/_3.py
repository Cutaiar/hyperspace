"""Rigs the panel batch's GRAPH-page tests share: the side pane's driver rig, the saved
segment patch drawn on the page, and the analyzer device listed on the panel."""

from __future__ import annotations

import shutil
from contextlib import contextmanager
from pathlib import Path

import pytest
from imgui_bundle import imgui
from support.analyzer import DEFAULT
from support.graph_segment import FIXTURE
from support.ui_pane import WIDE, _st  # noqa: F401
from support.ui_shell import build_rig, frame
from ui_driver import Driver

from hyperspace import devices as D
from hyperspace import ui_graph

# a control each section draws, by the id its page draws it under
SECTION_IDS = {
    "loadable": "new##new",           # the preset strip's new chip (ui_loadable.strip)
}
ANALYZER_NODE = f"device:{DEFAULT}"   # the fresh home's analyzer, on GRAPH

# frames at the rig's 60 a second for the rail or the side pane to slide and rest
SLID = int(12 / ui_graph.SLIDE_RATE * 60) + 3


def list_analyzer(panel, ident: str = DEFAULT):
    """`panel.devices` holding the engine's analyzer `ident` as its device, so GRAPH
    draws its node (``device:<ident>``) and its side pane opens on a click: the device."""
    dev = D.make({"role": ident, "kind": "analyzer", "source": "audio"},
                 D.Context(audio=panel.audio))
    dev.io = panel.audio.analyzer(ident)
    panel.devices = D.DeviceRegistry([], devices=[dev])
    return dev


@contextmanager
def pane_rig(tmp_path, monkeypatch):
    """The panel the whole window at `WIDE`, GRAPH's side pane on its selection, a recording
    driver over it: (rig, driver)."""
    with build_rig(tmp_path) as r:
        r.panel.desk = False
        imgui.get_io().display_size = imgui.ImVec2(*WIDE)
        frame(r.panel, "graph")                  # nothing focused; a test may focus
        d = Driver(step=lambda: frame(r.panel))
        d.record(monkeypatch.setattr)
        d.run(d.wait(2))
        yield r, d


@pytest.fixture()
def pane(tmp_path, monkeypatch):
    with pane_rig(tmp_path, monkeypatch) as got:
        yield got


def inside(rect, box) -> bool:
    (x, y), (w, _h) = box
    x0, y0, x1, _y1 = rect
    return x <= x0 and x1 <= x + w + 1 and y <= y0


def segment_page(rig, groups=()):
    """The saved `segment-motion` on the GRAPH page, drawn twice; returns the page's state."""
    (Path(rig.lib.home) / "loadable").mkdir(parents=True, exist_ok=True)
    shutil.copy(FIXTURE, Path(rig.lib.home) / "loadable" / FIXTURE.name)
    rig.lib.load("loadable", FIXTURE.stem)
    rig.lib.loaded_patch.groups = [dict(g) for g in groups]
    frame(rig.panel, "graph")
    frame(rig.panel, "graph")
    return ui_graph._state(rig.panel)
