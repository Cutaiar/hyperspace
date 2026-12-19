"""Random edits a client makes to GRAPH, and the check that a view built
again from what a client's last build kept equals one built whole."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from hyperspace import graphmodel, library, routing, surface
from hyperspace.routing import Owned
from hyperspace.surface import Command

# what a random edit does: a route on, off, enabled or not, a modifier put in
# it; a node added or dropped; a group made, let go, renamed, opened; another
# patch loaded (a new layout serial); undo and redo; other nodes opened; a
# wire of the loaded patch's taken off and put back; an effect switched; a
# modifier's input; a macro's subscriber; a desk row put on and taken off;
# frames with nothing edited
EDITS = ("route", "unroute", "enable", "insert_modifier", "add_node", "drop", "group",
         "ungroup", "rename_group", "open_group", "load", "undo", "undo", "redo", "open",
         "unwire", "wire", "switch", "modifier_input", "add_sub", "desk", "undesk", "frames")


def _free(r: Any) -> list[str]:
    taken = {b.target for b in r.table.bindings}
    return sorted(p.id for p in r.reg if p.modulatable and p.id not in taken and not p.alias)


def _modifiers(r: Any) -> list:
    mods = getattr(r.table, "modifiers", None) or ()
    return list(mods.values() if isinstance(mods, dict) else mods)


def edit(r: Any, rng: Any, opened: list[str], step: Callable[[], None], others: list[str],
         settle: int, heard: list | None = None) -> list[str]:
    """One random edit of `EDITS` on engine `r` (its `api`, `me`, `cd`,
    `table`, `reg`, `loaded_patch`), landed and `settle` frames (`step`)
    run; `others` the loadable patches a load may land. Returns the nodes
    the client has opened after it. An edit the engine refuses is no edit;
    `heard` is told each batch's (kind, whether it landed)."""
    view = r.api.graph(r.me, opened)
    kind = rng.choice(EDITS)
    cmd = None
    routes = [c for c in view.cables if c.kind == "route"]
    if kind == "route":
        free = _free(r)
        if free:
            cmd = Command("route", rng.choice(free), {"source": f"lfo:{rng.randrange(4)}", "depth": 0.3})
    elif kind == "unroute" and routes:
        row = rng.choice(routes).ref
        cmd = Command("unroute", row.target, {"source": row.source})
    elif kind == "enable" and routes:
        row = rng.choice(routes).ref
        cmd = Command("enable", row.target, {"source": row.source, "on": rng.random() < 0.5})
    elif kind == "insert_modifier" and routes:
        cmd = Command("insert_modifier", rng.choice(routes).id, {"kind": "smooth"})
    elif kind == "add_node":
        cmd = Command("add_node", "modifier", {"of": rng.choice(("smooth", "scale"))})
    elif kind == "drop":
        ids = [n.id for n in view.nodes if n.id.startswith("render:") or n.kind == "modifier"]
        if ids:
            cmd = Command("drop", rng.choice(ids))
    elif kind == "group":
        frame = [n.id for n in view.nodes if n.id.startswith("render:")]
        if frame:
            cmd = Command("group", "", {"nodes": rng.sample(frame, min(len(frame), rng.randint(1, 2)))})
    elif kind in ("ungroup", "rename_group", "open_group") and view.groups:
        gid = rng.choice(view.groups).id
        cmd = (Command("ungroup", gid) if kind == "ungroup"
               else Command("rename_group", gid, {"name": f"g{rng.randrange(100)}"})
               if kind == "rename_group" else Command("open_group", gid, {"on": rng.random() < 0.5}))
    elif kind == "load" and others:
        here = (r.loaded_patch.landing or (None,))[0]
        names = [n for n in others if n != here]
        if names:
            cmd = Command("load", library.LOADABLE, {"name": rng.choice(names), "air": True})
    elif kind in ("undo", "redo"):
        cmd = Command(kind)
    elif kind == "open":
        ids = sorted(n.id for n in view.nodes)
        opened = sorted(rng.sample(ids, rng.randint(0, min(len(ids), 6))))
    elif kind == "unwire":
        spec = getattr(r.loaded_patch.graph, "spec", None)
        wires = list(getattr(spec, "wires", None) or ())
        if wires:
            w = rng.choice(wires)
            r.__dict__.setdefault("unwired", []).append((w.src, w.dst))
            cmd = Command("unwire", w.dst)
    elif kind == "wire" and r.__dict__.get("unwired"):
        src, dst = r.unwired.pop(rng.randrange(len(r.unwired)))
        cmd = Command("wire", dst, {"from": src})
    elif kind == "switch":
        group = getattr(r.reg, "group", None)
        fx = [p for p in (group("fx") if group is not None else ()) if p.id.endswith(".on")]
        if fx:
            p = rng.choice(fx)
            cmd = Command("set", p.id, {"on": not bool(p.value)})
    elif kind == "modifier_input":
        mods = _modifiers(r)
        if mods:
            cmd = Command("modifier_input", rng.choice(mods).id,
                          {"at": 0, "source": f"lfo:{rng.randrange(4)}"})
    elif kind == "add_sub":
        free = _free(r)
        if free:
            cmd = Command("add_sub", f"macro.{rng.randint(1, 8)}",
                          {"base": rng.choice(free), "lo": 0.2, "hi": 0.8})
    elif kind == "desk":
        free = _free(r)
        if free:
            row = routing.Binding(f"cc:0:{rng.randrange(20, 40)}", rng.choice(free), "abs",
                                  layer=rng.choice((None, "global")))
            try:
                r.table.add(row)
            except (Owned, ValueError):
                pass
    elif kind == "undesk":
        rows = [b for b in r.table.bindings if b.is_midi and b.op not in routing.MOD_OPS]
        if rows:
            r.table.remove(rng.choice(rows))
    if cmd is not None:
        r.cd.send(r.me, surface.Batch(r.me.id, (cmd,)),
                  None if heard is None else (lambda reply: heard.append((kind, reply.ok))))
    for _ in range(settle):
        step()
    return opened


def structure(view: graphmodel.View) -> dict:
    """`view` as JSON less its ports' readings, which a read refreshes only
    as far as a collapsed node shows (`graphread.read`)."""
    doc = view.to_json()
    for p in doc["ports"]:
        p.pop("live", None)
    return doc


def as_cold(r: Any, opened: list[str]) -> None:
    """The view `r`'s client reads, built again from what its last build
    kept, equals one a client that never read builds whole: the same JSON,
    but for the readings of ports a collapsed node does not show."""
    cold = r.api.hello("cold", role=surface.PANEL)
    try:
        warm, whole = r.api.graph(r.me, opened), r.api.graph(cold, opened)
        assert structure(warm) == structure(whole)
    finally:
        r.api.bye(cold.id)
