"""A fragment — a patch, a patch of one group or a module preset — of any
schema this ladder knows, as the ``hyperspace.patch`` this build reads.

The steps, in order: a module preset (``hyperspace.preset/1`` with a
`group`) is its ``patch/2``; ``/1`` → ``/2`` adds nothing (``/2`` is ``/1``
plus the optional `group`); ``/2`` → ``/3`` makes each copy a slot of its
effect (`graphmigrate.slots_of_copies`); then the retired Hue cycle,
look-back and dream are made their parts, which ``/4`` is the first
version to promise, each backdrop first made the composite it was
(`backdrops.fragment`), which ``/5`` is the first to promise. Last, the content-keyed fixes the app's doors ran: the
depths onto the retapered effect params measured along their tapers (a
patch with no depth marker, `retaper.retaper_depths`), a group patch's
camera pan in world units and its palette as the slice, and the bitmap's
ids (`loadables.bitmap_ids`, on a current patch too); last, the shape node
`shape.1` and its params `shape.1.<key>` (`shapeids.fragment`), which ``/9``
is the first to promise, then the faces pattern node `pattern.1` and its
params `pattern.1.<key>` (`patternids.fragment`), which ``/10`` is the first
to promise, then each scene's camera node (`cameraids.fragment`), which
``/11`` is the first to promise, then each geometry's copies as an
instancing node (`instanceids.fragment`), which ``/12`` is the first to
promise, then a hand mask's chosen camera as a wire into its `camera`
(`handmaskids.fragment`), which ``/13`` is the first to promise, then
an output's picture mute as `output.<n>.picture` wherever a reference names
it (`pictureids.document`), which ``/14`` is the first to promise, then
the old analyzer's bare ids as the `analyzer` device's (`analyzerids.fragment`),
which ``/15`` is the first to promise, and last each effect's first picture
as its slot 1 (`slotids.document`) and each placed node's pose by its pose
params (`poseids.document`), which ``/16`` is the first to promise, then its
analyzer and interface device members as analyzer nodes
(`analyzernodes.fragment`), which ``/17`` is the first to promise. A step
that renames a group patch's group (`cameraids.GROUPS`: the
`camera` group of before ``/11`` is today's `transform`) runs only on a
patch older than the version that renamed it, so a group named today is
never renamed again.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from hyperspace import patches as P
from hyperspace.patches import GROUP_KEY, KEYED, KIND, MODULE_KIND, MODULE_VERSION, SCHEMA

from . import (
    analyzerids,
    analyzernodes,
    backdrops,
    cameraids,
    graphmigrate,
    handmaskids,
    idrule,
    instanceids,
    patternids,
    pictureids,
    poseids,
    shapeids,
    slotids,
)
from .loadables import bitmap_ids, pan_world
from .palettecompat import palette_slice
from .retaper import fx_files, retaper_depths

_schema = P._schema
# the first patch version with the camera node, whose `camera` group is the
# camera node's (before it, the shape's placement's: `cameraids.GROUPS`)
CAMERA_NODE_VERSION = 11


def _module_step(doc: Mapping) -> dict:
    """``hyperspace.preset/1`` (a module preset: one group's values) → its
    ``patch/2``: the same name, note, values and any key beside them (the
    analyzer's `layout`, the camera's `units`), the `group` kept, the
    schema the patch's."""
    out = {"schema": f"{KIND}/2", "name": doc.get("name", ""), **(
        {"note": doc["note"]} if "note" in doc else {}), GROUP_KEY: doc.get(GROUP_KEY)}
    out.update((k, v) for k, v in doc.items() if k not in ("schema", "name", "note", GROUP_KEY))
    return out


def _slots_step(doc: Mapping) -> dict:
    """``patch/2`` → ``patch/3``: its copies made slots of their
    effects (`graphmigrate.slots_of_copies`, the loadable patch's rule): the
    entries, the wires, `keys`, a boundary port's own end (`to` / `from`)
    renamed, and a copy's canvas place dropped (its effect's node has one).
    A copy of an effect the patch does not hold is dropped with its wires."""
    out = {**dict(doc), "schema": f"{KIND}/3"}
    section = {k: doc[k] for k in ("nodes", "wires", KEYED) if k in doc}
    got, renames, _notes = graphmigrate.slots_of_copies(section)
    if got is section:
        return out
    out.update(got)
    # (the copy's `<copy>.key.*` knobs and canvas mentions elsewhere, the slot's)
    for k in ("values", "routes", "desk", "macros", "modifiers"):
        if k in out:
            out[k] = graphmigrate.retarget_copies(out[k], renames)
    copies = {f"render:{graphmigrate.copy_name(e)}" for e in doc.get("nodes") or ()
              if isinstance(e, Mapping) and e.get("kind") == "copy"}
    if isinstance(doc.get("layout"), Mapping):
        out["layout"] = {k: v for k, v in doc["layout"].items() if k not in copies}
    ports = []
    for p in doc.get("ports") or ():
        if isinstance(p, Mapping):
            p = dict(p)
            if isinstance(p.get("from"), str):
                p["from"] = renames.get(p["from"], p["from"])
            if isinstance(p.get("to"), str):
                node, _, port = p["to"].rpartition(".")
                if node in renames:
                    p["to"] = f"{renames[node]}.{port}"
        ports.append(p)
    if "ports" in doc:
        out["ports"] = ports
    return out


# the ladder's steps: (kind, version) → that document one version on, in
# the patch's kind (a module preset's one step lands it on `/2` at once)
STEPS = {
    (KIND, 1): lambda doc: {**dict(doc), "schema": f"{KIND}/2"},   # /2 is /1 plus `group`
    (KIND, 2): _slots_step,                                       # /3: copies are slots
    (MODULE_KIND, MODULE_VERSION): _module_step,
}


def _retire_dreams(doc: dict) -> dict:
    """A fragment holding an old dream with it made public parts,
    (`graphmigrate.retire_dreams`)."""
    nodes, wires = doc.get("nodes"), doc.get("wires")
    if not isinstance(nodes, list) or not isinstance(wires, list):
        return doc
    rest = {k: v for k, v in doc.items()
            if k not in ("nodes", "wires", "ports", "schema", "name", "keys")}
    ports = doc.get("ports") if isinstance(doc.get("ports"), list) else None
    keys = doc.get("keys") if isinstance(doc.get("keys"), list) else None
    nodes2, wires2, rest2, ports2, keys2, notes = graphmigrate.retire_dreams(
        nodes, wires, rest, ports, keys)
    if not notes and rest2 == rest and nodes2 == nodes and wires2 == wires:
        return doc
    out = {k: doc[k] for k in ("schema", "name") if k in doc}
    out.update(rest2)
    out.update(nodes=nodes2, wires=wires2)
    if ports2 is not None:
        out["ports"] = ports2
    if keys2:
        out["keys"] = keys2
    return out


def _retire_lookbacks(doc: dict) -> dict:
    """A fragment naming a look-back with it made public parts,
    (`graphmigrate.retire_lookbacks`)."""
    nodes, wires = doc.get("nodes"), doc.get("wires")
    if not isinstance(nodes, list) or not isinstance(wires, list):
        return doc
    rest = {k: v for k, v in doc.items()
            if k not in ("nodes", "wires", "ports", "schema", "name", "keys")}
    ports = doc.get("ports") if isinstance(doc.get("ports"), list) else None
    keys = doc.get("keys") if isinstance(doc.get("keys"), list) else None
    nodes2, wires2, rest2, ports2, keys2, notes = graphmigrate.retire_lookbacks(
        nodes, wires, rest, ports, keys)
    if not notes and rest2 == rest and nodes2 == nodes and wires2 == wires:
        return doc
    out = {k: doc[k] for k in ("schema", "name") if k in doc}
    out.update(rest2)
    out.update(nodes=nodes2, wires=wires2)
    if ports2 is not None:
        out["ports"] = ports2
    if keys2:
        out["keys"] = keys2
    # (a row kept onto the host's dream — the look-back's shared knobs — is
    # the fragment's only where its source is: a desk knob onto a dream the
    # fragment does not hold is nothing of the patch's, refused by `check`;
    # its copy onto the part stays)
    shared = {f"dream.{k}" for k in graphmigrate.LB_SHARED}
    if not any(isinstance(e, dict) and e.get("kind") == "dream" for e in nodes2):
        # (a malformed file passes through untouched, for `check` to refuse in
        # words — never raised here)
        try:
            m = P._members_of(out)
        except (TypeError, ValueError, AttributeError):
            return out
        for key in ("routes", "desk"):
            rows = out.get(key)
            if isinstance(rows, list):
                out[key] = [r for r in rows if not (
                    isinstance(r, dict) and isinstance(r.get("target"), str)
                    and r["target"] in shared and not m.owns(r["target"])
                    and not (isinstance(r.get("source"), str) and m.own_lane(r["source"])))]
    return out


def _retire_hue_cycle(doc: dict) -> dict:
    """A fragment naming Hue cycle with it retired
    (`graphmigrate.retire_hue_cycle`)."""
    nodes, wires = doc.get("nodes"), doc.get("wires")
    if not isinstance(nodes, list) or not isinstance(wires, list):
        return doc
    rest = {k: v for k, v in doc.items() if k not in ("nodes", "wires", "ports", "schema", "name")}
    ports = doc.get("ports") if isinstance(doc.get("ports"), list) else None
    nodes2, wires2, rest2, ports2, notes = graphmigrate.retire_hue_cycle(nodes, wires, rest, ports)
    if not notes:
        return doc
    out = {k: doc[k] for k in ("schema", "name") if k in doc}
    out.update(rest2)
    out.update(nodes=nodes2, wires=wires2)
    if ports2 is not None:
        out["ports"] = ports2
    return out


def split(doc: Mapping, files: dict | None = None, notes: list[str] | None = None
          ) -> tuple[dict, list[dict]]:
    """`forward`, and the group patches the values another group holds
    today move into (`patternids.GROUP_MOVES`: a view group patch's faces
    pattern values, an fx group patch's `shape.1.face_map`;
    `instanceids.GROUP_MOVES`: a view or cloud group patch's copies'
    values): each of that
    group, of the same name, holding them, its note saying where they came
    from and that recalling it sets that group's other settings to their
    defaults (`patternids.RECALL`: a group patch replaces its whole group),
    the source's own note after; none when nothing moved."""
    moved: dict[str, dict] = {}
    out = forward(doc, files, notes, moved)
    name, note, src = out.get("name", ""), out.get("note", ""), out.get(GROUP_KEY)
    return out, [{"schema": SCHEMA, "name": name,
                  "note": " ".join(x for x in (moved_note(src, group, name, values), note) if x),
                  GROUP_KEY: group, "values": values} for group, values in moved.items()]


def moved_note(src: str, dst: str, name: str, values: dict) -> str:
    """The note of the `dst` group patch that holds `values`, moved out of
    `src` group patch `name` (`split`)."""
    ids = ", ".join(values)
    return (f"{ids} from the {src} group's patch {name!r}. "
            + patternids.RECALL.format(ids=ids, dst=dst))


def forward(doc: Mapping, files: dict | None = None, notes: list[str] | None = None,
            moved: dict | None = None) -> dict:
    """Fragment `doc` as a ``patch/17``, a copy; one already current as it
    is, less the bitmap's ids (`loadables.bitmap_ids`). `files`: the effect specs its depths are measured against
    (`retaper.fx_files`; the shader folder's when None); `notes`, given,
    takes what the lift says (`backdrops.fragment`'s rows kept onto a host's
    backdrop); `moved`, given, takes the values a group patch holds that
    another group holds today, by that group (`split`). Anything else (a
    whole loadable patch, another kind, a newer patch) is a ValueError, in
    words."""
    kind, version = _schema(doc)
    if kind == KIND and version == P.VERSION:
        return bitmap_ids(dict(doc))[0]
    if kind == MODULE_KIND and version == MODULE_VERSION and isinstance(
            doc.get(GROUP_KEY), str):
        out: dict[str, Any] = STEPS[(kind, version)](doc)
        version = 2
    elif kind == KIND and version is not None and version < P.VERSION:
        out = dict(doc)
    elif kind == KIND and version is not None:
        raise ValueError(P.NEWER_WORDS.format(schema=doc.get("schema"), newest=SCHEMA))
    else:
        raise ValueError(P.NOT_FRAGMENT_WORDS.format(
            schema=doc.get("schema") if isinstance(doc, Mapping) else None, kind=KIND))
    # (the version it was written at: a step keyed on a group's old name runs
    # only below the version that renamed the group)
    start = version
    # today's node names first, so every step below reads and writes them
    out = idrule.fragment(out)
    while version < 3:
        out = STEPS[(KIND, version)](out)
        version += 1
    out = idrule.fragment(out)
    out = _retire_dreams(_retire_lookbacks(_retire_hue_cycle(backdrops.fragment(out, notes))))
    out = idrule.fragment(out)
    if GROUP_KEY not in out:
        out, _ = retaper_depths(out, files if files is not None else fx_files())
    elif out.get(GROUP_KEY) == "camera" and start < CAMERA_NODE_VERSION:
        out, _ = pan_world(out)
    elif out.get(GROUP_KEY) == "fx":
        out, _ = palette_slice(out)
    out, _ = bitmap_ids(out)
    # the shape's names, last: every step above reads and writes the old
    out = shapeids.fragment(out, notes)
    out = patternids.fragment(out, notes, moved)
    # the cameras: a scene's eye its camera's, the groups renamed
    if start < CAMERA_NODE_VERSION:
        out = cameraids.fragment(out, notes)
    # the copies: each geometry's an instancing node's
    out = instanceids.fragment(out, notes, moved)
    # a hand mask's camera choice
    out = handmaskids.fragment(out, notes)
    # an output's picture mute
    out = pictureids.document(out, notes)
    # the old analyzer's bare ids the `analyzer` device's
    out = analyzerids.fragment(out, notes, analyzernodes.DEVICES_KEY)
    # an effect's first picture its slot 1
    out = slotids.document(out)
    # a placed node's pose by its pose params
    out = poseids.document(out, fractals=False)
    # its analyzers and interfaces as analyzer nodes, last of all
    out = analyzernodes.fragment(out, notes)
    return {**out, "schema": SCHEMA}
