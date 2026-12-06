"""Wired frames for the tests, said in today's words.

A render or graph test that wants effects drawn says which, and gets the
frame a loadable patch saves for them: the shape into the scene, the scene
through the effects in turn into All outputs' picture, the hands laid over
with their guide, the faces pattern onto the shape's faces (or through the
effects aimed at the faces first). Nothing here reads an old document.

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


def section(*names: str, faces: tuple[str, ...] = ()) -> dict:
    """The wired frame of the factory look with `names` (effect nodes,
    `acid.1`) in turn between the scene and All outputs' picture, and
    `faces` in turn between the faces pattern and the shape's faces."""
    pairs: list[tuple[str, str]] = []
    if faces:
        pairs += _chain("pattern.1", faces, "shape.1.faces")
    pairs.append(("shape.1", "scene.geometry"))
    pairs += _chain("scene", names, "output.all.image")
    pairs += [("hands.1.layer", "output.all.hands"), ("hands.1.layer", "output.all.guide")]
    if not faces:
        pairs.append(("pattern.1", "shape.1.faces"))
    pairs.append(("hands.1", "hands.1.layer.hands"))
    return {G.FRAME_KEY: G.WIRED_FRAME, "nodes": [{"kind": "hands"}],
            "wires": [{"from": a, "to": b} for a, b in pairs]}


def run(*names: str, faces: tuple[str, ...] = ()) -> G.Wiring:
    """`section`'s frame as the renderer takes it."""
    return G.read_graph(section(*names, faces=faces)).wiring()


def _spec(fx: Any, name: str) -> tuple[float, float]:
    specs = {**(getattr(fx, "files", None) or {}), **(getattr(fx, "specs", None) or {})}
    sp = specs.get(name) or specs.get(name.partition(".")[0])
    if sp is None:
        return DEFAULT_ORDER, 1.0
    return float(sp.order), float(sp.mix)


def on(fx: Any) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """The effect nodes `fx` (an `FxState`) has on with a mix above 0, in
    order (each one's `order` value, else its file's): (the frame's run, the
    faces' run, those whose `target` is 1)."""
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
        (faces if v.get("target", 0) == 1 else main).append((key, name))
    return tuple(n for _, n in sorted(main)), tuple(n for _, n in sorted(faces))


def of_fx(fx: Any) -> G.Wiring:
    """The frame for the effects `fx` has on (`on`)."""
    main, faces = on(fx)
    return run(*main, faces=faces)
