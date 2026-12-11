"""The hands as plain nodes: no hands layer, the guide's own params, the
hands' opacity on the composite.

Up to `hyperspace.loadable/27` and `hyperspace.patch/17`:

- a hands node's own picture, `hands.<n>.layer`, drew the hands alone,
  through the reference eye — or through the scene's camera where a
  composite laid it depth-aware (blend `depth`, the scene's depth on its
  `depth` port, so the shape could hide a hand);
- how opaque a layer and a guide were laid was the hands node's
  `hands.<n>.alpha` (0 also hid the hands in a scene);
- what a guide drew was said on its hands node, `hands.<n>.guide` (off,
  beside, on the hand) and `hands.<n>.tethers`, and a guide drawn alone was
  seen through the camera its hands were settled through: the camera of the
  first scene, by number, that drew them;
- whether a hands node was drawn solid or as lines was its entry's `draw`.

Today the hands over a picture are the hands in a scene of their own, with
no camera (the default camera: the reference eye), laid over by a
composite; a composite's opacity for its `over` is its own
`composite.<n>.over_alpha`; and the guide node has params of its own,
`hands.<n>.guide.show` and `.tethers`, and is seen through the camera wired
into its `camera` (none: the reference eye). So:

- each `hands.<n>.layer` becomes a new scene, `scene.<k>`: the wire that
  fed the layer's `hands` feeds the scene's `geometry`, every wire the
  layer fed leaves the scene, and its entry, key, place on the canvas and
  group membership are the scene's;
- a composite laying a layer by blend `depth` lays it over, its `depth`
  wire dropped, said: the hands now sit in front of the shape (to pass
  behind it they go in the main scene);
- `hands.<n>.alpha` becomes the `over_alpha` of each composite that lays
  that hands node's scene or guide (`over` straight from it): its value, a
  route's or row's end or `scale` and a macro's or modifier's subscriber —
  one for each such composite; with none, dropped and said. A layer or a
  guide laid with no saved alpha was laid at the show's 50%, which its
  composites keep. An alpha of 0 hid the hands in a scene too: such a hands node is
  switched off (`hands.<n>.on`), said;
- a guide param — its value, its references — is renamed; a value whose
  graph holds no guide of those hands is dropped, said;
- a guide whose hands a scene draws, with no layer of them, is given that
  scene's camera, so the marks stay on the hands.
- a hands entry's `draw` becomes the node's param `hands.<n>.draw` (lines
  1; solid, the default, written as nothing), said.

A document's words (`schema`, `name`, `note`) are left as they are. On a
document in today's form it changes nothing. It runs last.
"""

from __future__ import annotations

import copy
import re
from typing import Any

_OLD = re.compile(r"hands\.([1-9][0-9]*)\.(guide|tethers)")
_ALPHA = re.compile(r"hands\.([1-9][0-9]*)\.alpha")
_GUIDE = re.compile(r"hands\.([1-9][0-9]*)\.guide")
_LAYER = re.compile(r"hands\.([1-9][0-9]*)\.layer")
_SCENE = re.compile(r"scene(?:\.([1-9][0-9]*))?")
# a scene or one of its pins and ports, by its number
_SCENE_END = re.compile(r"scene(?:\.([1-9][0-9]*))?(?:\.(?:depth|cover|geometry|camera))?")
_SWITCH = re.compile(r"switch\.[1-9][0-9]*")
_PASS = re.compile(r".+\.slot\.[1-9][0-9]*")
# the fields of an entry that name a param (`pictureids.REFS`)
REFS = ("source", "target", "base", "param", "scale")
# a document's keys that hold words, the graph or the layout, never a param reference
_SKIP = ("schema", "name", "note", "graph", "nodes", "wires", "ports", "layout", "groups",
         "values", "keys", "state")
# the keys whose values name no layer by its id (`graph`, `nodes`, `wires`
# and `keys` are the section's own, renamed by `section`)
_KEEP = ("schema", "name", "note", "graph", "nodes", "wires", "keys")
_NEW_KEY = {"guide": "show", "tethers": "tethers"}
# the opacity a hands layer was laid at with no saved alpha: the show's
# (`ghost.SHOW_LOOK` before the opacity moved)
SHOW_ALPHA = 0.5

