"""Each scene's camera as a camera node, `camera.<n>`, wired into the scene.

Up to `hyperspace.loadable/19`, `hyperspace.patch/10` and
`hyperspace.bindings/9` a scene's camera was its eye: the first scene's
`eye.fov` and `eye.distance` (no orbit), a later scene `scene.<n>`'s
`eye.<n>.fov`, `.distance`, `.yaw` and `.pitch`, all in the registry group
`eye`; an old show layout placed the look's camera at `render:camera`. The
shape's placement (`shape.1.scale`, `.position.*`, `.yaw`, `.pitch`,
`.reset`) was the registry group `camera`.

Today a camera is a node, `camera.<n>`, whose params are `camera.<n>.<key>`
(group `camera`), and a scene is seen through the camera wired into its
`camera` port. Every scene a section holds gets its own camera — the first
scene `camera.1`, scene `scene.<n>` `camera.<n>` — an entry and a wire
`camera.<n>` → `<scene>.camera` (`section`); its eye's values become the
camera's (`RENAMES`, `rename`: `eye.fov` → `camera.1.fov`, `eye.<n>.<key>`
→ `camera.<n>.<key>`). A loadable patch whose graph has no scene loses its
eye's values, said. The shape's placement group is `transform`, so a group
patch of the `camera` group is a `transform` one and one of the `eye` group
a `camera` one (`GROUPS`); the canvas id `render:camera` (and the older
`render:eye`) is `render:camera.1`. A patch's scene past the first carries
its camera with it (a scene's eye was the patch's); the first scene's was
the look's, so a patch holding it gets none.

This step rewrites a document's every mention: a param id wherever the
document holds one (values, rows and a `param:<id>` source, macros,
modifiers, node mode, the layout, groups), a canvas id, a group patch's
group. On a loadable patch it is idempotent: an id or a section already in
today's form is left alone. A group patch's group it renames once, so it runs
only on a patch older than ``patch/11``, last, after every older step.
"""

from __future__ import annotations

import re
from typing import Any

CAMERA = "camera"
# the old eye's keys, the first scene's and a later one's
FIRST_KEYS = ("fov", "distance")
KEYS = ("fov", "distance", "yaw", "pitch")
_LATER = re.compile(r"eye\.([1-9][0-9]*)\.(fov|distance|yaw|pitch)")
# the canvas ids an old layout placed the look's camera at → the first's
CANVAS = {"render:camera": "render:camera.1", "render:eye": "render:camera.1"}
# a group patch's group → today's (the shape's placement, the eye)
GROUPS = {"camera": "transform", "eye": "camera"}
GROUP_KEY = "group"
NO_SCENE_DROPPED = ("{ids} dropped: the graph has no scene, and a scene's eye is its "
                    "camera node's")
_SCENE = re.compile(r"scene(?:\.([1-9][0-9]*))?")
_CANVAS_HEADS = ("render:", "rin:", "rout:", "nin:", "nout:")
# a document's keys that hold words, never an id
_WORDS = ("schema", "name", "note")


def camera_of(scene: str) -> str:
    """The camera a scene gets: `scene` → `camera.1`, `scene.<n>` → `camera.<n>`."""
    m = _SCENE.fullmatch(scene)
    return f"{CAMERA}.{m.group(1) or 1}" if m else f"{CAMERA}.1"


def rename(x: Any) -> Any:
    """A param or canvas id in today's form (`eye.fov` → `camera.1.fov`,
    `eye.<n>.<key>` → `camera.<n>.<key>`; a `param:<id>` source; the old
    camera's canvas id `render:camera.1`); anything else as it is."""
    if not isinstance(x, str):
        return x
    if x in CANVAS:
        return CANVAS[x]
    head, _, key = x.partition(".")
    if head == "eye" and key in FIRST_KEYS:
        return f"{CAMERA}.1.{key}"
    m = _LATER.fullmatch(x)
    if m:
        return f"{CAMERA}.{m.group(1)}.{m.group(2)}"
    if x.startswith("param:"):
        return "param:" + rename(x[len("param:"):])
    return x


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


def scenes(sec: Any) -> list[str]:
    """The scenes a section (or a patch's nodes and wires) holds, in number
    order: the first by a wire naming it or an entry, a later one by its
    entry or a wire naming it."""
    if not isinstance(sec, dict):
        return []
    found: set[int] = set()
    for e in sec.get("nodes") or ():
        if isinstance(e, dict) and e.get("kind") == "scene":
            n = e.get("instance", 1)
            if isinstance(n, int) and not isinstance(n, bool) and n >= 1:
                found.add(n)
    for w in sec.get("wires") or ():
        if not isinstance(w, dict):
            continue
        for end in (w.get("from"), str(w.get("to", "")).rpartition(".")[0]):
            if not isinstance(end, str):
                continue
            head = end.rpartition(".")[0] if end.endswith((".cover", ".depth")) else end
            m = _SCENE.fullmatch(head)
            if m:
                found.add(int(m.group(1) or 1))
    return ["scene" if n == 1 else f"scene.{n}" for n in sorted(found)]


