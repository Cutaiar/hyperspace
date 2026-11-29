"""Helpers for the switch tests: a section builder, an empty view state and
a centre-of-frame mean."""

from __future__ import annotations

from support.graph_faces import Still, _media, _rgba  # noqa: F401

BLUE = (0, 0, 255)


def section(*pairs, nodes=()):
    return {"nodes": list(nodes), "wires": [{"from": a, "to": b} for a, b in pairs]}


def _empty(select=None, **kw):
    from hyperspace.view import ViewState

    s = ViewState(lines=False, points=False, faces=False, **kw)
    s.switch = dict(select or {})
    return s


def _centre(px, d=4):
    h, w = px.shape[:2]
    return px[h // 2 - d: h // 2 + d, w // 2 - d: w // 2 + d, :3].reshape(-1, 3).mean(axis=0)


