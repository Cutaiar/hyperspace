"""Every placed node's pose by its pose params, and every spin by its quaternions.

Up to `hyperspace.loadable/24`, `hyperspace.patch/15` and
`hyperspace.bindings/14` a shape's and a point cloud's turn were two
angles, `<node>.yaw` (about y) then `<node>.pitch` (about x), a point
cloud's place was `cloud.<n>.pan.x` / `.pan.y`, and a shape's saved spin
was six plane angles (its state's `pose`: `{"XY": angle, …}`). Today a
placed node's pose params are `world.POSE_KEYS` — `position.x`, `.y`
(y still positive down), `.z`, and its turn's rotation vector
`orientation.x`, `.y`, `.z` — and a saved spin is the pair of quaternions it
is drawn at (`spin`: `{"ql": […], "qr": […]}`).

This step rewrites:

- a value: the two angles of a node become its orientation's three
  (the rotation vector of the turn yaw about y, then pitch about x:
  `view.turn_of`), where the yaw stood; a point cloud's pan its position;
- a reference (`REFS`: a row's or route's ends and its `scale`, a macro or
  modifier subscriber's param, a sink's `param:<id>` source, in every
  section, a bindings row's, a device's send): `yaw` → `orientation.y`,
  `pitch` → `orientation.x` (each alone is the same turn), `pan.*` →
  `position.*`;
- each shape's state: its `pose` angles become its `spin`, the planes
  turned one by one in `PLANES`' order (`geometry.rot_matrix` of them),
  its quaternions rounded as a save rounds them; a compound shape's layers
  each their own pair, at their fraction of the angles (a 3D layer's W
  planes left out), as `ShapeState.saved_layers` keeps them;
- in a loadable patch, a shape's fractal settings among the values
  (`<shape>.frac_detail`, `.frac_far`, `.frac_near`, `.frac_dive`: a shape
  after the first saved them there) move into its state's `fractal`, where
  a load reads them, whatever its shape: they apply once it is a fractal.
  A patch holds no state: its settings stay among its values.

Names, notes and labels are never touched, and the step says nothing: it
changes no look. It is idempotent: a document already in today's form is
left alone.
"""

from __future__ import annotations

import math
import re
from typing import Any

import numpy as np

from hyperspace.geometry import PLANE_NAMES, SHAPES, is_3d, spin_keys
from hyperspace.view import orientation_of
from hyperspace.world import pair_turn, plane_turn

from .slotids import REFS

# a placed node's turn and a point cloud's place, by their old keys
_TURN = re.compile(r"((?:shape|cloud)\.[1-9][0-9]*)\.(yaw|pitch)")
_PAN = re.compile(r"(cloud\.[1-9][0-9]*)\.pan\.([xy])")
AXIS = {"yaw": "y", "pitch": "x"}
# a document's keys that hold words, never an id
_WORDS = ("schema", "name", "note")
STATE_KEY, OLD_KEY, SPIN_KEY, FRACTAL_KEY = "state", "pose", "spin", "fractal"
SPIN_PLACES = 9
FRACTAL_KEYS = ("detail", "far", "near", "dive")
_FRACTAL = re.compile(r"(shape\.[1-9][0-9]*)\.frac_(detail|far|near|dive)")


def rename(x: Any) -> Any:
    """A param id (or a `param:<id>` source) in today's form: a placed
    node's `yaw` its `orientation.y`, its `pitch` its `orientation.x`, a
    point cloud's `pan.*` its `position.*`; anything else as it is."""
    if not isinstance(x, str):
        return x
    if x.startswith("param:"):
        return "param:" + rename(x[len("param:"):])
    m = _TURN.fullmatch(x)
    if m is not None:
        return f"{m.group(1)}.orientation.{AXIS[m.group(2)]}"
    m = _PAN.fullmatch(x)
    if m is not None:
        return f"{m.group(1)}.position.{m.group(2)}"
    return x


def old(x: Any) -> bool:
    """Whether `x` names a param this step renames."""
    return rename(x) != x


def orientation(yaw: float, pitch: float) -> list[float]:
    """The rotation vector (x, y, z) of the turn `yaw` about y, then
    `pitch` about x: what the two angles turned a node by."""
    return orientation_of(float(yaw), float(pitch))


def _pair(angles, f: float = 1.0, flat: bool = False) -> dict:
    pair = (np.array([0.0, 0.0, 0.0, 1.0]), np.array([0.0, 0.0, 0.0, 1.0]))
    for p, a in enumerate(angles):
        if a and not (flat and p >= 3):
            one = [0.0] * 6
            one[p] = f * a
            pair = pair_turn(pair, plane_turn(one))
    return {"ql": [round(float(v), SPIN_PLACES) + 0.0 for v in pair[0]],
            "qr": [round(float(v), SPIN_PLACES) + 0.0 for v in pair[1]]}


