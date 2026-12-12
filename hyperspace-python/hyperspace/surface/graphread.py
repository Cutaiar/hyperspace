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
its lines show; an expanded interface has its analyzers drawn. Each read
says which deck it is of and the name its loaded patch landed as
(`View.landing`), the output pins whose picture is a node of its own
(`View.pin_pictures`), and the render node each node's picture is kept
under (`VNode.picture`). `lines` is what a collapsed node says under its title."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .. import graph as rgraph
from .. import graphview
from . import gamepads, onair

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
    if held is None or held[0] != key or held[3] is not deck:
        slots = surface.outputs if surface.outputs is not None else getattr(deck, "outputs", None)
        view = graphview.build(table, reg, router, devices, render, spec, slots=slots or (),
                               groups=groups, open_clusters=open_ids)
        held = (key, view, graphview.values(view, pad=gamepads.drawn(surface, deck)), deck)
        held[2].pin_pictures = {pin: name for pin in view.pins
                                if (name := graphview.pin_picture(view, pin)) is not None}
        _pictures(held[2])
        kept.pop(at, None)
        kept[at] = held
        while len(kept) > KEPT:
            del kept[next(iter(kept))]
    else:
        graphview.refresh(held[1], reg, router, lambda nid: nid not in opened)
        graphview.refresh_values(held[2], held[1])
    held[2].epoch = surface.epoch_of(deck)
    held[2].landing = (_deck_no(surface, by, deck), (getattr(lp, "landing", None) or (None,))[0])
    return held[2]


def _pictures(view: graphview.View) -> None:
    """Each node of a client's `view` (a group's and a cluster's among them)
    told the render node its picture is kept under (`VNode.picture`)."""
    for n in (*view.nodes, *(m for g in view.groups for m in g.members),
              *(m for c in view.clusters for m in (c.head, *c.members))):
        n.picture = rgraph.picture_of(getattr(n.ref, "name", None) or n.id.partition(":")[2])


def _deck_no(surface: Any, by: Any, deck: Any) -> int:
    """Which of the meta controller's decks `deck` is (1 or 2); 1 with none,
    or with a surface of one deck whose own deck the client is on."""
    decks = getattr(onair.meta_of(surface, by), "decks", None) or ()
    seen = onair.mine(surface, by) if surface.meta is None else deck
    return 2 if len(decks) > 1 and seen is decks[1] else 1


def lines(surface: Any, by: Any, nid: Any) -> list[str] | None:
    """The lines a collapsed node `nid` shows under its title
    (`graphview.summary`), as client `by`'s last read of its deck's graph
    holds it now; None for no node there, or no read yet."""
    held = surface.__dict__.get("graph_reads", {}).get((by.id, id(surface.deck_of(by))))
    n = held[1].node(nid) if held is not None and isinstance(nid, str) else None
    return None if n is None else list(graphview.summary(n))
