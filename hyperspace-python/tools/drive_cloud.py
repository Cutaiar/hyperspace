"""The point-cloud demo (tools/app_driver.py's script): a point cloud added on GRAPH, its
device named, wired into the scene, then four copies of it on the shape's lattice.

Needs a home whose library's device list holds the fixture as a cloud device, role ``scan``
(``tests/fixtures/clouds/knot.npz`` copied to ``<home>/clouds/``):

    uv run python tools/app_driver.py tools/drive_cloud.py --out <scratch>/run --home <home>

The pictures in ``docs/plans/assets/93-point-cloud-node/`` are its last frames."""

from support.graph_edit import panel_edit
from support.ui_shell import deck_of


def script(d, panel):
    reg = deck_of(panel).reg
    yield from d.wait(30)
    e = panel_edit(panel)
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
