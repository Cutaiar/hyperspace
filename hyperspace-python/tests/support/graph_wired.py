"""Helpers the graph wired tests share with other test modules."""


def wired(*pairs, nodes=()):
    """A wired section of `pairs` and `nodes`, with an entry for each
    composite and each scene past the first the pairs name and `nodes` does
    not declare."""
    nodes = list(nodes)
    for kind, first in (("composite", 1), ("scene", 2)):
        held = {e.get("instance", 1) for e in nodes if e.get("kind") == kind}
        named = set()
        for a, b in pairs:
            for end in (a, b.rpartition(".")[0]):
                head, _, k = end.partition(".")
                if head == kind and k.isdigit() and int(k) >= first:
                    named.add(int(k))
        nodes += [{"kind": kind, **({"instance": k} if k != 1 else {})}
                  for k in sorted(named - held)]
    return {"frame": "wired", "nodes": nodes,
            "wires": [{"from": a, "to": b} for a, b in pairs]}
