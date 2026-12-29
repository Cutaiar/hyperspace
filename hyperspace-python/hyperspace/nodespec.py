"""The words a graph node is named by: the kinds whose ids the panel spells
(`SHAPE_KIND`, `PATTERN_KIND`, `CAMERA_KIND`, `INSTANCES_KIND`, each node
``<kind>.<n>``), an instances node's keys (`INSTANCES_KEYS`), the kinds a
mover may hold (`GRIP_KINDS`, `POSE_KINDS`, the words a `movers` read
takes), the colour node mode is drawn in (`NODE_MODE_RGB`) and the shape's
points' (`RED`); the meta controller's own render nodes (`ALL_OUTPUTS`,
`GROUND`, `CANVAS`) and the canvas's params, a switch's inlets, the words for
an effect fed by nothing, and node mode's refusal of a node with no params.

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
                  "rate", "clock", "division", "lfo", "phase", "levels", "ratio", "dive", "depth")

# the kinds a mover may hold, never a camera: the grip any geometry node (it
# moves the world object itself); the movers that write a node's pose params
# (the poi, the totem, the mouse, the sticks) the nodes that have them
GRIP_KINDS = (SHAPE_KIND, "cloud", "hands")
POSE_KINDS = (SHAPE_KIND, "cloud")

# node mode's colour, read by the canvas and the on-screen desk
NODE_MODE_RGB = (0.30, 0.90, 0.55)
# the shape's points' colour, and the panel's one accent (ui.RED)
RED = (1.0, 43 / 255, 43 / 255)

# the meta controller's own render nodes: the bus every window can show, the
# ground (a source with no node: wired into an output's port, nothing) and the
# picture behind the GRAPH page's nodes, its sink of one port
ALL_OUTPUTS = "output.all"
GROUND = "ground"
CANVAS = "canvas"
# a switch's picture inlets, in1 … in8
SWITCH_PORTS = tuple(f"in{i}" for i in range(1, 9))
# a shape's picture inlets: `faces` is input 1, `faces2` … `faces4` inputs 2 to 4
FACE_PORTS = ("faces", "faces2", "faces3", "faces4")
# how a shape's wired face inputs spread over its faces (`shape.<n>.face_inputs`,
# `face_table`): the first on every face, the first two on alternate faces,
# every wired one in turn
FACE_SPREADS = ["all", "alternate", "cycle"]
ALL_FACES, ALTERNATE, CYCLE = range(len(FACE_SPREADS))
# the longest face table: one entry an input
FACE_TABLE_MAX = len(FACE_PORTS)


def face_table(spread: int, wired) -> tuple[int, ...]:
    """The face table spread `spread` (`FACE_SPREADS`) makes of the `wired`
    face inputs (1 … 4): face f shows the table's entry at f mod its length
    (`face_input`). Empty with nothing wired: every face its pattern."""
    ins = sorted({int(k) for k in wired})
    if not ins:
        return ()
    if spread == CYCLE:
        return tuple(ins)
    if spread == ALTERNATE:
        return tuple(ins[:2])
    return (ins[0],)


def face_input(table, fid: int) -> int:
    """The input face `fid` shows: `table`'s entry at `fid` mod its length;
    input 1 when the table is empty."""
    if not table:
        return 1
    return int(table[int(fid) % len(table)])


# an effect fed by nothing, in the one phrase every place says it in: the
# builder's dormant line, GRAPH's faint node, the FX pane's group and its strip
FED_BY_NOTHING = "fed by nothing"
WIRE_ITS_INPUT = "wire its input"

# the canvas node's params, the picture behind the GRAPH page's nodes: whether
# it shows, how strongly (its default) and how it meets a canvas of another
# shape (an index into `CANVAS_FITS`)
CANVAS_ON, CANVAS_ALPHA_ID, CANVAS_FIT_ID = "output.canvas.on", "output.canvas.alpha", "output.canvas.fit"
CANVAS_ALPHA = 0.75
CANVAS_FITS = ("fill", "fit", "stretch")

# node mode: a controller pointed at a node with nothing it could drive there
NODE_MODE_NO_PARAMS = "{node} has no params to point at"
