"""The body mask demo (tools/app_driver.py's script): a recorded person
played as a cloud device, drawn in the scene, and a body mask cutting the
scene to the polygon their hands and feet make.

Needs a home whose meta controller holds the recording as a recorded cloud
(``meta.clouds`` in its machine.json), role ``rec``, at ``<home>/clouds/person.npz``.
Run with ``--home <home>`` it writes one: a synthetic person waving and swaying, with
depth pictures, and that entry. A real recording (`tools/kinect_record.py`) copied
there in its place drives the same demo. Prints what the mask says and what the
fit costs in the app.

    uv run python tools/drive_body.py --home <home>
    uv run python tools/app_driver.py tools/drive_body.py --out <scratch>/run --home <home>
"""

import math
import sys
from pathlib import Path

from hyperspace import machinestore
from hyperspace.surface import Command

ROLE = "rec"


def report(e, node):
    """What body mask `node` says, and the body its cloud device holds, in words."""
    deck = e.host.meta.decks[0]
    g = getattr(deck.renderer, "_graph", None)
    built = next((n for n in getattr(g, "order", ()) if n.KIND == "bodymask"), None)
    lines = [f"bodymask says: {getattr(built, 'said', None)}"]
    rig = e.host.devices
    b = rig.body(ROLE)
    lines.append(f"body: {None if b is None else (b.state, round(b.confidence, 2), b.frame)}")
    if b is not None:
        tr = rig.get(ROLE).tracker
        lines.append(f"   residual {b.residual:.3f} m · {b.centroids} centroids · height {b.height:.2f} m"
                     f" · {b.settle_ms:.0f} ms · {tr.rate:.1f} fits/s · {tr.drops} dropped · {tr.error}")
    return lines


def script(d, panel, h):
    yield from d.wait(30)
    cloud = yield from h.add("cloud")
    yield from h.send(Command("cloud_device", cloud, {"device": ROLE}))
    yield from h.wire(f"rout:{cloud}", "rin:scene/geometry")
    mask = yield from h.add("bodymask")
    yield from h.wire(f"rout:{cloud}", f"rin:{mask}/cloud")
    cut = yield from h.add("cut")
    yield from h.wire("rout:scene", f"rin:{cut}/image")
    yield from h.wire(f"rout:{mask}", f"rin:{cut}/mask")
    yield from h.wire(f"rout:{cut}", "rin:output.all/image")
    yield from h.set("shape.1.scale", 0.8)
    yield from h.set(f"{cloud}.scale", 0.35)
    yield from h.set(f"{cloud}.size", 1.5)
    yield from d.wait(150)
    for line in (yield from h.engine("report", mask)):
        print(line)


def _write(home: Path) -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from hyperspace import devices, kinect, skeleton

    v = skeleton.View(mirror=True, centre=2.0)
    o = kinect.Options(mirror=True, centre=2.0, step=2, near=0.5, far=3.5)
    pts, pics = [], []
    for i in range(90):
        a = 2 * math.pi * i / 90
        truth = skeleton.figure(1.75, (0.3 * math.sin(a), -1.0, -0.5), mirror=True,
                                raise_r=100, bend_r=50 + 40 * math.sin(3 * a),
                                raise_l=40 + 30 * math.sin(a), step_l=15 * math.sin(2 * a))
        dep = skeleton.figure_depth(truth, v, floor=-1.0, wall=4.2)
        pts.append(kinect.deproject(dep, v.focal, o)[0])
        pics.append(dep[::2, ::2])
    (home / "clouds").mkdir(parents=True, exist_ok=True)
    (home / "library").mkdir(exist_ok=True)
    devices.write_clouds(home / "clouds" / "person.npz", pts, 30, depth=pics,
                         view={"focal": 575.0, "width": 640, "height": 480, "centre": 2.0,
                               "mirror": 1, "step": 2},
                         accel=[(0.0, 9.8, 0.0)] * len(pts))
    machinestore.write(home, machinestore.LIBRARY, {"path": str(home / "library")})
    machinestore.write(home, machinestore.META,
                       {"clouds": {ROLE: {"file": "clouds/person.npz"}}})
    print("wrote", home)


if __name__ == "__main__":
    _write(Path(sys.argv[sys.argv.index("--home") + 1]))