MOVED = "renamed {old} to {new} (the hands guide's own param)"
NO_GUIDE = ("dropped {pid}: no hands {n} guide node in this graph draws it (wire hands.{n} "
            "into a hands.{n}.guide to show one)")
CAMERA = ("{guide} is seen through {camera}, the camera of {scene} that draws hands {n}: "
          "the guide stays on the hands")
LAYER = ("{layer} is {scene}, a scene of its own with no camera: the hands drawn alone, "
         "laid over by what laid the layer")
DEPTH = ("{comp} laid {layer} depth-aware against {depth}: it lays {scene} over now, and the "
         "hands sit in front of the shape — to pass behind it, wire hands.{n} into the "
         "scene that draws the shape")
# a hands entry's `draw` is the node's param `hands.<n>.draw` (0 solid, 1 lines)
LINES = 1
DRAW = "hands {n} drawn {how}: hands.{n}.draw, the node's own control, not its entry's"
ALPHA = "{pid} is {targets}: the opacity of what lays hands {n} over a picture"
ALPHA_GONE = ("dropped {what}: {pid}, hands {n}'s opacity, is the opacity of a composite "
              "that lays them, and none does")
ALPHA_THROUGH = ("dropped {what}: {pid}, hands {n}'s opacity, reached nothing: they were "
                 "laid over through an effect, which laid them at full opacity")
ALPHA_OFF = ("hands {n} were at opacity 0, which hid them in a scene too: hands.{n}.on is "
             "off")


def old(x: Any) -> bool:
    """Whether `x` names a hands node's old guide param (`hands.2.guide`,
    `param:hands.1.tethers`) or its opacity (`hands.1.alpha`)."""
    if not isinstance(x, str):
        return False
    pid = x.removeprefix("param:")
    return bool(_OLD.fullmatch(pid) or _ALPHA.fullmatch(pid))


def rename(x: Any) -> Any:
    """A guide param id (or `param:<id>` source) in today's form:
    `hands.2.guide` → `hands.2.guide.show`, `hands.2.tethers` →
    `hands.2.guide.tethers`; anything else (an alpha among them: its
    successors are the graph's, `loadable`) as it is."""
    if not isinstance(x, str):
        return x
    if x.startswith("param:"):
        return "param:" + rename(x[len("param:"):])
    m = _OLD.fullmatch(x)
    return f"hands.{m.group(1)}.guide.{_NEW_KEY[m.group(2)]}" if m else x


# ---------------------------------------------------------------- the section

def _ends(w: Any) -> tuple[str | None, str | None]:
    if not isinstance(w, dict):
        return None, None
    src, dst = w.get("from"), w.get("to")
    return (src if isinstance(src, str) else None), (dst if isinstance(dst, str) else None)


def _node(dst: str | None) -> str:
    return dst.rpartition(".")[0] if dst else ""


def _scenes(nodes: Any, wires: Any) -> set[int]:
    """The scene numbers a section's entries and wires name (`scene` is 1)."""
    got: set[int] = set()
    for e in nodes if isinstance(nodes, list) else ():
        if isinstance(e, dict) and e.get("kind") == "scene":
            got.add(int(e.get("instance", 1)))
    for w in wires if isinstance(wires, list) else ():
        for end in _ends(w):
            m = _SCENE_END.fullmatch(end or "")
            if m:
                got.add(int(m.group(1) or 1))
    return got


def _layers(nodes: Any, wires: Any) -> list[int]:
    """The hands instances whose layer the section names, in number order."""
    got: set[int] = set()
    for e in nodes if isinstance(nodes, list) else ():
        if isinstance(e, dict) and e.get("kind") == "layer":
            got.add(int(e.get("instance", 1)))
    for w in wires if isinstance(wires, list) else ():
        src, dst = _ends(w)
        for end in (src, _node(dst)):
            m = _LAYER.fullmatch(end or "")
            if m:
                got.add(int(m.group(1)))
    return sorted(got)


def _guides(nodes: Any, wires: Any) -> set[int]:
    """The hands instances whose guide a section's entries or wires name."""
    got: set[int] = set()
    for e in nodes if isinstance(nodes, list) else ():
        if isinstance(e, dict) and e.get("kind") == "guide":
            got.add(int(e.get("instance", 1)))
    for w in wires if isinstance(wires, list) else ():
        src, dst = _ends(w)
        for end in (src, _node(dst)):
            m = _GUIDE.fullmatch(end or "")
            if m:
                got.add(int(m.group(1)))
    return got


