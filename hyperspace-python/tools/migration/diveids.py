"""A saved dive's place and turn as its shape's pose.

Up to `hyperspace.loadable/25` a shape's saved dive (`state.<shape>.dive`)
kept a place and a turn of its own beside the shape's pose: `z`, the view's
place along the eye's axis, added to the walk before the 4D divide, and
`turn`, the space's turn (a 3×3, row by row) after the pose's orientation.
Today the dive is the pose: its place along z is the shape's `position.z`,
and its turn is part of the shape's orientation. `w` (the place along the
fourth axis, which no param has) and `shift` (the room placement) stay in
the dive as they were.

This step rewrites, for each shape whose state holds a dive:

- `<shape>.position.z` among the values: the dive's `z` added to it;
- `<shape>.orientation.x`, `.y`, `.z`: the rotation vector of the dive's
  turn composed before the orientation's (the drawn turn, dive · pose), the
  short way round;
- the dive itself: its `z` and `turn` dropped.

Names, notes and labels are never touched, and the step says nothing: it
changes no look. It is idempotent: a dive with no `z` or `turn` is left
alone.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from hyperspace.world import qexp, qlog, quat_of, rot3

STATE_KEY, DIVE_KEY = "state", "dive"
AXES = "xyz"


def _real(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and bool(np.isfinite(x))


def _turn(values: dict, sid: str) -> np.ndarray:
    r = [values.get(f"{sid}.orientation.{a}", 0.0) for a in AXES]
    r = [float(x) if _real(x) else 0.0 for x in r]
    return rot3(qexp(r))


def _folded(values: dict, sid: str, dive: dict) -> dict:
    out = dict(values)
    z = dive.get("z", 0.0)
    if _real(z) and z:
        key = f"{sid}.position.z"
        was = out.get(key, 0.0)
        out[key] = (float(was) if _real(was) else 0.0) + float(z)
    turn = dive.get("turn")
    if (isinstance(turn, list) and len(turn) == 9 and all(_real(x) for x in turn)):
        D = np.asarray(turn, dtype=np.float64).reshape(3, 3)
        if not np.allclose(D, np.eye(3), atol=0.0):
            q = quat_of(D @ _turn(values, sid))
            r = qlog(q if q[3] >= 0.0 else -q)
            for a, x in zip(AXES, r, strict=True):
                out[f"{sid}.orientation.{a}"] = float(x) + 0.0
    return out


def document(doc: Any) -> Any:
    """A loadable patch with each saved dive's `z` and `turn` folded into its
    shape's pose params (the module's rules). The document itself when
    nothing moved."""
    if not isinstance(doc, dict) or not isinstance(doc.get(STATE_KEY), dict):
        return doc
    values = doc.get("values") if isinstance(doc.get("values"), dict) else {}
    state = {}
    for sid, own in doc[STATE_KEY].items():
        dive = own.get(DIVE_KEY) if isinstance(own, dict) else None
        if isinstance(dive, dict) and ("z" in dive or "turn" in dive):
            values = _folded(values, sid, dive)
            own = {**own, DIVE_KEY: {k: v for k, v in dive.items() if k not in ("z", "turn")}}
        state[sid] = own
    if state == doc[STATE_KEY]:
        return doc
    out = {**doc, STATE_KEY: state}
    if values or "values" in doc:
        out["values"] = values
    return out
