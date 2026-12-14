"""Wired frames for the tests, said in today's words.

A render or graph test that wants effects drawn says which, and gets the
frame a loadable patch saves for them: the shape into the scene, the scene
through the effects in turn, the hands in a scene of their own laid over
by one composite and their guide by a second into All outputs' picture, the faces pattern onto the shape's faces (or through the
effects aimed at the faces first). A test may ask for the hands drawn in the
scene, their scene laid by another blend, or the scene's trail; `over` wires a
test's own pairs over a frame. Nothing here reads an old document.

    r.wiring = frame_runs.run("acid.1", "wobble.1")
    r.wiring = frame_runs.of_fx(fx)          # the effects an `FxState` has on, by order
"""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from hyperspace import graph as G

# an effect file's place in a run when neither its values nor its file give one
DEFAULT_ORDER = 50


def _chain(head: str, names: tuple[str, ...], end: str) -> list[tuple[str, str]]:
    out, at = [], head
    for n in names:
        n = G.picture_of(n)             # (an effect node's picture is its slot 1's)
        out.append((at, f"{n}.image"))
        at = n
    out.append((at, end))
    return out


# the scene's trail as public parts (`section(trail=k)`): the scene
# faded, resized and kept by a delay, its echoes laid by a trail, cut to
# where the scene is not, added onto the scene by composite k at the run's
# head
TRAIL_NODES = ({"kind": "effect", "file": "fade"},
               {"kind": "resize"}, {"kind": "delay"}, {"kind": "effect", "file": "trail"},
               {"kind": "matte"}, {"kind": "cut"}, {"kind": "cut", "instance": 2})
TRAIL_WIRES = (("scene", "fade.1.slot.1.image"), ("fade.1.slot.1", "resize.1.image"),
               ("resize.1", "delay.1.image"), ("delay.1", "trail.1.slot.1.stack"),
               ("trail.1.slot.1", "cut.1.image"), ("scene", "matte.1.image"),
               ("matte.1", "cut.1.mask"), ("cut.1", "cut.2.image"),
               ("scene.cover", "cut.2.mask"))


# the composites `section` lays the hands and their guide over the picture
# by, and the scene of their own the hands are drawn in: high numbers, so a
# test's own composites and scenes keep the low ones
HANDS, GUIDE = 8, 9
HANDS_OVER, GUIDE_OVER = f"composite.{HANDS}", f"composite.{GUIDE}"
HANDS_SCENE = f"scene.{HANDS}"