def _scene_order(name: str) -> int:
    m = _SCENE.fullmatch(name)
    return int(m.group(1) or 1) if m else 0


def _guide_cameras(wires: list, said: list[str], laid: set[int]) -> list:
    """`wires` with each guide whose hands a scene draws given that scene's
    camera — not a guide of hands that had a layer (`laid`), which was
    drawn through the reference eye beside it."""
    pairs = [_ends(w) for w in wires]
    camera_of = {_node(t): f for f, t in pairs if t and t.endswith(".camera") and f}
    drawn: dict[str, list[str]] = {}
    for f, t in pairs:
        if t and t.endswith(".geometry") and f and _SCENE.fullmatch(_node(t)):
            drawn.setdefault(f, []).append(_node(t))
    add = []
    for f, t in pairs:
        if not (t and t.endswith(".hands") and _GUIDE.fullmatch(_node(t)) and f):
            continue
        guide = _node(t)
        n = int(guide.split(".")[1])
        if f"{guide}" in camera_of or n in laid:
            continue
        scenes = sorted(drawn.get(f, ()), key=_scene_order)
        if not scenes or scenes[0] not in camera_of:
            continue
        camera = camera_of[scenes[0]]
        add.append({"from": camera, "to": f"{guide}.camera"})
        camera_of[guide] = camera
        said.append(CAMERA.format(guide=guide, camera=camera, scene=scenes[0], n=n))
    return [*wires, *add]


def _laid_into(wires: list, port: str) -> list[tuple[str, bool]]:
    """Each source `port` reads back through switches (any input) and
    effects' slots: (its name, whether an effect stood on the way)."""
    into: dict[str, list[str]] = {}
    for w in wires:
        src, dst = _ends(w)
        if src and dst:
            into.setdefault(dst, []).append(src)
    out: list[tuple[str, bool]] = []
    todo = [(src, False) for src in into.get(port, ())]
    seen: set[str] = set()
    while todo:
        src, by_effect = todo.pop()
        if src in seen:
            continue
        seen.add(src)
        if _PASS.fullmatch(src):
            todo += [(x, True) for x in into.get(f"{src}.image", ())]
        elif _SWITCH.fullmatch(src):
            todo += [(x, by_effect) for d, xs in into.items()
                     if d.startswith(f"{src}.in") for x in xs]
        else:
            out.append((src, by_effect))
    return out


def _over_of(wires: list, comp: str) -> str | None:
    """What feeds composite `comp`'s `over`, back through the effects' slots."""
    into = {_ends(w)[1]: _ends(w)[0] for w in wires}
    src, seen = into.get(f"{comp}.over"), set()
    while src is not None and _PASS.fullmatch(src) and src not in seen:
        seen.add(src)
        src = into.get(f"{src}.image")
    return src


