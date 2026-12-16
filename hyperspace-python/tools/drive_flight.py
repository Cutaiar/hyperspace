"""tools/app_driver.py's script for the flight camera: a composition of shapes and
a flat field of copies, seen first through the orbit camera and then flown,
with stick values written to the camera's `fly.*` params the way a pad's
routes write them.

    uv run python tools/app_driver.py tools/drive_flight.py --out <scratch>/run --every 1
    uv run python tools/flight_video.py <scratch>/run --telemetry <scratch>/run/telemetry.json --out flight.mp4

Parts: the orbit camera; flight switched on where the orbit left off; a hand
flown path through the composition; hands off at full throttle with the nose
on the wall; a pilot that steers for the wall the whole time; the recall;
the field resized while flying. `<out>/telemetry.json` (the `FLIGHT_TELEMETRY`
path when set) is one row per app frame for tools/flight_video.py.
"""

import json
import math
import os

import numpy as np
from support.graph_edit import panel_edit
from support.ui_shell import deck_of

from hyperspace import flight
from hyperspace.geometry import SHAPES as SHAPE_LIST

FIELD = "instances.1"
SCALE = float(os.environ.get("FLIGHT_SCALE", "1"))     # a part's length, for a quick look
START = 20            # the app frame this script's first step runs on (app_driver's settle)
SHAPES = (            # (form, x, y, z, scale) in world units: a loose ring of different shapes
    ("Tesseract", 0.0, 0.0, 0.0, 1.0),
    ("16-cell", 7.0, 1.5, -3.0, 1.1),
    ("24-cell", -6.5, -1.0, -4.5, 1.2),
    ("Trefoil knot", 2.5, 3.5, 6.0, 1.3),
    ("Armillary sphere", -4.0, 2.5, 5.5, 1.0),
    ("Hopf fibration", 5.5, -2.5, 5.0, 1.0),
)


def _set(reg, pid, v):
    """Write a param by what it is: a continuous one takes a value, a toggle or enum a choice."""
    p = reg[pid]
    if p.kind.value == "continuous":
        p.set_value(float(v))
    else:
        p.set(v)


def _build(panel, reg):
    e = panel_edit(panel)
    names = ["shape.1"]
    for _ in SHAPES[1:]:
        e.add_node("shape")
        names.append(e.added)
    e.add_node("instances")
    field = e.added
    e.add_node("camera")
    cam = e.added
    print("nodes:", names, field, cam)
    for n in names[1:]:
        print("wire", n, e.wire(f"rout:{n}", "rin:scene/geometry"))
    # the grid is the first extra shape's copies, as a floor under the ring
    print("unwire", e.unwire(f"rout:{names[1]}", "rin:scene/geometry"))
    print("wire", e.wire(f"rout:{names[1]}", f"rin:{field}/geometry"))
    print("wire", e.wire(f"rout:{field}", "rin:scene/geometry"))
    print("wire cam", e.wire(f"rout:{cam}", "rin:scene/camera"))
    return names, field, cam


def _place(reg, names, field):
    forms = [s.name for s in SHAPE_LIST]
    for n, (form, x, y, z, s) in zip(names, SHAPES):
        reg[f"{n}.form"].set(forms.index(form))
        for k, v in (("position.x", x), ("position.y", y), ("position.z", z), ("scale", s)):
            try:
                reg[f"{n}.{k}"].set_value(v)
            except KeyError:
                print("no param", f"{n}.{k}")
        reg[f"{n}.speed"].set_value(0.35)
    reg[f"{field}.count"].set_value(36)
    reg[f"{field}.spacing"].set_value(1.4)


