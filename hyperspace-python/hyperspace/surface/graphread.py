"""GRAPH's read: a client's deck's graph as values (`Surface.graph`).

The edit layer builds the deck's view (`graphview.build`) from its table,
registry, router, device list, the renderer's last graph and the loaded
patch's graph section and groups, and a client is handed its copy as
values (`graphview.values`: no live object, each node's and cable's `ref`
a value). Both are kept per client and deck, and built again only when
what they are made of moves (`graphview.key`, the groups' key, the
interfaces the client expanded); every other read refreshes the readings
(`graphview.refresh`, `refresh_values`) on the copy the engine keeps and
hands out: the client reads it and writes nothing into it. The nodes the
client has expanded (`opened`) are read whole, a collapsed node only what
its lines show; an expanded interface has its analyzers drawn."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .. import graphview
from . import gamepads

# the most views kept, one per client and deck: a client that went is let go
KEPT = 8


def device_list(surface: Any, deck: Any) -> Any:
    """The device list the canvas draws a node per device of: the one the
    app handed the surface, else the deck's (`device_list` on a deck over a
    panel: the list the panel holds); None for none."""
    if surface.devices is not None:
        return surface.devices
    if hasattr(deck, "device_list"):
        return deck.device_list
    return getattr(deck, "devices", None)


def read(surface: Any, by: Any, deck: Any, opened: Iterable[str]) -> graphview.View | None:
    """`deck`'s graph as client `by` reads it (the module's docstring), its
    nodes `opened` expanded; None while the deck has no router."""
    router = getattr(deck, "router", None)
    if router is None:
        return None
    table, reg = router.table, deck.reg
    devices = device_list(surface, deck)
    render = getattr(getattr(deck, "renderer", None), "_graph", None)
    lp = getattr(deck, "loaded_patch", None)
    spec = getattr(getattr(lp, "graph", None), "spec", None)
    groups = getattr(lp, "groups", None)
    opened = frozenset(opened)
    open_ids = graphview.interfaces(devices, opened)
    key = (graphview.key(table, reg, router, devices, render, spec), graphview.groups_key(groups), open_ids)
    kept = surface.__dict__.setdefault("graph_reads", {})
    at = (by.id, id(deck))
    held = kept.get(at)
    surface.__dict__.setdefault("graph_opened", {})[at] = opened
    if held is None or held[0] != key or held[3] is not deck:
        slots = surface.outputs if surface.outputs is not None else getattr(deck, "outputs", None)
        view = graphview.build(table, reg, router, devices, render, spec, slots=slots or (),
                               groups=groups, open_clusters=open_ids)
        held = (key, view, graphview.values(view, pad=gamepads.drawn(surface, deck)), deck)
        kept.pop(at, None)
        kept[at] = held
        while len(kept) > KEPT:
            del kept[next(iter(kept))]
    else:
        graphview.refresh(held[1], reg, router, lambda nid: nid not in opened)
        graphview.refresh_values(held[2], held[1])
    held[2].epoch = surface.epoch_of(deck)
    return held[2]


def live(surface: Any, by: Any, deck: Any) -> graphview.View | None:
    """The edit layer's own view of `deck` that client `by`'s last read was
    made from (its nodes expanded as that read asked), brought up to date:
    its cables and nodes have the ids the client's copy names, and their
    `ref`s are the live objects the edit layer's writes take. None while
    the deck has no router. Never handed to a client."""
    opened = surface.__dict__.get("graph_opened", {}).get((by.id, id(deck)), frozenset())
    if read(surface, by, deck, opened) is None:
        return None
    return surface.__dict__["graph_reads"][(by.id, id(deck))][1]