def section(graph: Any, said: list[str]) -> tuple[Any, dict[str, str], dict[int, list[str]]]:
    """A wired section (`nodes`, `wires`, `keys`) in today's form: each
    hands layer a scene of its own (its depth composite plain over), each
    guide of hands a scene draws given that scene's camera. Returns (the
    section, each layer's name → its scene's, each hands instance → the
    composites that lay its scene or its guide — straight or through
    switches — which take its alpha; [] for hands whose scene or guide
    reached a composite only through an effect, which laid them at full
    opacity)."""
    if not isinstance(graph, dict):
        return graph, {}, {}
    nodes = graph.get("nodes") if isinstance(graph.get("nodes"), list) else []
    wires = graph.get("wires") if isinstance(graph.get("wires"), list) else []
    layers = _layers(nodes, wires)
    out = copy.deepcopy(graph)
    renamed: dict[str, str] = {}
    if layers:
        held = _scenes(nodes, wires)
        # (never `scene`, the first: a patch's layer lands in a graph
        # that has its own)
        k = max(held | {1})
        for n in layers:
            k += 1
            renamed[f"hands.{n}.layer"] = f"scene.{k}"
        new_nodes = []
        for e in out.get("nodes", []):
            if isinstance(e, dict) and e.get("kind") == "layer":
                continue
            new_nodes.append(e)
        for n in layers:
            scene = renamed[f"hands.{n}.layer"]
            new_nodes.append({"kind": "scene", "instance": int(scene.split(".")[1])})
            said.append(LAYER.format(layer=f"hands.{n}.layer", scene=scene))
        out["nodes"] = new_nodes
        new_wires = []
        for w in out.get("wires", []):
            src, dst = _ends(w)
            if dst and _node(dst) in renamed and dst.endswith(".hands"):
                w = {**w, "to": f"{renamed[_node(dst)]}.geometry"}
            if src in renamed:
                w = {**w, "from": renamed[src]}
            new_wires.append(w)
        # a depth composite laying a layer: over, its depth wire dropped
        entries = {f"composite.{e.get('instance', 1)}": e for e in out["nodes"]
                   if isinstance(e, dict) and e.get("kind") == "composite"}
        for comp, e in entries.items():
            over = _over_of(new_wires, comp)
            if e.get("blend") != "depth" or over not in renamed.values():
                continue
            layer = next(x for x, s in renamed.items() if s == over)
            depth = next((_ends(w)[0] for w in new_wires if _ends(w)[1] == f"{comp}.depth"),
                         "nothing")
            del e["blend"]
            new_wires = [w for w in new_wires if _ends(w)[1] != f"{comp}.depth"]
            said.append(DEPTH.format(comp=comp, layer=layer, depth=depth, scene=over,
                                     n=layer.split(".")[1]))
        out["wires"] = new_wires
        if isinstance(out.get("keys"), list):
            out["keys"] = [renamed.get(x, x) for x in out["keys"]]
    # an entry's `draw` is the node's param now (`_draws`, `_values`)
    for e in out.get("nodes", []) if isinstance(out.get("nodes"), list) else ():
        if isinstance(e, dict) and e.get("kind") == "hands" and "draw" in e:
            del e["draw"]
    if isinstance(out.get("wires"), list):
        out["wires"] = _guide_cameras(out["wires"], said, set(layers))
    lays: dict[int, list[str]] = {}
    wires_now = out.get("wires", []) if isinstance(out.get("wires"), list) else []
    for e in out.get("nodes", []) if isinstance(out.get("nodes"), list) else ():
        if not (isinstance(e, dict) and e.get("kind") == "composite"):
            continue
        comp = f"composite.{e.get('instance', 1)}"
        # (a switch passed its pick's opacity on: what reaches `over`
        # through switches was laid at the hands' alpha; through an effect,
        # at full opacity)
        for src, by_effect in _laid_into(wires_now, f"{comp}.over"):
            m = _GUIDE.fullmatch(src)
            layer = next((x for x, s in renamed.items() if s == src), None)
            n = int(m.group(1)) if m else int(layer.split(".")[1]) if layer else None
            if n is None:
                continue
            got = lays.setdefault(n, [])
            if not by_effect and comp not in got:
                got.append(comp)
    lays = {n: sorted(cs, key=lambda c: int(c.split(".")[1])) for n, cs in lays.items()}
    if out == graph:
        return graph, renamed, lays
    return out, renamed, lays


# ---------------------------------------------------------------- values and references

def _gone(lays: dict[int, list[str]], n: int, what: str, pid: str) -> str:
    """Why hands `n`'s alpha `pid` is dropped: through an effect, or laid by none."""
    return (ALPHA_THROUGH if n in lays else ALPHA_GONE).format(what=what, pid=pid, n=n)


def _retarget(x: str, lays: dict[int, list[str]]) -> list[str] | None:
    """The ids `x` (a param id, or a `param:<id>` source) is today: a guide
    param renamed, an alpha one per composite that lays its hands
    (possibly none); None when `x` is neither."""
    pre = "param:" if x.startswith("param:") else ""
    pid = x[len(pre):]
    m = _ALPHA.fullmatch(pid)
    if m:
        return [f"{pre}{c}.over_alpha" for c in lays.get(int(m.group(1)), [])]
    new = rename(x)
    return [new] if new != x else None


