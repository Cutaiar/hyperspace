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
# its own, the hands' and clouds' looks in `values`, no backdrop
# node (a composite lays a picture under the scene), every node by the id
# rule (a hands node `hands.<n>`, its params `hands.<n>.*`; a channel's
# `channel.<c>.*`; the shape `shape.1`, its params `shape.1.*` and its spin,
# fractal settings and dive in its state, `state`; each scene's camera a
# camera node, `camera.<n>`, wired into its `camera`; the copies of a
# geometry an instancing node's, `instances.<n>`, between it and its scene;
# a hand mask's camera a wire into its `camera`, no `handmask.<n>.eye`; an
# output's picture mute `output.<n>.picture` wherever a route names it; every
# analyzer a device, its lanes `lane@<id>:<i>`, no bare `lane:<i>` or
# `master.*`; every picture of an effect its slot, `acid.1.slot.1` the first,
# the effect node `acid.1` its knobs alone; a placed node's pose by its pose
# params, `<node>.position.*` and `<node>.orientation.*`, no yaw, pitch or
# pan; a shape's spin saved as its quaternion pair, `state.<shape>.spin`; a
# saved dive's place along z and its turn in its shape's pose params, the dive
# keeping only its path, its place along w, its room placement and framing;
# an output taking one picture, `image` — no wire into an output's `hands`,
# `guide` or `depth`, no bus cut on one, no `laid` on a hands entry: what is
# laid over a picture is a composite's; the hands guide's params its own,
# `hands.<n>.guide.show` and `.tethers`, and its camera a wire into its
# `camera`)
SAVE_VERSION = 28
SAVE_SCHEMA = f"{LOADABLE_KIND}/{SAVE_VERSION}"
# the loadable patch's bus cuts, `graph.BusCuts`'s JSON
BUS_KEY = "bus"
# the GRAPH page's groups
GROUPS_KEY = "groups"
# param ids a saved file may still name that no build declares: a value,
# route or desk row on one is dropped without a note. Every effect runs at
# its own settings, so the bypass and the mix over all of them are gone
RETIRED_IDS = frozenset({"fx.on", "fx.mix"})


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
    """The effect node an effect's own param `<node id>.<key>` belongs to
    (`acid.1.mix` → `acid.1`); None for anything else, `shape.1.face_map`
    included."""
    return G.effect_owner(pid)


def wire_end(dst: Any) -> str | None:
    """The node a wire's `to` names (`acid.1.slot.1.image` → `acid.1.slot.1`),
    None for none."""
    return dst.rpartition(".")[0] if isinstance(dst, str) and "." in dst else None


def wired_kind(name: str | None) -> str | None:
    """The kind of node `name` is in a wired frame, None for no name."""
    return G.wire_node_kind(name) if name is not None else None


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
                if isinstance(name, str) and wired_kind(name) in ("effect", "slot"):
                    out.add(G.effect_of(name))
    return out


# the kind a loadable patch was saved under before `hyperspace.loadable`, and
# the versions each kind wrote before this build's (`/1` was a module preset)
OLD_LOADABLE_KIND = "hyperspace.preset"
OLD_VERSIONS = {OLD_LOADABLE_KIND: range(2, 11), LOADABLE_KIND: range(11, SAVE_VERSION)}
# the tool that lifts an old library's files to the schemas this build reads
MIGRATE_TOOL = "tools/migrate_library.py"
OLD_WORDS = ("{file} is a {schema} file: this build reads {current} only — run "
             f"{MIGRATE_TOOL}. The file is untouched")
NEWER_WORDS = ("{file} was saved by a newer build ({schema}): on this Mac run git pull and "
               "uv sync, then restart. The file is untouched")
NOT_KIND_WORDS = "{file}: schema {schema!r} is not a {kind}"


def old_words(file: str, schema: Any, current: str) -> str:
    """What a door says of a file of an older schema than `current`: what
    it is, what this build reads, and the tool that lifts it."""
    return OLD_WORDS.format(file=file, schema=schema, current=current)


def is_old(schema: Any) -> bool:
    """Whether `schema` is a loadable patch schema an earlier build wrote."""
    kind, _, v = schema.rpartition("/") if isinstance(schema, str) else ("", "", "")
    return kind in OLD_VERSIONS and v.isdigit() and int(v) in OLD_VERSIONS[kind]


def refusal(doc: Any, *, where: str) -> str | None:
    """Why loadable patch document `doc` (the file `where`) is not one this
    build reads, in words — None when it is a ``SAVE_SCHEMA`` file. An older
    one (either kind) names the tool that lifts it; a newer one says to
    update this build."""
    got = doc.get("schema") if isinstance(doc, dict) else None
    if got == SAVE_SCHEMA:
        return None
    kind, _, v = got.rpartition("/") if isinstance(got, str) else ("", "", "")
    if kind == LOADABLE_KIND and v.isdigit() and int(v) > SAVE_VERSION:
        return NEWER_WORDS.format(file=where, schema=got)
    if is_old(got):
        return old_words(where, got, SAVE_SCHEMA)
    return NOT_KIND_WORDS.format(file=where, schema=got, kind=LOADABLE_KIND)
