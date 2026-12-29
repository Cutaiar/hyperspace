"""tools/app_driver.py script: the world-check
patches, built in the real app and saved through its own save, each held a
while for the screenshots; then Reset world pressed on the first.

    uv run python tools/app_driver.py tools/drive_world_check.py --out /tmp/wc

The saved files land in OUT/patches (OUT from WC_OUT, else /tmp/world-check);
tests/fixtures/world-check/ holds them. The Leap is not detected, so no hands
run and the hands node draws nothing in the shots (DEBT `leap-not-listed`).
"""

import json
import os
import shutil
from pathlib import Path

from hyperspace.library import LOADABLE
from hyperspace.schema import SAVE_SCHEMA
from hyperspace.surface import Command
from hyperspace.ui import PAGE_KEYS

OUT = Path(os.environ.get("WC_OUT", "/tmp/world-check"))
FOLDER = "world check"

GRAPH = {
    "frame": "wired",
    "nodes": [{"kind": "effect", "file": "palette"}, {"kind": "composite"}],
    "wires": [
        {"from": "shape.1", "to": "scene.geometry"},
        {"from": "hands.1", "to": "scene.geometry"},      # the hands inside the scene, with depth
        {"from": "scene", "to": "palette.1.image"},       # one effect after the scene
        {"from": "palette.1", "to": "composite.1.under"},
        {"from": "hands.1", "to": "hands.1.guide.hands"},
        {"from": "hands.1.guide", "to": "composite.1.over"},   # the guide over it, clean
        {"from": "composite.1", "to": "output.all.image"},
    ],
}
STILL = {f"shape.1.rate.{p}": 0.0 for p in ("XY", "XZ", "YZ", "XW", "YW", "ZW")}
BASE = {
    **STILL, "shape.1.rotate": False, "shape.1.form": 3,           # the tesseract, standing still
    "shape.1.lines": True, "shape.1.points": True, "shape.1.faces": False, "shape.1.bright": 1.4,
    "shape.1.depth4": 2.6,
    "shape.1.scale": 1.0, "shape.1.orientation.y": 0.5, "shape.1.orientation.x": 0.35,
    "shape.1.position.x": 0.0, "shape.1.position.y": 0.0,
    "hands.1.on": True, "hands.1.guide.show": 1, "hands.1.style": 0,
    "dream.on": False,
    "palette.1.on": True, "palette.1.mix": 1.0, "palette.1.mode": 0,
    "palette.1.hue_from": 170.0, "palette.1.hue_to": 300.0, "palette.1.sat_from": 0.55,
}
# where the still shape stands in its 4D turn: pinned, so a rebuild writes the same files
POSE = {"shape.1.phase.XY": 0.0, "shape.1.phase.XZ": 0.0, "shape.1.phase.YZ": 0.09,
        "shape.1.phase.XW": 0.29, "shape.1.phase.YW": 0.0, "shape.1.phase.ZW": 0.0}
# the frame with an instancing node between the shape and the scene: the copies
COPIED = {**GRAPH, "nodes": [*GRAPH["nodes"], {"kind": "instances"}],
          "wires": [{"from": "shape.1", "to": "instances.1.geometry"},
                    {"from": "instances.1", "to": "scene.geometry"},
                    *(w for w in GRAPH["wires"] if w["from"] != "shape.1")]}
VARIANTS = [
    ("1 one shape", "659: the shape, hands in the scene, one effect", GRAPH, {}),
    ("2 field", "659 again: seven copies, Fit off", COPIED,
     {"instances.1.count": 7, "instances.1.layout": 1, "shape.1.scale": 0.55}),
    ("3 fit", "659 again: nine copies, Fit on", COPIED,
     {"instances.1.count": 9, "instances.1.layout": 0, "instances.1.fit": True}),
]


def path_of(e, name):
    """The saved patch `name`'s file."""
    return str(e.host.meta.panel.loaded_patch.lib.path_of(LOADABLE, name))


def script(d, panel, h):
    report = {}
    for name, note, graph, extra in VARIANTS:
        # landed straight from the document (``patch_in``): no seed file is
        # written into the library, so nothing of a real library is touched
        # but the three patches the save writes
        doc = json.dumps({"schema": SAVE_SCHEMA, "name": name, "note": note, "graph": graph,
                          "values": {**BASE, **extra, **POSE}, "routes": [], "macros": {}})
        landed = yield from h.send(Command("patch_in", args={"patch": doc, "air": True}))
        yield from d.wait(10)
        yield from h.send(Command("save_as", LOADABLE, {"name": f"{FOLDER}/{name}"}))
        yield from d.wait(2)
        path = yield from h.engine("path_of", f"{FOLDER}/{name}")
        report[name] = {"landed": landed.results, "path": path}
        yield from d.wait(150)                  # screenshots of this one
    yield from h.load(f"{FOLDER}/1 one shape")
    panel.go_page(PAGE_KEYS.index("hands"))     # Reset world: the grip's
    yield from d.wait(20)
    yield from d.click("world.reset", frames=10)
    yield from d.park()
    yield from d.wait(40)
    dst = OUT / "patches"
    dst.mkdir(parents=True, exist_ok=True)
    for r in report.values():
        shutil.copy(r["path"], dst / Path(r["path"]).name)
    (OUT / "report.json").write_text(json.dumps(report, indent=1))