def _entry(n: int) -> dict:
    return {"kind": CAMERA} if n == 1 else {"kind": CAMERA, "instance": n}


def _has_camera(sec: dict, name: str) -> bool:
    n = int(name.rpartition(".")[2])
    return any(isinstance(e, dict) and e.get("kind") == CAMERA and e.get("instance", 1) == n
               for e in sec.get("nodes") or ())


def section(sec: dict, which: list[str] | None = None) -> dict:
    """A wired frame's section with a camera node for each of its scenes
    (`which`: those scenes alone), wired into the scene's `camera`; one
    that has its camera wired already as it is."""
    out = dict(sec)
    nodes = list(out.get("nodes") or [])
    wires = list(out.get("wires") or [])
    into = {w.get("to") for w in wires if isinstance(w, dict)}
    for scene in scenes(sec) if which is None else which:
        if f"{scene}.camera" in into:
            continue
        cam = camera_of(scene)
        if not _has_camera({"nodes": nodes}, cam):
            nodes.append(_entry(int(cam.rpartition(".")[2])))
        # (beside the scene's other inputs, where the app's edits keep it:
        # before the first wire into its geometry)
        at = next((i for i, w in enumerate(wires)
                   if isinstance(w, dict) and w.get("to") == f"{scene}.geometry"), len(wires))
        wires.insert(at, {"from": cam, "to": f"{scene}.camera"})
    if nodes != list(out.get("nodes") or []):
        out["nodes"] = nodes
    if wires != list(out.get("wires") or []):
        out["wires"] = wires
    return out


def _is_camera_value(pid: Any) -> bool:
    return isinstance(pid, str) and pid.startswith(f"{CAMERA}.")


def _drop_values(out: dict, notes: list[str]) -> None:
    values = out.get("values")
    if not isinstance(values, dict):
        return
    gone = [k for k in values if _is_camera_value(k)]
    if gone:
        out["values"] = {k: v for k, v in values.items() if k not in gone}
        notes.append(NO_SCENE_DROPPED.format(ids=", ".join(gone)))


def loadable(doc: Any, notes: list[str] | None = None) -> Any:
    """A loadable patch with a camera node wired into each of its scenes
    and its eyes' values the cameras' (`notes` takes what is said: the
    values dropped where the graph has no scene). The document itself when
    nothing changed."""
    if not isinstance(doc, dict):
        return doc
    said: list[str] = []
    out: dict[str, Any] = {}
    for k, v in doc.items():
        if k in _WORDS:
            out[k] = v
        elif k == "graph" and isinstance(v, dict):
            out[k] = section(v)
        elif k == "node_mode":
            out[k] = _node_mode(v)
        else:
            out[k] = _walk(v)
    if not scenes(out.get("graph")):
        _drop_values(out, said)
    if out == doc:
        return doc
    if notes is not None:
        notes += said
    return out


def fragment(doc: Any, notes: list[str] | None = None) -> Any:
    """A patch with a camera node wired into each scene past the first it
    holds, its eyes' values the cameras', or a group patch of a group
    renamed (`GROUPS`) with its values renamed; the patch itself when
    nothing changed. `notes` is the steps' common signature: nothing is
    said here."""
    if not isinstance(doc, dict):
        return doc
    out: dict[str, Any] = {}
    for k, v in doc.items():
        if k in _WORDS:
            out[k] = v
        elif k == GROUP_KEY and isinstance(v, str):
            out[k] = GROUPS.get(v, v)
        elif k == "node_mode":
            out[k] = _node_mode(v)
        elif k in ("nodes", "wires", "ports", "keys"):
            out[k] = v
        else:
            out[k] = _walk(v)
    if isinstance(out.get("nodes"), list) and isinstance(out.get("wires"), list):
        later = [s for s in scenes(out) if s != "scene"]
        if later:
            sec = section({"nodes": out["nodes"], "wires": out["wires"]}, later)
            out["nodes"], out["wires"] = sec["nodes"], sec["wires"]
    return doc if out == doc else out


def rows(table: Any) -> Any:
    """A bindings table's rows (or any list of rows): each target and
    `param:<id>` source in today's form."""
    return _walk(table)
