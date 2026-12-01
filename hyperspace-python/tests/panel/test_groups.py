"""Group, ungroup, rename, open/close and move a group: edits of the loaded patch's groups and
layout, one undo step each."""

from __future__ import annotations

import pytest
from support.graph_groups import rig, state, watch  # noqa: F401
from support.ui_shell import rig as shell_rig  # noqa: F401

from hyperspace import graphview, ui_graph

MEMBERS = ["render:acid", "render:wobble"]


def landed(rig):  # noqa: F811
    """The page's edit over a loaded patch holding acid and wobble, undo watching."""
    e = ui_graph.group_edit(rig.panel)
    for f in ("acid", "wobble"):
        assert e.add_node("effect", f) is None
    rig.lib.loaded_patch.save_as("base")
    return e, watch(rig)


def test_each_group_edit_is_one_undo_step_on_the_loaded_patch(rig):  # noqa: F811
    pre = rig.lib.loaded_patch
    e, u = landed(rig)
    clock = [10.0]

    def step(do):
        """`do` is one undo step that dirties the patch, undoes to the state before it and
        redoes to the state after."""
        clock[0] += 2
        u.tick(clock[0])
        was, n = state(rig), len(u.stack)
        assert do() is None
        clock[0] += 2
        u.tick(clock[0])
        assert len(u.stack) == n + 1 and pre.is_dirty()
        now = state(rig)
        assert u.undo() and state(rig)[1:4] == was[1:4]     # layout, groups, section
        assert u.redo() and state(rig)[1:4] == now[1:4]

    pre.layout.update({"render:acid": [10, 20], "render:wobble": [30, 40]})
    made = []
    step(lambda: made.append(e.group(MEMBERS, "pair")))
    (entry, said), = made
    assert said == [] and entry["nodes"] == MEMBERS and entry["open"] is False
    assert pre.groups == [entry] and e.said == graphview.GROUPED.format(n=2, s="s", name="pair")
    gid = entry["id"]

    step(lambda: e.rename_group(gid, "duo"))
    assert pre.groups[0]["name"] == "duo"
    assert e.rename_group(gid, "  ") == graphview.GROUP_NEEDS_NAME
    n = len(u.stack)
    assert e.rename_group(gid, "duo") is None and len(u.stack) == n     # the same name: no step

    step(lambda: e.set_open(gid, True))
    assert pre.groups[0]["open"] is True
    n = len(u.stack)
    assert e.set_open(gid, True) is None and len(u.stack) == n

    where = {"render:acid": (10, 20), "render:wobble": (30, 40)}
    step(lambda: e.move_group(gid, (5, 7), where))
    assert pre.layout["render:acid"] == [15, 27] and pre.layout["render:wobble"] == [35, 47]
    n = len(u.stack)
    assert e.move_group(gid, (0, 0), where) is None and len(u.stack) == n

    step(lambda: e.ungroup(gid))
    assert pre.groups == []
    assert e.ungroup(gid) == graphview.NO_GROUP.format(gid=gid)
    assert e.rename_group("group.9", "x") == graphview.NO_GROUP.format(gid="group.9")


@pytest.mark.parametrize("node", [
    "render:output.all", "render:output.1", "render:channel.a", "device:pad", graphview.ANALYZER,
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
