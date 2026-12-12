"""tools/app_driver.py script: zooming into the Sierpinski tetrahedron
forever (fractal.py) — in for sixteen levels at the stick's rate, a pan
across it deep inside, then all the way out to the whole shape. Each
frame's `shape.1.scale` and depth go to `$FRACTAL_LOG` (a JSON list), for a
readout under the video. With `$FRACTAL_TOUR` (shape names, comma-separated)
it visits those instead, each in and out again, under `$FRACTAL_PATCH` if
set (a patch's name, or a .json file), with the faces on.

    uv run python tools/app_driver.py tools/drive_fractal.py --out /tmp/fractal --every 1
"""

import json
import os

from hyperspace import ui_client
from hyperspace.geometry import shape_index
from hyperspace.view import shape_of

IN = 2.0 ** (1 / 22)        # a level every 22 frames


def script(d, panel):
    client = ui_client.of(panel)
    deck = client.api.deck_of(client.me)
    reg, view = deck.reg, deck.view
    log = []

    def frames(n, zoom=1.0, pan=(0.0, 0.0), say=""):
        for _ in range(n):
            if zoom != 1.0:
                reg["shape.1.scale"].scale(zoom)
            if pan[0]:
                reg["shape.1.position.x"].nudge(pan[0])
            if pan[1]:
                reg["shape.1.position.y"].nudge(pan[1])
            log.append({"zoom": float(shape_of(view).zoom), "depth": len(shape_of(view).dive.path),
                        "say": say})
            yield

    tour = os.environ.get("FRACTAL_TOUR")
    if tour:
        # the others, one after another: in, and out again
        patch = os.environ.get("FRACTAL_PATCH")
        for name in tour.split(","):
            if patch:
                # a look for the faces: a patch of the library's by name, or a
                # file's (a look kept outside it), loaded afresh for each shape
                if patch.endswith(".json"):
                    with open(patch) as f:
                        panel.library.loaded_patch.load_doc(json.load(f))
                else:
                    panel.library.loaded_patch.load(patch)
                reg["shape.1.faces"].set(True)
                if "instances.1.count" in reg:      # one copy, where the look copies it
                    reg["instances.1.count"].set_value(1)
                yield from d.wait(2)
            reg["shape.1.form"].set(shape_index(name))
            reg["shape.1.reset"].fire()
            reg["shape.1.scale"].set_value(1.3)
            reg["shape.1.orientation.y"].set_value(0.45)
            reg["shape.1.orientation.x"].set_value(0.3)
            yield from d.wait(4)
            n = int(os.environ.get("FRACTAL_LEVELS", "11"))
            yield from frames(40, say=name)
            yield from frames(22 * n, zoom=IN, say=f"{name}: zooming in")
            yield from frames(int(os.environ.get("FRACTAL_HOLD", "30")), say=f"{name}: turning, deep inside")
            yield from frames(22 * n, zoom=1 / IN, say=f"{name}: zooming out")
            yield from frames(40, say=f"{name}: out")
        _save(log)
        return
    reg["shape.1.form"].set(shape_index("Sierpinski tetrahedron"))
    reg["shape.1.scale"].set_value(0.9)
    reg["shape.1.orientation.y"].set_value(0.45)
    reg["shape.1.orientation.x"].set_value(0.3)
    reg["shape.1.position.x"].set_value(0.0)
    reg["shape.1.position.y"].set_value(0.0)
    yield from d.wait(10)
    log.clear()
    yield from frames(60, say="the whole shape")
    yield from frames(22 * 16, zoom=IN, say="zooming in: the stick held")
    yield from frames(45, say="sixteen levels in")
    yield from frames(120, pan=(0.035, 0.012), say="a pan, deep inside")
    yield from frames(22 * 6, zoom=IN, say="and in again")
    yield from frames(22 * 22, zoom=1 / IN, say="zooming out")
    yield from frames(70, say="out: the whole shape, centred")
    _save(log)


def _save(log) -> None:
    if os.environ.get("FRACTAL_LOG"):
        with open(os.environ["FRACTAL_LOG"], "w") as f:
            json.dump(log, f)