def section(*names: str, faces: tuple[str, ...] = (), scene_hands: tuple[int, ...] = (),
            more_hands: tuple[int, ...] = (), laid: str = "over", trail: int = 0,
            media: str = "", backdrop: str = "") -> dict:
    """The wired frame of the factory look with `names` (effect nodes,
    `acid.1`) in turn between the scene and All outputs' picture, and
    `faces` in turn between the faces pattern and the shape's faces.

    `scene_hands`: the hands nodes drawn inside the scene (into
    `scene.geometry`, ahead of the shape), the first one's guide laid over
    the picture by `composite.<GUIDE>`; with none, hands 1 in a scene of
    their own (`HANDS_SCENE`) laid over the picture by `composite.<HANDS>`
    and their guide over that by `composite.<GUIDE>`, which feeds All
    outputs. `more_hands`: further hands nodes, an entry each and no wire.
    `laid`: the blend `composite.<HANDS>` lays that scene by (`depth` reads
    the main scene's depth). `trail`: the scene's trail
    added onto it at the run's head by `composite.<trail>` (`TRAIL_NODES`,
    `TRAIL_WIRES`; 0, none).
    `media`: the channel (a letter) the faces pattern shows. `backdrop`: a
    channel laid under the scene by a composite at the run's head (not
    with `trail`)."""
    assert not (trail and backdrop), "one composite at the run's head"
    pairs: list[tuple[str, str]] = list(TRAIL_WIRES) if trail else []
    if backdrop:
        pairs.append((f"channel.{backdrop}", "composite.1.under"))
    if faces:
        pairs += _chain("pattern.1", faces, "shape.1.faces")
    if media:
        pairs.append((f"channel.{media}", "pattern.1.media"))
    pairs += [(f"hands.{n}", "scene.geometry") for n in scene_hands]
    pairs.append(("shape.1", "scene.geometry"))
    head = f"composite.{trail}" if trail else "composite.1" if backdrop else "scene"
    if trail:
        pairs += [("scene", f"{head}.under"), ("cut.2", f"{head}.over")]
    if backdrop:
        pairs.append(("scene", "composite.1.over"))
    a, b = f"composite.{HANDS}", f"composite.{GUIDE}"
    k = scene_hands[0] if scene_hands else 1
    pairs += _chain(head, names, f"{b if scene_hands else a}.under")
    if not scene_hands:
        pairs += [(HANDS_SCENE, f"{a}.over"), (a, f"{b}.under")]
    pairs += [(f"hands.{k}.guide", f"{b}.over"), (b, "output.all.image")]
    if not faces:
        pairs.append(("pattern.1", "shape.1.faces"))
    if not scene_hands:
        pairs.append(("hands.1", f"{HANDS_SCENE}.geometry"))
    pairs.append((f"hands.{k}", f"hands.{k}.guide.hands"))
    if laid == "depth" and not scene_hands:
        pairs.append(("scene.depth", f"{a}.depth"))
    nodes: list[dict] = [{"kind": "hands"}]
    nodes += [{"kind": "hands", "instance": n} for n in more_hands]
    if not scene_hands:
        nodes.append({"kind": "scene", "instance": HANDS})
        nodes.append({"kind": "composite", "instance": HANDS,
                      **({"blend": laid} if laid != "over" else {})})
    nodes.append({"kind": "composite", "instance": GUIDE})
    if trail:
        nodes.append({"kind": "composite", **({"instance": trail} if trail != 1 else {}),
                      "blend": "add"})
        nodes += [dict(e) for e in TRAIL_NODES]
    if backdrop:
        nodes.append({"kind": "composite"})
    sec = {G.FRAME_KEY: G.WIRED_FRAME, "nodes": nodes,
           "wires": [{"from": a, "to": b} for a, b in pairs]}
    if trail:
        sec[G.KEYS_KEY] = ["fade.1.slot.1"]
    return sec


def over(sec: dict, *pairs: tuple[str, str], nodes: tuple[dict, ...] | list[dict] = ()) -> dict:
    """Wired section `sec` with `pairs` wired over it — each one in place of
    the wire `sec` has into the same input (a scene's geometry takes them
    all) — and `nodes` declared after its own."""
    wires = [dict(w) for w in sec.get("wires") or []]
    for a, b in pairs:
        if not G.is_many_port(b):
            wires = [w for w in wires if w["to"] != b]
        wires.append({"from": a, "to": b})
    return {**sec, "nodes": [*(sec.get("nodes") or []), *nodes], "wires": wires}


def cameras(sec: dict) -> dict:
    """Wired section `sec` with each of its scenes seen through its own
    camera — `scene` through `camera.1`, `scene.<n>` through `camera.<n>`:
    the camera's entry, and its wire into the scene's `camera` ahead of the
    scene's first geometry wire — unless the scene has a camera wired."""
    found: set[int] = set()
    for e in sec.get("nodes") or []:
        if e.get("kind") == "scene":
            found.add(e.get("instance", 1))
    for w in sec.get("wires") or []:
        for end in (w["from"], w["to"].rpartition(".")[0]):
            head = end.rpartition(".")[0] if end.endswith((".cover", ".depth")) else end
            if head == "scene" or (head.startswith("scene.") and head[6:].isdigit()):
                found.add(int(head[6:]) if head != "scene" else 1)
    nodes = list(sec.get("nodes") or [])
    wires = list(sec.get("wires") or [])
    for n in sorted(found):
        scene = "scene" if n == 1 else f"scene.{n}"
        if any(w["to"] == f"{scene}.camera" for w in wires):
            continue
        if not any(e.get("kind") == "camera" and e.get("instance", 1) == n for e in nodes):
            nodes.append({"kind": "camera", **({"instance": n} if n != 1 else {})})
        at = next((i for i, w in enumerate(wires) if w["to"] == f"{scene}.geometry"),
                  len(wires))
        wires.insert(at, {"from": f"camera.{n}", "to": f"{scene}.camera"})
    return {**sec, "nodes": nodes, "wires": wires}


