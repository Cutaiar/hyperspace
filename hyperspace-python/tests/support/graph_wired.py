"""Helpers the graph wired tests share with other test modules."""


def wired(*pairs, nodes=()):
    """A wired section of `pairs` and `nodes`, with an entry for each
    composite the pairs name and `nodes` does not declare."""
    nodes = list(nodes)
    held = {e.get("instance", 1) for e in nodes if e.get("kind") == "composite"}
    named = set()
    for a, b in pairs:
        for end in (a, b.rpartition(".")[0]):
            head, _, k = end.partition(".")
            if head == "composite" and k.isdigit():
                named.add(int(k))
    nodes += [{"kind": "composite", **({"instance": k} if k != 1 else {})}
              for k in sorted(named - held)]
    return {"frame": "wired", "nodes": nodes,
            "wires": [{"from": a, "to": b} for a, b in pairs]}
