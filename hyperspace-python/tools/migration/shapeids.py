"""The shape node as `shape.1`, its params `shape.1.<key>`, its state in the shape's part.

Up to `hyperspace.loadable/17`, `hyperspace.patch/8` and
`hyperspace.bindings/7` the shape node of a wired frame was `shape` (its
faces `shape.faces`, its canvas id `render:shape`) and its params were spread
over three heads: its look under `view.` (`view.shape`, `view.bright`,
`view.plane.XY`, `view.frac_detail` …), its spin under `rot.`
(`rot.rate.XY`, `rot.phase.XY`, `rot.reset_w`) and its scale, turn and place
under `camera.` (`camera.zoom`, `camera.pan.x`, `camera.yaw`,
`camera.reset`); how its faces show a picture was `fx.face_map`. The
window's cut-through was `view.cut_through`, a loadable patch's value. A
loadable patch kept the spin's pose (`pose`, by `rot.phase.*`), the fractal's
settings (`fractal`) and where the view was inside a fractal (`dive`) at its
top level, and marked its pan as world units (`units`: `camera.pan`).

Today the shape node is `shape.1` and every param of it `shape.1.<key>`
(`RENAMES`, `rename`); `view.cut_through` is each output's
(`output.<n>.cut_through`, a meta controller setting): a loadable patch's
value is dropped and said, and a row onto it is left dormant and said; the
pose, the fractal's settings and the dive are the shape's state, under
`state` → `shape.1` (`pose` by plane name); the pan marker is gone (every
current file is in world units). This step rewrites a document's every
mention — a wire's ends, a section's `keys`, a patch's `ports` (and their
`was` and `before`), a param id wherever the document holds one (values, rows and a
`param:<id>` source, macros, modifiers, node mode, the layout, groups) and a
canvas id (`render:shape` → `render:shape.1`). The step is idempotent: a
name or id already in today's form is left alone. It runs last, after every
older step, which read and write the old names.
"""

from __future__ import annotations

from typing import Any

SHAPE = "shape.1"
OLD_SHAPE = "shape"
PLANES = ("XY", "XZ", "YZ", "XW", "YW", "ZW")
# the shape's own keys that kept their name under the new head
_SAME_VIEW = ("bright", "speed", "depth4", "points", "lines", "points_alpha", "lines_alpha",
              "screen_strokes", "frac_detail", "frac_far", "frac_near", "frac_dive",
              "frac_top", "frac_additive", "faces", "faces_opacity", "three_d", "rotate")
# every old id of the shape's → its id today
RENAMES: dict[str, str] = {
    "view.shape": f"{SHAPE}.form",
    **{f"view.{k}": f"{SHAPE}.{k}" for k in _SAME_VIEW},
    **{f"view.plane.{p}": f"{SHAPE}.plane.{p}" for p in PLANES},
    **{f"rot.rate.{p}": f"{SHAPE}.rate.{p}" for p in PLANES},
    **{f"rot.phase.{p}": f"{SHAPE}.phase.{p}" for p in PLANES},
    "rot.reset_w": f"{SHAPE}.reset_w",
    "camera.zoom": f"{SHAPE}.scale",
    "camera.pan.x": f"{SHAPE}.position.x",
    "camera.pan.y": f"{SHAPE}.position.y",
    "camera.yaw": f"{SHAPE}.yaw",
    "camera.pitch": f"{SHAPE}.pitch",
    "camera.reset": f"{SHAPE}.reset",
    "fx.face_map": f"{SHAPE}.face_map",
}
# the window's cut-through: each output's now, never a loadable patch's
CUT_THROUGH = "view.cut_through"
CUT_THROUGH_DROPPED = ("view.cut_through dropped: cut-through is each output's now "
                       "(output.<n>.cut_through, the meta controller's)")
CUT_THROUGH_DORMANT = ("{where} onto view.cut_through left dormant: cut-through is each "
                       "output's now (output.<n>.cut_through)")
# a loadable patch's keys that moved into the shape's state
STATE_KEY = "state"
POSE_KEY, FRACTAL_KEY, DIVE_KEY = "pose", "fractal", "dive"
UNITS_KEY = "units"
OLD_PAN_UNIT = "camera.pan"
_CANVAS = ("render:", "rin:", "rout:", "nin:", "nout:")
# a document's keys that hold words, never an id
_WORDS = ("schema", "name", "note")


def rename(x: Any) -> Any:
    """A param or canvas id in today's form (`RENAMES`; a `param:<id>`
    source; a canvas id naming `shape` names `shape.1`); anything else as
    it is."""
    if not isinstance(x, str):
        return x
    if x in RENAMES:
        return RENAMES[x]
    if x.startswith("param:"):
        return "param:" + rename(x[len("param:"):])
    for pre in _CANVAS:
        if x.startswith(pre):
            head, slash, port = x[len(pre):].partition("/")
            return pre + node(head) + slash + port
    return x


def node(name: Any) -> Any:
    """A wire's `from` (a node's name) in today's form: `shape` → `shape.1`."""
    return SHAPE if name == OLD_SHAPE else name


def end(dst: Any) -> Any:
    """A wire's `to` (`<node>.<port>`) in today's form: `shape.faces` →
    `shape.1.faces`."""
    if not isinstance(dst, str):
        return dst
    head, dot, port = dst.rpartition(".")
    return f"{SHAPE}.{port}" if dot and head == OLD_SHAPE else dst


