"""GRAPH's read: a client's deck's graph as values (`Surface.graph`).

The edit layer builds the deck's view (`graphview.build`) from its table,
registry, router, device registry, the renderer's last graph and the loaded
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
(`View.landing`), its two layout maps as values (`View.layouts`: the loaded
patch's and the meta controller's, `library.layout_map`), the output pins whose
picture is a node of its own
(`View.pin_pictures`), and the render node each node's picture is kept
under (`VNode.picture`). `lines` is what a collapsed node says under its title.

A group of it is read beside it by value (`group`: what it waits for, its
boundary in words, a spawn's renames and open pins), and what its take-over
chip would do (`take_over`).

`read_json` is the same read for a client in another process: the view as
JSON (`graphmodel.view_json`) when its shape is new to the client, else only
the readings that moved, else nothing (`graphmodel.Held` is the client's
side).

`dive(surface, by, name)` is where the view of shape node `name` is
inside its fractal, as values: what the shape's side pane says of it."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .. import devices as devmod
from .. import graph as rgraph
from .. import graphmodel, graphview
from ..library import layout_map
from . import gamepads, onair

# the most views kept, one per client and deck: a client that went is let go
KEPT = 8


def device_list(surface: Any, deck: Any) -> Any:
    """The device registry the canvas draws a node per device of: the one
    the app handed the surface, else the deck's (`device_list` on a deck over
    a panel: the registry the panel holds); None for none."""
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
    gs = getattr(lp, "graph", None)
    spec = getattr(gs, "spec", None)
    groups = getattr(lp, "groups", None)
    meta_groups = getattr(getattr(getattr(lp, "lib", None), "meta_state", None), "meta_groups", None) or {}
    opened = frozenset(opened)
    open_ids = graphview.interfaces(devices, opened)
    key = (graphview.key(table, reg, router, devices, render, spec), graphview.groups_key(groups), open_ids,
           repr(sorted(meta_groups.items())))
    kept = surface.__dict__.setdefault("graph_reads", {})
    at = (by.id, id(deck))
    held = kept.get(at)
    surface.__dict__.setdefault("graph_opened", {})[at] = opened
    if held is None or held[0] != key or held[3] is not deck:  # DEBT: graph-built-whole-on-a-shape-change
        slots = surface.outputs if surface.outputs is not None else getattr(deck, "outputs", None)
        reuse = (held[4] if held is not None and len(held) > 4 and held[3] is deck
                 else graphview.Reuse())
        view = graphview.build(table, reg, router, devices, render, spec, slots=slots or (),
                               groups=groups, open_clusters=open_ids, meta_groups=meta_groups,
                               reuse=reuse)
        clouds = rgraph.cloud_roles(getattr(getattr(gs, "renderer", None), "cloud_source", None))
        held = (key, view, graphview.values(view, pad=gamepads.drawn(surface, deck), clouds=clouds,
                                            reuse=reuse),
                deck, reuse)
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
    held[2].layouts = (layout_map(lp), layout_map(getattr(getattr(lp, "lib", None), "meta_state", None)))
    held[2].landing = (_deck_no(surface, by, deck), (getattr(lp, "landing", None) or (None,))[0])
    return held[2]


def read_json(surface: Any, by: Any, deck: Any, opened: Iterable[str],
              since: Any = None) -> dict[str, Any] | None:
    """`read` as JSON for a client in another process, sent only as far as it
    moved since what the client holds (`since`: [shape, serial], from its
    `graphmodel.Held`): the whole view (``view``) when the client holds
    another shape (or none), the readings that moved (``readings``,
    `graphmodel.readings_diff`) when its shape holds, nothing more when
    nothing moved. Each answer says the ``shape`` (the view's number, new at
    each build) and ``serial`` (moved by each read that moved a reading).
    None while the deck has no router."""
    view = read(surface, by, deck, opened)
    if view is None:
        return None
    sent = surface.__dict__.setdefault("graph_sent", {})
    at = (by.id, id(deck))
    held = sent.get(at)
    if held is None or held["view"] is not view:
        surface.graph_shapes = surface.__dict__.get("graph_shapes", 0) + 1
        tables = graphmodel.Tables(view)
        held = {"view": view, "shape": surface.graph_shapes, "serial": 0, "tables": tables,
                "readings": graphmodel.view_readings(view, tables), "was": None}
        sent.pop(at, None)
        sent[at] = held
        while len(sent) > KEPT:
            del sent[next(iter(sent))]
    else:
        now = graphmodel.view_readings(view, held["tables"])
        if now != held["readings"]:
            held["was"], held["readings"] = held["readings"], now
            held["serial"] += 1
    shape, serial = held["shape"], held["serial"]
    out: dict[str, Any] = {"shape": shape, "serial": serial}
    if since == [shape, serial]:
        return out
    if isinstance(since, list) and since[:1] == [shape]:
        was = held["was"] if since == [shape, serial - 1] else None
        out["readings"] = graphmodel.readings_diff(was, held["readings"])
        return out
    out["view"] = graphmodel.view_json(view, held["tables"])    # DEBT: graph-json-whole-on-the-frame
    return out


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


def _entry(deck: Any, gid: str) -> dict | None:
    """The loaded patch's entry of group `gid` (a spawn's ``ports`` and
    ``renames`` too), or None."""
    lp = getattr(deck, "loaded_patch", None)
    return next((g for g in getattr(lp, "groups", None) or () if g.get("id") == gid), None)


def group(surface: Any, by: Any, deck: Any, gid: str) -> dict[str, Any] | None:
    """Group `gid` of `deck`'s graph as values: ``waits`` (what its members'
    rows wait for, "waits for apc40 (lost): K1"; "" with every device there
    or no device registry), ``words`` (its boundary, `graphview.group_words`),
    ``kept`` (the rows a spawn's sheet kept for the loaded patch, in words),
    ``renames`` (a spawn's fresh ids) and ``open`` (a spawn's pins still open,
    `graphview.open_ports`). Over the view the client last read (else one
    read with nothing expanded); None: no such group drawn."""
    held = surface.__dict__.get("graph_reads", {}).get((by.id, id(deck)))
    view = held[1] if held is not None and held[3] is deck else None
    if view is None:
        read(surface, by, deck, ())
        held = surface.__dict__.get("graph_reads", {}).get((by.id, id(deck)))
        view = held[1] if held is not None else None
    g = view.group(gid) if view is not None else None
    if view is None or g is None:
        return None
    entry = _entry(deck, gid) or {}
    router, devs = getattr(deck, "router", None), device_list(surface, deck)
    waits = "" if router is None or devs is None else devmod.want_words(
        devmod.wants_for(router.table, devs, graphview.group_params(g)))
    spec = getattr(getattr(getattr(deck, "loaded_patch", None), "graph", None), "spec", None)
    return {"waits": waits, "words": graphview.group_words(view, g),
            "kept": [graphview.kept_words(r) for r in g.kept_by_host],
            "renames": dict(entry.get("renames") or {}),
            "open": graphview.open_ports(spec, entry)}


def take_over(surface: Any, by: Any, deck: Any, gid: str) -> dict[str, Any] | None:
    """What group `gid`'s take-over chip would do (`graphview.take_over_values`,
    a window by its name), or None: no chip. Read afresh only when the
    section, the groups or the windows' names moved
    (a trial read is not paid every frame); a press is checked again as it
    lands."""
    lp = getattr(deck, "loaded_patch", None)
    spec = getattr(getattr(lp, "graph", None), "spec", None)
    if spec is None:
        return None
    slots = surface.outputs if surface.outputs is not None else getattr(deck, "outputs", None)
    slots = slots or ()
    kept = surface.__dict__.setdefault("take_over_reads", {})
    at = (by.id, id(deck))
    key = (gid, graphview.groups_key(getattr(lp, "groups", None)),
           tuple(str(getattr(s, "name", s)) for s in slots))
    held = kept.get(at)
    if held is not None and held[0] is spec and held[1] == key:
        return held[2]
    e = surface.spawn_edit(deck)
    e.slots = slots                     # (a window's name, in the chip's words)
    got = graphview.take_over_values(e.take_over_of(gid))
    kept.pop(at, None)
    kept[at] = (spec, key, got)
    while len(kept) > KEPT:
        del kept[next(iter(kept))]
    return got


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
def dive(surface: Any, by: Any, name: str) -> dict[str, Any] | None:
    """Where the view of shape node `name` on `by`'s deck is inside its
    fractal (`fractal.Dive`): ``path``, the cell of each level taken on the
    way in, outermost first, and whether a grab holds the space (``inside``);
    None for no such node or no dive."""
    nodes = getattr(getattr(surface.deck_of(by), "view", None), "nodes", None)
    got = getattr(nodes.get(name), "dive", None) if isinstance(nodes, dict) else None
    if got is None:
        return None
    return {"path": [int(k) for k in got.path], "inside": bool(got.inside)}
