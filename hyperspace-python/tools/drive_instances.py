"""tools/app_driver.py's example script: the instanced field on an instancing
node's panel, by mouse and keys — the node put between the shape and the scene,
the count typed in, Fit, a lattice picked from the Layout menu, its perspective
dragged, then 4096 copies of cubic.

    uv run python tools/app_driver.py tools/drive_instances.py --out /tmp/instances
"""

from support.graph_edit import panel_edit
from support.ui_shell import deck_of

from hyperspace.field import NAMES


def script(d, panel):
    reg = deck_of(panel).reg
    reg["shape.1.scale"].set_value(1.0)          # a known placement, whatever the home opened on
    reg["shape.1.orientation.y"].set_value(0.45)
    reg["shape.1.orientation.x"].set_value(0.3)
    e = panel_edit(panel)                 # the node between the shape and its scene
    print("add:", e.add_node("instances"), e.added)
    print("unwire:", e.unwire("rout:shape.1", "rin:scene/geometry"))
    print("wire:", e.wire("rout:shape.1", f"rin:{e.added}/geometry"))
    print("wire:", e.wire(f"rout:{e.added}", "rin:scene/geometry"))
    node = e.added
    panel.select_graph_node(f"render:{node}")      # its panel, the pane's view
    yield from d.wait(20)
    yield from d.enter(f"{node}.count", 12, frames=20)
    yield from d.park()
    yield from d.wait(40)
    yield from d.click(f"{node}.fit", frames=20)
    yield from d.park()
    yield from d.wait(60)
    yield from d.pick(f"{node}.layout", NAMES.index("fcc"), frames=20)
    yield from d.park()
    yield from d.wait(40)
    yield from d.enter(f"{node}.count", 153, frames=20)     # the count taper's detent: 299
    yield from d.park()
    yield from d.wait(40)
    yield from d.slide(f"{node}.perspective", 1.0, frames=30)
    yield from d.slide(f"{node}.perspective", 0.15, frames=30)
    yield from d.park()
    yield from d.wait(40)
    yield from d.pick(f"{node}.layout", NAMES.index("cubic"), frames=20)
    yield from d.enter(f"{node}.count", 304, frames=20)     # the top: 4096
    yield from d.park()
    yield from d.wait(90)