def _walk(v: Any, lays: dict[int, list[str]], said: list[str], what: str) -> Any:
    if isinstance(v, list):
        out = []
        for e in v:
            got = _fan(e, lays, said, what)
            out += got
        return out
    if not isinstance(v, dict):
        return v
    out = {}
    for k, x in v.items():
        if k in REFS and isinstance(x, str):
            # (an alpha in a list entry is fanned out by `_fan`; one held
            # alone takes the first composite's, or stays for the load to drop)
            ids = _retarget(x, lays)
            if ids and _OLD.fullmatch(x.removeprefix("param:")):
                said.append(MOVED.format(old=x, new=ids[0]))
            out[k] = ids[0] if ids else x
        elif k in REFS and isinstance(x, list) and all(isinstance(y, str) for y in x):
            # (a list of ids: an alpha one per composite laying its hands)
            got: list[str] = []
            for y in x:
                ids = _retarget(y, lays)
                if ids is None:
                    got.append(y)
                    continue
                pid = y.removeprefix("param:")
                m = _ALPHA.fullmatch(pid)
                if m is None:
                    said.append(MOVED.format(old=y, new=ids[0]))
                elif ids:
                    said.append(ALPHA.format(pid=f"{what}'s {pid}", n=m.group(1), targets=", ".join(
                        i.removeprefix("param:") for i in ids)))
                else:
                    said.append(_gone(lays, int(m.group(1)), f"{what}'s {k}", pid))
                got += ids
            out[k] = got
        else:
            out[k] = _walk(x, lays, said, f"{what}'s {k}" if isinstance(k, str) else what)
    return out


def _named_alpha(e: Any) -> str | None:
    """The hands alpha entry `e` names in one of its `REFS`, if any."""
    if not isinstance(e, dict):
        return None
    for k in REFS:
        x = e.get(k)
        if isinstance(x, str) and _ALPHA.fullmatch(x.removeprefix("param:")):
            return x
    return None


def _fan(e: Any, lays: dict[int, list[str]], said: list[str], what: str) -> list:
    """A list entry in today's form: one per composite that lays the hands
    whose alpha it names (none, dropped and said), else itself walked."""
    x = _named_alpha(e)
    if x is None:
        return [_walk(e, lays, said, what)]
    pid = x.removeprefix("param:")
    n = int(_ALPHA.fullmatch(pid).group(1))
    targets = lays.get(n, [])
    if not targets:
        said.append(_gone(lays, n, f"an entry of {what}", pid))
        return []
    out = []
    for c in targets:
        new = dict(e)
        for k in REFS:
            y = new.get(k)
            if isinstance(y, str) and y.removeprefix("param:") == pid:
                new[k] = y.replace(pid, f"{c}.over_alpha")
        out.append(_walk(new, lays, said, what))
    said.append(ALPHA.format(pid=f"{what}'s {pid}", targets=", ".join(
        f"{c}.over_alpha" for c in targets), n=n))
    return out


def _draws(nodes: Any) -> dict[int, str]:
    """Each hands entry's `draw` ("lines" or "solid"), by instance."""
    return {int(e.get("instance", 1)): str(e["draw"]) for e in nodes or ()
            if isinstance(e, dict) and e.get("kind") == "hands" and "draw" in e}


def _values(values: Any, guides: set[int] | None, lays: dict[int, list[str]],
            laid: set[int], said: list[str], draws: dict[int, str] | None = None) -> Any:
    """`values` in today's form: each guide param renamed (one whose hands
    have no guide in `guides` dropped, said; None: every one renamed — a
    patch that holds no graph lands its values on the graph it is loaded
    into), each alpha the over alpha of the composites that lay its hands
    (`lays`), and the show's alpha for a laid hands node (`laid`: its scene
    or its guide) with none saved."""
    if not isinstance(values, dict):
        return values
    out: dict = {}

    def alpha(n: int, v: Any, saved: bool) -> None:
        targets = lays.get(n, [])
        if saved and not targets:
            said.append(_gone(lays, n, "the value", f"hands.{n}.alpha"))
        for c in targets:
            out[f"{c}.over_alpha"] = v
        if saved and targets:
            said.append(ALPHA.format(pid=f"hands.{n}.alpha", n=n, targets=", ".join(
                f"{c}.over_alpha" for c in targets)))
        if saved and isinstance(v, (int, float)) and not isinstance(v, bool) and v <= 0:
            out[f"hands.{n}.on"] = False
            said.append(ALPHA_OFF.format(n=n))

    saved: set[int] = set()
    for k, v in values.items():
        m = _OLD.fullmatch(k) if isinstance(k, str) else None
        a = _ALPHA.fullmatch(k) if isinstance(k, str) else None
        if a is not None:
            saved.add(int(a.group(1)))
            alpha(int(a.group(1)), v, True)
            continue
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
    for n in sorted(laid - saved):
        alpha(n, SHOW_ALPHA, False)
    for n, how in sorted((draws or {}).items()):
        if how == "lines":
            out[f"hands.{n}.draw"] = LINES
        said.append(DRAW.format(n=n, how=how))
    return out