def spin(pose: Any, form: Any = None) -> dict | None:
    """A saved spin's six plane angles (`{"XY": angle, …}`) as its pair of
    quaternions, the planes turned one by one in `PLANES`' order, and, a
    compound `form`'s, each layer's own pair at its fraction of the angles
    (`layers`); None for anything that is not six numbers."""
    if not isinstance(pose, dict):
        return None
    angles = []
    for plane in PLANE_NAMES:
        v = pose.get(plane)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            return None
        angles.append(float(v))
    known = isinstance(form, int) and not isinstance(form, bool) and 0 <= form < len(SHAPES)
    flat = bool(known and is_3d(form))
    out = _pair(angles, 1.0, flat)
    if known and SHAPES[form].layers:
        layers = [{"spin": float(f), "flat": bool(fl), **_pair(angles, f, fl)}
                  for f, fl in spin_keys(form) if (f, fl) != (1.0, flat)]
        if layers:
            out["layers"] = layers
    return out


def _values(v: Any) -> Any:
    if isinstance(v, list):
        return [[rename(e[0]), *e[1:]] if isinstance(e, list) and e and isinstance(e[0], str)
                else e for e in v]
    if not isinstance(v, dict):
        return v
    turns: dict[str, dict[str, float]] = {}
    for k, x in v.items():
        m = _TURN.fullmatch(k) if isinstance(k, str) else None
        if m is not None and isinstance(x, (int, float)) and not isinstance(x, bool):
            turns.setdefault(m.group(1), {})[m.group(2)] = float(x)
    out: dict = {}
    for k, x in v.items():
        m = _TURN.fullmatch(k) if isinstance(k, str) else None
        if m is not None and m.group(1) in turns:
            node = m.group(1)
            if f"{node}.orientation.x" not in out:
                got = turns[node]
                r = orientation(got.get("yaw", 0.0), got.get("pitch", 0.0))
                for axis, rv in zip("xyz", r, strict=True):
                    out[f"{node}.orientation.{axis}"] = rv
            continue
        out[rename(k)] = x
    return out


def _refs(v: Any) -> Any:
    if isinstance(v, list):
        return [_refs(x) for x in v]
    if not isinstance(v, dict):
        return v
    return {k: (rename(x) if k in REFS and isinstance(x, str) else _refs(x))
            for k, x in v.items()}


def _state(v: Any, values: dict) -> Any:
    if not isinstance(v, dict):
        return v
    out = {}
    for sid, own in v.items():
        if isinstance(own, dict) and OLD_KEY in own:
            got = spin(own[OLD_KEY], values.get(f"{sid}.form"))
            own = {(SPIN_KEY if k == OLD_KEY else k): (got if k == OLD_KEY else x)
                   for k, x in own.items()}
            if got is None:
                own.pop(SPIN_KEY)
        out[sid] = own
    return out


def _fractals(doc: dict) -> dict:
    """`doc` with each shape's fractal settings among its values moved into
    its state's `fractal` (the state's own kept)."""
    values = doc.get("values")
    if not isinstance(values, dict):
        return doc
    found: dict[str, dict] = {}
    for k, x in values.items():
        m = _FRACTAL.fullmatch(k) if isinstance(k, str) else None
        if m is not None:
            found.setdefault(m.group(1), {})[m.group(2)] = x
    if not found:
        return doc
    out = dict(doc)
    out["values"] = {k: x for k, x in values.items()
                     if not (isinstance(k, str) and _FRACTAL.fullmatch(k))}
    state = dict(out.get(STATE_KEY) or {})
    for sid, got in found.items():
        own = dict(state.get(sid) or {})
        own[FRACTAL_KEY] = {k: got[k] for k in FRACTAL_KEYS if k in got} | dict(
            own.get(FRACTAL_KEY) or {})
        state[sid] = own
    if state:
        out[STATE_KEY] = state
    return out


def _key(k: str, v: Any, values: dict) -> Any:
    if k in _WORDS:
        return v
    if k == "values":
        return _values(v)
    if k == STATE_KEY:
        return _state(v, values)
    if k in ("graph", "wires", "keys", "ports", "layout", "nodes", "groups", "media",
             "units", "bus"):
        return v
    return _refs(v)


def document(doc: Any, *, fractals: bool = True) -> Any:
    """A loadable patch or a patch with every placed node's pose named by
    its pose params and every saved spin by its quaternions (the module's
    rules). `fractals`: a shape's fractal settings among the values move into
    its state, as a loadable patch keeps them; a patch, which holds no state,
    keeps them among its values. The document itself when nothing moved."""
    if not isinstance(doc, dict):
        return doc
    moved = _fractals(doc) if fractals else doc
    values = moved.get("values") if isinstance(moved.get("values"), dict) else {}
    out = {k: _key(k, v, values) for k, v in moved.items()}
    return out if out != doc else doc
