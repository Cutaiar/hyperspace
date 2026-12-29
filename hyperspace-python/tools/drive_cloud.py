"""The point-cloud demo (tools/app_driver.py's script): a point cloud added on GRAPH, its
device named, wired into the scene, then four copies of it on the shape's lattice.

Needs a home whose meta controller holds the fixture as a recorded cloud, role ``scan``:
``tests/fixtures/clouds/knot.npz`` copied to ``<home>/clouds/``, and
``{"meta": {"clouds": {"scan": {"file": "clouds/knot.npz"}}}}`` in
``<home>/machine.json``, written with the app closed:

    uv run python tools/app_driver.py tools/drive_cloud.py --out <scratch>/run --home <home>"""

from hyperspace.surface import Command


def clouds_drawn(e):
    return getattr(e.host.meta.decks[0].renderer, "stats", {}).get("clouds")


def script(d, panel, h):
    yield from d.wait(30)
    node = yield from h.add("cloud")
    print("add:", node)
    yield from h.send(Command("cloud_device", node, {"device": "scan"}))
    yield from h.wire(f"rout:{node}", "rin:scene/geometry")
    yield from d.wait(20)
    yield from h.set("shape.1.scale", 0.6)
    yield from h.set(f"{node}.scale", 0.12)
    yield from h.set(f"{node}.size", 2.0)
    yield from h.set(f"{node}.orientation.y", 0.6)
    yield from d.wait(40)
    copies = yield from h.add("instances")          # its copies: an instancing node
    print("add:", copies)
    yield from h.unwire(f"rout:{node}", "rin:scene/geometry")
    yield from h.wire(f"rout:{node}", f"rin:{copies}/geometry")
    yield from h.wire(f"rout:{copies}", "rin:scene/geometry")
    yield from d.wait(20)
    yield from h.set(f"{copies}.count", 4)
    yield from h.set(f"{copies}.spacing", 2.0)
    yield from d.wait(60)
    print("clouds drawn:", (yield from h.engine("clouds_drawn")))
