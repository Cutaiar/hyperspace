"""Spawning a saved patch onto the canvas, its host ports, the take-over chip beside wire as
saved, and saving a group as a patch."""

from __future__ import annotations

import json
from pathlib import Path

from support.graph_edit import panel_edit
from support.graph_groups import rig, save_as_patch, spawned, state, watch, wires  # noqa: F401
from support.patches import example
from support.ui_shell import answered, frame
from support.ui_shell import rig as shell_rig  # noqa: F401
from support.wire import heard

from hyperspace import graph as G
from hyperspace import graphview, ui_client, ui_graph
from hyperspace.fx import FxState

GID = "group.1"


class Section:
    """The `gs` an `Edit` lands through, with no rig: for hosts no loadable patch has."""

    def __init__(self, doc):
        self.spec = G.read_graph(doc)
        self.landed = 0

    def files(self):
        return None

    def land(self, spec, _doc):
        self.spec = spec
        self.landed += 1


def on_section(doc, *ports, nodes=("render:warp.1",)):
    """An `Edit` over section `doc` with one group holding `ports`."""
    gs = Section({"frame": "wired", **doc})
    pushed = []
    e = graphview.Edit(graph=gs, push=pushed.append)
    entry = {"id": GID, "name": "g", "nodes": list(nodes), "ports": list(ports)}
    e.loaded_patch = type("P", (), {"groups": [entry], "layout": {}})()
    return e, gs, pushed


def into(gs, port) -> list[str]:
    return [w.src for w in gs.spec.all_wires() if w.dst == port]


OUT = {"id": "out", "type": "image", "from": "warp.1.slot.1", "was": "output.all.image"}
EFFECTS = [{"kind": "effect", "file": "warp"}, {"kind": "effect", "file": "acid"}]


def test_a_take_over_press_cuts_only_taken_ports_and_says_each_cut():
    # two cuts are one press, and both said
    doc = {"nodes": [*EFFECTS, {"kind": "effect", "file": "wobble"},
                     {"kind": "effect", "file": "hueturn"}],
           "wires": [{"from": "wobble.1.slot.1", "to": "output.all.image"},
                     {"from": "hueturn.1.slot.1", "to": "output.1.image"}]}
    e, gs, pushed = on_section(
        doc, OUT, {"id": "out.2", "type": "image", "from": "acid.1.slot.1", "was": "output.1.image"},
        nodes=("render:warp.1", "render:acid.1"))
    plan = e.take_over_of(GID)
    assert plan.words == ("wobble 1 → All outputs", "hueturn 1 → Output 1")
    assert e.wire_taking_over(plan) is None
    assert len(pushed) == 1 and gs.landed == 1
    assert into(gs, "output.all.image") == ["warp.1.slot.1"] and into(gs, "output.1.image") == ["acid.1.slot.1"]
    assert "cut wobble 1 → All outputs, hueturn 1 → Output 1" in e.said

    # a source a cut mentions last keeps its entry
    e, gs, _ = on_section({"nodes": EFFECTS, "wires": [{"from": "acid.1.slot.1", "to": "output.all.image"}]},
                          OUT)
    assert e.wire_taking_over(e.take_over_of(GID)) is None
    assert into(gs, "output.all.image") == ["warp.1.slot.1"]
    assert "acid.1" in graphview.frame_names(gs.spec)

    # two outlets on one taken port cut one cable and the second is refused
    doc = {"nodes": EFFECTS + [{"kind": "effect", "file": "hueturn"}],
           "wires": [{"from": "hueturn.1.slot.1", "to": "output.all.image"}]}
    e, gs, _ = on_section(doc, OUT, {"id": "out.2", "type": "image", "from": "acid.1.slot.1",
                                     "was": "output.all.image"},
                          nodes=("render:warp.1", "render:acid.1"))
    plan = e.take_over_of(GID)
    assert plan.cuts == (("hueturn.1.slot.1", "output.all.image"),)
    assert plan.refused == ("output.all.image is taken",)
    assert e.wire_taking_over(plan) == "output.all.image is taken"
    assert into(gs, "output.all.image") == ["warp.1.slot.1"]

    # a pin refused for another reason stays refused beside a take-over
    no_node = {"id": "out.2", "type": "image", "from": "acid.1.slot.1", "was": "tripcolour.1.slot.1.image"}
    e, gs, pushed = on_section(
        {"nodes": [*EFFECTS, {"kind": "effect", "file": "hueturn"}],
         "wires": [{"from": "hueturn.1.slot.1", "to": "output.all.image"}]},
        OUT, no_node, nodes=("render:warp.1", "render:acid.1"))
    plan = e.take_over_of(GID)
    assert plan.refused == ("no node tripcolour.1",)
    assert e.wire_taking_over(plan) == "no node tripcolour.1"
    assert into(gs, "output.all.image") == ["warp.1.slot.1"] and len(pushed) == 1

    # a member feeding another port leaves its other pin open; the plain chip cuts nothing
    two = ({"id": "out", "type": "image", "from": "warp.1.slot.1", "was": "output.1.image"},
           {"id": "out.2", "type": "image", "from": "warp.1.slot.1", "was": "output.all.image"})
    e, gs, _ = on_section({"nodes": EFFECTS, "wires": [{"from": "acid.1.slot.1", "to": "output.all.image"}]},
                          *two)
    assert e.wire_as_saved(GID) == "output.all.image is taken"
    assert into(gs, "output.1.image") == ["warp.1.slot.1"]
    assert into(gs, "output.all.image") == ["acid.1.slot.1"]           # never cut
    entry = e.loaded_patch.groups[0]
    assert [p["id"] for p in graphview.open_ports(gs.spec, entry)] == ["out.2"]
    plan = e.take_over_of(GID)
    assert plan.cuts == (("acid.1.slot.1", "output.all.image"),)
    assert e.wire_taking_over(plan) is None
    assert into(gs, "output.all.image") == ["warp.1.slot.1"]
    assert graphview.open_ports(gs.spec, entry) == []


