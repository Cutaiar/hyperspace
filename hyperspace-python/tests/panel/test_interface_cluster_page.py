"""GRAPH draws an interface as one node with the analyzers listening to it folded under it:
its outlets, the fold, the idle rule, tidy, and the positions kept under the devices' own ids."""

from __future__ import annotations

import pytest
from support.graph_areas import drawn_ids
from support.ui_shell import frame
from support.ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture

from hyperspace import devices as D
from hyperspace import ui_graph, undo
from hyperspace.audio import AudioEngine, Bus
from hyperspace.library import Marks
from hyperspace.routing import Binding

HEAD = "device:scarlett"
ROUTES = (("lane@scar-1:0", "shape.1.bright"), ("lane@scar-1:2", "shape.1.speed"),
          ("lane@scar-2:1", "shape.1.scale"))


@pytest.fixture()
def rig(shell_rig):  # noqa: F811
    eng = AudioEngine()
    ctx = D.Context(audio=eng)
    bus = Bus(4, 48_000.0)
    eng.attach_bus("scarlett", bus)
    face = D.make({"role": "scarlett", "kind": "audio-in", "device": "Scarlett 18i20"}, ctx)
    face.bus, face.io = bus, object()
    devs = [face]
    for role, source in (("scar-1", "scarlett"), ("scar-2", "scarlett"), ("room", "mic")):
        a = D.make({"role": role, "kind": "analyzer", "source": source, "taps": [[1, 1.0]]}, ctx)
        a.open()
        devs.append(a)
    shell_rig.panel.devices = D.DeviceRegistry([], devices=devs)
    shell_rig.eng = eng
    for src, dst in ROUTES:
        shell_rig.router.table.add(Binding(src, dst, "push", 0.2))
    return shell_rig


def _frames(rig, n=4):
    st = ui_graph._state(rig.panel)
    st["patch_only"] = True                      # the app's default
    for _ in range(n):
        frame(rig.panel, "graph")
    return st


def test_a_rig_draws_the_interface_as_one_node_and_its_analyzers_not_at_all(rig, monkeypatch):
    _frames(rig)
    seen = drawn_ids(rig, monkeypatch)
    assert HEAD in seen and "device:room" in seen
    assert "device:scar-1" not in seen and "device:scar-2" not in seen


def test_the_outlets_are_drawn_and_the_lanes_cables_end_on_them(rig):
    st = _frames(rig)
    view = st["view"]
    outlets = [p.id for p in view.node(HEAD).ports]
    assert len(outlets) == 3 and all(pin in st["pin_xy"] for pin in outlets)
    assert not [p for p in st["pin_xy"] if p.startswith("out:lane@scar-")], "no lane pin is drawn"
    singles, bundles = st["wiring"][1]
    ends = {a for _c, a, _b in singles} | {b.src_port for b in bundles}
    assert set(outlets) <= ends


def test_the_chevron_unfolds_the_analyzers_and_folds_them_again_and_nothing_is_saved(rig, monkeypatch):
    st = _frames(rig)
    pre, show = rig.loaded_patch, rig.lib.install
    before = (dict(pre.layout), dict(show.layout), list(pre.groups or ()), pre.is_dirty())
    ui_graph.toggle_open(st, HEAD)
    st = _frames(rig)
    view = st["view"]
    assert view.cluster(HEAD).open and view.node(HEAD).ports == []
    seen = drawn_ids(rig, monkeypatch)
    assert {"device:scar-1", "device:scar-2", HEAD} <= set(seen)
    ui_graph.toggle_open(st, "device:scar-1")       # an analyzer is a node like any: expanded for its ports
    ui_graph.toggle_open(st, "device:scar-2")
    st = _frames(rig)
    lanes = [p for p in st["pin_xy"] if p.startswith("out:lane@scar-")]
    assert {"out:lane@scar-1:0", "out:lane@scar-1:2", "out:lane@scar-2:1"} <= set(lanes)
    assert len(view.node("device:scar-1").ports) > 1, "a port per band lane"
    ui_graph.toggle_open(st, HEAD)
    _frames(rig)
    assert not st["view"].cluster(HEAD).open
    assert "device:scar-1" not in drawn_ids(rig, monkeypatch)
    after = (dict(pre.layout), dict(show.layout), list(pre.groups or ()), pre.is_dirty())
    assert after[2:] == before[2:] and set(after[1]) <= set(before[1]) | {HEAD}, "no saved key"