def _canvas(v: Any, renamed: dict[str, str]) -> Any:
    """Every id naming a layer, its scene's: a canvas id
    (`render:hands.1.layer` → `render:scene.2`, a pin
    `rin:hands.1.layer/hands` → `rin:scene.2/geometry`), the node itself (a
    patch port's `from`), and its black is clear and its knobs, bare or as a
    source (`hands.1.layer.key.soft` → `scene.2.key.soft`), in keys and
    values alike."""
    def one(x: Any) -> Any:
        if not isinstance(x, str):
            return x
        for layer, scene in renamed.items():
            pre = "param:" if x.startswith("param:") else ""
            bare = x[len(pre):]
            if bare == layer or bare.startswith(f"{layer}.key"):
                return pre + scene + bare[len(layer):]
            if x == f"render:{layer}":
                return f"render:{scene}"
            for pre in ("rin:", "rout:"):
                if x.startswith(f"{pre}{layer}/"):
                    port = x.partition("/")[2]
                    return f"{pre}{scene}/{'geometry' if port == 'hands' else port}"
        return x
    if isinstance(v, dict):
        return {one(k): _canvas(x, renamed) for k, x in v.items()}
    if isinstance(v, list):
        return [_canvas(x, renamed) for x in v]
    return one(v)


def loadable(doc: Any, notes: list[str] | None = None) -> Any:
    """A loadable patch in today's form (the module's docstring), its notes
    into `notes`. The document itself when nothing changed."""
    if not isinstance(doc, dict):
        return doc
    said: list[str] = []
    graph = doc.get("graph")
    nodes = graph.get("nodes") if isinstance(graph, dict) else None
    wires = graph.get("wires") if isinstance(graph, dict) else None
    sec, renamed, lays = section(graph, said)
    laid = set(lays)
    out = {k: (v if k in _SKIP else _walk(v, lays, said, k)) for k, v in doc.items()}
    draws = _draws(nodes)
    if "values" in doc or laid or draws:
        out["values"] = _values(doc.get("values", {}), _guides(nodes, wires), lays, laid, said,
                                draws)
    if isinstance(graph, dict):
        out["graph"] = sec
    if renamed:
        out = {k: (v if k in _KEEP else _canvas(v, renamed)) for k, v in out.items()}
    if out == doc:
        return doc
    if notes is not None:
        notes += said
    return out


def fragment(doc: Any, notes: list[str] | None = None) -> Any:
    """A patch in today's form: its own nodes and wires as a section, its
    values and references as a loadable patch's (`loadable`). The patch
    itself when nothing changed."""
    if not isinstance(doc, dict):
        return doc
    said: list[str] = []
    held = doc.get("nodes") is not None or doc.get("wires") is not None
    sec, renamed, lays = section({"nodes": doc.get("nodes") or [],
                                  "wires": doc.get("wires") or [],
                                  **({"keys": doc["keys"]} if "keys" in doc else {})}, said)
    laid = set(lays)
    out = {k: (v if k in _SKIP else _walk(v, lays, said, k)) for k, v in doc.items()}
    draws = _draws(doc.get("nodes"))
    if "values" in doc or draws:
        out["values"] = _values(doc.get("values", {}),
                                _guides(doc.get("nodes"), doc.get("wires")) if held else None,
                                lays, laid, said, draws)
    for k in ("nodes", "wires", "keys"):
        if k in doc:
            out[k] = sec[k]
    if renamed:
        out = {k: (v if k in _KEEP else _canvas(v, renamed)) for k, v in out.items()}
    if out == doc:
        return doc
    if notes is not None:
        notes += said
    return out
