"""Helpers shared by the tests of the graph_frame module."""

from __future__ import annotations

from hyperspace.outputs import Switches, View

SIZE = (240, 150)


def w(a, b):
    return {"from": a, "to": b}


def wires_of(pairs):
    return [w(a, b) for a, b in pairs]


def wired(*pairs, nodes=()):
    return {"frame": "wired", "nodes": list(nodes), "wires": wires_of(pairs)}


def views(n=2, **sw):
    return [View(Switches(**sw), SIZE) for _ in range(n)]