def test_the_plain_press_never_cuts():
    # whatever feeds the taken port
    for src in ("acid.1.slot.1", "scene"):
        e, gs, pushed = on_section(
            {"nodes": EFFECTS, "wires": [{"from": src, "to": "output.all.image"}]}, OUT)
        assert e.wire_as_saved(GID) == "output.all.image is taken"
        assert into(gs, "output.all.image") == [src] and not pushed and gs.landed == 0

    # no chip with nothing taken or nothing open; a free port lands as one step
    free = {**OUT, "was": "output.1.image"}
    e, gs, pushed = on_section({"nodes": EFFECTS}, free)
    assert e.take_over_of(GID) is None                # the port is free: the plain chip's
    assert e.wire_as_saved(GID) is None and pushed == ["wire g as saved"]
    assert into(gs, "output.1.image") == ["warp.1.slot.1"]
    assert e.take_over_of(GID) is None                # no pin open
    assert e.take_over_of("group.9") is None

    # no chip for a pin refused for another reason
    port = {"id": "out", "type": "image", "from": "warp.1.slot.1", "was": "tripcolour.1.slot.1.image"}
    e, _, pushed = on_section({"nodes": EFFECTS}, port)
    assert e.take_over_of(GID) is None
    assert e.wire_as_saved(GID) == "no node tripcolour.1" and not pushed

    # the meta bus cable is not a cut: a window's port it feeds is free as ever
    port = {"id": "out", "type": "image", "from": "warp.1.slot.1", "was": "output.1.image"}
    e, _, _ = on_section({"nodes": EFFECTS, "wires": [{"from": "acid.1.slot.1", "to": "output.all.image"}]},
                         port)
    assert e.take_over_of(GID) is None


def test_scene_geometry_takes_several_wires_and_offers_no_take_over():
    doc = {"nodes": [*EFFECTS, {"kind": "shape"}, {"kind": "hands", "instance": 2}],
           "wires": [{"from": "hands.2", "to": "scene.geometry"},
                     {"from": "scene", "to": "output.all.image"}]}
    inlet = {"id": "in", "type": "geometry", "to": "scene.geometry", "was": "shape.1",
             "before": "hands.2"}
    e, gs, _ = on_section(doc, inlet, OUT)
    plan = e.take_over_of(GID)
    assert plan.cuts == (("scene", "output.all.image"),)      # never the geometry's
    assert e.wire_taking_over(plan) is None
    assert into(gs, "scene.geometry") == ["shape.1", "hands.2"]
    assert into(gs, "output.all.image") == ["warp.1.slot.1"]

    # an outlet into scene.geometry is the plain chip's
    port = {"id": "out", "type": "geometry", "from": "hands.2", "was": "scene.geometry"}
    doc = {"nodes": [*EFFECTS, {"kind": "hands", "instance": 2}],
           "wires": [{"from": "shape.1", "to": "scene.geometry"},
                     {"from": "scene", "to": "output.all.image"}]}
    e, gs, _ = on_section(doc, port, nodes=("render:hands.2",))
    assert e.take_over_of(GID) is None
    assert e.wire_as_saved(GID) is None
    assert sorted(into(gs, "scene.geometry")) == ["hands.2", "shape.1"]


