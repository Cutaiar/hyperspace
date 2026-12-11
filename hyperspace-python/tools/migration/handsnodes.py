"""The hands as plain nodes: the guide's own params and camera.

Up to `hyperspace.loadable/27` and `hyperspace.patch/17` what a hands
guide drew was said on its hands node: `hands.<n>.guide` (off, beside, on
the hand) and `hands.<n>.tethers`. A guide drawn alone was seen through the
camera its hands were settled through: the camera of the first scene, by
number, that drew those hands.

Today the guide node `hands.<n>.guide` has params of its own,
`hands.<n>.guide.show` and `hands.<n>.guide.tethers`, and is seen through
the camera wired into its `camera` port (none: the reference eye, where the
hands laid over a picture are drawn). So:

- a value, a route's or row's end or `scale`, a macro's or modifier's
  subscriber on `hands.<n>.guide` or `hands.<n>.tethers` is renamed;
- a value whose graph holds no guide of that hands node is dropped, said
  (nothing draws it);
- a guide whose hands a scene draws is given that scene's camera (the wire
  into the scene's `camera`, the first scene by number that draws them),
  so the marks stay on the hands; a guide beside a hands layer is left as
  it is (the layer and the guide are both drawn through the reference eye).

A document's words (`schema`, `name`, `note`) are left as they are. On a
document in today's form it changes nothing. It runs last.
"""

from __future__ import annotations

import re
from typing import Any

_OLD = re.compile(r"hands\.([1-9][0-9]*)\.(guide|tethers)")
_GUIDE = re.compile(r"hands\.([1-9][0-9]*)\.guide")
_SCENE = re.compile(r"scene(?:\.([1-9][0-9]*))?")
# the fields of an entry that name a param (`pictureids.REFS`)
REFS = ("source", "target", "base", "param", "scale")
# a document's keys that hold words, the graph or the layout, never a param reference
_SKIP = ("schema", "name", "note", "graph", "nodes", "wires", "ports", "layout", "groups",
         "values")
_NEW_KEY = {"guide": "show", "tethers": "tethers"}

MOVED = "renamed {old} to {new} (the hands guide's own param)"
NO_GUIDE = ("dropped {pid}: no hands {n} guide node in this graph draws it (wire hands.{n} "
            "into a hands.{n}.guide to show one)")
CAMERA = ("{guide} is seen through {camera}, the camera of {scene} that draws hands {n}: "
          "the guide stays on the hands")


def old(x: Any) -> bool:
    """Whether `x` names a hands node's old guide param (`hands.2.guide`,
    `param:hands.1.tethers`)."""
    return isinstance(x, str) and bool(_OLD.fullmatch(x.removeprefix("param:")))


def rename(x: Any) -> Any:
    """A param id (or `param:<id>` source) in today's form:
    `hands.2.guide` → `hands.2.guide.show`, `hands.2.tethers` →
    `hands.2.guide.tethers`; anything else as it is."""
    if not isinstance(x, str):
        return x
    if x.startswith("param:"):
        return "param:" + rename(x[len("param:"):])
    m = _OLD.fullmatch(x)
    return f"hands.{m.group(1)}.guide.{_NEW_KEY[m.group(2)]}" if m else x


def _walk(v: Any, said: list[str]) -> Any:
    if isinstance(v, list):
        return [_walk(x, said) for x in v]
    if not isinstance(v, dict):
        return v
    out = {}
    for k, x in v.items():
        if k in REFS and isinstance(x, str):
            new = rename(x)
            if new != x:
                said.append(MOVED.format(old=x, new=new))
            out[k] = new
        else:
            out[k] = _walk(x, said)
    return out


def _guides(nodes: Any, wires: Any) -> set[int]:
    """The hands instances whose guide a section's entries or wires name."""
    got: set[int] = set()
    for e in nodes if isinstance(nodes, list) else ():
        if isinstance(e, dict) and e.get("kind") == "guide":
            got.add(int(e.get("instance", 1)))
    for w in wires if isinstance(wires, list) else ():
        if not isinstance(w, dict):
            continue
        for end in (w.get("from"), str(w.get("to", "")).rpartition(".")[0]):
            m = _GUIDE.fullmatch(end) if isinstance(end, str) else None
            if m:
                got.add(int(m.group(1)))
    return got


