"""Helpers shared by the tests of the graph_wired module."""


def wired(*pairs, nodes=()):
    return {"frame": "wired", "nodes": list(nodes),
            "wires": [{"from": a, "to": b} for a, b in pairs]}