def test_a_cut_the_read_would_refuse_or_a_stale_plan_lands_nothing():
    # taking `acid.image` for warp closes a loop with the hand's warp's feed: no chip,
    # the plain chip's "taken" stands
    doc = {"nodes": EFFECTS, "wires": [{"from": "shape.1", "to": "scene.geometry"},
                                       {"from": "scene", "to": "acid.1.slot.1.image"},
                                       {"from": "acid.1.slot.1", "to": "warp.1.slot.1.image"}]}
    port = {"id": "out", "type": "image", "from": "warp.1.slot.1", "was": "acid.1.slot.1.image"}
    e, _, pushed = on_section(doc, port)
    assert e.take_over_of(GID) is None
    assert e.wire_as_saved(GID) == "acid.1.slot.1.image is taken" and not pushed

    # a press once the plan is gone refuses
    e, gs, pushed = on_section({"nodes": EFFECTS,
                                "wires": [{"from": "acid.1.slot.1", "to": "output.all.image"}]}, OUT)
    plan = e.take_over_of(GID)
    e.loaded_patch.groups[0]["ports"] = []
    assert e.wire_taking_over(plan) == graphview.TAKE_OVER_STALE.format(name="g")
    assert not pushed and gs.landed == 0


def test_a_saved_groups_stack_inlet_stays_open_and_lists():
    # a group saved with Read but not its delay keeps the stack inlet, so the spawned
    # group's pin and Wire as saved can reconnect it
    spec = G.read_graph({"frame": "wired", "nodes": [{"kind": "effect", "file": "read"}],
                         "wires": [{"from": "read.1.slot.1", "to": "output.1.image"}]},
                        effects=set(FxState().specs))
    entry = {"id": "group.1", "name": "g", "nodes": ["render:read.1"],
             "ports": [{"id": "in", "type": "stack", "to": "read.1.slot.1.stack", "was": "delay"}]}
    assert graphview.open_ports(spec, entry) == [entry["ports"][0]]

    # a patch saved with a stack inlet is listed with words for it, never a KeyError
    doc = {"ports": [{"id": "in", "type": "stack", "to": "read.1.slot.1.stack", "was": "delay"},
                     {"id": "out", "type": "image", "from": "read.1.slot.1"}]}
    assert "in: stack" in graphview.patch_words(doc)


def _files(home) -> dict[str, bytes]:
    return {str(p): p.read_bytes() for p in Path(home).rglob("*") if p.is_file()}


def test_spawning_a_patch_is_one_undo_step_and_writes_no_file(rig):  # noqa: F811
    pre = rig.lib.loaded_patch
    doc = example()
    doc["ports"] = [*doc["ports"], {"id": "out.2", "type": "image", "from": "delay.1",
                                    "was": "output.1.image"}]
    rig.lib.save_patch(doc)
    pre.save_as("base")
    assert not pre.is_dirty()
    u = watch(rig)
    before, files = state(rig), _files(rig.lib.home)
    steps = len(u.stack)

    assert spawned(rig) is None
    assert len(u.stack) == steps + 1                          # one step, whole
    assert pre.is_dirty()                                     # the patch's dot lights
    assert _files(rig.lib.home) == files                      # no file written or touched
    entry = pre.groups[0]
    assert entry["patch"] == "acid-wash" and set(entry["nodes"]) >= {"render:acid.1", "render:delay.1"}
    # the host ports land as open pins: nothing wired to the host by itself
    assert ("scene", "acid.1.slot.1.image") not in wires(rig)
    assert not [w for w in wires(rig) if w[1] in ("output.1.image",)]
    assert [p["id"] for p in graphview.open_ports(pre.graph.spec, entry)] == ["in", "out", "out.2"]

    # wire as saved lands only the free ports; the taken one stays a pin
    e = panel_edit(rig.panel, step=False)
    assert e.wire_as_saved(entry["id"]) == "output.all.image is taken"
    assert ("scene", "acid.1.slot.1.image") in wires(rig) and ("delay.1", "output.1.image") in wires(rig)
    # the wire into All outputs is never cut: the hands' composites over the scene
    assert [w for w in wires(rig) if w[1] == "output.all.image"] == [
        ("composite.9", "output.all.image")]
    assert ("scene", "composite.8.under") in wires(rig)
    assert [p["id"] for p in graphview.open_ports(pre.graph.spec, entry)] == ["out"]
    assert _files(rig.lib.home) == files

    # undo takes the spawn whole
    while u.undo():
        pass
    assert not pre.groups and state(rig)[1:4] == before[1:4]    # layout, groups, section


