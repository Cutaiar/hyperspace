"""A loadable patch's document words: its kind, the schema every save
writes, the keys beside its graph section, and the reads of them a load and
a save make.

Pure data: it reads dicts and strings and imports only `graph`.
"""

from __future__ import annotations

from typing import Any

from . import graph as G

LOADABLE_KIND = "hyperspace.loadable"
# the version every save writes and the one shape a current file has: the
# point clouds the patch's own nodes, an effect's second picture a slot of
# its own, the eye and the hands' and clouds' looks in `values`
SAVE_VERSION = 13
SAVE_SCHEMA = f"{LOADABLE_KIND}/{SAVE_VERSION}"
# the loadable patch's bus cuts, `graph.BusCuts`'s JSON
BUS_KEY = "bus"
# the GRAPH page's groups
GROUPS_KEY = "groups"


def schema_version(doc: Any) -> int | None:
    """The `n` of a document's `<kind>/<n>` schema, else None."""
    schema = doc.get("schema") if isinstance(doc, dict) else None
    if not isinstance(schema, str):
        return None
    _, _, v = schema.rpartition("/")
    return int(v) if v.isdigit() else None


def groups_of(doc: Any) -> list:
    """A document's GRAPH groups; none when the key is absent."""
    return list(doc.get(GROUPS_KEY) or []) if isinstance(doc, dict) else []


def group_number(gid: Any) -> int:
    """`group.3` → 3; 0 for anything else (a group's id, read by the
    loadable patch's load and by GRAPH's Group)."""
    head, dot, n = gid.partition(".") if isinstance(gid, str) else ("", "", "")
    return int(n) if head == "group" and dot and n.isdecimal() and int(n) >= 1 else 0


def effect_of(pid: str) -> str | None:
    """The effect instance an `fx.<name>.<key>` id belongs to (`fx.acid.mix`
    → `acid`, `fx.acid.2.mix` → `acid.2`); None for anything else,
    `fx.on` and `fx.mix` included."""
    parts = pid.split(".")
    if parts[0] != "fx" or len(parts) < 3:
        return None
    return ".".join(parts[1:-1])


def wire_end(dst: Any) -> str | None:
    """The node a wire's `to` names (`acid.image` → `acid`), None for none."""
    return dst.rpartition(".")[0] if isinstance(dst, str) and "." in dst else None


def wired_kind(name: str | None) -> str | None:
    """The kind of node `name` is in a wired frame, None for no name."""
    return G.wire_node_kind(name, wired=True) if name is not None else None


def section_effects(section: Any) -> set[str]:
    """Every effect instance a wired `section` names, by an entry or a
    wire's end: the effects that exist in its loadable patch."""
    out: set[str] = set()
    if not isinstance(section, dict):
        return out
    for e in section.get("nodes") or []:
        if isinstance(e, dict) and e.get("kind") == "effect" and isinstance(e.get("file"), str):
            n = e.get("instance", 1)
            out.add(G.instance_name(e["file"], n if isinstance(n, int) else 1))
    for w in section.get("wires") or []:
        if isinstance(w, dict):
            for name in (w.get("from"), wire_end(w.get("to"))):
                if isinstance(name, str) and wired_kind(name) == "effect":
                    out.add(name)
    return out
