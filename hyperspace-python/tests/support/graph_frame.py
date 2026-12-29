"""Helpers the graph frame tests share with other test modules."""

from hyperspace.outputs import OutputDraw, Switches

SIZE = (240, 150)


def w(a, b):
    return {"from": a, "to": b}


def wires_of(pairs):
    return [w(a, b) for a, b in pairs]


def wired(*pairs, nodes=()):
    return {"frame": "wired", "nodes": list(nodes), "wires": wires_of(pairs)}


def views(n=2, **sw):
    return [OutputDraw(Switches(**sw), SIZE) for _ in range(n)]
