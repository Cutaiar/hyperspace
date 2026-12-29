"""A saved patch spawns onto the canvas as one undo step through the ordinary
doors; save as patch writes that one file."""

from __future__ import annotations

import inspect
import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest
from support.graph_edit import panel_edit
from support.graph_groups import save_as_patch, spawned, state, watch, wires
from support.patches import ACID_WASH
from support.ui_shell import answered, frame
from support.ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture

from hyperspace import graph as G
from hyperspace import graphview, patches, ui_graph, ui_routing
from hyperspace.library import PATCHES

# the factory frame's picture goes under the hands by this port
UNDER = "composite.8.under"


@pytest.fixture()
def rig(shell_rig):  # noqa: F811
    (shell_rig.lib.home / PATCHES).mkdir(exist_ok=True)
    shutil.copy(ACID_WASH, shell_rig.lib.home / PATCHES / "acid-wash.json")
    return shell_rig


def files(root: Path) -> dict[str, bytes]:
    """Every file under `root`, by its path."""
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*"))
            if p.is_file()}


def closed(u, t0: float = 10.0) -> int:
    """Tick `u` until what was pushed is a closed step; the stack's depth."""
    for k in range(3):
        u.tick(t0 + k)
    return len(u.stack)


def run_cable(rig):
    """The drawn cable `scene → composite.8.under`: the picture under the
    hands laid over it."""
    frame(rig.panel, "graph")
    view = ui_graph._state(rig.panel)["view"]
    return next(c for c in view.cables if getattr(c.ref, "dst", None) == UNDER)


def test_a_conflicting_spawn_or_splice_asks_once_and_keeps_the_hosts_rows(rig):
    panel, table = rig.panel, rig.router.table
    u = watch(rig)
    cable = run_cable(rig)
    before, depth = state(rig), closed(u)
    # the sheet asks first and lands nothing until it is answered
    assert answered(panel, ui_graph.spawn(panel, "acid-wash", (100.0, 50.0), splice=cable)) is None
    landing, _choices = ui_routing.sheet(panel)
    assert [(c.kind, c.control_or_source) for c in landing.conflicts] == [("desk", "cc:0:48")]
    assert state(rig) == before and closed(u, 20.0) == depth
    # keep all: the splice lands, the host's row on the control stays, one undo step
    ui_routing.keep_all(panel)
    assert answered(panel, ui_routing.settle_sheet(panel, True)) is None
    assert ("scene", "acid.1.slot.1.image") in wires(rig) and ("delay.1", UNDER) in wires(rig)
    assert ("scene", UNDER) not in wires(rig)
    desk = [(b.target) for b in table.bindings if b.source == "cc:0:48" and b.layer == "preset"]
    assert desk == ["shape.1.bright"]
    assert closed(u, 30.0) == depth + 1
    assert u.undo() and state(rig) == before
    # a source conflict the table refuses leaves the host's rows whole, a note said
    from hyperspace.routing import Binding, Bindings
    host = Binding("hand:right.y", "shape.1.bright", "position")
    held = Bindings([host])
    row = {"source": "hand:right.y", "target": "acid.1.speed", "op": "abs", "value": 0.5}
    c = patches.Conflict("source", "hand:right.y", "shape.1.bright", "acid.1.speed", row,
                         host.to_json())
    landing = SimpleNamespace(routes=[row], desk=[], conflicts=[c])
    e = graphview.Edit(held)
    notes: list[str] = []
    assert e._spawn_rows(landing, {0: graphview.PATCH_SIDE}, notes) == []
    assert held.bindings == [host]
    (note,) = notes
    assert note.startswith("hand:right.y → acid.1.speed: 'abs' is not an op for a hand source")
    # a patch with two inlets is refused: nothing lands, no sheet
    two = json.loads(ACID_WASH.read_text())
    two["name"] = "two in"
    two["ports"] = [*two["ports"],
                    {"id": "in2", "type": "image", "to": "wobble.1.slot.1.image", "was": "scene"}]
    (rig.lib.home / PATCHES / "two-in.json").write_text(json.dumps(two))
    why = answered(panel, ui_graph.spawn(panel, "two-in", (1.0, 2.0), splice=cable))
    assert why == graphview.SPLICE_ONE.format(name="two in", i=2, si="s", o=1, so="")
    assert ui_routing.sheet(panel) is None and state(rig) == before


