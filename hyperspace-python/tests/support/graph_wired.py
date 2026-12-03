"""Helpers the graph wired tests share with other test modules."""


def wired(*pairs, nodes=()):
    return {"frame": "wired", "nodes": list(nodes),
            "wires": [{"from": a, "to": b} for a, b in pairs]}