def _walk(v: Any) -> Any:
    if isinstance(v, str):
        return rename(v)
    if isinstance(v, dict):
        return {rename(k) if isinstance(k, str) else k: _walk(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_walk(x) for x in v]
    return v


def _wire(w: Any) -> Any:
    if not isinstance(w, dict):
        return w
    out = dict(w)
    if "from" in out:
        out["from"] = node(out["from"])
    if "to" in out:
        out["to"] = end(out["to"])
    return out


def _port(p: Any) -> Any:
    if not isinstance(p, dict):
        return p
    out = _wire(p)
    if "was" in out:
        # an inlet's `was` is the node that fed it; an outlet's, the port it fed
        out["was"] = (end if "from" in out else node)(out["was"])
    if "before" in out:
        # an inlet's `before`: the source whose wire came next into the port
        out["before"] = node(out["before"])
    return out


def section(sec: dict) -> dict:
    """A wired frame's section (its `wires` and `keys`) with the shape node
    `shape.1`; the rest as it is."""
    out = dict(sec)
    if isinstance(out.get("wires"), list):
        out["wires"] = [_wire(w) for w in out["wires"]]
    if isinstance(out.get("keys"), list):
        out["keys"] = [node(k) for k in out["keys"]]
    return out


def _node_mode(rows: Any) -> Any:
    if not isinstance(rows, list):
        return rows
    return [{**e, "node": rename(node(e["node"]))} if isinstance(e, dict) and "node" in e
            else e for e in rows]


def _cut_through(out: dict, notes: list[str]) -> None:
    """`view.cut_through` out of the values (said); a row onto it left
    as it is — no param has the id, so it is dormant — and said."""
    values = out.get("values")
    if isinstance(values, dict) and CUT_THROUGH in values:
        out["values"] = {k: v for k, v in values.items() if k != CUT_THROUGH}
        notes.append(CUT_THROUGH_DROPPED)
    for key in ("routes", "desk", "bindings"):
        rows = out.get(key)
        if isinstance(rows, list) and any(isinstance(r, dict) and r.get("target") == CUT_THROUGH
                                          for r in rows):
            notes.append(CUT_THROUGH_DORMANT.format(where=f"a {key} row"))


def _pose(pose: Any) -> Any:
    """A loadable patch's old `pose` (by `rot.phase.<plane>`) by plane name."""
    if not isinstance(pose, dict):
        return pose
    return {k[len("rot.phase."):] if isinstance(k, str) and k.startswith("rot.phase.") else k: v
            for k, v in pose.items()}


def _state(doc: dict, out: dict) -> None:
    """The top-level `pose`, `fractal` and `dive` into the shape's state."""
    moved = {k: doc[k] for k in (POSE_KEY, FRACTAL_KEY, DIVE_KEY) if k in doc}
    if not moved:
        return
    for k in moved:
        out.pop(k, None)
    if POSE_KEY in moved:
        moved[POSE_KEY] = _pose(moved[POSE_KEY])
    state = dict(out.get(STATE_KEY) or {}) if isinstance(out.get(STATE_KEY), dict) else {}
    state[SHAPE] = {**moved, **(state.get(SHAPE) or {})}
    out[STATE_KEY] = state


def _units(out: dict) -> None:
    units = out.get(UNITS_KEY)
    if isinstance(units, dict) and OLD_PAN_UNIT in units:
        out[UNITS_KEY] = {k: v for k, v in units.items() if k != OLD_PAN_UNIT}


def loadable(doc: Any, notes: list[str] | None = None) -> Any:
    """A loadable patch with the shape node `shape.1`, its params
    `shape.1.<key>`, its pose, fractal settings and dive in its state, no
    pan marker, and no `view.cut_through` value (`notes` takes what is
    said). The document itself when nothing changed."""
    if not isinstance(doc, dict):
        return doc
    said: list[str] = []
    out: dict[str, Any] = {}
    for k, v in doc.items():
        if k in _WORDS or k in (POSE_KEY, FRACTAL_KEY, DIVE_KEY, STATE_KEY):
            out[k] = v
        elif k == "graph" and isinstance(v, dict):
            out[k] = section(v)
        elif k == "node_mode":
            out[k] = _node_mode(v)
        else:
            out[k] = _walk(v)
    _cut_through(out, said)
    _state(doc, out)
    _units(out)
    if out == doc:
        return doc
    if notes is not None:
        notes += said
    return out


def fragment(doc: Any, notes: list[str] | None = None) -> Any:
    """A patch (its `wires`, `keys` and `ports`, and every id beside them)
    or a patch of one group in today's form; the patch itself when nothing
    changed."""
    if not isinstance(doc, dict):
        return doc
    said: list[str] = []
    out: dict[str, Any] = {}
    for k, v in doc.items():
        if k in _WORDS:
            out[k] = v
        elif k == "wires" and isinstance(v, list):
            out[k] = [_wire(w) for w in v]
        elif k == "keys" and isinstance(v, list):
            out[k] = [node(x) for x in v]
        elif k == "ports" and isinstance(v, list):
            out[k] = [_port(p) for p in v]
        else:
            out[k] = _walk(v)
    _cut_through(out, said)
    _units(out)
    if out == doc:
        return doc
    if notes is not None:
        notes += said
    return out


def rows(table: Any) -> Any:
    """A bindings table's rows (or any list of rows): each target and
    `param:<id>` source in today's form."""
    return _walk(table)
