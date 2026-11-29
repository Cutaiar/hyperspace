"""Plan 40 T2 (P2, D4, D7) — the group node: groups in the loadable patch, folded
by default, open in place, Group and Ungroup.

A group is a region of the loaded patch (`loadable.GROUPS_KEY`: ``{"id":
"group.1", "name", "patch"?, "nodes": [canvas ids], "open"}``) drawn on
GRAPH as one node. Folded — the owner's one sanctioned exception to plan
36's no-hidden-edge rule (D4) — its members are not drawn and neither is a
cable with both ends inside; every cable with one end inside is drawn
re-ended at the group node. Open, everything is drawn as if there were no
group, in a titled region. The renderer never hears the word: a grouped
loadable patch's `graph.build_graph` has its ungrouped twin's `graph.signature`
(the goldens' half of the proof is `test_golden_frames.py`'s).

Headless, on the shell's rig (tests/test_ui_shell.py), the page drawn for
real on `imgui_node_editor`; the loadable patches' half on
`headless.make_app`. The grouped patches are written into scratch libraries."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from imgui_bundle import imgui
from imgui_bundle import imgui_node_editor as ed
from test_graphview import _in_editor
from test_ui_shell import frame
from test_ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture

from hyperspace import graph as G
from hyperspace import (
    graphmigrate,
    graphview,
    loadable,
    patches,
    ui_graph,
    undo,
)
from hyperspace.library import Marks
from hyperspace.outputs import Switches, View

NOITA_CORE = ["render:warp", "render:doublevision", "render:fractals"]
ENTRY = {"id": "group.1", "name": "noita core", "nodes": NOITA_CORE, "open": False}


@pytest.fixture()
def rig(shell_rig):  # noqa: F811
    return shell_rig


def count(view, folded=None) -> int:
    """How many cables the canvas draws, every node collapsed: one each for
    a single, each bundle's own."""
    singles, bundles = graphview.wiring(view, lambda nid: True, folded=folded)
    return len(singles) + sum(b.count for b in bundles)


def watch(rig):
    """The app's undo, with the library's marks, installed for the test."""
    u = undo.Undo(rig.reg, rig.router.table, marks=Marks(rig.lib))
    undo.install(u)
    u.tick(1.0)
    u.tick(2.0)
    return u


def main_run(doc: dict) -> tuple[str, ...]:
    """T1's main run (tests/test_patches.py): the effects wired one after
    another into All outputs' picture."""
    return G.run_back(G.read_graph(doc["graph"]), "output.all.image")


# ---------------------------------------------------------------- in the loadable patch (D7)

def test_the_schema_is_eight_and_the_key_absent_is_no_groups():
    """D7: 37B took no `/8`, so `groups` is `/8`; the ladder reads it; the
    one migration step is "the key is absent → no groups"."""
    assert loadable.GROUPS_SCHEMA == "hyperspace.preset/8" and 8 in loadable.VERSIONS
    assert loadable.GROUPS_KEY == "groups"
    assert graphmigrate.groups_of({"schema": loadable.WIRED_SCHEMA}) == []
    assert graphmigrate.groups_of({"groups": [ENTRY]}) == [ENTRY]
    assert graphmigrate.groups_of(None) == []


def test_one_rule_reads_a_group_number_for_the_load_and_for_group():
    """`graphmigrate.group_number` (a leaf both import) is the loadable patch's and
    GRAPH's: a group landed after `group.0` and a hand-edited `group.x`
    is `group.1`, after `group.7` is `group.8`."""
    gn = graphmigrate.group_number
    assert loadable.group_number is gn and not hasattr(graphview, "_group_n")
    assert [gn(x) for x in ("group.3", "group.0", "group.x", "mod.3", 3, None)] == [
        3, 0, 0, 0, 0, 0]
    e = graphview.Edit()
    e.loaded_patch = SimpleNamespace(groups=[{"id": "group.0"}, {"id": "group.x"}])
    assert e.land_group({"nodes": ["render:warp"]})["id"] == "group.1"
    assert e.loaded_patch.group_high == 1            # (row 563: the floor, seeded from held)
    e.loaded_patch = SimpleNamespace(groups=[{"id": "group.7"}])
    assert e.land_group({"nodes": ["render:acid"]})["id"] == "group.8"


# ---------------------------------------------------------------- the proof: the renderer learns nothing

def _views(n=2):
    return [View(Switches(), (64, 48)) for _ in range(n)]


def test_graph_and_render_never_hear_the_word():
    """graph.py and render.py name no group of the canvas's: a group is a
    fold on the canvas and a list in the file."""
    root = Path(__file__).resolve().parents[1] / "hyperspace"
    for name in ("graph.py", "render.py"):
        src = (root / name).read_text()
        assert "GROUPS_KEY" not in src and "VGroup" not in src and '"groups"' not in src, name


# ---------------------------------------------------------------- the model: folded, open (D4)


# ---------------------------------------------------------------- the verbs


def _moved(rig, st, nid, xy):
    _in_editor(rig, lambda: ed.set_node_position(ed.NodeId(ui_graph._id(st, "n:" + nid)),
                                                 imgui.ImVec2(*xy)))
    frame(rig.panel, "graph")


def test_the_last_member_leaving_takes_the_group():
    pre = SimpleNamespace(groups=[{"id": "group.1", "name": "one", "nodes": ["render:warp"],
                                   "open": True}], layout={})
    e = graphview.Edit()
    e.loaded_patch = pre
    assert e.leave_group("group.1", "render:warp", (10, 20)) is None
    assert pre.groups == [] and pre.layout == {"render:warp": [10, 20]}
    assert e.said == "warp left one, the last of it: the group is gone"


