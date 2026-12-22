"""Group, ungroup, open, fold and drag edit the patch's groups as one undo
step; membership stays right on every road."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from imgui_bundle import imgui
from support.graphview import _in_editor
from support.ui_shell import answered, frame, graph_menus, landed
from support.ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture

from hyperspace import graph as G
from hyperspace import graphview, ui_graph

from ._5 import (
    FRAME0,
    cable_mid,
    centre_on,
    drag_rig,
    drag_to,
    free_node_rig,
    node_box,
    wires_of,
    zoom_out,
)
from ._6 import box_select, centre_node, escape, left_click, right_click


@pytest.fixture()
def rig(shell_rig):  # noqa: F811
    return shell_rig


@pytest.mark.slow
def test_a_group_made_taken_apart_and_remade_by_the_mouse(rig, monkeypatch):
    pairs = (*FRAME0, ("scene", "acid.1.slot.1.image"), ("acid.1.slot.1", "wobble.1.slot.1.image"),
             ("wobble.1.slot.1", "output.all.image"))
    places = {"render:shape.1": [-800, 0], "render:scene": [0, 0],
              "render:acid.1": [320, 0], "render:wobble.1": [640, 0], "render:output.all": [960, 0],
              "render:hands.1": [-800, 900], "render:camera.1": [-800, -900]}   # (out of the box)
    _gs, probe = drag_rig(rig, monkeypatch, *pairs, layout=places, effects=("acid.1", "wobble.1"),
                          on=("acid.1", "wobble.1"))
    st, pre = ui_graph._state(rig.panel), rig.lib.loaded_patch
    assert pre.groups == []
    centre_on(rig, probe, (600.0, 90.0))      # (the page pans by moving the nodes:
    (ax, ay), (aw, ah) = node_box(rig, "render:acid.1")        # read them after)
    (wx, wy), (ww, wh) = node_box(rig, "render:wobble.1")
    # 1. box-select the two, group them from the menu
    box_select(rig, probe, (ax - 30, ay - 80), (wx + ww + 30, max(ay + ah, wy + wh) + 80))
    _in_editor(rig, lambda: st.__setitem__("menu_sel", ui_graph.selected_ids(st)))
    assert sorted(st["menu_sel"]) == ["render:acid.1", "render:wobble.1"]
    picked = graph_menus(monkeypatch, pick="group ")
    right_click(rig, probe, "render:acid.1")
    assert "group 2 nodes" in picked, picked
    assert [(g["id"], sorted(g["nodes"]), g["open"]) for g in pre.groups] == [
        ("group.1", ["render:acid.1", "render:wobble.1"], False)]
    escape(rig)
    frame(rig.panel)
    assert st["view"].group("group.1") is not None and "render:acid.1" in st["hide"]
    # 2. open it from its menu (which offers open and ungroup), drag one member out, then
    # the other
    picked.clear()
    picked.pick = "open"
    right_click(rig, probe, "group.1")
    assert "open" in picked and "ungroup" in picked, picked
    assert pre.groups[0]["open"] is True
    escape(rig)
    frame(rig.panel)
    frame(rig.panel)
    (wx, wy), (ww, wh) = node_box(rig, "render:wobble.1")
    drag_to(rig, probe, "render:wobble.1", (wx + ww / 2, wy + wh / 2 + 420))
    frame(rig.panel)
    assert pre.groups[0]["nodes"] == ["render:acid.1"], pre.groups
    assert st["said"] == "wobble.1 left group 1"
    (ax, ay), (aw, ah) = node_box(rig, "render:acid.1")
    drag_to(rig, probe, "render:acid.1", (ax + aw / 2, ay + ah / 2 - 420))
    frame(rig.panel)
    assert pre.groups == []                                 # ungrouped, by the mouse
    assert st["said"] == "acid.1 left group 1, the last of it: the group is gone"
    assert wires_of(rig.lib) == set(pairs)                 # the graph is untouched
    # 3. regrouped, by another box (the two are 840 units apart now: zoomed
    # out so one box on screen holds both): the next number, never the old
    zoom_out(rig, probe, 6)
    (ax, ay), (aw, ah) = node_box(rig, "render:acid.1")
    (wx, wy), (ww, wh) = node_box(rig, "render:wobble.1")
    centre_on(rig, probe, ((ax + wx + ww) / 2, (ay + wy + wh) / 2))
    (ax, ay), (aw, ah) = node_box(rig, "render:acid.1")
    (wx, wy), (ww, wh) = node_box(rig, "render:wobble.1")
    box_select(rig, probe, (min(ax, wx) - 30, min(ay, wy) - 60),
               (max(ax + aw, wx + ww) + 30, max(ay + ah, wy + wh) + 60))
    _in_editor(rig, lambda: st.__setitem__("menu_sel", ui_graph.selected_ids(st)))
    assert sorted(st["menu_sel"]) == ["render:acid.1", "render:wobble.1"]
    picked.clear()
    picked.pick = "group "
    right_click(rig, probe, "render:wobble.1")
    assert "group 2 nodes" in picked, picked
    assert [g["id"] for g in pre.groups] == ["group.2"]
    escape(rig)
    frame(rig.panel)
    # 4. open it, click a member, Delete: out of the list once the drop lands
    assert answered(rig.panel, ui_graph.set_open(rig.panel, "group.2", True)) is None
    frame(rig.panel)
    frame(rig.panel)
    centre_node(rig, probe, "render:wobble.1")
    left_click(rig, probe, "render:wobble.1")
    io = imgui.get_io()
    io.add_key_event(imgui.Key.delete, True)
    frame(rig.panel)                    # the key queues the selection for the editor…
    frame(rig.panel)                    # …whose query on this frame asks the node's drop…
    io.add_key_event(imgui.Key.delete, False)
    landed(rig.panel)                   # …which lands in the next slot
    assert pre.groups == [{"id": "group.2", "name": "group 2", "nodes": ["render:acid.1"],
                           "open": True}], (pre.groups, st["note"], st["said"])
    assert "wobble.1" not in {w.src for w in pre.graph.spec.wires}
    frame(rig.panel)
    assert pre.groups[0]["nodes"] == ["render:acid.1"]


def test_a_member_leaves_its_group_by_a_drag_out_and_the_last_takes_the_group(rig, monkeypatch):
    # one member, then two at once, each one undo step, the rest staying
    pushed: list[str] = []
    pre = SimpleNamespace(groups=[{"id": "group.1", "name": "four", "open": True,
                                   "nodes": ["render:warp.1", "render:acid.1", "render:wobble.1",
                                             "render:delay.1"]}], layout={})
    e = graphview.Edit(push=pushed.append)
    e.loaded_patch = pre
    assert e.leave_group("group.1", "render:warp.1") is None
    assert pre.groups[0]["nodes"] == ["render:acid.1", "render:wobble.1", "render:delay.1"]
    assert pre.layout == {}                       # where it went is the panel's own
    assert pushed == ["render:warp.1 leaves four"] and e.said == "warp.1 left four"
    assert e.leave_groups([("group.1", "render:acid.1"), ("group.1", "render:wobble.1")]) is None
    assert pre.groups[0]["nodes"] == ["render:delay.1"]
    assert len(pushed) == 2 and pushed[1] == "2 nodes leave four"
    assert e.said == "acid.1, wobble.1 left four"
    # a nudge that keeps the node inside, touching or overlapping its region, keeps it
    area = (0.0, 0.0, 300.0, 200.0)
    assert not graphview.leaves(area, (10.0, 10.0, 100.0, 60.0))
    assert not graphview.leaves(area, (300.0, 10.0, 400.0, 60.0))
    assert graphview.leaves(area, (301.0, 10.0, 400.0, 60.0))
    assert graphview.leaves(area, (10.0, 201.0, 100.0, 260.0))
    # the last member leaving takes the group
    pre = SimpleNamespace(groups=[{"id": "group.1", "name": "one", "nodes": ["render:warp.1"],
                                   "open": True}], layout={})
    e = graphview.Edit()
    e.loaded_patch = pre
    assert e.leave_group("group.1", "render:warp.1") is None
    assert pre.groups == []
    assert e.said == "warp.1 left one, the last of it: the group is gone"
    # a member dropped out of its region onto a cable leaves the group and is spliced
    gs, probe = free_node_rig(rig, monkeypatch, {"kind": "effect", "file": "wobble",
                                                 "instance": 2}, "render:wobble.2")
    st = ui_graph._state(rig.panel)
    assert answered(rig.panel, ui_graph.group_nodes(rig.panel, ["render:wobble.2"])) is not None
    for _ in range(3):
        frame(rig.panel)
    g = st["view"].groups[0]
    answered(rig.panel, ui_graph.set_open(rig.panel, g.id, True))
    for _ in range(4):
        frame(rig.panel)
    c, mid = cable_mid(rig, "rin:output.all/image")
    centre_on(rig, probe, (mid[0], mid[1] + 150))
    c, mid = cable_mid(rig, "rin:output.all/image")
    pressed, lit = drag_to(rig, probe, "render:wobble.2", mid)
    assert pressed[0] == "render:wobble.2" and lit["best"] == c.id
    assert G.run_back(gs.spec, "output.all.image") == ("wobble.2.slot.1",)
    assert not st["view"].groups or all(
        "render:wobble.2" not in [m.id for m in x.members] for x in st["view"].groups)


def test_a_group_opens_where_its_node_was_and_the_canvas_makes_room(rig, monkeypatch):
    pairs = (*FRAME0, ("scene", "acid.1.slot.1.image"), ("acid.1.slot.1", "wobble.1.slot.1.image"),
             ("wobble.1.slot.1", "output.all.image"))
    places = {"render:shape.1": [-800, 0], "render:scene": [0, 0],
              "render:acid.1": [320, 0], "render:wobble.1": [1600, 700],
              "render:output.all": [640, 0],
              "render:hands.1": [-800, 900], "render:camera.1": [-800, -900]}
    drag_rig(rig, monkeypatch, *pairs, layout=places, effects=("acid.1", "wobble.1"),
             on=("acid.1", "wobble.1"))
    st = ui_graph._state(rig.panel)
    gid = answered(rig.panel, ui_graph.group_nodes(rig.panel, ["render:acid.1", "render:wobble.1"]))
    for _ in range(3):
        frame(rig.panel)
    (gx, gy), _size = node_box(rig, gid)
    (ox, oy), _size = node_box(rig, "render:output.all")
    assert answered(rig.panel, ui_graph.set_open(rig.panel, gid, True)) is None
    for _ in range(4):
        frame(rig.panel)
    x0, y0, x1, _y1 = st["regions"][gid]
    assert (x0, y0) == (gx, gy)                       # its region's corner: its node's
    (ax, _ay), _size = node_box(rig, "render:acid.1")
    (wx, _wy), (ww, _wh) = node_box(rig, "render:wobble.1")
    assert wx == ax + graphview.COL_W and x1 == wx + ww + graphview.GAP    # strewn: laid again
    (nx, ny), _size = node_box(rig, "render:output.all")
    assert nx > x1 and ny == oy                       # what came after it: past its edge
    assert answered(rig.panel, ui_graph.set_open(rig.panel, gid, False)) is None
    for _ in range(4):
        frame(rig.panel)
    assert node_box(rig, gid)[0] == (gx, gy)
    assert node_box(rig, "render:output.all")[0] == (ox, oy)