def test_saving_a_group_as_a_patch_never_writes_over_a_name_or_carries_what_it_cannot(
        rig):  # noqa: F811
    pre = rig.lib.loaded_patch
    e = panel_edit(rig.panel, step=False)
    for f in ("acid", "wobble"):
        assert e.add_node("effect", f) is None
    pre.save_as("base")
    home = Path(rig.lib.home)
    u = watch(rig)
    first, _ = e.group(["render:acid.1"], "first")
    second, _ = e.group(["render:wobble.1"], "second")
    files = _files(home)

    # a new name writes <library>/patches/<slug>.json and nothing else
    assert save_as_patch(rig.panel, first["id"], "Fresh Look") is None
    now = _files(home)
    assert set(now) - set(files) == {str(home / "patches" / "fresh-look.json")}
    assert {k: v for k, v in now.items() if k in files} == files
    assert json.loads(now[str(home / "patches" / "fresh-look.json")])["name"] == "Fresh Look"
    assert first["patch"] == "fresh-look"

    # a taken name is never written over, in words
    files = _files(home)
    steps = len(u.stack)
    why = save_as_patch(rig.panel, second["id"], "fresh look")
    assert why == graphview.PATCH_EXISTS.format(name="fresh look")
    assert _files(home) == files and "patch" not in second and len(u.stack) == steps

    # a group holding what a patch cannot carry is refused in words, nothing written
    holds = {"id": "group.9", "name": "window", "nodes": ["render:acid.1", "render:output.1"],
             "open": False}
    pre.groups.append(holds)
    why = save_as_patch(rig.panel, "group.9", "window look")
    assert why is not None and "output.1" in why and "not saved as a patch" in why
    assert _files(home) == files and "patch" not in holds
    assert save_as_patch(rig.panel, second["id"], "  ") == graphview.PATCH_NEEDS_NAME
    assert _files(home) == files


def test_the_take_over_chip_reads_its_plan_by_value_and_a_press_is_one_step(rig):  # noqa: F811
    pre = rig.lib.loaded_patch
    e = panel_edit(rig.panel, step=False)
    for f in ("warp", "acid"):
        assert e.add_node("effect", f) is None
    assert e.wire("acid.1.slot.1", "output.1.image") is None
    entry, _ = e.group(["render:warp.1"], "g")
    entry["ports"] = [{**OUT, "was": "output.1.image"}]
    u = watch(rig)
    frame(rig.panel, "graph")
    plan = heard(ui_client.of(rig.panel), lambda: ui_graph.take_over_plan(rig.panel, entry["id"]))
    assert plan["cuts"] == [["acid.1.slot.1", "output.1.image"]]
    assert ui_graph.take_over_lines(plan, 1e6) == plan["lines"]
    steps = len(u.stack)
    assert answered(rig.panel, ui_graph.take_over(rig.panel, plan)) is None
    assert ("warp.1.slot.1", "output.1.image") in wires(rig)
    assert ("acid.1.slot.1", "output.1.image") not in wires(rig)
    u.tick(20.0)
    assert len(u.stack) == steps + 1 and u.stack[-1].label.startswith("panel: wire g as saved")
    # the chip pressed again under a plan that no longer holds: refused in the engine's words,
    # once the page has read the graph as it is now (a frame later in a panel process)
    frame(rig.panel, "graph")
    frame(rig.panel, "graph")
    assert ui_graph.take_over_plan(rig.panel, entry["id"]) is None
    assert answered(rig.panel, ui_graph.take_over(rig.panel, plan)) == plan["stale"]
    assert ui_graph._state(rig.panel)["note"] == plan["stale"]
    assert pre.groups[0]["id"] == entry["id"]