def as_saved(sec: dict) -> dict:
    """Wired section `sec` as a save writes it: hands 1's entry (if `sec`
    declares no hands node), and each scene seen through its own camera
    (`cameras`)."""
    nodes = list(sec.get("nodes") or [])
    if not any(e.get("kind") == "hands" for e in nodes):
        nodes.insert(0, {"kind": "hands"})
    return cameras({**sec, "nodes": nodes})


def instanced(sec: dict, geometry: str = "shape.1", node: str = "instances.1") -> dict:
    """Wired section `sec` with instancing node `node` between `geometry`
    and every scene it is wired into: its entry (if `sec` lacks one),
    `geometry` into `node.geometry` where the first of those wires was, and
    `node` in the geometry's place on each."""
    n = G.split_instance(node)[1]
    entry = {"kind": "instances", **({"instance": n} if n != 1 else {})}
    nodes = list(sec.get("nodes") or [])
    if not any(e.get("kind") == "instances" and e.get("instance", 1) == n for e in nodes):
        nodes.append(entry)
    feed = {"from": geometry, "to": f"{node}.geometry"}
    wires: list[dict] = []
    at = None
    for w in sec.get("wires") or []:
        if w == feed:
            return {**sec, "nodes": nodes}
        if w["from"] == geometry and G.is_many_port(w["to"]):
            at = len(wires) if at is None else at
            w = {**w, "from": node}
        wires.append(w)
    wires.insert(len(wires) if at is None else at, feed)
    return {**sec, "nodes": nodes, "wires": wires}


def run(*names: str, **kw: Any) -> G.Wiring:
    """`section`'s frame as the renderer takes it, its hands-over
    composites a hands overlay group's (`Wiring.overlays`)."""
    return wiring_of(G.read_graph(section(*names, **kw)))


def wiring_of(spec: G.GraphSpec) -> G.Wiring:
    """`spec`'s wiring, the hands-over composites `section` adds held by a
    hands overlay group (`Wiring.overlays`), as a loaded patch's are."""
    held = {c.name for c in spec.composites()}
    return replace(spec.wiring(), overlays=frozenset({HANDS_OVER, GUIDE_OVER} & held))


def groups() -> list[dict]:
    """A loadable patch's `groups` holding `section`'s hands overlay — hands
    1, its scene, its guide and the two composites laying them — as one
    folded **hands overlay** group (`G.HANDS_GROUP`), so the loaded patch
    sees through those composites."""
    members = ["hands.1", HANDS_SCENE, HANDS_OVER, "hands.1.guide", GUIDE_OVER]
    return [{"id": "group.1", "name": G.HANDS_GROUP, "open": False,
             "nodes": [f"render:{m}" for m in members]}]


def _spec(fx: Any, name: str) -> tuple[float, float]:
    specs = {**(getattr(fx, "files", None) or {}), **(getattr(fx, "specs", None) or {})}
    sp = specs.get(name) or specs.get(name.partition(".")[0])
    if sp is None:
        return DEFAULT_ORDER, 1.0
    return float(sp.order), float(sp.mix)


def on(fx: Any, aimed: Any = ()) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The effect nodes `fx` (an `FxState`) has on with a mix above 0, in
    order (each one's `order` value, else its file's): (the frame's run, the
    faces' run, those whose `target` is 1 or named in `aimed`)."""
    main: list[tuple[float, str]] = []
    faces: list[tuple[float, str]] = []
    for name, v in sorted((getattr(fx, "values", None) or {}).items()):
        if not v.get("on", False):
            continue
        order, mix = _spec(fx, name)
        if float(v.get("mix", mix)) <= 0:
            continue
        got = v.get("order")
        key = (float(got) if isinstance(got, (int, float)) and not isinstance(got, bool)
               else order)
        (faces if v.get("target", 0) == 1 or name in aimed else main).append((key, name))
    return tuple(n for _, n in sorted(main)), tuple(n for _, n in sorted(faces))


def of_fx(fx: Any, aimed: Any = (), **kw: Any) -> G.Wiring:
    """The frame for the effects `fx` has on (`on`), with `section`'s
    other words `kw`."""
    return wiring_of(G.read_graph(section_of_fx(fx, aimed, **kw)))


def section_of_fx(fx: Any, aimed: Any = (), **kw: Any) -> dict:
    """`of_fx`'s section."""
    main, faces = on(fx, aimed)
    return section(*main, faces=faces, **kw)
