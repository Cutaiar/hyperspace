"""GRAPH's node layout is each panel's own: a drag moves a node on the panel
that dragged it alone, with no command and no undo step; the engine's map is
the starting positions and the place it suggests for a node any client adds;
a load gives every panel the file's layout."""

from __future__ import annotations

import json
from types import SimpleNamespace as NS

import pytest
from support.graph_edit import panel_edit
from support.ui_shell import frame
from support.ui_shell import rig as shell_rig  # noqa: F401

from hyperspace import patches, ui_client, ui_graph, undo
from hyperspace.library import Marks, layout_map

from ._5 import PLACES, RUN, drag_rig, drag_to, node_box

NID = "render:scene"


@pytest.fixture()
def rig(shell_rig):  # noqa: F811
    shell_rig.panel.rail_open = False       # the laid-out nodes clear of the rail
    return shell_rig


def _other(rig):
    """A second panel on the same engine: its own client, the same library."""
    return NS(library=rig.lib, client=ui_client.PanelClient(rig.api, rig.clients, lands=True))


def _placed(panel, owner) -> dict:
    return ui_client.layout_of(panel).placed(layout_map(owner))


def _undo(rig) -> undo.Undo:
    u = undo.Undo(rig.reg, rig.router.table, marks=Marks(rig.lib))
    undo.install(u)
    u.tick(1.0)
    u.tick(2.0)
    return u


def _settle(rig, u, t: float) -> None:
    for k in range(3):
        frame(rig.panel, "graph")
        u.tick(t + k * (undo.SETTLE_S + 0.1))


def test_two_panels_move_the_same_node_and_neither_sees_the_others_move(rig, monkeypatch):
    _, probe = drag_rig(rig, monkeypatch, *RUN, layout=PLACES)
    pre, b = rig.lib.loaded_patch, _other(rig)
    drag_to(rig, probe, NID, (300.0, 450.0))
    (x, y), _ = node_box(rig, NID)
    assert _placed(rig.panel, pre)[NID] == [round(x), round(y)] != PLACES[NID]
    assert pre.layout[NID] == PLACES[NID]                  # the engine's map: the file's
    assert _placed(b, pre)[NID] == PLACES[NID]             # the other panel: where it was
    ui_graph._put(b, ui_graph._state(rig.panel)["view"].node(NID), (-50, 900))
    assert _placed(b, pre)[NID] == [-50, 900]
    assert _placed(rig.panel, pre)[NID] == [round(x), round(y)]
    assert pre.layout[NID] == PLACES[NID]
    for _ in range(3):
        frame(rig.panel, "graph")
    assert node_box(rig, NID)[0] == (x, y)                 # drawn where this panel put it


def test_a_node_drag_is_no_undo_step_and_an_undo_never_moves_a_node(rig, monkeypatch):
    """Neither the drag nor the undo of a step made before it (one whose marks
    carry the layout) moves the node from where this panel put it."""
    _, probe = drag_rig(rig, monkeypatch, *RUN, layout=PLACES)
    u = _undo(rig)
    try:
        undo.push("before the drag", load=True)
        rig.reg["shape.1.bright"].step(1)
        _settle(rig, u, 10.0)
        assert len(u.stack) == 1
        drag_to(rig, probe, NID, (300.0, 450.0))
        _settle(rig, u, 20.0)
        assert len(u.stack) == 1
        put = _placed(rig.panel, rig.lib.loaded_patch)[NID]
        assert put != PLACES[NID]
        assert u.undo()
        _settle(rig, u, 30.0)
        assert _placed(rig.panel, rig.lib.loaded_patch)[NID] == put
    finally:
        undo.install(None)


