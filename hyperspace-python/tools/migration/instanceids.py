"""Each geometry's copies as an instancing node, `instances.<n>`, between it
and its scene.

Up to `hyperspace.loadable/20`, `hyperspace.patch/11` and
`hyperspace.bindings/10` the copies were the geometry's own: the shape's
under `view.` (`view.instances`, `view.inst_layout`, `view.inst_fit`,
`view.inst_spacing`, `view.inst_persp`, `view.inst_motion`,
`view.inst_amp`, `view.inst_rate`, in the registry group `view`) and a
point cloud's under its node (`cloud.<n>.instances`, `cloud.<n>.inst_*`,
group `cloud`).

Today the copies are an instancing node's, `instances.<n>`, whose params
are `instances.<n>.<key>` (group `instances`: `count`, `layout`, `fit`,
`spacing`, `perspective`, `motion`, `amplitude`, `rate`). One rule names
them on every surface (`node_of`, `rename`): the shape's copies are
`instances.1`'s, cloud `cloud.<n>`'s are `instances.<n + 1>`'s, so a
device's send or a bindings row needs no document to be renamed.

A loadable patch (`loadable`) or a patch (`fragment`) whose geometry's
copies were not one still copy — any value of them not its default — gets
that geometry's instancing node: its entry, a wire from the geometry into
its `geometry`, and the node in the geometry's place on every wire into a
scene's `geometry` (and a patch's outlet the geometry fed). Where they were
the default, no node is inserted and their values, defaults all, go; their
rows stay, renamed and dormant. A group patch's copies' values move out of
it into a patch of the instances group of the same name (`GROUP_MOVES`,
`fragment`'s `moved`, `fragments.split`): a view group patch's (the shape's)
and a cloud group patch's.

This step rewrites a document's every mention of a copies' id — values,
rows and a `param:<id>` source, macros, modifiers, node mode, groups — and
adds the nodes and wires. On a document in today's form it changes nothing.
It runs last, after every older step, which reads and writes the old names.
"""

from __future__ import annotations

import re
from typing import Any

from .patternids import GROUP_MOVED

INSTANCES = "instances"
SHAPE = "shape.1"
OLD_SHAPE_HEAD = "view"
# an old copies' key → today's
KEYS = {"instances": "count", "inst_layout": "layout", "inst_fit": "fit",
        "inst_spacing": "spacing", "inst_persp": "perspective", "inst_motion": "motion",
        "inst_amp": "amplitude", "inst_rate": "rate"}
# today's key → its default: one copy, still
DEFAULTS = {"count": 1, "layout": 0, "fit": False, "spacing": 1.0, "perspective": 0.5,
            "motion": 0, "amplitude": 0.25, "rate": 1.0}
_KEY = "|".join(KEYS)
_OLD_SHAPE = re.compile(rf"view\.({_KEY})")
_OLD_CLOUD = re.compile(rf"cloud\.([1-9][0-9]*)\.({_KEY})")
_CLOUD = re.compile(r"cloud\.([1-9][0-9]*)")
_SCENE_GEOMETRY = re.compile(r"scene(?:\.[1-9][0-9]*)?\.geometry")
GROUP_KEY = "group"
# the groups whose patches held copies' values → the group that holds them today
GROUP_MOVES = (("view", lambda pid: _mine(pid), INSTANCES),
               ("cloud", lambda pid: _mine(pid), INSTANCES))
# a document's keys that hold words, never an id
_WORDS = ("schema", "name", "note")


def node_of(geometry: str) -> str | None:
    """The instancing node a geometry's copies are: `shape.1` → `instances.1`,
    `cloud.<n>` → `instances.<n + 1>`; None for anything else."""
    if geometry == SHAPE:
        return f"{INSTANCES}.1"
    m = _CLOUD.fullmatch(geometry) if isinstance(geometry, str) else None
    return f"{INSTANCES}.{int(m.group(1)) + 1}" if m else None


def rename(x: Any) -> Any:
    """A param id in today's form (`view.instances` → `instances.1.count`,
    `cloud.2.inst_amp` → `instances.3.amplitude`; a `param:<id>` source);
    anything else as it is."""
    if not isinstance(x, str):
        return x
    m = _OLD_SHAPE.fullmatch(x)
    if m:
        return f"{node_of(SHAPE)}.{KEYS[m.group(1)]}"
    m = _OLD_CLOUD.fullmatch(x)
    if m:
        return f"{node_of(f'cloud.{m.group(1)}')}.{KEYS[m.group(2)]}"
    if x.startswith("param:"):
        return "param:" + rename(x[len("param:"):])
    return x


