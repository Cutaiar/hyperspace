"""Group, ungroup, rename, open/close and move a group: edits of the loaded patch's groups and
layout, one undo step each."""

from __future__ import annotations

import pytest
from support.graph_edit import panel_edit
from support.graph_groups import rig, state, watch  # noqa: F401
from support.ui_shell import answered
from support.ui_shell import rig as shell_rig  # noqa: F401

from hyperspace import graphview, ui_graph

MEMBERS = ["render:acid.1", "render:wobble.1"]


def landed(rig):  # noqa: F811
    """The page's edit over a loaded patch holding acid and wobble, undo watching."""
    e = panel_edit(rig.panel, step=False)
    for f in ("acid", "wobble"):
        assert e.add_node("effect", f) is None
    rig.lib.loaded_patch.save_as("base")
    return e, watch(rig)


def test_each_group_edit_is_one_undo_step_on_the_loaded_patch(rig):  # noqa: F811
    pre = rig.lib.loaded_patch
    _, u = landed(rig)
    clock = [10.0]

    def step(do, label):
        """`do` is one undo step named `label` that dirties the patch, undoes to the state
        before it and redoes to the state after."""
        clock[0] += 2
        u.tick(clock[0])
        was, n = state(rig), len(u.stack)
        got = answered(rig.panel, do())
        clock[0] += 2
        u.tick(clock[0])
        assert len(u.stack) == n + 1 and pre.is_dirty() and u.stack[-1].label == f"panel: {label}"
        now = state(rig)
        assert u.undo() and state(rig)[1:4] == was[1:4]     # layout, groups, section
        assert u.redo() and state(rig)[1:4] == now[1:4]
        return got

    pre.layout.update({"render:acid.1": [10, 20], "render:wobble.1": [30, 40]})
    gid = step(lambda: ui_graph.group_nodes(rig.panel, MEMBERS), "group 2 nodes")
    (entry,) = pre.groups
    assert entry["id"] == gid and entry["nodes"] == MEMBERS and entry["open"] is False
    assert ui_graph._state(rig.panel)["said"] == graphview.GROUPED.format(
        n=2, s="s", name=entry["name"])

    assert step(lambda: ui_graph.rename_group(rig.panel, gid, "duo"),
                f"rename {entry['name']} to duo") is None
    assert pre.groups[0]["name"] == "duo"
    assert answered(rig.panel, ui_graph.rename_group(rig.panel, gid, "  ")) == graphview.GROUP_NEEDS_NAME
    n = len(u.stack)
    assert answered(rig.panel, ui_graph.rename_group(rig.panel, gid, "duo")) is None
    u.tick(clock[0] + 2)
    assert len(u.stack) == n                                # the same name: no step

    assert step(lambda: ui_graph.set_open(rig.panel, gid, True), "open duo") is None
    assert pre.groups[0]["open"] is True
    n = len(u.stack)
    assert answered(rig.panel, ui_graph.set_open(rig.panel, gid, True)) is None
    u.tick(clock[0] + 2)
    assert len(u.stack) == n

    assert step(lambda: ui_graph.ungroup(rig.panel, gid), "ungroup duo") is None
    assert pre.groups == []
    assert answered(rig.panel, ui_graph.ungroup(rig.panel, gid)) == graphview.NO_GROUP.format(gid=gid)
    assert answered(rig.panel, ui_graph.rename_group(rig.panel, "group.9", "x")) == graphview.NO_GROUP.format(
        gid="group.9")


@pytest.mark.parametrize("node", [
    "render:output.all", "render:output.1", "device:pad", "device:analyzer",
    "seq", "render:nowhere", "group.1"], ids=str)
def test_a_group_refuses_render_kinds_devices_and_another_group(rig, node):  # noqa: F811
    pre = rig.lib.loaded_patch
    e, u = landed(rig)
    held, _ = e.group(MEMBERS, "pair")
    assert held["id"] == "group.1"
    was, steps = state(rig), len(u.stack)
    entry, said = e.group([node])
    assert entry is None and said[-1] == graphview.NOTHING_TO_GROUP
    (why,) = said[:-1]                                    # the refusal, in its own words
    assert why.endswith("left out") or "; left out" in why
    assert len(u.stack) == steps and state(rig) == was and pre.groups == [held]
