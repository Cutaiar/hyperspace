"""Helpers of the switch tests: the graph section builder, the empty view
state and the centre-colour reader."""

from __future__ import annotations

from hyperspace.view import SHAPE, ShapeState
from support.graph_faces import Still, _media, _rgba  # noqa: F401

BLUE = (0, 0, 255)


def section(*pairs, nodes=()):
    return {"nodes": list(nodes), "wires": [{"from": a, "to": b} for a, b in pairs]}


def _empty(select=None, **kw):
    from hyperspace.view import SwitchState, ViewState

    s = ViewState(**kw, nodes={SHAPE: ShapeState(lines=False, points=False, faces=False)})
    s.nodes.update({name: SwitchState(k) for name, k in (select or {}).items()})
    return s


def _centre(px, d=4):
    h, w = px.shape[:2]
    return px[h // 2 - d: h // 2 + d, w // 2 - d: w // 2 + d, :3].reshape(-1, 3).mean(axis=0)