def geometry_of(pid: Any) -> str | None:
    """The geometry an old copies' id was of (`view.inst_amp` → `shape.1`,
    `cloud.2.instances` → `cloud.2`); None for any other id."""
    if not isinstance(pid, str):
        return None
    if _OLD_SHAPE.fullmatch(pid):
        return SHAPE
    m = _OLD_CLOUD.fullmatch(pid)
    return f"cloud.{m.group(1)}" if m else None


def _mine(pid: Any) -> bool:
    return isinstance(pid, str) and pid.startswith(f"{INSTANCES}.")


def _walk(v: Any) -> Any:
    if isinstance(v, str):
        return rename(v)
    if isinstance(v, dict):
        return {rename(k) if isinstance(k, str) else k: _walk(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_walk(x) for x in v]
    return v


def _node_mode(rows: Any) -> Any:
    if not isinstance(rows, list):
        return rows
    return [{**e, "node": rename(e["node"])} if isinstance(e, dict) and "node" in e else e
            for e in rows]


def _is_default(key: str, v: Any) -> bool:
    want = DEFAULTS[key]
    if isinstance(want, bool):
        return isinstance(v, bool) and v is want or v == int(want)
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return False
    return float(v) == float(want)


def copied(values: Any) -> set[str]:
    """The geometries an old document's `values` copy — any copies' value
    not its default (`DEFAULTS`)."""
    out: set[str] = set()
    if not isinstance(values, dict):
        return out
    for pid, v in values.items():
        g = geometry_of(pid)
        if g is not None and not _is_default(KEYS[pid.rpartition(".")[2]], v):
            out.add(g)
    return out


def _held(nodes: list, wires: list, geometry: str) -> bool:
    """Whether a section's (or a patch's) nodes and wires hold `geometry`: a
    cloud by its entry; the shape by an entry or a wire naming it."""
    m = _CLOUD.fullmatch(geometry)
    if m:
        n = int(m.group(1))
        return any(isinstance(e, dict) and e.get("kind") == "cloud" and e.get("instance", 1) == n
                   for e in nodes)
    return (any(isinstance(e, dict) and e.get("kind") == "shape" for e in nodes)
            or any(isinstance(w, dict) and (w.get("from") == geometry
                                            or str(w.get("to", "")).startswith(f"{geometry}."))
                   for w in wires))


def _entry(node: str) -> dict:
    n = int(node.rpartition(".")[2])
    return {"kind": INSTANCES} if n == 1 else {"kind": INSTANCES, "instance": n}


def _has_entry(nodes: list, node: str) -> bool:
    n = int(node.rpartition(".")[2])
    return any(isinstance(e, dict) and e.get("kind") == INSTANCES and e.get("instance", 1) == n
               for e in nodes)


def insert(nodes: list, wires: list, geometry: str, ports: list | None = None
           ) -> tuple[list, list, list | None]:
    """`geometry`'s instancing node put between it and its scenes: its entry
    (after the last entry), a wire from the geometry into its `geometry`, and
    the node in the geometry's place on every wire into a scene's `geometry`
    and on every outlet whose wire was one (`ports`: its `was` a scene's
    `geometry`) — the new wire where the first wire it takes over was, else
    last. A wire or outlet into anything else (a body mask's `cloud`) stays
    the geometry's. (nodes, wires, ports), new lists."""
    node = node_of(geometry)
    assert node is not None
    nodes, wires = list(nodes), list(wires)
    if not _has_entry(nodes, node):
        nodes.append(_entry(node))
    feed = {"from": geometry, "to": f"{node}.geometry"}
    if feed in wires:
        return nodes, wires, None if ports is None else list(ports)
    at = None
    out: list = []
    for w in wires:
        if isinstance(w, dict) and w.get("from") == geometry and _into_scene(w.get("to")):
            if at is None:
                at = len(out)
            w = {**w, "from": node}
        out.append(w)
    out.insert(len(out) if at is None else at, feed)
    if ports is not None:
        ports = [{**p, "from": node} if isinstance(p, dict) and "to" not in p
                 and p.get("from") == geometry and _into_scene(p.get("was")) else p
                 for p in ports]
    return nodes, out, ports


def _into_scene(dst: Any) -> bool:
    """Whether `dst` is a scene's `geometry` input."""
    return isinstance(dst, str) and _SCENE_GEOMETRY.fullmatch(dst) is not None


def _drop(values: dict, geometries: set[str]) -> dict:
    """`values` less the copies' values of `geometries` (renamed or not)."""
    gone = {node_of(g) for g in geometries}
    return {k: v for k, v in values.items()
            if not (isinstance(k, str) and k.rpartition(".")[0] in gone
                    and k.rpartition(".")[2] in DEFAULTS)}


def _lift(doc: dict, nodes: list, wires: list, ports: list | None
          ) -> tuple[list, list, list | None, dict | None]:
    """The section's nodes, wires and ports with an instancing node for each
    geometry it holds whose copies were not the default, and its renamed
    values less those of the geometries given none."""
    values = doc.get("values")
    copies = copied(values)
    mentioned = {geometry_of(k) for k in (values if isinstance(values, dict) else {})} - {None}
    for g in sorted(copies, key=lambda g: (g != SHAPE, g)):
        if _held(nodes, wires, g):
            nodes, wires, ports = insert(nodes, wires, g, ports)
    given = {g for g in copies if _held(nodes, wires, g)}
    renamed = _walk(values) if isinstance(values, dict) else None
    if renamed is not None:
        renamed = _drop(renamed, {g for g in mentioned if g not in given})
    return nodes, wires, ports, renamed


def loadable(doc: Any, notes: list[str] | None = None) -> Any:
    """A loadable patch with an instancing node for each geometry whose
    copies were not the default and every copies' id in today's form
    (`notes`: the steps' common signature; nothing is said — a value that
    goes was its default). The document itself when nothing changed."""
    if not isinstance(doc, dict):
        return doc
    out: dict[str, Any] = {}
    for k, v in doc.items():
        if k in _WORDS or k == "graph":
            out[k] = v
        elif k == "node_mode":
            out[k] = _node_mode(v)
        else:
            out[k] = _walk(v)
    sec = doc.get("graph")
    if isinstance(sec, dict):
        nodes, wires, _ports, values = _lift(doc, list(sec.get("nodes") or []),
                                             list(sec.get("wires") or []), None)
        graph = dict(sec)
        if nodes != list(sec.get("nodes") or []):
            graph["nodes"] = nodes
        if wires != list(sec.get("wires") or []):
            graph["wires"] = wires
        out["graph"] = graph
        if values is not None:
            out["values"] = values
    elif isinstance(doc.get("values"), dict):
        out["values"] = _drop(out["values"], {geometry_of(k) for k in doc["values"]} - {None})
    return doc if out == doc else out


def fragment(doc: Any, notes: list[str] | None = None, moved: dict | None = None) -> Any:
    """A patch with an instancing node for each geometry it holds whose
    copies were not the default, every copies' id in today's form; or a
    group patch less its copies' values, said and put in `moved` under the
    instances group (`GROUP_MOVES`: its patch of the same name holds them,
    `fragments.split`). The patch itself when nothing changed."""
    if not isinstance(doc, dict):
        return doc
    said: list[str] = []
    out: dict[str, Any] = {}
    for k, v in doc.items():
        if k in _WORDS or k in ("nodes", "wires", "ports", "keys"):
            out[k] = v
        elif k == "node_mode":
            out[k] = _node_mode(v)
        else:
            out[k] = _walk(v)
    if isinstance(doc.get("nodes"), list) and isinstance(doc.get("wires"), list):
        ports = doc.get("ports") if isinstance(doc.get("ports"), list) else None
        nodes, wires, ports, values = _lift(doc, doc["nodes"], doc["wires"], ports)
        if nodes != doc["nodes"]:
            out["nodes"] = nodes
        if wires != doc["wires"]:
            out["wires"] = wires
        if ports is not None and ports != doc.get("ports"):
            out["ports"] = ports
        if values is not None:
            out["values"] = values
    for src, which, dst in GROUP_MOVES:
        if out.get(GROUP_KEY) == src and isinstance(out.get("values"), dict):
            gone = {k: v for k, v in out["values"].items() if which(k)}
            if gone:
                out["values"] = {k: v for k, v in out["values"].items() if not which(k)}
                said.append(GROUP_MOVED.format(ids=", ".join(gone), src=src, dst=dst,
                                               name=str(out.get("name") or "")))
                if moved is not None:
                    moved.setdefault(dst, {}).update(gone)
    if out == doc:
        return doc
    if notes is not None:
        notes += said
    return out


def rows(table: Any) -> Any:
    """A bindings table's rows (or any list of rows): each target and
    `param:<id>` source in today's form."""
    return _walk(table)
