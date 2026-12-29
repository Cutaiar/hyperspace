"""A node this panel moved on GRAPH is where a save of the patch puts it:
save, save as, save new and duplicate each carry the panel's own layout, so
the patch loaded again shows the node where it was moved; a node the panel
forgot (the tidy) is written with no place. The panel tells the engine its
layout as it changes, so a save no panel asks for (a key's, the desk's)
writes it too, and the meta controller keeps its nodes where the panel put
them. Under ``HYPERSPACE_WIRE=1`` the panel reaches the engine over the
real transport, as a panel in its own process does."""

from __future__ import annotations

import json

import pytest
from support.ui_shell import frame, landed
from support.ui_shell import rig as shell_rig  # noqa: F401
from support.wire import heard

from hyperspace import graphmodel, ui_client, ui_graph, ui_loadable, undo
from hyperspace.library import LOADABLE, Marks, layout_map
from hyperspace.surface import Command

PUT = (777, -333)


@pytest.fixture()
def rig(shell_rig):  # noqa: F811
    lib = shell_rig.lib
    lib.loaded_patch.save_as("moo")
    lib.load(LOADABLE, "moo")
    for _ in range(2):
        frame(shell_rig.panel, "graph")
    return shell_rig


def _patch_node(rig) -> graphmodel.VNode:
    view = ui_graph._state(rig.panel)["view"]
    return next(n for n in view.nodes if n.home == graphmodel.PATCH_SECTION)


def _moved(rig) -> str:
    """A node of the loaded patch moved on this panel; its id."""
    n = _patch_node(rig)
    ui_graph._put(rig.panel, n, PUT)
    frame(rig.panel, "graph")
    return n.id


def _file_layout(rig, name: str) -> dict:
    return json.loads(rig.lib.path_of(LOADABLE, name).read_text()).get("layout") or {}


def _settled(rig, frames: int = 3) -> None:
    for _ in range(frames):
        landed(rig.panel)
        frame(rig.panel, "graph")


def _shown(rig) -> dict:
    """The loaded patch's map as this panel has it."""
    return ui_client.layout_of(rig.panel).placed(layout_map(rig.lib.loaded_patch))


def _save(rig) -> str:
    assert ui_loadable._send(rig.panel, Command("save", LOADABLE), "save", (LOADABLE,))
    return "moo"


def _save_as(rig) -> str:
    assert ui_loadable._send(rig.panel, Command("save_as", LOADABLE, {"name": "moo final"}),
                             "save as", (LOADABLE,))
    return "moo final"


def _save_new(rig) -> str:
    assert ui_loadable.save_named(rig.panel, "moo fresh") == "moo fresh"
    return "moo fresh"


def _duplicate(rig) -> str:
    assert ui_loadable.duplicate(rig.panel)
    return "moo 2"


SAVES = {"save": _save, "save as": _save_as, "save new": _save_new, "duplicate": _duplicate}


@pytest.mark.parametrize("how", sorted(SAVES))
def test_a_node_moved_then_saved_is_where_it_was_moved_when_the_patch_loads_again(rig, how):
    nid = _moved(rig)
    name = SAVES[how](rig)
    _settled(rig)
    assert rig.lib.current(LOADABLE) == name
    assert _file_layout(rig, name)[nid] == list(PUT)
    rig.lib.load(LOADABLE, "moo fresh" if how == "save new" else name)
    _settled(rig)
    assert _shown(rig)[nid] == list(PUT)
    assert ui_graph._layouts(rig.panel)[0][nid] == list(PUT)


def test_a_node_the_panel_forgot_is_saved_with_no_place(rig):
    nid = _moved(rig)
    _save(rig)
    _settled(rig)
    assert nid in _file_layout(rig, "moo")
    rig.lib.load(LOADABLE, "moo")
    _settled(rig)
    ui_graph.forget(rig.panel, ui_graph._state(rig.panel)["view"])
    _save(rig)
    _settled(rig)
    assert nid not in _file_layout(rig, "moo")


def test_a_save_no_panel_asks_for_writes_the_layout_the_panel_told(rig):
    nid = _moved(rig)
    _settled(rig)
    rig.lib.meta_state.save_slot(0)                  # ⇧F1, a key's: no client asked
    assert _file_layout(rig, rig.lib.meta_state.bank[0])[nid] == list(PUT)


def test_the_meta_controller_keeps_its_nodes_where_the_panel_put_them(rig):
    show = ui_graph._maps(rig.panel)[1]
    assert show is not None
    ui_graph.own_layout(rig.panel).put(show, "device:pad", (40, -60))
    _settled(rig)
    assert rig.lib.meta_state.to_meta()["layout"]["device:pad"] == [40, -60]
    assert "device:pad" not in rig.lib.meta_state.layout        # the engine's map: as it was


def test_a_save_that_lands_after_another_load_writes_none_of_the_old_patchs_positions(rig):
    """The save left the panel laid over patch A's map; patch B loaded
    before it landed (another client's load, the panel's GRAPH not drawn):
    B's file keeps B's positions."""
    nid = _patch_node(rig).id
    doc = json.loads(rig.lib.path_of(LOADABLE, "moo").read_text())
    doc["layout"] = {**(doc.get("layout") or {}), nid: [5, 5]}
    (rig.lib.home / LOADABLE / "boo.json").write_text(json.dumps(doc))
    _moved(rig)
    _save(rig)
    rig.lib.load(LOADABLE, "boo")
    landed(rig.panel, 2)
    assert rig.lib.current(LOADABLE) == "boo"
    assert _file_layout(rig, "boo")[nid] == [5, 5]


def test_a_panel_that_only_looks_leaves_another_panels_kept_layout_standing(rig):
    nid = _moved(rig)
    show = ui_graph._maps(rig.panel)[1]
    ui_graph.own_layout(rig.panel).put(show, "device:pad", (40, -60))
    _settled(rig)
    other = ui_client.PanelClient(rig.api, rig.clients, lands=True)
    for _ in range(3):                               # its GRAPH open, nothing moved
        assert heard(other, other.graph) is not None
        other.frame()
    rig.lib.meta_state.save_slot(0)                  # ⇧F1, a key's: no client asked
    assert _file_layout(rig, rig.lib.meta_state.bank[0])[nid] == list(PUT)
    assert rig.lib.meta_state.to_meta()["layout"]["device:pad"] == [40, -60]


def test_an_undone_load_brings_back_the_layout_the_panel_kept_over_the_patch_before(rig):
    """A node moved on patch A, B loaded and a node moved there, the load
    undone: GRAPH shows A as this panel moved it, and a save no client asks
    for writes that, not A's file."""
    u = undo.Undo(rig.reg, rig.router.table, marks=Marks(rig.lib))
    undo.install(u)
    try:
        u.tick(1.0)
        u.tick(2.0)
        nid = _moved(rig)
        _settled(rig)
        undo.push("load boo", load=True)
        rig.lib.load(LOADABLE, "moo")                # another load: the map's serial moves
        for k in range(3):
            frame(rig.panel, "graph")
            u.tick(10.0 + k * (undo.SETTLE_S + 0.1))
        ui_graph._put(rig.panel, _patch_node(rig), (11, 22))
        _settled(rig)
        assert u.undo()
        _settled(rig)
        assert ui_graph._layouts(rig.panel)[0][nid] == list(PUT)
        rig.lib.meta_state.save_slot(0)
        assert _file_layout(rig, rig.lib.meta_state.bank[0])[nid] == list(PUT)
    finally:
        undo.install(None)
