"""The point-cloud demo (tools/app_driver.py's script): a point cloud added on GRAPH, its
device named, wired into the scene, then four copies of it on the shape's lattice.

Needs a home whose config.toml lists the fixture as a cloud device, role ``scan``
(``tests/fixtures/clouds/knot.npz`` copied to ``<home>/clouds/``):

    uv run python tools/app_driver.py tools/drive_cloud.py --out <scratch>/run --home <home>

The pictures in ``docs/plans/assets/93-point-cloud-node/`` are its last frames."""

from hyperspace import graphview, undo


def graph_edit(panel):
    """The edit layer's `Edit` on the panel's loaded patch, each landing one
    undo step: the demo sets its graph up in place."""
    lib = panel.library
    e = graphview.Edit(graph=lib.loaded_patch.graph, render=getattr(panel.renderer, "_graph", None),
                       push=lambda label: undo.push(label, load=True))
    e.slots, e.show, e.loaded_patch = panel.outputs or (), lib.install, lib.loaded_patch
    return e

def script(d, panel):
    reg = panel.reg
    yield from d.wait(30)
    e = graph_edit(panel)
    print("add:", e.add_node("cloud"), e.added)
    print("device:", e.set_cloud_device("cloud", "scan"))
    print("wire:", e.wire("rout:cloud", "rin:scene/geometry"))
    yield from d.wait(20)
    reg["shape.1.scale"].set_value(0.6)
    reg["cloud.scale"].set_value(0.12)
    reg["cloud.size"].set_value(2.0)
    reg["cloud.1.orientation.y"].set_value(0.6)
    yield from d.wait(40)
    print("add:", e.add_node("instances"), e.added)     # its copies: an instancing node
    print("unwire:", e.unwire("rout:cloud", "rin:scene/geometry"))
    print("wire:", e.wire("rout:cloud", f"rin:{e.added}/geometry"))
    print("wire:", e.wire(f"rout:{e.added}", "rin:scene/geometry"))
    yield from d.wait(20)
    reg[f"{e.added}.count"].set_value(4)
    reg[f"{e.added}.spacing"].set_value(2.0)
    yield from d.wait(60)
    print("clouds drawn:", getattr(getattr(panel, "renderer", None), "stats", {}).get("clouds"))