# ---------------------------------------------------------------- 2026-11-02 (G0, row 563): hygiene


# ---------------------------------------------------------------- the drawing


def test_one_selector_two_rules_the_save_and_the_canvas():
    """One classifier (T1's, factored; plan 50 split its rule in two): the
    save — `lift` and `Edit.save_patch` — reads `patches.select`; the canvas
    — `Edit.group`, the drawing, a load — `patches.groupable`; both are
    `patches._select`, and what the save refuses the canvas may hold."""
    import inspect
    assert "select(" in inspect.getsource(patches.lift)
    assert "patches.select(" in inspect.getsource(graphview.Edit.save_patch)
    assert "patches.groupable(" in inspect.getsource(graphview.Edit.group)
    assert "patches.groupable(" in inspect.getsource(graphview.attach_groups)
    assert "patches.crossing(" in inspect.getsource(graphview._boundary)
    spec = G.read_graph({"frame": "wired", "wires": [{"from": "scene", "to": "warp.image"},
                                                      {"from": "warp", "to": "output.all.image"}]})
    ids = ["render:scene", "render:warp", "render:output.all", "env.2"]
    canvas, said = patches.groupable(spec, None, ids)
    assert canvas.render == ("scene", "warp") and canvas.envs == (2,)
    assert said == [patches.WINDOW_WORDS.format(name="output.all")]
    saved, said = patches.select(spec, None, ids)
    assert saved.render == ("scene", "warp") and saved.envs == ()
    assert len(said) == 2


# ---------------------------------------------------------------- plan 40 T3: save, browse, spawn
#
# A group becomes a file (save as patch: that file, nothing else) and a
# file becomes a group in any loadable patch (spawn: through today's doors in load
# order, one undo step; the conflicts asked first — tests/test_ui_routing.py
# drives the sheet — and nothing attached by itself, D2). The patch is the
# spec's example, tests/fixtures/patches/acid-wash.json, put into the rig's
# scratch library.

ACID_WASH = Path(__file__).resolve().parent / "fixtures" / "patches" / "acid-wash.json"
ACID = ["render:acid", "render:delay", "render:wobble", "mod.1"]


def files(root: Path) -> dict[str, bytes]:
    """Every file under `root`, by its path: what a spawn may not change."""
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*"))
            if p.is_file()}


def wires(rig) -> list[tuple[str, str]]:
    return [(w.src, w.dst) for w in rig.lib.loaded_patch.graph.spec.wires]


def state(rig) -> tuple:
    """Everything a spawn may add, as it stands."""
    pre, table = rig.lib.loaded_patch, rig.router.table
    return (pre.signature(), dict(pre.layout), [dict(g) for g in pre.groups],
            pre.graph.spec.to_json(), [b.to_json() for b in table.bindings],
            table.modifiers_doc(rig.reg), table.macros_doc())


def spawned(rig, slug="acid-wash", at=(100.0, 50.0), keep=False, splice=None):
    """Spawn `slug` and answer the sheet: every row the patch's, or (`keep`)
    every row the loadable patch's."""
    from hyperspace import ui_routing
    assert ui_graph.spawn(rig.panel, slug, at, splice=splice) is None
    if ui_routing.sheet(rig.panel) is not None:
        if keep:
            ui_routing.keep_all(rig.panel)
        return ui_routing.settle_sheet(rig.panel, True)
    return None


BREATH = {"schema": "hyperspace.patch/1", "name": "breath", "note": "",
          "nodes": [{"kind": "effect", "file": "acid"}], "wires": [],
          "values": {"fx.acid.on": True, "lfo.1.rate": 0.3}, "modifiers": [],
          "routes": [{"source": "lfo:0", "target": "fx.acid.speed", "op": "push", "value": 0.2}],
          "desk": [],
          "macros": {"macro.3": {"label": "wash", "subs": [
              {"base": "fx.acid.speed", "from": 0.1, "to": 0.9}]}},
          "lfos": [1], "envs": [], "ports": [],
          "layout": {"render:acid": [0, 0], "lfo.1": [0, 200]}}


def test_a_source_conflict_the_table_refuses_leaves_the_hosts_rows_whole():
    """A one-owner source answered "the patch" whose row the referee refuses
    (`abs` is no op for a hand axis): the host's row on that source stays —
    the refusal is asked before any row moves — and the refusal is a note."""

    from hyperspace.routing import Binding, Bindings
    host = Binding("hand:right.y", "view.bright", "position")
    table = Bindings([host])
    row = {"source": "hand:right.y", "target": "fx.acid.speed", "op": "abs", "value": 0.5}
    c = patches.Conflict("source", "hand:right.y", "view.bright", "fx.acid.speed", row,
                         host.to_json())
    landing = SimpleNamespace(routes=[row], desk=[], conflicts=[c])
    e = graphview.Edit(table)
    notes: list[str] = []
    assert e._spawn_rows(landing, {0: graphview.PATCH_SIDE}, notes) == []
    assert table.bindings == [host]
    (note,) = notes
    assert note.startswith("hand:right.y → fx.acid.speed: 'abs' is not an op for a hand source")


def test_wire_as_saved_refuses_a_node_the_loadable_lacks():
    """A port whose `was` names a node the host does not have is refused,
    named, and nothing lands (pure, on the edit layer)."""
    spec = G.read_graph({"frame": "wired", "wires": [{"from": "shape", "to": "scene.geometry"}],
                         "nodes": [{"kind": "effect", "file": "acid"}]})
    entry = {"id": "group.1", "name": "g", "nodes": ["render:acid"],
             "ports": [{"id": "in", "type": "image", "to": "acid.image", "was": "tripcolour"}]}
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


