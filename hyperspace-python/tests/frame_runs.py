"""Wired frames for the tests, said in today's words.

A render or graph test that wants effects drawn says which, and gets the
frame a loadable patch saves for them: the shape into the scene, the scene
through the effects in turn into All outputs' picture, the hands laid over
with their guide, the faces pattern onto the shape's faces (or through the
effects aimed at the faces first). A test may ask for the hands drawn in the
scene, their layer laid another way, or the scene's trail; `over` wires a
test's own pairs over a frame. Nothing here reads an old document.

    r.wiring = frame_runs.run("acid.1", "wobble.1")
    r.wiring = frame_runs.of_fx(fx)          # the effects an `FxState` has on, by order
"""

from __future__ import annotations

from typing import Any

from hyperspace import graph as G

# an effect file's place in a run when neither its values nor its file give one
DEFAULT_ORDER = 50


def _chain(head: str, names: tuple[str, ...], end: str) -> list[tuple[str, str]]:
    out, at = [], head
    for n in names:
        out.append((at, f"{n}.image"))
        at = n
    out.append((at, end))
    return out


# the scene's trail as public parts (`section(trail=True)`): the scene
# faded, resized and kept by a delay, its echoes laid by a trail, cut to
# where the scene is not, added onto the scene by a composite at the run's
# head
TRAIL_NODES = ({"kind": "composite", "blend": "add"}, {"kind": "effect", "file": "fade"},
               {"kind": "resize"}, {"kind": "delay"}, {"kind": "effect", "file": "trail"},
               {"kind": "matte"}, {"kind": "cut"}, {"kind": "cut", "instance": 2})
TRAIL_WIRES = (("scene", "fade.1.image"), ("fade.1", "resize.1.image"),
               ("resize.1", "delay.1.image"), ("delay.1", "trail.1.stack"),
               ("trail.1", "cut.1.image"), ("scene", "matte.1.image"),
               ("matte.1", "cut.1.mask"), ("cut.1", "cut.2.image"),
               ("scene.cover", "cut.2.mask"))


def section(*names: str, faces: tuple[str, ...] = (), scene_hands: tuple[int, ...] = (),
            more_hands: tuple[int, ...] = (), laid: str = "over", trail: bool = False,
            media: str = "") -> dict:
    """The wired frame of the factory look with `names` (effect nodes,
    `acid.1`) in turn between the scene and All outputs' picture, and
    `faces` in turn between the faces pattern and the shape's faces.

    `scene_hands`: the hands nodes drawn inside the scene (into
    `scene.geometry`, ahead of the shape), the first one's guide All
    outputs' guide; with none, hands 1's layer is laid over All outputs'
    picture and is its guide. `more_hands`: further hands nodes, an entry
    each and no wire. `laid`: how hands 1's layer is laid on (`depth`
    reads the scene's depth at All outputs). `trail`: the scene's trail
    added onto it at the run's head (`TRAIL_NODES`, `TRAIL_WIRES`).
    `media`: the channel (a letter) the faces pattern shows."""
    pairs: list[tuple[str, str]] = list(TRAIL_WIRES) if trail else []
    if faces:
        pairs += _chain("pattern.1", faces, "shape.1.faces")
    if media:
        pairs.append((f"channel.{media}", "pattern.1.media"))
    pairs += [(f"hands.{n}", "scene.geometry") for n in scene_hands]
    pairs.append(("shape.1", "scene.geometry"))
    if trail:
        pairs += [("scene", "composite.1.under"), ("cut.2", "composite.1.over")]
    pairs += _chain("composite.1" if trail else "scene", names, "output.all.image")
    if scene_hands:
        pairs.append((f"hands.{scene_hands[0]}.guide", "output.all.guide"))
    else:
        pairs += [("hands.1.layer", "output.all.hands"), ("hands.1.layer", "output.all.guide")]
    if not faces:
        pairs.append(("pattern.1", "shape.1.faces"))
    if scene_hands:
        pairs.append((f"hands.{scene_hands[0]}", f"hands.{scene_hands[0]}.guide.hands"))
    else:
        pairs.append(("hands.1", "hands.1.layer.hands"))
    if laid == "depth" and not scene_hands:
        pairs.append(("scene.depth", "output.all.depth"))
    nodes: list[dict] = [{"kind": "hands", **({"laid": laid} if laid != "over" else {})}]
    nodes += [{"kind": "hands", "instance": n} for n in more_hands]
    if trail:
        nodes += [dict(e) for e in TRAIL_NODES]
    sec = {G.FRAME_KEY: G.WIRED_FRAME, "nodes": nodes,
           "wires": [{"from": a, "to": b} for a, b in pairs]}
    if trail:
        sec[G.KEYS_KEY] = ["fade.1"]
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


def run(*names: str, **kw: Any) -> G.Wiring:
    """`section`'s frame as the renderer takes it."""
    return G.read_graph(section(*names, **kw)).wiring()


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
    return G.read_graph(section_of_fx(fx, aimed, **kw)).wiring()


def section_of_fx(fx: Any, aimed: Any = (), **kw: Any) -> dict:
    """`of_fx`'s section."""
    main, faces = on(fx, aimed)
    return section(*main, faces=faces, **kw)
