"""The wired frame's shared words: the factory frame, the pins its hidden
edges are wired from, and the names a folded look-back, dream or hands
overlay takes on GRAPH.

Pure data: it reads dicts and `graph.GraphSpec`, touches no params, and
nothing here draws.
"""

from __future__ import annotations

import functools
from typing import Any

from . import graph as G

# the scene's pins the hidden edges are wired from: its depth (a
# composite laid `depth`) and its cover (the look-back's)
DEPTH_PIN = "scene.depth"
COVER_PIN = "scene.cover"
# the GRAPH group a look-back's or a dream's parts are folded in
LB_GROUP = "trail"
DREAM_GROUP = "dream"
# the GRAPH group the hands laid over a picture are folded in
HANDS_GROUP = G.HANDS_GROUP
# how opaque the hands-over starter lays the hands and their guide on: the
# over alpha of the composites it spawns
HANDS_ALPHA = 0.5
# the dream's key on its Resize: black is clear on the peak, linear, from 0
# to a quarter, premultiplied (keep colour off), so a dream with no result
# leaves its picture as it was
DREAM_KEY = {"measure": 0, "level": 0.0, "soft": 0.25, "keep": False, "feather": 0.0,
             "invert": False, "ramp": 1}
DREAM_SIZE = 5     # the dream's Resize: `view.RESIZE_SIDES[5]`, 512 on the long side
DREAM_LEVEL = 0.7  # the level of the dream's Fade: how much of it is laid over its input

# what a renderer with no loadable patch draws: the shape in the scene, the
# hands in a scene of their own (`scene.2`) laid over it by one composite
# and their guide by a second, every output reading All outputs
FACTORY_SECTION: dict[str, Any] = {
    "frame": "wired",
    "nodes": [{"kind": "hands"}, {"kind": "camera"}, {"kind": "scene", "instance": 2},
              {"kind": "composite"}, {"kind": "composite", "instance": 2}],
    "wires": [{"from": "camera.1", "to": "scene.camera"},
              {"from": "shape.1", "to": "scene.geometry"},
              {"from": "pattern.1", "to": "shape.1.faces"},
              {"from": "hands.1", "to": "scene.2.geometry"},
              {"from": "hands.1", "to": "hands.1.guide.hands"},
              {"from": "scene", "to": "composite.1.under"},
              {"from": "scene.2", "to": "composite.1.over"},
              {"from": "composite.1", "to": "composite.2.under"},
              {"from": "hands.1.guide", "to": "composite.2.over"},
              {"from": "composite.2", "to": "output.all.image"}]}


overlay_composites = G.overlay_composites


@functools.cache
def factory_wiring() -> G.Wiring:
    """The factory frame (`FACTORY_SECTION`) as the `Wiring` a renderer takes."""
    return G.read_graph(FACTORY_SECTION).wiring()


def wire(src: str, dst: str) -> dict:
    """A section's wire, `src` into `dst`."""
    return {"from": src, "to": dst}


def named(kind: str, n: int) -> str:
    """Instance `n` of a node `kind`: `composite.1`, `hands.1`, an effect
    file's `fade.1` by the id rule (`graph.node_name`), else `scene`,
    `scene.2`."""
    if kind in (*G.ID_RULE_KINDS, G.HANDS_KIND) \
            or G.wire_node_kind(G.node_name(kind, 1)) == "effect":
        return G.node_name(kind, n)
    return kind if n == 1 else f"{kind}.{n}"


def src_into(wires, dst: str) -> str | None:
    """What the first of `wires` into `dst` comes from, None for none."""
    return next((w.src for w in wires if w.dst == dst), None)


def _held(spec: G.GraphSpec, kind: str) -> set[int]:
    """The instances of `kind` (`composite`) `spec` holds: by an entry or
    by a wire's end."""
    got = {o.n for k, o in spec.others if k == kind}
    for name in (x for w in spec.wires for x in (w.src, w.node)):
        head, _, n = name.partition(".")
        if head == kind and (not n or n.isdigit()):
            got.add(int(n) if n else 1)
    return got


def next_composite(spec: G.GraphSpec) -> int:
    """The lowest composite instance no entry or wire of `spec` holds, so a
    new composite is numbered the same every time."""
    held = _held(spec, "composite")
    return next(k for k in range(1, len(held) + 2) if k not in held)


def next_slots(spec: G.GraphSpec, run: list[str]) -> tuple[list[dict], list[str]]:
    """A new slot of each effect of `run`, in order: (the effect entries
    that declare them — each effect's entry with its `slots` one up,
    `merge_entries` joins them to a section — and the slots' names). An
    effect at `graph.MAX_SLOTS` is a ValueError, in words."""
    have = {e.name: e for e in spec.effects}
    entries: dict[str, dict] = {}
    names: list[str] = []
    for name in run:
        at = have.get(name)
        if name in entries:
            k = entries[name]["slots"] + 1
        else:
            k = (at.slots if at is not None else 1) + 1
        file, n = G.split_instance(name)
        e = G.EffectAt(file, n, slots=k)          # (raises past MAX_SLOTS, in words)
        entry = {"kind": "effect", "file": file, **({"instance": n} if n != 1 else {}),
                 "slots": e.slots}
        entries[name] = entry
        names.append(G.slot_name(name, k))
    return list(entries.values()), names


def merge_entries(nodes: list, adds: list) -> list:
    """Section `nodes` with entries `adds` joined: an effect entry
    for an instance the nodes already declare raises that entry's `slots`
    to the added one's (the rest of the entry as it is); any other is
    appended. A new list; the entries in it are new dicts where changed."""
    out = list(nodes)
    for add in adds:
        if add.get("kind") == "effect":
            key = (add.get("file"), add.get("instance", 1))
            i = next((i for i, e in enumerate(out) if isinstance(e, dict)
                      and e.get("kind") == "effect"
                      and (e.get("file"), e.get("instance", 1)) == key), None)
            if i is not None:
                slots = max(out[i].get("slots", 1), add.get("slots", 1))
                out[i] = {**out[i], **({"slots": slots} if slots != 1 else {})}
                continue
        out.append(add)
    return out