def _values(values: Any, guides: set[int] | None, said: list[str]) -> Any:
    """`values` with each old guide param renamed; one whose hands have no
    guide in `guides` dropped, said (None: every one renamed — a patch that
    holds no graph lands its values on the graph it is loaded into)."""
    if not isinstance(values, dict):
        return values
    out = {}
    for k, v in values.items():
        m = _OLD.fullmatch(k) if isinstance(k, str) else None
        if m is None:
            out[k] = v
            continue
        n = int(m.group(1))
        if guides is not None and n not in guides:
            said.append(NO_GUIDE.format(pid=k, n=n))
            continue
        new = rename(k)
        said.append(MOVED.format(old=k, new=new))
        out[new] = v
    return out


def _scene_order(name: str) -> int:
    m = _SCENE.fullmatch(name)
    return int(m.group(1) or 1) if m else 0


def section(graph: Any, said: list[str]) -> Any:
    """A wired section (`nodes`, `wires`) with each guide whose hands a scene
    draws, and which has no camera of its own, given that scene's camera."""
    if not isinstance(graph, dict) or not isinstance(graph.get("wires"), list):
        return graph
    wires = graph["wires"]
    pairs = [(w.get("from"), w.get("to")) for w in wires if isinstance(w, dict)]
    camera_of = {str(t).rpartition(".")[0]: f for f, t in pairs
                 if isinstance(t, str) and t.endswith(".camera")}
    drawn: dict[str, list[str]] = {}
    for f, t in pairs:
        if isinstance(t, str) and t.endswith(".geometry") and isinstance(f, str):
            scene = t.rpartition(".")[0]
            if _SCENE.fullmatch(scene):
                drawn.setdefault(f, []).append(scene)
    add = []
    for f, t in pairs:
        if not (isinstance(t, str) and t.endswith(".hands") and _GUIDE.fullmatch(t[:-6])):
            continue
        guide = t[:-6]
        if f"{guide}.camera" in camera_of or not isinstance(f, str):
            continue
        scenes = sorted(drawn.get(f, ()), key=_scene_order)
        if not scenes or scenes[0] not in camera_of:
            continue
        camera = camera_of[scenes[0]]
        add.append({"from": camera, "to": f"{guide}.camera"})
        camera_of[guide] = camera
        said.append(CAMERA.format(guide=guide, camera=camera, scene=scenes[0],
                                  n=guide.split(".")[1]))
    if not add:
        return graph
    return {**graph, "wires": [*wires, *add]}


def loadable(doc: Any, notes: list[str] | None = None) -> Any:
    """A loadable patch in today's form (the module's docstring), its notes
    into `notes`. The document itself when nothing changed."""
    if not isinstance(doc, dict):
        return doc
    said: list[str] = []
    graph = doc.get("graph")
    nodes = graph.get("nodes") if isinstance(graph, dict) else None
    wires = graph.get("wires") if isinstance(graph, dict) else None
    out = {k: (v if k in _SKIP else _walk(v, said)) for k, v in doc.items()}
    if "values" in doc:
        out["values"] = _values(doc["values"], _guides(nodes, wires), said)
    if isinstance(graph, dict):
        out["graph"] = section(graph, said)
    if out == doc:
        return doc
    if notes is not None:
        notes += said
    return out


def fragment(doc: Any, notes: list[str] | None = None) -> Any:
    """A patch in today's form: its values and references as a loadable
    patch's (`loadable`), its own nodes and wires as a section. The patch
    itself when nothing changed."""
    if not isinstance(doc, dict):
        return doc
    said: list[str] = []
    out = {k: (v if k in _SKIP else _walk(v, said)) for k, v in doc.items()}
    if "values" in doc:
        held = doc.get("nodes") is not None or doc.get("wires") is not None
        out["values"] = _values(
            doc["values"], _guides(doc.get("nodes"), doc.get("wires")) if held else None, said)
    if isinstance(doc.get("wires"), list):
        got = section({"nodes": doc.get("nodes"), "wires": doc["wires"]}, said)
        out["wires"] = got["wires"]
    if out == doc:
        return doc
    if notes is not None:
        notes += said
    return out