def test_an_interface_with_no_cable_is_drawn_as_its_one_node_even_when_lost(rig, monkeypatch):
    for src, dst in ROUTES:
        rig.router.table.remove(next(b for b in rig.router.table.bindings
                                     if b.source == src and b.target == dst))
    face = next(d for d in rig.panel.devices if d.kind == "audio-in")
    face.io = None
    _frames(rig)
    assert HEAD in drawn_ids(rig, monkeypatch)
    view = ui_graph._state(rig.panel)["view"]
    assert view.node(HEAD).grey and not view.node(HEAD).idle and view.node(HEAD).ports == []


def test_the_expand_all_chip_unfolds_every_interface_and_collapse_all_folds_it_back(rig):
    st = _frames(rig)
    ui_graph.expand_all(st, st["view"], True)
    st = _frames(rig)
    assert st["view"].cluster(HEAD).open
    ui_graph.expand_all(st, st["view"], False)
    st = _frames(rig)
    assert not st["view"].cluster(HEAD).open


def test_a_position_saved_under_the_interface_id_is_where_it_is_drawn_folded_or_not(rig):
    show = rig.lib.install
    show.layout.update({HEAD: [120, 60], "device:scar-1": [400, 80]})
    st = _frames(rig, 5)
    assert tuple(st["applied"][HEAD]) == (120.0, 60.0)
    ui_graph.toggle_open(st, HEAD)
    st = _frames(rig, 5)
    assert tuple(st["applied"][HEAD]) == (120.0, 60.0)
    assert tuple(st["applied"]["device:scar-1"]) == (400.0, 80.0)
    assert show.layout["device:scar-1"] == [400, 80], "a folded analyzer's place is kept"
    ui_graph.toggle_open(st, HEAD)
    _frames(rig, 5)
    assert show.layout["device:scar-1"] == [400, 80]


def test_a_tidy_with_a_folded_interface_lays_it_out_and_undo_puts_the_positions_back(rig):
    st = _frames(rig)
    u = undo.Undo(rig.reg, rig.router.table, marks=Marks(rig.lib))
    undo.install(u)
    try:
        u.tick(1.0)
        u.tick(2.0)
        rig.lib.install.layout.update({HEAD: [7, 13], "device:room": [50, 60]})
        for _ in range(3):
            frame(rig.panel, "graph")
        said = ui_graph.tidy(rig.panel, st, st["view"])
        assert said != ui_graph.ALREADY_TIDY
        shows = rig.lib.install.layout
        assert HEAD not in shows and "device:room" not in shows
        for _ in range(3):
            frame(rig.panel, "graph")
        assert u.undo()
        shows = rig.lib.install.layout
        assert shows[HEAD] == [7, 13] and shows["device:room"] == [50, 60]
        assert u.redo()
        assert HEAD not in rig.lib.install.layout
        assert not st["view"].cluster(HEAD).open, "the fold is not an undo step"
    finally:
        undo.install(None)


def test_the_interface_node_can_be_selected(rig):
    _frames(rig)
    for _ in range(3):
        rig.panel.select_graph_node(HEAD)
        frame(rig.panel, "graph")
    assert rig.panel.graph_selected == HEAD


def test_selecting_a_folded_analyzer_unfolds_its_interface_and_selects_it(rig):
    st = _frames(rig)
    rig.panel.select_graph_node("device:scar-1")
    for _ in range(4):
        frame(rig.panel, "graph")
    assert st["view"].cluster(HEAD).open and rig.panel.graph_selected == "device:scar-1"


def test_the_picker_steps_through_the_analyzers_of_a_folded_interface(rig):
    # (the picker's ‹ › select `device:<id>` through `Panel.select_graph_node`)
    _frames(rig)
    for want in ("scar-1", "scar-2", "room", "scar-1"):
        rig.panel.select_graph_node(f"device:{want}")
        for _ in range(4):
            frame(rig.panel, "graph")
        assert rig.panel.graph_selected == f"device:{want}"


def test_folding_with_an_analyzer_selected_moves_the_selection_to_the_interface(rig):
    st = _frames(rig)
    rig.panel.select_graph_node("device:scar-1")
    for _ in range(4):
        frame(rig.panel, "graph")
    ui_graph.toggle_open(st, HEAD)
    for _ in range(4):
        frame(rig.panel, "graph")
    assert not st["view"].cluster(HEAD).open and rig.panel.graph_selected == HEAD


def test_expanding_a_device_that_is_no_interface_does_not_rebuild_the_view(rig):
    st = _frames(rig)
    view = st["view"]
    ui_graph.toggle_open(st, "device:room")
    ui_graph.toggle_open(st, "device:scar-1")
    _frames(rig, 2)
    assert st["view"] is view
    ui_graph.toggle_open(st, HEAD)
    _frames(rig, 2)
    assert st["view"] is not view and st["view"].cluster(HEAD).open