def script(d, panel):
    reg = deck_of(panel).reg
    view = deck_of(panel).view
    tele: list[dict] = []
    CAMERA = [""]
    step = {"k": 0, "caption": ""}

    def cam():
        return view.nodes[CAMERA[0]]

    def put(**ctl):
        for key, v in ctl.items():
            _set(reg, f"{CAMERA[0]}.fly.{key}", v)

    def log():
        c = view.nodes.get(CAMERA[0])
        if c is None:                      # before the camera node is built
            tele.append({"frame": START + step["k"], "cut": True})
            step["k"] += 1
            return
        f = c.flight
        if c.fly:
            p, dist, sp = [float(x) for x in f.p], f.distance(), float(f.speed)
        else:
            p, dist, sp = [0.0, 0.0, 0.0], 0.0, 0.0
        ctl = c.controls
        tele.append({"frame": START + step["k"], "p": p, "dist": dist, "speed": sp, "band": 0.0,
                     "ctl": {"roll": ctl.roll, "pitch": ctl.pitch, "yaw": ctl.yaw,
                             "throttle": ctl.throttle, "brake": ctl.brake,
                             "recall": bool(ctl.recall)},
                     "caption": step["caption"], "cut": step.get("cut", False)})
        step["k"] += 1

    def run(frames, caption, pilot=None, cut=False):
        step["caption"] = caption
        step["cut"] = cut
        for i in range(max(2, int(frames * SCALE))):
            if pilot is not None:
                pilot(i / 20.0)
            log()
            yield

    yield from run(10, "", cut=True)
    names, field, camid = _build(panel, reg)
    CAMERA[0] = camid
    yield from run(10, "", cut=True)
    _place(reg, names, field)
    reg["shape.1.scale"].set_value(1.0)
    yield from run(30, "", cut=True)
    print("camera state:", type(cam()).__name__, "sandbox goal", cam().sandbox_goal)
    reg[f"{CAMERA[0]}.distance"].set_value(16.0)
    reg[f"{CAMERA[0]}.pitch"].set_value(0.35)

    def orbit(t):
        reg[f"{CAMERA[0]}.yaw"].set_value(0.5 * t)

    yield from run(80, "The orbit camera: all it can do is circle one point", orbit)

    _set(reg, f"{CAMERA[0]}.fly", True)
    put(throttle=0.45, level=True)
    yield from run(50, "Flight on: it starts where the orbit camera was",
                   lambda t: put(roll=0, pitch=0, yaw=0))

    def free(t):
        put(roll=0.55 * math.sin(0.55 * t), pitch=0.28 * math.sin(0.8 * t + 1.0),
            yaw=0.45 * math.sin(0.33 * t), throttle=0.55 + 0.15 * math.sin(0.2 * t))
    yield from run(360, "Flying through the shapes and the field", free)

    # hands off, full throttle, the nose put on the wall
    c = cam()
    c.flight.q = flight.look_at(c.flight.p, c.flight.p * 2.0 + 1e-3)
    put(roll=0, pitch=0, yaw=0, throttle=1.0)
    yield from run(220, "Nose on the wall, no stick, full throttle: it turns itself back",
                   lambda t: put(roll=0, pitch=0, yaw=0, throttle=1.0))

    def fight(t):
        # a pilot steering for the wall the whole time: stick toward the outward direction
        f = cam().flight
        _, up, right = f.axes()
        out = f.p / max(f.distance(), 1e-6)
        put(yaw=float(np.clip(3.0 * np.dot(out, right), -1, 1)),
            pitch=float(np.clip(3.0 * np.dot(out, up), -1, 1)), roll=0.0, throttle=1.0)
    yield from run(280, "Fighting it: the stick held toward the wall", fight)

    def recall(t):
        put(recall=True, roll=0, pitch=0, yaw=0, throttle=0.5)
    yield from run(120, "Recall: wings level, nose to the middle", recall)
    put(recall=False)

    def resize(t):
        reg[f"{field}.spacing"].set_value(1.4 + 1.6 * min(t / 8.0, 1.0))
        reg[f"{field}.count"].set_value(36 + int(28 * min(t / 8.0, 1.0)))
        free(t + 20.0)
    yield from run(240, "The field grows: the space to fly in grows with it", resize)

    path = os.environ.get("FLIGHT_TELEMETRY", "")
    if path:
        with open(path, "w") as fh:
            json.dump(tele, fh)
        print("telemetry →", path, len(tele), "rows")