def test_wire_as_saved_wires_only_free_ports(rig):
    panel = rig.panel
    u = watch(rig)
    frame(panel, "graph")
    assert spawned(rig, keep=True) is None
    frame(panel, "graph")                       # the chip as the page drew it
    gid = rig.lib.loaded_patch.groups[0]["id"]
    depth = closed(u)
    # the free inlet is wired, the taken outlet refused, in one undo step
    assert answered(panel, ui_graph.wire_as_saved(panel, gid)) == "output.all.image is taken"
    assert ("scene", "acid.1.slot.1.image") in wires(rig)
    assert ("delay.1", "output.all.image") not in wires(rig)
    assert closed(u, 20.0) == depth + 1
    # the port freed, it wires
    assert panel_edit(panel, step=False).unwire("composite.9", "output.all.image") is None
    frame(panel, "graph")
    assert answered(panel, ui_graph.wire_as_saved(panel, gid)) is None
    assert ("delay.1", "output.all.image") in wires(rig)
    # a port naming a node the loadable patch lacks is refused, and nothing lands
    spec = G.read_graph({"frame": "wired", "wires": [{"from": "shape.1", "to": "scene.geometry"}],
                         "nodes": [{"kind": "effect", "file": "acid"}]})
    entry = {"id": "group.1", "name": "g", "nodes": ["render:acid.1"],
             "ports": [{"id": "in", "type": "image", "to": "acid.1.slot.1.image", "was": "tripcolour"}]}
    assert graphview.open_ports(spec, entry) == [entry["ports"][0]]

    class GS:
        def __init__(self):
            self.spec = spec

        def files(self):
            return None

        def land(self, *a):
            raise AssertionError("nothing lands")

    def no_step(label):
        raise AssertionError("no undo step")

    e = graphview.Edit(graph=GS(), push=no_step)
    e.loaded_patch = type("P", (), {"groups": [entry], "layout": {}})()
    assert e.wire_as_saved("group.1") == "no node tripcolour"


def test_save_as_patch_writes_its_own_file_only(rig):
    panel, home = rig.panel, rig.lib.home
    frame(panel, "graph")
    assert spawned(rig, keep=True) is None
    frame(panel, "graph")
    pre = rig.lib.loaded_patch
    gid = pre.groups[0]["id"]
    # one new file, and nothing else changed
    before = files(home)
    assert save_as_patch(panel, gid, "my wash") is None
    after = files(home)
    assert {k for k in after if before.get(k) != after[k]} == {"patches/my-wash.json"}
    assert set(before) <= set(after) and pre.groups[0]["patch"] == "my-wash"
    # an update writes the same text, its form filled from the patch's own name and note
    assert save_as_patch(panel, gid, "my wash", "soft") is None
    ui_graph.open_patch_form(panel, SimpleNamespace(id=gid, name="the group", patch="my-wash"),
                             update=True)
    assert ui_graph._state(panel)["patch_form"] == [gid, "my wash", "soft"]
    assert save_as_patch(panel, gid, "my wash") is None
    after = files(home)
    assert save_as_patch(panel, gid, "my wash") is None
    assert files(home) == after
    # another patch of that name is never replaced
    shutil.copy(ACID_WASH, home / PATCHES / "other.json")
    held = files(home)
    assert save_as_patch(panel, gid, "other") == graphview.PATCH_EXISTS.format(
        name="other")
    assert files(home) == held
    # a group the canvas may hold but a patch cannot (a hands guide without its hands) is
    # refused, no file written
    assert answered(panel, ui_graph.group_nodes(panel, ["render:hands.1.guide"])) is not None
    hands = pre.groups[-1]["id"]
    why = save_as_patch(panel, hands, "hands thing")
    assert why is not None and why.startswith(f"{pre.groups[-1]['name']} not saved as a patch")
    assert files(home) == held
    # one classifier, two rules: the save reads `patches.select`, the canvas `patches.groupable`
    assert "select(" in inspect.getsource(patches.lift)
    assert "patches.select(" in inspect.getsource(graphview.Edit.save_patch)
    assert "patches.groupable(" in inspect.getsource(graphview.Edit.group)
    assert "patches.groupable(" in inspect.getsource(graphview.attach_groups)
    assert "patches.crossing(" in inspect.getsource(graphview._boundary)
    spec = G.read_graph({"frame": "wired", "wires": [{"from": "scene", "to": "warp.1.slot.1.image"},
                                                      {"from": "warp.1.slot.1", "to": "output.all.image"}]})
    ids = ["render:scene", "render:warp.1", "render:output.all", "env.2"]
    canvas, said = patches.groupable(spec, None, ids)
    assert canvas.render == ("scene", "warp.1") and canvas.envs == (2,)
    assert said == [patches.WINDOW_WORDS.format(name="output.all")]
    saved, said = patches.select(spec, None, ids)
    assert saved.render == ("scene", "warp.1") and saved.envs == ()
    assert len(said) == 2


def test_a_picture_cables_insert_menu_opens_the_patch_picker_on_that_cable(rig):
    from hyperspace import ui_menu
    from hyperspace import ui_patch_picker as pick
    cable = run_cable(rig)
    m = ui_menu.Menu("graph.cable")
    ui_graph._cable_menu(rig.panel, ui_graph._state(rig.panel)["view"], cable, (10.0, 20.0), m)
    insert = next(r for r in m.rows if r.label == "insert")
    row = next(r for r in insert.rows if r.id == "graph.insert.patches")
    m.pick(row.id)
    st = ui_graph._state(rig.panel)
    assert pick.state(st)["cable"] == cable.id and pick.state(st)["at"] == (10.0, 20.0)
    frame(rig.panel, "graph")
    assert pick.state(st).get("up")
