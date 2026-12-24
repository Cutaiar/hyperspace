"""tools/app_driver.py script: zooming into the Sierpinski tetrahedron
forever (fractal.py) — in for sixteen levels at the stick's rate, a pan
across it deep inside, then all the way out to the whole shape. Each
frame's `shape.1.scale` and depth go to `$FRACTAL_LOG` (a JSON list, each row with its engine frame), for a
readout under the video. With `$FRACTAL_TOUR` (shape names, comma-separated)
it visits those instead, each in and out again, under `$FRACTAL_PATCH` if
set (a patch's name, or a .json file), with the faces on.

    uv run python tools/app_driver.py tools/drive_fractal.py --out /tmp/fractal --every 1
"""

import json
import os
from pathlib import Path

from hyperspace.surface import Command
from hyperspace.view import shape_of

IN = 2.0 ** (1 / 22)        # a level every 22 frames


def frames(e, segments):
    """Each of `segments` (frames, zoom, pan, say) flown in turn, the stick held:
    every engine frame zooms and pans the shape and logs where it is in the
    picture of that frame. One call, so no frame between two segments goes
    unlogged."""
    reg, view = e.host.reg, e.host.view
    log = e.state.__dict__.setdefault("log", [])
    for n, zoom, pan, say in segments:
        for _ in range(n):
            if zoom != 1.0:
                reg["shape.1.scale"].scale(zoom)
            if pan[0]:
                reg["shape.1.position.x"].nudge(pan[0])
            if pan[1]:
                reg["shape.1.position.y"].nudge(pan[1])
            frame = e.n
            yield               # the frame renders, which may re-root the dive: read after it
            log.append({"frame": frame, "zoom": float(shape_of(view).zoom),
                        "depth": len(shape_of(view).dive.path), "say": say})


def has(e, pid):
    return pid in e.host.reg


def clear_log(e):
    e.state.log = []


def save_log(e):
    if os.environ.get("FRACTAL_LOG"):
        with open(os.environ["FRACTAL_LOG"], "w") as f:
            json.dump(e.state.__dict__.get("log", []), f)


def script(d, panel, h):
    still = (0.0, 0.0)
    tour = os.environ.get("FRACTAL_TOUR")
    if tour:
        # the others, one after another: in, and out again
        patch = os.environ.get("FRACTAL_PATCH")
        for name in tour.split(","):
            if patch:
                # a look for the faces: a patch of the library's by name, or a
                # file's (a look kept outside it), loaded afresh for each shape
                if patch.endswith(".json"):
                    yield from h.send(Command("patch_in", args={"patch": Path(patch).read_text(), "air": True}))
                else:
                    yield from h.load(patch)
                yield from h.set("shape.1.faces", True)
                if (yield from h.engine("has", "instances.1.count")):   # one copy, where the look copies it
                    yield from h.set("instances.1.count", 1)
                yield from d.wait(2)
            yield from h.set("shape.1.form", name)
            yield from h.send(Command("press", "shape.1.reset"))
            yield from h.set("shape.1.scale", 1.3)
            yield from h.set("shape.1.orientation.y", 0.45)
            yield from h.set("shape.1.orientation.x", 0.3)
            yield from d.wait(4)
            n = int(os.environ.get("FRACTAL_LEVELS", "11"))
            hold = int(os.environ.get("FRACTAL_HOLD", "30"))
            yield from h.engine("frames", [(40, 1.0, still, name),
                                           (22 * n, IN, still, f"{name}: zooming in"),
                                           (hold, 1.0, still, f"{name}: turning, deep inside"),
                                           (22 * n, 1 / IN, still, f"{name}: zooming out"),
                                           (40, 1.0, still, f"{name}: out")])
        yield from h.engine("save_log")
        return
    yield from h.set("shape.1.form", "Sierpinski tetrahedron")
    yield from h.set("shape.1.scale", 0.9)
    yield from h.set("shape.1.orientation.y", 0.45)
    yield from h.set("shape.1.orientation.x", 0.3)
    yield from h.set("shape.1.position.x", 0.0)
    yield from h.set("shape.1.position.y", 0.0)
    yield from d.wait(10)
    yield from h.engine("clear_log")
    yield from h.engine("frames", [(60, 1.0, still, "the whole shape"),
                                   (22 * 16, IN, still, "zooming in: the stick held"),
                                   (45, 1.0, still, "sixteen levels in"),
                                   (120, 1.0, (0.035, 0.012), "a pan, deep inside"),
                                   (22 * 6, IN, still, "and in again"),
                                   (22 * 22, 1 / IN, still, "zooming out"),
                                   (70, 1.0, still, "out: the whole shape, centred")])
    yield from h.engine("save_log")