def test_a_node_another_client_spawns_lands_where_the_engine_suggests_on_both_panels(
        rig, monkeypatch):
    from support.patches import ACID_WASH

    from hyperspace.library import PATCHES

    drag_rig(rig, monkeypatch, *RUN, layout=PLACES)
    pre, b = rig.lib.loaded_patch, _other(rig)
    (rig.lib.home / PATCHES).mkdir(exist_ok=True)
    (rig.lib.home / PATCHES / "wash.json").write_text(ACID_WASH.read_text())
    # the edit layer as a client with no layout uses it: no panel's hand in it
    e = panel_edit(rig.panel, step=False)
    landing = patches.spawn(rig.lib.read_patch("wash"),
                            patches.Host.of(pre.graph.spec, e.table, pre.banks()),
                            (1200.0, 40.0), patch="wash")
    assert landing.refusal is None and landing.layout
    assert e.spawn(landing, {}) is None
    for nid, xy in landing.layout.items():
        want = [round(float(xy[0])), round(float(xy[1]))]
        assert pre.layout[nid] == want
        assert _placed(rig.panel, pre)[nid] == want == _placed(b, pre)[nid]


def test_a_load_gives_every_panel_the_files_layout(rig, monkeypatch):
    _, probe = drag_rig(rig, monkeypatch, *RUN, layout=PLACES)
    pre, b = rig.lib.loaded_patch, _other(rig)
    drag_to(rig, probe, NID, (300.0, 450.0))
    ui_graph._put(b, ui_graph._state(rig.panel)["view"].node(NID), (-50, 900))
    rig.lib.load("loadable", "Drag")
    assert _placed(rig.panel, pre)[NID] == PLACES[NID] == _placed(b, pre)[NID]


def test_a_save_writes_the_saving_panels_layout_and_a_client_with_none_the_files(
        rig, monkeypatch):
    from hyperspace.library import saving

    _, probe = drag_rig(rig, monkeypatch, *RUN, layout=PLACES)
    pre, b = rig.lib.loaded_patch, _other(rig)
    drag_to(rig, probe, NID, (300.0, 450.0))
    mine = _placed(rig.panel, pre)[NID]
    ui_graph._put(b, ui_graph._state(rig.panel)["view"].node(NID), (-50, 900))

    def saved(name: str) -> dict:
        return json.loads(pre.save_as(name).read_text())["layout"]

    with saving(ui_client.layout_of(rig.panel)):
        assert saved("by a")[NID] == mine
    with saving(ui_client.layout_of(b)):
        assert saved("by b")[NID] == [-50, 900]
    with saving(None):                                     # Telephone, a test client
        assert saved("by none")[NID] == PLACES[NID]
    # no panel's positions reached the engine or the other panel
    assert pre.layout[NID] == PLACES[NID]
    assert _placed(rig.panel, pre)[NID] == mine and _placed(b, pre)[NID] == [-50, 900]


def test_undoing_a_load_brings_back_each_panels_arrangement(rig, monkeypatch):
    _, probe = drag_rig(rig, monkeypatch, *RUN, layout=PLACES)
    pre, b = rig.lib.loaded_patch, _other(rig)
    u = _undo(rig)
    try:
        drag_to(rig, probe, NID, (300.0, 450.0))
        ui_graph._put(b, ui_graph._state(rig.panel)["view"].node(NID), (-50, 900))
        mine = _placed(rig.panel, pre)[NID]
        _settle(rig, u, 10.0)
        rig.lib.load("loadable", "Drag")                   # a reload: the file's again
        _settle(rig, u, 20.0)
        assert _placed(rig.panel, pre)[NID] == PLACES[NID] == _placed(b, pre)[NID]
        assert u.undo()
        _settle(rig, u, 30.0)
        assert _placed(rig.panel, pre)[NID] == mine and _placed(b, pre)[NID] == [-50, 900]
        assert u.redo()
        _settle(rig, u, 40.0)
        assert _placed(rig.panel, pre)[NID] == PLACES[NID] == _placed(b, pre)[NID]
    finally:
        undo.install(None)


def test_a_place_the_engine_gives_a_node_again_is_taken_over_the_panels_old_one():
    owner = NS(layout={"render:acid.2": [0, 0]}, layout_serial=1)
    mine = ui_client.Layout()
    mine.put(layout_map(owner), "render:acid.2", (40, 50))
    mine.forget(layout_map(owner), ["render:wobble.1"])
    assert mine.placed(layout_map(owner)) == {"render:acid.2": [40, 50]}
    # the node deleted, the id made again by a spawn, which places it
    owner.layout = {"render:acid.2": [700, 80], "render:wobble.1": [900, 80]}
    assert mine.placed(layout_map(owner)) == owner.layout
