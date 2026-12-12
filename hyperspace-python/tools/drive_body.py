"""The body mask demo (tools/app_driver.py's script): a recorded person
played as a cloud device, drawn in the scene, and a body mask cutting the
scene to the polygon their hands and feet make.

Needs a home whose config.toml lists the recording as a cloud device, role
``rec``, at ``<home>/clouds/person.npz``. Run with ``--home <home>`` it
writes one: a synthetic person waving and swaying, with depth pictures. A
real recording (`tools/kinect_record.py`) copied there in its place, with
that config, drives the same demo. Prints what the mask says and what the
fit costs in the app.

    uv run python tools/drive_body.py --home <home>
    uv run python tools/app_driver.py tools/drive_body.py --out <scratch>/run --home <home>
"""

import math
import sys
from pathlib import Path

from hyperspace import graphview, undo

ROLE = "rec"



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
    for step in (lambda: e.add_node("cloud"), lambda: e.set_cloud_device("cloud", ROLE),
                 lambda: e.wire("rout:cloud", "rin:scene/geometry"),
                 lambda: e.add_node("bodymask"),
                 lambda: e.wire("rout:cloud", "rin:bodymask/cloud"),
                 lambda: e.add_node("cut"),
                 lambda: e.wire("rout:scene", "rin:cut/image"),
                 lambda: e.wire("rout:bodymask", "rin:cut/mask"),
                 lambda: e.wire("rout:cut", "rin:output.all/image")):
        print("edit:", step())
        yield from d.wait(4)
    reg["shape.1.scale"].set_value(0.8)
    reg["cloud.scale"].set_value(0.35)
    reg["cloud.size"].set_value(1.5)
    yield from d.wait(150)
    g = getattr(panel.renderer, "_graph", None)
    node = next((n for n in getattr(g, "order", ()) if n.KIND == "bodymask"), None)
    print("bodymask says:", getattr(node, "said", None))
    rig = getattr(panel, "devices", None) or getattr(panel.renderer, "cloud_source", None)
    b = rig.body(ROLE) if rig is not None else None
    print("body:", None if b is None else (b.state, round(b.confidence, 2), b.frame))
    if b is not None:
        tr = rig.get(ROLE).tracker
        print(f"   residual {b.residual:.3f} m · {b.centroids} centroids · height {b.height:.2f} m"
              f" · {b.settle_ms:.0f} ms · {tr.rate:.1f} fits/s · {tr.drops} dropped · {tr.error}")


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
    (home / "config.toml").write_text(
        f'[[devices]]\nrole = "{ROLE}"\nkind = "cloud"\nfile = "clouds/person.npz"\n\n'
        f'[library]\npath = "{home / "library"}"\n')
    print("wrote", home)


if __name__ == "__main__":
    _write(Path(sys.argv[sys.argv.index("--home") + 1]))
