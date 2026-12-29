"""The real panel over the real wire (`support.wire.wire_clients`): on each
page, every read the page makes each frame is answered afresh within as many
refresh requests as the page has reads, however few reads a request's time
reaches and however large the library is."""

from __future__ import annotations

import shutil
import time

import pytest
from support.patches import ACID_WASH
from support.ui_shell import build_rig, frame
from support.wire import Turns, wire_clients

from hyperspace import surface
from hyperspace.library import LOADABLE
from hyperspace.surface.wire import server as wire_server

PATCHES = 300           # loadable patches in the library, in folders of 20


@pytest.fixture()
def wired_rig(tmp_path, monkeypatch):
    for k in range(PATCHES):
        folder = tmp_path / LOADABLE / f"f{k // 20}"
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copy(ACID_WASH, folder / f"p{k}.json")
    opened: list = []
    wire_clients(monkeypatch, opened)
    with build_rig(tmp_path) as r:
        yield r
    for inline in opened:
        inline.close()


def _turns(r, page: str, frames: int) -> Turns:
    """`frames` panel frames on `page`, opened from GRAPH as the panel
    opens (so the reads every page makes are asked before the page's own),
    each frame's refresh answered before it draws (`support.wire.InlineDevice`)."""
    api = r.panel.client.api
    for _ in range(5):
        frame(r.panel, "graph")
    for _ in range(5):
        frame(r.panel, page)
    turns = Turns(api)
    for _ in range(frames):
        frame(r.panel)
        turns.count()
    return turns


def test_systems_status_keeps_moving_with_a_library_of_hundreds_of_patches(wired_rig, monkeypatch):
    # the library's read as dear as it is on a Mac with this many patches: past
    # the whole budget, whatever this machine makes of it
    later = [0.0]
    monkeypatch.setattr(wire_server, "_clock", lambda: time.perf_counter() + later[0])
    read = surface.Surface.library

    def library(self, *a, **k):
        later[0] += 1.3 * wire_server.READS_MS / 1000.0
        return read(self, *a, **k)
    monkeypatch.setattr(surface.Surface, "library", library)
    turns = _turns(wired_rig, "system", 60)
    assert "status" in turns.names and "library" in turns.names
    assert turns.worst < turns.most, (turns.names, turns.most)


@pytest.mark.parametrize("page", ["graph", "system", "loadable", "audio"])
def test_a_budget_that_reaches_one_read_a_request_refreshes_every_read_on_the_page(
        wired_rig, monkeypatch, page):
    monkeypatch.setattr(wire_server, "READS_MS", 0.0)
    turns = _turns(wired_rig, page, 120)
    assert turns.most > 1
    assert turns.worst < turns.most, (turns.names, turns.most)
    api = wired_rig.panel.client.api
    now = {r.name for r in api.kept.values() if r.frame == api.frames and r.name != "describe"}
    ages = api.ages()
    assert now and now <= set(ages)
    if page == "graph":
        assert "graph" in ages
