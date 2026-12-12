"""The words a graph node is named by: the kinds whose ids the panel spells
(`SHAPE_KIND`, `PATTERN_KIND`, `CAMERA_KIND`, `INSTANCES_KIND`, each node
``<kind>.<n>``), an instances node's keys (`INSTANCES_KEYS`), the kinds a
mover may hold (`GRIP_KINDS`, `POSE_KINDS`, the words a `movers` read
takes), the colour node mode is drawn in (`NODE_MODE_RGB`) and the shape's
points' (`RED`), a switch node's inputs (`SWITCH_PORTS`) and the words for an
effect fed by nothing (`FED_BY_NOTHING`, `WIRE_ITS_INPUT`).

A leaf of the standard library: what the scene (`view`) and the edit layer
(`graphview`) name nodes by and what the panel draws them by."""

from __future__ import annotations

# the shape node, `shape.1`: its params `shape.1.<key>` (its form, look, spin,
# pose, fractal controls)
SHAPE_KIND = "shape"
# the faces pattern node, `pattern.1`: its params `pattern.1.<key>`
PATTERN_KIND = "pattern"
# a camera node, `camera.<n>`: a world object, seen through by the scene it is
# wired into (`camera.<n>` → `<scene>.camera`)
CAMERA_KIND = "camera"
# an instancing node, `instances.<n>`: geometry in, its copies out (how many,
# laid out how, moving how)
INSTANCES_KIND = "instances"
# an instances node's params' keys, `instances.<n>.<key>`, in the panel's order
INSTANCES_KEYS = ("count", "layout", "fit", "spacing", "perspective", "motion", "amplitude",
                  "rate", "phase")

# the kinds a mover may hold, never a camera: the grip any geometry node (it
# moves the world object itself); the movers that write a node's pose params
# (the poi, the totem, the mouse, the sticks) the nodes that have them
GRIP_KINDS = (SHAPE_KIND, "cloud", "hands")
POSE_KINDS = (SHAPE_KIND, "cloud")

# node mode's colour, read by the canvas and the on-screen desk
NODE_MODE_RGB = (0.30, 0.90, 0.55)
# the shape's points' colour, and the panel's one accent (ui.RED)
RED = (1.0, 43 / 255, 43 / 255)

# a switch node's picture inputs, `in1` … `in8`
SWITCH_PORTS = tuple(f"in{i}" for i in range(1, 9))
# the words for an effect fed by nothing, the one phrase every place says them in: the builder's dormant
# line, GRAPH's faint node, the FX pane's group and its strip
FED_BY_NOTHING = "fed by nothing"
WIRE_ITS_INPUT = "wire its input"
