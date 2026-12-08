"""Rigs the panel batch's GRAPH-page tests share: the side pane's driver rig, the saved
segment patch drawn on the page, and an analyzer node in the loaded patch."""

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

from hyperspace import graph as G
from hyperspace import ui_graph
from hyperspace.deck import AnalyzerNodes

# a control each section draws, by the id its page draws it under
SECTION_IDS = {
    "loadable": "new##new",           # the preset strip's new chip (ui_loadable.strip)
}
ANALYZER_NODE = f"analyzer:{DEFAULT}"   # `list_analyzer`'s node, on GRAPH


def list_analyzer(panel, ident: str = DEFAULT):
    """The loaded patch's graph given analyzer node `ident` on the ``audio``
    source, landed (no undo step) and run on the panel's engine for its deck
    (`deck.AnalyzerNodes`, owner the router's lane layer, which is on air):
    GRAPH draws it (``analyzer:<ident>``), its ``band.<ident>.*`` are the
    deck's, and it is the analyzer the desk controls. Its `audio.Listener`."""
    owner = panel.router.lanes
    gs = panel.library.loaded_patch.graph
    if gs.analyzers is None:
        gs.analyzers = AnalyzerNodes(panel.reg, owner, panel.audio)
    panel.audio.on_air = lambda: owner
    doc = gs.spec.to_json()
    node = {"kind": "analyzer", "id": ident, "source": "audio", "taps": [[1, 1.0]]}
    spec = G.read_graph({**doc, "nodes": [*doc.get("nodes", []), node]})
    gs.land(spec, spec.to_json())
    return panel.audio.analyzer(ident, owner)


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
