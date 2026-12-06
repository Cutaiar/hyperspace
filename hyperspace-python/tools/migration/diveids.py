"""A saved dive's place along z as its shape's pose, and its turn as the shape's own.

Up to `hyperspace.loadable/25` a shape's saved dive (`state.<shape>.dive`)
kept a place and a turn of its own beside the shape's pose: `z`, the view's
place along the eye's axis, added to the walk before the 4D divide, and
`turn`, the space's turn (a 3×3, row by row) after the pose's orientation.
Today its place along z is the shape's `position.z`, and the space's turn
is the shape's own (`state.<shape>.dive_turn`, the same 3×3), apart from
the orientation params a route may hold. `w` (the place along the fourth
axis, which no param has) and `shift` (the room placement) stay in the dive
as they were.

This step rewrites, for each shape whose state holds a dive:

- `<shape>.position.z` among the values: the dive's `z` added to it;
- the shape's state: the dive's `turn`, while it is not the identity, as
  its `dive_turn`;
- the dive itself: its `z` and `turn` dropped.

Names, notes and labels are never touched, and the step says nothing: it
changes no look. It is idempotent: a dive with no `z` or `turn` is left
alone.
"""

from __future__ import annotations

from typing import Any

import numpy as np

STATE_KEY, DIVE_KEY, TURN_KEY = "state", "dive", "dive_turn"


def _real(x: Any) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and bool(np.isfinite(x))


def _folded(values: dict, sid: str, dive: dict) -> dict:
    out = dict(values)
    z = dive.get("z", 0.0)
    if _real(z) and z:
        key = f"{sid}.position.z"
        was = out.get(key, 0.0)
        out[key] = (float(was) if _real(was) else 0.0) + float(z)
    return out


def _turn(dive: dict) -> list | None:
    turn = dive.get("turn")
    if (isinstance(turn, list) and len(turn) == 9 and all(_real(x) for x in turn)
            and not np.array_equal(np.asarray(turn, dtype=np.float64), np.eye(3).ravel())):
        return [float(x) for x in turn]
    return None


def document(doc: Any) -> Any:
    """A loadable patch with each saved dive's `z` folded into its shape's
    `position.z` and its `turn` the shape's `dive_turn` (the module's rules).
    The document itself when nothing moved."""
    if not isinstance(doc, dict) or not isinstance(doc.get(STATE_KEY), dict):
        return doc
    values = doc.get("values") if isinstance(doc.get("values"), dict) else {}
    state = {}
    for sid, own in doc[STATE_KEY].items():
        dive = own.get(DIVE_KEY) if isinstance(own, dict) else None
        if isinstance(dive, dict) and ("z" in dive or "turn" in dive):
            values = _folded(values, sid, dive)
            turn = _turn(dive)
            own = {**own, DIVE_KEY: {k: v for k, v in dive.items() if k not in ("z", "turn")}}
            if turn is not None:
                own[TURN_KEY] = turn
        state[sid] = own
    if state == doc[STATE_KEY]:
        return doc
    out = {**doc, STATE_KEY: state}
    if values or "values" in doc:
        out["values"] = values
    return out
